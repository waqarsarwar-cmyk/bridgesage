"""Collect and render a derived handoff from validated local records."""

from dataclasses import dataclass
from pathlib import Path
from string import punctuation

from . import context, tasks
from .errors import InvalidInput
from .models import Task


@dataclass(frozen=True)
class HandoffSnapshot:
    context: context.ContextSnapshot
    tasks: tuple[Task, ...]


def collect_handoff(root: Path) -> HandoffSnapshot:
    """Load project, context, decisions and tasks without inspecting source files."""
    return HandoffSnapshot(context.get_context(root), tuple(tasks.list_tasks(root)))


# Encode punctuation before it can become Markdown syntax, HTML, or an autolink.
_LITERAL = str.maketrans({char: f"&#{ord(char)};" for char in punctuation})
_GROUPS = (
    ("Current work and review", ("in progress", "under review", "ready", "blocked", "rejected")),
    ("Completed work", ("implemented", "approved")),
    ("Pending and deferred work", ("pending", "deferred")),
)


def _text(value: str) -> str:
    printable = "".join(char if char.isprintable() or char in "\r\n" else " " for char in value)
    return " ⏎ ".join(line.strip().translate(_LITERAL) for line in printable.splitlines())


def _waiting(task: Task, approved: set[str]) -> list[str]:
    return sorted(set(task.dependencies) - approved)


def next_actions(records: list[Task], approved: set[str]) -> list[dict[str, str]]:
    actions = []
    for task in records:
        if task.blockers or _waiting(task, approved):
            continue
        if task.status == "under review":
            actions.append(dict(task_id=task.id, source="derived", action="review the record and assess the declared evidence."))
        elif task.status == "implemented":
            actions.append(dict(task_id=task.id, source="derived", action="assess readiness for technical review."))
        elif task.status in ("ready", "in progress") and task.next_step:
            actions.append(dict(task_id=task.id, source="recorded", action=task.next_step))
    return actions


def _task_lines(task: Task, approved: set[str], detailed: bool) -> list[str]:
    waiting = _waiting(task, approved)
    state = "implemented (awaiting review)" if task.status == "implemented" else task.status
    lines = [f"- `{task.id}` — {_text(task.title)} · {state}"]
    lines.extend(f"  - Blocker: {_text(item)}" for item in task.blockers)
    if waiting:
        lines.append("  - Awaiting dependency approval: " + ", ".join(f"`{dep}`" for dep in waiting))
    current = [entry for entry in task.evidence
               if entry["revision"] == task.revision and not entry.get("stale")]
    missing = {c["id"] for c in task.criteria if any(
        not (entry := task.latest(c["id"], key)) or entry.get("stale")
        for key in ([check["id"] for check in c.get("checks", [])] or [None])
    )}
    if not detailed:
        if task.criteria or task.evidence:
            lines.append(f"  - Evidence entries: {len(current)} current revision, "
                         f"{len(task.evidence) - len(current)} stale. "
                         f"Criteria missing current evidence: {len(missing)}.")
        return lines

    lines.extend([
        f"  - Record: `.bridgesage/tasks/{task.id}.json` · revision {task.revision}",
        f"  - Objective: {_text(task.objective)}",
        "  - Scope: " + ("; ".join(map(_text, task.scope)) or "None recorded"),
        "  - Out of scope: " + ("; ".join(map(_text, task.out_of_scope)) or "None recorded"),
    ])
    if task.dependencies:
        lines.append("  - Dependencies: " + ", ".join(
            f"`{dep}` ({'approved' if dep in approved else 'awaiting approval'})"
            for dep in sorted(task.dependencies)
        ))
    if task.next_step:
        lines.append(f"  - Recorded next step: {_text(task.next_step)}")
    for criterion in sorted(task.criteria, key=lambda item: item["id"]):
        cid = criterion["id"]
        annotations = ["required" if criterion["required"] else "optional"]
        if cid in missing:
            annotations.append("missing current evidence")
        lines.append(f"  - Criterion `{cid}` ({', '.join(annotations)}): "
                     f"{_text(criterion['description'])}")
    for entry in task.evidence:
        freshness = "current revision" if entry["revision"] == task.revision else "stale revision"
        label = "Manual declaration"
        if entry["type"] == "automated":
            label = f"Automated check `{entry['check_id']}`"
            if entry["stale"]:
                label += " (stale)"
        lines.append(f"  - {label} for `{entry['criterion_id']}`: {entry['outcome']} · "
                     f"{freshness} {entry['revision']} · {_text(entry['recorded_at'])}")
    for review in task.review_history:
        rationale = f" · {_text(review['rationale'])}" if review["rationale"] else ""
        lines.append(f"  - Declared review: {review['decision']} by {_text(review['reviewer'])} · "
                     f"revision {review['revision']} · {_text(review['time'])}{rationale}")
    return lines


def render_handoff(snapshot: HandoffSnapshot, format: str) -> str:
    """Render Markdown in stable status-group and record-ID order."""
    if format not in ("compact", "detailed"):
        raise InvalidInput("expected compact or detailed handoff format")
    detailed = format == "detailed"
    project, ctx = snapshot.context.project, snapshot.context.context
    records = sorted(snapshot.tasks, key=lambda task: task.id)
    approved = {task.id for task in records if task.status == "approved"}
    lines = [
        f"# {_text(project.name)} — {format} handoff", "",
        "**Review before sharing.** This view summarizes local records. It does not authenticate "
        "claims, establish evidence freshness, run tests, inspect source files, or scan for secrets.",
        "",
        "Evidence may include manual declarations and automated results. Revision labels "
        "alone cannot establish freshness. Evidence notes and command output are omitted.",
        "",
        f"- Project ID: `{project.id}`",
        f"- Description: {_text(project.description) or 'None recorded'}",
        f"- Project status: {_text(ctx.status)}",
        "", "## Next actions", "",
        *([f"- `{item['task_id']}` — "
           f"{'recorded next step: ' if item['source'] == 'recorded' else ''}{_text(item['action'])}"
           for item in next_actions(records, approved)]
          or ["No recorded next action for unblocked work or review."]),
    ]
    for title, statuses in _GROUPS:
        lines.extend(["", f"## {title}", ""])
        selected = [task for task in records if task.status in statuses]
        if not selected:
            lines.append("None recorded.")
        for task in selected:
            lines.extend(_task_lines(task, approved, detailed))

    for title, items in (("Objectives", ctx.objectives), ("Approved requirements", ctx.requirements),
                         ("Constraints", ctx.constraints)):
        lines.extend(["", f"## {title}", ""])
        lines.extend([f"- {_text(item)}" for item in items] or ["None recorded."])

    lines.extend(["", "## Approved decisions", ""])
    decisions = sorted(snapshot.context.decisions, key=lambda decision: decision.id)
    if not decisions:
        lines.append("None recorded.")
    for decision in decisions:
        lines.append(f"- {_text(decision.text)} — rationale: {_text(decision.rationale)}")
        if detailed:
            lines.append(f"  - Record: `.bridgesage/decisions/{decision.id}.json`")
            lines.append(f"  - Decision date: {_text(decision.date)}")
            lines.append(f"  - Declared approval by {_text(decision.approval['reviewer'])} "
                         f"· revision {decision.approval['revision']} · {_text(decision.approval['time'])}")
            lines.append(f"  - Approval rationale: {_text(decision.approval['rationale'])}")

    lines.extend(["", "## Record references", "", "- `.bridgesage/project.json` and `.bridgesage/context.json`",
                  "- `.bridgesage/tasks/<id>.json` and `.bridgesage/decisions/<id>.json`"])
    if not detailed:
        lines.extend(["", "Compact view summarizes tasks and evidence. Use the detailed format "
                      "or the local records for scope, criteria and review history."])
    return "\n".join(lines) + "\n"

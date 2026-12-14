"""Collect, project and render read-only reports from local project records."""

import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path

from . import handoff, storage
from .errors import InvalidInput, MissingProject
from .models import TASK_STATUSES, Task, validate_task_id

REPORT_TYPES = ("implementation", "verification", "progress", "issues", "release", "handoff")
REPORT_FORMATS = ("markdown", "json")
_TASK_REPORTS = {"implementation", "verification"}
_WARNING = "Review before sharing. Reports can contain private project information."
_LIMITATIONS = (
    "Generated from local records. Manual declarations and reviewer labels are unauthenticated.",
    "Verification evidence is historical. Freshness, completeness and security are unproven.",
    "Command arguments, raw output, configuration values and evidence notes are omitted.",
    "Report generation performs no secret detection or publication.",
)


@dataclass(frozen=True)
class Report:
    report_type: str
    project: dict
    data: dict
    schema_version: int = 1
    review_before_sharing: str = _WARNING
    limitations: tuple[str, ...] = _LIMITATIONS


def _reference(task: Task) -> str:
    return f".bridgesage/tasks/{task.id}.json"


def _summary(task: Task, approved: set[str]) -> dict:
    waiting = handoff._waiting(task, approved)
    return {
        "id": task.id, "title": task.title, "status": task.status, "revision": task.revision,
        "record": _reference(task), "dependencies": sorted(task.dependencies),
        "unresolved_dependencies": waiting, "dependencies_approved": not waiting,
        "blockers": list(task.blockers), "recorded_next_step": task.next_step or None,
    }


def _check(check: dict) -> dict:
    # Only include structural fields. Neither arbitrary argv nor expected values are needed.
    fields = ("id", "type", "path", "cwd", "keys")
    result = {key: check[key] for key in fields if key in check}
    if check["type"] == "command":
        result["timeout"] = check.get("timeout", 30)
        result["argument_count"] = len(check["argv"]) - 1
    return result


def _evidence(task: Task, entry: dict) -> dict:
    keys = ("type", "criterion_id", "check_id", "check_type", "revision", "outcome",
            "recorded_at", "exit_code", "commit", "stdout_bytes", "stderr_bytes",
            "stdout_truncated", "stderr_truncated")
    values = {key: entry[key] for key in keys if key in entry}
    if values.get("commit") and not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", values["commit"]):
        values["commit"] = None
    if values.get("check_type") not in (None, "file", "config", "command"):
        values["check_type"] = None
    return {
        **values,
        "stale": entry["revision"] != task.revision or bool(entry.get("stale")),
    }


def _latest_result(task: Task, criterion_id: str, check_id: str | None) -> dict:
    entry = task.latest(criterion_id, check_id)
    if entry is None:
        entry = next((item for item in reversed(task.evidence)
                      if item["criterion_id"] == criterion_id and item.get("check_id") == check_id),
                     None)
    if entry is None:
        return {"check_id": check_id, "evidence_type": "automated" if check_id else "manual",
                "state": "missing", "recorded_outcome": None}
    return {
        "check_id": check_id, "evidence_type": entry["type"],
        "state": "stale" if entry.get("stale") or entry["revision"] != task.revision else entry["outcome"],
        "recorded_outcome": entry["outcome"], "revision": entry["revision"],
    }


def _criteria(task: Task) -> list[dict]:
    criteria = []
    for criterion in sorted(task.criteria, key=lambda item: item["id"]):
        checks = sorted(criterion.get("checks", []), key=lambda item: item["id"])
        ids = [check["id"] for check in checks] or [None]
        criteria.append({
            "id": criterion["id"], "description": criterion["description"],
            "required": criterion["required"], "satisfied": task.satisfied(criterion),
            "checks": [_check(check) for check in checks],
            "results": [_latest_result(task, criterion["id"], key) for key in ids],
        })
    return criteria


def _details(task: Task, approved: set[str]) -> dict:
    return {
        **_summary(task, approved), "objective": task.objective, "scope": list(task.scope),
        "out_of_scope": list(task.out_of_scope), "criteria": _criteria(task),
        "evidence_history": [_evidence(task, entry) for entry in task.evidence],
        "recorded_approval": task.approval, "review_history": list(task.review_history),
        "approval_eligible": task.status == "under review" and not task.unmet_criteria(),
    }


def _issues(records: list[Task], approved: set[str]) -> list[dict]:
    issues = []
    for task in records:
        base = {"task_id": task.id, "record": _reference(task),
                "recorded_next_step": task.next_step or None}
        for blocker in task.blockers:
            issues.append({**base, "source": "recorded", "kind": "blocker", "description": blocker})
        if task.status == "rejected":
            issues.append({**base, "source": "recorded", "kind": "rejection",
                           "description": task.approval["rationale"]})
        waiting = handoff._waiting(task, approved)
        if waiting:
            issues.append({**base, "source": "derived", "kind": "unresolved_dependencies",
                           "dependency_ids": waiting})
        for criterion in _criteria(task):
            if criterion["required"]:
                for result in criterion["results"]:
                    if result["state"] != "passed":
                        issues.append({**base, "source": "derived", "kind": "required_evidence",
                                       "criterion_id": criterion["id"], **result})
    return issues


def _context(snapshot: handoff.HandoffSnapshot) -> dict:
    ctx = snapshot.context.context
    return {"status": ctx.status, "objectives": list(ctx.objectives),
            "requirements": list(ctx.requirements), "constraints": list(ctx.constraints),
            "record": ".bridgesage/context.json"}


def _project_data(snapshot: handoff.HandoffSnapshot, records: list[Task], kind: str) -> dict:
    approved = {task.id for task in records if task.status == "approved"}
    next_actions = handoff.next_actions(records, approved)
    if kind == "issues":
        return {"issues": _issues(records, approved), "next_actions": next_actions}
    if kind == "progress":
        counts = Counter(task.status for task in records)
        return {
            "total": len(records), "counts": {state: counts[state] for state in TASK_STATUSES},
            "approved_proportion": len(approved) / len(records) if records else None,
            "tasks": [_summary(task, approved) for task in records], "next_actions": next_actions,
        }
    if kind == "release":
        results = Counter(result["state"] for task in records for criterion in _criteria(task)
                          if criterion["required"] for result in criterion["results"])
        return {
            "recorded_scope": _context(snapshot),
            "approved_work": [_details(task, approved) for task in records if task.id in approved],
            "unapproved_work": [_summary(task, approved) for task in records if task.id not in approved],
            "required_evidence_counts": {state: results[state] for state in
                                         ("passed", "failed", "skipped", "unverified", "stale", "missing")},
            "known_issues": _issues(records, approved),
            "release_readiness": "unestablished",
            "publication": "Separate publication authorization required.",
        }
    return {
        "context": _context(snapshot),
        "decisions": [{
            **asdict(decision), "record": f".bridgesage/decisions/{decision.id}.json",
        } for decision in sorted(snapshot.context.decisions, key=lambda item: item.id)],
        "tasks": [_details(task, approved) for task in records], "next_actions": next_actions,
    }


def collect_report(root: Path, report_type: str, task_id: str | None = None) -> Report:
    """Collect a report from the shared handoff snapshot and task evidence rules."""
    if report_type not in REPORT_TYPES:
        raise InvalidInput("unknown report type")
    if (report_type in _TASK_REPORTS) != (task_id is not None):
        raise InvalidInput("use --task only for implementation and verification reports")
    if task_id is not None:
        try:
            validate_task_id(task_id)
        except ValueError as exc:
            raise InvalidInput("invalid task ID") from exc
    snapshot = handoff.collect_handoff(root)
    records = sorted(snapshot.tasks, key=lambda task: task.id)
    project = snapshot.context.project
    if task_id is None:
        data = _project_data(snapshot, records, report_type)
    else:
        task = next((record for record in records if record.id == task_id), None)
        if task is None:
            raise MissingProject(f"task {task_id} does not exist")
        approved = {record.id for record in records if record.status == "approved"}
        details = _details(task, approved)
        if report_type == "verification":
            for key in ("objective", "scope", "out_of_scope"):
                del details[key]
        data = {"task": details, "next_actions": handoff.next_actions([task], approved)}
    return Report(report_type, {
        "id": project.id, "name": project.name, "description": project.description,
        "status": snapshot.context.context.status, "record": ".bridgesage/project.json",
    }, data)


def _markdown(value, depth: int = 0) -> list[str]:
    """Render the same structured fields as JSON, with record text escaped."""
    indent = "  " * depth
    if isinstance(value, dict):
        lines = []
        for key, item in value.items():
            label = handoff._text(key.replace("_", " ").capitalize())
            if isinstance(item, (dict, list, tuple)) and item:
                lines.extend([f"{indent}- **{label}**", *_markdown(item, depth + 1)])
            else:
                lines.append(f"{indent}- **{label}** — {_scalar(item)}")
        return lines
    lines = []
    for item in value:
        if isinstance(item, dict) and item:
            first, *rest = _markdown(item, depth + 1)
            lines.append(first[2:])
            lines.extend(rest)
        else:
            lines.append(f"{indent}- {_scalar(item)}")
    return lines


def _scalar(value) -> str:
    if value is None:
        return "Unavailable"
    if isinstance(value, (dict, list, tuple)) and not value:
        return "None recorded"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    return handoff._text(str(value)) or "Empty"


def render_report(report: Report, format: str) -> str:
    if format == "json":
        return storage.json_text(asdict(report))
    if format != "markdown":
        raise InvalidInput("unknown report format")
    return "\n".join([
        f"# {report.report_type.capitalize()} report", "", report.review_before_sharing,
        "", f"Schema version {report.schema_version}", "", "## Project", "",
        *_markdown(report.project), "", "## Findings", "", *_markdown(report.data),
        "", "## Limitations", "", *_markdown(report.limitations),
    ]) + "\n"

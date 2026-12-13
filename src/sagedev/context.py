"""Retrieve, update and export the local project context."""

import re
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from . import storage
from .errors import InvalidInput
from .models import Context, Decision, Project


@dataclass(frozen=True)
class ContextSnapshot:
    project: Project
    context: Context
    decisions: list[Decision]


def get_status(root: Path) -> tuple[Project, Context]:
    return storage.load_record(root, Project), storage.load_record(root, Context)


def get_context(root: Path) -> ContextSnapshot:
    project, context = get_status(root)
    return ContextSnapshot(project, context, storage.load_decisions(root))


def _schema_one(data: dict) -> None:
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise InvalidInput("expected schema_version 1")


def update_context(root: Path, patch: dict) -> None:
    """Apply a partial update to either the project or the context record."""
    _schema_one(patch)
    changes = {key: value for key, value in patch.items() if key != "schema_version"}
    project, context = get_status(root)
    keys = changes.keys()
    try:
        if keys and keys <= {"name", "description"}:
            updated = replace(project, **changes)
        elif keys and keys <= {"objectives", "requirements", "constraints", "status"}:
            updated = replace(context, **changes)
        else:
            raise ValueError("provide fields from one record only: project or context")
    except (TypeError, ValueError) as exc:
        raise InvalidInput(f"invalid context update: {exc}") from exc
    storage.replace_record(root, updated)


def add_decision(root: Path, data: dict) -> Decision:
    """Persist a new approved decision under its declared UUID."""
    _schema_one(data)
    if data.keys() != {"schema_version", "id", "text", "rationale", "date", "approval"}:
        raise InvalidInput("invalid decision fields")
    try:
        decision = Decision(created_at=datetime.now(UTC).isoformat(), **data)
    except (TypeError, ValueError) as exc:
        # UUID and timestamp parsing errors can include raw input.
        raise InvalidInput("invalid decision values or approval declaration") from exc
    get_status(root)
    storage.store_decision(root, decision)
    return decision


def format_status(project: Project, context: Context) -> str:
    return (f"Project: {project.name}\nID: {project.id}\n"
            f"Description: {project.description}\nStatus: {context.status}\n"
            f"Objectives: {len(context.objectives)}\n"
            f"Requirements: {len(context.requirements)}\n"
            f"Constraints: {len(context.constraints)}\n")


def _markdown(text: str) -> str:
    return re.sub(r"([!-/:-@\[-\x60{-~])", r"\\\1", text)


def render_context(snapshot: ContextSnapshot, format: str) -> str:
    """Render a snapshot deterministically for CLI and other callers."""
    if format == "json":
        return storage.json_text({"schema_version": 1, **asdict(snapshot)})
    if format != "markdown":
        raise InvalidInput("expected markdown or json format")
    project, context = snapshot.project, snapshot.context
    lines = [
        f"# {_markdown(project.name)}", "",
        f"Project ID: `{project.id}`", "",
        f"Description: {_markdown(project.description) or '—'}", "",
        f"Status: {_markdown(context.status)}",
    ]
    for label, values in (("Objectives", context.objectives), ("Requirements", context.requirements),
                          ("Constraints", context.constraints)):
        lines.extend(["", f"## {label}", ""])
        lines.extend([f"- {_markdown(item)}" for item in values] or ["—"])

    lines.extend(["", "## Approved decisions", ""])
    for decision in snapshot.decisions:
        approval = decision.approval
        lines.extend([
            f"### {_markdown(decision.text)}", "",
            f"- ID: `{decision.id}`",
            f"- Date: {_markdown(decision.date)}",
            f"- Rationale: {_markdown(decision.rationale)}",
            f"- Declared approval: {_markdown(approval['reviewer'])}, "
            f"revision {approval['revision']}, {_markdown(approval['time'])}",
            f"- Approval rationale: {_markdown(approval['rationale'])}", "",
        ])
    if not snapshot.decisions:
        lines.append("—")
    return "\n".join(lines).rstrip() + "\n"

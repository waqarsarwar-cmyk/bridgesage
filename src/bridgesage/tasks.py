"""Task retrieval, lifecycle, manual evidence and explicit review."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

from . import checks, storage
from .errors import Conflict, InvalidInput, MissingProject, StorageError
from .models import (
    TASK_STATUSES, ManualEvidence, Project, ReviewDecision, Task, validate_task_id, validate_text,
)

_TRANSITIONS = {
    "pending": {"ready", "deferred"},
    "ready": {"in progress", "blocked", "deferred"},
    "in progress": {"implemented", "blocked", "deferred"},
    "blocked": {"ready", "in progress", "deferred"},
    "implemented": {"under review", "in progress"},
    "under review": {"approved", "rejected", "in progress"},
    "approved": set(),
    "rejected": {"in progress", "deferred"},
    "deferred": {"pending", "ready"},
}
_GATED = {"in progress", "implemented", "under review", "approved", "rejected"}
_SUBSTANTIVE = {"title", "objective", "scope", "out_of_scope", "dependencies", "criteria"}
_EDITABLE = _SUBSTANTIVE | {"blockers", "next_step"}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _payload(data: dict, allowed: set[str]) -> dict:
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise InvalidInput("expected schema_version 1")
    values = {key: value for key, value in data.items() if key != "schema_version"}
    if not values or values.keys() - allowed:
        raise InvalidInput("missing input or unexpected task fields")
    return values


def _graph(records: dict[str, Task]) -> None:
    for task in records.values():
        if set(task.dependencies) - records.keys():
            raise InvalidInput(f"unknown dependency for {task.id}")
    try:
        tuple(TopologicalSorter({t.id: t.dependencies for t in records.values()}).static_order())
    except CycleError as exc:
        raise InvalidInput("task dependencies contain a cycle") from exc


def _require_approved_dependencies(task: Task, records: dict[str, Task]) -> None:
    waiting = [dep for dep in task.dependencies if records[dep].status != "approved"]
    if waiting:
        raise Conflict("dependencies awaiting approval: " + ", ".join(waiting))


def mark_stale(root: Path, task: Task) -> None:
    """Conservatively invalidate observed changes in a mutable task snapshot."""
    if task.status == "approved":
        return
    commit = checks.git_commit(root) if any(e["type"] == "automated" for e in task.evidence) else None
    for criterion in task.criteria:
        for check in criterion.get("checks", []):
            entry = task.latest(criterion["id"], check["id"])
            if not entry or entry["outcome"] != "passed":
                continue
            try:
                changed = checks.signature(root, check) != entry["signature"]
            except (OSError, ValueError, StorageError):
                changed = True
            if changed or commit != entry["commit"]:
                entry["stale"] = True


def _records(root: Path) -> dict[str, Task]:
    storage.load_record(root, Project)
    records = {task.id: task for task in storage.load_tasks(root)}
    try:
        _graph(records)
        for task in records.values():
            if task.status in _GATED:
                _require_approved_dependencies(task, records)
    except (InvalidInput, Conflict) as exc:
        raise StorageError(f"invalid stored task dependencies: {exc}") from exc
    return records


def _find(records: dict[str, Task], task_id: str) -> Task:
    try:
        validate_task_id(task_id)
    except ValueError as exc:
        raise InvalidInput(str(exc)) from exc
    try:
        return records[task_id]
    except KeyError as exc:
        raise MissingProject(f"task {task_id} does not exist") from exc


def get_task(root: Path, task_id: str, *, refresh: bool = True) -> Task:
    task = _find(_records(root), task_id)
    if refresh:
        mark_stale(root, task)
    return task


def list_tasks(root: Path, status: str | None = None) -> list[Task]:
    if status is not None and status not in TASK_STATUSES:
        raise InvalidInput("unknown task status")
    selected = [task for task in _records(root).values() if status is None or task.status == status]
    for task in selected:
        mark_stale(root, task)
    return selected


def create_task(root: Path, data: dict) -> Task:
    values = _payload(data, _EDITABLE | {"id"})
    if not {"id", "title", "objective"} <= values.keys():
        raise InvalidInput("create requires id, title and objective")
    now = _now()
    try:
        task = Task(created_at=now, updated_at=now, **values)
    except (TypeError, ValueError) as exc:
        raise InvalidInput(f"invalid task: {exc}") from exc
    records = _records(root)
    if task.id in records:
        raise Conflict(f"task {task.id} already exists")
    _graph({**records, task.id: task})
    storage.store_task(root, task)
    return task


def validate_transition(current: str, proposed: str, *, review: bool = False) -> None:
    """Validate a lifecycle edge. Same-state edits are handled by update_task."""
    if current not in TASK_STATUSES or proposed not in TASK_STATUSES:
        raise InvalidInput("unknown task status")
    if proposed not in _TRANSITIONS[current]:
        raise Conflict(f"invalid transition from {current} to {proposed}")
    if proposed in ("approved", "rejected") and not review:
        raise Conflict("use the explicit task approve or reject command")


def _manual_entries(task: Task, entries: list, now: str) -> list[ManualEvidence]:
    if not isinstance(entries, list) or not entries:
        raise InvalidInput("evidence must be a nonempty list")
    seen = set()
    result = []
    for entry in entries:
        if not isinstance(entry, dict) or entry.keys() != {"criterion_id", "note", "outcome", "revision"}:
            raise InvalidInput("evidence accepts only criterion_id, note, outcome and revision")
        if type(entry["revision"]) is not int or entry["revision"] != task.revision:
            raise Conflict("evidence must target the current task revision")
        criterion = entry["criterion_id"]
        if not isinstance(criterion, str) or criterion in seen:
            raise InvalidInput("invalid or duplicate evidence criterion ID")
        seen.add(criterion)
        result.append(ManualEvidence(**entry, type="manual", recorded_at=now))
    return result


def update_task(root: Path, task_id: str, data: dict) -> Task:
    values = _payload(data, _EDITABLE | {"status", "evidence"})
    records = _records(root)
    task = _find(records, task_id)
    if task.status == "approved":
        raise Conflict("approved tasks are immutable. Create a follow-up task")
    mark_stale(root, task)
    status = values.pop("status", task.status)
    if status != task.status:
        validate_transition(task.status, status)
    substantive = any(key in _SUBSTANTIVE and json.dumps(value, sort_keys=True)
                      != json.dumps(getattr(task, key), sort_keys=True)
                      for key, value in values.items())
    if "evidence" in values and _SUBSTANTIVE.intersection(values):
        raise InvalidInput("submit evidence separately from substantive fields")
    if substantive and status == "rejected":
        raise Conflict("move the rejected task to rework before changing substantive fields")
    now = _now()
    evidence = task.evidence
    if "evidence" in values:
        evidence = [*evidence, *_manual_entries(task, values.pop("evidence"), now)]
    try:
        updated = replace(
            task, **values, status=status, updated_at=now,
            revision=task.revision + int(substantive), evidence=evidence,
            approval=task.approval if status == task.status else None,
        )
    except (TypeError, ValueError) as exc:
        raise InvalidInput(f"invalid task update: {exc}") from exc
    proposed = {**records, task_id: updated}
    _graph(proposed)
    if task.status in _GATED or updated.status in _GATED:
        _require_approved_dependencies(updated, proposed)
    storage.store_task(root, updated, replace=True)
    return updated


def review_task(root: Path, task_id: str, *, reviewer: str, reason: str | None = None) -> Task:
    """Approve when reason is omitted, or record an explicit rejection."""
    try:
        validate_text(reviewer)
        if reason is not None:
            validate_text(reason)
    except ValueError as exc:
        raise InvalidInput("reviewer and rejection reason must be nonblank printable text") from exc
    records = _records(root)
    task = _find(records, task_id)
    outcome = "approved" if reason is None else "rejected"
    validate_transition(task.status, outcome, review=True)
    mark_stale(root, task)
    if outcome == "approved":
        unmet = task.unmet_criteria()
        if unmet:
            raise Conflict("required criteria lack current passing evidence: " + ", ".join(unmet))
    now = _now()
    decision = ReviewDecision(reviewer=reviewer, time=now, revision=task.revision,
                              decision=outcome, rationale="" if reason is None else reason)
    updated = replace(task, status=outcome, updated_at=now, approval=decision,
                      review_history=[*task.review_history, decision])
    storage.store_task(root, updated, replace=True)
    return updated

"""Schema 1 records shared by the application and local storage."""

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID
from typing import Literal, NotRequired, TypedDict

from .checks import validate_check


def validate_text(value: str) -> None:
    if not isinstance(value, str) or not value.strip() or not value.isprintable():
        raise ValueError("expected nonblank printable text")


@dataclass(frozen=True, kw_only=True)
class Record:
    created_at: str
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("unsupported schema version")
        validate_utc(self.created_at)


@dataclass(frozen=True, kw_only=True)
class Project(Record):
    id: str
    name: str
    description: str = ""

    def __post_init__(self) -> None:
        super().__post_init__()
        validate_text(self.name)
        if not isinstance(self.id, str) or str(UUID(self.id)) != self.id:
            raise ValueError("invalid project ID")
        if self.description != "":
            validate_text(self.description)


@dataclass(frozen=True, kw_only=True)
class Context(Record):
    objectives: list[str]
    requirements: list[str]
    constraints: list[str]
    status: str

    def __post_init__(self) -> None:
        super().__post_init__()
        validate_text(self.status)
        for items in (self.objectives, self.requirements, self.constraints):
            if not isinstance(items, list):
                raise ValueError("expected a list")
            for item in items:
                validate_text(item)


@dataclass(frozen=True, kw_only=True)
class Decision(Record):
    id: str
    text: str
    rationale: str
    date: str
    approval: dict[str, object]

    def __post_init__(self) -> None:
        super().__post_init__()
        validate_decision_id(self.id)
        validate_text(self.text)
        validate_text(self.rationale)
        validate_utc(self.date)
        if not isinstance(self.approval, dict) or self.approval.keys() != {
            "reviewer", "time", "revision", "decision", "rationale"
        }:
            raise ValueError("expected approval reviewer, time, revision, decision and rationale")
        validate_text(self.approval["reviewer"])
        validate_utc(self.approval["time"])
        validate_text(self.approval["rationale"])
        if (type(self.approval["revision"]) is not int or self.approval["revision"] != 1
                or self.approval["decision"] != "approved"):
            raise ValueError("expected approval of decision revision 1")


def validate_decision_id(value: str) -> None:
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError("expected a canonical UUID for decision ID")


def validate_utc(value: str) -> None:
    validate_text(value)
    if datetime.fromisoformat(value).utcoffset() != timedelta(0):
        raise ValueError("expected a UTC timestamp")


TASK_STATUSES = (
    "pending", "ready", "in progress", "blocked", "implemented",
    "under review", "approved", "rejected", "deferred",
)


def validate_task_id(value: str) -> None:
    if (not isinstance(value, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value)
            or re.fullmatch(r"con|prn|aux|nul|(?:com|lpt)[0-9]", value)):
        raise ValueError("expected a safe lowercase ID (letters, digits, hyphens, underscores)")


class Criterion(TypedDict):
    id: str
    description: str
    required: bool
    checks: NotRequired[list[dict]]


class ManualEvidence(TypedDict):
    criterion_id: str
    outcome: str
    note: str
    revision: int
    recorded_at: str
    type: Literal["manual"]


class ReviewDecision(TypedDict):
    reviewer: str
    time: str
    revision: int
    decision: Literal["approved", "rejected"]
    rationale: str


def _keys(value: dict, names: set[str]) -> None:
    if not isinstance(value, dict) or value.keys() != names:
        raise ValueError("invalid nested task fields")


def _items(value: list) -> list:
    if not isinstance(value, list):
        raise ValueError("expected a list")
    return value


def _revision(value: int, current: int) -> None:
    if type(value) is not int or not 1 <= value <= current:
        raise ValueError("invalid revision")


@dataclass(frozen=True, kw_only=True)
class Task(Record):
    id: str
    title: str
    objective: str
    updated_at: str
    scope: list[str] = field(default_factory=list)
    out_of_scope: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    status: str = "pending"
    criteria: list[Criterion] = field(default_factory=list)
    revision: int = 1
    evidence: list[dict] = field(default_factory=list)
    approval: ReviewDecision | None = None
    review_history: list[ReviewDecision] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)
    next_step: str = ""

    def __post_init__(self) -> None:
        super().__post_init__()
        validate_task_id(self.id)
        validate_text(self.title)
        validate_text(self.objective)
        validate_utc(self.updated_at)
        _revision(self.revision, self.revision)
        if self.status not in TASK_STATUSES:
            raise ValueError("invalid task status")
        if self.next_step != "":
            validate_text(self.next_step)
        for values in (self.scope, self.out_of_scope, self.blockers):
            for item in _items(values):
                validate_text(item)

        for dependency in _items(self.dependencies):
            validate_task_id(dependency)
        if self.id in self.dependencies or len(set(self.dependencies)) != len(self.dependencies):
            raise ValueError("dependencies cannot contain the task itself or duplicates")

        criterion_ids = set()
        checks = {}
        for criterion in _items(self.criteria):
            names = {"id", "description", "required"}
            if isinstance(criterion, dict) and "checks" in criterion:
                names.add("checks")
            _keys(criterion, names)
            validate_task_id(criterion["id"])
            validate_text(criterion["description"])
            if type(criterion["required"]) is not bool or criterion["id"] in criterion_ids:
                raise ValueError("invalid required flag or duplicate criterion ID")
            criterion_ids.add(criterion["id"])
            for check in _items(criterion.get("checks", [])):
                validate_check(check)
                validate_task_id(check["id"])
                if check["id"] in checks:
                    raise ValueError("duplicate check ID")
                checks[check["id"]] = (criterion["id"], check["type"])
            if "checks" in criterion and not criterion["checks"]:
                raise ValueError("omit checks for a manual-only criterion")

        for entry in _items(self.evidence):
            if isinstance(entry, dict) and entry.get("type") == "automated":
                _keys(entry, {"type", "criterion_id", "check_id", "check_type", "revision",
                              "recorded_at", "outcome", "expected", "observed", "exit_code",
                              "stdout_bytes", "stderr_bytes", "stdout_truncated", "stderr_truncated",
                              "commit", "signature", "stale"})
                if type(entry["stale"]) is not bool:
                    raise ValueError("invalid stale flag")
                validate_task_id(entry["check_id"])
                validate_task_id(entry["criterion_id"])
                validate_utc(entry["recorded_at"])
                _revision(entry["revision"], self.revision)
                if entry["revision"] == self.revision and checks.get(entry["check_id"]) != (
                        entry["criterion_id"], entry["check_type"]):
                    raise ValueError("unknown evidence check")
                if entry["outcome"] not in ("passed", "failed", "skipped", "unverified"):
                    raise ValueError("invalid check outcome")
                for key in ("expected", "observed", "check_type"):
                    validate_text(entry[key])
                for key in ("commit", "signature"):
                    if entry[key] is not None:
                        validate_text(entry[key])
                if entry["exit_code"] is not None and type(entry["exit_code"]) is not int:
                    raise ValueError("invalid exit code")
                if entry["commit"] is not None and not re.fullmatch(
                    r"[0-9a-f]{40}(?:[0-9a-f]{24})?", entry["commit"]
                ):
                    raise ValueError("invalid Git commit")
                if entry["check_type"] not in ("file", "config", "command"):
                    raise ValueError("invalid check type")
                if entry["check_type"] != "command" and entry["exit_code"] is not None:
                    raise ValueError("unexpected exit code")
                if entry["outcome"] == "passed":
                    if entry["signature"] is None:
                        raise ValueError("missing input signature")
                    if entry["check_type"] == "command" and entry["exit_code"] != 0:
                        raise ValueError("passing command requires exit zero")
                for stream in ("stdout", "stderr"):
                    size = entry[stream + "_bytes"]
                    if (type(size) is not int or not 0 <= size <= 16384
                            or type(entry[stream + "_truncated"]) is not bool):
                        raise ValueError("invalid output metadata")
                continue
            _keys(entry, {"criterion_id", "outcome", "note", "revision", "recorded_at", "type"})
            validate_task_id(entry["criterion_id"])
            validate_text(entry["note"])
            validate_utc(entry["recorded_at"])
            _revision(entry["revision"], self.revision)
            if entry["type"] != "manual" or entry["outcome"] not in ("passed", "failed"):
                raise ValueError("invalid manual evidence")
            if entry["revision"] == self.revision and entry["criterion_id"] not in criterion_ids:
                raise ValueError("unknown criterion ID")

        for index, review in enumerate(_items(self.review_history)):
            _keys(review, {"reviewer", "time", "revision", "decision", "rationale"})
            validate_text(review["reviewer"])
            validate_utc(review["time"])
            _revision(review["revision"], self.revision)
            if review["decision"] == "rejected":
                validate_text(review["rationale"])
            elif review["decision"] != "approved" or review["rationale"] != "":
                raise ValueError("invalid review decision")
            elif self.status != "approved" or index != len(self.review_history) - 1:
                raise ValueError("approval must be the terminal review")
        if self.status in ("approved", "rejected"):
            if (not self.review_history or self.approval != self.review_history[-1]
                    or self.approval["decision"] != self.status
                    or self.approval["revision"] != self.revision):
                raise ValueError("missing or inconsistent review decision")
        elif self.approval is not None:
            raise ValueError("unexpected active review decision")
        if self.status == "approved" and self.unmet_criteria():
            raise ValueError("approved task lacks current passing evidence")

    def unmet_criteria(self) -> list[str]:
        """Required criteria without a current passing declaration."""
        return [c["id"] for c in self.criteria if c["required"] and not self.satisfied(c)]

    def latest(self, criterion_id: str, check_id: str | None = None) -> dict | None:
        return next((item for item in reversed(self.evidence)
                     if item["revision"] == self.revision and item["criterion_id"] == criterion_id
                     and item.get("check_id") == check_id), None)

    def satisfied(self, criterion: Criterion) -> bool:
        ids = [check["id"] for check in criterion.get("checks", [])] or [None]
        for key in ids:
            entry = self.latest(criterion["id"], key)
            if not entry or entry["outcome"] != "passed" or entry.get("stale"):
                return False
        return True

"""Schema 1 records shared by the application and local storage."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID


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
    if not isinstance(value, str) or datetime.fromisoformat(value).utcoffset() != timedelta(0):
        raise ValueError("expected a UTC timestamp")

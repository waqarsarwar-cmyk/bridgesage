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
        if datetime.fromisoformat(self.created_at).utcoffset() != timedelta(0):
            raise ValueError("expected a UTC timestamp")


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
        if not isinstance(self.description, str):
            raise ValueError("invalid description")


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

"""Project initialization for CLI and local Python callers."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .errors import InvalidInput
from .models import Context, Project, validate_text
from .storage import create_workspace


def initialize(root: Path, name: str) -> Project:
    """Create the initial records once in an existing project directory."""
    try:
        validate_text(name)
    except ValueError as exc:
        raise InvalidInput("name must contain nonblank printable text") from exc
    now = datetime.now(UTC).isoformat()
    project = Project(id=str(uuid4()), name=name.strip(), created_at=now)
    context = Context(
        objectives=[], requirements=[], constraints=[], status="initialized", created_at=now
    )
    create_workspace(root, project, context)
    return project

"""Single-writer storage with fixed record paths and atomic directory publication."""

import json
import stat
from dataclasses import asdict, fields
from pathlib import Path
from tempfile import TemporaryDirectory

from .errors import Conflict, InvalidInput, MissingProject, StorageError
from .models import Context, Project, Record


def _check_link(path: Path) -> int:
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise StorageError("unsafe link or reparse point in project path")
    return info.st_mode


def _workspace(root: Path) -> Path:
    if ".." in root.parts or (root.drive and not root.is_absolute()):
        raise InvalidInput("use a project path without parent traversal or drive-relative paths")
    root = root.absolute()
    try:
        for directory in (*reversed(root.parents), root):
            if not stat.S_ISDIR(_check_link(directory)):
                raise InvalidInput("project path must be a directory")
    except FileNotFoundError as exc:
        raise MissingProject("project directory does not exist") from exc
    return root / ".sagedev"


def _write(path: Path, record: Record) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(asdict(record), stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def create_workspace(root: Path, project: Project, context: Context) -> None:
    """Publish both records together. Never repair or replace existing state."""
    try:
        target = _workspace(root)
        try:
            _check_link(target)
        except FileNotFoundError:
            pass
        else:
            raise Conflict(".sagedev already exists, nothing overwritten")

        with TemporaryDirectory(dir=target.parent, prefix=".sagedev-init-") as tmp:
            staged = Path(tmp) / ".sagedev"
            staged.mkdir(mode=0o700)
            for folder in ("tasks", "decisions", "reports", "handoffs"):
                (staged / folder).mkdir()
            _write(staged / "project.json", project)
            _write(staged / "context.json", context)
            staged.rename(target)
    except (OSError, UnicodeError) as exc:
        raise StorageError("could not initialize local storage, check path and permissions") from exc


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate JSON key")
    return result


def _read(path: Path, model: type[Project] | type[Context]) -> Project | Context:
    if not stat.S_ISREG(_check_link(path)):
        raise StorageError(f"expected a regular file for {path.name}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_fields)
        if not isinstance(data, dict) or data.keys() != {f.name for f in fields(model)}:
            raise ValueError("unexpected record fields")
        return model(**data)
    except (TypeError, ValueError, RecursionError) as exc:
        raise StorageError(f"invalid or unsupported record in {path.name}") from exc


def load_record(root: Path, model: type[Project] | type[Context]) -> Project | Context:
    """Read one validated record without modifying missing or corrupt data."""
    filename = {Project: "project.json", Context: "context.json"}[model]
    try:
        directory = _workspace(root)
        if not stat.S_ISDIR(_check_link(directory)):
            raise StorageError("expected a .sagedev directory")
        return _read(directory / filename, model)
    except FileNotFoundError as exc:
        raise MissingProject(f"missing .sagedev/{filename}") from exc
    except OSError as exc:
        raise StorageError(f"could not read {filename}") from exc

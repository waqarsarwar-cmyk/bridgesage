"""Single-writer storage with fixed record paths and atomic directory publication."""

import json
import os
import stat
from dataclasses import asdict, fields
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TypeVar

from .errors import Conflict, InvalidInput, MissingProject, StorageError
from .models import Context, Decision, Project, Record, Task, validate_task_id
from .storage_paths import _check_link

RECORD_LIMIT = 8 * 1024 * 1024
StoredRecord = TypeVar("StoredRecord", Project, Context, Decision, Task)
_RECORD_NAMES = {Project: "project.json", Context: "context.json"}


def _absolute(path: Path) -> Path:
    parts = path.parts[1:] if path.anchor else path.parts
    if (".." in parts or (path.anchor and not path.is_absolute())
            or any("\x00" in part for part in parts)
            or (os.name == "nt" and (
                path.drive.startswith("\\\\")
                or _windows_reserved(path) or any(
                    ":" in part or part.endswith((" ", ".")) for part in parts
                )
            ))):
        raise InvalidInput("unsafe path")
    return path.absolute()


def _windows_reserved(path: Path) -> bool:
    is_reserved = getattr(os.path, "isreserved", None)
    if is_reserved is not None:
        return is_reserved(path)
    return any(Path(part).is_reserved() for part in path.parts[1 if path.anchor else 0:])


def _check_directory(path: Path) -> None:
    for directory in (*reversed(path.parents), path):
        if not stat.S_ISDIR(_check_link(directory)):
            raise InvalidInput("path must point to an existing directory")


def _workspace(root: Path) -> Path:
    root = _absolute(root)
    try:
        _check_directory(root)
    except FileNotFoundError as exc:
        raise MissingProject("project directory does not exist") from exc
    return root / ".bridgesage"


def _write(path: Path, record: Record) -> None:
    _write_text(path, _record_text(record))


def _record_text(record: Record) -> str:
    content = json_text(asdict(record))
    if len(content.encode("utf-8")) > RECORD_LIMIT:
        raise StorageError("record exceeds the 8 MiB limit")
    return content


def json_text(data: object) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def _write_text(path: Path, content: str) -> None:
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)


def create_workspace(root: Path, project: Project, context: Context) -> None:
    """Publish both records together. Never repair or replace existing state."""
    try:
        target = _workspace(root)
        try:
            _check_link(target)
        except FileNotFoundError:
            pass
        else:
            raise Conflict(".bridgesage already exists, nothing overwritten")

        with TemporaryDirectory(dir=target.parent, prefix=".bridgesage-init-") as tmp:
            staged = Path(tmp) / ".bridgesage"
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


def _invalid_constant(value: str) -> None:
    raise ValueError("invalid JSON constant")


def _read_object(path: Path) -> dict:
    if not stat.S_ISREG(_check_link(path)):
        raise StorageError(f"expected a regular file for {path.name}")
    with path.open("rb") as stream:
        raw = stream.read(RECORD_LIMIT + 1)
    if len(raw) > RECORD_LIMIT:
        raise ValueError("JSON object exceeds the 8 MiB limit")
    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_fields,
                      parse_constant=_invalid_constant)
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


def _read(path: Path, model: type[StoredRecord]) -> StoredRecord:
    try:
        data = _read_object(path)
        if data.keys() != {f.name for f in fields(model)}:
            raise ValueError("unexpected record fields")
        return model(**data)
    except (TypeError, ValueError, RecursionError) as exc:
        raise StorageError(f"invalid or unsupported record in {path.name}") from exc


def _record_directory(root: Path, *, collection: str = "") -> Path:
    directory = _workspace(root)
    if not stat.S_ISDIR(_check_link(directory)):
        raise StorageError("expected a .bridgesage directory")
    if collection:
        directory /= collection
        if not stat.S_ISDIR(_check_link(directory)):
            raise StorageError(f"expected a {collection} directory")
    return directory


def load_record(root: Path, model: type[StoredRecord]) -> StoredRecord:
    """Read one validated record without modifying missing or corrupt data."""
    filename = _RECORD_NAMES[model]
    try:
        directory = _record_directory(root)
        return _read(directory / filename, model)
    except FileNotFoundError as exc:
        raise MissingProject(f"missing .bridgesage/{filename}") from exc
    except OSError as exc:
        raise StorageError(f"could not read {filename}") from exc


def read_input(path: Path) -> dict:
    path = _absolute(path)
    try:
        _check_directory(path.parent)
        return _read_object(path)
    except (ValueError, RecursionError, FileNotFoundError) as exc:
        raise InvalidInput("provide a UTF-8 JSON object up to 8 MiB without duplicate keys") from exc
    except OSError as exc:
        raise StorageError("could not read input file") from exc


def _publish(path: Path, content: str, *, replace: bool = False) -> None:
    try:
        with TemporaryDirectory(dir=path.parent, prefix=".bridgesage-init-") as tmp:
            staged = Path(tmp) / "record"
            _write_text(staged, content)
            if replace:
                if not stat.S_ISREG(_check_link(path)):
                    raise StorageError("expected a regular record file")
                staged.replace(path)
            else:
                # Publishing a hard link never replaces an existing destination.
                os.link(staged, path)
    except FileExistsError as exc:
        raise Conflict("destination already exists, nothing overwritten") from exc
    except (OSError, UnicodeError) as exc:
        raise StorageError("could not write local file") from exc


def replace_record(root: Path, record: Project | Context) -> None:
    _publish(_write_directory(root) / _RECORD_NAMES[type(record)],
             _record_text(record), replace=True)


def store_decision(root: Path, decision: Decision) -> None:
    _publish(_write_directory(root, collection="decisions") / f"{decision.id}.json",
             _record_text(decision))


def _write_directory(root: Path, *, collection: str = "") -> Path:
    try:
        return _record_directory(root, collection=collection)
    except FileNotFoundError as exc:
        raise MissingProject("missing workspace directory") from exc
    except OSError as exc:
        raise StorageError("could not access workspace directory") from exc


def load_decisions(root: Path) -> list[Decision]:
    return _load_collection(root, "decisions", Decision)


def load_tasks(root: Path) -> list[Task]:
    return _load_collection(root, "tasks", Task)


def store_task(root: Path, task: Task, *, replace: bool = False) -> None:
    validate_task_id(task.id)
    directory = _write_directory(root, collection="tasks")
    _publish(directory / f"{task.id}.json", _record_text(task), replace=replace)


def _load_collection(
    root: Path, collection: str, model: type[StoredRecord]
) -> list[StoredRecord]:
    try:
        directory = _record_directory(root, collection=collection)
        records = []
        for path in sorted(directory.iterdir()):
            if path.suffix.casefold() != ".json":
                continue
            record = _read(path, model)
            if path.name != f"{record.id}.json":
                raise StorageError(f"record ID does not match filename in {collection}")
            records.append(record)
        return records
    except FileNotFoundError as exc:
        raise MissingProject(f"missing {collection} directory or record") from exc
    except OSError as exc:
        raise StorageError(f"could not read {collection}") from exc


def write_export(path: Path, content: str) -> None:
    path = _absolute(path)
    if any(part.casefold() == ".bridgesage" for part in path.parts):
        raise InvalidInput("export outside .bridgesage")
    try:
        _check_directory(path.parent)
        if any(part.casefold() == ".bridgesage" for part in path.parent.resolve().parts):
            raise InvalidInput("export outside .bridgesage")
        try:
            _check_link(path)
        except FileNotFoundError:
            pass
        else:
            raise Conflict("destination already exists, nothing overwritten")
        _publish(path, content)
    except OSError as exc:
        raise StorageError("could not write export") from exc

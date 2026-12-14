import json
from pathlib import Path

import pytest

from bridgesage.application import initialize
from bridgesage.cli import main
from bridgesage.errors import InvalidInput, MissingProject, StorageError
from bridgesage.models import Context, Project
from bridgesage.storage import load_record


def test_roundtrip(tmp_path):
    project = initialize(tmp_path, "  Café  ")
    assert load_record(tmp_path, Project) == project
    assert project.name == "Café"
    context = load_record(tmp_path, Context)
    assert context.created_at == project.created_at
    assert context.status == "initialized"
    assert context.objectives == context.constraints == context.requirements == []


@pytest.mark.parametrize("name", ["", "  ", "x\ny", None])
def test_bad_name(tmp_path, name):
    with pytest.raises(InvalidInput):
        initialize(tmp_path, name)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("change", [
    {"schema_version": 2}, {"schema_version": True}, {"status": ""},
    {"objectives": "x"}, {"constraints": [1]}, {"created_at": "2026-12-14"},
    {"unexpected": None}, {}, None,
])
def test_corrupt_context(tmp_path, change):
    initialize(tmp_path, "Example")
    path = tmp_path / ".bridgesage/context.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if change == {}:
        del data["schema_version"]
    elif change:
        data.update(change)
    raw = json.dumps(data) if change is not None else "{"
    path.write_text(raw, encoding="utf-8")
    with pytest.raises(StorageError):
        load_record(tmp_path, Context)
    assert path.read_text(encoding="utf-8") == raw


def test_duplicate_schema(tmp_path):
    initialize(tmp_path, "Example")
    path = tmp_path / ".bridgesage/project.json"
    raw = path.read_text(encoding="utf-8")
    path.write_text('{"schema_version": 99,' + raw[1:], encoding="utf-8")
    with pytest.raises(StorageError):
        load_record(tmp_path, Project)


def test_missing(tmp_path):
    with pytest.raises(MissingProject):
        load_record(tmp_path, Project)


def test_write_failure(tmp_path, monkeypatch, capsys):
    original = Path.open

    def fail_second(path, *args, **kwargs):
        if path.name == "context.json":
            raise PermissionError("private details")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "open", fail_second)
    assert main(["--project", str(tmp_path), "init", "--name", "Demo"]) == 6
    out = capsys.readouterr()
    assert "storage" in out.err and "private" not in out.err and not out.out
    assert not list(tmp_path.iterdir())

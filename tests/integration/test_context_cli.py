import json
import os
import subprocess

import pytest

from test_cli import run


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "demo"
    root.mkdir()
    run(tmp_path, "--project", "demo", "init", "--name", "Demo")
    return root


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path.name


def test_updates_status_and_exports(workspace):
    root = workspace
    fields = write(root / "patch.json", {
        "schema_version": 1, "status": "Active", "requirements": ["Local"],
        "objectives": ["Build"], "constraints": ["Offline"],
    })
    run(root, "context", "update", "--file", fields)
    write(root / fields, {"schema_version": 1, "objectives": []})
    run(root, "context", "update", "--file", fields)
    write(root / fields, {"schema_version": 1, "description": "Local demo 日本語"})
    run(root, "context", "update", "--file", fields)
    status = run(root, "status")
    assert "Project: Demo" in status and "Status: Active" in status
    assert "Tasks" not in status
    as_json = run(root, "context", "export", "--format", "json")
    snapshot = json.loads(as_json)
    assert snapshot["schema_version"] == 1
    assert snapshot["project"]["description"] == "Local demo 日本語"
    assert snapshot["context"]["objectives"] == []
    assert snapshot["context"]["requirements"] == ["Local"]
    assert snapshot["context"]["constraints"] == ["Offline"]
    assert snapshot["decisions"] == []
    assert run(root, "context", "show") == run(root, "context", "export", "--format", "markdown")
    args = ("context", "export", "--format", "json", "--output", "export.json")
    assert run(root, *args) == ""
    output = root / "export.json"
    before = output.read_bytes()
    assert json.loads(before) == snapshot
    run(root, *args, code=4)
    assert output.read_bytes() == before
    run(root, *args[:-1], ".bridgesage/extra.json", code=2)
    run(root, *args[:-1], "../extra.json", code=2)
    run(root, *args[:-1], "missing/extra.json", code=6)


def test_approved_decision(workspace):
    root = workspace
    date = "2026-12-14T00:00:00Z"
    data = {
        "schema_version": 1, "id": "2fc60b0f-af4c-463b-8ad6-d535fd924981",
        "text": "Keep [records](http://example.invalid) local",
        "rationale": "Offline access", "date": date,
        "approval": {"reviewer": "Maintainer", "revision": 1, "time": date,
                     "decision": "approved", "rationale": "Fits the scope"},
    }
    source = write(root / "decision.json", data)
    args = ("context", "decision", "add", "--file", source)
    for invalid in (dict(data, id="../wrong"), dict(data, date="2026-12-14"),
                    dict(data, schema_version=2), dict(data, approval={})):
        write(root / source, invalid)
        run(root, *args, code=2)
    assert not list((root / ".bridgesage/decisions").iterdir())
    write(root / source, data)
    run(root, *args)
    record = root / ".bridgesage/decisions" / f"{data['id']}.json"
    original = record.read_bytes()
    write(root / source, dict(data, rationale="Changed"))
    run(root, *args, code=4)
    assert original == record.read_bytes()
    snapshot = json.loads(run(root, "context", "export", "--format", "json"))
    assert snapshot["decisions"] == [json.loads(original)]
    markdown = run(root, "context", "show")
    assert "Offline access" in markdown and "Maintainer" in markdown
    assert "[records](http" not in markdown


@pytest.mark.parametrize("raw", [
    "{", "[]", '{"schema_version":2,"status":"Ready"}',
    '{"schema_version":true,"status":"Ready"}',
    '{"schema_version":1,"status":"One","status":"Two"}',
    '{"schema_version":1,"status":"Ready","description":"Mixed records"}',
    '{"schema_version":1,"objectives":[7]}', '{"schema_version":1,"id":"override"}',
])
def test_invalid_updates_preserve_records(workspace, raw):
    record = workspace / ".bridgesage/context.json"
    original = record.read_bytes()
    (workspace / "patch.json").write_text(raw, encoding="utf-8")
    run(workspace, "context", "update", "--file", "patch.json", code=2)
    assert record.read_bytes() == original


def test_missing_and_corrupt_project(workspace):
    record = workspace / ".bridgesage/project.json"
    record.write_bytes(b"{")
    run(workspace, "context", "show", code=6)
    run(workspace, "status", code=6)
    record.unlink()
    run(workspace, "status", code=3)


def test_file_arguments_refuse_linked_parents(workspace):
    outside = workspace.parent
    write(outside / "patch.json", {"schema_version": 1, "status": "Changed"})
    link = workspace / "link"
    if os.name == "nt":
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(outside)],
                       check=True, timeout=10)
    else:
        link.symlink_to(outside, target_is_directory=True)
    run(workspace, "context", "update", "--file", "link/patch.json", code=6)
    run(workspace, "context", "export", "--format", "json",
        "--output", "link/export.json", code=6)
    assert not (outside / "export.json").exists()
    assert "Status: initialized" in run(workspace, "status")

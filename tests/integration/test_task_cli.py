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


def from_file(root, args, code=0, **fields):
    source = root / "input.json"
    source.write_text(json.dumps({"schema_version": 1, **fields}), encoding="utf-8")
    result = run(root.parent, "--project", root.name, "task", *args, "--file",
                 str(source), code=code)
    return json.loads(result) if result else None


def create(root, task_id, **fields):
    return from_file(root, ("create",), id=task_id, title=task_id, objective="Done", **fields)


def update(root, task_id, code=0, **fields):
    return from_file(root, ("update", task_id), code=code, **fields)


def evidence(revision, outcome="passed"):
    return [{"criterion_id": "check", "outcome": outcome, "note": "Manual comparison",
             "revision": revision}]


def test_full_workflow(workspace):
    root = workspace
    create(root, "second", next_step="Review dependencies")
    task = create(root, "first", criteria=[{"id": "check", "description": "Check output",
                                            "required": True}])
    assert task["status"] == "pending" and task["revision"] == 1
    from_file(root, ("create",), code=4, id="first", title="Duplicate", objective="X")
    update(root, "second", dependencies=["first"], status="ready")
    update(root, "second", code=4, status="in progress")
    assert "second next step: Review dependencies" in run(root, "status")
    assert "second awaiting dependency approval: first" in run(root, "status")
    assert "Task count: 2" in run(root, "status")
    run(root, "task", "approve", "first", "--by", "Reviewer", code=4)
    for status in ("ready", "in progress", "implemented", "under review"):
        assert update(root, "first", status=status)["revision"] == 1
    update(root, "first", code=4, status="approved")
    update(root, "first", code=2, approval={})
    run(root, "task", "approve", "first", "--by", "Reviewer", code=4)
    update(root, "first", code=2, evidence=[{**evidence(1)[0], "type": "automated"}])
    update(root, "first", evidence=evidence(1, "failed"))
    run(root, "task", "approve", "first", "--by", "Reviewer", code=4)
    update(root, "first", evidence=evidence(1))
    run(root, "task", "reject", "first", "--by", "Reviewer", "--reason", " ", code=2)
    rejected = json.loads(run(root, "task", "reject", "first", "--by", "Reviewer",
                              "--reason", "Needs rework"))
    assert rejected["approval"]["rationale"] == "Needs rework"
    assert rejected["status"] == "rejected"
    rework = update(root, "first", status="in progress", objective="Complete rework")
    assert rework["revision"] == 2 and rework["approval"] is None
    assert rework["title"] == "first" and len(rework["review_history"]) == 1
    assert rework["evidence"][-1]["revision"] == 1
    update(root, "first", code=2, evidence=evidence(2), scope=["New"])
    update(root, "first", code=4, evidence=evidence(1))
    for status in ("implemented", "under review"):
        update(root, "first", status=status)
    run(root, "task", "approve", "first", "--by", "Reviewer", code=4)
    run(root, "task", "approve", "first", "--by", " ", code=2)
    update(root, "first", evidence=evidence(2))
    result = json.loads(run(root, "task", "approve", "first", "--by", "Reviewer"))
    assert result["status"] == "approved" and result["approval"]["revision"] == 2
    assert result["evidence"][-1]["type"] == "manual"
    assert json.loads(run(root, "task", "show", "first")) == result
    path = root / ".bridgesage/tasks/first.json"
    before = path.read_bytes()
    update(root, "first", code=4, title="Immutable")
    assert path.read_bytes() == before
    assert update(root, "second", status="in progress", blockers=["Input missing"])["status"] == "in progress"
    assert "second blocker: Input missing" in run(root, "status")
    assert [t["id"] for t in json.loads(run(root, "task", "list"))] == ["first", "second"]
    assert json.loads(run(root, "task", "list", "--status", "approved")) == [result]
    run(root, "task", "list", "--status", "unknown", code=2)


def test_missing_invalid_and_corrupt_records(workspace):
    root = workspace
    run(root, "task", "show", "absent", code=3)
    run(root, "task", "show", "../outside", code=2)
    create(root, "first")
    (root / "patch.json").write_bytes(b"{")
    run(root, "task", "update", "first", "--file", "patch.json", code=2)
    path = root / ".bridgesage/tasks/first.json"
    data = json.loads(path.read_bytes())
    data["schema_version"] = 2
    path.write_text(json.dumps(data), encoding="utf-8")
    before = path.read_bytes()
    run(root, "task", "list", code=6)
    run(root, "task", "update", "first", "--file", "patch.json", code=2)
    assert path.read_bytes() == before


def test_task_directory_link_refused(workspace):
    root = workspace
    directory = root / ".bridgesage/tasks"
    directory.rmdir()
    outside = root.parent / "outside"
    outside.mkdir()
    if os.name == "nt":
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(directory), str(outside)],
                       check=True, timeout=10)
    else:
        directory.symlink_to(outside, target_is_directory=True)
    run(root, "task", "list", code=6)
    from_file(root, ("create",), code=6, id="first", title="First", objective="Test")
    assert not list(outside.iterdir())

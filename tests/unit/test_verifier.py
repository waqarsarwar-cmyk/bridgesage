import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from bridgesage import tasks, verifier
from bridgesage.application import initialize
from bridgesage.errors import Conflict, InvalidInput, StorageError


def command(code="pass", **fields):
    return {"id": "run", "type": "command", "argv": [str(Path(sys.executable).resolve()), "-c", code],
            "cwd": ".", **fields}


def config(expected=True):
    return {"id": "setting", "type": "config", "path": "settings.json",
            "keys": ["build", "enabled"], "expected": expected}


def create(root, checks):
    initialize(root, "Verifier")
    return tasks.create_task(root, {"schema_version": 1, "id": "demo", "title": "Demo",
        "objective": "Test", "criteria": [{"id": "c", "description": "Test",
                                           "required": True, **({"checks": checks} if checks else {})}]})


def update(root, **fields):
    return tasks.update_task(root, "demo", {"schema_version": 1, **fields})


def review(root):
    for status in ("ready", "in progress", "implemented", "under review"):
        update(root, status=status)


def verify(root, allow=False):
    return verifier.verify_task(root, "demo", allow_commands=allow)


@pytest.mark.parametrize("check", [
    command(argv="python -V"), command(argv=[]), command(argv=["python"]),
    command(argv=["/bin/sh"]), command(argv=["/bin/bash"]), command(argv=["C:/demo.cmd"]),
    command(argv=["C:/Windows/System32/cmd.exe"]), command(argv=["C:/demo.bat"]),
    command(argv=[sys.executable, None]), command(cwd=".."), command(cwd="/outside"),
    command(cwd=r"\\server\share"), command(cwd="C:/absolute"),
    command(timeout=True), command(timeout=0), command(timeout=301), command(timeout=float("inf")),
    command(unexpected=True), {"type": "unknown"}, dict(config(), keys=[]),
    dict(config(), path="../settings.json"), dict(config(), path=r"\\?\device"),
    dict(config(), expected=[]), dict(config(), path="NUL"), dict(config(), keys=[0]),
])
def test_invalid_definitions(tmp_path, check):
    with pytest.raises(InvalidInput):
        create(tmp_path, [check])


def test_duplicate_check(tmp_path):
    with pytest.raises(InvalidInput):
        create(tmp_path, [command(), command()])


@pytest.mark.parametrize("raw,observed", [
    ('{"build":{"enabled":true}}', "value matches"),
    ('{"build":{"enabled":1}}', "value mismatch"),
    ('{"build":{"enabled":"true"}}', "value mismatch"),
    ('{"build":{}}', "missing key"), ("{", "malformed JSON"),
    ('{"build":1,"build":2}', "malformed JSON"),
    (" " * (1024 * 1024 + 1), "configuration too large"),
], ids=["match", "integer", "string", "missing", "broken", "duplicate", "oversize"])
def test_config(tmp_path, raw, observed):
    create(tmp_path, [config()])
    (tmp_path / "settings.json").write_text(raw, encoding="utf-8")
    code, result = verify(tmp_path)
    assert code == (observed != "value matches")
    assert result[0]["observed"] == observed


def test_approval_and_staleness(tmp_path):
    create(tmp_path, [{"id": "file", "type": "file", "path": "marker"}, config()])
    review(tmp_path)
    assert verify(tmp_path)[0] == 1
    update(tmp_path, evidence=[{"criterion_id": "c", "outcome": "passed", "note": "Manual", "revision": 1}])
    with pytest.raises(Conflict):
        tasks.review_task(tmp_path, "demo", reviewer="Test")
    marker = tmp_path / "marker"
    marker.touch()
    path = tmp_path / "settings.json"
    path.write_text('{"build":{"enabled":true}}')
    assert verify(tmp_path)[0] == 0
    path.write_text('{"build":{"enabled":1}}')
    with pytest.raises(Conflict):
        tasks.review_task(tmp_path, "demo", reviewer="Test")
    assert verify(tmp_path)[0] == 1
    criteria = tasks.get_task(tmp_path, "demo").criteria
    criteria[0]["checks"][1]["expected"] = 1
    assert update(tmp_path, criteria=criteria).revision == 2
    with pytest.raises(Conflict):
        tasks.review_task(tmp_path, "demo", reviewer="Test")
    assert verify(tmp_path)[0] == 0
    approved = tasks.review_task(tmp_path, "demo", reviewer="Test")
    assert len(approved.evidence) == 9
    with pytest.raises(Conflict):
        verify(tmp_path)


def test_mock_no_execution_and_launch_failure(tmp_path, monkeypatch):
    create(tmp_path, [command()])
    calls = []

    def refuse(*args, **kwargs):
        calls.append(kwargs)
        raise OSError("launch failed")

    monkeypatch.setattr(subprocess, "Popen", refuse)
    assert verify(tmp_path)[0] == 5
    assert not calls
    code, results = verify(tmp_path, True)
    assert code == 1 and results[0]["observed"] == "launch failed"
    assert calls[0]["shell"] is False and calls[0]["stdin"] == subprocess.DEVNULL


@pytest.mark.parametrize("script,expected", [
    ("import sys;sys.exit(7)", "nonzero exit"),
    ("import time;time.sleep(10)", "timeout"),
    ("import sys;sys.stdout.write('a'*200000);sys.stderr.write('b'*200000)", "exit zero"),
])
def test_real_process(tmp_path, script, expected):
    create(tmp_path, [command(script, timeout=0.5 if expected == "timeout" else 10)])
    start = time.monotonic()
    code, results = verify(tmp_path, True)
    assert time.monotonic() - start < 12
    result = results[0]
    assert result["observed"] == expected
    assert code == (expected != "exit zero")
    if expected == "exit zero":
        assert result["stdout_bytes"] == result["stderr_bytes"] == 16384
        assert result["stdout_truncated"] and result["stderr_truncated"]
    if expected == "nonzero exit":
        assert result["exit_code"] == 7


def test_revision_race(tmp_path, monkeypatch):
    create(tmp_path, [command()])

    def change(*args):
        update(tmp_path, objective="Changed")
        return "passed", "exit zero"

    monkeypatch.setattr(verifier, "_command", change)
    with pytest.raises(Conflict):
        verify(tmp_path, True)
    assert not tasks.get_task(tmp_path, "demo").evidence


def test_atomic_failure(tmp_path, monkeypatch):
    create(tmp_path, [command()])
    path = tmp_path / ".bridgesage/tasks/demo.json"
    before = path.read_bytes()

    def fail(*args):
        raise PermissionError

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(StorageError):
        verify(tmp_path)
    assert path.read_bytes() == before


def test_preflight_link_before_execution(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    outside = tmp_path / "target"
    outside.mkdir()
    link = project / "link"
    create(project, [command("open('sentinel','w').close()"), dict(config(), path="link/test")])
    if os.name == "nt":
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(outside)],
                       check=True, timeout=10)
    else:
        link.symlink_to(outside, target_is_directory=True)
    with pytest.raises(InvalidInput):
        verify(project, True)
    assert not (project / "sentinel").exists()


def test_manual_only_and_git(tmp_path):
    create(tmp_path, [])
    code, results = verify(tmp_path)
    assert code == 1 and results[0]["outcome"] == "unverified"
    update(tmp_path, evidence=[{"criterion_id": "c", "revision": 1, "outcome": "passed", "note": "ok"}])
    assert verify(tmp_path)[0] == 0
    git = tmp_path / ".git"
    git.mkdir()
    (git / "HEAD").write_text("a" * 40)
    update(tmp_path, criteria=[{"id": "c", "description": "Check", "required": True, "checks": [command()]}])
    assert verify(tmp_path, True)[1][0]["commit"] == "a" * 40
    (git / "HEAD").write_text("b" * 40)
    assert tasks.get_task(tmp_path, "demo").unmet_criteria() == ["c"]


def test_descendant_retaining_pipes_does_not_block(tmp_path):
    script = ("import subprocess,sys; "
              "subprocess.Popen([sys.executable,'-c','import time; time.sleep(4)'],"
              "stdout=sys.stdout,stderr=sys.stderr)")
    create(tmp_path, [command(script, timeout=2)])
    start = time.monotonic()
    code, result = verify(tmp_path, True)
    assert time.monotonic() - start < 3.5
    assert code == 0 and result[0]["stdout_truncated"]


def test_manual_cannot_override_missing_or_skipped_command(tmp_path):
    create(tmp_path, [command()])
    review(tmp_path)
    for skipped in (False, True):
        if skipped:
            assert verify(tmp_path)[0] == 5
        update(tmp_path, evidence=[{"criterion_id": "c", "revision": 1,
                                    "outcome": "passed", "note": "Manual"}])
        with pytest.raises(Conflict):
            tasks.review_task(tmp_path, "demo", reviewer="Test")


def test_command_cwd_must_be_directory(tmp_path):
    create(tmp_path, [command(cwd="ordinary")])
    (tmp_path / "ordinary").touch()
    with pytest.raises(InvalidInput):
        verify(tmp_path, True)


def test_process_uses_requested_cwd_and_minimal_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("SAGEDEV_SYNTHETIC_VALUE", "synthetic")
    (tmp_path / "child").mkdir()
    create(tmp_path, [command("import os; assert 'SAGEDEV_SYNTHETIC_VALUE' not in os.environ; "
                              "open('marker','w').close()", cwd="child")])
    assert verify(tmp_path, True)[0] == 0
    assert (tmp_path / "child/marker").exists()

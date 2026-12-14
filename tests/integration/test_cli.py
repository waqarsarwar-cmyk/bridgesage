import json
import os
import subprocess
import sys

import pytest


def run(root, *args, code=0):
    result = subprocess.run(
        [sys.executable, "-m", "bridgesage", *args], cwd=root,
        capture_output=True, encoding="utf-8", timeout=15,
    )
    assert result.returncode == code, result.stderr
    if code:
        assert result.stderr and not result.stdout and "Traceback" not in result.stderr
    return result.stdout


def test_commands(tmp_path):
    assert "init" in run(tmp_path, "--help")
    assert run(tmp_path, "--version").strip() == "bridgesage 0.1.0"
    run(tmp_path, "init", "--name", "Demo")
    base = tmp_path / ".bridgesage"
    assert {p.name for p in base.iterdir() if p.is_dir()} == {
        "tasks", "decisions", "reports", "handoffs"
    }
    before = {p.name: p.read_bytes() for p in base.glob("*.json")}
    assert set(before) == {"project.json", "context.json"}
    assert all(json.loads(raw)["schema_version"] == 1 for raw in before.values())
    run(tmp_path, "init", "--name", "Other", code=4)
    assert before == {p.name: p.read_bytes() for p in base.glob("*.json")}


@pytest.mark.parametrize("args,code", [
    (["init"], 2), (["init", "--name", " "], 2),
    (["--project", "..", "init", "--name", "X"], 2),
    (["--project", "absent", "init", "--name", "X"], 3),
])
def test_invalid(tmp_path, args, code):
    run(tmp_path, *args, code=code)
    assert not list(tmp_path.iterdir())


def test_partial_state(tmp_path):
    path = tmp_path / ".bridgesage"
    path.mkdir()
    (path / "project.json").write_bytes(b"{")
    run(tmp_path, "init", "--name", "X", code=4)
    assert (path / "project.json").read_bytes() == b"{"
    assert not (path / "context.json").exists()


def test_link(tmp_path):
    target = tmp_path / "outside"
    target.mkdir()
    link = tmp_path / ".bridgesage"
    if os.name == "nt":
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(target)],
                       check=True, timeout=10)
    else:
        link.symlink_to(target, target_is_directory=True)
    run(tmp_path, "init", "--name", "X", code=6)
    assert not list(target.iterdir())

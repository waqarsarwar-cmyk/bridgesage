import json
import os
import subprocess

import pytest

from bridgesage.cli import main

from test_cli import run


@pytest.fixture
def workspace(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    run(tmp_path, "--project", "project", "init", "--name", "Demo")
    return project


def test_stdout_output_and_preservation(workspace):
    root = workspace
    data = root / ".bridgesage"
    original = {p: p.read_bytes() for p in data.rglob("*.json")}
    args = ("--project", "project", "handoff", "generate", "--format", "compact")
    rendered = run(root.parent, *args)
    assert "# Demo — compact handoff" in rendered
    assert not list(data.joinpath("handoffs").iterdir())
    assert "detailed handoff" in run(root.parent, *args[:-1], "detailed")
    assert run(root.parent, *args, "--output", "out.md") == ""
    output = root.parent / "out.md"
    before = output.read_bytes()
    assert before.decode("utf-8") == rendered
    run(root.parent, *args, "--output", "out.md", code=4)
    assert output.read_bytes() == before
    assert {p: p.read_bytes() for p in data.rglob("*.json")} == original


@pytest.mark.parametrize("record,contents,code", [
    ("project.json", None, 3),
    ("context.json", "{", 6),
    ("context.json", "unsupported", 6),
    ("tasks/bad.json", '{"schema_version": 2}', 6),
    ("decisions/bad.json", "{", 6),
])
def test_invalid_records(workspace, record, contents, code):
    path = workspace / ".bridgesage" / record
    if contents is None:
        path.unlink()
    elif contents == "unsupported":
        data = json.loads(path.read_text(encoding="utf-8"))
        data["schema_version"] = 2
        path.write_text(json.dumps(data), encoding="utf-8")
    else:
        path.write_text(contents, encoding="utf-8")
    run(workspace, "handoff", "generate", "--format", "compact", "--output", "out.md", code=code)
    assert not (workspace / "out.md").exists()


def test_unsafe_output_and_invalid_format(workspace):
    args = ("handoff", "generate", "--format", "compact", "--output")
    run(workspace, *args[:-2], "unknown", code=2)
    run(workspace, *args, "../out.md", code=2)
    run(workspace, *args, ".bridgesage/handoffs/out.md", code=2)
    link = workspace / "link"
    outside = workspace.parent / "outside"
    outside.mkdir()
    if os.name == "nt":
        subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/J", str(link), str(outside)],
                       check=True, timeout=10)
    else:
        link.symlink_to(outside, target_is_directory=True)
    run(workspace, *args, "link/out.md", code=6)
    assert not list(outside.iterdir())


def test_publish_failure(workspace, monkeypatch, capsys):
    record = workspace / ".bridgesage/context.json"
    original = record.read_bytes()
    output = workspace / "out.md"

    def fail(source, target):
        raise PermissionError("simulated")

    monkeypatch.setattr(os, "link", fail)
    code = main(["--project", str(workspace), "handoff", "generate",
                 "--format", "detailed", "--output", str(output)])
    assert code == 6
    captured = capsys.readouterr()
    assert "could not write" in captured.err and not captured.out
    assert not output.exists() and not list(workspace.glob(".bridgesage-init-*"))
    assert record.read_bytes() == original

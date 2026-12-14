import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


def _run(root, *args, code=0):
    binary = os.environ.get("SAGEDEV_INTEGRATION_EXECUTABLE")
    argv = [binary] if binary else [sys.executable, "-m", "bridgesage"]
    result = subprocess.run([*argv, "--project", str(root), *args], cwd=root.parent,
                            capture_output=True, encoding="utf-8", timeout=20)
    assert result.returncode == code, result.stderr
    if code:
        assert result.stderr and not result.stdout
    return result.stdout


def test_end_to_end_reports(tmp_path):
    root = tmp_path / "demo"
    root.mkdir()
    _run(root, "init", "--name", "Integration")

    def submit(*args, **fields):
        path = root / "input.json"
        path.write_text(json.dumps({"schema_version": 1, **fields}), encoding="utf-8")
        return _run(root, *args, "--file", str(path))

    submit("context", "update", objectives=["Stay local"], constraints=["Offline"])
    date = "2026-12-14T00:00:00Z"
    submit("context", "decision", "add", id="2fc60b0f-af4c-463b-8ad6-d535fd924981",
           text="Keep data local", rationale="Privacy", date=date,
           approval={"reviewer": "Fixture", "time": date, "revision": 1,
                     "decision": "approved", "rationale": "Scoped"})
    sentinel = root / "runs.txt"
    command = ("from pathlib import Path; import sys; "
               "print('PRIVATE_COMMAND_OUTPUT'); "
               "with_unused = Path('runs.txt').open('a'); with_unused.write('run\\n'); "
               "with_unused.close(); sys.exit(0 if Path('marker').exists() else 1)")
    check = {"id": "run", "type": "command", "cwd": ".", "argv": [str(Path(sys.executable).resolve()), "-I", "-c", command]}
    submit("task", "create", id="work", title="Prepare", objective="Record work",
           criteria=[{"id": "test", "description": "Run fixture", "required": True, "checks": [check]}])
    submit("task", "create", id="follow", title="Follow", objective="Dependent work",
           dependencies=["work"], next_step="Continue locally")
    submit("task", "update", "follow", status="ready")
    for state in ("ready", "in progress", "implemented", "under review"):
        submit("task", "update", "work", status=state)
    approve = ("task", "approve", "work", "--by", "Fixture")
    verify = ("task", "verify", "work")
    report = ("report", "generate", "--type")
    verification = (*report, "verification", "--task", "work", "--format", "json")

    def evidence_state():
        data = json.loads(_run(root, *verification))
        return data["data"]["task"]["criteria"][0]["results"][0]["state"]

    assert evidence_state() == "missing"
    _run(root, *verify, code=5)
    assert evidence_state() == "skipped" and not sentinel.exists()
    submit("task", "update", "work", evidence=[
        {"criterion_id": "test", "revision": 1, "outcome": "passed", "note": "MANUAL_NOTE"}
    ])
    _run(root, *approve, code=4)
    _run(root, *verify, "--allow-commands", code=1)
    assert evidence_state() == "failed"
    _run(root, *approve, code=4)
    (root / "marker").touch()
    submit("task", "update", "work", objective="Record revised work")
    assert evidence_state() == "stale"
    _run(root, *approve, code=4)
    _run(root, *verify, "--allow-commands")
    assert evidence_state() == "passed"
    assert json.loads(_run(root, *verification))["data"]["task"]["approval_eligible"]
    _run(root, *approve)
    _run(root, *verify, "--allow-commands", code=4)
    for format in ("compact", "detailed"):
        assert "Keep data local" in _run(root, "handoff", "generate", "--format", format)
    before = {p: p.read_bytes() for p in (root / ".bridgesage").rglob("*.json")}
    for kind in ("implementation", "verification", "progress", "issues", "release", "handoff"):
        selection = ("--task", "work") if kind in ("implementation", "verification") else ()
        for format in ("markdown", "json"):
            output = _run(root, *report, kind, "--format", format, *selection)
            assert all(value not in output for value in (
                "PRIVATE_COMMAND_OUTPUT", "MANUAL_NOTE", sys.executable,
            ))
            if format == "json":
                data = json.loads(output)
                assert data["report_type"] == kind and data["schema_version"] == 1
            else:
                assert output.startswith(f"# {kind.capitalize()} report")
    output = tmp_path / "saved.json"
    args = (*report, "progress", "--format", "json", "--output", "saved.json")
    assert _run(root, *args) == ""
    saved = output.read_bytes()
    assert json.loads(saved)["data"]["approved_proportion"] == 0.5
    _run(root, *args, code=4)
    assert output.read_bytes() == saved
    assert sentinel.read_text() == "run\nrun\n"
    assert {p: p.read_bytes() for p in (root / ".bridgesage").rglob("*.json")} == before


def test_report_failures(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    args = ("report", "generate", "--type", "progress", "--format", "json")
    _run(root, *args, code=3)
    _run(root, "init", "--name", "Demo")
    _run(root, "report", "generate", "--type", "unsupported", "--format", "json", code=2)
    _run(root, *args[:-1], "text", code=2)
    _run(root, *args, "--task", "demo", code=2)
    _run(root, "report", "generate", "--type", "implementation", "--format", "json", code=2)
    _run(root, "report", "generate", "--type", "implementation", "--format", "json",
         "--task", "missing", code=3)
    _run(root, *args, "--output", "../escape.json", code=2)
    _run(root, *args, "--output", "project/.bridgesage/report.json", code=2)
    data = root / ".bridgesage/context.json"
    original = json.loads(data.read_bytes())
    data.write_text(json.dumps(dict(original, schema_version=2)), encoding="utf-8")
    _run(root, *args, code=6)
    data.write_text("{ invalid", encoding="utf-8")
    _run(root, *args, code=6)

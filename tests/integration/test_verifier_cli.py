import json
import sys
from pathlib import Path

from test_cli import run


def test_command_authorization_workflow(tmp_path):
    root = tmp_path / "demo"
    root.mkdir()
    run(tmp_path, "--project", "demo", "init", "--name", "Demo")
    script = (
        "import sys,pathlib; assert sys.argv[1:] == ['two words', 'a&b', '$x']; "
        "assert sys.stdin.read() == ''; "
        "pathlib.Path('sentinel').write_text('ok'); print('RAW_FIXTURE_OUTPUT')"
    )
    checks = [
        {"id": "file", "type": "file", "path": "input.txt"},
        {"id": "run", "type": "command", "cwd": ".",
         "argv": [str(Path(sys.executable).resolve()), "-c", script, "two words", "a&b", "$x"]},
    ]

    def submit(action, *args, **fields):
        (root / "input.json").write_text(json.dumps(dict(schema_version=1, **fields)), encoding="utf-8")
        return run(root, "task", action, *args, "--file", "input.json")

    submit("create", id="demo", title="Test", objective="Verify",
           criteria=[dict(id="check", description="Check", required=True, checks=checks)])
    for state in ("ready", "in progress", "implemented", "under review"):
        submit("update", "demo", status=state)
    assert json.loads(run(root, "task", "show", "demo"))["criteria"][0]["checks"] == checks
    run(root, "status")
    run(root, "handoff", "generate", "--format", "compact")
    sentinel = root / "sentinel"
    assert not sentinel.exists()
    verify = ("task", "verify", "demo")
    approve = ("task", "approve", "demo", "--by", "Fixture")
    run(root, *verify, code=5)
    assert not sentinel.exists()
    run(root, *approve, code=4)
    run(root, *verify, "--allow-commands", code=1)
    assert sentinel.read_text() == "ok"
    (root / "input.txt").touch()
    run(root, *verify, "--allow-commands")
    sentinel.unlink()
    run(root, *verify, code=5)
    assert not sentinel.exists()
    run(root, *approve, code=4)
    results = json.loads(run(tmp_path, "--project", "demo", *verify, "--allow-commands"))
    assert [result["outcome"] for result in results] == ["passed", "passed"]
    detail = run(root, "handoff", "generate", "--format", "detailed")
    assert "Automated check" in detail and "RAW_FIXTURE_OUTPUT" not in detail
    approved = json.loads(run(root, *approve))
    assert approved["status"] == "approved"
    assert "RAW_FIXTURE_OUTPUT" not in json.dumps(approved["evidence"])
    run(root, *verify, "--allow-commands", code=4)

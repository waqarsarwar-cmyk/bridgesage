import json
import os

import pytest

from bridgesage import reports
from bridgesage.application import initialize
from bridgesage.errors import InvalidInput, MissingProject

from test_handoff import populated  # Reuse the full lifecycle fixture.


@pytest.mark.parametrize("kind", reports.REPORT_TYPES)
def test_empty_project(tmp_path, kind):
    initialize(tmp_path, "Empty")
    if kind in ("implementation", "verification"):
        with pytest.raises(MissingProject):
            reports.collect_report(tmp_path, kind, "absent")
        return
    report = reports.collect_report(tmp_path, kind)
    data = json.loads(reports.render_report(report, "json"))
    markdown = reports.render_report(report, "markdown")
    assert data["project"]["name"] == "Empty"
    assert "Review before sharing" in markdown
    if kind == "progress":
        assert data["data"]["approved_proportion"] is None
        assert all(count == 0 for count in data["data"]["counts"].values())


@pytest.mark.parametrize("kind", reports.REPORT_TYPES)
def test_populated_formats(populated, kind, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("report generation must not execute a command")

    monkeypatch.setattr("subprocess.Popen", forbidden)
    before = {p: p.read_bytes() for p in populated.rglob("*.json")}
    report = reports.collect_report(
        populated, kind, "review" if kind in ("implementation", "verification") else None
    )
    markdown = reports.render_report(report, "markdown")
    raw = reports.render_report(report, "json")
    data = json.loads(raw)
    assert data["schema_version"] == 1 and data["report_type"] == kind
    assert "Review before sharing" in data["review_before_sharing"]
    assert "計画 &#91;Demo&#93;" in markdown
    assert "PRIVATE RAW OUTPUT" not in raw + markdown
    assert str(populated) not in raw + markdown
    assert reports.render_report(reports.collect_report(
        populated, kind, "review" if kind in ("implementation", "verification") else None
    ), "json") == raw
    assert {p: p.read_bytes() for p in populated.rglob("*.json")} == before

    body = data["data"]
    if kind in ("implementation", "verification"):
        assert body["task"]["status"] == "under review"
        assert [e["stale"] for e in body["task"]["evidence_history"]] == [True, False]
        assert body["task"]["approval_eligible"]
        assert ("scope" in body["task"]) == (kind == "implementation")
    if kind == "progress":
        assert body["total"] == 10 and len(body["counts"]) == 9
        assert body["counts"]["in progress"] == 2
        assert body["counts"]["implemented"] == body["counts"]["approved"] == 1
        assert body["approved_proportion"] == 0.1
        assert {item["task_id"] for item in body["next_actions"]} == {
            "active-one", "active-two", "done", "review",
        }
    if kind == "issues":
        assert any(i["kind"] == "blocker" and i["source"] == "recorded" for i in body["issues"])
        assert any(i["kind"] == "rejection" for i in body["issues"])
        assert any(i["kind"] == "unresolved_dependencies" for i in body["issues"])
    if kind == "release":
        assert body["release_readiness"] == "unestablished"
        assert [task["id"] for task in body["approved_work"]] == ["approved"]
        assert "Separate publication authorization required" in markdown
    if kind == "handoff":
        assert "Offline only" in body["context"]["constraints"]
        assert body["decisions"][0]["text"] == "Retain local data"
        assert len(body["tasks"]) == 10


@pytest.mark.parametrize("kind,task", [
    ("implementation", None), ("verification", "../bad"),
    ("progress", "example"), ("unsupported", None),
])
def test_invalid_selection(tmp_path, kind, task):
    with pytest.raises(InvalidInput):
        reports.collect_report(tmp_path, kind, task)


def test_publish_failure(tmp_path, monkeypatch, capsys):
    from bridgesage.cli import main

    initialize(tmp_path, "Demo")
    record = tmp_path / ".bridgesage/project.json"
    before = record.read_bytes()
    output = tmp_path / "report.md"

    def fail(source, target):
        raise PermissionError("simulated")

    monkeypatch.setattr(os, "link", fail)
    assert main(["--project", str(tmp_path), "report", "generate", "--type", "progress",
                 "--format", "markdown", "--output", str(output)]) == 6
    assert "could not write" in capsys.readouterr().err
    assert not output.exists() and not list(tmp_path.glob(".bridgesage-init-*"))
    assert record.read_bytes() == before

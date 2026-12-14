from dataclasses import replace

import pytest

from bridgesage import context, handoff, tasks
from bridgesage.application import initialize


def test_empty_project(tmp_path):
    initialize(tmp_path, "Empty")
    snapshot = handoff.collect_handoff(tmp_path)
    for format in ("compact", "detailed"):
        rendered = handoff.render_handoff(snapshot, format)
        assert f"# Empty — {format} handoff" in rendered
        assert "No recorded next action" in rendered
        assert "None recorded." in rendered
        assert ".bridgesage/context.json" in rendered
        assert "Review before sharing" in rendered
        assert str(tmp_path) not in rendered


@pytest.fixture
def populated(tmp_path):
    initialize(tmp_path, "計画 [Demo]")
    context.update_context(tmp_path, {"schema_version": 1, "description": "Local project"})
    context.update_context(tmp_path, {
        "schema_version": 1, "status": "Active", "objectives": ["Deliver work"],
        "requirements": ["Use local files"], "constraints": ["Offline only"],
    })
    date = "2026-12-14T01:00:00Z"
    context.add_decision(tmp_path, {
        "schema_version": 1, "id": "2fc60b0f-af4c-463b-8ad6-d535fd924981",
        "text": "Retain local data", "rationale": "Privacy first", "date": date,
        "approval": {"reviewer": "Reviewer", "time": date, "revision": 1,
                     "decision": "approved", "rationale": "Meets the scope"},
    })
    states = {
        "active-one": ["ready", "in progress"],
        "active-two": ["ready", "in progress"],
        "review": ["ready", "in progress", "implemented", "under review"],
        "done": ["ready", "in progress", "implemented"],
        "approved": ["ready", "in progress", "implemented", "under review"],
        "rejected": ["ready", "in progress", "implemented", "under review"],
        "deferred": ["deferred"],
        "pending": [],
        "ready": ["ready"],
        "blocked": ["ready", "blocked"],
    }
    ids = ["pending", *[key for key in states if key != "pending"]]
    for task_id in ids:
        dependencies = ["pending"] if task_id in {"ready", "blocked"} else []
        tasks.create_task(tmp_path, {
            "schema_version": 1, "id": task_id, "title": task_id, "objective": "Objective",
            "scope": ["Scoped work"], "out_of_scope": ["Out of scope item"],
            "dependencies": dependencies, "next_step": f"Work on {task_id}",
            "criteria": [{"id": "check", "description": "Check output", "required": False}],
            "blockers": ["Power unavailable"] if task_id == "blocked" else [],
        })
        for state in states[task_id]:
            tasks.update_task(tmp_path, task_id, {"schema_version": 1, "status": state})
    tasks.review_task(tmp_path, "approved", reviewer="Reviewer")
    tasks.review_task(tmp_path, "rejected", reviewer="Reviewer", reason="Rework detail")
    for revision in (1, 2):
        if revision == 2:
            tasks.update_task(tmp_path, "review", {"schema_version": 1, "objective": "Revised work"})
        tasks.update_task(tmp_path, "review", {"schema_version": 1, "evidence": [{
            "criterion_id": "check", "revision": revision, "outcome": "passed",
            "note": "PRIVATE RAW OUTPUT",
        }]})
    return tmp_path


def test_populated_formats(populated):
    snapshot = handoff.collect_handoff(populated)
    detail = handoff.render_handoff(snapshot, "detailed")
    compact = handoff.render_handoff(snapshot, "compact")
    assert len(compact) < len(detail)
    assert "Compact view summarizes" in compact
    for rendered in (compact, detail):
        assert "計画 &#91;Demo&#93;" in rendered
        assert all(value in rendered for value in (
            "Deliver work", "Use local files", "Offline only", "Active", "Retain local data",
            "Privacy first", "Power unavailable", "Awaiting dependency approval: `pending`",
            "implemented (awaiting review)", "under review", "approved", "rejected", "deferred",
        ))
        actions = rendered.split("## Next actions")[1].split("## Current work")[0]
        assert "`active-one`" in actions and "`active-two`" in actions
        assert "`ready`" not in actions and "`blocked`" not in actions
        assert "PRIVATE RAW OUTPUT" not in rendered
    for value in ("Scoped work", "Out of scope item", "current revision 2", "stale revision 1",
                  "missing current evidence", "Manual declaration", "Rework detail",
                  ".bridgesage/tasks/rejected.json"):
        assert value in detail
    assert compact == handoff.render_handoff(snapshot, "compact")


def test_record_text_cannot_create_markdown_structure(populated):
    snapshot = handoff.collect_handoff(populated)
    # Model validation normally rejects line breaks. The renderer also safely handles
    # multiline data passed directly by a client of the rendering API.
    task = replace(snapshot.tasks[0], title="placeholder")
    object.__setattr__(task, "title", "Unicode café\n```sh\n# <script> [x](https://example.invalid)")
    snapshot = replace(snapshot, tasks=(task,))
    result = handoff.render_handoff(snapshot, "detailed")
    assert "Unicode café ⏎ &#96;&#96;&#96;sh" in result
    assert all(value not in result for value in ("```sh", "<script>", "[x](", "https://example"))


def test_blocked_only_has_no_next_action(populated):
    snapshot = handoff.collect_handoff(populated)
    snapshot = replace(snapshot, tasks=tuple(
        task for task in snapshot.tasks if task.id in ("pending", "blocked", "ready")
    ))
    result = handoff.render_handoff(snapshot, "compact")
    assert "No recorded next action" in result
    assert "Blocker: Power unavailable" in result

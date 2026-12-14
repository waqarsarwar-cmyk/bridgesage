from itertools import product
from pathlib import Path

import pytest

from bridgesage.application import initialize
from bridgesage.errors import Conflict, InvalidInput, StorageError
from bridgesage.models import TASK_STATUSES
from bridgesage.tasks import create_task, get_task, update_task, validate_transition


EDGES = {
    ("pending", "ready"), ("pending", "deferred"),
    ("ready", "in progress"), ("ready", "blocked"), ("ready", "deferred"),
    ("in progress", "implemented"), ("in progress", "blocked"), ("in progress", "deferred"),
    ("blocked", "ready"), ("blocked", "in progress"), ("blocked", "deferred"),
    ("implemented", "under review"), ("implemented", "in progress"),
    ("under review", "approved"), ("under review", "rejected"), ("under review", "in progress"),
    ("rejected", "in progress"), ("rejected", "deferred"),
    ("deferred", "pending"), ("deferred", "ready"),
}


@pytest.mark.parametrize("current,target", list(product(TASK_STATUSES, repeat=2)))
def test_lifecycle_matrix(current, target):
    if (current, target) in EDGES:
        validate_transition(current, target, review=True)
    else:
        with pytest.raises(Conflict):
            validate_transition(current, target, review=True)


@pytest.fixture
def workspace(tmp_path):
    initialize(tmp_path, "Test")
    return tmp_path


def create(root, id="first", **kwargs):
    return create_task(root, {"schema_version": 1, "id": id, "title": "First",
                              "objective": "Complete", **kwargs})


@pytest.mark.parametrize("dependencies", [["missing"], ["first"], ["second", "second"]])
def test_invalid_dependencies(workspace, dependencies):
    create(workspace, "second")
    with pytest.raises(InvalidInput):
        create(workspace, dependencies=dependencies)
    assert not (workspace / ".bridgesage/tasks/first.json").exists()


def test_cycle_update_preserves_record(workspace):
    create(workspace)
    create(workspace, "second", dependencies=["first"])
    path = workspace / ".bridgesage/tasks/first.json"
    before = path.read_bytes()
    with pytest.raises(InvalidInput, match="cycle"):
        update_task(workspace, "first", {"schema_version": 1, "dependencies": ["second"]})
    assert path.read_bytes() == before


def test_dependency_update_cannot_bypass_start_gate(workspace):
    create(workspace)
    create(workspace, "second")
    update_task(workspace, "first", {"schema_version": 1, "status": "ready"})
    update_task(workspace, "first", {"schema_version": 1, "status": "in progress"})
    with pytest.raises(Conflict, match="second"):
        update_task(workspace, "first", {"schema_version": 1, "dependencies": ["second"],
                                        "status": "blocked"})
    assert get_task(workspace, "first").status == "in progress"


def test_failed_replacement_preserves_bytes(workspace, monkeypatch):
    create(workspace)
    path = workspace / ".bridgesage/tasks/first.json"
    before = path.read_bytes()

    def fail(self, target):
        raise PermissionError("simulated")

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(StorageError):
        update_task(workspace, "first", {"schema_version": 1, "title": "Changed"})
    assert path.read_bytes() == before
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize("extra", [
    {"status": "approved"}, {"approval": {}}, {"revision": 2},
    {"schema_version": True}, {"criteria": [{"id": "x", "description": "X", "required": 1}]},
    {"criteria": [{"id": "x", "description": "X", "required": True}] * 2},
    {"next_step": None}, {"scope": "bad"}, {"evidence": []}, {"id": "con"},
    {"id": "../outside"}, {"id": "UPPER"},
])
def test_invalid_create(workspace, extra):
    data = {"schema_version": 1, "id": "new", "title": "A", "objective": "B", **extra}
    with pytest.raises(InvalidInput):
        create_task(workspace, data)
    assert not list((workspace / ".bridgesage/tasks").iterdir())

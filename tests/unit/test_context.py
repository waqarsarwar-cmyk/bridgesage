from pathlib import Path

import pytest

from bridgesage.application import initialize
from bridgesage.context import get_context, update_context
from bridgesage.errors import StorageError


def test_context_retrieval(tmp_path):
    project = initialize(tmp_path, "Demo")
    snapshot = get_context(tmp_path)
    assert snapshot.project == project
    assert snapshot.context.status == "initialized"
    assert snapshot.decisions == []


def test_failed_replacement_preserves_context(tmp_path, monkeypatch):
    initialize(tmp_path, "Demo")
    record = tmp_path / ".bridgesage/context.json"
    before = record.read_bytes()

    def refuse_replace(self, target):
        raise PermissionError

    monkeypatch.setattr(Path, "replace", refuse_replace)
    with pytest.raises(StorageError):
        update_context(tmp_path, {"schema_version": 1, "status": "Ready"})
    assert record.read_bytes() == before
    assert not list(record.parent.glob(".bridgesage-init-*"))

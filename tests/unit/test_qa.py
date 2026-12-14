"""Regression checks for local record integrity and safe publication."""

import json
import os
import sys
from pathlib import Path

import pytest

from bridgesage import storage, tasks, verifier
from bridgesage.application import initialize
from bridgesage.errors import Conflict, InvalidInput, StorageError
from bridgesage.models import Context, validate_utc


@pytest.mark.parametrize("value", ["2026-01-01\n00:00:00Z", "2026-01-01T12:34:00+00:60"])
def test_timestamp_rejects_invalid_or_non_utc(value):
    with pytest.raises(ValueError):
        validate_utc(value)


def test_json_read_and_write_limits(tmp_path):
    initialize(tmp_path, "QA")
    path = tmp_path / ".bridgesage/context.json"
    before = path.read_bytes()
    data = json.loads(before)
    data["status"] = "a" * (8 * 1024 * 1024)
    source = tmp_path / "large.json"
    source.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(InvalidInput):
        storage.read_input(source)
    with pytest.raises(StorageError):
        storage.replace_record(tmp_path, Context(**data))
    assert path.read_bytes() == before
    path.write_bytes(source.read_bytes())
    with pytest.raises(StorageError):
        storage.load_record(tmp_path, Context)


def test_export_race_preserves_other_writer(tmp_path, monkeypatch):
    destination = tmp_path / "report.md"
    link = os.link

    def concurrent_create(source, target):
        destination.write_bytes(b"first writer")
        link(source, target)

    monkeypatch.setattr(os, "link", concurrent_create)
    with pytest.raises(Conflict):
        storage.write_export(destination, "second writer")
    assert destination.read_bytes() == b"first writer"
    assert list(tmp_path.iterdir()) == [destination]


def test_unsupported_links_cleanup(tmp_path, monkeypatch):
    def unsupported(*args):
        raise OSError("unsupported")

    monkeypatch.setattr(os, "link", unsupported)
    with pytest.raises(StorageError):
        storage.write_export(tmp_path / "export", "data")
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(os.name != "nt", reason="Windows path semantics")
@pytest.mark.parametrize("unc", [
    r"\\server\share\demo", r"\\?\C:\demo", r"\\.\C:\demo", r"\\?\UNC\server\share\demo",
    "//server/share/demo", "//?/C:/demo", "//./C:/demo",
])
def test_reject_network_and_device_paths_without_io(unc):
    with pytest.raises(InvalidInput):
        storage._absolute(Path(unc))


@pytest.mark.parametrize("change", [
    {"exit_code": 1}, {"exit_code": None}, {"signature": None}, {"commit": "invalid"},
])
def test_inconsistent_automated_pass_rejected(tmp_path, change):
    initialize(tmp_path, "QA")
    check = dict(id="test", type="command", cwd=".",
                 argv=[str(Path(sys.executable).resolve()), "-I", "-c", "pass"])
    tasks.create_task(tmp_path, dict(schema_version=1, id="qa", title="Check", objective="Check",
                      criteria=[dict(id="c", description="Check", required=True, checks=[check])]))
    assert verifier.verify_task(tmp_path, "qa", allow_commands=True)[0] == 0
    path = tmp_path / ".bridgesage/tasks/qa.json"
    record = json.loads(path.read_bytes())
    record["evidence"][0].update(change)
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(StorageError):
        tasks.get_task(tmp_path, "qa")


def test_missing_history_cannot_claim_approval(tmp_path):
    initialize(tmp_path, "QA")
    tasks.create_task(tmp_path, dict(schema_version=1, id="qa", title="Check", objective="Check"))
    path = tmp_path / ".bridgesage/tasks/qa.json"
    record = json.loads(path.read_bytes())
    record["review_history"] = [dict(reviewer="Fixture", time=record["created_at"],
                                     revision=1, decision="approved", rationale="")]
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(StorageError):
        tasks.get_task(tmp_path, "qa")

"""Explicit local checks. Child output is drained and discarded, never published."""

import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from . import checks, storage, tasks
from .errors import Conflict, InvalidInput, StorageError
from .models import Task

OUTPUT_LIMIT = 16 * 1024
CONFIG_LIMIT = 1024 * 1024


def _peek_windows(fd: int) -> int:
    # Python 3.11 lacks os.set_blocking for Windows pipes.
    import ctypes
    import msvcrt

    available = ctypes.c_ulong()
    handle = ctypes.c_void_p(msvcrt.get_osfhandle(fd))
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    if not kernel.PeekNamedPipe(handle, None, 0, None, ctypes.byref(available), None):
        if ctypes.get_last_error() == 109:  # Broken pipe, writer closed.
            return -1
        raise OSError("pipe read failed")
    return available.value


def _drain(child: subprocess.Popen, timeout: float, result: dict) -> bool:
    """Poll each pipe fairly, with bounded memory and bounded post-exit drain."""
    pipes = {"stdout": child.stdout.fileno(), "stderr": child.stderr.fileno()}
    peek = os.name == "nt" and sys.version_info < (3, 12)
    if not peek:
        for fd in pipes.values():
            os.set_blocking(fd, False)
    deadline = time.monotonic() + timeout
    finished = None
    while pipes or child.poll() is None:
        now = time.monotonic()
        if child.poll() is None:
            if now >= deadline:
                child.kill()
                child.wait(timeout=2)
                return False
        elif finished is None:
            finished = now
        elif now - finished > 0.25:
            for name in pipes:
                result[name + "_truncated"] = True
            break
        progress = False
        for name, fd in list(pipes.items()):
            size = _peek_windows(fd) if peek else 8192
            if size == 0:
                continue
            try:
                chunk = os.read(fd, min(size, 8192)) if size > 0 else b""
            except BlockingIOError:
                continue
            if not chunk:
                del pipes[name]
                continue
            progress = True
            count = result[name + "_bytes"] + len(chunk)
            result[name + "_bytes"] = min(OUTPUT_LIMIT, count)
            if count > OUTPUT_LIMIT:
                result[name + "_truncated"] = True
        if not progress:
            time.sleep(0.005)
    return True


def _command(check: dict, cwd: Path, result: dict) -> tuple[str, str]:
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR") if k in os.environ}
    try:
        child = subprocess.Popen(
            check["argv"], executable=check["argv"][0], cwd=cwd, env=env,
            shell=False, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, close_fds=True, bufsize=0,
        )
    except (OSError, ValueError, OverflowError):
        return "failed", "launch failed"
    try:
        completed = _drain(child, check.get("timeout", 30), result)
        result["exit_code"] = child.returncode
        if not completed:
            return "failed", "timeout"
        if child.returncode:
            return "failed", "nonzero exit"
        return "passed", "exit zero"
    finally:
        child.stdout.close()
        child.stderr.close()
        if child.poll() is None:
            child.kill()
            child.wait(timeout=2)


def _config(check: dict, path: Path) -> tuple[str, str]:
    with path.open("rb") as stream:
        raw = stream.read(CONFIG_LIMIT + 1)
    if len(raw) > CONFIG_LIMIT:
        return "failed", "configuration too large"
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=storage._unique_fields,
                           parse_constant=storage._invalid_constant)
    except (ValueError, RecursionError):
        return "failed", "malformed JSON"
    for key in check["keys"]:
        if not isinstance(value, dict) or key not in value:
            return "failed", "missing key"
        value = value[key]
    if type(value) is type(check["expected"]) and value == check["expected"]:
        return "passed", "value matches"
    return "failed", "value mismatch"


def _execute(root: Path, check: dict, result: dict, allow: bool) -> tuple[str, str]:
    kind = check["type"]
    if kind == "command" and not allow:
        return "skipped", "command authorization required"
    try:
        path = checks.target(root, check)
    except FileNotFoundError:
        return "failed", "missing working directory" if kind == "command" else "missing file"
    try:
        result["signature"] = checks.signature(root, check)
    except FileNotFoundError:
        return "failed", "launch failed"
    if kind == "command":
        return _command(check, path, result)
    if kind == "config":
        return _config(check, path)
    return "passed", "regular file present"


def _preflight(root: Path, task: Task) -> None:
    for criterion in task.criteria:
        for check in criterion.get("checks", []):
            try:
                checks.signature(root, check)
            except FileNotFoundError:
                continue  # Missing inputs get individual failure results.
            except (StorageError, OSError, ValueError) as exc:
                raise InvalidInput("unsafe or inaccessible verification path") from exc


def verify_task(root: Path, task_id: str, *, allow_commands: bool = False) -> tuple[int, list[dict]]:
    baseline = tasks.get_task(root, task_id, refresh=False)
    task = replace(baseline, evidence=[dict(entry) for entry in baseline.evidence])
    tasks.mark_stale(root, task)
    if task.status == "approved":
        raise Conflict("approved tasks are immutable")
    _preflight(root, task)
    commit = checks.git_commit(root)
    results = []
    evidence = []
    denied = False
    for criterion in task.criteria:
        cid = criterion["id"]
        if not criterion.get("checks"):
            latest = task.latest(cid)
            results.append({"criterion_id": cid, "type": "manual",
                            "outcome": latest["outcome"] if latest else "unverified"})
        for check in criterion.get("checks", []):
            kind = check["type"]
            result = dict(type="automated", criterion_id=cid, check_id=check["id"],
                          check_type=kind, revision=task.revision, commit=commit,
                          expected={"file": "regular file", "config": "configured typed value",
                                    "command": "exit zero"}[kind],
                          signature=None, stale=False, exit_code=None, stdout_bytes=0, stderr_bytes=0,
                          stdout_truncated=False, stderr_truncated=False)
            try:
                outcome, observed = _execute(root, check, result, allow_commands is True)
            except (OSError, subprocess.TimeoutExpired) as exc:
                raise StorageError("verification input or process I/O failed") from exc
            result.update(outcome=outcome, observed=observed, recorded_at=datetime.now(UTC).isoformat())
            denied |= outcome == "skipped"
            evidence.append(result)
            results.append(result)

    if tasks.get_task(root, task_id, refresh=False) != baseline:
        raise Conflict("task changed during verification. Discarded results")
    if evidence:
        updated = replace(task, evidence=[*task.evidence, *evidence],
                          updated_at=datetime.now(UTC).isoformat())
        tasks.mark_stale(root, updated)
        storage.store_task(root, updated, replace=True)
    else:
        updated = task
    return (5 if denied else int(bool(updated.unmet_criteria()))), results

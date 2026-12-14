"""Validation and non-executing freshness checks shared by tasks and verification."""

import math
import os
import re
from pathlib import Path, PureWindowsPath

from .errors import InvalidInput, StorageError
from .storage_paths import checked_path

SHELLS = {
    "cmd", "command", "powershell", "powershell_ise", "pwsh", "sh", "bash", "dash",
    "zsh", "ksh", "fish", "csh", "tcsh", "ash", "wsl", "wslhost", "msys2_shell",
    "busybox", "env", "cscript", "wscript", "mshta", "nu", "git-bash", "git-cmd",
}
FIELDS = {
    "file": {"id", "type", "path"},
    "config": {"id", "type", "path", "keys", "expected"},
    "command": {"id", "type", "argv", "cwd"},
}


def relative(value: str) -> Path:
    if (not isinstance(value, str) or not value.isprintable() or not value.strip()
            or PureWindowsPath(value).anchor or "\\" in value or ":" in value):
        raise ValueError("expected a project-relative path with forward slashes")
    if value != "." and any(
        part in ("", ".", "..") or part.endswith((" ", "."))
        or re.search(r'[<>"|?*]', part)
        or re.fullmatch(r"(?i:con|conin\$|conout\$|aux|prn|nul|(?:com|lpt)[0-9¹²³]) *(?:\..*)?", part)
        for part in value.split("/")
    ):
        raise ValueError("unsafe check path")
    return Path(value)


def executable(value: str) -> Path:
    path = Path(value)
    name = PureWindowsPath(value).name.casefold()
    if (not path.is_absolute() or value.replace("\\", "/").startswith("//") or ".." in path.parts
            or not value.isprintable() or ":" in value[len(path.drive):]
            or any(part.endswith((" ", ".")) for part in path.parts)
            or (os.name == "nt" and ("~" in name or not re.fullmatch("[A-Za-z]:", path.drive)))
            or name.split(".")[0] in SHELLS or name.endswith((".bat", ".cmd", ".com", ".ps1"))
            or (os.name == "nt" and path.suffix.casefold() != ".exe")):
        raise ValueError("use an absolute local executable path, without shell or batch launchers")
    return path


def validate_check(check: dict) -> None:
    if not isinstance(check, dict) or not isinstance(check.get("type"), str):
        raise ValueError("invalid check object")
    kind = check["type"]
    fields = set(check) - ({"timeout"} if kind == "command" else set())
    if kind not in FIELDS or fields != FIELDS[kind]:
        raise ValueError("unknown check type or invalid check fields")
    if kind == "command":
        argv = check["argv"]
        if (not isinstance(argv, list) or not argv or not all(
                isinstance(arg, str) and "\x00" not in arg and arg.isprintable() for arg in argv)):
            raise ValueError("expected printable command arguments")
        executable(argv[0])
        relative(check["cwd"])
        timeout = check.get("timeout", 30)
        if type(timeout) not in (float, int) or not 0 < timeout <= 300:
            raise ValueError("timeout must be positive and at most 300 seconds")
    else:
        if relative(check["path"]) == Path("."):
            raise ValueError("expected a file path")
        if kind == "config":
            keys = check["keys"]
            if not isinstance(keys, list) or not keys or not all(
                isinstance(key, str) and key.strip() and key.isprintable() for key in keys
            ):
                raise ValueError("expected a nonempty list of JSON object keys")
            value = check["expected"]
            if (type(value) not in (str, bool, int, float, type(None))
                    or isinstance(value, float) and not math.isfinite(value)
                    or isinstance(value, str) and not value.isprintable()):
                raise ValueError("expected a finite JSON scalar")


def target(root: Path, check: dict) -> Path:
    command = check["type"] == "command"
    path = root.absolute() / relative(check["cwd" if command else "path"])
    checked_path(path, directory=command)
    return path


def signature(root: Path, check: dict) -> str:
    path = target(root, check)
    if check["type"] == "command":
        path = executable(check["argv"][0])
        checked_path(path)
    info = path.lstat()
    return f"{info.st_dev}:{info.st_ino}:{info.st_size}:{info.st_mtime_ns}:{info.st_ctime_ns}"


def git_commit(root: Path) -> str | None:
    """Best effort local metadata lookup without launching Git or following gitdir links."""
    def read(name: str, limit: int = 4096) -> str:
        path = root.absolute() / ".git" / relative(name)
        checked_path(path)
        with path.open("rb") as stream:
            return stream.read(limit).decode("ascii").strip()

    try:
        head = read("HEAD")
        if head.startswith("ref: refs/"):
            ref = head[5:]
            try:
                head = read(ref)
            except FileNotFoundError:
                for line in read("packed-refs", 1048576).splitlines():
                    if line.partition(" ")[2] == ref:
                        head = line.partition(" ")[0]
                        break
        if re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", head):
            return head
    except (OSError, ValueError, InvalidInput, StorageError):
        pass
    return None

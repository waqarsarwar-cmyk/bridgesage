"""Shared local path checks for storage and verification."""

import stat
from pathlib import Path

from .errors import StorageError


def _check_link(path: Path) -> int:
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise StorageError("unsafe link or reparse point in project path")
    return info.st_mode


def checked_path(path: Path, *, directory: bool = False) -> None:
    for parent in reversed(path.parents):
        if not stat.S_ISDIR(_check_link(parent)):
            raise StorageError("invalid path component")
    mode = _check_link(path)
    if not (stat.S_ISDIR(mode) if directory else stat.S_ISREG(mode)):
        raise StorageError("expected a regular file or working directory")

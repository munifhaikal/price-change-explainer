"""Safe file access: only expected file types, a size limit, and clear errors.

The legacy files are read only. Nothing in this project opens them for writing.
"""
from __future__ import annotations

from pathlib import Path

ALLOWED_SUFFIXES = {".csv", ".txt", ".xlsx"}
MAX_BYTES = 20 * 1024 * 1024  # 20 MB: the real files are under 100 KB


class UnsafeFileError(Exception):
    """Raised when a file is the wrong type, too big or cannot be read."""


def check_file(path: Path) -> Path:
    path = Path(path)
    if path.suffix.lower() not in ALLOWED_SUFFIXES:
        raise UnsafeFileError(f"{path.name}: file type {path.suffix or '(none)'} is not accepted")
    if not path.is_file():
        raise UnsafeFileError(f"{path.name}: not found")
    size = path.stat().st_size
    if size > MAX_BYTES:
        raise UnsafeFileError(f"{path.name}: {size} bytes is above the {MAX_BYTES} byte limit")
    if path.name.startswith("~$"):
        raise UnsafeFileError(f"{path.name}: Excel lock file, not a workbook")
    return path


def read_text(path: Path) -> str:
    """Read a text export. SAP writes ANSI; fall back from UTF-8 to cp1252 without crashing."""
    path = check_file(path)
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")  # never fails; odd characters are kept, not dropped

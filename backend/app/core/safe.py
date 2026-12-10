"""Filesystem safety helpers: filename sanitising, containment checks, IDs."""

from __future__ import annotations

import re
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

from .errors import UnsafePath

_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{5,63}$")
_BAD_CHARS = re.compile(r'[\x00-\x1f<>:"/\\|?*  ]')
_WINDOWS_RESERVED = {
    "con", "prn", "aux", "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}


def new_id(prefix: str = "") -> str:
    """Collision-safe, filesystem-safe identifier (e.g. ``gen-3f2a9c1b7d4e``)."""
    short = uuid.uuid4().hex[:12]
    return f"{prefix}-{short}" if prefix else short


def is_valid_id(value: str) -> bool:
    return bool(_ID_RE.match(value or ""))


def require_id(value: str) -> str:
    if not is_valid_id(value):
        raise UnsafePath("Invalid identifier.", hint="Identifiers are lowercase letters, digits, '-' and '_'.")
    return value


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def attachment_header(filename: str) -> str:
    """``Content-Disposition`` value for a download.

    HTTP headers are Latin-1 only, so a Khmer (or any non-ASCII) name has to be percent-encoded (RFC 5987).
    """
    encoded = quote(filename)
    if encoded == filename:
        return f'attachment; filename="{filename}"'
    return f"attachment; filename*=utf-8''{encoded}"


def sanitize_filename(name: str, *, default: str = "file", max_len: int = 80) -> str:
    """Return a filename that is safe on macOS, Windows and Linux.

    Unicode letters (including Khmer) are preserved; only control characters, path separators
    and characters illegal on common filesystems are replaced.
    """
    name = unicodedata.normalize("NFC", name or "").strip()
    name = name.replace("\\", "/").split("/")[-1]  # drop any directory component
    name = _BAD_CHARS.sub("_", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    if not name or set(name) <= {"_", "."}:
        name = default
    stem, dot, ext = name.rpartition(".")
    base = stem if dot else name
    if base.lower() in _WINDOWS_RESERVED:
        name = f"_{name}"
    if len(name) > max_len:
        if dot and len(ext) <= 8:
            name = f"{stem[: max_len - len(ext) - 1]}.{ext}"
        else:
            name = name[:max_len]
    return name


def sanitize_stem(name: str, *, default: str = "untitled", max_len: int = 60) -> str:
    """Sanitise a name that will be used as a folder name or file stem (no extension handling)."""
    return sanitize_filename(name, default=default, max_len=max_len).strip(". ") or default


def is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (ValueError, OSError):
        return False


def safe_join(root: Path, *parts: str) -> Path:
    """Join ``parts`` under ``root`` and refuse anything that escapes it (``..``, symlinks, absolutes)."""
    root = root.resolve()
    candidate = root.joinpath(*parts)
    resolved = candidate.resolve()
    if resolved != root and root not in resolved.parents:
        raise UnsafePath("Path escapes the managed storage directory.",
                         hint="Use a plain name without '..' or absolute paths.")
    return resolved


def unique_path(path: Path) -> Path:
    """Return ``path`` or ``path-2``, ``path-3`` … so existing files are never silently overwritten."""
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    for i in range(2, 10_000):
        cand = path.with_name(f"{stem}-{i}{suffix}")
        if not cand.exists():
            return cand
    raise UnsafePath("Could not find a free filename.")

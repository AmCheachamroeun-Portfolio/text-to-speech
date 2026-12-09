"""Atomic, locked JSON persistence. This is the app's only "database": plain JSON files."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any, TypeVar

from filelock import FileLock
from pydantic import BaseModel, ValidationError

M = TypeVar("M", bound=BaseModel)

_lock_dir: Path | None = None
_thread_locks: dict[str, threading.RLock] = {}
_thread_locks_guard = threading.Lock()


class CorruptMetadata(Exception):
    def __init__(self, path: Path, reason: str) -> None:
        super().__init__(f"Corrupt metadata at {path.name}: {reason}")
        self.path = path
        self.reason = reason


def configure_lock_dir(path: Path) -> None:
    global _lock_dir
    path.mkdir(parents=True, exist_ok=True)
    _lock_dir = path


def _lock_for(path: Path) -> tuple[threading.RLock, FileLock | None]:
    key = str(path.resolve())
    with _thread_locks_guard:
        tlock = _thread_locks.setdefault(key, threading.RLock())
    flock = None
    if _lock_dir is not None:
        digest = hashlib.sha1(key.encode("utf-8")).hexdigest()[:20]
        flock = FileLock(str(_lock_dir / f"{digest}.lock"), timeout=30)
    return tlock, flock


def write_json_atomic(path: Path, data: Any) -> None:
    """Write JSON via temp file + fsync + ``os.replace`` so readers never see a half-written file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = data.model_dump(mode="json") if isinstance(data, BaseModel) else data
    text = json.dumps(payload, ensure_ascii=False, indent=2)  # ensure_ascii=False keeps Khmer readable
    tlock, flock = _lock_for(path)
    with tlock:
        ctx = flock if flock is not None else _Null()
        with ctx:
            fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(text)
                    fh.flush()
                    os.fsync(fh.fileno())
                os.replace(tmp, path)
            except BaseException:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise


class _Null:
    def __enter__(self) -> None:
        return None

    def __exit__(self, *exc: object) -> None:
        return None


def read_json(path: Path) -> Any:
    path = Path(path)
    tlock, flock = _lock_for(path)
    with tlock:
        ctx = flock if flock is not None else _Null()
        with ctx:
            try:
                raw = path.read_text(encoding="utf-8")
            except FileNotFoundError:
                raise
            except (OSError, UnicodeDecodeError) as exc:
                raise CorruptMetadata(path, str(exc)) from exc
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise CorruptMetadata(path, f"invalid JSON ({exc.msg} at line {exc.lineno})") from exc


def read_model(path: Path, model: type[M]) -> M:
    """Read and schema-validate a JSON file. Raises ``CorruptMetadata`` or ``FileNotFoundError``."""
    data = read_json(path)
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        raise CorruptMetadata(path, f"schema validation failed: {exc.error_count()} error(s)") from exc


def load_models_in(directory: Path, filename: str, model: type[M]) -> tuple[list[M], list[dict[str, str]]]:
    """Load ``<directory>/*/<filename>`` as ``model``; never raise because one record is damaged.

    Returns ``(items, problems)`` where ``problems`` lists unreadable records for the UI to show.
    """
    items: list[M] = []
    problems: list[dict[str, str]] = []
    if not directory.exists():
        return items, problems
    for child in sorted(directory.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        meta = child / filename
        try:
            items.append(read_model(meta, model))
        except FileNotFoundError:
            problems.append({"id": child.name, "problem": f"{filename} is missing"})
        except CorruptMetadata as exc:
            problems.append({"id": child.name, "problem": exc.reason})
    return items, problems

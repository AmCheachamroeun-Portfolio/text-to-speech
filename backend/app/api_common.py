"""Shared helpers for the HTTP layer."""

from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from fastapi import Request, UploadFile

from .context import AppContext
from .core.errors import InvalidAudio, ValidationFailed
from .core.safe import sanitize_filename

CHUNK = 1024 * 1024


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx  # type: ignore[no-any-return]


def require_confirm(confirm: bool, what: str) -> None:
    if not confirm:
        raise ValidationFailed(f"Confirmation required to {what}.", hint="Pass confirm=true after the user confirms.")


def save_upload(ctx: AppContext, upload: UploadFile, *, max_bytes: int = 200 * 1024 * 1024) -> tuple[Path, str]:
    """Stream an upload into the temp directory with a hard size cap. Returns (path, safe original name)."""
    name = sanitize_filename(upload.filename or "upload")
    tmp = ctx.paths.temp / f"upload-{uuid.uuid4().hex[:12]}{Path(name).suffix.lower()}"
    size = 0
    try:
        with tmp.open("wb") as out:
            while chunk := upload.file.read(CHUNK):
                size += len(chunk)
                if size > max_bytes:
                    raise InvalidAudio("The file is too large.", hint=f"Maximum size is {max_bytes // (1024 * 1024)} MB.")
                out.write(chunk)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    if size == 0:
        tmp.unlink(missing_ok=True)
        raise InvalidAudio("The uploaded file is empty.")
    return tmp, name


def discard(path: Path | None) -> None:
    if path is not None:
        path.unlink(missing_ok=True)


def dir_size(path: Path) -> int:
    total = 0
    if path.exists():
        for f in path.rglob("*"):
            try:
                if f.is_file():
                    total += f.stat().st_size
            except OSError:
                continue
    return total


__all__ = ["get_ctx", "require_confirm", "save_upload", "discard", "dir_size", "shutil"]

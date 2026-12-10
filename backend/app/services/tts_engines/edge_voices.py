"""The list of Edge neural voices: fetched from the service, cached on disk, with a small built-in fallback."""

from __future__ import annotations

import re
import threading
import time
from pathlib import Path
from typing import Any

from ...core import jsonio
from ...core.errors import AppError
from ...core.safe import utcnow_iso
from .edge_client import EdgeClient

CACHE_TTL_S = 7 * 24 * 3600
FAILURE_COOLDOWN_S = 60          # do not make every screen wait for a timeout while offline
VOICE_ID_RE = re.compile(r"^[a-z]{2,3}(?:-[A-Za-z]{2,}){1,3}-[A-Za-z0-9]{2,}Neural$")

# Used only until the real list has been fetched once. The service may add, rename or retire voices.
BUILTIN: tuple[tuple[str, str], ...] = (
    ("km-KH-PisethNeural", "Male"), ("km-KH-SreymomNeural", "Female"),
    ("en-US-AriaNeural", "Female"), ("en-US-GuyNeural", "Male"), ("en-US-JennyNeural", "Female"),
    ("en-US-AndrewMultilingualNeural", "Male"), ("en-US-EmmaMultilingualNeural", "Female"),
    ("en-GB-SoniaNeural", "Female"), ("en-GB-RyanNeural", "Male"),
    ("th-TH-NiwatNeural", "Male"), ("vi-VN-HoaiMyNeural", "Female"), ("zh-CN-XiaoxiaoNeural", "Female"),
    ("ja-JP-NanamiNeural", "Female"), ("fr-FR-DeniseNeural", "Female"),
)


def voice_name(voice_id: str) -> str:
    """"km-KH-PisethNeural" → "Piseth"."""
    stem = voice_id.rsplit("-", 1)[-1].removesuffix("Neural")
    if stem.endswith("Multilingual"):
        return f"{stem.removesuffix('Multilingual')} (multilingual)"
    return stem


def voice_locale(voice_id: str) -> str:
    return voice_id.rsplit("-", 1)[0]


def _entry(voice_id: str, gender: str) -> dict[str, Any]:
    return {"id": voice_id, "name": voice_name(voice_id), "gender": gender, "locale": voice_locale(voice_id)}


def normalise(raw: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for item in raw:
        short = str(item.get("ShortName") or "")
        if VOICE_ID_RE.match(short):
            out[short] = _entry(short, str(item.get("Gender") or "")) | {"locale": str(item.get("Locale") or voice_locale(short))}
    return sorted(out.values(), key=lambda v: (v["locale"], v["name"]))


class VoiceCatalog:
    def __init__(self, client: EdgeClient, cache_file: Path) -> None:
        self.client = client
        self.cache_file = cache_file
        self._lock = threading.Lock()
        self._failed_at = 0.0
        self.last_error: AppError | None = None

    def cached(self) -> dict[str, Any] | None:
        try:
            data = jsonio.read_json(self.cache_file)
        except (FileNotFoundError, jsonio.CorruptMetadata):
            return None
        return data if isinstance(data, dict) and data.get("voices") else None

    def known_ids(self) -> set[str] | None:
        """Voice ids from the service's list, or ``None`` when it was never fetched (then nothing can be ruled out)."""
        cache = self.cached()
        return {v["id"] for v in cache["voices"]} if cache else None

    def get(self, *, refresh: bool = False) -> dict[str, Any]:
        with self._lock:
            cache = self.cached()
            fresh = bool(cache) and time.time() - float(cache.get("fetched_ts", 0)) < CACHE_TTL_S
            cooling = time.monotonic() - self._failed_at < FAILURE_COOLDOWN_S if self._failed_at else False
            if not refresh and (fresh or cooling):
                return self._result(cache, "cache" if cache else "builtin")
            try:
                voices = normalise(self.client.list_voices())
                if not voices:
                    raise AppError("The speech service returned an empty voice list.", code="edge_service_unavailable")
            except AppError as exc:
                self._failed_at, self.last_error = time.monotonic(), exc
                return self._result(cache, "cache" if cache else "builtin")
            self._failed_at, self.last_error = 0.0, None
            data = {"fetched_at": utcnow_iso(), "fetched_ts": time.time(), "voices": voices}
            jsonio.write_json_atomic(self.cache_file, data)
            return self._result(data, "online")

    def _result(self, data: dict[str, Any] | None, source: str) -> dict[str, Any]:
        voices = data["voices"] if data else [_entry(v, g) for v, g in BUILTIN]
        error = self.last_error
        return {"voices": voices, "source": source, "fetched_at": data.get("fetched_at") if data else None,
                "error": {"code": error.code, "message": error.message, "hint": error.hint} if error else None}

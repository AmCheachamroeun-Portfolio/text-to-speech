"""Shared test fixtures.

IMPORTANT: ``FakeEngine`` below is a TEST-ONLY stand-in for VoxCPM2. It produces a deterministic sine tone whose length
depends on the text, so that job handling, segmentation, timing arithmetic, exports and the HTTP layer can be exercised
without the 2B-parameter model. It is never imported by the application and its output is not speech. Real speech
quality can only be verified with ``scripts/verify-real-inference.sh`` on a machine that has the model installed.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.core.errors import AppError, Cancelled
from app.main import create_app
from app.services.engine import LoadOptions, SynthRequest
from app.services.tts_engines.edge_client import EdgeClient

FAKE_SR = 24000


class FakeEngine:
    """TEST ONLY. Deterministic tone generator implementing the Engine protocol."""

    name = "fake-test-engine"

    def __init__(self) -> None:
        self._loaded = False
        self.calls: list[SynthRequest] = []
        self.fail_on: str | None = None          # raise when the request text contains this
        self.delay_s: float = 0.0                # per-call delay (lets tests cancel mid-run)
        self.started = threading.Event()
        self.lora_active = False

    def is_loaded(self) -> bool:
        return self._loaded

    def check_runtime(self) -> None:
        return None

    def load(self, opts: LoadOptions) -> dict[str, Any]:
        self._loaded = True
        return {"device": "cpu", "dtype": "float32", "sample_rate": FAKE_SR, "load_seconds": 0.0, "engine": self.name}

    def unload(self) -> None:
        self._loaded = False

    def set_lora_active(self, active: bool) -> None:
        self.lora_active = active

    def runtime_info(self) -> dict[str, Any]:
        return {"device": "cpu", "dtype": "float32", "sample_rate": FAKE_SR, "engine": self.name} if self._loaded else {}

    def synthesize(self, req: SynthRequest) -> tuple[np.ndarray, int]:
        self.calls.append(req)
        self.started.set()
        if self.fail_on and self.fail_on in req.text:
            raise AppError("Fake engine failure for testing.", code="fake_failure")
        if self.delay_s:
            time.sleep(self.delay_s)
        seconds = max(0.4, min(8.0, len(req.text) * 0.05))
        t = np.arange(int(seconds * FAKE_SR)) / FAKE_SR
        wave = 0.2 * np.sin(2 * np.pi * 220 * t).astype(np.float32)
        return wave, FAKE_SR


class FakeEdgeClient(EdgeClient):
    """TEST ONLY. Stands in for Microsoft's online service: no network, returns a real MP3 *tone* (with silent edges,
    like the real service) so that decoding, trimming, timing and export run for real. Output is labelled synthetic."""

    synthetic = True

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []
        self.errors: list[Exception] = []        # raised, one per call, before any audio is returned
        self.fail_always: Exception | None = None
        self.list_error: Exception | None = None
        self.list_calls = 0
        self.is_installed = True
        self.delay_s = 0.0
        self.started = threading.Event()
        self._cache: dict[int, bytes] = {}

    def installed(self) -> bool:
        return self.is_installed

    def version(self) -> str:
        return "test-double"

    def list_voices(self) -> list[dict[str, Any]]:
        self.list_calls += 1
        if self.list_error:
            raise self.list_error
        return [{"ShortName": s, "Gender": g, "Locale": s.rsplit("-", 1)[0]} for s, g in (
            ("km-KH-PisethNeural", "Male"), ("km-KH-SreymomNeural", "Female"), ("en-US-AriaNeural", "Female"),
            ("en-US-GuyNeural", "Male"), ("fr-FR-DeniseNeural", "Female"))]

    def synthesize(self, text: str, *, voice: str, rate: int, pitch: int, volume: int, cancelled: Any = None) -> bytes:
        self.calls.append({"text": text, "voice": voice, "rate": rate, "pitch": pitch, "volume": volume})
        self.started.set()
        end = time.time() + self.delay_s
        while time.time() < end:
            if cancelled and cancelled():
                raise Cancelled()
            time.sleep(0.02)
        if self.errors:
            raise self.errors.pop(0)
        if self.fail_always:
            raise self.fail_always
        return self.tone_mp3(max(6, min(80, len(text) // 2)) * 100)

    def tone_mp3(self, speech_ms: int) -> bytes:
        if speech_ms not in self._cache:
            with tempfile.TemporaryDirectory() as folder:
                out = Path(folder) / "tone.mp3"
                subprocess.run(
                    ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                     f"sine=frequency=330:sample_rate={FAKE_SR}:duration={speech_ms / 1000}", "-af",
                     "adelay=100:all=1,apad=pad_dur=0.8", "-ac", "1", "-c:a", "libmp3lame", "-b:a", "48k", str(out)],
                    check=True)
                self._cache[speech_ms] = out.read_bytes()
        return self._cache[speech_ms]


def write_tone(path: Path, seconds: float = 3.0, sr: int = 24000, freq: float = 300.0) -> Path:
    """A real, valid WAV file used as a stand-in 'recording' in upload tests."""
    import soundfile as sf

    t = np.arange(int(seconds * sr)) / sr
    data = (0.3 * np.sin(2 * np.pi * freq * t)).astype(np.float32)
    path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(path), data, sr, subtype="PCM_16")
    return path


def mark_model_installed(root: Path) -> None:
    """Create the on-disk markers the app uses to treat the model folder as complete. No weights are faked into use:
    the FakeEngine ignores the folder entirely."""
    d = root / "models" / "voxcpm2"
    d.mkdir(parents=True, exist_ok=True)
    (d / "config.json").write_text(json.dumps({"architecture": "voxcpm2", "sample_rate": FAKE_SR}), encoding="utf-8")
    (d / ".vcs-manifest.json").write_text(json.dumps({"complete": True, "files": [{"name": "config.json", "size": 1}]}), encoding="utf-8")


@pytest.fixture()
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("VCS_ROOT", str(tmp_path))
    monkeypatch.delenv("VCS_STORAGE", raising=False)
    return tmp_path


@pytest.fixture()
def engine() -> FakeEngine:
    return FakeEngine()


@pytest.fixture()
def edge_client() -> FakeEdgeClient:
    return FakeEdgeClient()


@pytest.fixture()
def client(root: Path, engine: FakeEngine, edge_client: FakeEdgeClient) -> Iterator[TestClient]:
    mark_model_installed(root)
    app = create_app(root, engine, edge_client)
    with TestClient(app, base_url="http://localhost") as c:
        c.app_ref = app  # type: ignore[attr-defined]
        yield c


@pytest.fixture()
def ctx(client: TestClient) -> Any:
    return client.app_ref.state.ctx  # type: ignore[attr-defined]


def wait_job(client: TestClient, job_id: str, timeout: float = 20.0) -> dict[str, Any]:
    end = time.time() + timeout
    last: dict[str, Any] = {}
    while time.time() < end:
        last = client.get(f"/api/jobs/{job_id}").json()
        if last["status"] in ("completed", "failed", "cancelled", "interrupted"):
            return last
        time.sleep(0.05)
    raise AssertionError(f"job {job_id} did not finish in {timeout}s; last={last.get('status')}")

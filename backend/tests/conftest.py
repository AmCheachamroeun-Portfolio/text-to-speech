"""Shared test fixtures.

IMPORTANT: ``FakeEngine`` below is a TEST-ONLY stand-in for VoxCPM2. It produces a deterministic sine tone whose length
depends on the text, so that job handling, segmentation, timing arithmetic, exports and the HTTP layer can be exercised
without the 2B-parameter model. It is never imported by the application and its output is not speech. Real speech
quality can only be verified with ``scripts/verify-real-inference.sh`` on a machine that has the model installed.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.core.errors import AppError
from app.main import create_app
from app.services.engine import LoadOptions, SynthRequest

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
def client(root: Path, engine: FakeEngine) -> Iterator[TestClient]:
    mark_model_installed(root)
    app = create_app(root, engine)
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

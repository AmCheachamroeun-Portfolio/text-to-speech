from __future__ import annotations

import hashlib
import io
import json
import os
import zipfile
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from app.core.errors import InvalidAudio, ToolMissing
from app.schemas import AudioEnhancement
from app.services import audio_enhancement as ae

from .conftest import FakeEngine, write_tone
from .test_narration import _create, _generate, _phrases


@pytest.mark.parametrize("preset", ["gentle", "balanced", "strong"])
@pytest.mark.parametrize("sr,channels", [(24000, 1), (44100, 2), (48000, 1)])
def test_ffmpeg_preset_preserves_rate_shape_alignment_and_quiets_noise(preset: str, sr: int, channels: int) -> None:
    rng = np.random.default_rng(21)
    x = rng.normal(0, 0.002, (sr, channels)).astype(np.float32)
    x[sr // 2] += 0.8
    before = x.copy()
    y = ae.enhance(x, sr, AudioEnhancement(preset=preset))
    assert y.shape == before.shape
    np.testing.assert_array_equal(x, before)
    assert np.argmax(abs(y[:, 0])) == sr // 2
    assert np.sqrt(np.mean(y[:sr // 3] ** 2)) < np.sqrt(np.mean(x[:sr // 3] ** 2))
    assert np.max(np.abs(y)) <= 1


def test_off_quiet_silence_and_nonfinite(monkeypatch: pytest.MonkeyPatch) -> None:
    quiet = np.full((4800, 1), 0.000002, dtype=np.float32)
    monkeypatch.setenv("VCS_DEEP_FILTER_BIN", "/does-not-exist")
    monkeypatch.setenv("VCS_DEEP_FILTER_MODEL", "/does-not-exist.tar.gz")
    assert ae.enhance(quiet, 48000, AudioEnhancement(engine="deepfilternet")) is quiet
    np.testing.assert_array_equal(ae.enhance(quiet * 0, 48000, AudioEnhancement(preset="gentle")), quiet * 0)
    result = ae.enhance(quiet, 48000, AudioEnhancement(preset="balanced", voice_eq=True))
    assert result.shape == quiet.shape
    assert np.max(np.abs(result)) < 0.00001
    assert ae.quiet_level_dbfs(quiet, 48000) is None
    with pytest.raises(InvalidAudio, match="finite"):
        ae.enhance(quiet * np.nan, 48000, AudioEnhancement())


def test_missing_dependencies_and_processing_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VCS_DEEP_FILTER_BIN", "/does-not-exist")
    monkeypatch.setenv("VCS_DEEP_FILTER_MODEL", "/does-not-exist.tar.gz")
    x = np.full((4800, 1), 0.01, dtype=np.float32)
    assert ae.availability()["deepfilternet"]
    with pytest.raises(ToolMissing, match="DeepFilterNet"):
        ae.enhance(x, 48000, AudioEnhancement(engine="deepfilternet", preset="gentle"))
    with monkeypatch.context() as m:
        m.setenv("PATH", str(tmp_path))
        m.delenv("FFMPEG_BIN", raising=False)
        assert ae.availability()["ffmpeg"]
        with pytest.raises(ToolMissing, match="ffmpeg"):
            ae.enhance(x, 48000, AudioEnhancement(preset="gentle"))
    with monkeypatch.context() as m:
        if os.name == "nt":   # Windows cannot run a shell script; a batch file fails the same way
            bogus = tmp_path / "ffmpeg.bat"
            bogus.write_text("@exit /b 1\n")
        else:
            bogus = tmp_path / "ffmpeg"
            bogus.write_text("#!/bin/sh\nexit 1\n")
        bogus.chmod(0o700)
        m.setenv("FFMPEG_BIN", str(bogus))
        with pytest.raises(InvalidAudio, match="FFmpeg could not process"):
            ae.enhance(x, 48000, AudioEnhancement(preset="gentle"))
    assert np.all(x == np.float32(0.01))


def test_peak_safety_with_overshoot(monkeypatch: pytest.MonkeyPatch) -> None:
    x = np.full((4800, 1), 0.98, dtype=np.float32)
    monkeypatch.setattr(ae, "_ffmpeg", lambda data, *_: data * 1.25)
    result = ae.enhance(x, 48000, AudioEnhancement(voice_eq=True))
    assert 0.998 < np.max(result) <= 0.999
    assert np.all(x == np.float32(0.98))


@pytest.mark.skipif(not os.environ.get("VCS_DEEP_FILTER_MODEL"), reason="Optional local DeepFilterNet executable and weights")
def test_real_deepfilternet_when_installed() -> None:
    ae.deep_filter_paths()
    sr = 48000
    t = np.arange(sr, dtype=np.float32) / sr
    tone = (0.1 * np.sin(2 * np.pi * 325 * t) * np.sin(np.pi * t) ** 2)[:, None]
    wave = np.tile(tone, (3, 1)).astype(np.float32)
    improved = ae.enhance(wave, sr, AudioEnhancement(engine="deepfilternet", preset="gentle"))
    assert improved.shape == wave.shape and np.isfinite(improved).all()


def test_voice_profile_comparison_creates_a_separate_profile(client: TestClient, tmp_path: Path) -> None:
    profile = client.post("/api/profiles", json={"name": "Test voice", "consent_confirmed": True}).json()
    profile_path = f"/api/profiles/{profile['id']}"
    original = write_tone(tmp_path / "test.wav").read_bytes()
    uploaded = client.post(f"{profile_path}/references", data={"transcript": "A demo transcript"},
                           files={"file": ("test.wav", original, "audio/wav")})
    assert uploaded.status_code == 200, uploaded.text
    take = uploaded.json()["active_reference_id"]
    path = f"{profile_path}/references/{take}"
    before = client.get(f"{profile_path}").json()
    comparison = client.post(f"{path}/enhancement", json={"preset": "gentle"}).json()
    result_path = f"{path}/enhancement/{comparison['id']}"
    assert comparison["original"]["frames"] == comparison["enhanced"]["frames"]
    assert client.get(f"{result_path}/enhanced").status_code == 200
    assert client.post(f"{result_path}/profile", json={"name": "  "}).status_code == 422
    new = client.post(f"{result_path}/profile", json={"name": "Test voice enhanced"})
    assert new.status_code == 200, new.text
    saved = new.json()
    assert saved["id"] != before["id"]
    assert saved["references"][0]["transcript"] == "A demo transcript"
    assert client.get(profile_path).json() == before
    assert client.get(f"{path}/audio?original=true").content == original
    assert client.get("/api/profiles").json()["default_profile_id"] is None


@pytest.mark.parametrize("mode,engine_name", [("full", "voxcpm2"), ("lite", "edge-tts")])
def test_narration_enhancement_keeps_timing_export_and_original(client: TestClient, engine: FakeEngine, mode: str,
                                                               engine_name: str, monkeypatch: pytest.MonkeyPatch, root: Path) -> None:
    monkeypatch.setenv("VCS_MODE", mode)
    extra = {"engine_settings": {"voice": "en-US-AriaNeural"}} if mode == "lite" else {}
    p = _create(client, script="# Hook\nThis is a full sentence.\n\n# Close\nThis keeps the original timing.",
                engine=engine_name, **extra)
    path = f"/api/narration/projects/{p['id']}"
    job = _generate(client, p["id"])
    assert job["status"] == "completed", job
    before = client.get(f"/api/projects/{p['id']}").json()
    source_paths = sorted((root / "storage" / "projects" / p["id"] / "phrases").glob("*.wav"))
    assert source_paths
    source_bytes = [source.read_bytes() for source in source_paths]
    cap = client.get(f"{path}/captions.srt").content
    dry = client.get(f"{path}/audio").content
    before_timeline = client.get(f"{path}/timeline").json()
    preview = client.post(f"{path}/enhancement", json={"preset": "balanced", "voice_eq": True}).json()
    assert preview["original"]["frames"] == preview["enhanced"]["frames"]
    assert client.get(f"{path}/enhancement/{preview['id']}/original").status_code == 200
    assert client.get(f"/api/projects/{p['id']}").json()["narration"] == before["narration"]

    def export_zip() -> dict[str, bytes]:
        result = client.post(f"{path}/export", json={"output": "zip"})
        assert result.status_code == 200, result.text
        with zipfile.ZipFile(next((root / "exports").glob(result.json()["zip"]))) as package:
            return {name: package.read(name) for name in package.namelist()}

    a = export_zip()
    n_calls = len(engine.calls)
    settings = {**before["narration"], "enhancement": {"preset": "balanced", "voice_eq": True}}
    update = client.put(f"{path}/settings", json=settings)
    assert update.status_code == 200, update.text
    assert all(ph["state"] == "ready" for ph in _phrases(update.json()))
    enhanced_timeline = client.get(f"{path}/timeline").json()
    for key in ("entries", "total_samples", "sample_rate"):
        assert before_timeline[key] == enhanced_timeline[key]
    assert before_timeline["signature"] != enhanced_timeline["signature"]
    assert client.get(f"{path}/captions.srt").content == cap
    wet = client.get(f"{path}/audio").content
    assert wet != dry
    x, sr = sf.read(io.BytesIO(dry), always_2d=True)
    y, yr = sf.read(io.BytesIO(wet), always_2d=True)
    assert x.shape == y.shape and sr == yr
    assert y[x[:, 0] == 0].size and abs(y[before_timeline["entries"][0]["end_sample"]:][:5]).max() == 0
    b = export_zip()
    for file in ("script.txt", "captions.srt", "captions.vtt"):
        assert a[file] == b[file]
    timing_a, timing_b = json.loads(a["timing.json"]), json.loads(b["timing.json"])
    assert timing_a["segments"] == timing_b["segments"]
    assert timing_a["schemaVersion"] == timing_b["schemaVersion"]
    assert timing_a["audio"]["metadata"]["sha256"] != timing_b["audio"]["metadata"]["sha256"]
    assert timing_b["audio"]["metadata"]["sha256"] == hashlib.sha256(b["narration.wav"]).hexdigest()
    assert len(engine.calls) == n_calls
    assert [source.read_bytes() for source in source_paths] == source_bytes
    assert client.put(f"{path}/settings", json=before["narration"]).status_code == 200
    assert client.get(f"{path}/audio").content == dry


def test_rnnoise_missing_library_does_not_fall_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VCS_RNNOISE_LIB", "/missing/rnnoise")
    x = np.full((4800, 1), 0.02, dtype=np.float32)
    assert ae.availability()["rnnoise"]
    assert ae.enhance(x, 48000, AudioEnhancement(engine="rnnoise")) is x
    with pytest.raises(ToolMissing, match="RNNoise"):
        ae.enhance(x, 48000, AudioEnhancement(engine="rnnoise", preset="gentle"))


@pytest.mark.skipif(not os.environ.get("VCS_RNNOISE_LIB"), reason="Optional native RNNoise library")
@pytest.mark.parametrize("preset", ["gentle", "balanced", "strong"])
def test_real_rnnoise_preserves_frame_count_and_alignment(preset: str) -> None:
    sr = 48000
    x = np.zeros((sr + 23, 2), dtype=np.float32)
    x[sr // 4, 0] = 0.8
    x[sr // 3, 1] = 0.65
    settings = AudioEnhancement(engine="rnnoise", preset=preset)
    y = ae.enhance(x, sr, settings)
    assert y.shape == x.shape and np.isfinite(y).all()
    assert np.max(np.abs(y)) <= 1
    np.testing.assert_array_equal(np.abs(y).argmax(axis=0), [sr // 4, sr // 3])
    assert np.count_nonzero(x) == 2
    with pytest.raises(InvalidAudio, match="48 kHz"):
        ae.enhance(x, 24000, settings)


@pytest.mark.skipif(not os.environ.get("VCS_RNNOISE_LIB"), reason="Optional native RNNoise library")
@pytest.mark.parametrize("mode", ["full", "lite"])
def test_rnnoise_reference_preview_in_full_and_lite(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                 mode: str) -> None:
    monkeypatch.setenv("VCS_MODE", mode)
    profile = client.post("/api/profiles", json={"name": "RNNoise test", "consent_confirmed": True}).json()
    profile_url = f"/api/profiles/{profile['id']}"
    original = write_tone(tmp_path / "reference.wav", sr=48000).read_bytes()
    upload = client.post(f"{profile_url}/references", files={"file": ("reference.wav", original, "audio/wav")})
    assert upload.status_code == 200, upload.text
    source_url = f"{profile_url}/references/{upload.json()['active_reference_id']}"
    settings = {"engine": "rnnoise", "preset": "balanced"}
    assert client.get("/api/audio-enhancement/engines").json()["rnnoise"] is None
    preview = client.post(f"{source_url}/enhancement", json=settings)
    assert preview.status_code == 200, preview.text
    comparison = preview.json()
    expected = (144000, 48000, 1)
    for variant in ("original", "enhanced"):
        info = comparison[variant]
        assert (info["frames"], info["sample_rate"], info["channels"]) == expected
    assert client.get(f"{source_url}/audio?original=true").content == original

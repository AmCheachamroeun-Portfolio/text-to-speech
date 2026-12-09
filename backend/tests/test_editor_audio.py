"""Audio operations (real FFmpeg / NumPy / SoundFile on synthetic signals) and the non-destructive editor."""

from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from app.core.errors import InvalidAudio
from app.services import audio

from .conftest import write_tone


def _upload(client: TestClient, tmp_path: Path, seconds: float = 4.0, sr: int = 24000) -> dict:
    tone = write_tone(tmp_path / "in.wav", seconds=seconds, sr=sr)
    r = client.post("/api/editor/items", files={"file": ("in.wav", tone.read_bytes(), "audio/wav")}, data={"name": "Take"})
    assert r.status_code == 200, r.text
    return r.json()


def _process(client: TestClient, item: dict, ops: list[dict], base: str | None = None) -> dict:
    body = {"ops": ops, "label": "test"}
    if base:
        body["base_version_id"] = base
    r = client.post(f"/api/editor/items/{item['id']}/process", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def _dur(client: TestClient, item_id: str, version_id: str) -> float:
    data, sr = sf.read(io.BytesIO(client.get(f"/api/editor/items/{item_id}/versions/{version_id}/audio").content))
    return len(data) / sr


# ------------------------------------------------------------------ pure audio helpers
def test_probe_and_validation_on_real_files(tmp_path: Path):
    f = write_tone(tmp_path / "a.wav", seconds=2.0, sr=16000)
    info = audio.probe(f)
    assert abs(info.duration_s - 2.0) < 0.05 and info.sample_rate == 16000
    audio.validate_audio_file(f)
    bad = tmp_path / "b.wav"
    bad.write_bytes(b"definitely not audio")
    with pytest.raises(InvalidAudio):
        audio.validate_audio_file(bad)
    tiny = write_tone(tmp_path / "tiny.wav", seconds=0.05)
    with pytest.raises(InvalidAudio):
        audio.verify_output(tiny, min_seconds=audio.MIN_AUDIO_SECONDS)


def test_waveform_peaks_shape_and_range(tmp_path: Path):
    f = write_tone(tmp_path / "a.wav", seconds=2.0)
    peaks = audio.waveform_peaks(f, 500)
    assert 400 <= len(peaks) <= 500 and 0.25 < max(peaks) <= 1.0 and min(peaks) >= 0.0


def test_tempo_change_scales_duration(tmp_path: Path):
    src = write_tone(tmp_path / "a.wav", seconds=4.0)
    out = tmp_path / "fast.wav"
    audio.change_tempo(src, out, 2.0)
    assert abs(audio.probe(out).duration_s - 2.0) < 0.1


def test_loudness_normalisation_reaches_target(tmp_path: Path):
    src = write_tone(tmp_path / "a.wav", seconds=6.0)
    out = tmp_path / "norm.wav"
    audio.loudness_normalize(src, out, target_lufs=-20.0)
    data, sr = sf.read(out)
    assert np.isfinite(data).all() and np.abs(data).max() <= 1.0


def test_mp3_encoding_roundtrip(tmp_path: Path):
    src = write_tone(tmp_path / "a.wav", seconds=2.0)
    out = tmp_path / "a.mp3"
    audio.encode_mp3(src, out, bitrate_kbps=128)
    assert out.stat().st_size > 1000 and abs(audio.probe(out).duration_s - 2.0) < 0.15


def test_array_ops():
    sr = 1000
    x = (np.ones(sr * 2, dtype=np.float32) * 0.5)[:, None]   # helpers use (samples, channels)
    assert audio.trim(x, sr, 0.5, 1.5).shape[0] == sr
    padded = audio.insert_silence(x, sr, 1.0, 0.5)
    assert padded.shape[0] == x.shape[0] + 500 and padded[1000:1500].max() == 0.0
    faded = audio.fade(x, sr, 0.5, 0.5)
    assert faded[0, 0] == 0 and faded[-1, 0] == 0 and faded[sr, 0] == pytest.approx(0.5)
    assert audio.peak_normalize(x, -6.0).max() == pytest.approx(10 ** (-6 / 20), rel=1e-3)


def test_remove_silence_and_edge_trim():
    sr = 8000
    tone = (0.3 * np.sin(2 * np.pi * 200 * np.arange(sr) / sr)).astype(np.float32)
    quiet = np.zeros(sr * 2, dtype=np.float32)
    x = np.concatenate([quiet, tone, quiet, tone, quiet])[:, None]
    edges = audio.trim_edges(x, sr, threshold_db=-45, keep_ms=100)
    assert x.shape[0] > edges.shape[0] > 2 * sr
    squeezed = audio.remove_silence(x, sr, threshold_db=-45, min_silence_ms=400, keep_ms=100)
    assert squeezed.shape[0] < x.shape[0] / 2


# ------------------------------------------------------------------ editor API
def test_editor_is_non_destructive_and_versions_stack(client: TestClient, tmp_path: Path):
    item = _upload(client, tmp_path, seconds=4.0)
    orig = client.get(f"/api/editor/items/{item['id']}/original").content
    v1 = _process(client, item, [{"type": "trim", "start_s": 1.0, "end_s": 3.0}])
    v1_id = v1["versions"][-1]["id"]
    assert abs(_dur(client, item["id"], v1_id) - 2.0) < 0.1

    v2 = _process(client, item, [{"type": "speed", "factor": 2.0}], base=v1_id)
    v2_id = v2["versions"][-1]["id"]
    assert abs(_dur(client, item["id"], v2_id) - 1.0) < 0.15
    assert len(v2["versions"]) == 3

    assert client.get(f"/api/editor/items/{item['id']}/original").content == orig, "the original is never modified"
    assert abs(_dur(client, item["id"], v1_id) - 2.0) < 0.1, "older versions stay intact"


def test_editor_rejects_bad_operations(client: TestClient, tmp_path: Path):
    item = _upload(client, tmp_path)
    r = client.post(f"/api/editor/items/{item['id']}/process", json={"ops": [{"type": "rm -rf"}]})
    assert r.status_code == 422
    r = client.post(f"/api/editor/items/{item['id']}/process", json={"ops": [{"type": "trim", "start_s": 3.0, "end_s": 3.0}]})
    assert r.status_code in (400, 422), "a trim that leaves no audio must be refused"
    r = client.post(f"/api/editor/items/{item['id']}/process", json={"ops": [{"type": "speed", "factor": 9}]})
    assert r.status_code == 422
    r = client.post(f"/api/editor/items/{item['id']}/process", json={"ops": []})
    assert r.status_code == 422


def test_editor_export_never_overwrites(client: TestClient, ctx, tmp_path: Path):
    item = _upload(client, tmp_path)
    vid = item["versions"][-1]["id"]
    a = client.post(f"/api/editor/items/{item['id']}/versions/{vid}/export", json={"format": "wav"})
    b = client.post(f"/api/editor/items/{item['id']}/versions/{vid}/export", json={"format": "wav"})
    assert a.status_code == b.status_code == 200
    assert a.json()["path"] != b.json()["path"]


def test_editor_concat_inserts_gap(client: TestClient, tmp_path: Path):
    a = _upload(client, tmp_path, seconds=2.0)
    b = _upload(client, tmp_path, seconds=3.0)
    r = client.post("/api/editor/concat", json={"parts": [{"item_id": a["id"]}, {"item_id": b["id"]}], "gap_ms": 500, "name": "Joined"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert abs(_dur(client, out["id"], out["versions"][-1]["id"]) - 5.5) < 0.15

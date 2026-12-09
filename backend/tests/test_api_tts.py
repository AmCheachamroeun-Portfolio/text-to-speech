"""End-to-end HTTP tests: TTS → job → audio → subtitles → export, using the test-only FakeEngine."""

from __future__ import annotations

import io
import json
import zipfile

import soundfile as sf
from fastapi.testclient import TestClient

from .conftest import FakeEngine, wait_job

KHMER = "សួស្តី។ នេះគឺជាការសាកល្បង។ Hello world. This is a test."


def _generate(client: TestClient, text: str = KHMER, **params):
    r = client.post("/api/tts", json={"text": text, "title": "Unit", "params": params})
    assert r.status_code == 200, r.text
    body = r.json()
    job = wait_job(client, body["job"]["id"])
    assert job["status"] == "completed", job
    return body["generation"]["id"], job


def test_tts_creates_audio_segments_and_measured_subtitles(client: TestClient, engine: FakeEngine):
    gid, job = _generate(client, KHMER, pause_sentence_ms=100)
    gen = client.get(f"/api/generations/{gid}").json()
    assert gen["status"] == "completed"
    assert gen["audio_available"] is True
    assert gen["segments"], "segments must be recorded"
    assert gen["subtitle_accuracy"] == "measured-segment"

    wav = client.get(f"/api/generations/{gid}/audio")
    assert wav.status_code == 200
    data, sr = sf.read(io.BytesIO(wav.content))
    assert abs(len(data) / sr - gen["duration_s"]) < 0.05

    # segments are contiguous: each starts where the previous one's audio + pause ended
    segs = gen["segments"]
    for a, b in zip(segs, segs[1:], strict=False):
        assert b["start_s"] >= a["end_s"] - 1e-6
    # the display text was never changed
    assert "".join(s["text"] for s in segs).replace(" ", "").replace("\n", "") == KHMER.replace(" ", "")


def test_standard_mode_sends_no_reference_and_is_not_labelled_cloning(client: TestClient, engine: FakeEngine):
    _generate(client, "Hello there.", mode="standard")
    assert engine.calls and all(c.reference_wav is None and c.prompt_wav is None for c in engine.calls)


def test_voice_design_prefix_is_native_parenthesis(client: TestClient, engine: FakeEngine):
    _generate(client, "Hello there.", mode="voice_design", voice_description="young calm woman")
    assert engine.calls[0].text.startswith("(young calm woman)")


def test_engine_failure_marks_job_failed_with_message(client: TestClient, engine: FakeEngine):
    engine.fail_on = "BOOM"
    r = client.post("/api/tts", json={"text": "This will BOOM now.", "params": {}})
    job = wait_job(client, r.json()["job"]["id"])
    assert job["status"] == "failed"
    assert job["error"] and "Fake engine failure" in job["error"]


def test_empty_and_symbol_only_text_rejected(client: TestClient):
    assert client.post("/api/tts", json={"text": "   ", "params": {}}).status_code in (400, 422)
    r = client.post("/api/tts", json={"text": "!!! ??? ...", "params": {}})
    assert r.status_code in (400, 422)


def test_invalid_parameter_rejected(client: TestClient):
    r = client.post("/api/tts", json={"text": "hi there", "params": {"cfg_value": 99}})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_request"


def test_subtitle_formats_and_honest_accuracy(client: TestClient):
    gid, _ = _generate(client)
    srt = client.get(f"/api/generations/{gid}/subtitles.srt")
    vtt = client.get(f"/api/generations/{gid}/subtitles.vtt")
    js = client.get(f"/api/generations/{gid}/subtitles.json")
    assert srt.status_code == vtt.status_code == js.status_code == 200
    assert "-->" in srt.text and vtt.text.startswith("WEBVTT")
    payload = json.loads(js.text)
    assert payload[0]["timingAccuracy"] in ("measured-segment", "estimated", "manual")
    assert "startSec" in payload[0] and "endSec" in payload[0]
    split = client.get(f"/api/generations/{gid}/subtitles", params={"split": "true"}).json()
    assert split["accuracy"] == "estimated"


def test_export_package_contents_and_no_overwrite(client: TestClient, ctx):
    gid, _ = _generate(client)
    body = {"folder_name": "my-export", "formats": ["wav", "mp3"], "zip_package": True}
    a = client.post(f"/api/generations/{gid}/export", json=body)
    assert a.status_code == 200, a.text
    b = client.post(f"/api/generations/{gid}/export", json=body)
    assert b.status_code == 200
    assert a.json()["folder"] != b.json()["folder"], "an existing export must never be overwritten"

    from pathlib import Path
    folder = Path(ctx.paths.exports) / a.json()["folder"]
    names = {p.name for p in folder.rglob("*") if p.is_file()}
    for expected in ("narration.wav", "narration.mp3", "subtitles.srt", "subtitles.vtt", "scene-manifest.json",
                     "timing.json", "metadata.json", "README-remotion.md"):
        assert expected in names, f"missing {expected}: {sorted(names)}"
    meta = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
    assert "AI" in json.dumps(meta) or "generated" in json.dumps(meta).lower()
    zips = list(folder.parent.glob("*.zip")) + list(folder.glob("*.zip"))
    assert zips and zipfile.is_zipfile(zips[0])


def test_delete_requires_confirm(client: TestClient):
    gid, _ = _generate(client, "Short text.")
    assert client.delete(f"/api/generations/{gid}").status_code in (400, 422)
    assert client.get(f"/api/generations/{gid}").status_code == 200
    assert client.delete(f"/api/generations/{gid}", params={"confirm": "true"}).status_code == 200
    assert client.get(f"/api/generations/{gid}").status_code == 404

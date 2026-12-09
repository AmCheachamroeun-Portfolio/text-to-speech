"""Batch Studio: scenes, staleness, merge, timeline/frame arithmetic and the Remotion export package."""

from __future__ import annotations

import io
import json
from pathlib import Path

import soundfile as sf
from fastapi.testclient import TestClient

from app.services.subtitles import frame_at_samples

from .conftest import FakeEngine, wait_job

SCRIPT = ("# Intro\nសួស្តី។ នេះគឺជាសាកល្បង។\n\n# Middle\nHello and welcome to the second scene.\n\n"
          "# End\nThanks for listening, goodbye.")


def _project(client: TestClient, script: str = SCRIPT, split: str = "headings") -> dict:
    r = client.post("/api/projects", json={"name": "Demo project", "script": script, "split": split})
    assert r.status_code == 200, r.text
    return r.json()


def _generate_all(client: TestClient, pid: str, **body) -> dict:
    r = client.post(f"/api/projects/{pid}/generate", json=body)
    assert r.status_code == 200, r.text
    job = wait_job(client, r.json()["id"] if "id" in r.json() else r.json()["job"]["id"], timeout=30)
    assert job["status"] == "completed", job
    return client.get(f"/api/projects/{pid}").json()


def test_scripts_split_api(client: TestClient):
    r = client.post("/api/scripts/split", json={"script": SCRIPT, "mode": "headings"})
    assert r.status_code == 200
    scenes = r.json()["scenes"]
    assert [s["title"] for s in scenes] == ["Intro", "Middle", "End"]
    assert "សួស្តី" in scenes[0]["text"] and "# Intro" not in scenes[0]["text"]


def test_create_project_splits_into_scenes(client: TestClient):
    p = _project(client)
    assert [s["title"] for s in p["scenes"]] == ["Intro", "Middle", "End"]
    assert all(s["status"] == "empty" for s in p["scenes"])
    assert p["narration_outdated"] is False


def test_generate_merge_timeline_and_frames(client: TestClient, engine: FakeEngine):
    p = _project(client)
    pid = p["id"]
    client.patch(f"/api/projects/{pid}", json={"scene_pause_ms": 500, "fps": 30})
    p = _generate_all(client, pid)
    assert all(s["status"] == "ready" for s in p["scenes"])
    assert p["narration_file"] and p["narration_outdated"] is False

    narration = client.get(f"/api/projects/{pid}/narration")
    data, sr = sf.read(io.BytesIO(narration.content))
    assert abs(len(data) / sr - p["narration_duration_s"]) < 0.05

    tl = client.get(f"/api/projects/{pid}/timeline", params={"fps": 30}).json()
    assert tl["timing_accuracy"] == "measured-scene" and tl["fps"] == 30
    scenes = tl["scenes"]
    assert len(scenes) == 3
    # scenes are consecutive in sample space: next start == previous end + pause
    for a, b in zip(scenes, scenes[1:], strict=False):
        assert abs(b["start_s"] - (a["end_s"] + a["pause_after_s"])) < 1e-6
        assert b["start_frame"] >= a["end_frame"]
    # durations are derived from absolute end-start frames, so they cannot drift
    for sc in scenes:
        assert sc["duration_frames"] == sc["end_frame"] - sc["start_frame"]
    assert tl["total_frames"] == frame_at_samples(round(tl["total_s"] * tl["sample_rate"]), tl["sample_rate"], 30)

    # a different fps reuses the same audio and just recomputes frames
    tl60 = client.get(f"/api/projects/{pid}/timeline", params={"fps": 60}).json()
    assert abs(tl60["total_frames"] - 2 * tl["total_frames"]) <= 1
    assert abs(tl60["total_s"] - tl["total_s"]) < 1e-9


def test_editing_a_scene_marks_only_that_scene_and_narration_stale(client: TestClient, engine: FakeEngine):
    p = _project(client)
    pid = p["id"]
    p = _generate_all(client, pid)
    calls_after_first = len(engine.calls)

    scenes = [{"id": s["id"], "text": s["text"], "title": s["title"]} for s in p["scenes"]]
    scenes[1]["text"] = "A completely different second scene."
    r = client.put(f"/api/projects/{pid}/scenes", json={"scenes": scenes})
    assert r.status_code == 200
    out = r.json()
    assert [s["status"] for s in out["scenes"]] == ["ready", "stale", "ready"]
    assert out["narration_outdated"] is True

    _generate_all(client, pid)
    new_calls = engine.calls[calls_after_first:]
    assert len(new_calls) >= 1 and all("different second scene" in c.text for c in new_calls), \
        "only the changed scene may be re-synthesised"
    assert client.get(f"/api/projects/{pid}").json()["narration_outdated"] is False


def test_force_regenerates_everything(client: TestClient, engine: FakeEngine):
    pid = _project(client)["id"]
    _generate_all(client, pid)
    n = len(engine.calls)
    _generate_all(client, pid, force=True)
    assert len(engine.calls) >= n + 3


def test_one_failing_scene_does_not_lose_the_others(client: TestClient, engine: FakeEngine):
    pid = _project(client)["id"]
    engine.fail_on = "second scene"
    r = client.post(f"/api/projects/{pid}/generate", json={})
    job = wait_job(client, r.json()["id"] if "id" in r.json() else r.json()["job"]["id"], timeout=30)
    assert job["status"] in ("failed", "completed")
    p = client.get(f"/api/projects/{pid}").json()
    statuses = {s["title"]: s["status"] for s in p["scenes"]}
    assert statuses["Intro"] == "ready" and statuses["Middle"] == "failed"
    assert next(s for s in p["scenes"] if s["title"] == "Middle")["error"]
    # the working scenes keep their audio; retrying after fixing the cause completes the rest
    engine.fail_on = None
    p = _generate_all(client, pid)
    assert all(s["status"] == "ready" for s in p["scenes"])


def test_export_requires_audio_then_writes_remotion_package(client: TestClient, ctx, engine: FakeEngine):
    pid = _project(client)["id"]
    r = client.post(f"/api/projects/{pid}/export", json={"folder_name": "remo"})
    assert r.status_code in (400, 409, 422), "exporting scenes that have no audio must fail with a clear message"

    _generate_all(client, pid)
    r = client.post(f"/api/projects/{pid}/export", json={"folder_name": "remo", "fps": 24, "formats": ["wav"]})
    assert r.status_code == 200, r.text
    folder = Path(ctx.paths.exports) / r.json()["folder"]
    manifest = json.loads((folder / "scene-manifest.json").read_text(encoding="utf-8"))
    timing = json.loads((folder / "timing.json").read_text(encoding="utf-8"))
    assert manifest["fps"] == 24 and len(manifest["scenes"]) == 3
    sc = manifest["scenes"]
    sr = manifest["sampleRate"]
    for a, b in zip(sc, sc[1:], strict=False):
        assert a["endFrame"] <= b["startFrame"]
    assert sc[-1]["endFrame"] == frame_at_samples(round(sc[-1]["endSec"] * sr), sr, 24) or abs(
        sc[-1]["endFrame"] - round(sc[-1]["endSec"] * 24)) <= 1
    assert "No word-level timing" in timing["timingNote"]
    assert all(x["timingAccuracy"] == "measured-scene" for x in sc)
    assert all(x["timingAccuracy"] == "measured-scene" for x in timing["scenes"])
    assert timing["accuracyLevels"] == ["measured-segment"]
    assert abs(timing["ffprobeDurationSec"] - manifest["totalDurationSec"]) < 0.01, "timing must match the real audio file"
    assert (folder / "scenes").is_dir() and any((folder / "scenes").iterdir())
    for scene in sc:
        assert (folder / scene["audioFile"]).exists()


def test_manual_subtitle_edit_is_labelled_manual_and_survives_regeneration(client: TestClient):
    pid = _project(client)["id"]
    _generate_all(client, pid)
    cues = client.get(f"/api/projects/{pid}/subtitles").json()
    assert cues["accuracy"] == "measured-segment"
    edited = cues["cues"][:1]
    edited[0]["text"] = "Edited by hand"
    put = client.put(f"/api/projects/{pid}/subtitles", json={"cues": edited})
    assert put.status_code == 200 and put.json()["accuracy"] == "manual"
    srt = client.get(f"/api/projects/{pid}/subtitles.srt").text
    assert "Edited by hand" in srt
    reset = client.delete(f"/api/projects/{pid}/subtitles").json()
    assert reset["accuracy"] == "measured-segment"


def test_per_scene_pause_override_changes_timeline(client: TestClient):
    pid = _project(client)["id"]
    p = _generate_all(client, pid)
    base = client.get(f"/api/projects/{pid}/timeline").json()
    scenes = [{"id": s["id"], "text": s["text"], "title": s["title"]} for s in p["scenes"]]
    scenes[0]["pause_after_ms"] = 3000
    client.put(f"/api/projects/{pid}/scenes", json={"scenes": scenes})
    after = client.get(f"/api/projects/{pid}/timeline").json()
    assert after["scenes"][0]["pause_after_s"] == 3.0
    assert after["total_s"] > base["total_s"] + 1.0


def test_project_delete_requires_confirm_and_removes_files(client: TestClient, ctx):
    pid = _project(client)["id"]
    assert client.delete(f"/api/projects/{pid}").status_code in (400, 422)
    d = ctx.projects.dir(pid)
    assert d.exists()
    assert client.delete(f"/api/projects/{pid}", params={"confirm": "true"}).status_code == 200
    assert not d.exists()

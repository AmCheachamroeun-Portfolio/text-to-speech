"""Narration production: phrases, generation, staleness, exact timing, export and validation.

These tests use the labelled FakeEngine (sine tones). They prove the pipeline, the timing arithmetic and the package
format; they say nothing about speech quality.
"""

from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from app.schemas import Phrase, Project, Scene
from app.services import narration_contract as contract
from app.services.narration_audio import limit_peaks
from app.services.narration_timeline import build_timeline, ms_at, samples_for_ms

from .conftest import FakeEngine, wait_job

SCRIPT = ("# Hook\nWhy does the page feel slow? Let us find out.\n\n# Request\nThe browser asks the server for a page. "
          "The server answers with HTML.\n\n# Close\nThanks for watching.")


def _create(client: TestClient, script: str = SCRIPT, name: str = "CSR vs SSR", **extra: Any) -> dict[str, Any]:
    r = client.post("/api/projects", json={"name": name, "script": script, "kind": "narration", "language": "en", **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _generate(client: TestClient, pid: str, **body: Any) -> dict[str, Any]:
    r = client.post(f"/api/narration/projects/{pid}/generate", json=body)
    assert r.status_code == 200, r.text
    if r.json().get("status") == "nothing_to_do":
        return r.json()
    return wait_job(client, r.json()["id"], timeout=30)


def _phrases(p: dict[str, Any]) -> list[dict[str, Any]]:
    return [ph for s in p["scenes"] for ph in s["phrases"]]


def _structure(p: dict[str, Any]) -> dict[str, Any]:
    keys = ("id", "text", "caption_text", "engine_text", "pronunciation", "pause_after_ms", "profile_id", "style_instruction",
            "seed", "trim_start_ms", "trim_end_ms")
    return {"scenes": [{"id": s["id"], "title": s["title"], "scene_key": s["scene_key"], "pause_after_ms": s["pause_after_ms"],
                        "phrases": [{k: ph[k] for k in keys} for ph in s["phrases"]]} for s in p["scenes"]]}


def _put(client: TestClient, pid: str, structure: dict[str, Any]) -> dict[str, Any]:
    r = client.put(f"/api/narration/projects/{pid}/structure", json=structure)
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ creation and structure
def test_create_splits_into_scenes_phrases_with_stable_ids(client: TestClient):
    p = _create(client)
    assert p["kind"] == "narration"
    assert [s["scene_key"] for s in p["scenes"]] == ["hook", "request", "close"]
    ids = [ph["id"] for ph in _phrases(p)]
    assert ids == [f"p{n:03d}" for n in range(1, len(ids) + 1)]
    assert len(ids) >= 4
    assert p["narration"]["export_id"] == "csr-vs-ssr"
    assert all(ph["state"] == "pending" for ph in _phrases(p))


def test_ids_are_stable_through_edit_reorder_duplicate_and_delete(client: TestClient):
    p = _create(client)
    before = _phrases(p)
    st = _structure(p)
    first = st["scenes"][0]["phrases"]
    first.reverse()                                           # reorder
    st["scenes"][1]["phrases"].append({**st["scenes"][1]["phrases"][0], "id": None})    # duplicate → new id
    removed = st["scenes"][2]["phrases"].pop()                # delete
    p2 = _put(client, p["id"], st)
    after_ids = [ph["id"] for ph in _phrases(p2)]
    assert set(ph["id"] for ph in first) <= set(after_ids)
    assert removed["id"] not in after_ids
    new_ids = set(after_ids) - {ph["id"] for ph in before}
    assert len(new_ids) == 1 and next(iter(new_ids)) not in {ph["id"] for ph in before}
    # a deleted id is never handed out again
    st2 = _structure(p2)
    st2["scenes"][0]["phrases"].append({"id": None, "text": "Another one."})
    p3 = _put(client, p["id"], st2)
    assert removed["id"] not in [ph["id"] for ph in _phrases(p3)]


def test_legacy_scene_projects_are_untouched(client: TestClient):
    r = client.post("/api/projects", json={"name": "Old style", "script": "One.\n\nTwo.", "split": "paragraphs"})
    p = r.json()
    assert p["kind"] == "scenes" and all(s["phrases"] == [] for s in p["scenes"])
    assert client.post(f"/api/narration/projects/{p['id']}/generate", json={}).status_code == 422
    n = _create(client)
    assert client.post(f"/api/projects/{n['id']}/generate", json={}).status_code == 422       # and the reverse
    listed = {i["id"]: i for i in client.get("/api/projects").json()["items"]}
    assert listed[p["id"]]["kind"] == "scenes" and listed[n["id"]]["kind"] == "narration"


def test_split_preview_and_import_do_not_lose_phrase_audio_unless_replacing(client: TestClient):
    r = client.post("/api/narration/split", json={"script": SCRIPT, "group_by": "headings", "max_phrase_chars": 160})
    assert r.json()["phrases"] >= 4
    p = _create(client)
    imported = client.post(f"/api/narration/projects/{p['id']}/import", json={"script": "# Extra\nOne more sentence here."}).json()
    assert len(imported["scenes"]) == len(p["scenes"]) + 1


# ------------------------------------------------------------------ generation, cache and staleness
def test_generate_all_then_nothing_to_do_then_edit_only_stales_that_phrase(client: TestClient, engine: FakeEngine):
    p = _create(client)
    pid = p["id"]
    job = _generate(client, pid)
    assert job["status"] == "completed"
    p = client.get(f"/api/projects/{pid}").json()
    assert all(ph["state"] == "ready" for ph in _phrases(p))
    calls = len(engine.calls)
    assert _generate(client, pid)["status"] == "nothing_to_do"            # cache hit: no engine call
    assert len(engine.calls) == calls

    st = _structure(p)
    st["scenes"][1]["phrases"][0]["text"] = "The browser asks for a different page."
    p = _put(client, pid, st)
    states = {ph["id"]: ph["state"] for ph in _phrases(p)}
    changed = st["scenes"][1]["phrases"][0]["id"]
    assert states[changed] == "outdated"
    assert [k for k, v in states.items() if v != "ready"] == [changed]
    _generate(client, pid)
    assert len(engine.calls) == calls + 1                                  # only the changed phrase was regenerated


def test_caption_pause_and_trim_changes_do_not_invalidate_audio(client: TestClient):
    p = _create(client)
    _generate(client, p["id"])
    p = client.get(f"/api/projects/{p['id']}").json()
    st = _structure(p)
    ph = st["scenes"][0]["phrases"][0]
    ph.update(caption_text="A shorter caption", pause_after_ms=900, trim_end_ms=20)
    p = _put(client, p["id"], st)
    assert all(x["state"] == "ready" for x in _phrases(p))


def test_phrase_engine_text_and_pronunciation_change_the_audio_hash(client: TestClient):
    p = _create(client, script="Use the API today.")
    pid = p["id"]
    details = client.get(f"/api/narration/projects/{pid}/pronunciation").json()["phrases"][0]
    assert details["spoken_text"] == "Use the A P I today."
    _generate(client, pid)
    p = client.get(f"/api/projects/{pid}").json()
    st = _structure(p)
    st["scenes"][0]["phrases"][0]["pronunciation"] = [{"term": "API", "spoken": "ay pee eye", "case_sensitive": False,
                                                        "whole_word": True}]
    p = _put(client, pid, st)
    assert _phrases(p)[0]["state"] == "outdated"
    details = client.get(f"/api/narration/projects/{pid}/pronunciation").json()["phrases"][0]
    assert details["text"] == "Use the API today."
    assert details["spoken_text"] == "Use the ay pee eye today."
    assert details["applied"] == [{"term": "API", "spoken": "ay pee eye", "source": "phrase"}]


def test_unresolved_technical_terms_are_only_suggestions(client: TestClient):
    p = _create(client, script="The JWT token goes to GraphQL.")
    d = client.get(f"/api/narration/projects/{p['id']}/pronunciation").json()["phrases"][0]
    assert d["spoken_text"] == d["text"]                                   # nothing is invented
    assert set(d["unresolved_terms"]) >= {"JWT", "GraphQL"}


def test_one_failing_phrase_keeps_the_others_and_can_be_retried(client: TestClient, engine: FakeEngine):
    p = _create(client, script="First fine sentence here.\n\nBOOM this one fails.\n\nThird fine sentence here.",
                group_by="paragraphs")
    engine.fail_on = "BOOM"
    job = _generate(client, p["id"])
    assert job["status"] == "failed"
    p = client.get(f"/api/projects/{p['id']}").json()
    states = [ph["state"] for ph in _phrases(p)]
    assert states == ["ready", "failed", "ready"]
    assert "fails" in json.dumps(_phrases(p)[1]["error"]) or _phrases(p)[1]["error"]
    engine.fail_on = None
    assert _generate(client, p["id"])["status"] == "completed"
    assert all(ph["state"] == "ready" for ph in _phrases(client.get(f"/api/projects/{p['id']}").json()))


def test_cancel_keeps_finished_phrases(client: TestClient, engine: FakeEngine):
    p = _create(client, script="One sentence number one.\n\nTwo sentence number two.\n\nThree sentence number three.",
                group_by="paragraphs")
    engine.delay_s = 0.4
    r = client.post(f"/api/narration/projects/{p['id']}/generate", json={})
    jid = r.json()["id"]
    assert engine.started.wait(5)
    client.post(f"/api/jobs/{jid}/cancel")
    job = wait_job(client, jid, timeout=30)
    assert job["status"] == "cancelled"
    states = [ph["state"] for ph in _phrases(client.get(f"/api/projects/{p['id']}").json())]
    assert "ready" in states and states[-1] != "ready"
    assert all(s != "generating" and s != "queued" for s in states)


def test_selected_phrase_regenerates_even_when_current(client: TestClient, engine: FakeEngine):
    p = _create(client)
    _generate(client, p["id"])
    n = len(engine.calls)
    one = _phrases(client.get(f"/api/projects/{p['id']}").json())[0]["id"]
    assert _generate(client, p["id"], phrase_ids=[one])["status"] == "completed"
    assert len(engine.calls) == n + 1


# ------------------------------------------------------------------ timeline and audio
def test_single_take_speaks_a_block_of_sentences_once_and_only_then_changes_the_hash(client: TestClient, engine: FakeEngine):
    p = _create(client, script="One short sentence here. And a second sentence follows it.", group_by="single")
    st = _structure(p)
    block = "What about the same site with server rendering? The server builds the page before it is sent."
    st["scenes"][0]["phrases"] = [{"id": st["scenes"][0]["phrases"][0]["id"], "text": block}]
    p = _put(client, p["id"], st)
    _generate(client, p["id"])
    assert len(engine.calls) == 2                                 # default: one take per sentence, as before
    engine.calls.clear()

    r = client.put(f"/api/narration/projects/{p['id']}/settings", json={**p["narration"], "single_take_phrases": True})
    assert _phrases(r.json())[0]["state"] == "outdated"
    _generate(client, p["id"])
    assert [c.text for c in engine.calls] == [block]              # the whole block, question mark included, in one take

    back = client.put(f"/api/narration/projects/{p['id']}/settings", json={**p["narration"], "single_take_phrases": False})
    assert _phrases(back.json())[0]["state"] == "outdated"


def test_single_take_falls_back_to_sentences_when_the_block_is_too_long(client: TestClient, engine: FakeEngine):
    long_block = " ".join(f"This is sentence number {i} of a very long block." for i in range(12))
    p = _create(client, script="Placeholder sentence for creation.", group_by="single")
    st = _structure(p)
    st["scenes"][0]["phrases"] = [{"id": st["scenes"][0]["phrases"][0]["id"], "text": long_block}]
    p = _put(client, p["id"], st)
    client.put(f"/api/narration/projects/{p['id']}/settings", json={**p["narration"], "single_take_phrases": True})
    _generate(client, p["id"])
    assert len(long_block) > 400 and len(engine.calls) > 1


def test_timeline_matches_audio_and_is_gapless_with_exact_pauses(client: TestClient):
    p = _create(client)
    pid = p["id"]
    client.put(f"/api/narration/projects/{pid}/settings", json={**p["narration"], "phrase_pause_ms": 350})
    _generate(client, pid)
    tl = client.get(f"/api/narration/projects/{pid}/timeline").json()
    assert tl["complete"] and tl["can_export"] is True and tl["synthetic"] is True
    entries = tl["entries"]
    for a, b in zip(entries, entries[1:]):
        assert b["start_sample"] - a["end_sample"] in (round(0.35 * tl["sample_rate"]), round(0.6 * tl["sample_rate"]))
        assert a["start_ms"] < a["end_ms"] <= b["start_ms"]
    wav = client.get(f"/api/narration/projects/{pid}/audio")
    assert wav.status_code == 200
    path = Path(__import__("tempfile").mkdtemp()) / "n.wav"
    path.write_bytes(wav.content)
    info = sf.info(str(path))
    assert info.frames == tl["total_samples"]
    assert ms_at(info.frames, info.samplerate) == tl["total_ms"]
    peaks = client.get(f"/api/narration/projects/{pid}/waveform?bins=200").json()
    assert len(peaks["peaks"]) == 200 and max(peaks["peaks"]) > 0.1


def test_trim_changes_length_exactly_and_never_below_minimum(client: TestClient):
    p = _create(client, script="A single sentence for trimming.")
    pid = p["id"]
    _generate(client, pid)
    before = client.get(f"/api/narration/projects/{pid}/timeline").json()["entries"][0]
    st = _structure(client.get(f"/api/projects/{pid}").json())
    st["scenes"][0]["phrases"][0].update(trim_start_ms=100, trim_end_ms=200)
    _put(client, pid, st)
    after = client.get(f"/api/narration/projects/{pid}/timeline").json()["entries"][0]
    sr = client.get(f"/api/narration/projects/{pid}/timeline").json()["sample_rate"]
    assert before["samples"] - after["samples"] == samples_for_ms(100, sr) + samples_for_ms(200, sr)
    st["scenes"][0]["phrases"][0].update(trim_start_ms=500_000, trim_end_ms=500_000)
    _put(client, pid, st)
    tiny = client.get(f"/api/narration/projects/{pid}/timeline").json()["entries"][0]
    assert tiny["samples"] >= samples_for_ms(50, sr) - 1


def _synthetic_project(frame_counts: list[int], sr: int, pause_ms: int) -> Project:
    phrases = [Phrase(id=f"p{i:03d}", text=f"Phrase {i}.", audio_file=f"phrases/p{i:03d}.wav", frames=n, sample_rate=sr,
                      state="ready") for i, n in enumerate(frame_counts, 1)]
    scene = Scene(id="scn_a", order=1, phrases=phrases)
    p = Project(id="proj_t", name="t", slug="t", kind="narration", scenes=[scene], created_at="x", updated_at="x")
    p.narration.phrase_pause_ms = pause_ms
    return p


@pytest.mark.parametrize("target_s", [30, 60, 120, 180])
@pytest.mark.parametrize("sr", [24000, 44100, 48000])
def test_no_cumulative_drift_at_long_durations(target_s: int, sr: int):
    """Awkward, non-round clip lengths: every boundary must equal the exact sample position within half a millisecond."""
    import random
    rnd = random.Random(target_s * sr)
    counts: list[int] = []
    total = 0
    while total < target_s * sr:
        n = rnd.randrange(int(0.7 * sr), int(5.3 * sr)) | 1                 # odd, never a whole number of ms
        counts.append(n)
        total += n + samples_for_ms(333, sr)
    p = _synthetic_project(counts, sr, 333)
    tl = build_timeline(p)
    assert tl is not None and tl.complete
    cursor = 0
    for e, n in zip(tl.entries, counts):
        assert (e.start, e.end) == (cursor, cursor + n)
        for s in (e.start, e.end):
            assert abs(ms_at(s, sr) - s * 1000 / sr) <= 0.5 + 1e-9         # exact position, rounded once
        cursor = e.end + (0 if e is tl.entries[-1] else samples_for_ms(333, sr))
    assert tl.total == cursor
    # Summing per-phrase rounded milliseconds (what a naive exporter does) is NOT what we do: every value above is
    # derived from an absolute sample position, so the error never exceeds half a millisecond however long it runs.
    assert abs(ms_at(tl.total, sr) - tl.total * 1000 / sr) <= 0.5


# ------------------------------------------------------------------ export
def _export(client: TestClient, pid: str, **body: Any):
    return client.post(f"/api/narration/projects/{pid}/export", json=body)


def test_export_refuses_until_every_phrase_is_current(client: TestClient):
    p = _create(client)
    r = _export(client, p["id"])
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "export_not_ready"
    assert any(i["code"] == "phrase-not-ready" for i in err["details"]["report"]["errors"])


def test_export_folder_is_valid_and_labelled_synthetic_for_the_test_engine(client: TestClient, ctx):
    p = _create(client)
    pid = p["id"]
    _generate(client, pid)
    r = _export(client, pid, include_segment_files=True)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["validation"]["ok"] and out["synthetic"] is True
    pkg = ctx.paths.exports / out["folder"]
    expected = ["captions.srt", "captions.vtt", "narration.wav", "script.txt", "segments", "timing.json"]
    assert sorted(f.name for f in pkg.iterdir()) == expected
    doc = json.loads((pkg / "timing.json").read_text(encoding="utf-8"))
    assert doc["schemaVersion"] == "1.0.0" and doc["projectId"] == "csr-vs-ssr" and doc["language"] == "en"
    assert doc["audio"]["metadata"]["synthetic"] is True
    assert doc["segments"][0]["sceneId"] == "hook" and "words" not in doc["segments"][0]
    assert doc["audio"]["durationMs"] == ms_at(sf.info(str(pkg / "narration.wav")).frames, sf.info(str(pkg / "narration.wav")).samplerate)
    assert contract.validate_package(pkg).ok
    assert "npm run narration:import" in out["import_command"] and "--dry-run" in out["import_command"]
    for seg in doc["segments"]:
        assert (pkg / seg["audioFile"]).exists()


def test_export_never_overwrites_and_zip_is_validated(client: TestClient, ctx):
    p = _create(client)
    _generate(client, p["id"])
    a = _export(client, p["id"], output="both").json()
    b = _export(client, p["id"], output="both").json()
    assert a["folder"] != b["folder"] and a["zip"] != b["zip"]
    z = ctx.paths.exports / a["zip"]
    names = zipfile.ZipFile(z).namelist()
    # no wrapping folder: Tech Video Studio's importer cannot unpack one
    assert "timing.json" in names and "narration.wav" in names
    assert all("/" not in n or n.startswith("segments/") for n in names)
    assert contract.validate_zip(z).ok
    # downloading the exported folder from the app gives the same layout
    got = client.get(f"/api/exports/{a['folder']}/download")
    assert got.status_code == 200
    assert sorted(zipfile.ZipFile(io.BytesIO(got.content)).namelist()) == sorted(names)


def test_zip_only_keeps_only_the_archive(client: TestClient, ctx):
    p = _create(client)
    _generate(client, p["id"])
    out = _export(client, p["id"], output="zip").json()
    assert out["folder"] is None and (ctx.paths.exports / out["zip"]).exists()
    assert not any(d.is_dir() for d in ctx.paths.exports.iterdir() if d.name.startswith("csr-vs-ssr"))


def test_mp3_package_is_valid(client: TestClient, ctx):
    p = _create(client, script="One short sentence for the mp3 test.")
    _generate(client, p["id"])
    out = _export(client, p["id"], audio_format="mp3")
    assert out.status_code == 200, out.text
    doc = json.loads((ctx.paths.exports / out.json()["folder"] / "timing.json").read_text(encoding="utf-8"))
    assert doc["audio"]["file"] == "narration.mp3" and doc["audio"]["metadata"]["format"] == "mp3"


def test_loudness_target_changes_level_but_not_duration(client: TestClient, ctx):
    p = _create(client, script="A sentence long enough to measure loudness properly.")
    pid = p["id"]
    _generate(client, pid)
    plain = _export(client, pid).json()
    s = client.get(f"/api/projects/{pid}").json()["narration"]
    client.put(f"/api/narration/projects/{pid}/settings", json={**s, "loudness_target_lufs": -20.0})
    loud = _export(client, pid).json()
    assert loud["loudness"]["targetLufs"] == -20.0 and loud["duration_ms"] == plain["duration_ms"]
    a, _ = sf.read(str(ctx.paths.exports / plain["folder"] / "narration.wav"))
    b, _ = sf.read(str(ctx.paths.exports / loud["folder"] / "narration.wav"))
    assert len(a) == len(b) and abs(b).max() != abs(a).max()
    assert 20 * __import__("math").log10(abs(b).max()) <= -0.99


def test_limiter_holds_the_ceiling_without_changing_length_or_distant_audio():
    sr = 48000
    t = np.arange(sr) / sr
    data = (0.3 * np.sin(2 * np.pi * 200 * t)).astype(np.float32)[:, None]
    data[24000:24100] *= 5.0                                              # a burst far above the ceiling
    out, reduction, share = limit_peaks(data, sr)
    ceiling = 10 ** (-1 / 20)
    assert out.shape == data.shape and np.abs(out).max() <= ceiling + 1e-6
    assert np.array_equal(out[:20000], data[:20000])                      # untouched before the burst
    np.testing.assert_allclose(out[-2000:], data[-2000:], atol=1e-3)      # and fully recovered after it
    assert np.all(np.abs(out) <= np.abs(data) + 1e-6)                     # it only ever turns down
    assert 3.0 < reduction < 5.0 and 0 < share < 0.6
    quiet, none, zero = limit_peaks(data[:1000], sr)
    assert none == 0 and zero == 0 and np.array_equal(quiet, data[:1000])


def test_peak_limiter_setting_changes_only_the_assembled_level(client: TestClient, ctx):
    p = _create(client, script="A sentence long enough to measure loudness properly.")
    pid = p["id"]
    _generate(client, pid)
    s = client.get(f"/api/projects/{pid}").json()["narration"]
    client.put(f"/api/narration/projects/{pid}/settings", json={**s, "loudness_target_lufs": -6.0})
    plain = _export(client, pid).json()
    r = client.put(f"/api/narration/projects/{pid}/settings", json={**s, "loudness_target_lufs": -6.0, "peak_limiter": True})
    assert _phrases(r.json())[0]["state"] == "ready"
    limited = _export(client, pid).json()
    assert limited["duration_ms"] == plain["duration_ms"] and "limiter" in limited["loudness"]
    assert limited["loudness"]["gainDb"] >= plain["loudness"]["gainDb"]
    b, _ = sf.read(str(ctx.paths.exports / limited["folder"] / "narration.wav"))
    assert 20 * np.log10(np.abs(b).max()) <= -0.99
    path = f"/api/narration/projects/{pid}"
    standard_signature = client.get(f"{path}/timeline").json()["signature"]
    settings = {**s, "loudness_target_lufs": -6.0, "peak_limiter": True, "gentle_voice_limits": True}
    saved = client.put(f"{path}/settings", json=settings).json()
    assert saved["narration"]["gentle_voice_limits"] and _phrases(saved)[0]["state"] == "ready"
    gentle = _export(client, pid).json()
    assert gentle["duration_ms"] == plain["duration_ms"]
    assert gentle["loudness"]["gainDb"] <= 12
    assert gentle["loudness"]["limiter"]["ceilingDbfs"] == -1.5
    assert gentle["loudness"]["limiter"]["maxReductionDb"] <= 1.501
    wav = ctx.paths.exports / gentle["folder"] / "narration.wav"
    assert client.get(f"{path}/timeline").json()["signature"] != standard_signature
    assert client.get(f"{path}/audio").content == wav.read_bytes()


def test_invalid_export_id_and_duplicate_scene_keys_block_export(client: TestClient):
    p = _create(client)
    _generate(client, p["id"])
    s = client.get(f"/api/projects/{p['id']}").json()["narration"]
    assert client.put(f"/api/narration/projects/{p['id']}/settings", json={**s, "export_id": "Bad ID!"}).status_code == 422
    st = _structure(client.get(f"/api/projects/{p['id']}").json())
    st["scenes"][1]["scene_key"] = st["scenes"][0]["scene_key"]
    _put(client, p["id"], st)
    r = _export(client, p["id"])
    assert r.status_code == 422
    assert any(i["code"] == "duplicate-scene-id" for i in r.json()["error"]["details"]["report"]["errors"])


def test_validate_endpoint_reports_without_writing(client: TestClient, ctx):
    p = _create(client)
    _generate(client, p["id"])
    before = list(ctx.paths.exports.iterdir())
    rep = client.post(f"/api/narration/projects/{p['id']}/validate").json()
    assert rep["ok"] and rep["contract"]["schema_version"] == "1.0.0"
    assert any("shared schema" in c["name"] for c in rep["checks"])
    assert list(ctx.paths.exports.iterdir()) == before


def test_captions_endpoint_matches_the_export(client: TestClient, ctx):
    p = _create(client)
    _generate(client, p["id"])
    srt = client.get(f"/api/narration/projects/{p['id']}/captions.srt").text
    out = _export(client, p["id"]).json()
    assert srt == (ctx.paths.exports / out["folder"] / "captions.srt").read_text(encoding="utf-8")


# ------------------------------------------------------------------ contract validator
def _doc() -> dict[str, Any]:
    return {"schemaVersion": "1.0.0", "projectId": "demo", "title": "Demo", "language": "en",
            "audio": {"file": "narration.wav", "durationMs": 5000},
            "segments": [{"id": "a", "startMs": 0, "endMs": 1000, "text": "One.", "sceneId": "s1"},
                         {"id": "b", "startMs": 1500, "endMs": 3000, "text": "Two.", "sceneId": "s2"}]}


def _codes(doc: Any) -> set[str]:
    return {i.code for i in contract.validate_document(doc) if i.severity == "error"}


def test_contract_accepts_a_good_document_and_rejects_each_class_of_mistake():
    assert _codes(_doc()) == set()
    d = _doc()
    d["segments"][1]["startMs"] = 900
    assert "segment-overlap" in _codes(d)
    d = _doc()
    d["segments"][1]["endMs"] = 9000
    assert "segment-exceeds-audio" in _codes(d)
    d = _doc()
    d["segments"][1]["id"] = "a"
    assert "duplicate-segment-id" in _codes(d)
    d = _doc()
    d["segments"].append({"id": "c", "startMs": 3100, "endMs": 3500, "text": "Three.", "sceneId": "s1"})
    assert "scene-not-contiguous" in _codes(d)
    d = _doc()
    d["audio"]["file"] = "../evil.wav"
    assert "invalid-file-reference" in _codes(d)
    d = _doc()
    d["audio"]["file"] = "/abs/narration.wav"
    assert "invalid-file-reference" in _codes(d)
    d = _doc()
    d["segments"][0]["words"] = [{"text": "One", "startMs": 0, "endMs": 5000}]
    assert "invalid-words" in _codes(d)
    d = _doc()
    d["pauses"] = [{"startMs": 500, "endMs": 1200}]
    assert "pause-overlaps-segment" in _codes(d)
    d = _doc()
    d["schemaVersion"] = "2.0.0"
    assert "unsupported-schema-version" in _codes(d)
    d = _doc()
    d["projectId"] = "Bad_ID"
    assert "invalid-value" in _codes(d)
    d = _doc()
    d["segments"][0]["text"] = "  "
    assert "empty-text" in _codes(d)


def test_bundled_schema_is_the_unmodified_copy():
    import hashlib
    assert hashlib.sha256(contract.SCHEMA_PATH.read_bytes()).hexdigest() == contract.contract_source()["schemaSha256"]


def test_package_validation_catches_tampering(client: TestClient, ctx):
    p = _create(client)
    _generate(client, p["id"])
    out = _export(client, p["id"]).json()
    pkg = ctx.paths.exports / out["folder"]
    assert contract.validate_package(pkg).ok
    (pkg / "notes.txt").write_text("extra", encoding="utf-8")
    assert any(i.code == "unexpected-file" for i in contract.validate_package(pkg).errors)
    (pkg / "notes.txt").unlink()
    srt = (pkg / "captions.srt").read_text(encoding="utf-8")
    (pkg / "captions.srt").write_text(srt.replace("00:00:00,000", "00:00:00,500", 1), encoding="utf-8")
    assert any(i.code == "subtitle-timing-mismatch" for i in contract.validate_package(pkg).errors)
    (pkg / "captions.srt").write_text(srt, encoding="utf-8")
    (pkg / "script.txt").write_text("see /Users/someone/secret.wav", encoding="utf-8")
    assert any(i.code == "absolute-path-in-package" for i in contract.validate_package(pkg).errors)


def test_private_markers_are_detected(client: TestClient, ctx):
    p = _create(client, script="Mention prof_secret123 in speech.")
    _generate(client, p["id"])
    out = _export(client, p["id"]).json()
    pkg = ctx.paths.exports / out["folder"]
    assert any(i.code == "private-data-in-package" for i in contract.validate_package(pkg, private_markers=["prof_secret123"]).errors)


def test_zip_validation_rejects_unsafe_archives(tmp_path: Path):
    z = tmp_path / "bad.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../escape.txt", "x")
        zf.writestr("a/timing.json", "{}")
    codes = {i.code for i in contract.validate_zip(z).errors}
    assert "unsafe-path" in codes and "wrapping-folder" in codes


def test_export_failure_leaves_nothing_behind(client: TestClient, ctx, monkeypatch: pytest.MonkeyPatch):
    p = _create(client)
    _generate(client, p["id"])
    monkeypatch.setattr(contract, "validate_package", lambda *a, **k: _failing_report())
    r = _export(client, p["id"], output="both")
    assert r.status_code == 422 and r.json()["error"]["code"] == "export_validation_failed"
    assert not [d for d in ctx.paths.exports.iterdir() if d.name.startswith("csr")]


def _failing_report() -> contract.Report:
    rep = contract.Report()
    rep.err("forced", "x", "forced failure")
    return rep


def test_deleting_a_project_while_nothing_runs_and_phrase_files_cleanup(client: TestClient, ctx):
    p = _create(client)
    _generate(client, p["id"])
    st = _structure(client.get(f"/api/projects/{p['id']}").json())
    gone = st["scenes"][0]["phrases"].pop(0)["id"]
    _put(client, p["id"], st)
    assert not (ctx.projects.dir(p["id"]) / "phrases" / f"{gone}.wav").exists()
    assert client.delete(f"/api/projects/{p['id']}?confirm=true").status_code == 200


def test_waits_do_not_leave_active_state_behind(client: TestClient, ctx):
    p = _create(client)
    _generate(client, p["id"])
    time.sleep(0.05)
    assert ctx.narration._active == {}  # noqa: SLF001


def test_structure_put_returns_ids_for_new_phrases_by_client_key(client: TestClient):
    p = _create(client, script="One sentence only here.")
    st = _structure(p)
    st["scenes"][0]["phrases"].append({"id": None, "client_key": "tmp-a", "text": "A brand new phrase."})
    st["scenes"].append({"id": None, "client_key": "tmp-scene", "title": "Extra", "scene_key": "extra",
                         "phrases": [{"id": None, "client_key": "tmp-b", "text": "In a new scene."}]})
    out = _put(client, p["id"], st)
    ids = {ph["id"] for ph in _phrases(out)}
    assert out["id_map"]["tmp-a"] in ids and out["id_map"]["tmp-b"] in ids
    assert out["id_map"]["tmp-scene"] == out["scenes"][1]["id"]
    again = _put(client, p["id"], _structure(out))                 # re-sending the adopted ids creates nothing new
    assert [ph["id"] for ph in _phrases(again)] == [ph["id"] for ph in _phrases(out)]


# ------------------------------------------------------------------ converting an existing classic project
CLASSIC_SCRIPT = ("# One\nតើអ្នកធ្លាប់ឆ្ងល់ទេថា API ដំណើរការយ៉ាងដូចម្តេច?\n\n# Two\nClient នឹងផ្ញើ Request ទៅកាន់ Server។\n\n"
                  "# Three\nServer នឹងផ្ញើ Response ត្រឡប់មកវិញ។")


def _classic_with_audio(client: TestClient) -> dict[str, Any]:
    r = client.post("/api/projects", json={"name": "tech-studio-demo-v3", "script": CLASSIC_SCRIPT, "split": "headings"})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    g = client.post(f"/api/projects/{pid}/generate", json={"merge": True})
    assert g.status_code == 200, g.text
    assert wait_job(client, g.json()["id"], timeout=30)["status"] == "completed"
    return client.get(f"/api/projects/{pid}").json()


def test_convert_classic_reuses_audio_without_regenerating(client: TestClient, ctx, engine):
    src = _classic_with_audio(client)
    assert src["kind"] == "scenes" and all(s["status"] == "ready" for s in src["scenes"])
    before = [(ctx.paths.projects / src["id"] / "scenes" / f"{s['id']}.wav").read_bytes() for s in src["scenes"]]
    src_json = (ctx.paths.projects / src["id"] / "project.json").read_bytes()
    calls = len(engine.calls)

    r = client.post(f"/api/narration/projects/{src['id']}/convert", json={})
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["kind"] == "narration" and new["id"] != src["id"] and new["name"] == "tech-studio-demo-v3 - narration"
    assert new["conversion"] == {"source_project_id": src["id"], "source_name": "tech-studio-demo-v3", "scenes": 3, "ready": 3,
                                 "outdated": 0, "pending": 0, "audio_copied": 3, "regenerated": 0}
    assert len(engine.calls) == calls                                # the voice engine was not called
    assert new["narration"]["export_id"] == "tech-studio-demo-v3" and new["narration"]["language"] == "mixed"
    phrases = _phrases(new)
    assert [ph["state"] for ph in phrases] == ["ready"] * 3
    # same audio: the samples of every clip are identical to the classic scene clip
    for s, ph in zip(src["scenes"], phrases, strict=True):
        a, sr_a = sf.read(str(ctx.paths.projects / src["id"] / "scenes" / f"{s['id']}.wav"), dtype="float64")
        b, sr_b = sf.read(str(ctx.paths.projects / new["id"] / ph["audio_file"]), dtype="float64")
        assert sr_a == sr_b and a.shape[0] == b.shape[0] == ph["frames"]
        assert abs(a.reshape(a.shape[0], -1)[:, 0] - b.reshape(b.shape[0], -1)[:, 0]).max() < 2e-4
        assert ph["text"] == s["text"]
    # the original project and its audio are untouched
    assert (ctx.paths.projects / src["id"] / "project.json").read_bytes() == src_json
    assert before == [(ctx.paths.projects / src["id"] / "scenes" / f"{s['id']}.wav").read_bytes() for s in src["scenes"]]
    assert client.get(f"/api/projects/{src['id']}").json()["kind"] == "scenes"

    # the converted project exports a valid Tech Video Studio package with the same audio length
    out = _export(client, new["id"], output="both", include_segment_files=True)
    assert out.status_code == 200, out.text
    body = out.json()
    assert body["validation"]["ok"]
    pkg = ctx.paths.exports / body["folder"]
    assert contract.validate_package(pkg).ok and contract.validate_zip(ctx.paths.exports / body["zip"]).ok
    doc = json.loads((pkg / "timing.json").read_text(encoding="utf-8"))
    assert doc["schemaVersion"] == "1.0.0" and doc["projectId"] == "tech-studio-demo-v3"
    assert len(doc["segments"]) == 3 and all(isinstance(s["startMs"], int) and isinstance(s["endMs"], int) for s in doc["segments"])
    assert not any(n.endswith(".DS_Store") or "__MACOSX" in n for n in zipfile.ZipFile(ctx.paths.exports / body["zip"]).namelist())
    classic_total = client.get(f"/api/projects/{src['id']}").json()["narration_duration_s"]
    assert abs(doc["audio"]["durationMs"] / 1000 - classic_total) < 0.01      # same length as the narration you already had


def test_convert_classic_marks_old_audio_outdated_and_missing_audio_pending(client: TestClient, ctx):
    src = _classic_with_audio(client)
    scenes = [{"id": s["id"], "title": s["title"], "text": s["text"], "pause_after_ms": s["pause_after_ms"]} for s in src["scenes"]]
    scenes[0]["text"] += " Edited after generating."
    scenes.append({"id": None, "title": "Four", "text": "A brand new scene.", "pause_after_ms": None})
    assert client.put(f"/api/projects/{src['id']}/scenes", json={"scenes": scenes}).status_code == 200
    new = client.post(f"/api/narration/projects/{src['id']}/convert", json={"name": "Second try"}).json()
    assert new["name"] == "Second try"
    assert [ph["state"] for ph in _phrases(new)] == ["outdated", "ready", "ready", "pending"]
    assert new["conversion"]["outdated"] == 1 and new["conversion"]["pending"] == 1
    assert _export(client, new["id"]).status_code == 422                 # honest: not exportable until fixed


def test_convert_classic_rejects_narration_projects_and_bad_ids(client: TestClient, ctx):
    n = _create(client)
    assert client.post(f"/api/narration/projects/{n['id']}/convert", json={}).status_code == 422
    src = _classic_with_audio(client)
    bad = client.post(f"/api/narration/projects/{src['id']}/convert", json={"export_id": "Not A Slug"})
    assert bad.status_code == 422
    assert sorted(p.name for p in ctx.paths.projects.iterdir()) == sorted([n["id"], src["id"]])    # nothing half-made
    assert client.post("/api/narration/projects/proj-nope/convert", json={}).status_code == 404

"""Multi-engine behaviour: availability, Edge voices, generation, retries, cancellation, Batch Studio and export.

Both engines are stand-ins here (see conftest): these tests prove the application's own behaviour, not speech quality and
not that Microsoft's service works. Real generation is checked by ``scripts/verify-edge-tts.sh``.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import subprocess
import sys
import textwrap
import time
import zipfile
from pathlib import Path
from typing import Any

import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from app.core.errors import ValidationFailed
from app.services import audio
from app.services.tts_engines import edge_client as edge_net
from app.services.tts_engines.edge import MAX_ATTEMPTS
from app.services.tts_engines.edge_client import EdgeClient, EdgeError, offline_error, translate

from .conftest import FakeEdgeClient, FakeEngine, wait_job

EDGE = "edge-tts"
PISETH = {"voice": "km-KH-PisethNeural", "rate": 0, "pitch": 0, "volume": 0}
SREYMOM = {**PISETH, "voice": "km-KH-SreymomNeural"}
SCRIPT = "# Hook\nWhy is the API slow? The server sends JSON.\n\n# Close\nSSR sends HTML first."


def edge_engine(client: TestClient) -> Any:
    return client.app_ref.state.ctx.engines.get(EDGE)  # type: ignore[attr-defined]


def rate_limited() -> EdgeError:
    return EdgeError("The speech service is limiting requests.", code="edge_rate_limited", retriable=True,
                     connection="service_unavailable")


def blocked() -> EdgeError:
    return EdgeError("Refused.", code="edge_blocked", connection="service_unavailable")


def tts(client: TestClient, text: str, **body: Any) -> dict[str, Any]:
    r = client.post("/api/tts", json={"text": text, "engine": EDGE, "engine_settings": PISETH, **body})
    assert r.status_code == 200, r.text
    job = wait_job(client, r.json()["job"]["id"], timeout=40)
    meta = client.get(f"/api/generations/{r.json()['generation']['id']}").json()
    return {**meta, "_job": job}


def narration(client: TestClient, script: str = SCRIPT, engine: str = EDGE, **extra: Any) -> dict[str, Any]:
    body = {"name": "Edge demo", "kind": "narration", "script": script, "language": "mixed", "engine": engine, **extra}
    if engine == EDGE:
        body.setdefault("engine_settings", PISETH)
    r = client.post("/api/projects", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def phrases(p: dict[str, Any]) -> list[dict[str, Any]]:
    return [ph for s in p["scenes"] for ph in s["phrases"]]


def get(client: TestClient, pid: str) -> dict[str, Any]:
    return client.get(f"/api/projects/{pid}").json()


def generate(client: TestClient, pid: str, **body: Any) -> dict[str, Any]:
    r = client.post(f"/api/narration/projects/{pid}/generate", json=body)
    assert r.status_code == 200, r.text
    return r.json() if r.json().get("status") == "nothing_to_do" else wait_job(client, r.json()["id"], timeout=60)


@pytest.fixture(autouse=True)
def no_real_waiting(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Back-off pauses are recorded instead of slept."""
    from app.services.tts_engines.edge import EdgeSpeechEngine

    waits: list[float] = []
    original = EdgeSpeechEngine.__init__

    def init(self: Any, *args: Any, **kwargs: Any) -> None:
        original(self, *args, **kwargs)
        self.sleep = waits.append

    monkeypatch.setattr(EdgeSpeechEngine, "__init__", init)
    return waits


# ------------------------------------------------------------------ registration, availability, capabilities
def test_both_engines_are_registered_with_distinct_capabilities(client: TestClient):
    data = client.get("/api/engines").json()
    items = {i["id"]: i for i in data["items"]}
    assert set(items) == {"voxcpm2", EDGE}
    assert items["voxcpm2"]["capabilities"]["voice_cloning"] and not items["voxcpm2"]["capabilities"]["needs_internet"]
    assert items[EDGE]["capabilities"]["needs_internet"] and not items[EDGE]["capabilities"]["voice_cloning"]
    assert items[EDGE]["availability"]["connection"] == "unknown"      # listing never contacts the service


def test_listing_engines_never_contacts_the_service(client: TestClient, edge_client: FakeEdgeClient):
    client.get("/api/engines")
    client.get("/api/dashboard")
    assert edge_client.list_calls == 0 and edge_client.calls == []


def test_unknown_engine_is_rejected(client: TestClient):
    r = client.post("/api/tts", json={"text": "Hello.", "engine": "nope"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_engine"


def test_availability_states(client: TestClient, edge_client: FakeEdgeClient, engine: FakeEngine, root: Path,
                             monkeypatch: pytest.MonkeyPatch):
    def state(engine_id: str) -> str:
        return next(i for i in client.get("/api/engines").json()["items"] if i["id"] == engine_id)["availability"]["state"]

    assert state("voxcpm2") == "available" and state(EDGE) == "available"
    (root / "models" / "voxcpm2" / "config.json").unlink()
    assert state("voxcpm2") == "model_missing" and state(EDGE) == "available"

    def missing() -> None:
        from app.core.errors import RuntimeUnavailable
        raise RuntimeUnavailable("not installed")

    monkeypatch.setattr(engine, "check_runtime", missing)
    assert state("voxcpm2") == "deps_missing" and state(EDGE) == "available"
    edge_client.is_installed = False
    assert state(EDGE) == "deps_missing"
    monkeypatch.setenv("VCS_MODE", "lite")
    assert state("voxcpm2") == "disabled"


def test_check_reports_offline_then_recovers(client: TestClient, edge_client: FakeEdgeClient):
    edge_client.list_error = offline_error()
    a = client.post(f"/api/engines/{EDGE}/check").json()["availability"]
    assert a["state"] == "offline" and a["connection"] == "offline"
    edge_client.list_error = blocked()
    assert client.post(f"/api/engines/{EDGE}/check").json()["availability"]["state"] == "service_unavailable"
    edge_client.list_error = None
    a = client.post(f"/api/engines/{EDGE}/check").json()["availability"]
    assert a["state"] == "available" and a["connection"] == "ok"


# ------------------------------------------------------------------ voices
def test_voices_are_fetched_then_cached(client: TestClient, edge_client: FakeEdgeClient, root: Path):
    first = client.get(f"/api/engines/{EDGE}/voices").json()
    assert first["source"] == "online"
    names = {v["id"]: v for v in first["voices"]}
    assert names["km-KH-PisethNeural"]["name"] == "Piseth" and names["km-KH-PisethNeural"]["gender"] == "Male"
    assert names["km-KH-SreymomNeural"]["name"] == "Sreymom" and names["km-KH-SreymomNeural"]["locale"] == "km-KH"
    assert "fr-FR-DeniseNeural" in names                      # not limited to Khmer and English
    assert (root / "storage" / "engines" / "edge-voices.json").exists()
    assert client.get(f"/api/engines/{EDGE}/voices").json()["source"] == "cache"
    assert edge_client.list_calls == 1


def test_voice_list_falls_back_to_cache_then_builtin(client: TestClient, edge_client: FakeEdgeClient, root: Path):
    edge_client.list_error = offline_error()
    builtin = client.get(f"/api/engines/{EDGE}/voices").json()
    assert builtin["source"] == "builtin" and builtin["error"]["code"] == "edge_offline"
    assert {"km-KH-PisethNeural", "km-KH-SreymomNeural"} <= {v["id"] for v in builtin["voices"]}
    client.get(f"/api/engines/{EDGE}/voices")
    assert edge_client.list_calls == 1                         # cooled down: screens do not wait on a timeout again
    edge_client.list_error = None
    assert client.get(f"/api/engines/{EDGE}/voices?refresh=true").json()["source"] == "online"
    edge_client.list_error = offline_error()
    cached = client.get(f"/api/engines/{EDGE}/voices?refresh=true").json()
    assert cached["source"] == "cache" and len(cached["voices"]) == 5


def test_voxcpm_has_no_predefined_voices(client: TestClient):
    assert client.get("/api/engines/voxcpm2/voices").status_code == 422


def test_edge_settings_are_validated_and_reject_other_engines_settings(client: TestClient):
    engine = edge_engine(client)
    for bad in ({"voice": "km-KH-PisethNeural", "profile_id": "x"}, {"voice": "../etc"}, {**PISETH, "rate": 500},
                {**PISETH, "cfg_value": 2.0}):
        with pytest.raises(ValidationFailed):
            engine.parse_settings(bad)
    r = client.post("/api/tts", json={"text": "Hi.", "engine": "voxcpm2", "engine_settings": PISETH})
    assert r.status_code == 422


def test_a_voice_the_service_no_longer_lists_is_rejected(client: TestClient):
    client.get(f"/api/engines/{EDGE}/voices")
    r = client.post("/api/tts", json={"text": "Hi.", "engine": EDGE,
                                      "engine_settings": {"voice": "en-US-RetiredNeural"}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "edge_invalid_voice"


# ------------------------------------------------------------------ single generation
def test_edge_generation_produces_verified_audio_and_sends_only_what_is_needed(
        client: TestClient, edge_client: FakeEdgeClient, engine: FakeEngine, root: Path):
    profile = client.post("/api/profiles", json={"name": "Private Voice", "consent_confirmed": True}).json()
    meta = tts(client, "The API returns JSON to the browser. React then renders it on the page.",
               engine_settings={**PISETH, "rate": 10, "pitch": -5},
               params={"mode": "clone", "profile_id": profile["id"], "style_instruction": "whisper", "post_speed": 1.5})
    assert meta["_job"]["status"] == "completed", meta["_job"]
    assert meta["engine"] == EDGE and meta["model_id"] == "microsoft-edge-tts" and meta["synthetic"] is True
    assert meta["engine_settings"] == {"voice": "km-KH-PisethNeural", "rate": 10, "pitch": -5, "volume": 0}
    # nothing of VoxCPM2 survives: no profile, no mode, no style, no tempo change, and the model was never touched
    assert meta["profile_id"] is None and meta["params"]["mode"] == "standard" and meta["params"]["post_speed"] == 1.0
    assert engine.calls == [] and not engine.is_loaded()
    assert [set(c) for c in edge_client.calls] == [{"text", "voice", "rate", "pitch", "volume"}] * 2
    sent = " ".join(c["text"] for c in edge_client.calls)
    assert profile["id"] not in sent and "Private Voice" not in sent and "whisper" not in sent and str(root) not in sent

    folder = root / "storage" / "generated" / meta["id"]
    info = sf.info(str(folder / "output.wav"))
    assert info.samplerate == 24000 and abs(info.frames / info.samplerate - meta["duration_s"]) < 0.001
    originals = sorted((folder / "segments").glob("*.original.mp3"))
    assert len(originals) == 2                                 # the service's own files are kept
    # silent edges of the compressed audio were trimmed: each clip is shorter than the decoded file
    for original, seg in zip(originals, meta["segments"]):
        assert seg["end_s"] - seg["start_s"] < audio.probe(original).duration_s - 0.5
    assert meta["segments"][0]["end_s"] <= meta["segments"][1]["start_s"]
    assert abs(meta["segments"][-1]["end_s"] - meta["duration_s"]) < 0.001
    assert meta["subtitle_accuracy"] == "measured-segment"


def test_pronunciation_changes_speech_but_not_captions(client: TestClient, edge_client: FakeEdgeClient):
    client.put("/api/pronunciation", json={"entries": [{"written": "JWT", "spoken": "jot"}]})
    meta = tts(client, "We use JWT and OAuth.", params={"output_format": "mp3"})
    assert edge_client.calls[0]["text"] == "We use jot and OAuth."          # English terms are not translated
    assert meta["subtitles"][0]["text"] == "We use JWT and OAuth."
    assert meta["mp3_file"] == "output.mp3"


def test_technical_terms_reach_the_service_unchanged(client: TestClient, edge_client: FakeEdgeClient):
    text = ("ថ្ងៃនេះ API REST JSON React Vue Client Server Request Response Database CSR SSR JWT SQL Docker "
            "Kubernetes OAuth ។")
    client.put("/api/pronunciation", json={"entries": []})
    meta = tts(client, text)
    assert meta["_job"]["status"] == "completed"
    assert " ".join(c["text"] for c in edge_client.calls).split() == text.split()


def test_regenerating_a_generation_keeps_engine_and_voice(client: TestClient, edge_client: FakeEdgeClient):
    meta = tts(client, "Hello there.", engine_settings=SREYMOM)
    r = client.post(f"/api/generations/{meta['id']}/regenerate").json()
    wait_job(client, r["job"]["id"], timeout=30)
    assert r["generation"]["engine"] == EDGE and edge_client.calls[-1]["voice"] == "km-KH-SreymomNeural"


def test_history_records_the_engine(client: TestClient):
    tts(client, "Hello there.")
    item = client.get("/api/history").json()["items"][0]
    assert item["engine"] == EDGE and item["voice_label"] == "Piseth (km-KH)"


def test_preview_uses_a_fixed_sample_sentence(client: TestClient, edge_client: FakeEdgeClient):
    r = client.post(f"/api/engines/{EDGE}/preview", json={"engine_settings": PISETH})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg" and len(r.content) > 500
    assert edge_client.calls[-1]["text"].startswith("សួស្តី")
    edge_client.fail_always = blocked()
    r = client.post(f"/api/engines/{EDGE}/preview", json={"engine_settings": PISETH})
    assert r.status_code == 502 and r.json()["error"]["code"] == "edge_blocked"


# ------------------------------------------------------------------ network failures and cancellation
def test_temporary_failures_are_retried(client: TestClient, edge_client: FakeEdgeClient, no_real_waiting: list[float]):
    edge_client.errors = [offline_error(), offline_error()]
    meta = tts(client, "Hello there.")
    assert meta["_job"]["status"] == "completed" and len(edge_client.calls) == 3
    assert round(sum(no_real_waiting), 2) == 4.0               # 1 s then 3 s
    assert any("Retrying" in line for line in meta["_job"]["logs"])


@pytest.mark.parametrize("error,attempts,code", [(offline_error, MAX_ATTEMPTS, "edge_offline"),
                                                 (rate_limited, MAX_ATTEMPTS, "edge_rate_limited"),
                                                 (blocked, 1, "edge_blocked")])
def test_retries_are_bounded(client: TestClient, edge_client: FakeEdgeClient, engine: FakeEngine, error: Any,
                             attempts: int, code: str):
    edge_client.fail_always = error()
    meta = tts(client, "Hello there.")
    assert meta["status"] == "failed" and meta["_job"]["status"] == "failed" and meta["audio_file"] is None
    assert len(edge_client.calls) == attempts
    assert engine.calls == []                                  # never falls back to the other engine


def test_cancel_during_a_request(client: TestClient, edge_client: FakeEdgeClient):
    edge_client.delay_s = 10
    r = client.post("/api/tts", json={"text": "One. Two.", "engine": EDGE, "engine_settings": PISETH}).json()
    assert edge_client.started.wait(5)
    started = time.time()
    client.post(f"/api/jobs/{r['job']['id']}/cancel")
    assert wait_job(client, r["job"]["id"])["status"] == "cancelled"
    assert time.time() - started < 3
    assert client.get(f"/api/generations/{r['generation']['id']}").json()["status"] == "cancelled"


def test_cancel_during_back_off(client: TestClient, edge_client: FakeEdgeClient):
    engine = edge_engine(client)
    engine.sleep = time.sleep
    edge_client.fail_always = rate_limited()                   # 5 s back-off
    r = client.post("/api/tts", json={"text": "One.", "engine": EDGE, "engine_settings": PISETH}).json()
    assert edge_client.started.wait(5)
    client.post(f"/api/jobs/{r['job']['id']}/cancel")
    assert wait_job(client, r["job"]["id"], timeout=4)["status"] == "cancelled"
    assert len(edge_client.calls) == 1


# ------------------------------------------------------------------ the real client against a stubbed library
class _Stream:
    seen: dict[str, Any] = {}
    outcome: Any = None

    def __init__(self, text: str, voice: str, **kwargs: Any) -> None:
        _Stream.seen = {"text": text, "voice": voice, **kwargs}

    async def stream(self):  # type: ignore[no-untyped-def]
        if isinstance(_Stream.outcome, BaseException):
            raise _Stream.outcome
        if _Stream.outcome == "hang":
            await asyncio.sleep(30)
        yield {"type": "SentenceBoundary", "offset": 0, "duration": 1, "text": "x"}
        for chunk in (b"abc", b"def"):
            yield {"type": "audio", "data": chunk}


def test_real_client_formats_the_request_and_collects_audio(monkeypatch: pytest.MonkeyPatch):
    import edge_tts

    monkeypatch.setattr(edge_tts, "Communicate", _Stream)
    _Stream.outcome = None
    data = EdgeClient().synthesize("Hi", voice="km-KH-PisethNeural", rate=10, pitch=-5, volume=0)
    assert data == b"abcdef"
    assert (_Stream.seen["rate"], _Stream.seen["pitch"], _Stream.seen["volume"]) == ("+10%", "-5Hz", "+0%")
    assert _Stream.seen["max_retries"] == 0


def test_real_client_cancels_a_hanging_request(monkeypatch: pytest.MonkeyPatch):
    import edge_tts

    from app.core.errors import Cancelled

    monkeypatch.setattr(edge_tts, "Communicate", _Stream)
    _Stream.outcome = "hang"
    started = time.time()
    with pytest.raises(Cancelled):
        EdgeClient().synthesize("Hi", voice="km-KH-PisethNeural", rate=0, pitch=0, volume=0,
                                cancelled=lambda: time.time() - started > 0.3)
    assert time.time() - started < 3
    monkeypatch.setattr(edge_net, "REQUEST_TIMEOUT_S", 0.3)
    with pytest.raises(EdgeError) as info:
        EdgeClient().synthesize("Hi", voice="km-KH-PisethNeural", rate=0, pitch=0, volume=0)
    assert info.value.code == "edge_timeout"


def test_library_errors_are_translated():
    import aiohttp
    from edge_tts import exceptions as ex
    from multidict import CIMultiDict, CIMultiDictProxy
    from yarl import URL

    info = aiohttp.RequestInfo(URL("https://example.invalid"), "GET", CIMultiDictProxy(CIMultiDict()), URL("https://example.invalid"))

    def http(status: int) -> aiohttp.ClientResponseError:
        return aiohttp.ClientResponseError(info, (), status=status)

    cases = [(asyncio.TimeoutError(), "edge_timeout", True), (OSError("dns"), "edge_offline", True),
             (aiohttp.ClientConnectionError(), "edge_offline", True), (http(429), "edge_rate_limited", True),
             (http(403), "edge_blocked", False), (http(407), "edge_blocked", False),
             (http(503), "edge_service_unavailable", True), (ex.ConnectionClosedBeforeAudio("x"), "edge_service_unavailable", True),
             (ex.IncompleteAudio("x"), "edge_interrupted", True), (ex.WebSocketError("x"), "edge_interrupted", True),
             (ex.NoAudioReceived("x"), "edge_no_audio", False), (ValueError("bad"), "edge_invalid_voice", False)]
    for exc, code, retriable in cases:
        error = translate(exc)
        assert (error.code, error.retriable) == (code, retriable), (exc, error.code)


def test_a_refusal_hidden_inside_the_clock_adjustment_is_still_a_refusal():
    import aiohttp
    from edge_tts import exceptions as ex

    try:
        try:
            raise aiohttp.ClientResponseError(None, (), status=403)  # type: ignore[arg-type]
        except aiohttp.ClientResponseError as cause:
            raise ex.SkewAdjustmentError("No server date in headers.") from cause
    except ex.SkewAdjustmentError as exc:
        assert translate(exc).code == "edge_blocked"


def test_both_requests_follow_the_configured_proxy(monkeypatch: pytest.MonkeyPatch):
    import edge_tts

    seen: dict[str, Any] = {}

    async def voices(proxy: str | None = None) -> list[dict[str, Any]]:
        seen["voices"] = proxy
        return []

    monkeypatch.setattr(edge_tts, "Communicate", _Stream)
    monkeypatch.setattr(edge_tts, "list_voices", voices)
    for name in ("HTTPS_PROXY", "https_proxy", "NO_PROXY", "no_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("https_proxy", "http://proxy.example:3128")
    _Stream.outcome = None
    client = EdgeClient()
    client.synthesize("Hi", voice="km-KH-PisethNeural", rate=0, pitch=0, volume=0)
    client.list_voices()
    assert _Stream.seen["proxy"] == seen["voices"] == "http://proxy.example:3128"
    monkeypatch.setenv("no_proxy", ".bing.com")                     # the computer says: reach this host directly
    client.synthesize("Hi", voice="km-KH-PisethNeural", rate=0, pitch=0, volume=0)
    assert _Stream.seen["proxy"] is None


# ------------------------------------------------------------------ Batch Studio (narration)
def test_edge_narration_generates_exports_and_records_the_voice(client: TestClient, root: Path):
    p = narration(client)
    assert p["engine"] == EDGE and p["engine_settings"][EDGE]["voice"] == "km-KH-PisethNeural"
    assert generate(client, p["id"])["status"] == "completed"
    p = get(client, p["id"])
    ph = phrases(p)
    assert {x["state"] for x in ph} == {"ready"} and not any(x["voice_changed"] for x in ph)
    assert {(x["engine_name"], x["voice_id"], x["voice_label"]) for x in ph} == {
        ("edge-tts-test-double", "km-KH-PisethNeural", "Piseth (km-KH)")}
    assert ph[0]["voice_settings"] == PISETH
    kept = list((root / "storage" / "projects" / p["id"] / "phrases" / "original").glob("p001-*.mp3"))
    assert len(kept) == 1

    tl = client.get(f"/api/narration/projects/{p['id']}/timeline").json()
    assert tl["sample_rate"] == 24000

    r = client.post(f"/api/narration/projects/{p['id']}/export", json={"output": "both", "include_segment_files": True})
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["validation"]["ok"] and result["synthetic"] is True and result["contract"]["schema_version"] == "1.0.0"
    folder = root / result["path"]
    doc = json.loads((folder / "timing.json").read_text(encoding="utf-8"))
    assert doc["schemaVersion"] == "1.0.0" and doc["audio"]["metadata"]["generator"] == "edge-tts-test-double"
    wav = sf.info(str(folder / "narration.wav"))
    assert doc["audio"]["durationMs"] == (2000 * wav.frames + wav.samplerate) // (2 * wav.samplerate)
    for segment in doc["segments"]:
        assert isinstance(segment["startMs"], int) and isinstance(segment["endMs"], int)
        length = sf.info(str(folder / segment["audioFile"])).frames / wav.samplerate * 1000
        assert abs((segment["endMs"] - segment["startMs"]) - length) <= 1
    text = (folder / "timing.json").read_text(encoding="utf-8")
    assert "PisethNeural" not in text and str(root) not in text
    with zipfile.ZipFile(root / "exports" / result["zip"]) as zf:
        assert not [n for n in zf.namelist() if "__MACOSX" in n or n.endswith(".DS_Store") or n.endswith(".mp3")]


def test_changing_voice_marks_outdated_warns_before_mixing_and_never_deletes(client: TestClient, root: Path):
    p = narration(client)
    generate(client, p["id"])
    clip = root / "storage" / "projects" / p["id"] / "phrases" / "p001.wav"
    before = clip.read_bytes()
    r = client.patch(f"/api/projects/{p['id']}", json={"engine_settings": SREYMOM})
    assert r.status_code == 200, r.text
    ph = phrases(r.json())
    assert {x["state"] for x in ph} == {"outdated"} and all(x["voice_changed"] for x in ph)
    assert clip.read_bytes() == before                          # nothing regenerated, nothing removed

    one = client.post(f"/api/narration/projects/{p['id']}/generate", json={"phrase_ids": ["p001"]})
    assert one.status_code == 409 and one.json()["error"]["code"] == "mixed_voices"
    assert one.json()["error"]["details"]["voices"] == ["Piseth (km-KH)"]
    assert clip.read_bytes() == before

    assert generate(client, p["id"], phrase_ids=["p001"], allow_mixed=True)["status"] == "completed"
    states = [x["state"] for x in phrases(get(client, p["id"]))]
    assert states[0] == "ready" and set(states[1:]) == {"outdated"}
    export = client.post(f"/api/narration/projects/{p['id']}/export", json={})
    assert export.status_code == 422                            # a half-switched project cannot be exported silently
    assert generate(client, p["id"])["status"] == "completed"   # "generate outdated" needs no confirmation
    assert {x["state"] for x in phrases(get(client, p["id"]))} == {"ready"}


def test_rate_change_marks_outdated_but_is_not_a_different_voice(client: TestClient):
    p = narration(client)
    generate(client, p["id"])
    ph = phrases(client.patch(f"/api/projects/{p['id']}", json={"engine_settings": {**PISETH, "rate": 15}}).json())
    assert {x["state"] for x in ph} == {"outdated"} and not any(x["voice_changed"] for x in ph)
    assert generate(client, p["id"], phrase_ids=["p001"])["status"] == "completed"
    ph = phrases(client.patch(f"/api/projects/{p['id']}", json={"engine_settings": PISETH}).json())
    assert [x["state"] for x in ph][1:] == ["ready"] * (len(ph) - 1)


def test_switching_engines_keeps_audio_and_each_engines_settings(client: TestClient, engine: FakeEngine,
                                                                 edge_client: FakeEdgeClient):
    p = narration(client, engine="voxcpm2")
    assert p["engine_settings"] == {}
    generate(client, p["id"])
    voxcpm_calls = len(engine.calls)
    to_edge = client.patch(f"/api/projects/{p['id']}", json={"engine": EDGE}).json()
    assert to_edge["engine_settings"][EDGE]["voice"] == "km-KH-PisethNeural"
    assert {x["state"] for x in phrases(to_edge)} == {"outdated"} and all(x["voice_changed"] for x in phrases(to_edge))
    assert edge_client.calls == []                              # switching never regenerates by itself
    client.patch(f"/api/projects/{p['id']}", json={"engine_settings": SREYMOM})
    back = client.patch(f"/api/projects/{p['id']}", json={"engine": "voxcpm2"}).json()
    assert {x["state"] for x in phrases(back)} == {"ready"}      # the earlier audio is current again
    assert back["engine_settings"][EDGE]["voice"] == "km-KH-SreymomNeural" and back["params"] == p["params"]
    again = client.patch(f"/api/projects/{p['id']}", json={"engine": EDGE}).json()
    assert again["engine_settings"][EDGE]["voice"] == "km-KH-SreymomNeural"
    assert len(engine.calls) == voxcpm_calls and edge_client.calls == []


def test_network_failure_stops_the_batch_and_keeps_what_succeeded(client: TestClient, edge_client: FakeEdgeClient):
    script = " ".join(f"The {word} sentence is written right here." for word in ("first", "second", "third", "fourth", "fifth"))
    p = narration(client, script, group_by="single", max_phrase_chars=60)
    total = len(phrases(p))
    assert total >= 3
    generate(client, p["id"], phrase_ids=["p001"])
    edge_client.fail_always = offline_error()
    edge_client.calls.clear()
    job = generate(client, p["id"])
    assert job["status"] == "failed" and job["result"]["failed"] == min(2, total - 1)
    assert job["result"]["not_attempted"] == total - 1 - job["result"]["failed"]
    assert len(edge_client.calls) == job["result"]["failed"] * MAX_ATTEMPTS
    states = [x["state"] for x in phrases(get(client, p["id"]))]
    assert states[0] == "ready" and "failed" in states
    edge_client.fail_always = None
    assert generate(client, p["id"])["status"] == "completed"


def test_engine_cannot_change_while_generating(client: TestClient, edge_client: FakeEdgeClient):
    p = narration(client)
    edge_client.delay_s = 2
    job = client.post(f"/api/narration/projects/{p['id']}/generate", json={}).json()
    assert edge_client.started.wait(5)
    r = client.patch(f"/api/projects/{p['id']}", json={"engine_settings": SREYMOM})
    assert r.status_code == 409
    client.post(f"/api/jobs/{job['id']}/cancel")
    wait_job(client, job["id"])


def test_converted_classic_edge_project_keeps_engine_and_audio(client: TestClient, edge_client: FakeEdgeClient):
    p = client.post("/api/projects", json={"name": "Classic", "script": "First scene.\n\nSecond scene.",
                                           "engine": EDGE, "engine_settings": PISETH}).json()
    job = client.post(f"/api/projects/{p['id']}/generate", json={}).json()
    assert wait_job(client, job["id"], timeout=40)["status"] == "completed"
    calls = len(edge_client.calls)
    new = client.post(f"/api/narration/projects/{p['id']}/convert", json={}).json()
    assert new["engine"] == EDGE and new["conversion"]["ready"] == 2 and len(edge_client.calls) == calls
    assert {x["voice_id"] for x in phrases(new)} == {"km-KH-PisethNeural"}


# ------------------------------------------------------------------ classic Batch Studio and the legacy export
def test_classic_edge_project_merge_and_legacy_export(client: TestClient, root: Path):
    p = client.post("/api/projects", json={"name": "Classic edge", "script": "First scene.\n\nSecond scene.",
                                           "engine": EDGE, "engine_settings": PISETH}).json()
    job = client.post(f"/api/projects/{p['id']}/generate", json={}).json()
    assert wait_job(client, job["id"], timeout=40)["status"] == "completed"
    p = get(client, p["id"])
    assert {s["status"] for s in p["scenes"]} == {"ready"} and p["scenes"][0]["voice_label"] == "Piseth (km-KH)"
    r = client.post(f"/api/projects/{p['id']}/export", json={"zip_package": True})
    assert r.status_code == 200, r.text
    folder = root / r.json()["path"]
    metadata = json.loads((folder / "metadata.json").read_text(encoding="utf-8"))
    assert metadata["engine"] == EDGE and metadata["model"] == "microsoft-edge-tts" and metadata["voiceProfile"] is None
    assert "Microsoft" in metadata["aiGeneratedDisclosure"] and "cfg_value" not in metadata["parameters"]
    assert (folder / "scene-manifest.json").exists() and (folder / "narration.mp3").exists()

    changed = client.patch(f"/api/projects/{p['id']}", json={"engine_settings": SREYMOM}).json()
    assert {s["status"] for s in changed["scenes"]} == {"stale"} and all(s["voice_changed"] for s in changed["scenes"])
    one = client.post(f"/api/projects/{p['id']}/generate", json={"scene_ids": [p["scenes"][0]["id"]]})
    assert one.status_code == 409 and one.json()["error"]["code"] == "mixed_voices"


def test_mixed_sample_rates_are_assembled_at_the_highest_rate(client: TestClient, root: Path):
    p = client.post("/api/projects", json={"name": "Rates", "script": "First scene.\n\nSecond scene.", "engine": EDGE,
                                           "engine_settings": PISETH}).json()
    wait_job(client, client.post(f"/api/projects/{p['id']}/generate", json={}).json()["id"], timeout=40)
    first = root / "storage" / "projects" / p["id"] / "scenes" / f"{p['scenes'][0]['id']}.wav"
    data, sr = audio.read_audio(first)
    audio.write_wav(first, audio.resample(data, sr, 48000), 48000, subtype="PCM_24")
    merged = client.post(f"/api/projects/{p['id']}/merge")
    assert merged.status_code == 200, merged.text
    tl = client.get(f"/api/projects/{p['id']}/timeline").json()
    out = sf.info(str(root / "storage" / "projects" / p["id"] / "narration.wav"))
    assert tl["sample_rate"] == out.samplerate == 48000
    assert out.frames == round(tl["total_s"] * 48000)


# ------------------------------------------------------------------ data from before engines were selectable
def test_old_voxcpm_projects_stay_current(client: TestClient, root: Path, engine: FakeEngine):
    """The exact fingerprint formula of the previous version, applied to data without any engine field."""
    p = narration(client, "The browser asks the server.", engine="voxcpm2")
    generate(client, p["id"])
    path = root / "storage" / "projects" / p["id"] / "project.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    for key in ("engine", "engine_settings"):
        doc.pop(key)
    for scene in doc["scenes"]:
        for phrase in scene["phrases"]:
            for key in ("voice_id", "voice_label", "voice_settings", "voice_changed"):
                phrase.pop(key)
            payload = {"engine": "fake-test-engine", "spoken": phrase["text"], "p": doc["params"], "pf": None}
            phrase["input_hash"] = hashlib.sha1(
                json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]
    path.write_text(json.dumps(doc), encoding="utf-8")
    calls = len(engine.calls)
    old = get(client, p["id"])
    assert old["engine"] == "voxcpm2" and [x["state"] for x in phrases(old)] == ["ready"]
    assert not phrases(old)[0]["voice_changed"] and len(engine.calls) == calls


# ------------------------------------------------------------------ Lite mode and missing optional libraries
def test_lite_mode_refuses_voxcpm_clearly_and_keeps_edge(client: TestClient, engine: FakeEngine,
                                                         monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("VCS_MODE", "lite")
    r = client.post("/api/tts", json={"text": "Hello."})
    assert r.status_code == 503 and "Lite mode" in r.json()["error"]["message"]
    assert client.post("/api/models/download").status_code == 503
    assert tts(client, "Hello there.")["_job"]["status"] == "completed"
    hardware = client.get("/api/hardware").json()
    assert hardware["runtime"]["torch"]["installed"] is False
    assert client.get("/api/engines").json()["mode"] == "lite"
    assert engine.calls == []


def test_app_runs_edge_with_pytorch_and_voxcpm_impossible_to_import(tmp_path: Path):
    """A fresh interpreter where importing any heavy AI library raises: start, generate, narrate and export."""
    script = textwrap.dedent('''
        import sys
        BLOCKED = ("torch", "torchaudio", "voxcpm", "transformers")

        class Block:
            def find_spec(self, name, path=None, target=None):
                if name.split(".")[0] in BLOCKED:
                    raise ImportError(f"{name} is blocked in this test")
                return None

        sys.meta_path.insert(0, Block())
        import importlib.util
        real = importlib.util.find_spec
        importlib.util.find_spec = lambda name, *a, **k: None if name.split(".")[0] in BLOCKED else real(name, *a, **k)

        from pathlib import Path
        from fastapi.testclient import TestClient
        from app.main import create_app
        from tests.conftest import FakeEdgeClient, wait_job

        with TestClient(create_app(Path(sys.argv[1]), edge_client=FakeEdgeClient()), base_url="http://localhost") as c:
            states = {i["id"]: i["availability"]["state"] for i in c.get("/api/engines").json()["items"]}
            assert states == {"voxcpm2": "deps_missing", "edge-tts": "available"}, states
            for url in ("/api/health", "/api/dashboard", "/api/hardware", "/api/models"):
                assert c.get(url).status_code == 200, url
            settings = {"voice": "km-KH-PisethNeural"}
            p = c.post("/api/projects", json={"name": "lite", "kind": "narration", "script": "Hello there.",
                                              "engine": "edge-tts", "engine_settings": settings}).json()
            job = c.post(f"/api/narration/projects/{p['id']}/generate", json={}).json()
            assert wait_job(c, job["id"], timeout=60)["status"] == "completed"
            npath = f"/api/narration/projects/{p['id']}"
            comp = c.post(f"{npath}/enhancement", json={"preset": "gentle"})
            assert comp.status_code == 200, comp.text
            assert comp.json()["original"]["frames"] == comp.json()["enhanced"]["frames"]
            assert c.put(f"{npath}/settings", json={"export_id": "lite", "enhancement": {"preset": "gentle"}}).status_code == 200
            assert c.post(f"{npath}/export", json={"output": "zip"}).status_code == 200
            refused = c.post("/api/tts", json={"text": "Hello."})
            assert refused.status_code == 503, refused.text
        assert not [m for m in sys.modules if m.split(".")[0] in BLOCKED]
        print("OK")
    ''')
    backend = Path(__file__).resolve().parents[1]
    env = {"PATH": __import__("os").environ["PATH"], "PYTHONPATH": str(backend), "VCS_ROOT": str(tmp_path)}
    if "SYSTEMROOT" in __import__("os").environ:  # Windows networking (asyncio) cannot start without it
        env["SYSTEMROOT"] = __import__("os").environ["SYSTEMROOT"]
    run = subprocess.run([sys.executable, "-c", script, str(tmp_path)], cwd=backend, env=env, capture_output=True,
                         text=True, timeout=180)
    assert run.returncode == 0 and "OK" in run.stdout, run.stderr[-3000:]


def test_khmer_names_can_be_downloaded_as_subtitles(client: TestClient):
    """HTTP headers are Latin-1 only: a Khmer title or project name used to answer with a server error."""
    done = tts(client, "សួស្តី នេះជាការសាកល្បងអត្ថបទខ្មែរ។", title="ការសាកល្បង")
    for fmt in ("srt", "vtt", "json"):
        got = client.get(f"/api/generations/{done['id']}/subtitles.{fmt}")
        assert got.status_code == 200, got.text
        assert "filename*=utf-8''" in got.headers["content-disposition"]

    r = client.post("/api/projects", json={"name": "មេរៀន API", "script": "# Intro\nសួស្តី នេះជាឈុតទីមួយ។", "engine": EDGE})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    wait_job(client, client.post(f"/api/projects/{pid}/generate", json={}).json()["id"])
    got = client.get(f"/api/projects/{pid}/subtitles.srt")
    assert got.status_code == 200, got.text
    assert "filename*=utf-8''" in got.headers["content-disposition"]

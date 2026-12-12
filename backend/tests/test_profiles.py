"""Voice profiles: consent, original preservation, cloning modes, import/export safety."""

from __future__ import annotations

import io
import zipfile
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from app.services.engine import SynthRequest, VoxCPMEngine

from .conftest import FakeEngine, wait_job, write_tone


def _profile(client: TestClient, consent: bool = True, name: str = "My voice") -> dict:
    r = client.post("/api/profiles", json={"name": name, "consent_confirmed": consent})
    return r


def _add_ref(client: TestClient, pid: str, tmp_path: Path, transcript: str = "", seconds: float = 6.0) -> dict:
    tone = write_tone(tmp_path / "ref.wav", seconds=seconds)
    r = client.post(f"/api/profiles/{pid}/references", files={"file": ("ref.wav", tone.read_bytes(), "audio/wav")},
                    data={"transcript": transcript})
    assert r.status_code == 200, r.text
    return r.json()


def test_profile_requires_ownership_confirmation(client: TestClient):
    r = _profile(client, consent=False)
    assert r.status_code == 422 and "permission" in r.json()["error"]["message"].lower()
    assert client.get("/api/profiles").json()["items"] == []


def test_reference_upload_preserves_original_bytes(client: TestClient, ctx, tmp_path: Path):
    pid = _profile(client).json()["id"]
    tone = write_tone(tmp_path / "orig.wav", seconds=5.0, sr=44100)
    original_bytes = tone.read_bytes()
    r = client.post(f"/api/profiles/{pid}/references", files={"file": ("orig.wav", original_bytes, "audio/wav")})
    assert r.status_code == 200
    take = r.json()["active_reference"]
    pdir = ctx.profiles.dir(pid)
    original = pdir / "original" / take["original_filename"]
    processed = pdir / "references" / take["filename"]
    assert original.exists() and processed.exists() and original != processed
    assert original.read_bytes() == original_bytes, "the untouched original must be preserved byte-for-byte"
    assert take["duration_s"] > 4.5 and take["sample_rate"] > 0


def test_short_reference_gets_a_warning_not_a_crash(client: TestClient, tmp_path: Path):
    pid = _profile(client).json()["id"]
    out = _add_ref(client, pid, tmp_path, seconds=1.0)
    assert out["warnings"], "very short references should produce a visible quality warning"


def test_clone_modes_use_the_right_inputs(client: TestClient, engine: FakeEngine, tmp_path: Path):
    pid = _profile(client).json()["id"]
    _add_ref(client, pid, tmp_path, transcript="This is exactly what is said in the recording.")

    # controllable cloning: reference only
    r = client.post("/api/tts", json={"text": "Hello there friend.", "params": {"mode": "clone", "profile_id": pid,
                                                                              "style_instruction": "slow and warm"}})
    wait_job(client, r.json()["job"]["id"])
    first = engine.calls[-1]
    assert first.reference_wav is not None
    assert first.text.startswith("(slow and warm)")

    # The legacy mode ID still works with the same reference, without a style prefix.
    r = client.post("/api/tts", json={"text": "Hello there friend.", "params": {"mode": "clone_hifi", "profile_id": pid,
                                                                              "style_instruction": "slow and warm"}})
    wait_job(client, r.json()["job"]["id"])
    hifi = engine.calls[-1]
    assert hifi.reference_wav == first.reference_wav
    assert hifi.text == "Hello there friend."


def test_saved_clone_mode_works_without_transcript(client: TestClient, tmp_path: Path):
    pid = _profile(client).json()["id"]
    _add_ref(client, pid, tmp_path, transcript="")
    r = client.post("/api/tts", json={"text": "Hello there friend.", "params": {"mode": "clone_hifi", "profile_id": pid}})
    assert r.status_code == 200, r.text
    assert wait_job(client, r.json()["job"]["id"])["status"] == "completed"


def test_saved_clone_mode_isolates_each_narration_phrase(client: TestClient, engine: FakeEngine, tmp_path: Path) -> None:
    pid = _profile(client).json()["id"]
    take = _add_ref(client, pid, tmp_path, transcript="This speech belongs only to the reference.")["active_reference"]
    project = client.post("/api/projects", json={"name": "Narration", "kind": "narration"}).json()
    url = f"/api/narration/projects/{project['id']}"
    params = {**project["params"], "mode": "clone_hifi", "profile_id": pid, "reference_id": take["id"]}
    assert client.patch(f"/api/projects/{project['id']}", json={"params": params, "default_profile_id": pid}).status_code == 200
    assert client.put(f"{url}/settings", json={**project["narration"], "single_take_phrases": True}).status_code == 200
    paragraphs = ["First target. The API responds.", "Second target."]
    r = client.put(f"{url}/structure", json={"scenes": [
        {"title": "Script", "phrases": [{"text": t} for t in paragraphs]}
    ]})
    assert r.status_code == 200, r.text
    r = client.post(f"{url}/generate", json={})
    assert wait_job(client, r.json()["id"])["status"] == "completed"
    assert [req.text for req in engine.calls] == ["First target. The A P I responds.", "Second target."]
    assert [req.reference_wav.name for req in engine.calls if req.reference_wav] == [take["filename"]] * 2
    result = client.get(f"/api/projects/{project['id']}").json()
    phrases = result["scenes"][0]["phrases"]
    assert [p["text"] for p in phrases] == paragraphs
    assert [p["voice_settings"]["conditioning"] for p in phrases] == ["isolated_reference"] * 2


def test_voxcpm_adapter_passes_only_isolated_reference_and_returns_each_waveform(tmp_path: Path) -> None:
    calls: list[dict[str, object]] = []
    waves: Sequence[Sequence[float]] = [[0.1, 0.2, 0.3], [0.4, 0.5]]

    class RecordingModel:
        def generate(self, **kwargs: object) -> np.ndarray:
            calls.append(kwargs)
            return np.asarray(waves[len(calls) - 1], dtype=np.float32)

    runtime = VoxCPMEngine()
    runtime._model = RecordingModel()  # noqa: SLF001
    reference = tmp_path / "reference.wav"
    targets = ["First target.", "Second target."]
    for target, expected in zip(targets, waves, strict=True):
        waveform, _ = runtime.synthesize(SynthRequest(text=target, reference_wav=reference))
        np.testing.assert_allclose(waveform, expected)
    assert [call["text"] for call in calls] == targets
    assert [call["reference_wav_path"] for call in calls] == [str(reference)] * 2
    assert all(not {"prompt_wav_path", "prompt_text", "prompt_cache"}.intersection(call) for call in calls)


def test_cloning_without_reference_is_refused(client: TestClient):
    pid = _profile(client).json()["id"]
    r = client.post("/api/tts", json={"text": "Hello there friend.", "params": {"mode": "clone", "profile_id": pid}})
    assert r.status_code in (400, 409, 422)


def test_cloning_with_withdrawn_consent_is_refused(client: TestClient, ctx, engine: FakeEngine, tmp_path: Path):
    pid = _profile(client).json()["id"]
    _add_ref(client, pid, tmp_path)
    profile = ctx.profiles.get(pid)
    profile.consent_confirmed = False
    ctx.profiles._save(profile)
    r = client.post("/api/tts", json={"text": "Hello there friend.", "params": {"mode": "clone", "profile_id": pid}})
    assert r.status_code == 409
    assert "permission" in r.json()["error"]["hint"].lower()
    assert engine.calls == [], "no audio may be generated from a voice whose rights are unconfirmed"


def test_profile_export_import_roundtrip_resets_consent(client: TestClient, tmp_path: Path):
    pid = _profile(client, name="Portable").json()["id"]
    _add_ref(client, pid, tmp_path, transcript="Roundtrip transcript.")
    z = client.get(f"/api/profiles/{pid}/export")
    assert z.status_code == 200 and zipfile.is_zipfile(io.BytesIO(z.content))
    imp = client.post("/api/profiles/import", files={"file": ("p.vcsprofile.zip", z.content, "application/zip")})
    assert imp.status_code == 200, imp.text
    new = imp.json()
    assert new["id"] != pid, "an import never overwrites an existing profile"
    assert new["consent_confirmed"] is False, "rights must be re-confirmed after import"
    assert new["references"][0]["transcript"] == "Roundtrip transcript."


def test_import_rejects_zip_slip_and_garbage(client: TestClient):
    evil = io.BytesIO()
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("profile.json", "{}")
        zf.writestr("../../escape.txt", "x")
    assert client.post("/api/profiles/import", files={"file": ("e.zip", evil.getvalue(), "application/zip")}).status_code in (400, 422)
    assert client.post("/api/profiles/import", files={"file": ("g.zip", b"not a zip at all", "application/zip")}).status_code in (400, 422)


def test_delete_profile_keeps_nothing_dangling(client: TestClient, ctx, tmp_path: Path):
    pid = _profile(client).json()["id"]
    _add_ref(client, pid, tmp_path)
    pdir = ctx.profiles.dir(pid)
    assert pdir.exists()
    assert client.delete(f"/api/profiles/{pid}", params={"confirm": "true"}).status_code == 200
    assert not pdir.exists()
    assert client.get(f"/api/profiles/{pid}").status_code == 404


def test_imported_profile_can_be_used_only_after_rights_are_confirmed(client: TestClient, engine: FakeEngine, tmp_path: Path):
    pid = _profile(client, name="Source").json()["id"]
    _add_ref(client, pid, tmp_path, transcript="Some words.")
    z = client.get(f"/api/profiles/{pid}/export").content
    new = client.post("/api/profiles/import", files={"file": ("p.zip", z, "application/zip")}).json()
    assert new["consent_confirmed"] is False

    blocked = client.post("/api/tts", json={"text": "Hello there friend.", "params": {"mode": "clone", "profile_id": new["id"]}})
    assert blocked.status_code == 409

    refused = client.post(f"/api/profiles/{new['id']}/confirm-consent", json={"confirmed": False})
    assert refused.status_code == 422
    ok = client.post(f"/api/profiles/{new['id']}/confirm-consent", json={"confirmed": True})
    assert ok.status_code == 200 and ok.json()["consent_confirmed"] is True and ok.json()["consent_confirmed_at"]

    r = client.post("/api/tts", json={"text": "Hello there friend.", "params": {"mode": "clone", "profile_id": new["id"]}})
    assert r.status_code == 200
    wait_job(client, r.json()["job"]["id"])

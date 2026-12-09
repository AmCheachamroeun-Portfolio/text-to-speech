"""Voice profiles: consent, original preservation, cloning modes, import/export safety."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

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
    assert first.reference_wav is not None and first.prompt_wav is None
    assert first.text.startswith("(slow and warm)")

    # hi-fi cloning: prompt audio + exact transcript, style prefix is NOT applied
    r = client.post("/api/tts", json={"text": "Hello there friend.", "params": {"mode": "clone_hifi", "profile_id": pid,
                                                                              "style_instruction": "slow and warm"}})
    wait_job(client, r.json()["job"]["id"])
    hifi = engine.calls[-1]
    assert hifi.prompt_wav is not None and hifi.prompt_text == "This is exactly what is said in the recording."
    assert not hifi.text.startswith("(")


def test_hifi_requires_transcript(client: TestClient, tmp_path: Path):
    pid = _profile(client).json()["id"]
    _add_ref(client, pid, tmp_path, transcript="")
    r = client.post("/api/tts", json={"text": "Hello there friend.", "params": {"mode": "clone_hifi", "profile_id": pid}})
    assert r.status_code in (400, 422) and "transcript" in json.dumps(r.json()).lower()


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

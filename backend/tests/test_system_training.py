"""System endpoints, model state honesty, settings persistence, datasets and the fine-tuning gate."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.services import training as training_mod

from .conftest import FakeEngine, wait_job, write_tone


# ------------------------------------------------------------------ health / hardware / dashboard
def test_health_and_hardware_report_real_facts(client: TestClient):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["version"]
    hw = client.get("/api/hardware").json()
    assert hw["os"] and hw["cpu"] and hw["memory"] and isinstance(hw["warnings"], list)
    assert "training_supported" in hw and "training_note" in hw
    accel = hw["acceleration"]
    assert accel["verified"] is False, "acceleration must never be claimed without a real inference test"
    assert "not yet verified" in accel["note"].lower()
    assert accel["recommended_device"] in ("cuda", "mps", "cpu")


def test_dashboard_shape(client: TestClient):
    d = client.get("/api/dashboard").json()
    for key in ("model", "hardware", "recent_generations", "profiles", "active_jobs", "recent_exports", "storage_bytes"):
        assert key in d


# ------------------------------------------------------------------ models
def test_model_is_never_reported_verified_without_a_real_test(client: TestClient):
    info = client.get("/api/models").json()
    assert info["installed"]["installed"] is True
    assert info["verification"] is None, "only a real test inference may create a verification record"


def test_model_not_installed_blocks_generation_with_clear_message(root: Path, engine: FakeEngine):
    from fastapi.testclient import TestClient as TC
    with TC(create_app(root, engine), base_url="http://localhost") as c:
        assert c.get("/api/models").json()["installed"]["installed"] is False
        r = c.post("/api/tts", json={"text": "Hello there friend."})
        assert r.status_code == 409 and r.json()["error"]["code"] == "model_not_ready"
        assert "Download" in r.json()["error"]["hint"]


def test_model_delete_requires_confirm(client: TestClient, root: Path):
    assert client.delete("/api/models/installation").status_code in (400, 422)
    assert (root / "models" / "voxcpm2" / "config.json").exists()


def test_model_test_job_writes_verification_only_after_real_inference(client: TestClient, root: Path, engine: FakeEngine):
    r = client.post("/api/models/test")
    assert r.status_code == 200, r.text
    job = wait_job(client, r.json()["id"] if "id" in r.json() else r.json()["job"]["id"], timeout=30)
    assert job["status"] == "completed", job
    assert engine.calls, "the test must run an actual synthesis call"
    ver = client.get("/api/models").json()["verification"]
    assert ver and ver["verified"] is True and ver["audio_seconds"] > 0 and ver["device"]


def test_load_and_unload_cycle(client: TestClient, engine: FakeEngine):
    r = client.post("/api/models/load")
    assert r.status_code == 200
    for _ in range(100):
        if client.get("/api/models").json()["runtime"]["loaded"]:
            break
        import time
        time.sleep(0.05)
    assert engine.is_loaded()
    assert client.post("/api/models/unload").json()["loaded"] is False


# ------------------------------------------------------------------ settings
def test_settings_roundtrip_persist_and_reset(client: TestClient, root: Path):
    s = client.get("/api/settings").json()["settings"]
    s["remotion_fps"] = 24
    s["generation"]["cfg_value"] = 2.5
    r = client.put("/api/settings", json=s)
    assert r.status_code == 200 and r.json()["restart_required"] is False
    on_disk = json.loads((root / "storage" / "settings.json").read_text(encoding="utf-8"))
    assert on_disk["remotion_fps"] == 24
    assert client.get("/api/settings").json()["settings"]["generation"]["cfg_value"] == 2.5

    assert client.post("/api/settings/reset").status_code in (400, 422)
    assert client.post("/api/settings/reset", params={"confirm": "true"}).status_code == 200
    assert client.get("/api/settings").json()["settings"]["remotion_fps"] == 30


def test_settings_reject_unsafe_directories(client: TestClient):
    s = client.get("/api/settings").json()["settings"]
    for bad in ("relative/path", "/", "/etc", "/usr/bin"):
        s["directories"]["exports_dir"] = bad
        r = client.put("/api/settings", json=s)
        assert r.status_code in (400, 422), (bad, r.status_code)


def test_corrupt_settings_file_is_quarantined_not_fatal(root: Path, engine: FakeEngine):
    (root / "storage").mkdir(parents=True, exist_ok=True)
    (root / "storage" / "settings.json").write_text("{ broken json", encoding="utf-8")
    with TestClient(create_app(root, engine), base_url="http://localhost") as c:
        got = c.get("/api/settings").json()
        assert got["problem"], "the user must be told that settings were damaged"
        assert (root / "storage" / "settings.json.corrupt").exists()


def test_pronunciation_dictionary_persists_and_is_used_for_audio_only(client: TestClient, engine: FakeEngine):
    d = {"entries": [{"written": "API", "spoken": "A P I", "case_sensitive": False, "whole_word": True, "enabled": True}]}
    assert client.put("/api/pronunciation", json=d).status_code == 200
    assert client.get("/api/pronunciation").json()["entries"][0]["spoken"] == "A P I"
    r = client.post("/api/tts", json={"text": "The API is ready today."})
    wait_job(client, r.json()["job"]["id"])
    assert "A P I" in engine.calls[-1].text
    gen = client.get(f"/api/generations/{r.json()['generation']['id']}").json()
    assert gen["segments"][0]["text"].count("API") == 1 and "A P I" not in gen["segments"][0]["text"], \
        "display text must stay unchanged; only the spoken text is adjusted"


def test_temp_cleanup_only_touches_temp(client: TestClient, ctx):
    (ctx.paths.temp / "old.tmp").write_text("x")
    keep = ctx.paths.generated / "keep.txt"
    keep.write_text("x")
    import os
    import time
    os.utime(ctx.paths.temp / "old.tmp", (time.time() - 7200, time.time() - 7200))
    assert client.post("/api/system/cleanup-temp").json()["removed_files"] >= 1
    assert keep.exists()


# ------------------------------------------------------------------ datasets & training
def _dataset(client: TestClient, consent: bool = True) -> dict:
    return client.post("/api/datasets", json={"name": "My dataset", "consent_confirmed": consent})


def test_dataset_requires_consent(client: TestClient):
    r = _dataset(client, consent=False)
    assert r.status_code == 422


def test_dataset_samples_validation_and_manifest(client: TestClient, ctx, tmp_path: Path):
    ds = _dataset(client).json()
    for i, txt in enumerate(["សួស្តី នេះគឺជាសំឡេងរបស់ខ្ញុំ។", "Hello this is my own voice.", ""]):
        tone = write_tone(tmp_path / f"s{i}.wav", seconds=4.0 + i)
        r = client.post(f"/api/datasets/{ds['id']}/samples", files={"file": (f"s{i}.wav", tone.read_bytes(), "audio/wav")},
                        data={"transcript": txt})
        assert r.status_code == 200, r.text
    v = client.post(f"/api/datasets/{ds['id']}/validate").json()
    assert v["sample_count"] == 3 and v["usable_samples"] == 2 and v["valid"] is False
    assert any("no transcript" in e for e in v["errors"]), "a sample without a transcript must be reported"
    assert any("0.2 minutes" in w or "minutes of audio" in w for w in v["warnings"]), "short datasets must be flagged honestly"

    blocked = client.post(f"/api/datasets/{ds['id']}/manifests", json={})
    assert blocked.status_code == 422, "manifests are refused while the dataset has errors"

    empty = next(smp for smp in client.get(f"/api/datasets/{ds['id']}").json()["samples"] if not smp["transcript"].strip())
    assert client.delete(f"/api/datasets/{ds['id']}/samples/{empty['id']}").status_code in (400, 422)   # needs confirm
    assert client.delete(f"/api/datasets/{ds['id']}/samples/{empty['id']}", params={"confirm": "true"}).status_code == 200

    m = client.post(f"/api/datasets/{ds['id']}/manifests", json={"val_fraction": 0.0})
    assert m.status_code == 200, m.text
    train_manifest = ctx.datasets.dir(ds["id"]) / m.json()["train_manifest"]
    lines = [json.loads(ln) for ln in train_manifest.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 2
    assert all({"audio", "text"} <= set(ln) for ln in lines)
    assert any("សួស្តី" in ln["text"] for ln in lines), "Khmer must be written as real UTF-8, not escaped"
    for ln in lines:
        assert Path(ln["audio"]).is_absolute() and Path(ln["audio"]).exists()
        assert "ref_audio" not in ln or Path(ln["ref_audio"]).exists()


def test_training_is_gated_when_unsupported_and_never_fakes_progress(client: TestClient, ctx, monkeypatch):
    monkeypatch.setattr(training_mod.hardware, "probe_torch",
                        lambda: {"installed": True, "cuda_available": False, "version": "x", "error": None,
                                 "mps_available": False, "cuda_devices": []}, raising=False)
    cap = client.get("/api/training/capability").json()
    assert cap["supported"] is False and cap["reasons"]
    ds = _dataset(client).json()
    r = client.post("/api/training/runs", json={"config": {"dataset_id": ds["id"], "name": "t", "num_iters": 20}})
    assert r.status_code in (400, 409, 422), "training must refuse to start where it is unsupported"
    assert client.get("/api/training/runs").json()["items"] == []


def test_training_config_validation(client: TestClient):
    ds = _dataset(client).json()
    for bad in ({"learning_rate": 5}, {"num_iters": 1}, {"lora_rank": 0}, {"batch_size": 0}):
        r = client.post("/api/training/runs", json={"config": {"dataset_id": ds["id"], **bad}})
        assert r.status_code == 422, bad


def test_training_yaml_generation_is_safe():
    cfg = {"pretrained_path": "/models/voxcpm2", "train_manifest": "/data/it's here.jsonl", "lr": 0.0001,
           "lora": {"enable_lm": True, "r": 32}, "flag": True, "none": None, "name": "multi: line\nbreak"}
    text = training_mod.dump_yaml(cfg)
    import yaml
    assert yaml.safe_load(text) == cfg


def test_training_step_regex_parses_official_log_format():
    m = training_mod._STEP_RE.search("[train] step 120: loss/diff=0.4321, loss/stop=0.01, lr=1e-04")
    assert m and m.group("split") == "train" and int(m.group("step")) == 120
    assert "loss/diff=0.4321" in m.group("rest")

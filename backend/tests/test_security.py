"""Localhost-only access, origin guard, path traversal, upload validation, destructive-action confirmation."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .conftest import FakeEngine, mark_model_installed, write_tone


def test_non_local_host_header_is_rejected(root: Path, engine: FakeEngine):
    mark_model_installed(root)
    with TestClient(create_app(root, engine), base_url="http://evil.example.com") as c:
        assert c.get("/api/health").status_code == 400


@pytest.mark.parametrize("host", ["http://localhost", "http://127.0.0.1"])
def test_localhost_hosts_are_accepted(root: Path, engine: FakeEngine, host: str):
    with TestClient(create_app(root, engine), base_url=host) as c:
        assert c.get("/api/health").status_code == 200


def test_cross_origin_writes_are_blocked_but_reads_work(client: TestClient):
    evil = {"Origin": "https://evil.example.com"}
    r = client.post("/api/tts", json={"text": "hello world"}, headers=evil)
    assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden_origin"
    assert client.put("/api/settings", json={}, headers=evil).status_code == 403
    ok = {"Origin": "http://localhost:5173"}
    assert client.get("/api/health", headers=ok).status_code == 200


def test_same_origin_loopback_on_custom_port_is_allowed(root, engine):
    """A custom --port must keep working: the page's own origin equals the Host the server was reached on."""
    with TestClient(create_app(root, engine), base_url="http://127.0.0.1:9123") as c:
        same = {"Origin": "http://127.0.0.1:9123"}
        assert c.put("/api/pronunciation", json={"entries": []}, headers=same).status_code == 200
        # a different loopback port is a different website and stays blocked
        other = {"Origin": "http://127.0.0.1:9999"}
        assert c.put("/api/pronunciation", json={"entries": []}, headers=other).status_code == 403
        # a foreign site cannot pose as same-origin by matching the Host it sends
        spoof = {"Origin": "http://evil.example.com:9123"}
        assert c.put("/api/pronunciation", json={"entries": []}, headers=spoof).status_code == 403


def test_cors_does_not_allow_foreign_origin(client: TestClient):
    r = client.options("/api/tts", headers={"Origin": "https://evil.example.com", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}


@pytest.mark.parametrize("bad_id", ["..", "../etc", "a%2f..%2fb", "GEN-UPPER", "x" * 100, "gen id"])
def test_ids_in_urls_cannot_traverse(client: TestClient, bad_id: str):
    for url in (f"/api/generations/{bad_id}", f"/api/profiles/{bad_id}", f"/api/projects/{bad_id}",
                f"/api/generations/{bad_id}/audio"):
        r = client.get(url)
        assert r.status_code in (400, 404, 422), (url, r.status_code)
        assert "root:" not in r.text


def test_upload_rejects_non_audio_even_with_audio_extension(client: TestClient):
    r = client.post("/api/editor/items", files={"file": ("evil.wav", io.BytesIO(b"MZ\x90\x00 not audio at all"), "audio/wav")})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_audio"
    assert r.json()["error"]["message"]


def test_upload_rejects_empty_and_disallowed_extension(client: TestClient, tmp_path: Path):
    empty = client.post("/api/editor/items", files={"file": ("a.wav", io.BytesIO(b""), "audio/wav")})
    assert empty.status_code == 422 and empty.json()["error"]["code"] == "invalid_audio"
    tone = write_tone(tmp_path / "tone.wav")
    r = client.post("/api/editor/items", files={"file": ("payload.exe", tone.read_bytes(), "application/octet-stream")})
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_audio"


def test_upload_filename_cannot_escape_storage(client: TestClient, ctx, tmp_path: Path):
    tone = write_tone(tmp_path / "tone2.wav")
    r = client.post("/api/editor/items", files={"file": ("../../../../tmp/pwned.wav", tone.read_bytes(), "audio/wav")})
    assert r.status_code == 200, r.text
    assert not Path("/tmp/pwned.wav").exists()
    for p in ctx.paths.storage.rglob("*"):
        assert str(p.resolve()).startswith(str(ctx.paths.root.resolve()))


def test_destructive_endpoints_require_confirm(client: TestClient):
    for url in ("/api/projects/proj-000000000000", "/api/profiles/voice-000000000000",
                "/api/generations/gen-000000000000", "/api/datasets/data-000000000000"):
        r = client.delete(url)
        assert r.status_code in (400, 422), (url, r.status_code, r.text)


def test_error_responses_never_leak_stack_traces(client: TestClient):
    r = client.get("/api/generations/gen-000000000000")
    assert r.status_code == 404
    body = r.json()["error"]
    assert set(body) >= {"code", "message"} and "Traceback" not in r.text and "/home/" not in r.text


def test_job_stream_summaries_hide_request_and_logs(client: TestClient):
    r = client.post("/api/tts", json={"text": "A private script that should not be broadcast."})
    assert r.status_code == 200
    jobs = client.get("/api/jobs").json()["items"]
    assert jobs and all("request" not in j and "logs" not in j for j in jobs)


def test_no_telemetry_env_is_enabled(client: TestClient):
    import os
    assert os.environ.get("HF_HUB_DISABLE_TELEMETRY") == "1"
    assert os.environ.get("ANONYMIZED_TELEMETRY", "False").lower() in ("false", "0")


def test_unknown_api_paths_are_json_404_even_when_the_web_app_is_served(root, engine, tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>app</html>")
    monkeypatch.setenv("VCS_FRONTEND_DIST", str(dist))
    with TestClient(create_app(root, engine), base_url="http://localhost") as c:
        r = c.get("/api/does-not-exist")
        assert r.status_code == 404 and r.headers["content-type"].startswith("application/json")
        assert c.get("/studio").text == "<html>app</html>"          # client-side routes still get the app
        assert c.get("/..%2f..%2fetc/passwd").status_code in (200, 404)
        assert "root:" not in c.get("/%2e%2e/%2e%2e/etc/passwd").text

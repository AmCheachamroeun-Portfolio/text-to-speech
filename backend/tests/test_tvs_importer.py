"""Cross-project check: packages exported by this app must pass Tech Video Studio's OWN importer.

Opt-in because it needs a Tech Video Studio checkout with ``npm install`` done. Point ``TVS_DIR`` at it:

    TVS_DIR=/path/to/tech-video-studio .venv/bin/python -m pytest tests/test_tvs_importer.py -q

The importer runs with ``--dry-run`` so nothing in Tech Video Studio is written or modified.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from .conftest import wait_job

TVS = Path(os.environ.get("TVS_DIR", "")).expanduser()
pytestmark = pytest.mark.skipif(not os.environ.get("TVS_DIR") or not (TVS / "package.json").exists() or shutil.which("npm") is None,
                                reason="set TVS_DIR to a Tech Video Studio checkout (with node_modules) to run the real importer")

MIXED = ("# Hook\nហេតុអ្វីបានជាគេហទំព័រយឺត? Let us find out about React and the API.\n\n"
         "# Request\nព្រោះ browser ស្នើសុំទំព័រពី server។ The server answers with HTML.\n\n# Close\nអរគុណសម្រាប់ការមើល។")


def _importer(target: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["npm", "run", "--silent", "narration:import", "--", str(target), "--dry-run"], cwd=TVS,
                          capture_output=True, text=True, timeout=300, check=False)


def _make(client: TestClient, script: str, language: str = "mixed") -> str:
    p = client.post("/api/projects", json={"name": "Khmer mixed demo", "script": script, "kind": "narration",
                                           "language": language}).json()
    r = client.post(f"/api/narration/projects/{p['id']}/generate", json={})
    assert wait_job(client, r.json()["id"], timeout=60)["status"] == "completed"
    return str(p["id"])


@pytest.mark.parametrize("opts", [
    {"output": "folder", "include_segment_files": True},
    {"output": "folder", "include_segment_files": False},
    {"output": "zip"},
    {"output": "folder", "audio_format": "mp3"},
])
def test_tech_video_studio_accepts_the_package(client: TestClient, ctx: Any, opts: dict[str, Any]):
    pid = _make(client, MIXED)
    out = client.post(f"/api/narration/projects/{pid}/export", json=opts)
    assert out.status_code == 200, out.text
    body = out.json()
    target = ctx.paths.exports / (body["folder"] or body["zip"])
    res = _importer(target)
    assert res.returncode == 0, f"{res.stdout}\n{res.stderr}"
    assert "NOT IMPORTED" not in res.stdout + res.stderr


def test_tech_video_studio_rejects_a_tampered_package(client: TestClient, ctx: Any):
    """Sanity check that the check above can fail: break the timing and the importer must say so."""
    pid = _make(client, MIXED)
    body = client.post(f"/api/narration/projects/{pid}/export", json={}).json()
    pkg = ctx.paths.exports / body["folder"]
    t = (pkg / "timing.json").read_text(encoding="utf-8")
    (pkg / "timing.json").write_text(t.replace('"startMs": 0', '"startMs": 99999999', 1), encoding="utf-8")
    assert _importer(pkg).returncode != 0


def test_tech_video_studio_accepts_a_converted_classic_project(client: TestClient, ctx: Any):
    """An existing classic project (already generated) is converted without regenerating, exported as folder and ZIP,
    and Tech Video Studio's own importer accepts both."""
    classic = client.post("/api/projects", json={"name": "tech-studio-demo-v3", "script": MIXED, "split": "headings"}).json()
    r = client.post(f"/api/projects/{classic['id']}/generate", json={"merge": True})
    assert wait_job(client, r.json()["id"], timeout=60)["status"] == "completed"
    new = client.post(f"/api/narration/projects/{classic['id']}/convert", json={}).json()
    out = client.post(f"/api/narration/projects/{new['id']}/export", json={"output": "both", "include_segment_files": True})
    assert out.status_code == 200, out.text
    for name in (out.json()["folder"], out.json()["zip"]):
        res = _importer(ctx.paths.exports / name)
        assert res.returncode == 0, f"{res.stdout}\n{res.stderr}"
        assert "NOT IMPORTED" not in res.stdout + res.stderr

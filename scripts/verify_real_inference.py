"""Real-inference check. Starts a private server on a free port (or uses a running one) and runs the app's own
model test, which loads VoxCPM2, generates audio and writes .vcs-verification.json only if that really worked."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"


def call(base: str, method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read())["error"]
        except Exception:  # noqa: BLE001
            err = {"message": str(e)}
        sys.exit(f"FAILED: {err.get('message')}\n{err.get('hint') or ''}")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> int:
    port = free_port()
    base = f"http://127.0.0.1:{port}/api"
    env = {**os.environ, "VCS_ROOT": os.environ.get("VCS_ROOT", str(ROOT))}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
                            cwd=BACKEND, env=env)
    try:
        for _ in range(60):
            try:
                call(base, "GET", "/health")
                break
            except SystemExit:
                raise
            except Exception:  # noqa: BLE001
                time.sleep(0.5)
        models = call(base, "GET", "/models")
        if not models["installed"]["installed"]:
            print("The model is not downloaded yet. Open the app, go to Models and press 'Download model', then run this again.")
            return 2
        print("Running a real test generation (the first run loads a 2B-parameter model and can take a few minutes)...")
        job = call(base, "POST", "/models/test")
        while True:
            j = call(base, "GET", f"/jobs/{job['id']}")
            print(f"  {j['status']:<16} {j.get('stage_label') or ''}", flush=True)
            if j["status"] in ("completed", "failed", "cancelled", "interrupted"):
                break
            time.sleep(3)
        if j["status"] != "completed":
            print(f"\nNOT VERIFIED: {j.get('error')}\n{j.get('error_hint') or ''}")
            return 1
        v = call(base, "GET", "/models")["verification"]
        print("\nVERIFIED by real inference:")
        print(json.dumps(v, indent=2))
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())

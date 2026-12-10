"""Real end-to-end check of Microsoft Edge TTS. Run it with ``./scripts/verify-edge-tts.sh``.

It drives the real app (Lite mode, loopback only) against Microsoft's online service, using a throwaway data folder so
your projects, audio and voice profiles are not touched. Only the fixed sample sentences below are sent to Microsoft
(after your pronunciation dictionary, if you have one, which is copied read-only).

It proves that speech was returned, decoded, assembled and exported. It cannot judge pronunciation: listen to the files.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]

PISETH, SREYMOM, ENGLISH = "km-KH-PisethNeural", "km-KH-SreymomNeural", "en-US-AriaNeural"
TERMS = ["API", "REST", "JSON", "React", "Vue", "Client", "Server", "Request", "Response", "Database", "CSR", "SSR", "JWT",
         "SQL", "Docker", "Kubernetes", "OAuth"]
KHMER_TEXT = "សួស្តី! ថ្ងៃនេះយើងនឹងរៀនអំពីរបៀបដែលគេហទំព័រដំណើរការ។"
ENGLISH_TEXT = "Hello. Today we will look at how a web page is built, one request at a time."
MIXED_TEXT = ("ពេល Client ផ្ញើ Request ទៅ Server, API ឆ្លើយតបដោយ Response ជា JSON។ "
              "យើងក៏ប្រើ REST, SQL, Database, JWT និង OAuth។ React និង Vue អាចធ្វើ CSR ឬ SSR ជាមួយ Docker និង Kubernetes។")
BATCH_SCRIPT = ("# Hook\nហេតុអ្វីបានជាគេហទំព័រខ្លះផ្ទុកយឺត? Let us look at what happens.\n\n"
                "# Request\nពេល Client ផ្ញើ Request ទៅ Server, API ឆ្លើយតបជា JSON។\n\n"
                "# Render\nReact និង Vue អាចធ្វើ CSR ឬ SSR បាន។\n\n# Close\nអរគុណសម្រាប់ការមើល។")

SINGLES = [("1-piseth-khmer", PISETH, KHMER_TEXT), ("2-sreymom-khmer", SREYMOM, KHMER_TEXT),
           ("3-english", ENGLISH, ENGLISH_TEXT), ("4-piseth-mixed-terms", PISETH, MIXED_TEXT),
           ("5-sreymom-mixed-terms", SREYMOM, MIXED_TEXT)]


class Failed(Exception):
    pass


class Api:
    def __init__(self, port: int) -> None:
        self.base = f"http://127.0.0.1:{port}/api"
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # this computer: never via a proxy

    def __call__(self, method: str, path: str, body: Any = None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, method=method, data=data, headers={"Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=180) as r:
                raw = r.read()
                return json.loads(raw) if r.headers.get_content_type() == "application/json" else raw
        except urllib.error.HTTPError as exc:
            try:
                err = json.loads(exc.read())["error"]
                raise Failed(f"{err['message']} {err.get('hint') or ''}".strip()) from None
            except (ValueError, KeyError, TypeError):
                raise Failed(f"The app answered HTTP {exc.code} for {path}.") from None

    def wait(self, job_id: str, limit_s: float = 600) -> dict[str, Any]:
        end = time.monotonic() + limit_s
        while time.monotonic() < end:
            job = self("GET", f"/jobs/{job_id}")
            if job["status"] in ("completed", "failed", "cancelled"):
                if job["status"] != "completed":
                    raise Failed(f"{job.get('error') or job['status']} {job.get('error_hint') or ''}".strip())
                return job
            time.sleep(0.25)
        raise Failed("The job did not finish in time.")


def start_server(root: Path, edge_client: Any) -> tuple[Any, int]:
    import uvicorn

    from app.main import create_app

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = int(s.getsockname()[1])
    server = uvicorn.Server(uvicorn.Config(create_app(root, edge_client=edge_client), host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    api = Api(port)
    for _ in range(100):
        try:
            api("GET", "/health")
            return server, port
        except (OSError, Failed):
            time.sleep(0.2)
    raise Failed("The test server did not start.")


def run(api: Api, root: Path, listen: Path) -> int:
    synthetic = False

    voices = api("GET", "/engines/edge-tts/voices?refresh=true")
    names = {v["id"] for v in voices["voices"]}
    print(f"Voice list: {len(names)} voices, source: {voices['source']}")
    if voices["source"] != "online":
        raise Failed(f"The online voice list could not be loaded. {(voices.get('error') or {}).get('message', '')}".strip())
    for v in (PISETH, SREYMOM, ENGLISH):
        print(f"  {'found  ' if v in names else 'MISSING'} {v}")

    print("\nSingle generations")
    for name, voice, text in SINGLES:
        started = time.monotonic()
        r = api("POST", "/tts", {"text": text, "title": name, "engine": "edge-tts", "engine_settings": {"voice": voice}})
        api.wait(r["job"]["id"])
        took = time.monotonic() - started
        meta = api("GET", f"/generations/{r['generation']['id']}")
        synthetic = synthetic or bool(meta.get("synthetic"))
        (listen / f"{name}.wav").write_bytes(api("GET", f"/generations/{meta['id']}/download?format=wav"))
        print(f"  ok  {name:24s} {meta['duration_s']:6.2f} s of audio in {took:5.1f} s")

    print("\nBatch (several segments, one regeneration, assembly, export)")
    started = time.monotonic()
    project = api("POST", "/projects", {"name": "Edge verification", "kind": "narration", "script": BATCH_SCRIPT, "language": "mixed",
                                        "engine": "edge-tts", "engine_settings": {"voice": PISETH}})
    base = f"/narration/projects/{project['id']}"
    api.wait(api("POST", f"{base}/generate", {})["id"])
    timeline = api("GET", f"{base}/timeline")
    print(f"  ok  generated {len(timeline['entries'])} segments in {time.monotonic() - started:.1f} s")
    started = time.monotonic()
    api.wait(api("POST", f"{base}/generate", {"phrase_ids": [timeline["entries"][1]["id"]], "force": True})["id"])
    timeline = api("GET", f"{base}/timeline")
    print(f"  ok  regenerated segment 2 in {time.monotonic() - started:.1f} s; timeline is {timeline['total_ms']} ms")
    out = api("POST", f"{base}/export", {"output": "both", "include_segment_files": True})
    if not out["validation"]["ok"]:
        raise Failed("The exported package did not pass validation.")
    package = root / "exports" / out["zip"]
    shutil.copy2(root / "exports" / out["folder"] / "narration.wav", listen / "6-batch-narration.wav")
    print(f"  ok  export passed validation: {out['duration_ms']} ms")

    print(f"\nListen to:        {listen}")
    print(f"Studio ZIP:       {package}")
    print("  Import check:   ./scripts/verify-tvs-import.sh <path-to-tech-video-studio> " + str(package))
    if synthetic:
        print("\nTEST DOUBLE: these files are tones, not speech. Nothing was sent to Microsoft.")
    else:
        print("\nGeneration worked. Pronunciation is NOT checked by this script: listen to the files, especially these terms:")
        print("  " + ", ".join(TERMS))
    return 0


def main(edge_client: Any = None) -> int:
    user_storage = Path(os.environ.get("VCS_STORAGE") or REPO / "storage").expanduser()
    root = Path(tempfile.mkdtemp(prefix="vcs-edge-check-")).resolve()
    listen = root / "listen"
    listen.mkdir()
    (root / "storage").mkdir()
    dictionary = user_storage / "pronunciation.json"
    if dictionary.is_file():
        shutil.copy2(dictionary, root / "storage" / "pronunciation.json")
    os.environ.update(VCS_MODE="lite", VCS_ROOT=str(root), VCS_STORAGE=str(root / "storage"))
    sys.path.insert(0, str(REPO / "backend"))

    print("This sends a few fixed sample sentences to Microsoft's online speech service. Your projects are not used.\n")
    server = None
    try:
        server, port = start_server(root, edge_client)
        return run(Api(port), root, listen)
    except Failed as exc:
        print(f"\nFAILED: {exc}")
        print("If this is a work network that blocks the service, that is the network's decision; do not work around it.")
        return 1
    finally:
        if server is not None:
            server.should_exit = True


if __name__ == "__main__":
    raise SystemExit(main())

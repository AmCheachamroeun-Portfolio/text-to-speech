"""TEST-ONLY server for browser (UI) checks without the real model.

Runs the real app and the real built frontend, but swaps VoxCPM2 for the labelled ``FakeEngine`` and Microsoft's
online service for ``FakeEdgeClient`` (both sine tones, not speech; nothing is sent over the network). Used to confirm
that the UI, jobs, SSE, timing and exports are wired together. It says nothing about speech
quality. Usage:  python tests/ui_harness.py <data-root> [port]
"""

from __future__ import annotations

import sys
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from conftest import FakeEdgeClient, FakeEngine, mark_model_installed  # noqa: E402

from app.main import create_app  # noqa: E402

if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    root.mkdir(parents=True, exist_ok=True)
    mark_model_installed(root)
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 8001
    uvicorn.run(create_app(root, FakeEngine(), FakeEdgeClient()), host="127.0.0.1", port=port, log_level="warning")

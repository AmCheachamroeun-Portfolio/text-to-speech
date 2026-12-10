"""Read-only readiness report used by ``./start.sh --check``. Starts no server and changes nothing.

Reports the speech engines, the AI runtime, detected hardware, and whether the model files are present. "Detected" is never presented as
"works": a device counts as verified only if a real test generation recorded it (Models page or verify-real-inference.sh).
"""

from __future__ import annotations

import importlib.metadata
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.settings import SettingsStore, app_mode, project_root, resolve_paths  # noqa: E402
from app.services import hardware  # noqa: E402

OK, WARN, BAD = "\033[32m✓\033[0m", "\033[33m!\033[0m", "\033[31m✗\033[0m"


def line(mark: str, text: str) -> None:
    print(f"  {mark} {text}")


def gb(n: float) -> str:
    return f"{n / 1024 ** 3:.1f} GB"


def main() -> int:
    root = project_root()
    settings = SettingsStore(resolve_paths(root).settings_file).load()
    paths = resolve_paths(root, settings)
    print("Microsoft Edge TTS (online)")
    try:
        line(OK, f"edge-tts {importlib.metadata.version('edge-tts')} installed (the service itself is not contacted by this check)")
    except importlib.metadata.PackageNotFoundError:
        line(BAD, "edge-tts is not installed: run ./start.sh --setup")
    if app_mode() == "lite":
        print("VoxCPM2: off in Lite mode (not imported, nothing downloaded)")
        print(f"Audio is saved in: {paths.generated}")
        return 0
    hw = hardware.detect(paths.storage if paths.storage.exists() else root, settings.runtime.device)

    print("AI runtime (VoxCPM2)")
    t = hw["runtime"]["torch"]
    line(OK if t["installed"] else BAD, f"PyTorch {t['version']}" if t["installed"] else "PyTorch not installed")
    v = hw["runtime"]["voxcpm_version"]
    line(OK if v else BAD, f"voxcpm {v}" if v else "voxcpm package not installed")
    if not (t["installed"] and v):
        print("    -> only needed for VoxCPM2: run ./start.sh --full and accept the install")

    print("Hardware (detected; not proof that it works)")
    acc = hw["acceleration"]
    cpu = hw["cpu"]
    line(OK, f"{cpu['model'] or cpu['architecture']}  ({'Apple Silicon' if cpu['apple_silicon'] else cpu['architecture']})")
    line(OK, f"memory {gb(hw['memory']['total_bytes'])} total, {gb(hw['memory']['available_bytes'])} available")
    line(OK if hw["disk"]["free_bytes"] > 15 * 1024 ** 3 else WARN, f"disk free {gb(hw['disk']['free_bytes'])}")
    line(OK if acc["cuda"]["available"] else WARN, "CUDA " + ("available" if acc["cuda"]["available"] else "not available"))
    line(OK if acc["mps"]["available"] else WARN, "Apple GPU (MPS) " + ("available" if acc["mps"]["available"] else "not available"))
    print(f"    recommended device: {acc['recommended_device'].upper()}  |  {acc['note']}")
    for w in hw["warnings"]:
        line(WARN, w)

    print("Model (VoxCPM2)")
    model_dir = paths.model_dir
    try:
        man = json.loads((model_dir / ".vcs-manifest.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        man = None
    if man and man.get("complete") and (model_dir / "config.json").exists():
        size = sum(p.stat().st_size for p in model_dir.rglob("*") if p.is_file())
        line(OK, f"downloaded ({gb(size)}) at {model_dir}")
        try:
            ver = json.loads((model_dir / ".vcs-verification.json").read_text(encoding="utf-8"))
            line(OK, f"verified by a real test generation on {ver['device']} "
                     f"({ver['audio_seconds']:.1f} s of audio in {ver['generation_seconds']:.1f} s)")
        except (OSError, json.JSONDecodeError, KeyError):
            line(WARN, "not yet verified. Open Models -> 'Run a test generation' (or ./scripts/verify-real-inference.sh)")
    else:
        line(BAD, f"not downloaded (expected in {model_dir}). It is several GB; the app asks before downloading.")
    print(f"Audio is saved in: {paths.generated}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

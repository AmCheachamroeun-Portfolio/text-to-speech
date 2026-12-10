"""Hardware detection and live resource monitoring.

Only values that were actually measured are returned. Anything unavailable is ``None`` with a
reason, and acceleration is reported as *detected*, never as *verified*: verification only comes
from a real test inference (see ``ModelManager.test_inference``).
"""

from __future__ import annotations

import importlib.util
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import psutil

from ..core.settings import app_mode
from . import audio

GB = 1024 ** 3

# Rough memory needs for VoxCPM2 (2B parameters). Labelled as estimates in the API/UI.
EST_MEMORY_GB = {"cuda": 8.0, "mps": 10.0, "cpu": 6.0}

_torch_probe: dict[str, Any] | None = None


def _sysctl(name: str) -> str | None:
    try:
        out = subprocess.run(["sysctl", "-n", name], capture_output=True, text=True, timeout=3, check=False)
        return out.stdout.strip() or None
    except (OSError, subprocess.TimeoutExpired):
        return None


def _cpu_model() -> str | None:
    if sys.platform == "darwin":
        return _sysctl("machdep.cpu.brand_string")
    if sys.platform.startswith("linux"):
        try:
            for line in Path("/proc/cpuinfo").read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.lower().startswith(("model name", "hardware")):
                    return line.split(":", 1)[1].strip()
        except OSError:
            pass
    return platform.processor() or None


def probe_torch(refresh: bool = False) -> dict[str, Any]:
    """Import PyTorch once (lazily) and report its accelerators. Cached."""
    global _torch_probe
    info: dict[str, Any] = {"installed": False, "version": None, "cuda_available": False, "cuda_version": None,
                            "cuda_devices": [], "mps_built": False, "mps_available": False, "error": None}
    if app_mode() == "lite":                      # never import PyTorch in Lite mode, even when it is installed
        info["error"] = "Lite mode: PyTorch is not loaded."
        return info
    if _torch_probe is not None and not refresh:
        return _torch_probe
    if importlib.util.find_spec("torch") is None:
        info["error"] = "PyTorch is not installed (install requirements-ai.txt)."
        _torch_probe = info
        return info
    try:
        import torch

        info.update(installed=True, version=str(torch.__version__))
        info["cuda_available"] = bool(torch.cuda.is_available())
        info["cuda_version"] = getattr(torch.version, "cuda", None)
        if info["cuda_available"]:
            for i in range(torch.cuda.device_count()):
                props = torch.cuda.get_device_properties(i)
                info["cuda_devices"].append({"index": i, "name": props.name, "total_memory_bytes": int(props.total_memory),
                                             "compute_capability": f"{props.major}.{props.minor}"})
        mps = getattr(torch.backends, "mps", None)
        if mps is not None:
            info["mps_built"] = bool(mps.is_built())
            info["mps_available"] = bool(mps.is_available())
    except Exception as exc:  # pragma: no cover - depends on the user's environment
        info["error"] = f"PyTorch failed to import: {exc}"
    _torch_probe = info
    return info


def voxcpm_version() -> str | None:
    if importlib.util.find_spec("voxcpm") is None:
        return None
    try:
        from importlib.metadata import version
        return version("voxcpm")
    except Exception:
        return "unknown"


def disk_usage(path: Path) -> dict[str, Any]:
    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    du = shutil.disk_usage(probe)
    return {"path_exists": path.exists(), "total_bytes": du.total, "free_bytes": du.free, "used_bytes": du.used}


def detect(storage_path: Path, preferred_device: str = "auto") -> dict[str, Any]:
    vm = psutil.virtual_memory()
    system = platform.system()
    machine = platform.machine().lower()
    apple_silicon = system == "Darwin" and machine in ("arm64", "aarch64")
    torch_info = probe_torch()
    cuda = torch_info["cuda_available"]
    mps = torch_info["mps_available"]

    recommended = "cuda" if cuda else "mps" if mps else "cpu"
    warnings: list[str] = []
    ram_gb = vm.total / GB
    if not torch_info["installed"] and app_mode() != "lite":
        warnings.append("PyTorch / VoxCPM runtime is not installed, so VoxCPM2 is unavailable. "
                        "Run ./start.sh --full to install it, or use Microsoft Edge TTS.")
    if apple_silicon and not mps and torch_info["installed"]:
        warnings.append("Apple Silicon detected but PyTorch reports MPS as unavailable; generation would fall back to the CPU.")
    if recommended == "mps" and ram_gb < 16:
        warnings.append(f"This Mac has {ram_gb:.0f} GB of memory. VoxCPM2 runs in float32 on MPS and needs roughly "
                        f"{EST_MEMORY_GB['mps']:.0f} GB (estimate); expect swapping or out-of-memory errors.")
    if recommended == "cpu" and ram_gb < 8 and torch_info["installed"]:
        warnings.append(f"Only {ram_gb:.0f} GB of memory is available; the model may not fit.")
    if recommended == "cpu" and torch_info["installed"]:
        warnings.append("No GPU acceleration detected. CPU generation works but is slow.")
    if cuda:
        vram = max(d["total_memory_bytes"] for d in torch_info["cuda_devices"]) / GB
        if vram < EST_MEMORY_GB["cuda"]:
            warnings.append(f"The GPU has {vram:.1f} GB VRAM; VoxCPM2 needs about {EST_MEMORY_GB['cuda']:.0f} GB (official figure).")

    disk = disk_usage(storage_path)
    return {
        "os": {"system": system, "release": platform.release(), "version": platform.version()[:120],
               "python": platform.python_version()},
        "cpu": {"architecture": platform.machine(), "model": _cpu_model(), "apple_silicon": apple_silicon,
                "physical_cores": psutil.cpu_count(logical=False), "logical_cores": psutil.cpu_count(logical=True)},
        "memory": {"total_bytes": vm.total, "available_bytes": vm.available},
        "disk": disk,
        "acceleration": {
            "cuda": {"available": cuda, "version": torch_info["cuda_version"], "devices": torch_info["cuda_devices"]},
            "mps": {"built": torch_info["mps_built"], "available": mps},
            "cpu": {"available": True},
            "recommended_device": recommended,
            "selected_device": recommended if preferred_device == "auto" else preferred_device,
            "verified": False,  # only a real test inference may set this (see model manager)
            "note": "Detected, not yet verified. Run a test inference in Models to verify.",
        },
        "runtime": {"torch": {k: torch_info[k] for k in ("installed", "version", "error")},
                    "voxcpm_version": voxcpm_version(), "tools": audio.tool_versions()},
        "estimated_model_memory_gb": EST_MEMORY_GB,
        "warnings": warnings,
        "training_supported": cuda,
        "training_note": None if cuda else (
            "The official VoxCPM fine-tuning guide lists CUDA 12+ GPUs. No CUDA GPU was detected, so training is disabled "
            "on this computer (dataset preparation still works)."),
    }


def live_usage(device_in_use: str | None = None) -> dict[str, Any]:
    """Measured, current usage. Unavailable metrics are ``None`` with a reason."""
    vm = psutil.virtual_memory()
    proc = psutil.Process(os.getpid())
    rss = proc.memory_info().rss
    out: dict[str, Any] = {
        "cpu_percent": psutil.cpu_percent(interval=None),
        "ram_used_bytes": vm.total - vm.available,
        "ram_total_bytes": vm.total,
        "process_rss_bytes": rss,
        "gpu": {"available": False, "reason": "No GPU memory API available for the active device."},
    }
    info = _torch_probe
    if info and info.get("installed") and "torch" in sys.modules:
        import torch  # already imported by probe_torch

        try:
            if device_in_use and device_in_use.startswith("cuda") and torch.cuda.is_available():
                free, total = torch.cuda.mem_get_info()
                out["gpu"] = {"available": True, "kind": "cuda", "used_bytes": total - free, "total_bytes": total}
            elif device_in_use == "mps" and info.get("mps_available"):
                out["gpu"] = {"available": True, "kind": "mps",
                              "used_bytes": int(torch.mps.current_allocated_memory()), "total_bytes": None,
                              "note": "Allocated by PyTorch; MPS shares unified memory with the system."}
        except Exception as exc:  # pragma: no cover
            out["gpu"] = {"available": False, "reason": f"GPU memory query failed: {exc}"}
    return out

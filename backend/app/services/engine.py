"""Speech engine abstraction + the VoxCPM2 adapter.

``VoxCPMEngine`` is the only place that touches the official ``voxcpm`` package. Everything else in the
app talks to the small ``Engine`` interface, which also lets automated tests plug in a clearly-labelled
fake engine (tests only — the shipped app never fabricates audio).
"""

from __future__ import annotations

import gc
import json
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from ..core.errors import ModelNotReady, RuntimeUnavailable


@dataclass
class SynthRequest:
    text: str                                   # already contains the (voice / style) prefix, if any
    reference_wav: Path | None = None           # timbre reference (controllable cloning)
    prompt_wav: Path | None = None              # continuation prompt (hi-fi cloning); needs prompt_text
    prompt_text: str | None = None
    cfg_value: float = 2.0
    inference_timesteps: int = 10
    seed: int | None = None
    normalize: bool = False
    denoise: bool = False
    retry_badcase: bool = True


@dataclass
class LoadOptions:
    model_dir: Path
    device: str = "auto"
    load_denoiser: bool = False
    optimize: bool = True
    lora_dir: Path | None = None


class Engine(Protocol):
    name: str

    def is_loaded(self) -> bool: ...
    def load(self, opts: LoadOptions) -> dict[str, Any]: ...
    def unload(self) -> None: ...
    def synthesize(self, req: SynthRequest) -> tuple[np.ndarray, int]: ...
    def set_lora_active(self, active: bool) -> None: ...
    def runtime_info(self) -> dict[str, Any]: ...


def _free_accelerator_memory() -> None:
    gc.collect()
    if "torch" not in sys.modules:
        return
    import torch

    try:
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        mps = getattr(torch.backends, "mps", None)
        if mps is not None and mps.is_available():
            torch.mps.empty_cache()
    except Exception:
        pass


class VoxCPMEngine:
    """Adapter around ``voxcpm.VoxCPM`` (verified against voxcpm 2.0.3)."""

    name = "voxcpm2"

    def __init__(self) -> None:
        self._model: Any = None
        self._lock = threading.RLock()
        self._info: dict[str, Any] = {}
        self._lora_loaded = False

    def is_loaded(self) -> bool:
        return self._model is not None

    def check_runtime(self) -> None:
        """Fail early, with a clear message, if the voxcpm package cannot be imported."""
        if self._model is not None:
            return
        import importlib.util

        if importlib.util.find_spec("voxcpm") is None or importlib.util.find_spec("torch") is None:
            raise RuntimeUnavailable(
                "The VoxCPM2 runtime (PyTorch + voxcpm) is not installed.",
                hint="Run scripts/install-ai-runtime.sh, then restart the app.",
            )

    def runtime_info(self) -> dict[str, Any]:
        return dict(self._info)

    def load(self, opts: LoadOptions) -> dict[str, Any]:
        with self._lock:
            if self._model is not None:
                self.unload()
            try:
                from voxcpm import VoxCPM  # type: ignore[import-not-found]
            except Exception as exc:
                raise RuntimeUnavailable(
                    "The VoxCPM runtime is not installed in this Python environment.",
                    hint="Run scripts/install-ai-runtime.sh (installs voxcpm and PyTorch).") from exc
            if not (opts.model_dir / "config.json").exists():
                raise ModelNotReady("VoxCPM2 is not downloaded yet.", hint="Open Models and download VoxCPM2.")

            kwargs: dict[str, Any] = {
                "hf_model_id": str(opts.model_dir),            # a local directory: no network access
                "load_denoiser": opts.load_denoiser,
                "device": None if opts.device == "auto" else opts.device,
            }
            # torch.compile optimisation is CUDA-only in voxcpm; keep it off everywhere else.
            want_cuda = opts.device in ("auto", "cuda") or opts.device.startswith("cuda")
            kwargs["optimize"] = bool(opts.optimize and want_cuda and _cuda_available())
            lora_path: str | None = None
            if opts.lora_dir is not None:
                lora_cfg = _read_lora_config(opts.lora_dir)
                kwargs["lora_config"] = lora_cfg
                lora_path = str(opts.lora_dir)
                kwargs["lora_weights_path"] = lora_path

            started = time.perf_counter()
            try:
                model = VoxCPM.from_pretrained(**kwargs)
            except MemoryError as exc:
                raise RuntimeUnavailable("Not enough memory to load VoxCPM2.",
                                         hint="Close other apps, or choose CPU if GPU memory is the limit.") from exc
            except Exception as exc:
                msg = str(exc)
                if "out of memory" in msg.lower():
                    raise RuntimeUnavailable("The device ran out of memory while loading the model.",
                                             hint="Close other applications and try again.") from exc
                raise RuntimeUnavailable(f"Loading VoxCPM2 failed: {msg[:300]}",
                                         hint="Check Models → Health check, or re-download the model.") from exc
            self._model = model
            self._lora_loaded = lora_path is not None
            tts = model.tts_model
            self._info = {
                "engine": self.name,
                "device": str(getattr(tts, "device", "unknown")),
                "dtype": str(getattr(getattr(tts, "config", None), "dtype", "unknown")),
                "sample_rate": int(getattr(tts, "sample_rate", 48000)),
                "load_seconds": round(time.perf_counter() - started, 2),
                "denoiser": opts.load_denoiser,
                "torch_compile": kwargs["optimize"],
                "lora": lora_path,
                "voxcpm_version": _voxcpm_version(),
            }
            return dict(self._info)

    def unload(self) -> None:
        with self._lock:
            self._model = None
            self._info = {}
            self._lora_loaded = False
        _free_accelerator_memory()

    def set_lora_active(self, active: bool) -> None:
        with self._lock:
            if self._model is not None and self._lora_loaded:
                self._model.set_lora_enabled(active)

    def synthesize(self, req: SynthRequest) -> tuple[np.ndarray, int]:
        with self._lock:
            if self._model is None:
                raise ModelNotReady("The model is not loaded.", hint="Load VoxCPM2 from the Models page.")
            if req.seed is not None:
                _seed_everything(req.seed)
            kwargs: dict[str, Any] = {
                "text": req.text,
                "cfg_value": req.cfg_value,
                "inference_timesteps": req.inference_timesteps,
                "normalize": req.normalize,
                "denoise": req.denoise,
                "retry_badcase": req.retry_badcase,
            }
            if req.reference_wav is not None:
                kwargs["reference_wav_path"] = str(req.reference_wav)
            if req.prompt_wav is not None and req.prompt_text:
                kwargs["prompt_wav_path"] = str(req.prompt_wav)
                kwargs["prompt_text"] = req.prompt_text
            try:
                wav = self._model.generate(**kwargs)
            except RuntimeError as exc:
                if "out of memory" in str(exc).lower():
                    _free_accelerator_memory()
                    raise RuntimeUnavailable("The device ran out of memory during generation.",
                                             hint="Use shorter segments, close other apps, or unload and reload the model.") from exc
                raise
            arr = np.asarray(wav, dtype=np.float32).reshape(-1)
            return arr, int(self._info.get("sample_rate", 48000))


def _cuda_available() -> bool:
    if "torch" not in sys.modules:
        return False
    import torch

    return bool(torch.cuda.is_available())


def _seed_everything(seed: int) -> None:
    """Best-effort reproducibility. VoxCPM exposes no seed argument, so we seed PyTorch globally."""
    import random

    random.seed(seed)
    np.random.seed(seed % (2**32))
    if "torch" in sys.modules:
        import torch

        torch.manual_seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)


def _voxcpm_version() -> str | None:
    try:
        from importlib.metadata import version
        return version("voxcpm")
    except Exception:
        return None


def _read_lora_config(lora_dir: Path) -> Any:
    """Build the LoRAConfig exactly like the official ``test_voxcpm_lora_infer.py`` does."""
    from voxcpm.model.voxcpm import LoRAConfig  # type: ignore[import-not-found]

    cfg_file = lora_dir / "lora_config.json"
    if not cfg_file.exists():
        raise ModelNotReady("This LoRA checkpoint has no lora_config.json.",
                            hint="Pick a checkpoint folder written by the training run (step_XXXXXXX).")
    data = json.loads(cfg_file.read_text(encoding="utf-8"))
    return LoRAConfig(**data["lora_config"])

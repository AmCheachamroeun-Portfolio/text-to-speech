"""Optional 48 kHz CPU speech enhancement through the native Xiph RNNoise C API."""

from __future__ import annotations

import ctypes
import os
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..core.errors import InvalidAudio, ToolMissing
from ..core.settings import project_root

SAMPLE_RATE = 48000
FRAME_SIZE = 480
_FLOAT_PTR = ctypes.POINTER(ctypes.c_float)
_INSTALL_HINT = "Install a native librnnoise with built-in weights, or set VCS_RNNOISE_LIB to its absolute path."


def library_path() -> Path:
    filename = {"darwin": "librnnoise.dylib", "win32": "rnnoise.dll"}.get(sys.platform, "librnnoise.so")
    configured = os.environ.get("VCS_RNNOISE_LIB")
    path = Path(configured).expanduser() if configured else project_root() / "models" / "audio-enhancement" / "rnnoise" / filename
    if not path.is_file():
        raise ToolMissing("RNNoise is unavailable.", hint=_INSTALL_HINT)
    return path.resolve()


@lru_cache(maxsize=4)
def _load(path: Path) -> ctypes.CDLL:
    try:
        lib = ctypes.CDLL(str(path))
        lib.rnnoise_get_frame_size.argtypes = []
        lib.rnnoise_get_frame_size.restype = ctypes.c_int
        lib.rnnoise_create.argtypes = [ctypes.c_void_p]
        lib.rnnoise_create.restype = ctypes.c_void_p
        lib.rnnoise_destroy.argtypes = [ctypes.c_void_p]
        lib.rnnoise_destroy.restype = None
        lib.rnnoise_process_frame.argtypes = [ctypes.c_void_p, _FLOAT_PTR, _FLOAT_PTR]
        lib.rnnoise_process_frame.restype = ctypes.c_float
    except (OSError, AttributeError) as exc:
        raise ToolMissing("Could not load the RNNoise library.", hint=_INSTALL_HINT) from exc
    if lib.rnnoise_get_frame_size() != FRAME_SIZE:
        raise ToolMissing("RNNoise has an unsupported frame size.", hint="Use a 48 kHz RNNoise library with 480-sample frames.")
    return lib


def check_library() -> None:
    _load(library_path())


def _run_channel(samples: np.ndarray, lib: ctypes.CDLL) -> np.ndarray:
    # Flush startup/overlap delay with complete frames after the source.
    frames = (len(samples) + FRAME_SIZE - 1) // FRAME_SIZE
    pcm = np.zeros((frames + 4) * FRAME_SIZE, dtype=np.float32)
    pcm[:len(samples)] = samples * np.float32(32768)
    state = lib.rnnoise_create(None)
    if not state:
        raise ToolMissing("RNNoise could not initialise its model.", hint=_INSTALL_HINT)
    try:
        for start in range(0, len(pcm), FRAME_SIZE):
            block = pcm[start:start + FRAME_SIZE].ctypes.data_as(_FLOAT_PTR)
            lib.rnnoise_process_frame(state, block, block)
    finally:
        lib.rnnoise_destroy(state)
    return pcm / np.float32(32768)


@lru_cache(maxsize=4)
def _delay(path: Path) -> int:
    signal = np.zeros(SAMPLE_RATE // 4, dtype=np.float32)
    index = 5 * FRAME_SIZE
    signal[index] = 0.8
    output = np.abs(_run_channel(signal, _load(path)))
    lag = int(np.argmax(output)) - index
    if not np.isfinite(output).all() or output.max() < 1e-5 or lag not in (0, FRAME_SIZE, 2 * FRAME_SIZE, 3 * FRAME_SIZE):
        raise InvalidAudio("RNNoise timing could not be verified.", hint="Use FFmpeg or a compatible RNNoise build.")
    return lag


def process(data: np.ndarray, sample_rate: int, wet: float) -> np.ndarray:
    if sample_rate != SAMPLE_RATE:
        raise InvalidAudio("RNNoise requires 48 kHz audio.", hint="Choose FFmpeg to preserve the current sample rate.")
    path = library_path()
    lib = _load(path)
    delay = _delay(path)
    cleaned = np.empty_like(data)
    for channel in range(data.shape[1]):
        cleaned[:, channel] = _run_channel(data[:, channel], lib)[delay:delay + len(data)]
    return data * np.float32(1 - wet) + cleaned * np.float32(wet)

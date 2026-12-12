"""Audio assembly for narration projects.

* Original generated clips are never modified: trimming, fades and gain are applied to in-memory copies.
* Every clip is converted to one mono sample rate before assembly, and the number of samples each clip occupies is the
  number the timeline already promised (``Entry.n``), so timestamps and audio cannot disagree.
* The assembled file is read back after writing and compared with what was meant to be written.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
from pathlib import Path

import numpy as np

from ..core.errors import AppError, InvalidAudio
from . import audio
from .narration_timeline import Entry, Timeline

EDGE_FADE_MS = 5          # applied only where the user trimmed a clip, to avoid a click at the cut
PEAK_CEILING_DBFS = -1.0  # loudness gain never pushes the sample peak above this
MAX_LIMITING_DB = 6.0     # the most the limiter is ever allowed to take off a peak; more would be audible


def detect_speech_bounds(data: np.ndarray, sr: int, *, threshold_db: float = -45.0, window_ms: int = 5) -> tuple[int, int] | None:
    """Where the signal rises above ``threshold_db`` (first/last 5 ms window). An amplitude estimate, not alignment."""
    mono = np.abs(audio.to_mono(data)[:, 0]).astype(np.float64)
    win = max(1, int(sr * window_ms / 1000))
    n = mono.size // win
    if n == 0:
        return None
    rms = np.sqrt((mono[: n * win].reshape(n, win) ** 2).mean(axis=1) + 1e-18)
    loud = np.where(20 * np.log10(rms + 1e-12) > threshold_db)[0]
    if loud.size == 0:
        return None
    return int(loud[0] * win), int(min(mono.size, (loud[-1] + 1) * win))


def resample_exact(data: np.ndarray, n_out: int) -> np.ndarray:
    """Linear resample to exactly ``n_out`` samples (so the timeline's promised length is always met)."""
    n_in = data.shape[0]
    if n_in == n_out:
        return data
    x_old = np.linspace(0.0, 1.0, n_in, endpoint=False)
    x_new = np.linspace(0.0, 1.0, n_out, endpoint=False)
    return np.stack([np.interp(x_new, x_old, data[:, c]) for c in range(data.shape[1])], axis=1).astype(np.float32)


def load_clip(project_dir: Path, e: Entry) -> np.ndarray:
    """The phrase's audio exactly as it occupies the assembled file: mono, trimmed, at the timeline sample rate."""
    path = project_dir / (e.phrase.audio_file or "")
    if not path.exists():
        raise InvalidAudio(f"The audio file for phrase {e.id} is missing.", hint="Regenerate that phrase.")
    data, sr = audio.read_audio(path)
    data = audio.to_mono(data)
    if data.shape[0] != e.clip_frames or sr != e.clip_sr:
        raise InvalidAudio(f"The stored audio for phrase {e.id} does not match its record.",
                           hint="Regenerate that phrase.")
    clip = data[e.trim_a: data.shape[0] - e.trim_b].copy()
    fade = int(sr * EDGE_FADE_MS / 1000)
    if fade and clip.shape[0] > 2 * fade:
        if e.trim_a:
            clip[:fade] *= np.linspace(0.0, 1.0, fade, dtype=np.float32)[:, None]
        if e.trim_b:
            clip[-fade:] *= np.linspace(1.0, 0.0, fade, dtype=np.float32)[:, None]
    return resample_exact(clip, e.n) if e.n != clip.shape[0] else clip


def assemble(project_dir: Path, tl: Timeline, gain_db: float = 0.0, *,
             max_frames: int | None = None) -> tuple[np.ndarray, list[np.ndarray]]:
    """The complete narration, plus each phrase's own samples (same gain), as float32 arrays of shape (n, 1)."""
    gain = np.float32(10 ** (gain_db / 20))
    frames = min(tl.total, max_frames) if max_frames is not None else tl.total
    out = np.zeros((frames, 1), dtype=np.float32)
    clips: list[np.ndarray] = []
    for e in tl.entries:
        if e.start >= frames:
            break
        clip = load_clip(project_dir, e)
        if gain_db:
            clip = (clip * gain).astype(np.float32)
        if clip.shape[0] != e.end - e.start:
            raise AppError(f"Internal timing error on phrase {e.id}: {clip.shape[0]} samples, expected {e.end - e.start}.")
        clip = clip[:frames - e.start]
        out[e.start:e.end] = clip
        clips.append(clip)
    return out, clips


def measure_loudness(wav: Path) -> float | None:
    """Integrated loudness (LUFS, EBU R128) of a file via FFmpeg, or None when it cannot be measured (silence)."""
    res = subprocess.run(
        [audio._bin("ffmpeg"), "-nostdin", "-hide_banner", "-i", str(wav), "-af",
         "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True, timeout=900, check=False)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", res.stderr or "", re.S)
    if res.returncode != 0 or not m:
        raise InvalidAudio("Could not measure the loudness of the narration.", hint=(res.stderr or "")[-200:])
    value = float(json.loads(m.group())["input_i"])
    return value if math.isfinite(value) else None


def loudness_gain(measured_lufs: float | None, peak_dbfs: float | None, target_lufs: float) -> tuple[float, bool]:
    """Linear gain in dB to reach ``target_lufs``, reduced if the sample peak would exceed the ceiling."""
    if measured_lufs is None or peak_dbfs is None:
        return 0.0, False
    gain = target_lufs - measured_lufs
    limit = PEAK_CEILING_DBFS - peak_dbfs
    if gain > limit:
        return round(limit, 3), True
    return round(gain, 3), False


def limit_peaks(data: np.ndarray, sr: int, *, ceiling_db: float = PEAK_CEILING_DBFS,
                release_ms: float = 80.0) -> tuple[np.ndarray, float, float]:
    """Look-ahead peak limiter: only a smooth volume envelope, same length, no delay, no sample above the ceiling.

    The gain is worked out per 1 ms block, starts falling about 5 ms before a peak and recovers over ``release_ms``.
    Returns (limited audio, largest reduction in dB, fraction of the audio reduced by more than 0.1 dB).
    """
    n = data.shape[0]
    ceiling = 10 ** (ceiling_db / 20)
    peaks = np.max(np.abs(data), axis=1).astype(np.float64)
    if n == 0 or peaks.max() <= ceiling:
        return data, 0.0, 0.0
    block = max(1, sr // 1000)
    padded = np.pad(peaks, (0, (-n) % block))
    need = np.minimum(1.0, ceiling / np.maximum(padded.reshape(-1, block).max(axis=1), 1e-12))
    look = 5                                                              # blocks of smoothing on each side
    view = np.lib.stride_tricks.sliding_window_view
    env = view(np.pad(need, 2 * look, mode="edge"), 4 * look + 1).min(axis=1)
    recover = 1.0 - math.exp(-1.0 / release_ms)
    for i in range(1, env.size):
        env[i] = min(env[i], env[i - 1] + (1.0 - env[i - 1]) * recover)
    env = view(np.pad(env, look, mode="edge"), 2 * look + 1).mean(axis=1)
    centres = np.arange(env.size) * block + (block - 1) / 2
    gain = np.interp(np.arange(n), centres, env)
    out = np.clip(data * gain[:, None], -ceiling, ceiling).astype(np.float32)    # clip only absorbs float rounding
    return out, round(float(-20 * np.log10(gain.min())), 3), round(float(np.mean(gain < 10 ** (-0.1 / 20))), 5)


def write_and_verify(path: Path, data: np.ndarray, sr: int, bit_depth: int) -> dict:
    """Write PCM WAV, read it back and prove it holds exactly the samples we meant to write."""
    subtype = "PCM_24" if bit_depth == 24 else "PCM_16"
    audio.write_wav(path, data, sr, subtype=subtype)
    info = audio.probe(path)
    back, back_sr = audio.read_audio(path)
    if back_sr != sr or back.shape[0] != data.shape[0]:
        raise AppError("The written narration does not have the expected length.",
                       hint=f"Expected {data.shape[0]} samples at {sr} Hz, read back {back.shape[0]} at {back_sr} Hz.")
    tol = 2.0 / (2 ** (bit_depth - 1))
    max_diff = float(np.max(np.abs(back[:, :1] - np.clip(data, -1.0, 1.0)))) if data.size else 0.0
    if max_diff > tol:
        raise AppError("The written narration differs from the assembled audio.", hint=f"Largest difference {max_diff:.6f}.")
    return {"frames": int(back.shape[0]), "sample_rate": back_sr, "ffprobe_duration_s": round(info.duration_s, 6),
            "max_sample_difference": max_diff, "bit_depth": bit_depth}


def peak_dbfs(data: np.ndarray) -> float | None:
    return audio.peak_dbfs(data)

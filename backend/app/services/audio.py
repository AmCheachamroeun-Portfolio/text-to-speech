"""Audio inspection and processing.

FFmpeg/FFprobe are always invoked with an argument *list* (never a shell string), so filenames
cannot inject commands. Sample-accurate operations (trim, fade, silence insertion, concatenation,
peak normalisation) use NumPy + SoundFile; FFmpeg does decoding, loudness normalisation, tempo
change and MP3 encoding.
"""

from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

from ..core.errors import InvalidAudio, ToolMissing, ValidationFailed

ALLOWED_EXTENSIONS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".webm", ".mp4", ".mov", ".aiff", ".aif"}
MAX_UPLOAD_BYTES = 200 * 1024 * 1024
MAX_UPLOAD_SECONDS = 4 * 3600
MIN_AUDIO_SECONDS = 0.3

_INSTALL_HINT = "Install FFmpeg (macOS: `brew install ffmpeg`; Ubuntu: `sudo apt install ffmpeg`; Windows: `winget install ffmpeg`)."


def _bin(name: str) -> str:
    env = os.environ.get(f"{name.upper()}_BIN")
    found = env if env and Path(env).exists() else shutil.which(name)
    if not found:
        raise ToolMissing(f"{name} was not found on this computer.", hint=_INSTALL_HINT)
    return found


def tool_versions() -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for name in ("ffmpeg", "ffprobe"):
        try:
            res = subprocess.run([_bin(name), "-version"], capture_output=True, text=True, timeout=10, check=False)
            out[name] = (res.stdout.splitlines() or [""])[0].replace(f"{name} version ", "").split(" ")[0] or None
        except (ToolMissing, OSError, subprocess.TimeoutExpired):
            out[name] = None
    return out


def run_ffmpeg(args: list[str], *, timeout: int = 600) -> subprocess.CompletedProcess[str]:
    cmd = [_bin("ffmpeg"), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise InvalidAudio("FFmpeg took too long and was stopped.", hint="Try a shorter file.") from exc
    if res.returncode != 0:
        raise InvalidAudio("FFmpeg could not process this audio.", hint=(res.stderr or "").strip()[-300:] or None)
    return res


@dataclass
class AudioInfo:
    duration_s: float
    sample_rate: int
    channels: int
    codec: str
    container: str
    bit_rate: int | None
    bits_per_sample: int | None
    size_bytes: int

    def to_dict(self) -> dict:
        d = asdict(self)
        d["duration_s"] = round(self.duration_s, 4)
        return d


def probe(path: Path) -> AudioInfo:
    """Inspect an audio file with FFprobe. Raises ``InvalidAudio`` for unreadable/corrupt files."""
    path = Path(path)
    if not path.exists():
        raise InvalidAudio("Audio file is missing.", hint="It may have been moved or deleted.")
    cmd = [_bin("ffprobe"), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60, check=False)
    except subprocess.TimeoutExpired as exc:
        raise InvalidAudio("Could not inspect the audio file in time.") from exc
    if res.returncode != 0:
        raise InvalidAudio("This file is not valid audio or is corrupted.", hint=(res.stderr or "").strip()[-200:] or None)
    try:
        data = json.loads(res.stdout or "{}")
    except json.JSONDecodeError as exc:
        raise InvalidAudio("Could not read audio metadata.") from exc
    streams = [s for s in data.get("streams", []) if s.get("codec_type") == "audio"]
    if not streams:
        raise InvalidAudio("No audio stream found in this file.", hint="Upload a WAV, MP3, M4A, FLAC or OGG recording.")
    s, fmt = streams[0], data.get("format", {})
    dur = float(s.get("duration") or fmt.get("duration") or 0)
    if dur <= 0:
        # Some containers (e.g. browser webm recordings) omit duration; decode to measure it.
        dur = _decoded_duration(path)
    return AudioInfo(
        duration_s=dur,
        sample_rate=int(s.get("sample_rate") or 0),
        channels=int(s.get("channels") or 1),
        codec=str(s.get("codec_name") or ""),
        container=str(fmt.get("format_name") or ""),
        bit_rate=int(fmt["bit_rate"]) if fmt.get("bit_rate") else None,
        bits_per_sample=int(s.get("bits_per_sample") or 0) or None,
        size_bytes=path.stat().st_size,
    )


def _decoded_duration(path: Path) -> float:
    cmd = [_bin("ffmpeg"), "-nostdin", "-hide_banner", "-i", str(path), "-f", "null", "-"]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
    matches = re.findall(r"time=(\d+):(\d+):(\d+\.\d+)", res.stderr or "")
    if not matches:
        raise InvalidAudio("Could not determine the audio duration.")
    h, m, s = matches[-1]
    return int(h) * 3600 + int(m) * 60 + float(s)


def check_extension(filename: str) -> str:
    ext = Path(filename or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise InvalidAudio(f"'{ext or 'no extension'}' is not a supported audio type.",
                           hint="Supported: " + ", ".join(sorted(ALLOWED_EXTENSIONS)))
    return ext


def validate_audio_file(path: Path, *, min_seconds: float = MIN_AUDIO_SECONDS) -> AudioInfo:
    """Check size, real audio content (FFprobe) and that it decodes."""
    size = Path(path).stat().st_size
    if size == 0:
        raise InvalidAudio("The uploaded file is empty.")
    if size > MAX_UPLOAD_BYTES:
        raise InvalidAudio("The file is too large.", hint=f"Maximum size is {MAX_UPLOAD_BYTES // (1024 * 1024)} MB.")
    info = probe(path)
    if info.duration_s < min_seconds:
        raise InvalidAudio("The recording is too short.", hint=f"Use at least {min_seconds:.1f} seconds of audio.")
    if info.duration_s > MAX_UPLOAD_SECONDS:
        raise InvalidAudio("The recording is too long.", hint="Split it into parts under 4 hours.")
    return info


# ------------------------------------------------------------------ array IO
def read_audio(path: Path) -> tuple[np.ndarray, int]:
    """Return float32 samples shaped (frames, channels). Non-WAV inputs are decoded via FFmpeg."""
    path = Path(path)
    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
        return data, int(sr)
    except Exception:
        tmp = path.with_suffix(".decode.tmp.wav")
        try:
            run_ffmpeg(["-i", str(path), "-c:a", "pcm_f32le", "-f", "wav", str(tmp)])
            data, sr = sf.read(str(tmp), dtype="float32", always_2d=True)
            return data, int(sr)
        finally:
            tmp.unlink(missing_ok=True)


def write_wav(path: Path, data: np.ndarray, sr: int, *, subtype: str = "PCM_16") -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.asarray(data, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr[:, None]
    arr = np.clip(arr, -1.0, 1.0)
    tmp = path.with_name(f".{path.name}.part")
    sf.write(str(tmp), arr, sr, subtype=subtype, format="WAV")
    os.replace(tmp, path)


def to_mono(data: np.ndarray) -> np.ndarray:
    return data if data.shape[1] == 1 else data.mean(axis=1, keepdims=True)


def silence(seconds: float, sr: int, channels: int = 1) -> np.ndarray:
    return np.zeros((max(0, int(round(seconds * sr))), channels), dtype=np.float32)


def resample(data: np.ndarray, sr_from: int, sr_to: int) -> np.ndarray:
    if sr_from == sr_to:
        return data
    n_out = int(round(data.shape[0] * sr_to / sr_from))
    x_old = np.linspace(0.0, 1.0, data.shape[0], endpoint=False)
    x_new = np.linspace(0.0, 1.0, n_out, endpoint=False)
    return np.stack([np.interp(x_new, x_old, data[:, c]) for c in range(data.shape[1])], axis=1).astype(np.float32)


# ------------------------------------------------------------------ sample-accurate edits
def trim(data: np.ndarray, sr: int, start_s: float | None, end_s: float | None) -> np.ndarray:
    n = data.shape[0]
    a = 0 if start_s is None else int(round(max(0.0, start_s) * sr))
    b = n if end_s is None else int(round(min(end_s, n / sr) * sr))
    if b - a < int(MIN_AUDIO_SECONDS * sr * 0.1) or a >= n:
        raise ValidationFailed("The trim range is empty.", hint="Choose an end time after the start time.")
    return data[a:b].copy()


def trim_edges(data: np.ndarray, sr: int, threshold_db: float = -50.0, keep_ms: int = 40) -> np.ndarray:
    """Remove leading/trailing near-silence (model output sometimes has artifacts at the edges)."""
    mono = np.abs(to_mono(data)[:, 0])
    idx = np.where(mono > 10 ** (threshold_db / 20))[0]
    if idx.size == 0:
        return data.copy()
    pad = int(sr * keep_ms / 1000)
    return data[max(0, idx[0] - pad): min(data.shape[0], idx[-1] + 1 + pad)].copy()


def peak_normalize(data: np.ndarray, target_dbfs: float = -1.0) -> np.ndarray:
    peak = float(np.max(np.abs(data))) if data.size else 0.0
    if peak < 1e-6:
        return data.copy()
    return (data * (10 ** (target_dbfs / 20) / peak)).astype(np.float32)


def fade(data: np.ndarray, sr: int, fade_in_s: float = 0.0, fade_out_s: float = 0.0) -> np.ndarray:
    out = data.copy()
    n = out.shape[0]
    fi = min(int(fade_in_s * sr), n)
    fo = min(int(fade_out_s * sr), n)
    if fi > 0:
        out[:fi] *= np.linspace(0.0, 1.0, fi, dtype=np.float32)[:, None]
    if fo > 0:
        out[n - fo:] *= np.linspace(1.0, 0.0, fo, dtype=np.float32)[:, None]
    return out


def insert_silence(data: np.ndarray, sr: int, at_s: float, duration_s: float) -> np.ndarray:
    idx = int(round(min(max(at_s, 0.0), data.shape[0] / sr) * sr))
    return np.concatenate([data[:idx], silence(duration_s, sr, data.shape[1]), data[idx:]], axis=0)


def remove_silence(data: np.ndarray, sr: int, *, threshold_db: float = -45.0, min_silence_ms: int = 400,
                   keep_ms: int = 150) -> np.ndarray:
    """Shorten silent stretches longer than ``min_silence_ms`` down to ``keep_ms`` (natural gaps stay)."""
    mono = np.abs(to_mono(data)[:, 0])
    win = max(1, int(sr * 0.02))
    n_frames = mono.shape[0] // win
    if n_frames == 0:
        return data.copy()
    frames = mono[: n_frames * win].reshape(n_frames, win)
    rms = np.sqrt((frames ** 2).mean(axis=1) + 1e-12)
    quiet = 20 * np.log10(rms + 1e-12) < threshold_db
    min_frames = max(1, int(min_silence_ms / 20))
    keep_frames = int(keep_ms / 20)
    keep_mask = np.ones(n_frames, dtype=bool)
    i = 0
    while i < n_frames:
        if quiet[i]:
            j = i
            while j < n_frames and quiet[j]:
                j += 1
            if j - i >= min_frames:
                half = keep_frames // 2
                # keep a little room on each edge of the removed region so words do not clip
                keep_mask[i + half: j - (keep_frames - half)] = False
            i = j
        else:
            i += 1
    kept = [data[k * win:(k + 1) * win] for k in range(n_frames) if keep_mask[k]]
    tail = data[n_frames * win:]
    if not kept:
        return data[:win].copy()
    return np.concatenate([*kept, tail], axis=0)


def concat(parts: list[np.ndarray], sr: int, gap_s: float = 0.0) -> np.ndarray:
    if not parts:
        raise ValidationFailed("Nothing to merge.")
    ch = max(p.shape[1] for p in parts)
    norm = [np.repeat(p, ch, axis=1) if p.shape[1] == 1 and ch > 1 else p for p in parts]
    out: list[np.ndarray] = []
    for k, p in enumerate(norm):
        out.append(p)
        if gap_s > 0 and k < len(norm) - 1:
            out.append(silence(gap_s, sr, ch))
    return np.concatenate(out, axis=0)


def rms_dbfs(data: np.ndarray) -> float | None:
    if data.size == 0:
        return None
    rms = math.sqrt(float(np.mean(np.square(data, dtype=np.float64))))
    return None if rms < 1e-9 else round(20 * math.log10(rms), 2)


def peak_dbfs(data: np.ndarray) -> float | None:
    peak = float(np.max(np.abs(data))) if data.size else 0.0
    return None if peak < 1e-9 else round(20 * math.log10(peak), 2)


def waveform_peaks(path: Path, buckets: int = 1200) -> list[float]:
    """Downsampled absolute peaks for fast waveform drawing without shipping the whole file."""
    data, _ = read_audio(path)
    mono = np.abs(to_mono(data)[:, 0])
    if mono.size == 0:
        return []
    edges = np.linspace(0, mono.size, min(buckets, mono.size) + 1, dtype=int)
    return [round(float(mono[a:b].max()) if b > a else 0.0, 4) for a, b in zip(edges[:-1], edges[1:])]


# ------------------------------------------------------------------ FFmpeg operations
def change_tempo(src: Path, dst: Path, speed: float) -> None:
    """Post-processing speed change (pitch preserved). NOT a native model control."""
    if not 0.5 <= speed <= 2.0:
        raise ValidationFailed("Speed must be between 0.5x and 2.0x.")
    run_ffmpeg(["-i", str(src), "-filter:a", f"atempo={speed:.4f}", "-c:a", "pcm_s16le", str(dst)])


def loudness_normalize(src: Path, dst: Path, target_lufs: float = -16.0, true_peak: float = -1.5) -> dict:
    """Two-pass EBU R128 normalisation. Returns measured loudness for transparency."""
    first = subprocess.run(
        [_bin("ffmpeg"), "-nostdin", "-hide_banner", "-i", str(src), "-af",
         f"loudnorm=I={target_lufs}:TP={true_peak}:LRA=11:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True, timeout=600, check=False)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", first.stderr or "", re.S)
    if first.returncode != 0 or not m:
        raise InvalidAudio("Could not measure loudness.", hint=(first.stderr or "")[-200:])
    stats = json.loads(m.group())
    af = (f"loudnorm=I={target_lufs}:TP={true_peak}:LRA=11:measured_I={stats['input_i']}:"
          f"measured_TP={stats['input_tp']}:measured_LRA={stats['input_lra']}:"
          f"measured_thresh={stats['input_thresh']}:offset={stats['target_offset']}:linear=true")
    run_ffmpeg(["-i", str(src), "-af", af, "-ar", "48000", "-c:a", "pcm_s16le", str(dst)])
    return {"input_lufs": float(stats["input_i"]), "target_lufs": target_lufs}


def encode_mp3(src: Path, dst: Path, bitrate_kbps: int = 192) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f".{dst.name}.part.mp3")
    run_ffmpeg(["-i", str(src), "-vn", "-codec:a", "libmp3lame", "-b:a", f"{bitrate_kbps}k", str(tmp)])
    os.replace(tmp, dst)


def convert_to_wav(src: Path, dst: Path, *, sample_rate: int | None = None, mono: bool | None = None) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    args = ["-i", str(src), "-vn"]
    if sample_rate:
        args += ["-ar", str(sample_rate)]
    if mono:
        args += ["-ac", "1"]
    tmp = dst.with_name(f".{dst.name}.part.wav")
    run_ffmpeg([*args, "-c:a", "pcm_s16le", "-f", "wav", str(tmp)])
    os.replace(tmp, dst)


def verify_output(path: Path, *, min_seconds: float = 0.2) -> AudioInfo:
    """Guard used before reporting success: the output must exist, decode and not be silent."""
    if not Path(path).exists():
        raise InvalidAudio("The generated audio file does not exist.")
    info = probe(path)
    if info.duration_s < min_seconds:
        raise InvalidAudio("The generated audio is empty or too short.")
    return info

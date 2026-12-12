"""Local denoising. Inputs are immutable, and all engines return samples on the original timeline."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..core.errors import InvalidAudio, NotFound, ToolMissing
from ..core.safe import new_id, require_id, safe_join
from ..core.settings import project_root
from ..schemas import AudioEnhancement
from . import audio, rnnoise

REDUCTION_DB = {"gentle": 4, "balanced": 8, "strong": 12}
DEEP_WET = {"gentle": 0.35, "balanced": 0.65, "strong": 1.0}
RNNOISE_WET = {"gentle": 0.45, "balanced": 0.75, "strong": 1.0}


def deep_filter_paths() -> tuple[str, Path]:
    exe = shutil.which(os.environ.get("VCS_DEEP_FILTER_BIN", "deep-filter"))
    default_model = project_root() / "models" / "audio-enhancement" / "deepfilternet" / "DeepFilterNet3_onnx.tar.gz"
    model = Path(os.environ.get("VCS_DEEP_FILTER_MODEL") or default_model).expanduser()
    if not exe or not model.is_file() or not model.name.endswith(".tar.gz"):
        raise ToolMissing("DeepFilterNet is unavailable.",
                          hint="Install the native deep-filter CLI and set VCS_DEEP_FILTER_MODEL to a local model .tar.gz.")
    return exe, model.resolve()


def availability() -> dict[str, str | None]:
    status: dict[str, str | None] = {"ffmpeg": None, "deepfilternet": None, "rnnoise": None}
    if audio.tool_versions()["ffmpeg"] is None:
        status["ffmpeg"] = "Install FFmpeg to enable filtering."
    try:
        deep_filter_paths()
    except ToolMissing as exc:
        status["deepfilternet"] = exc.hint
    try:
        rnnoise.check_library()
    except ToolMissing as exc:
        status["rnnoise"] = exc.hint
    return status


def quiet_level_dbfs(data: np.ndarray, sr: int) -> float | None:
    """Estimate low-level active sound from 50 ms RMS windows. Exclude digital silence."""
    width = max(1, sr // 20)
    windows = data[: (len(data) // width) * width].reshape(-1, width, data.shape[1])
    levels = np.sqrt(np.mean(windows ** 2, axis=(1, 2), dtype=np.float64))
    active = levels[levels > 10 ** (-95 / 20)]
    return round(float(20 * np.log10(np.quantile(active, 0.10))), 2) if active.size else None


def _ffmpeg(data: np.ndarray, sr: int, folder: Path, chain: str) -> np.ndarray:
    src, dest = folder / "ff-input.wav", folder / "ff-output.wav"
    audio.write_wav(src, data, sr, subtype="FLOAT")
    try:
        audio.run_ffmpeg(["-threads", "1", "-filter_threads", "1", "-i", str(src), "-af", chain,
                          "-c:a", "pcm_f32le", str(dest)])
    except OSError as exc:
        raise ToolMissing("FFmpeg could not be started.", hint="Check the configured FFmpeg executable.") from exc
    result, result_sr = audio.read_audio(dest)
    if result_sr != sr or result.shape[1] != data.shape[1]:
        raise InvalidAudio("FFmpeg changed the audio format.", hint="Use another FFmpeg build.")
    return result


@lru_cache(maxsize=32)
def ffmpeg_delay(sr: int, executable: str) -> int:
    # Calibrate once per executable and rate. afftdn preserves container timestamps but delays the signal.
    with tempfile.TemporaryDirectory() as td:
        impulse = np.zeros((sr, 1), dtype=np.float32)
        impulse[sr // 4] = 0.8
        actual = _ffmpeg(impulse, sr, Path(td), "afftdn=nr=4:nf=-56")
    lag = int(np.abs(actual[:, 0]).argmax()) - sr // 4
    if not 0 <= lag <= sr // 10:
        raise InvalidAudio("FFmpeg denoiser latency could not be calibrated.", hint=f"Check the FFmpeg build at {executable}.")
    return lag


def _deep_filter(data: np.ndarray, sr: int, folder: Path, wet: float) -> np.ndarray:
    exe, model = deep_filter_paths()
    if sr != 48000 or data.shape[1] != 1:
        raise InvalidAudio("DeepFilterNet currently requires 48 kHz mono audio.", hint="Use FFmpeg to preserve this source format.")
    src, out = folder / "source.wav", folder / "enhanced"
    out.mkdir()
    # Supply explicit local weights and include extra tail so compensated output covers the original last sample.
    padded = np.pad(data, ((0, sr // 5), (0, 0)))
    audio.write_wav(src, padded, sr, subtype="PCM_16")
    try:
        result = subprocess.run([exe, "-D", "-m", str(model), "-o", str(out), str(src)],
                                capture_output=True, text=True, timeout=600, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise InvalidAudio("DeepFilterNet could not run.", hint="Check the CLI executable and local model archive.") from exc
    outputs = list(out.glob("*.wav"))
    if result.returncode or len(outputs) != 1:
        raise InvalidAudio("DeepFilterNet produced no usable audio.", hint=result.stderr.strip()[-300:] or "Check the model archive.")
    filtered, result_sr = audio.read_audio(outputs[0])
    if (result_sr != sr or filtered.shape[1] != 1
            or abs(len(filtered) - len(padded)) > sr // 50 or not np.isfinite(filtered).all()):
        raise InvalidAudio("DeepFilterNet returned an unexpected format or duration.", hint="Use FFmpeg for this audio.")
    filtered = filtered[:len(data)]
    # Check actual signal alignment before mixing the dry track. Sample several energetic windows.
    width = sr // 10
    for section in np.array_split(np.arange(len(data) // width), 3):
        if not section.size:
            continue
        start = int(max(section, key=lambda i: float(np.max(np.abs(data[i * width:(i + 1) * width]))))) * width
        source = data[start:start + width, 0]
        if np.max(np.abs(source)) < 0.001:
            continue
        radius = sr // 100
        target = np.pad(filtered[max(0, start - radius):start + width + radius, 0],
                        (max(0, radius - start), max(0, start + width + radius - len(filtered))))
        lag = int(np.argmax(np.abs(np.correlate(target, source, "valid")))) - radius
        if abs(lag) > 2:
            raise InvalidAudio("DeepFilterNet could not preserve waveform alignment.", hint="Use FFmpeg for synchronized narration.")
    return (1 - wet) * data + wet * filtered


def enhance(data: np.ndarray, sr: int, settings: AudioEnhancement) -> np.ndarray:
    if data.ndim != 2 or not data.size or not np.isfinite(data).all():
        raise InvalidAudio("Enhancement needs finite, non-empty audio.", hint="Check the source recording.")
    if not settings.enabled:
        return data
    if settings.preset != "off":
        if settings.engine == "deepfilternet":
            deep_filter_paths()
        elif settings.engine == "rnnoise":
            rnnoise.library_path()
        else:
            audio._bin("ffmpeg")  # noqa: SLF001
    if not np.any(data):
        return data
    with tempfile.TemporaryDirectory() as td:
        folder = Path(td)
        result = data
        if settings.preset != "off":
            if settings.engine == "deepfilternet":
                result = _deep_filter(data, sr, folder, DEEP_WET[settings.preset])
            elif settings.engine == "rnnoise":
                result = rnnoise.process(data, sr, RNNOISE_WET[settings.preset])
            else:
                executable = audio._bin("ffmpeg")  # noqa: SLF001
                lag = ffmpeg_delay(sr, executable)
                floor = float(np.clip((quiet_level_dbfs(data, sr) or -60) + 2, -80, -30))
                chain = f"apad=pad_len={sr // 5},afftdn=nr={REDUCTION_DB[settings.preset]}:nf={floor}:gs=6"
                result = _ffmpeg(data, sr, folder, chain)[lag:lag + len(data)]
        if settings.voice_eq:
            result = _ffmpeg(result, sr, folder, "highpass=f=65")
    if result.shape != data.shape or not np.isfinite(result).all():
        raise InvalidAudio("Enhancement changed the sample count or produced invalid audio.", hint="Turn off enhancement and try again.")
    peak = float(np.max(np.abs(result)))
    return result * np.float32(0.999 / peak) if peak > 0.999 else result


def comparison_file(temp: Path, scope: tuple[str, ...], preview_id: str, variant: str) -> Path:
    path = safe_join(temp, "enhancement", *(require_id(i) for i in (*scope, preview_id)), f"{variant}.wav")
    if not path.is_file():
        raise NotFound("The audio comparison has expired or is missing.", hint="Create a new comparison.")
    return path


def save_comparison(temp: Path, scope: tuple[str, ...], before: np.ndarray, after: np.ndarray, sr: int) -> dict:
    from .narration_audio import measure_loudness

    preview_id = new_id("compare")
    folder = safe_join(temp, "enhancement", *(require_id(i) for i in scope), preview_id)
    folder.mkdir(parents=True)
    result: dict = {"id": preview_id}
    try:
        for label, data in (("original", before), ("enhanced", after)):
            path = folder / f"{label}.wav"
            audio.write_wav(path, data, sr, subtype="PCM_24")
            decoded, decoded_sr = audio.read_audio(path)
            if decoded.shape != data.shape or decoded_sr != sr:
                raise InvalidAudio("The comparison file did not preserve the input length or format.", hint="Try creating it again.")
            result[label] = {"frames": len(decoded), "sample_rate": sr, "channels": decoded.shape[1],
                             "quiet_dbfs": quiet_level_dbfs(decoded, sr), "peak_dbfs": audio.peak_dbfs(decoded),
                             "lufs": measure_loudness(path)}
    except BaseException:
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return result

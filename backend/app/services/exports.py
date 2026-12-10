"""Export packages (WAV/MP3, subtitles, timing, Remotion-ready scene manifest, ZIP)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .. import __version__
from ..core.errors import NotFound, ValidationFailed
from ..core.safe import safe_join, sanitize_filename, sanitize_stem, unique_path, utcnow_iso
from ..core.settings import Paths
from ..schemas import ExportRequest, SegmentRecord, SubtitleCue
from . import audio
from .subtitles import cues_from_segments, cues_to_json, frame_at_samples, to_srt, to_vtt

DISCLOSURE = ("This narration was generated with VoxCPM2 (Apache-2.0). Please label AI-generated audio as such, and only "
              "publish voices you own or have permission to use.")
DISCLOSURES = {
    "voxcpm2": DISCLOSURE,
    "edge-tts": ("This narration was generated with a Microsoft neural voice through the Edge online speech service. Please "
                 "label AI-generated audio as such, and check Microsoft's terms before publishing it."),
}


def _is_narration_package(folder: Path) -> bool:
    """True for a Tech Video Studio narration package (the older Remotion export has an integer ``schemaVersion``)."""
    try:
        doc = json.loads((folder / "timing.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(doc, dict) and isinstance(doc.get("schemaVersion"), str)


@dataclass
class ExportScene:
    id: str                       # internal id
    order: int
    title: str
    text: str
    audio_path: Path
    segments: list[SegmentRecord] = field(default_factory=list)
    pause_after_s: float = 0.0


@dataclass
class ExportSource:
    name: str
    script: str
    scenes: list[ExportScene]
    params: dict[str, Any] = field(default_factory=dict)
    runtime: dict[str, Any] = field(default_factory=dict)
    profile_name: str | None = None
    model_id: str = "openbmb/VoxCPM2"
    engine: str = "voxcpm2"
    manual_cues: list[SubtitleCue] | None = None
    default_fps: int = 30


def display_path(p: Path, root: Path) -> str:
    try:
        return str(p.resolve().relative_to(root.resolve()))
    except ValueError:
        home = Path.home()
        try:
            return "~/" + str(p.resolve().relative_to(home))
        except ValueError:
            return str(p)


class ExportService:
    def __init__(self, paths: Paths) -> None:
        self.paths = paths

    # ------------------------------------------------------------------ package
    def export(self, src: ExportSource, req: ExportRequest) -> dict[str, Any]:
        if not src.scenes:
            raise ValidationFailed("There is nothing to export yet.")
        fps = req.fps or src.default_fps
        folder_name = sanitize_stem(req.folder_name or src.name, default="narration").replace(" ", "-")
        exports_root = self.paths.exports
        exports_root.mkdir(parents=True, exist_ok=True)
        dest = unique_path(safe_join(exports_root, folder_name))   # never overwrite an earlier export
        dest.mkdir(parents=True)
        try:
            return self._write_package(src, req, dest, fps)
        except BaseException:
            shutil.rmtree(dest, ignore_errors=True)
            raise

    def _write_package(self, src: ExportSource, req: ExportRequest, dest: Path, fps: int) -> dict[str, Any]:
        # 1. read scene audio, verify, build timeline from exact sample counts
        sr: int | None = None
        scene_data: list[np.ndarray] = []
        for sc in src.scenes:
            if not sc.audio_path.exists():
                raise NotFound(f"Audio for scene {sc.order} is missing.", hint="Regenerate it, then export again.")
            data, rate = audio.read_audio(sc.audio_path)
            sr = sr or rate
            if rate != sr:
                data = audio.resample(data, rate, sr)
            scene_data.append(audio.to_mono(data))
        assert sr is not None

        timing_scenes: list[dict[str, Any]] = []
        cues: list[SubtitleCue] = []
        parts: list[np.ndarray] = []
        cursor = 0
        for idx, (sc, data) in enumerate(zip(src.scenes, scene_data)):
            n = data.shape[0]
            start, end = cursor, cursor + n
            last = idx == len(src.scenes) - 1
            pause = 0 if last else int(round(sc.pause_after_s * sr))
            parts.append(data)
            if pause:
                parts.append(np.zeros((pause, 1), dtype=np.float32))
            sf_, ef_ = frame_at_samples(start, sr, fps), frame_at_samples(end, sr, fps)
            timing_scenes.append({"sc": sc, "start": start, "end": end, "pause": pause, "sf": sf_, "ef": ef_})
            cues += cues_from_segments(sc.segments, offset_s=start / sr, start_index=len(cues) + 1)
            cursor = end + pause
        total_samples = cursor
        # next-start frames so that scenes tile exactly: pause frames = next.start - this.end
        for k, t in enumerate(timing_scenes):
            nxt = timing_scenes[k + 1]["sf"] if k + 1 < len(timing_scenes) else t["ef"]
            t["pause_frames"] = max(0, nxt - t["ef"])
        if src.manual_cues:
            cues = src.manual_cues
        if not cues:  # scene-level cues when no segment timing exists
            cues = [SubtitleCue(index=i + 1, start_s=t["start"] / sr, end_s=t["end"] / sr, text=t["sc"].text.strip(),
                                accuracy="measured-scene") for i, t in enumerate(timing_scenes)]
        accuracy_levels = sorted({c.accuracy for c in cues})
        merged = np.concatenate(parts, axis=0)

        files: list[str] = []
        narration_wav = dest / "narration.wav"
        wav_needed = "wav" in req.formats or "mp3" in req.formats
        if wav_needed:
            audio.write_wav(narration_wav, merged, sr, subtype="PCM_24" if "wav" in req.formats else "PCM_16")
            info = audio.verify_output(narration_wav)
            if abs(info.duration_s - total_samples / sr) > 0.01:
                raise ValidationFailed("The exported narration length does not match the timeline.")
        if "wav" in req.formats:
            files.append("narration.wav")
        if "mp3" in req.formats:
            audio.encode_mp3(narration_wav, dest / "narration.mp3", req.mp3_bitrate_kbps or 192)
            audio.verify_output(dest / "narration.mp3")
            files.append("narration.mp3")
        if "wav" not in req.formats and narration_wav.exists():
            narration_wav.unlink()

        scene_files: dict[int, str] = {}
        if req.include_scenes:
            sdir = dest / "scenes"
            sdir.mkdir()
            for idx, t in enumerate(timing_scenes):
                sc = t["sc"]
                stem = f"scene-{sc.order:02d}"
                data = scene_data[idx]
                if "wav" in req.formats:
                    audio.write_wav(sdir / f"{stem}.wav", data, sr, subtype="PCM_24")
                    files.append(f"scenes/{stem}.wav")
                    scene_files[sc.order] = f"scenes/{stem}.wav"
                if "mp3" in req.formats:
                    tmpw = sdir / f".{stem}.tmp.wav"
                    audio.write_wav(tmpw, data, sr, subtype="PCM_16")
                    audio.encode_mp3(tmpw, sdir / f"{stem}.mp3", req.mp3_bitrate_kbps or 192)
                    tmpw.unlink(missing_ok=True)
                    files.append(f"scenes/{stem}.mp3")
                    scene_files.setdefault(sc.order, f"scenes/{stem}.mp3")

        (dest / "script.txt").write_text(src.script, encoding="utf-8")
        files.append("script.txt")
        if req.include_subtitles:
            (dest / "subtitles.srt").write_text(to_srt(cues), encoding="utf-8")
            (dest / "subtitles.vtt").write_text(to_vtt(cues), encoding="utf-8")
            files += ["subtitles.srt", "subtitles.vtt"]

        total_sec = total_samples / sr
        ffprobe_total = None
        try:
            ffprobe_total = round(audio.probe(dest / ("narration.wav" if "wav" in req.formats else "narration.mp3")).duration_s, 4)
        except Exception:  # noqa: BLE001 - cross-check only
            pass
        manifest_scenes = []
        for t in timing_scenes:
            sc = t["sc"]
            manifest_scenes.append({
                "id": f"scene-{sc.order:02d}", "projectSceneId": sc.id, "order": sc.order, "title": sc.title,
                "text": sc.text, "audioFile": scene_files.get(sc.order),
                "startSec": round(t["start"] / sr, 6), "endSec": round(t["end"] / sr, 6),
                "durationSec": round((t["end"] - t["start"]) / sr, 6), "pauseAfterSec": round(t["pause"] / sr, 6),
                "startFrame": t["sf"], "endFrame": t["ef"], "durationFrames": t["ef"] - t["sf"],
                "pauseAfterFrames": t["pause_frames"],
                "timingAccuracy": "measured-scene"})
        common = {"schemaVersion": 1, "fps": fps, "sampleRate": sr, "totalDurationSec": round(total_sec, 6),
                  "totalFrames": frame_at_samples(total_samples, sr, fps)}
        (dest / "scene-manifest.json").write_text(json.dumps({**common, "narration": [f for f in files if f.startswith("narration.")],
                                                              "scenes": manifest_scenes}, ensure_ascii=False, indent=2), encoding="utf-8")
        (dest / "timing.json").write_text(json.dumps({
            **common,
            "timingNote": "Scene boundaries and sentence/segment cues are measured from the generated audio. Sentence-level "
                          "cues marked 'estimated' or 'manual' are not measured. No word-level timing is provided.",
            "accuracyLevels": accuracy_levels, "ffprobeDurationSec": ffprobe_total,
            "scenes": [{k: v for k, v in s.items() if k in ("id", "order", "startSec", "endSec", "durationSec", "startFrame",
                                                            "endFrame", "durationFrames", "pauseAfterSec", "pauseAfterFrames",
                                                            "timingAccuracy")}
                       for s in manifest_scenes],
            "cues": cues_to_json(cues, fps)}, ensure_ascii=False, indent=2), encoding="utf-8")
        (dest / "metadata.json").write_text(json.dumps({
            "schemaVersion": 1, "generatedBy": f"Voice Cloning Studio {__version__}", "createdAt": utcnow_iso(),
            "name": src.name, "model": src.model_id, "voiceProfile": src.profile_name, "parameters": src.params,
            "engine": src.engine, "runtime": src.runtime, "aiGeneratedDisclosure": DISCLOSURES.get(src.engine, DISCLOSURE),
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        (dest / "README-remotion.md").write_text(_remotion_readme(fps), encoding="utf-8")
        files += ["scene-manifest.json", "timing.json", "metadata.json", "README-remotion.md"]

        zip_rel = None
        if req.zip_package:
            zip_path = unique_path(dest.with_suffix(".zip"))
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
                for f in sorted(dest.rglob("*")):
                    if f.is_file():
                        zf.write(f, f"{dest.name}/{f.relative_to(dest).as_posix()}")
            zip_rel = zip_path.name
        return {"folder": dest.name, "path": display_path(dest, self.paths.root), "files": files, "zip": zip_rel,
                "duration_s": round(total_sec, 3), "fps": fps, "total_frames": common["totalFrames"],
                "timing_accuracy": accuracy_levels}

    # ------------------------------------------------------------------ listing / download / open
    def list_exports(self, limit: int = 50) -> list[dict[str, Any]]:
        root = self.paths.exports
        out: list[dict[str, Any]] = []
        if not root.exists():
            return out
        for d in sorted(root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            if d.name.startswith("."):
                continue
            if d.is_dir():
                files = [f for f in d.rglob("*") if f.is_file()]
                out.append({"name": d.name, "kind": "folder", "files": len(files),
                            "size_bytes": sum(f.stat().st_size for f in files),
                            "modified": utcfrom(d.stat().st_mtime)})
            elif d.suffix == ".zip":
                out.append({"name": d.name, "kind": "zip", "files": 1, "size_bytes": d.stat().st_size,
                            "modified": utcfrom(d.stat().st_mtime)})
        return out[:limit]

    def zip_of(self, name: str) -> Path:
        d = safe_join(self.paths.exports, sanitize_filename(name))
        if d.is_file() and d.suffix == ".zip":
            return d
        if not d.is_dir():
            raise NotFound("Export not found.")
        tmp = self.paths.temp / f"{d.name}.zip"
        # A Tech Video Studio package is zipped without a wrapping folder, which its importer cannot unpack.
        prefix = "" if _is_narration_package(d) else f"{d.name}/"
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            for f in sorted(d.rglob("*")):
                if f.is_file():
                    zf.write(f, f"{prefix}{f.relative_to(d).as_posix()}")
        return tmp

    def open_folder(self, name: str | None) -> str:
        target = safe_join(self.paths.exports, sanitize_filename(name)) if name else self.paths.exports.resolve()
        if not target.exists():
            raise NotFound("That folder does not exist.")
        if target.is_file():
            target = target.parent
        if sys.platform == "darwin":
            cmd = ["open", str(target)]
        elif sys.platform.startswith("win"):
            os.startfile(str(target))  # type: ignore[attr-defined]  # noqa: S606
            return display_path(target, self.paths.root)
        else:
            cmd = ["xdg-open", str(target)]
        try:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # noqa: S603 - fixed argv, validated path
        except OSError as exc:
            raise NotFound("Could not open a file manager on this computer.",
                           hint="Copy the path instead and open it yourself.") from exc
        return display_path(target, self.paths.root)


def utcfrom(ts: float) -> str:
    from datetime import datetime, timezone
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


def _remotion_readme(fps: int) -> str:
    return f"""# Using this package in Remotion

Copy `narration.wav` (or `.mp3`), the `scenes/` folder and `scene-manifest.json` into your Remotion project's
`public/` folder. This package never modifies your project.

```tsx
import {{Audio, Sequence, staticFile}} from 'remotion';
import manifest from '../public/scene-manifest.json';

// One continuous narration track (simplest; timing stays in sync automatically):
<Audio src={{staticFile('narration.wav')}} />

// ...or one <Sequence> per scene, using exact integer frames (fps = {fps}):
{{manifest.scenes.map((s) => (
  <Sequence key={{s.id}} from={{s.startFrame}} durationInFrames={{s.durationFrames}}>
    {{/* your animated scene component */}}
    {{s.audioFile && <Audio src={{staticFile(s.audioFile)}} />}}
  </Sequence>
))}}
```

Set the composition `durationInFrames` to `manifest.totalFrames` and `fps` to `manifest.fps`.
Frame numbers are computed from absolute sample positions (no accumulated rounding), so scene boundaries
never drift. Timing accuracy is stated in `timing.json` (`accuracyLevels`).
"""

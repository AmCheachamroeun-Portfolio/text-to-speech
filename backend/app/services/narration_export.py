"""Writes a Tech Video Studio narration package (contract schema 1.x) from a rendered timeline.

Everything in the package is derived from one :class:`~.narration_timeline.Timeline`, so ``timing.json``, the subtitles and
the audio cannot disagree. Nothing private is written: no voice profile, no reference recording, no local paths.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from .. import __version__
from ..schemas import Project
from . import audio
from . import narration_contract as contract
from .narration_audio import write_and_verify
from .narration_timeline import Timeline, ms_at, pause_dicts, script_text, segment_dicts, to_srt, to_vtt


@dataclass
class PackageOptions:
    audio_format: str = "wav"            # "wav" | "mp3"
    bit_depth: int = 24
    mp3_bitrate_kbps: int = 192
    include_segment_files: bool = False
    synthetic: bool = False
    engine_name: str = "voxcpm2"
    loudness: dict[str, Any] | None = None


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_document(project: Project, tl: Timeline, *, audio_file: str, duration_ms: int, audio_meta: dict[str, Any],
                   audio_files: dict[str, str] | None, pronunciation: dict[str, list[dict[str, str]]],
                   opts: PackageOptions) -> dict[str, Any]:
    segments = segment_dicts(tl, scene_ids=any(e.scene.scene_key for e in tl.entries), audio_files=audio_files,
                             pronunciation=pronunciation)
    doc: dict[str, Any] = {
        "schemaVersion": contract.schema_version(),
        "projectId": project.narration.export_id,
        "title": project.name.strip(),
        "language": project.narration.language,
        "audio": {"file": audio_file, "durationMs": duration_ms, "metadata": audio_meta},
        "segments": segments,
    }
    pauses = pause_dicts(tl)
    if pauses:
        doc["pauses"] = pauses
    doc["generator"] = {"name": "Voice Cloning Studio", "version": __version__}
    ext: dict[str, Any] = {
        "timing": {
            "segmentBoundaries": "measured: exact sample positions of each generated clip in the assembled narration",
            "words": "not provided: no word timing is produced or estimated",
            "rounding": "milliseconds are rounded half up from absolute sample positions (no cumulative drift)",
        },
        "contractSchemaSha256": contract.schema_sha256(),
    }
    if opts.loudness:
        ext["loudness"] = opts.loudness
    doc["extensions"] = {"voiceCloningStudio": ext}
    return doc


def write_package(dest: Path, project: Project, tl: Timeline, data: np.ndarray, clips: list[np.ndarray],
                  pronunciation: dict[str, list[dict[str, str]]], opts: PackageOptions) -> dict[str, Any]:
    """Create ``dest`` (an empty folder) holding the package. Returns a summary. Raises on any inconsistency."""
    sr = tl.sample_rate
    files: list[str] = []
    audio_meta: dict[str, Any] = {"sampleRateHz": sr, "channels": 1, "synthetic": opts.synthetic,
                                  "generator": opts.engine_name}
    if opts.audio_format == "mp3":
        tmp_wav = dest / ".narration-source.wav"
        write_and_verify(tmp_wav, data, sr, 24)
        audio.encode_mp3(tmp_wav, dest / "narration.mp3", opts.mp3_bitrate_kbps)
        tmp_wav.unlink()
        info = audio.verify_output(dest / "narration.mp3")
        audio_name = "narration.mp3"
        duration_ms = max(int(round(info.duration_s * 1000)), ms_at(tl.total, sr))
        audio_meta.update(format="mp3", bitrateKbps=opts.mp3_bitrate_kbps)
        audio_meta["sampleRateHz"] = info.sample_rate or sr
    else:
        write_and_verify(dest / "narration.wav", data, sr, opts.bit_depth)
        audio_name = "narration.wav"
        duration_ms = ms_at(tl.total, sr)
        audio_meta.update(format="wav", bitDepth=opts.bit_depth)
    audio_meta["sha256"] = _sha256(dest / audio_name)
    files.append(audio_name)

    audio_files: dict[str, str] | None = None
    if opts.include_segment_files:
        (dest / "segments").mkdir()
        audio_files = {}
        for e, clip in zip(tl.entries, clips):
            rel = f"segments/{e.id}.wav"
            write_and_verify(dest / rel, clip, sr, opts.bit_depth)
            audio_files[e.id] = rel
            files.append(rel)

    doc = build_document(project, tl, audio_file=audio_name, duration_ms=duration_ms, audio_meta=audio_meta,
                         audio_files=audio_files, pronunciation=pronunciation, opts=opts)
    segs = doc["segments"]
    (dest / "timing.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    (dest / "captions.srt").write_text(to_srt(segs), encoding="utf-8", newline="\n")
    (dest / "captions.vtt").write_text(to_vtt(segs), encoding="utf-8", newline="\n")
    (dest / "script.txt").write_text(script_text(project), encoding="utf-8", newline="\n")
    files = ["timing.json", "captions.srt", "captions.vtt", "script.txt", *files]
    return {"files": files, "duration_ms": duration_ms, "segments": len(segs), "sample_rate": sr,
            "audio_file": audio_name, "document": doc}

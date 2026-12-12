"""The single source of truth for narration timing.

Everything here is integer arithmetic on **sample counts**. A phrase's length is the real length of its generated clip
(after any manual trim), a pause is a whole number of samples, and every millisecond value in an export is derived from
an *absolute* sample position with round-half-up. Nothing is accumulated in milliseconds, so rounding errors cannot add
up however long the narration is (each boundary is within half a millisecond of the true position).

The same :class:`Timeline` feeds the audio assembly, ``timing.json``, ``captions.srt`` and ``captions.vtt``, so the
files cannot disagree with each other or with the audio.

What is measured and what is not
--------------------------------
* ``start``/``end`` of an entry are **clip boundaries**: exact positions of the generated clip inside the assembled
  file. The clip includes a short natural lead-in/lead-out (about 40 ms) kept by the generation pipeline.
* ``speech_start``/``speech_end`` are an **amplitude-threshold estimate** of where the voice is audible. They are not
  forced alignment and are never presented as word or syllable timing.
* There is no word-level timing: no aligner is bundled and engine timing hints are not used, so none is invented.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from typing import Any

from ..schemas import Phrase, Project, Scene

MIN_KEEP_MS = 50          # a manual trim can never leave less than this of a clip


# ------------------------------------------------------------------ exact arithmetic
def ms_at(sample: int, sr: int) -> int:
    """Absolute sample position → integer milliseconds, rounding half up. Never accumulate these."""
    return (2 * sample * 1000 + sr) // (2 * sr)


def samples_for_ms(ms: int, sr: int) -> int:
    """A duration in whole milliseconds → whole samples (half up)."""
    return (2 * ms * sr + 1000) // 2000


def rescaled_len(n: int, sr_from: int, sr_to: int) -> int:
    """Sample count after resampling n samples from ``sr_from`` to ``sr_to`` (half up, exact integers)."""
    return n if sr_from == sr_to else (2 * n * sr_to + sr_from) // (2 * sr_from)


def clamp_trim(frames: int, sr: int, trim_start_ms: int, trim_end_ms: int) -> tuple[int, int]:
    """Samples removed from the start and the end of a clip. Always leaves at least MIN_KEEP_MS."""
    a = samples_for_ms(max(0, trim_start_ms), sr)
    b = samples_for_ms(max(0, trim_end_ms), sr)
    keep_min = min(frames, samples_for_ms(MIN_KEEP_MS, sr))
    if frames - a - b < keep_min:
        over = keep_min - (frames - a - b)
        b = max(0, b - over)
        if frames - a - b < keep_min:
            a = max(0, frames - keep_min - b)
    return a, b


# ------------------------------------------------------------------ timeline
@dataclass
class Entry:
    index: int                      # position among ALL phrases of the project
    phrase: Phrase
    scene: Scene
    scene_index: int
    clip_sr: int
    clip_frames: int
    trim_a: int                     # samples removed at the start of the stored clip
    trim_b: int
    n: int                          # samples this phrase occupies in the assembled file (at the timeline rate)
    start: int = 0                  # absolute sample positions in the assembled file
    end: int = 0
    pause: int = 0                  # silence after this phrase, in samples
    pause_kind: str = "phrase"      # "phrase" | "scene"
    speech_start: int | None = None
    speech_end: int | None = None

    @property
    def id(self) -> str:
        return self.phrase.id


@dataclass
class Timeline:
    sample_rate: int
    entries: list[Entry]
    lead: int
    trail: int
    total: int
    missing: list[dict[str, Any]] = field(default_factory=list)   # phrases without usable audio, in order
    complete: bool = False

    def ms(self, sample: int) -> int:
        return ms_at(sample, self.sample_rate)


def is_speakable(ph: Phrase) -> bool:
    return bool(ph.text.strip())


def speakable(scene: Scene) -> list[Phrase]:
    """Phrases that take part in the narration (an empty draft phrase is ignored everywhere)."""
    return [ph for ph in scene.phrases if is_speakable(ph)]


def effective_pause_ms(project: Project, scene: Scene, phrase: Phrase, *, last_in_scene: bool) -> int:
    if phrase.pause_after_ms is not None:
        return phrase.pause_after_ms
    if last_in_scene:
        return scene.pause_after_ms if scene.pause_after_ms is not None else project.scene_pause_ms
    return project.narration.phrase_pause_ms


def build_timeline(project: Project) -> Timeline | None:
    """Timeline of every phrase that has audio, in script order. ``None`` when nothing has been generated yet."""
    st = project.narration
    usable: list[tuple[int, int, Scene, Phrase]] = []
    missing: list[dict[str, Any]] = []
    idx = 0
    for si, scene in enumerate(project.scenes):
        for ph in speakable(scene):
            if ph.audio_file and ph.frames and ph.sample_rate:
                usable.append((idx, si, scene, ph))
            else:
                missing.append({"id": ph.id, "index": idx, "state": ph.state, "scene_id": scene.id})
            idx += 1
    if not usable:
        return None
    # engines differ in sample rate: assemble at the highest one, so no clip loses detail
    sr = max(ph.sample_rate or 0 for _, _, _, ph in usable)
    entries: list[Entry] = []
    for idx, si, scene, ph in usable:
        csr, frames = ph.sample_rate or sr, ph.frames or 0
        a, b = clamp_trim(frames, csr, ph.trim_start_ms, ph.trim_end_ms)
        kept = frames - a - b
        n = rescaled_len(kept, csr, sr)
        e = Entry(idx, ph, scene, si, csr, frames, a, b, n)
        last_in_scene = speakable(scene)[-1].id == ph.id
        e.pause_kind = "scene" if last_in_scene else "phrase"
        e.pause = samples_for_ms(effective_pause_ms(project, scene, ph, last_in_scene=last_in_scene), sr)
        if ph.speech_start_sample is not None and ph.speech_end_sample is not None and frames:
            lo = min(max(ph.speech_start_sample - a, 0), kept)
            hi = min(max(ph.speech_end_sample - a, 0), kept)
            e.speech_start, e.speech_end = rescaled_len(lo, csr, sr), rescaled_len(hi, csr, sr)
        entries.append(e)
    entries[-1].pause = 0                                   # silence after the last phrase is the trailing silence
    cursor = samples_for_ms(st.lead_silence_ms, sr)
    lead = cursor
    for e in entries:
        e.start, e.end = cursor, cursor + e.n
        if e.speech_start is not None and e.speech_end is not None:
            e.speech_start += e.start
            e.speech_end += e.start
        cursor = e.end + e.pause
    trail = samples_for_ms(st.trail_silence_ms, sr)
    total = cursor + trail
    return Timeline(sr, entries, lead, trail, total, missing, complete=not missing)


def timeline_signature(project: Project, tl: Timeline, audio_mtimes: dict[str, int]) -> str:
    """Changes whenever anything that affects the assembled audio changes (used to cache the preview)."""
    import hashlib
    import json
    st = project.narration
    bits = [tl.sample_rate, tl.lead, tl.trail, st.loudness_target_lufs, st.bit_depth,
            [[e.id, e.clip_frames, e.trim_a, e.trim_b, e.n, e.pause, audio_mtimes.get(e.id, 0)] for e in tl.entries]]
    if st.peak_limiter:
        bits.append("peak-limiter")
        if st.gentle_voice_limits:
            bits.append("gentle-voice-limits")
    if st.enhancement.enabled:
        bits.append(st.enhancement.model_dump())
    return hashlib.sha1(json.dumps(bits).encode()).hexdigest()[:16]


# ------------------------------------------------------------------ JSON for the UI
def timeline_json(project: Project, tl: Timeline | None, signature: str | None = None) -> dict[str, Any]:
    if tl is None:
        return {"sample_rate": None, "total_ms": 0, "total_samples": 0, "complete": False, "entries": [],
                "missing": [{"id": ph.id, "state": ph.state, "scene_id": s.id}
                            for s in project.scenes for ph in speakable(s)], "scenes": [], "signature": None,
                "synthetic": False, "accuracy": accuracy_notes()}
    sr = tl.sample_rate
    entries = []
    for e in tl.entries:
        ph = e.phrase
        item: dict[str, Any] = {
            "id": ph.id, "index": e.index, "scene_id": e.scene.id, "scene_key": e.scene.scene_key, "state": ph.state,
            "text": ph.text, "caption_text": ph.caption_text, "start_ms": ms_at(e.start, sr), "end_ms": ms_at(e.end, sr),
            "start_sample": e.start, "end_sample": e.end, "samples": e.n,
            "duration_ms": ms_at(e.end, sr) - ms_at(e.start, sr), "pause_after_ms": ms_at(e.end + e.pause, sr) - ms_at(e.end, sr),
            "pause_kind": e.pause_kind, "trim_start_ms": ph.trim_start_ms, "trim_end_ms": ph.trim_end_ms,
            "clip_ms": ms_at(e.clip_frames, e.clip_sr), "synthetic": ph.synthetic,
            "speech_start_ms": None if e.speech_start is None else ms_at(e.speech_start, sr),
            "speech_end_ms": None if e.speech_end is None else ms_at(e.speech_end, sr),
        }
        entries.append(item)
    scenes: list[dict[str, Any]] = []
    for si, scene in enumerate(project.scenes):
        ents = [e for e in tl.entries if e.scene_index == si]
        scenes.append({"id": scene.id, "key": scene.scene_key, "title": scene.title, "phrase_ids": [p.id for p in scene.phrases],
                       "start_ms": ms_at(ents[0].start, sr) if ents else None,
                       "end_ms": ms_at(ents[-1].end, sr) if ents else None})
    return {"sample_rate": sr, "total_ms": ms_at(tl.total, sr), "total_samples": tl.total, "complete": tl.complete,
            "lead_ms": ms_at(tl.lead, sr), "trail_ms": ms_at(tl.total, sr) - ms_at(tl.total - tl.trail, sr),
            "entries": entries, "missing": tl.missing, "scenes": scenes, "signature": signature,
            "synthetic": any(e.phrase.synthetic for e in tl.entries), "accuracy": accuracy_notes()}


def accuracy_notes() -> dict[str, str]:
    return {
        "clip_boundaries": "Measured: exact sample positions of each generated clip inside the assembled narration.",
        "speech_boundaries": "Estimated from audio amplitude (threshold), not forced alignment. Informational only.",
        "words": "Not provided: no aligner is bundled and engine timing hints are not used. Never estimated.",
        "rounding": "Milliseconds come from absolute sample positions rounded half up, so there is no cumulative drift.",
    }


# ------------------------------------------------------------------ canonical timing document
def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def segment_dicts(tl: Timeline, *, scene_ids: bool, audio_files: dict[str, str] | None = None,
                  pronunciation: dict[str, list[dict[str, str]]] | None = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    sr = tl.sample_rate
    for e in tl.entries:
        ph = e.phrase
        text = nfc(ph.text).strip()
        seg: dict[str, Any] = {"id": ph.id, "startMs": ms_at(e.start, sr), "endMs": ms_at(e.end, sr), "text": text}
        if scene_ids and e.scene.scene_key:
            seg["sceneId"] = e.scene.scene_key
        cap = nfc(ph.caption_text).strip() if ph.caption_text else ""
        if cap and cap != text:
            seg["captionText"] = cap
        if audio_files and ph.id in audio_files:
            seg["audioFile"] = audio_files[ph.id]
        if pronunciation and pronunciation.get(ph.id):
            seg["pronunciation"] = pronunciation[ph.id]
        out.append(seg)
    return out


def pause_dicts(tl: Timeline) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    sr = tl.sample_rate
    for k, e in enumerate(tl.entries):
        last = k == len(tl.entries) - 1
        pause = tl.trail if last else e.pause
        if pause <= 0:
            continue
        a, b = ms_at(e.end, sr), ms_at(e.end + pause, sr)
        if b <= a:
            continue
        reason = "end of narration" if last else ("scene break" if e.pause_kind == "scene" else "pause between phrases")
        out.append({"startMs": a, "endMs": b, "afterSegmentId": e.id, "reason": reason})
    return out


# ------------------------------------------------------------------ subtitles from the same segments
def _clock(ms: int, sep: str) -> str:
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, milli = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{milli:03d}"


def _cue_text(seg: dict[str, Any]) -> str:
    text = seg.get("captionText") or seg["text"]
    lines = [ln.strip() for ln in str(text).replace("\r", "").split("\n") if ln.strip()]
    return "\n".join(lines)           # a blank line would end an SRT/VTT cue, so empty lines are dropped


def to_srt(segments: list[dict[str, Any]]) -> str:
    return "\n".join(f"{i}\n{_clock(s['startMs'], ',')} --> {_clock(s['endMs'], ',')}\n{_cue_text(s)}\n"
                     for i, s in enumerate(segments, 1))


def to_vtt(segments: list[dict[str, Any]]) -> str:
    body = "\n".join(f"{s['id']}\n{_clock(s['startMs'], '.')} --> {_clock(s['endMs'], '.')}\n{_cue_text(s)}\n" for s in segments)
    return f"WEBVTT\n\n{body}"


def script_text(project: Project) -> str:
    """Plain script, NFC, one phrase per line, a blank line between scenes. Informational."""
    blocks = ["\n".join(nfc(p.text).strip() for p in sc.phrases if p.text.strip()) for sc in project.scenes]
    return "\n\n".join(b for b in blocks if b) + "\n"

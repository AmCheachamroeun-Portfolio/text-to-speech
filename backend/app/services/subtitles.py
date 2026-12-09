"""Subtitle (SRT / VTT / JSON) and timing helpers.

Timing honesty
--------------
Every generated segment is a separate audio file, so segment start/end times are *measured* from the
real audio (``measured-segment``). Splitting a segment into sentences is only *estimated* (time is
shared proportionally to text length) and is labelled ``estimated``. Cues the user edits are labelled
``manual``. Word-level timing is never produced because the model gives no alignment.
"""

from __future__ import annotations

from ..core.errors import ValidationFailed
from ..schemas import SegmentRecord, SubtitleCue, TimingAccuracy
from .text import KHMER_TERMINATORS, LATIN_TERMINATORS, count_graphemes


def _ms(t: float) -> int:
    return max(0, int(round(t * 1000)))


def format_srt_time(t: float) -> str:
    ms = _ms(t)
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def format_vtt_time(t: float) -> str:
    return format_srt_time(t).replace(",", ".")


def _normalised(cues: list[SubtitleCue]) -> list[SubtitleCue]:
    """Clamp so rounded cues never overlap and never have zero length."""
    out: list[SubtitleCue] = []
    prev_end_ms = 0
    for c in sorted(cues, key=lambda c: c.start_s):
        start = max(_ms(c.start_s), prev_end_ms)
        end = max(_ms(c.end_s), start + 1)
        out.append(c.model_copy(update={"start_s": start / 1000, "end_s": end / 1000}))
        prev_end_ms = end
    return out


def to_srt(cues: list[SubtitleCue]) -> str:
    blocks = []
    for i, c in enumerate(_normalised(cues), 1):
        blocks.append(f"{i}\n{format_srt_time(c.start_s)} --> {format_srt_time(c.end_s)}\n{c.text.strip()}\n")
    return "\n".join(blocks)


def to_vtt(cues: list[SubtitleCue]) -> str:
    blocks = ["WEBVTT\n"]
    for c in _normalised(cues):
        blocks.append(f"{format_vtt_time(c.start_s)} --> {format_vtt_time(c.end_s)}\n{c.text.strip()}\n")
    return "\n".join(blocks)


def cues_from_segments(segments: list[SegmentRecord], offset_s: float = 0.0,
                       accuracy: TimingAccuracy = "measured-segment", start_index: int = 1) -> list[SubtitleCue]:
    cues: list[SubtitleCue] = []
    for k, seg in enumerate(segments):
        if not seg.text.strip():
            continue
        cues.append(SubtitleCue(index=start_index + k, start_s=round(offset_s + seg.start_s, 4),
                                end_s=round(offset_s + seg.end_s, 4), text=seg.text, accuracy=accuracy))
    return cues


def split_cues_by_sentence(cues: list[SubtitleCue]) -> list[SubtitleCue]:
    """Split each cue at sentence ends. Sub-cue timing is *estimated* from text length."""
    out: list[SubtitleCue] = []
    for cue in cues:
        parts = _split_sentences_keep(cue.text)
        if len(parts) <= 1:
            out.append(cue)
            continue
        weights = [max(1, count_graphemes(p)) for p in parts]
        total, span, t = sum(weights), cue.end_s - cue.start_s, cue.start_s
        for p, w in zip(parts, weights):
            dur = span * w / total
            out.append(SubtitleCue(index=0, start_s=round(t, 4), end_s=round(t + dur, 4), text=p.strip(),
                                   accuracy="estimated"))
            t += dur
    for i, c in enumerate(out, 1):
        c.index = i
    return out


def _split_sentences_keep(text: str) -> list[str]:
    parts: list[str] = []
    buf = ""
    i, n = 0, len(text)
    terms = KHMER_TERMINATORS + LATIN_TERMINATORS
    while i < n:
        ch = text[i]
        buf += ch
        nxt = text[i + 1] if i + 1 < n else ""
        if ch in terms and (nxt == "" or nxt.isspace() or ch in KHMER_TERMINATORS):
            while i + 1 < n and (text[i + 1] in terms or text[i + 1] in "\"'”’)"):
                i += 1
                buf += text[i]
            parts.append(buf)
            buf = ""
        i += 1
    if buf.strip():
        parts.append(buf)
    return [p for p in parts if p.strip()]


def validate_cues(cues: list[SubtitleCue], max_end_s: float | None = None) -> list[SubtitleCue]:
    if not cues:
        raise ValidationFailed("There are no subtitle cues.")
    for c in cues:
        if c.end_s <= c.start_s:
            raise ValidationFailed(f"Cue {c.index}: the end time must be after the start time.")
        if not c.text.strip():
            raise ValidationFailed(f"Cue {c.index}: the text is empty.")
        if max_end_s is not None and c.end_s > max_end_s + 0.5:
            raise ValidationFailed(f"Cue {c.index} ends after the end of the audio.",
                                   hint=f"The audio is {max_end_s:.2f} s long.")
    ordered = sorted(cues, key=lambda c: c.start_s)
    for a, b in zip(ordered, ordered[1:]):
        if b.start_s < a.end_s - 1e-3:
            raise ValidationFailed(f"Cues {a.index} and {b.index} overlap.")
    return ordered


def cues_to_json(cues: list[SubtitleCue], fps: int | None = None) -> list[dict]:
    out = []
    for i, c in enumerate(_normalised(cues), 1):
        item = {"index": i, "startSec": c.start_s, "endSec": c.end_s, "text": c.text, "timingAccuracy": c.accuracy}
        if fps:
            item["startFrame"] = frame_at(c.start_s, fps)
            item["endFrame"] = frame_at(c.end_s, fps)
        out.append(item)
    return out


def frame_at(seconds: float, fps: int) -> int:
    """Round half-up of an absolute time. Always computed from absolute times, never accumulated."""
    return int((2 * round(seconds * 1_000_000) * fps + 1_000_000) // 2_000_000)


def frame_at_samples(sample: int, sample_rate: int, fps: int) -> int:
    """Exact integer arithmetic: round-half-up(sample * fps / sample_rate)."""
    return (2 * sample * fps + sample_rate) // (2 * sample_rate)

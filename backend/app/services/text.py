"""Khmer/English-aware text analysis: language detection, segmentation, duration estimates.

Design rules
------------
* The original script is never modified. Segments keep the exact substrings of the input.
* A break is never placed inside a Khmer grapheme cluster (consonant + COENG + consonant,
  dependent vowels, signs, ZWJ/ZWNJ) or any other Unicode combining sequence.
* Sentence boundaries follow Khmer (។ ៕) and Latin (. ! ? …) terminators; Latin "." only counts
  when it ends a word (so ``Next.js``, ``3.14`` and ``e.g.`` do not split).
"""

from __future__ import annotations

import re
import statistics
import unicodedata
from dataclasses import dataclass
from typing import Literal

COENG = "្"
ZWJ = "\u200d"
ZWNJ = "\u200c"
ZWSP = "\u200b"

KHMER_TERMINATORS = "។៕"          # ។ ៕
LATIN_TERMINATORS = ".!?…‼‽"   # . ! ? … ‼ ‽
CLAUSE_MARKS = ",;:，、；：៖"  # , ; : fullwidth variants, ៖
CLOSERS = "\"'”’»)]}」』"

_ABBREVIATIONS = {
    "e.g", "i.e", "vs", "etc", "mr", "mrs", "ms", "dr", "prof", "inc", "ltd", "co", "no", "fig", "approx",
    "st", "jr", "sr", "u.s", "a.m", "p.m",
}

Language = Literal["km", "en", "mixed", "other"]
SegmentKind = Literal["sentence", "clause", "paragraph", "forced"]


def is_khmer_char(ch: str) -> bool:
    o = ord(ch)
    return 0x1780 <= o <= 0x17FF or 0x19E0 <= o <= 0x19FF


def detect_language(text: str) -> Language:
    khmer = latin = other = 0
    for ch in text:
        if not ch.isalpha():
            continue
        if is_khmer_char(ch):
            khmer += 1
        elif ch.isascii() or "À" <= ch <= "ɏ":
            latin += 1
        else:
            other += 1
    total = khmer + latin + other
    if total == 0:
        return "en"
    if other / total > 0.5:
        return "other"
    if khmer == 0:
        return "en"
    if latin == 0 and other == 0:
        return "km"
    if khmer / total >= 0.9:
        return "km"
    if latin / total >= 0.9 and khmer / total < 0.02:
        return "en"
    return "mixed"


def is_cluster_boundary(text: str, i: int) -> bool:
    """True if a break between ``text[i-1]`` and ``text[i]`` does not split a grapheme cluster."""
    if i <= 0 or i >= len(text):
        return True
    prev, cur = text[i - 1], text[i]
    if cur in (ZWJ, ZWNJ) or prev in (COENG, ZWJ):
        return False
    if unicodedata.category(cur).startswith("M"):
        return False
    # emoji variation selector / skin tone modifiers stay attached to their base character
    # (Khmer + Latin is the supported scope; other scripts are out of scope).
    return not (cur == "\ufe0f" or "\U0001f3fb" <= cur <= "\U0001f3ff")


def count_graphemes(text: str) -> int:
    """Approximate user-perceived character count (Khmer clusters count once)."""
    n = 0
    for i, _ in enumerate(text):
        if is_cluster_boundary(text, i) and not text[i].isspace() and text[i] != ZWSP:
            n += 1
    return n


def count_words(text: str) -> int | None:
    """Word count for space-delimited text. Khmer has no inter-word spaces, so it returns None."""
    lang = detect_language(text)
    if lang == "km":
        return None
    latin_only = "".join(ch if not is_khmer_char(ch) else " " for ch in text)
    return len(re.findall(r"[\w'’-]+", latin_only))


# ------------------------------------------------------------------ duration estimate
DEFAULT_RATES = {"en": 14.0, "km": 9.5}   # characters (graphemes for Khmer) per second — rough defaults


def estimate_duration_s(text: str, calibration: dict[str, float] | None = None) -> float:
    """Rough estimate only. Uses measured rates from past generations when available."""
    rates = {**DEFAULT_RATES, **(calibration or {})}
    km = sum(1 for ch in text if is_khmer_char(ch) and unicodedata.category(ch)[0] == "L")
    other = max(0, count_graphemes(text) - km)
    secs = km / rates["km"] + other / rates["en"]
    paragraphs = len([p for p in re.split(r"\n\s*\n", text) if p.strip()])
    return round(secs + max(0, paragraphs - 1) * 0.4, 1)


def median_rate(samples: list[float]) -> float | None:
    return round(statistics.median(samples), 2) if samples else None


# ------------------------------------------------------------------ segmentation
@dataclass
class TextSegment:
    text: str
    start: int           # offsets into the original string
    end: int
    kind: SegmentKind    # how this segment ends
    paragraph_end: bool


def _is_abbreviation(text: str, dot_index: int) -> bool:
    j = dot_index
    while j > 0 and (text[j - 1].isalpha() or text[j - 1] == "."):
        j -= 1
    word = text[j:dot_index].lower().strip(".")
    return word in _ABBREVIATIONS or (len(word) == 1 and word.isalpha() and text[j:dot_index].isupper())


def _sentence_ends(par: str) -> list[int]:
    """Return end offsets (exclusive) of each sentence inside one paragraph."""
    ends: list[int] = []
    i, n = 0, len(par)
    while i < n:
        ch = par[i]
        is_end = False
        if ch in KHMER_TERMINATORS:
            is_end = True
        elif ch in LATIN_TERMINATORS:
            nxt = par[i + 1] if i + 1 < n else ""
            word_boundary = nxt == "" or nxt.isspace() or nxt in CLOSERS or nxt in LATIN_TERMINATORS \
                or is_khmer_char(nxt)
            # "Next.js", "3.14", "a?b=1" do not end a sentence; "e.g. foo" does not either.
            is_end = word_boundary and not (ch == "." and _is_abbreviation(par, i))
        if is_end:
            j = i + 1
            while j < n and (par[j] in LATIN_TERMINATORS or par[j] in KHMER_TERMINATORS or par[j] in CLOSERS):
                j += 1
            ends.append(j)
            i = j
            continue
        i += 1
    if (not ends or ends[-1] < n) and par[(ends[-1] if ends else 0):].strip():
        ends.append(n)
    return ends


def _best_split(chunk: str, limit: int) -> tuple[int, SegmentKind]:
    """Choose a split offset <= limit inside an overlong sentence without cutting a cluster."""
    window = chunk[:limit]
    # 1) clause punctuation followed by space / end of window
    for m in reversed(list(re.finditer(r"[,;:，、；：៖][\s\u200b]", window))):
        if m.end() > limit * 0.35:
            return m.end(), "clause"
    # 2) any whitespace or zero-width space (Khmer word break)
    for m in reversed(list(re.finditer(r"[\s\u200b]", window))):
        if m.end() > limit * 0.35 and is_cluster_boundary(chunk, m.end()):
            return m.end(), "clause"
    # 3) hard split, still on a cluster boundary
    k = limit
    while k > 1 and not is_cluster_boundary(chunk, k):
        k -= 1
    return max(k, 1), "forced"


def segment_text(text: str, *, max_chars: int = 220, min_chars: int = 24) -> list[TextSegment]:
    """Split ``text`` into model-sized segments at natural boundaries.

    ``max_chars`` counts code points (Khmer clusters are 2-4 code points, so Khmer segments carry
    fewer perceived characters than Latin ones for the same length, which is conservative).
    """
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    segments: list[TextSegment] = []
    for pm in re.finditer(r"(?:[^\n]|\n(?!\s*\n))+", text):
        par_start, par = pm.start(), pm.group()
        if not par.strip():
            continue
        # single newlines inside a paragraph act as soft boundaries (script lines)
        sentences: list[tuple[int, int, SegmentKind]] = []
        for lm in re.finditer(r"[^\n]+", par):
            line, base = lm.group(), lm.start()
            if not line.strip():
                continue
            prev = 0
            for end in _sentence_ends(line):
                if line[prev:end].strip():
                    sentences.append((par_start + base + prev, par_start + base + end, "sentence"))
                prev = end
        # break overlong sentences
        pieces: list[tuple[int, int, SegmentKind]] = []
        for s, e, kind in sentences:
            cur = s
            while e - cur > max_chars:
                off, k = _best_split(text[cur:e], max_chars)
                pieces.append((cur, cur + off, k))
                cur += off
            if text[cur:e].strip():
                pieces.append((cur, e, kind))
        # a piece with no letters/digits (e.g. "...", "???") is never sent to the model on its own: it stays attached to
        # the neighbouring speakable text so the display text is preserved, and is dropped if nothing speakable exists
        merged: list[tuple[int, int, SegmentKind]] = []
        carry_start: int | None = None
        for s, e, kind in pieces:
            if not any(ch.isalnum() for ch in text[s:e]):
                if merged:
                    ps, _pe, _pk = merged[-1]
                    merged[-1] = (ps, e, kind)
                elif carry_start is None:
                    carry_start = s
                continue
            if carry_start is not None:
                s, carry_start = carry_start, None
            merged.append((s, e, kind))
        pieces = merged
        # pack short neighbours together (very short inputs sound weak) but never exceed max_chars
        packed: list[tuple[int, int, SegmentKind]] = []
        for s, e, kind in pieces:
            if packed:
                ps, pe, pk = packed[-1]
                if (pe - ps) < min_chars and (e - ps) <= max_chars:
                    packed[-1] = (ps, e, kind)
                    continue
            packed.append((s, e, kind))
        if len(packed) >= 2:
            ls, le, lk = packed[-1]
            ps, pe, pk = packed[-2]
            if (le - ls) < min_chars and (le - ps) <= max_chars:
                packed[-2:] = [(ps, le, lk)]
        for idx, (s, e, kind) in enumerate(packed):
            raw = text[s:e]
            lead = len(raw) - len(raw.lstrip())
            seg_text = raw.strip()
            if not seg_text:
                continue
            segments.append(TextSegment(seg_text, s + lead, s + lead + len(seg_text), kind,
                                        paragraph_end=(idx == len(packed) - 1)))
    return segments


def pause_after_ms(seg: TextSegment, *, sentence_ms: int, clause_ms: int, paragraph_ms: int,
                   is_last: bool) -> int:
    if is_last:
        return 0
    if seg.paragraph_end:
        return paragraph_ms
    return clause_ms if seg.kind in ("clause", "forced") else sentence_ms


# ------------------------------------------------------------------ scene splitting
def split_into_scenes(script: str, mode: str = "paragraphs") -> list[str]:
    script = script.replace("\r\n", "\n").strip()
    if not script:
        return []
    if mode == "none":
        return [script]
    if mode == "lines":
        return [ln.strip() for ln in script.split("\n") if ln.strip()]
    if mode == "headings":
        parts = re.split(r"(?m)^(?=(?:#{1,6}\s|Scene\s*\d+|SCENE\s*\d+|\[Scene))", script)
        parts = [p.strip() for p in parts if p.strip()]
        if len(parts) > 1:
            return parts
    return [p.strip() for p in re.split(r"\n\s*\n", script) if p.strip()]


def scene_heading_and_body(text: str) -> tuple[str, str]:
    """Split an optional leading heading line ("# Intro", "Scene 2: Hook") from the spoken body."""
    lines = text.split("\n", 1)
    head = lines[0].strip()
    if re.match(r"^(#{1,6}\s+.+|(?:scene|SCENE)\s*\d+.*|\[scene.*\])$", head) and len(lines) > 1:
        title = re.sub(r"^#{1,6}\s+", "", head).strip("[] ")
        return title, lines[1].strip()
    return "", text.strip()

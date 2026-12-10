"""Script → scenes → phrases for narration projects (Khmer, English and mixed text).

Rules
-----
* Phrase text is always an exact substring of the script, normalised to Unicode NFC (Khmer sequences compare and
  match reliably in NFC). Words are never translated, reordered or "fixed".
* A phrase break is never placed inside a Khmer grapheme cluster (reuses ``text.segment_text``).
* Scenes come from headings by default. A sentence never becomes a scene on its own unless the author writes it so.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from .text import segment_text

_HEADING_RE = re.compile(
    r"^\s*(?:#{1,6}\s+(?P<md>.+?)"
    r"|(?:scene|SCENE|Scene)\s*(?P<num>\d+)\s*[:.\-–—]?\s*(?P<rest>.*?)"
    r"|\[(?:scene|Scene|SCENE)[^\]]*\])\s*$")
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
EXPORT_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def slug(text: str, *, max_len: int = 64) -> str:
    """ASCII, lowercase, hyphen-separated. Returns '' when the text has no ASCII letters or digits (e.g. Khmer only)."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")[:max_len].strip("-")


def suggest_export_id(name: str) -> str:
    return slug(name) or "narration"


def valid_export_id(value: str) -> bool:
    return bool(value) and len(value) <= 64 and bool(EXPORT_ID_RE.match(value))


def valid_scene_key(value: str) -> bool:
    return bool(ID_RE.match(value))


@dataclass
class ParsedScene:
    title: str = ""
    key: str = ""
    phrases: list[str] = field(default_factory=list)


def _heading(line: str) -> tuple[str, str] | None:
    """(title, key) when ``line`` is a heading such as "# Hook", "Scene 2: Request" or "[Scene]"."""
    m = _HEADING_RE.match(line)
    if not m:
        return None
    if m.group("md"):
        title = m.group("md").strip()
        return title, slug(title)
    if m.group("num"):
        rest = (m.group("rest") or "").strip()
        return (f"Scene {m.group('num')}: {rest}" if rest else f"Scene {m.group('num')}"), (slug(rest) or f"scene-{m.group('num')}")
    return "Scene", ""


def split_phrases(text: str, max_chars: int = 160) -> list[str]:
    """Split one block of narration into phrases at sentence ends (Khmer ។ ៕ and Latin . ! ?)."""
    return [nfc(seg.text) for seg in segment_text(text, max_chars=max_chars, min_chars=18)]


def parse_script(script: str, *, group_by: str = "headings", max_chars: int = 160) -> list[ParsedScene]:
    script = script.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if not script.strip():
        return []
    blocks: list[tuple[str, str, list[str]]] = []          # (title, key, lines)
    if group_by == "single":
        blocks.append(("", "", script.split("\n")))
    else:
        has_heading = group_by == "headings" and any(_heading(ln) for ln in script.split("\n"))
        if has_heading:
            title, key, lines = "", "", []
            for ln in script.split("\n"):
                h = _heading(ln)
                if h:
                    if any(x.strip() for x in lines) or title:
                        blocks.append((title, key, lines))
                    title, key, lines = h[0], h[1], []
                else:
                    lines.append(ln)
            blocks.append((title, key, lines))
        else:                                              # paragraphs (also the fallback when there are no headings)
            for para in re.split(r"\n\s*\n", script):
                if para.strip():
                    blocks.append(("", "", para.split("\n")))
    scenes: list[ParsedScene] = []
    used: set[str] = set()
    for title, key, lines in blocks:
        phrases = split_phrases("\n".join(lines), max_chars)
        if not phrases and not title:
            continue
        if key:
            base, n = key, 2
            while key in used:
                key, n = f"{base}-{n}", n + 1
            used.add(key)
        scenes.append(ParsedScene(title=nfc(title), key=key, phrases=phrases))
    # a heading with no text of its own is dropped rather than creating an empty scene
    return [s for s in scenes if s.phrases]

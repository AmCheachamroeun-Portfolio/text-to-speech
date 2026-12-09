"""Optional pronunciation dictionary.

The dictionary rewrites text *only for generation*. The display script that the user wrote and that is
saved in history/subtitles is never changed.
"""

from __future__ import annotations

import re
from pathlib import Path

from ..core import jsonio
from ..core.jsonio import CorruptMetadata
from ..schemas import PronunciationDictionary, PronunciationEntry


class PronunciationStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> PronunciationDictionary:
        try:
            return jsonio.read_model(self.path, PronunciationDictionary)
        except FileNotFoundError:
            return PronunciationDictionary()
        except CorruptMetadata:
            return PronunciationDictionary()

    def save(self, d: PronunciationDictionary) -> PronunciationDictionary:
        # drop exact duplicate "written" keys, last one wins
        unique: dict[tuple[str, bool], PronunciationEntry] = {}
        for e in d.entries:
            unique[(e.written if e.case_sensitive else e.written.lower(), e.case_sensitive)] = e
        out = PronunciationDictionary(entries=list(unique.values()))
        jsonio.write_json_atomic(self.path, out)
        return out


def apply_pronunciation(text: str, entries: list[PronunciationEntry]) -> str:
    """Replace written forms by spoken forms in a single pass (no chained replacements)."""
    active = [e for e in entries if e.enabled and e.written.strip()]
    if not active:
        return text
    active.sort(key=lambda e: len(e.written), reverse=True)
    lookup: dict[str, str] = {}
    parts: list[str] = []
    for i, e in enumerate(active):
        pat = re.escape(e.written)
        if e.whole_word:
            pat = rf"(?<![\w]){pat}(?![\w])"
        flag = "" if e.case_sensitive else "(?i:"
        group = f"(?P<e{i}>{flag}{pat}{')' if flag else ''})"
        parts.append(group)
        lookup[f"e{i}"] = e.spoken

    regex = re.compile("|".join(parts))

    def repl(m: re.Match[str]) -> str:
        return lookup[m.lastgroup or ""]

    return regex.sub(repl, text)

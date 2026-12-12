"""Optional pronunciation dictionary.

The dictionary rewrites text *only for generation*. The display script that the user wrote and that is
saved in history/subtitles is never changed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from ..core import jsonio
from ..core.jsonio import CorruptMetadata
from ..schemas import PronunciationDictionary, PronunciationEntry

_TECHNICAL_INITIALISMS = (
    "CSR", "SSR", "HTML", "CSS", "API", "HTTP", "HTTPS", "URL", "UI", "UX", "CPU", "GPU", "SQL", "OTP", "TTL",
)


class PronunciationStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> PronunciationDictionary:
        try:
            return jsonio.read_model(self.path, PronunciationDictionary)
        except FileNotFoundError:
            return PronunciationDictionary(entries=[
                PronunciationEntry(written=term, spoken=" ".join(term), case_sensitive=True)
                for term in _TECHNICAL_INITIALISMS
            ])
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


# A whole-word match must not continue into a neighbouring Latin letter/digit. Khmer letters do NOT count as word
# characters for a Latin term, because Khmer text has no spaces: in "ទៅAPI" the term "API" is still a separate word.
_LATIN_WORD = "A-Za-z0-9_À-ɏ"


def _boundaries(written: str) -> tuple[str, str]:
    if all(ord(c) < 0x250 for c in written):                      # a Latin / ASCII term
        return rf"(?<![{_LATIN_WORD}])", rf"(?![{_LATIN_WORD}])"
    return r"(?<![\w])", r"(?![\w])"


@dataclass
class AppliedTerm:
    term: str        # as written in the script
    spoken: str      # what the engine receives
    source: str      # "phrase" or "dictionary"


def apply_pronunciation_detailed(text: str, entries: list[PronunciationEntry], *,
                                 source: str = "dictionary") -> tuple[str, list[AppliedTerm]]:
    """Replace written forms by spoken forms in a single pass (no chained replacements) and say what was replaced."""
    active = [e for e in entries if e.enabled and e.written.strip()]
    if not active:
        return text, []
    active.sort(key=lambda e: len(e.written), reverse=True)
    lookup: dict[str, str] = {}
    parts: list[str] = []
    for i, e in enumerate(active):
        pat = re.escape(e.written)
        if e.whole_word:
            before, after = _boundaries(e.written)
            pat = f"{before}{pat}{after}"
        flag = "" if e.case_sensitive else "(?i:"
        group = f"(?P<e{i}>{flag}{pat}{')' if flag else ''})"
        parts.append(group)
        lookup[f"e{i}"] = e.spoken

    regex = re.compile("|".join(parts))
    applied: dict[tuple[str, str], AppliedTerm] = {}

    def repl(m: re.Match[str]) -> str:
        spoken = lookup[m.lastgroup or ""]
        applied.setdefault((m.group(0), spoken), AppliedTerm(m.group(0), spoken, source))
        return spoken

    return regex.sub(repl, text), list(applied.values())


def apply_pronunciation(text: str, entries: list[PronunciationEntry]) -> str:
    """Replace written forms by spoken forms in a single pass (no chained replacements)."""
    return apply_pronunciation_detailed(text, entries)[0]


# Latin tokens that usually need a decision about how they are pronounced: ALL-CAPS acronyms (API, JWT, SQL), names with
# internal capitals (OAuth, JavaScript, GraphQL) and tokens with digits or dots (Next.js, HTTP/2, OAuth2).
_TERM_RE = re.compile(rf"(?<![{_LATIN_WORD}])(?:[A-Z]{{2,}}[0-9]*|[A-Z][a-z]+(?:[A-Z][a-z0-9]*)+|[a-z]+[A-Z][A-Za-z0-9]*|"
                      rf"[A-Za-z]+[0-9]+[A-Za-z0-9]*|[A-Za-z]+\.(?:js|ts|io|net))(?![{_LATIN_WORD}])")
# Ordinary capitalised words are not terms; a short list of well-known product names is added explicitly.
_KNOWN_TERMS = {"React", "Vue", "Docker", "Kubernetes", "Angular", "Svelte", "Redis", "Linux", "GitHub", "Python", "Node"}


def find_terms(text: str) -> list[str]:
    """Technical-looking Latin terms in ``text``, in order of first appearance. A suggestion list only."""
    found: dict[str, None] = {}
    for m in _TERM_RE.finditer(text):
        found.setdefault(m.group(0), None)
    for word in _KNOWN_TERMS:
        if re.search(rf"(?<![{_LATIN_WORD}]){re.escape(word)}(?![{_LATIN_WORD}])", text):
            found.setdefault(word, None)
    return sorted(found, key=lambda t: text.find(t))


def uncovered_terms(text: str, entries: list[PronunciationEntry]) -> list[str]:
    """Terms from :func:`find_terms` that no enabled dictionary entry covers."""
    covered = {e.written.lower() if not e.case_sensitive else e.written for e in entries if e.enabled}
    covered_ci = {c.lower() for c in covered}
    return [t for t in find_terms(text) if t not in covered and t.lower() not in covered_ci]

"""Validation of Tech Video Studio narration packages (contract schema 1.x).

Two layers, exactly as the contract describes them:

1. **JSON Schema** (``contracts/tech-video-studio/narration.schema.json``, a byte-identical copy of the Tech Video Studio
   file; see ``SOURCE.json`` for the repository, schema version and commit). Structural rules only.
2. **Cross-field rules** that JSON Schema cannot express (ordering, overlaps, timestamps inside the audio, contiguous
   scenes, words inside segments, pauses). They are a line-by-line port of ``src/lib/narration/validate.ts`` in Tech Video
   Studio and use the same issue codes, so a message here means the same as the importer's message.

The authoritative checker is always Tech Video Studio's own importer (``npm run narration:import -- <package> --dry-run``).
This module exists so the app can refuse to export a package that the importer would reject, and tell the user why.
"""

from __future__ import annotations

import hashlib
import json
import re
import zipfile
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import jsonschema
import soundfile as sf

from . import audio

CONTRACT_DIR = Path(__file__).resolve().parents[3] / "contracts" / "tech-video-studio"
SCHEMA_PATH = CONTRACT_DIR / "narration.schema.json"
SOURCE_PATH = CONTRACT_DIR / "SOURCE.json"

MAX_MS = 24 * 60 * 60 * 1000
DURATION_WARN_MS = 40
DURATION_ERROR_MS = 250
MAX_ZIP_ENTRIES = 500
MAX_FILE_BYTES = 1024 ** 3
MAX_ZIP_BYTES = 2 * 1024 ** 3

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
PROJECT_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ROOT_FILES = {"timing.json", "captions.srt", "captions.vtt", "script.txt", "narration.wav", "narration.mp3"}
_ABSOLUTE_PATH_RE = re.compile(r"(?:/Users/|/home/|/private/var/|/var/folders/|/tmp/|/mnt/|[A-Za-z]:\\|\\\\[A-Za-z0-9_.-]+\\)")


@dataclass
class Issue:
    severity: str            # "error" | "warning"
    code: str
    path: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"severity": self.severity, "code": self.code, "path": self.path, "message": self.message}


@dataclass
class Report:
    issues: list[Issue] = field(default_factory=list)
    checks: list[dict[str, Any]] = field(default_factory=list)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors

    def err(self, code: str, path: str, message: str) -> None:
        self.issues.append(Issue("error", code, path, message))

    def warn(self, code: str, path: str, message: str) -> None:
        self.issues.append(Issue("warning", code, path, message))

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        self.checks.append({"name": name, "ok": ok, "detail": detail})

    def to_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "errors": [i.to_dict() for i in self.errors], "warnings": [i.to_dict() for i in self.warnings],
                "checks": self.checks}


# ------------------------------------------------------------------ contract provenance
@lru_cache(maxsize=1)
def load_schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def contract_source() -> dict[str, Any]:
    return json.loads(SOURCE_PATH.read_text(encoding="utf-8"))


def schema_sha256() -> str:
    return hashlib.sha256(SCHEMA_PATH.read_bytes()).hexdigest()


def schema_version() -> str:
    return str(contract_source()["schemaVersion"])


# ------------------------------------------------------------------ helpers
def unsafe_path_reason(p: Any) -> str | None:
    """Why a package-relative path is not allowed (port of ``unsafePathReason``), or None when it is safe."""
    if not isinstance(p, str) or not p:
        return "must be a non-empty string"
    if len(p) > 255:
        return "is longer than 255 characters"
    if any(ord(ch) < 32 for ch in p):
        return "contains control characters"
    if "\\" in p:
        return "uses a backslash; use forward slashes"
    if p.startswith("/"):
        return "is absolute; it must be relative to the package folder"
    if re.match(r"^[A-Za-z]:", p):
        return "contains a drive letter"
    if "://" in p:
        return "is a URL; only files inside the package are allowed"
    parts = p.split("/")
    if any(part == "" for part in parts):
        return "contains an empty path segment"
    if any(part in (".", "..") for part in parts):
        return 'contains "." or ".." (it must not leave the package folder)'
    return None


def _is_ms(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= MAX_MS


def _audio_ext(name: str) -> str | None:
    low = name.lower()
    return "wav" if low.endswith(".wav") else "mp3" if low.endswith(".mp3") else None


# ------------------------------------------------------------------ the document (timing.json)
def validate_document(doc: Any) -> list[Issue]:
    """JSON Schema + cross-field rules. Errors mean the importer would reject the document."""
    rep = Report()
    cross_issues = _cross_field(doc)
    rep.issues.extend(cross_issues)
    covered = [i.path for i in cross_issues if i.severity == "error"]
    validator = jsonschema.Draft202012Validator(load_schema())
    for e in sorted(validator.iter_errors(doc), key=lambda x: list(map(str, x.absolute_path))):
        path = ".".join(str(p) if not isinstance(p, int) else f"[{p}]" for p in e.absolute_path).replace(".[", "[") or "$"
        if any(path == c or path.startswith(c) or c.startswith(path) for c in covered):
            continue                      # the cross-field port already explained this one
        rep.err("schema-violation", path, e.message[:300])
    return rep.issues


def _cross_field(doc: Any) -> list[Issue]:
    rep = Report()
    if not isinstance(doc, dict):
        rep.err("not-an-object", "$", "The narration document must be a JSON object.")
        return rep.issues
    version = doc.get("schemaVersion")
    if not isinstance(version, str) or not re.match(r"^\d+\.\d+\.\d+$", version):
        rep.err("invalid-version", "schemaVersion", 'Must be a "major.minor.patch" string such as "1.0.0".')
        return rep.issues
    major, minor = (int(x) for x in version.split(".")[:2])
    if major != 1:
        rep.err("unsupported-schema-version", "schemaVersion", f"Version {version} is not supported (this contract is 1.x).")
        return rep.issues
    if minor > int(schema_version().split(".")[1]):
        rep.warn("newer-schema-version", "schemaVersion", f"Version {version} is newer than {schema_version()}.")
    pid = doc.get("projectId")
    if not isinstance(pid, str) or not PROJECT_RE.match(pid) or len(pid) > 64:
        rep.err("invalid-value", "projectId", 'Must be a lowercase slug of up to 64 characters, e.g. "csr-vs-ssr".')
    title = doc.get("title")
    if not isinstance(title, str) or not title.strip() or len(title) > 200:
        rep.err("invalid-value", "title", "Must be a non-empty string of up to 200 characters.")
    if doc.get("language") not in ("km", "en", "mixed"):
        rep.err("invalid-value", "language", 'Must be "km", "en" or "mixed".')

    audio_ms: int | None = None
    a = doc.get("audio")
    if not isinstance(a, dict):
        rep.err("missing-field", "audio", 'The "audio" object ({ "file", "durationMs" }) is required.')
    else:
        why = unsafe_path_reason(a.get("file"))
        if why:
            rep.err("invalid-file-reference", "audio.file", f"The audio file path {why}.")
        elif _audio_ext(a["file"]) is None:
            rep.err("unsupported-audio-format", "audio.file", "Only .wav and .mp3 audio is supported.")
        d = a.get("durationMs")
        if not _is_ms(d) or d <= 0:
            rep.err("invalid-timestamp", "audio.durationMs", "Must be a positive integer number of milliseconds.")
        else:
            audio_ms = d
        meta = a.get("metadata")
        if meta is not None:
            if not isinstance(meta, dict):
                rep.err("wrong-type", "audio.metadata", "Must be an object.")
            else:
                fmt = meta.get("format")
                if fmt is not None and fmt not in ("wav", "mp3"):
                    rep.err("invalid-value", "audio.metadata.format", 'Must be "wav" or "mp3".')
                elif fmt is not None and isinstance(a.get("file"), str) and _audio_ext(a["file"]) not in (None, fmt):
                    rep.err("invalid-value", "audio.metadata.format", f"Says {fmt} but the file name ends in .{_audio_ext(a['file'])}.")

    ids: set[str] = set()
    scene_seen: set[str] = set()
    current_scene: str | None = None
    with_scene = 0
    prev: tuple[int, int] | None = None
    ranges: list[tuple[int, int]] = []
    segs = doc.get("segments")
    if not isinstance(segs, list) or not segs:
        rep.err("missing-field", "segments", "A non-empty array of segments is required.")
        segs = []
    for i, raw in enumerate(segs):
        at = f"segments[{i}]"
        if not isinstance(raw, dict):
            rep.err("wrong-type", at, "Each segment must be an object.")
            continue
        sid = raw.get("id")
        if not isinstance(sid, str) or not ID_RE.match(sid):
            rep.err("invalid-id", f"{at}.id", 'Must be 1-64 characters: letters, digits, "_" or "-", starting with a letter or digit.')
        elif sid in ids:
            rep.err("duplicate-segment-id", f"{at}.id", f'The id "{sid}" is used more than once.')
        else:
            ids.add(sid)
        scene = raw.get("sceneId")
        if scene is not None:
            if not isinstance(scene, str) or not ID_RE.match(scene):
                rep.err("invalid-id", f"{at}.sceneId", 'Must be 1-64 characters: letters, digits, "_" or "-".')
            else:
                with_scene += 1
                if scene != current_scene:
                    if scene in scene_seen:
                        rep.err("scene-not-contiguous", f"{at}.sceneId",
                                f'Scene "{scene}" appears again after another scene. All segments of a scene must be consecutive.')
                    scene_seen.add(scene)
                    current_scene = scene
        text = raw.get("text")
        if not isinstance(text, str) or not text.strip():
            rep.err("empty-text", f"{at}.text", "The spoken text must be a non-empty string.")
        elif _nfc(text) != text:
            rep.warn("text-not-nfc", f"{at}.text", "The text is not Unicode NFC.")
        cap = raw.get("captionText")
        if cap is not None and (not isinstance(cap, str) or not cap.strip()):
            rep.err("empty-text", f"{at}.captionText", "captionText must be a non-empty string when present.")
        af = raw.get("audioFile")
        if af is not None:
            why = unsafe_path_reason(af)
            if why:
                rep.err("invalid-file-reference", f"{at}.audioFile", f"The segment audio path {why}.")
            elif _audio_ext(af) is None:
                rep.err("unsupported-audio-format", f"{at}.audioFile", "Only .wav and .mp3 audio is supported.")
        s, e = raw.get("startMs"), raw.get("endMs")
        ok_s, ok_e = _is_ms(s), _is_ms(e)
        if not ok_s:
            rep.err("invalid-timestamp", f"{at}.startMs", "Must be a non-negative integer number of milliseconds.")
        if not ok_e:
            rep.err("invalid-timestamp", f"{at}.endMs", "Must be a non-negative integer number of milliseconds.")
        if not (ok_s and ok_e):
            continue
        assert isinstance(s, int) and isinstance(e, int)
        if e <= s:
            rep.err("invalid-range", f"{at}.endMs", f"endMs ({e}) must be greater than startMs ({s}).")
            continue
        if e - s < 80:
            rep.warn("segment-very-short", at, f"The segment lasts {e - s} ms; it will flash by.")
        if prev:
            if s < prev[0]:
                rep.err("segment-out-of-order", f"{at}.startMs", f"Starts at {s} ms, before the previous segment ({prev[0]} ms).")
            elif s < prev[1]:
                rep.err("segment-overlap", f"{at}.startMs", f"Starts at {s} ms but the previous segment runs until {prev[1]} ms.")
        if audio_ms is not None and e > audio_ms:
            rep.err("segment-exceeds-audio", f"{at}.endMs", f"Ends at {e} ms, after the end of the audio ({audio_ms} ms).")
        prev = (s, e)
        ranges.append((s, e))
        if raw.get("words") is not None:
            _check_words(rep, at, raw, s, e)
        pr = raw.get("pronunciation")
        if pr is not None:
            if not isinstance(pr, list):
                rep.err("wrong-type", f"{at}.pronunciation", "Must be an array.")
            else:
                for j, h in enumerate(pr):
                    if not (isinstance(h, dict) and isinstance(h.get("term"), str) and h["term"]
                            and isinstance(h.get("spoken"), str) and h["spoken"]):
                        rep.err("invalid-value", f"{at}.pronunciation[{j}]", 'Each hint needs a non-empty "term" and "spoken".')
    if segs and 0 < with_scene < len(segs):
        rep.warn("partial-scene-ids", "segments", "Only some segments have a sceneId. Segments without one stay in the scene before them.")

    pauses = doc.get("pauses")
    if pauses is not None:
        if not isinstance(pauses, list):
            rep.err("wrong-type", "pauses", "Must be an array.")
        else:
            last_end = -1
            for i, p in enumerate(pauses):
                at = f"pauses[{i}]"
                if not (isinstance(p, dict) and _is_ms(p.get("startMs")) and _is_ms(p.get("endMs"))):
                    rep.err("pause-invalid", at, "Each pause needs integer startMs and endMs.")
                    continue
                ps, pe = p["startMs"], p["endMs"]
                if pe <= ps:
                    rep.err("pause-invalid", at, f"endMs ({pe}) must be greater than startMs ({ps}).")
                    continue
                if ps < last_end:
                    rep.err("pause-invalid", at, "Pauses must be sorted and must not overlap each other.")
                last_end = pe
                if audio_ms is not None and pe > audio_ms:
                    rep.err("pause-invalid", at, f"Ends at {pe} ms, after the end of the audio ({audio_ms} ms).")
                hit = next((r for r in ranges if ps < r[1] and pe > r[0]), None)
                if hit:
                    rep.err("pause-overlaps-segment", at, f"Overlaps a segment ({hit[0]}-{hit[1]} ms). A pause is silence.")
                after = p.get("afterSegmentId")
                if after is not None and not (isinstance(after, str) and after in ids):
                    rep.err("invalid-id", f"{at}.afterSegmentId", "Must be the id of an existing segment.")
    return rep.issues


def _check_words(rep: Report, at: str, raw: dict[str, Any], s: int, e: int) -> None:
    words = raw["words"]
    if not isinstance(words, list) or not words:
        rep.err("invalid-words", f"{at}.words", "Must be a non-empty array when present. Omit it when word timing was not measured.")
        return
    word_end = s
    for j, w in enumerate(words):
        wat = f"{at}.words[{j}]"
        ok_word = isinstance(w, dict) and isinstance(w.get("text"), str) and w["text"]
        if not (ok_word and _is_ms(w.get("startMs")) and _is_ms(w.get("endMs"))):
            rep.err("invalid-words", wat, "Each word needs a non-empty text and integer startMs / endMs.")
            continue
        if w["endMs"] < w["startMs"]:
            rep.err("invalid-words", wat, f"endMs ({w['endMs']}) is before startMs ({w['startMs']}).")
        elif w["startMs"] < word_end:
            rep.err("invalid-words", wat, f"Starts at {w['startMs']} ms, before the previous word or the segment ({word_end} ms).")
        elif w["endMs"] > e:
            rep.err("invalid-words", wat, f"Ends at {w['endMs']} ms, after the segment ({e} ms).")
        else:
            word_end = w["endMs"]


def _nfc(text: str) -> str:
    import unicodedata
    return unicodedata.normalize("NFC", text)


def check_against_measured_audio(doc: dict[str, Any], measured_ms: int) -> list[Issue]:
    """Port of ``checkAgainstMeasuredAudio``: declared vs measured length (40 ms warning, 250 ms error)."""
    out: list[Issue] = []
    diff = abs(int(doc["audio"]["durationMs"]) - measured_ms)
    if diff > DURATION_ERROR_MS:
        out.append(Issue("error", "audio-duration-mismatch", "audio.durationMs",
                         f"Declares {doc['audio']['durationMs']} ms but the audio file is {measured_ms} ms long ({diff} ms apart)."))
    elif diff > DURATION_WARN_MS:
        out.append(Issue("warning", "audio-duration-drift", "audio.durationMs",
                         f"Declares {doc['audio']['durationMs']} ms but the audio file is {measured_ms} ms long ({diff} ms apart)."))
    last = doc["segments"][-1]
    if last["endMs"] > measured_ms + DURATION_WARN_MS:
        out.append(Issue("error", "segment-exceeds-audio", f"segments[{len(doc['segments']) - 1}].endMs",
                         f"Ends at {last['endMs']} ms but the real audio ends at {measured_ms} ms."))
    return out


# ------------------------------------------------------------------ subtitles
_TIME_RE = re.compile(r"(\d+):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d+):(\d{2}):(\d{2})[,.](\d{3})")


def parse_cues(body: str) -> list[tuple[int, int, str]]:
    """Cues of an SRT or VTT file as (startMs, endMs, text). Strict: anything unexpected is an error for the caller."""
    cues: list[tuple[int, int, str]] = []
    for block in re.split(r"\n\s*\n", body.replace("\r\n", "\n").strip()):
        lines = block.split("\n")
        for k, ln in enumerate(lines):
            m = _TIME_RE.search(ln)
            if m:
                g = [int(x) for x in m.groups()]
                start = ((g[0] * 60 + g[1]) * 60 + g[2]) * 1000 + g[3]
                end = ((g[4] * 60 + g[5]) * 60 + g[6]) * 1000 + g[7]
                cues.append((start, end, "\n".join(lines[k + 1:]).strip()))
                break
    return cues


def check_subtitles(rep: Report, doc: dict[str, Any], files: dict[str, str]) -> None:
    """captions.srt / captions.vtt must match timing.json segment for segment, to the millisecond."""
    segs = doc["segments"]
    total = doc["audio"]["durationMs"]
    for name in ("captions.srt", "captions.vtt"):
        body = files.get(name)
        if body is None:
            rep.warn("subtitle-missing", name, "Not included (recommended by the contract).")
            continue
        if name.endswith(".vtt") and not body.startswith("WEBVTT"):
            rep.err("subtitle-invalid", name, "A WebVTT file must start with WEBVTT.")
            continue
        cues = parse_cues(body)
        if len(cues) != len(segs):
            rep.err("subtitle-count-mismatch", name, f"{len(cues)} cues but {len(segs)} segments.")
            continue
        bad = 0
        prev_end = 0
        for i, ((cs, ce, ct), seg) in enumerate(zip(cues, segs)):
            expected = " ".join((seg.get("captionText") or seg["text"]).split())
            if cs != seg["startMs"] or ce != seg["endMs"]:
                rep.err("subtitle-timing-mismatch", f"{name}#{i + 1}",
                        f"{cs}-{ce} ms but segment {seg['id']} is {seg['startMs']}-{seg['endMs']}.")
                bad += 1
            if " ".join(ct.split()) != expected:
                rep.err("subtitle-text-mismatch", f"{name}#{i + 1}", f"Text differs from segment {seg['id']}.")
                bad += 1
            if cs < prev_end:
                rep.err("subtitle-overlap", f"{name}#{i + 1}", "Overlaps the previous cue.")
                bad += 1
            if ce > total:
                rep.err("subtitle-beyond-audio", f"{name}#{i + 1}", f"Ends at {ce} ms, after the audio ({total} ms).")
                bad += 1
            prev_end = ce
        rep.check(f"{name} matches timing.json", bad == 0, f"{len(cues)} cues")


# ------------------------------------------------------------------ a whole package folder
def validate_package(folder: Path, *, private_markers: list[str] | None = None, expect_synthetic: bool | None = None) -> Report:
    """Validate an exported package on disk the way the importer would, plus privacy checks."""
    rep = Report()
    folder = Path(folder)
    files: dict[str, Path] = {}
    for p in sorted(folder.rglob("*")):
        if p.is_symlink():
            rep.err("symlink-entry", str(p.relative_to(folder)), "Symbolic links are not allowed in a package.")
            continue
        if p.is_file():
            files[p.relative_to(folder).as_posix()] = p
    for name in files:
        why = unsafe_path_reason(name)
        if why:
            rep.err("invalid-file-reference", name, f"The package path {why}.")
    path_codes = ("invalid-file-reference", "symlink-entry")
    rep.check("Package paths are safe relative paths", not any(i.code in path_codes for i in rep.issues), f"{len(files)} files")
    if len(files) > MAX_ZIP_ENTRIES:
        rep.err("too-many-entries", "$", f"{len(files)} files; the importer accepts at most {MAX_ZIP_ENTRIES} per archive.")
    for name, p in files.items():
        if p.stat().st_size > MAX_FILE_BYTES:
            rep.err("file-too-large", name, "Larger than the importer's per-file limit of 1 GiB.")
    if sum(p.stat().st_size for p in files.values()) > MAX_ZIP_BYTES:
        rep.err("archive-too-large", "$", "More than the importer's 2 GiB total limit.")

    # --- timing.json
    timing_path = files.get("timing.json")
    if timing_path is None:
        rep.err("missing-required-file", "timing.json", "timing.json is required.")
        return rep
    try:
        raw = timing_path.read_bytes()
        text = raw.decode("utf-8")
        doc = json.loads(text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        rep.err("invalid-json", "timing.json", f"Not valid UTF-8 JSON: {exc}")
        return rep
    doc_issues = validate_document(doc)
    rep.issues.extend(doc_issues)
    rep.check("timing.json matches the shared schema and cross-field rules", not any(i.severity == "error" for i in doc_issues),
              f"schema {doc.get('schemaVersion')} ({schema_sha256()[:12]})")
    if any(i.severity == "error" for i in doc_issues):
        return rep

    # --- audio
    audio_name = doc["audio"]["file"]
    ap = files.get(audio_name)
    if ap is None:
        rep.err("missing-audio-file", audio_name, "The audio file named in timing.json is not in the package.")
        return rep
    try:
        info = audio.probe(ap)
        if audio_name.lower().endswith(".wav"):
            sfi = sf.info(str(ap))
            measured_ms = (2 * sfi.frames * 1000 + sfi.samplerate) // (2 * sfi.samplerate)
            if sfi.subtype not in ("PCM_16", "PCM_24", "PCM_32", "PCM_U8", "PCM_S8"):
                rep.err("unsupported-audio-format", audio_name, f"WAV must be PCM, not {sfi.subtype}.")
            data, _ = sf.read(str(ap), dtype="float32", always_2d=True)       # decodes the whole file: proves it is playable
            if data.shape[0] != sfi.frames:
                rep.err("audio-unreadable", audio_name, "The file did not decode to its declared length.")
        else:
            measured_ms = int(round(info.duration_s * 1000))
        rep.check("Narration audio exists, decodes and has a measured duration", True, f"{measured_ms} ms ({info.sample_rate} Hz)")
    except Exception as exc:  # noqa: BLE001
        rep.err("audio-unreadable", audio_name, f"The audio file could not be decoded: {exc}")
        return rep
    rep.issues.extend(check_against_measured_audio(doc, measured_ms))
    tolerance = 1 if audio_name.lower().endswith(".wav") else DURATION_WARN_MS
    if abs(doc["audio"]["durationMs"] - measured_ms) > tolerance:
        rep.err("audio-duration-mismatch", "audio.durationMs",
                f"Declared {doc['audio']['durationMs']} ms, measured {measured_ms} ms (allowed difference {tolerance} ms).")
    rep.check("Declared audio duration equals the measured duration", abs(doc["audio"]["durationMs"] - measured_ms) <= tolerance)

    # --- segment clips
    seg_bad = 0
    referenced: set[str] = set()
    for i, seg in enumerate(doc["segments"]):
        af = seg.get("audioFile")
        if af is None:
            continue
        referenced.add(af)
        sp = files.get(af)
        if sp is None:
            rep.err("missing-audio-file", f"segments[{i}].audioFile", f'"{af}" does not exist in the package.')
            seg_bad += 1
            continue
        try:
            si = sf.info(str(sp))
            clip_ms = (2 * si.frames * 1000 + si.samplerate) // (2 * si.samplerate)
            if abs(clip_ms - (seg["endMs"] - seg["startMs"])) > 1:
                rep.err("segment-clip-length", f"segments[{i}].audioFile",
                        f"The clip is {clip_ms} ms but the segment lasts {seg['endMs'] - seg['startMs']} ms.")
                seg_bad += 1
        except Exception as exc:  # noqa: BLE001
            rep.err("audio-unreadable", af, f"Could not be decoded: {exc}")
            seg_bad += 1
    for name in files:
        if name.startswith("segments/") and name not in referenced:
            rep.warn("unreferenced-segment-audio", name, "No segment refers to this file, so the importer ignores it.")
    if referenced:
        rep.check("Segment audio files exist and match their segments", seg_bad == 0, f"{len(referenced)} files")

    # --- subtitles
    texts: dict[str, str] = {}
    for name in ("captions.srt", "captions.vtt"):
        if name in files:
            try:
                texts[name] = files[name].read_bytes().decode("utf-8")
            except UnicodeDecodeError:
                rep.err("invalid-encoding", name, "The file is not valid UTF-8 text.")
    check_subtitles(rep, doc, texts)
    if "script.txt" not in files:
        rep.warn("script-missing", "script.txt", "Not included (optional).")

    # --- synthetic flag
    synthetic = bool(doc["audio"].get("metadata", {}).get("synthetic"))
    if expect_synthetic is not None and synthetic != expect_synthetic:
        rep.err("synthetic-flag-mismatch", "audio.metadata.synthetic",
                "The synthetic flag does not match how the audio was produced.")
    if synthetic:
        rep.warn("synthetic-audio", "audio.metadata.synthetic",
                 "This narration was produced by a test engine. It is NOT real cloned speech and must not be published.")

    # --- unexpected files and privacy
    for name in files:
        allowed = name in ROOT_FILES or (name.startswith("segments/") and name.count("/") == 1 and _audio_ext(name))
        if not allowed:
            rep.err("unexpected-file", name, "Not part of the narration package; it must not be exported.")
    private_hits = 0
    markers = [m for m in (private_markers or []) if m]
    for name in ("timing.json", "captions.srt", "captions.vtt", "script.txt"):
        if name not in files:
            continue
        body = files[name].read_text(encoding="utf-8", errors="replace")
        if _ABSOLUTE_PATH_RE.search(body):
            # an absolute path inside spoken text is possible but suspicious enough to block an automated export
            rep.err("absolute-path-in-package", name, "Contains what looks like a local file path.")
            private_hits += 1
        for m in markers:
            if m in body:
                rep.err("private-data-in-package", name, "Contains an identifier of a private voice profile or reference recording.")
                private_hits += 1
                break
    rep.check("No private voice data, local paths or unexpected files", private_hits == 0 and not any(
        i.code == "unexpected-file" for i in rep.issues))
    return rep


# ------------------------------------------------------------------ a ZIP archive
def validate_zip(path: Path) -> Report:
    """Check an archive against the importer's limits before anyone tries to import it."""
    rep = Report()
    try:
        zf = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        rep.err("malformed-zip", path.name, f"Not a valid ZIP archive: {exc}")
        return rep
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            rep.err("too-many-entries", path.name, f"{len(infos)} entries (limit {MAX_ZIP_ENTRIES}).")
        total = 0
        names: set[str] = set()
        roots: set[str] = set()
        for zi in infos:
            n = zi.filename
            if zi.is_dir():
                continue
            why = unsafe_path_reason(n)
            if why:
                rep.err("unsafe-path", n, f"The entry path {why}.")
            if n in names:
                rep.err("duplicate-entry", n, "Duplicate entry.")
            names.add(n)
            if zi.flag_bits & 0x1:
                rep.err("encrypted-entry", n, "Encrypted entries are not supported.")
            if (zi.external_attr >> 16) & 0o170000 == 0o120000:
                rep.err("symlink-entry", n, "Symbolic links are not supported.")
            if zi.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                rep.err("unsupported-compression", n, "Only stored and deflate compression are supported.")
            if zi.file_size > MAX_FILE_BYTES:
                rep.err("file-too-large", n, "Larger than 1 GiB.")
            if zi.file_size >= 0xFFFFFFFF:
                rep.err("zip64-unsupported", n, "ZIP64 is not supported.")
            total += zi.file_size
            roots.add(n.split("/")[0] if "/" in n else "")
        if total > MAX_ZIP_BYTES:
            rep.err("archive-too-large", path.name, "More than 2 GiB uncompressed.")
        if "" in roots and len(roots) > 1:
            rep.err("mixed-roots", path.name, "Files must be all at the archive root or all inside one top folder.")
        elif len(roots) > 1 and "" not in roots:
            rep.err("mixed-roots", path.name, "Files must all be inside one top folder (or all at the root).")
        bad = zf.testzip()
        if bad:
            rep.err("crc-mismatch", bad, "CRC check failed.")
    rep.check("ZIP structure follows the importer's limits", rep.ok, f"{len(infos)} entries")
    return rep

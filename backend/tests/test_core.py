"""Safe paths, IDs, atomic JSON, pronunciation and frame arithmetic."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest
from pydantic import BaseModel

from app.core import jsonio
from app.core.errors import UnsafePath, ValidationFailed
from app.core.safe import is_valid_id, new_id, require_id, safe_join, sanitize_filename, unique_path
from app.schemas import PronunciationEntry, SegmentRecord, SubtitleCue
from app.services.pronunciation import PronunciationStore, apply_pronunciation
from app.services.subtitles import (
    cues_from_segments,
    format_srt_time,
    frame_at,
    frame_at_samples,
    to_srt,
    to_vtt,
    validate_cues,
)


# ------------------------------------------------------------------ safe paths & ids
def test_safe_join_blocks_traversal(tmp_path: Path):
    assert safe_join(tmp_path, "a", "b.wav") == (tmp_path / "a" / "b.wav").resolve()
    for bad in ("../x", "a/../../x", "/etc/passwd", "..", "a/../.."):
        with pytest.raises(UnsafePath):
            safe_join(tmp_path, bad)


def test_safe_join_blocks_symlink_escape(tmp_path: Path):
    outside = tmp_path / "outside"
    outside.mkdir()
    root = tmp_path / "root"
    root.mkdir()
    try:
        (root / "link").symlink_to(outside)
    except OSError:  # Windows allows symlinks only with Developer Mode or administrator rights
        pytest.skip("this system does not allow creating symlinks")
    with pytest.raises(UnsafePath):
        safe_join(root, "link", "secret.txt")


def test_ids_are_validated():
    assert is_valid_id(new_id("gen"))
    for bad in ("", "../x", "a b", "A_UPPER", "x" * 200, "gen/../1"):
        assert not is_valid_id(bad)
        with pytest.raises(UnsafePath):
            require_id(bad)


def test_filename_sanitising():
    assert "/" not in sanitize_filename("../../evil/name.wav")
    assert sanitize_filename("  weird:name?.wav ").endswith(".wav")
    assert sanitize_filename("") == "file"
    assert not sanitize_filename(".hidden").startswith(".")
    assert len(sanitize_filename("a" * 500 + ".wav")) <= 80
    assert sanitize_filename("សួស្តី.wav").endswith(".wav")       # Khmer names are kept


def test_unique_path_never_overwrites(tmp_path: Path):
    p = tmp_path / "out.wav"
    p.write_bytes(b"1")
    q = unique_path(p)
    assert q != p and not q.exists()


# ------------------------------------------------------------------ atomic JSON
class Item(BaseModel):
    id: str
    n: int = 0


def test_atomic_write_roundtrip_keeps_khmer(tmp_path: Path):
    p = tmp_path / "a.json"
    jsonio.write_json_atomic(p, {"text": "សួស្តី"})
    assert "សួស្តី" in p.read_text(encoding="utf-8")     # not escaped to \uXXXX
    assert jsonio.read_json(p)["text"] == "សួស្តី"
    assert not list(tmp_path.glob("*.tmp"))


def test_corrupt_json_is_reported_not_crashed(tmp_path: Path):
    d = tmp_path / "items" / "i1"
    d.mkdir(parents=True)
    (d / "item.json").write_text(json.dumps({"id": "i1", "n": 1}), encoding="utf-8")
    d2 = tmp_path / "items" / "i2"
    d2.mkdir()
    (d2 / "item.json").write_text("{ not json", encoding="utf-8")
    items, problems = jsonio.load_models_in(tmp_path / "items", "item.json", Item)
    assert [i.id for i in items] == ["i1"]
    assert len(problems) == 1 and "i2" in json.dumps(problems)
    with pytest.raises(jsonio.CorruptMetadata):
        jsonio.read_json(d2 / "item.json")


def test_concurrent_writes_never_produce_partial_files(tmp_path: Path):
    p = tmp_path / "c.json"
    errors: list[Exception] = []

    def worker(k: int) -> None:
        try:
            for i in range(40):
                jsonio.write_json_atomic(p, {"k": k, "i": i, "pad": "x" * 2000})
                jsonio.read_json(p)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(k,)) for k in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors
    assert jsonio.read_json(p)["pad"] == "x" * 2000


# ------------------------------------------------------------------ pronunciation

def test_technical_initialism_defaults_are_spoken_only_and_can_be_replaced(tmp_path: Path):
    store = PronunciationStore(tmp_path / "pronunciation.json")
    written = "ទៅCSRនិងSSR: HTML CSS API HTTP HTTPS URL UI UX CPU GPU SQL OTP TTL."
    natural = " Redis Kafka Docker JSON Execute Execution Hydration APIs HTTPS2 ui."
    spoken = "ទៅC S RនិងS S R: H T M L C S S A P I H T T P H T T P S U R L U I U X C P U G P U S Q L O T P T T L."
    assert apply_pronunciation(written + natural, store.load().entries) == spoken + natural
    store.save(store.load().model_copy(update={"entries": []}))
    assert store.load().entries == []
def E(w: str, s: str, **kw):
    return PronunciationEntry(written=w, spoken=s, **kw)


def test_pronunciation_replaces_whole_words_only():
    out = apply_pronunciation("Use API and APIs; I like Api.", [E("API", "A P I")])
    assert out == "Use A P I and APIs; I like A P I."


def test_pronunciation_is_single_pass_not_chained():
    out = apply_pronunciation("a b", [E("a", "b"), E("b", "c")])
    assert out == "b c"


def test_pronunciation_case_sensitive_and_disabled():
    entries = [E("Next.js", "next jay ess", case_sensitive=True), E("TS", "type script", enabled=False)]
    assert apply_pronunciation("Next.js and next.js and TS", entries) == "next jay ess and next.js and TS"


def test_pronunciation_longest_match_wins():
    out = apply_pronunciation("React Native", [E("React", "ree-act"), E("React Native", "react nay-tiv")])
    assert out == "react nay-tiv"


# ------------------------------------------------------------------ frames & subtitles
def test_frame_math_matches_exact_rational_rounding():
    import math
    from fractions import Fraction
    for sr in (24000, 44100, 48000):
        for fps in (24, 25, 30, 60):
            for sample in (0, 1, 12345, sr, 3 * sr + 17, 7_654_321):
                exact = Fraction(sample * fps, sr)
                assert frame_at_samples(sample, sr, fps) == math.floor(exact + Fraction(1, 2))


def test_no_cumulative_rounding_drift():
    """100 scenes of 1.0333 s at 30 fps: the last end-frame equals the frame of the total, not a sum of rounded parts."""
    sr, fps = 48000, 30
    dur = int(1.0333 * sr)
    starts = [i * dur for i in range(101)]
    frames = [frame_at_samples(s, sr, fps) for s in starts]
    assert frames[-1] == frame_at_samples(100 * dur, sr, fps)
    durations = [b - a for a, b in zip(frames, frames[1:], strict=False)]
    assert sum(durations) == frames[-1] - frames[0]
    naive = sum(round(dur / sr * fps) for _ in range(100))
    assert abs(frames[-1] - naive) <= 4     # naive per-scene rounding drifts; absolute-position rounding does not


def test_frame_at_is_half_up():
    assert frame_at(0.5 / 30, 30) == 1       # exactly half a frame rounds up
    assert frame_at(0.49 / 30, 30) == 0


def test_srt_vtt_formats_and_ordering():
    cues = [SubtitleCue(index=1, start_s=0.0, end_s=1.234, text="សួស្តី", accuracy="measured-segment"),
            SubtitleCue(index=2, start_s=1.234, end_s=3661.5, text="Hello", accuracy="measured-segment")]
    srt, vtt = to_srt(cues), to_vtt(cues)
    assert "00:00:00,000 --> 00:00:01,234" in srt
    assert "01:01:01,500" in srt
    assert vtt.startswith("WEBVTT") and "00:00:01.234" in vtt
    assert format_srt_time(59.9996) == "00:01:00,000"


def test_validate_cues_rejects_bad_input():
    ok = SubtitleCue(index=1, start_s=0, end_s=1, text="a", accuracy="manual")
    with pytest.raises(ValidationFailed):
        validate_cues([])
    with pytest.raises(ValidationFailed):
        validate_cues([ok.model_copy(update={"end_s": 0})])
    with pytest.raises(ValidationFailed):
        validate_cues([ok.model_copy(update={"text": "  "})])
    with pytest.raises(ValidationFailed):
        validate_cues([ok, ok.model_copy(update={"index": 2, "start_s": 0.5, "end_s": 2})])
    with pytest.raises(ValidationFailed):
        validate_cues([ok], max_end_s=0.1)


def test_cues_from_segments_are_measured_and_skip_blank():
    segs = [SegmentRecord(index=0, text="A", spoken_text="A", start_s=0, end_s=1, duration_s=1),
            SegmentRecord(index=1, text="  ", spoken_text="", start_s=1, end_s=2, duration_s=1),
            SegmentRecord(index=2, text="B", spoken_text="B", start_s=2, end_s=3, duration_s=1)]
    cues = cues_from_segments(segs)
    assert [c.text for c in cues] == ["A", "B"]
    assert all(c.accuracy == "measured-segment" for c in cues)

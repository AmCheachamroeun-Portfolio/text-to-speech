"""Segmentation, Khmer grapheme safety and language detection (pure functions, no engine)."""

from __future__ import annotations

import unicodedata

import pytest

from app.services.text import (
    COENG,
    count_graphemes,
    detect_language,
    is_cluster_boundary,
    segment_text,
    split_into_scenes,
)

KHMER_LONG = ("នេះគឺជាប្រយោគខ្មែរដ៏វែងមួយ" * 40) + "។"


def test_language_detection():
    assert detect_language("សួស្តីអ្នកទាំងអស់គ្នា") == "km"
    assert detect_language("Hello everyone, welcome.") == "en"
    assert detect_language("ខ្ញុំប្រើ React និង TypeScript ជារៀងរាល់ថ្ងៃ") == "mixed"


def test_khmer_and_latin_sentence_boundaries():
    segs = segment_text("សួស្តី។ ខ្ញុំសុខសប្បាយ។ Hello there. How are you today?", max_chars=30, min_chars=1)
    assert len(segs) >= 3
    assert all(s.text.strip() == s.text for s in segs)


def test_abbreviations_versions_and_domains_do_not_split():
    text = "We use Next.js 14.2 and Node.js daily, e.g. for APIs. Version 3.14 is stable."
    segs = segment_text(text, max_chars=300, min_chars=1)
    joined = " ".join(s.text for s in segs)
    assert "Next.js" in joined and "3.14" in joined
    for s in segs:
        assert not s.text.endswith("Next.") and not s.text.endswith("3.")


@pytest.mark.parametrize("limit", [40, 80, 120])
def test_forced_splits_never_cut_a_khmer_cluster(limit: int):
    segs = segment_text(KHMER_LONG, max_chars=limit, min_chars=1)
    assert len(segs) > 1
    for s in segs:
        assert len(s.text) <= limit + 2
        # a segment must not start with a combining mark / dependent vowel / coeng continuation
        first = s.text[0]
        assert not unicodedata.category(first).startswith("M"), f"segment starts with a combining mark: {s.text[:6]!r}"
        assert not s.text.endswith(COENG), "segment ends in the middle of a subscript cluster"
    # nothing lost or reordered
    assert "".join(x.text for x in segs).replace(" ", "") == KHMER_LONG.replace(" ", "")


def test_cluster_boundary_rules():
    word = "ក្ក"                       # consonant + COENG + consonant
    assert is_cluster_boundary(word, 1) is False   # between consonant and coeng
    assert is_cluster_boundary(word, 2) is False   # between coeng and subscript consonant
    assert is_cluster_boundary("កា", 1) is False   # dependent vowel
    assert is_cluster_boundary("ab", 1) is True


def test_grapheme_count_counts_khmer_clusters_once():
    assert count_graphemes("ក្ក") == 1
    assert count_graphemes("កា") == 1
    assert count_graphemes("abc") == 3


def test_short_neighbours_are_packed_but_limit_respected():
    segs = segment_text("Hi. Yo. Ok. Go. Be. Do.", max_chars=220, min_chars=24)
    assert len(segs) == 1


def test_paragraph_markers():
    segs = segment_text("First paragraph has enough words to stand alone here.\n\nSecond paragraph also has enough words.")
    assert len(segs) == 2
    assert segs[0].paragraph_end and segs[1].paragraph_end


def test_symbol_only_text_has_no_speakable_segments():
    assert segment_text("!!! ??? ...") == []
    assert segment_text("   \n\n  ") == []
    segs = segment_text("Wait... ??? Really?")
    assert len(segs) == 1 and "???" in segs[0].text     # punctuation preserved in display text


def test_scene_splitting_modes():
    script = "# Intro\nHello.\n\n# Body\nMore text.\n\nLast bit."
    assert len(split_into_scenes(script, "paragraphs")) == 3
    assert len(split_into_scenes(script, "headings")) == 2
    assert split_into_scenes(script, "none") == [script.strip()]
    assert split_into_scenes("", "paragraphs") == []

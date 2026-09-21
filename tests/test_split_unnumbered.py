"""WisdomLib paragraphs printed without a number, moved into the numbering gap they fill."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scrapers"))

import split_unnumbered_paragraphs as splitter  # noqa: E402

BRAHMA = "Ayurveda recited by Brahma received by Prajapati then Ashwins then Indra obtained it entirely"
DISEASES = "diseases arose impediments austerity fasting study continence vows embodied souls great sages assembled"
SAGES = "Angiras Jamadagni Vasishtha Kashyapa Bhrigu Atreya Gautama Sankhya Pulastya Narada Asita Agastya"


def verse(label, start, end, text):
    return {"verse_number": label, "verse_start": start, "verse_end": end, "verse_part": None,
            "text": text, "is_colophon": False, "verse_uncertain": False}


def shloka(label, start, end, english):
    return {"shloka_number": label, "verse_start": start, "verse_end": end, "english": english}


SHLOKAS = [shloka("4-5", 4, 5, BRAHMA), shloka("6-7", 6, 7, DISEASES), shloka("8-15", 8, 15, SAGES)]


def test_paragraph_matching_the_gap_becomes_its_own_verse():
    run = [verse("4-5", 4, 5, BRAHMA + "\n" + DISEASES), verse("8-14", 8, 14, SAGES)]
    [(first, pieces, _)] = splitter.split_run("x", run, SHLOKAS)
    assert first["text"] == BRAHMA
    assert [(p["verse_number"], p["text"], p["split_from"]) for p in pieces] == [("6-7", DISEASES, "4-5")]


def test_no_gap_no_split():
    run = [verse("4-5", 4, 5, BRAHMA + "\n" + DISEASES), verse("6-7", 6, 7, DISEASES)]
    assert splitter.split_run("x", run, SHLOKAS) == []


def test_paragraph_continuing_its_own_verse_stays():
    run = [verse("4-5", 4, 5, BRAHMA + "\n" + BRAHMA + " again"), verse("8-14", 8, 14, SAGES)]
    assert splitter.split_run("x", run, SHLOKAS) == []


def test_match_outside_the_gap_is_not_used():
    # The paragraph matches verses 8-15, which WisdomLib already has.
    run = [verse("4-5", 4, 5, BRAHMA + "\n" + SAGES), verse("8-14", 8, 14, SAGES)]
    assert splitter.split_run("x", run, SHLOKAS) == []


def test_closing_paragraph_moves_on_the_narrower_test():
    # Scores too low for the clear-match rule, but clearly closer to the skipped verse than its own.
    shlokas = [shloka("4-5", 4, 5, BRAHMA), shloka("6-7", 6, 7, DISEASES + " " + SAGES),
               shloka("8-15", 8, 15, "completely different words about other topics entirely here")]
    tail = "diseases arose impediments austerity fasting unrelated filler text words"
    run = [verse("4-5", 4, 5, BRAHMA + "\nHere are two verses again-\n" + tail), verse("8-14", 8, 14, "x")]
    [(first, pieces, _)] = splitter.split_run("x", run, shlokas)
    assert first["text"] == BRAHMA
    assert pieces[0]["verse_number"] == "6-7"
    assert pieces[0]["text"] == "Here are two verses again-\n" + tail


def test_narrower_test_ignores_a_passage_covering_both():
    # CarakaOnline's 4-7 covers the verse and the skipped numbers: both land in one passage anyway.
    shlokas = [shloka("4-7", 4, 7, BRAHMA + " " + DISEASES), shloka("8-15", 8, 15, SAGES)]
    assert splitter.find_tail_cut([BRAHMA, DISEASES], (4, 5), (6, 7), shlokas) == []

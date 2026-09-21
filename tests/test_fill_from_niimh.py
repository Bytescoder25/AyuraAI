"""NIIMH gap filling: verse splitting and the neighbour check."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scrapers"))

import fill_from_niimh as niimh  # noqa: E402


def fake_niimh(monkeypatch, passages):
    """passages: list of (first_verse, last_verse, devanagari_text)."""
    monkeypatch.setattr(niimh, "adhikaranas",
                        lambda s, c: [(i + 1, a, b) for i, (a, b, _) in enumerate(passages)])
    monkeypatch.setattr(niimh, "passage", lambda s, c, value: passages[value - 1][2])


def test_verse_split_across_two_passages_is_joined(monkeypatch):
    # Kalpasthana 5: NIIMH's passage "9-10" runs into the start of verse 11.
    fake_niimh(monkeypatch, [
        (9, 10, "नवमः॥९॥ दशमः॥१०॥ सर्षपाणां मधूकानां"),
        (11, 11, "कृशरेणाथवा युक्तं॥११॥"),
    ])
    verses = niimh.verse_texts(7, 1, {11})
    assert verses[11] == "सर्षपाणां मधूकानां कृशरेणाथवा युक्तं॥११॥"
    assert verses[10] == "दशमः॥१०॥"


def test_closing_line_does_not_overwrite_a_verse(monkeypatch):
    fake_niimh(monkeypatch, [(1, 2, "अथातो॥१॥ इति ह स्माह॥२॥ इत्यग्निवेशकृते द्वितीयोऽध्यायः॥२॥")])
    assert niimh.verse_texts(1, 2, {2})[2] == "इति ह स्माह॥२॥"


def test_runs():
    assert niimh.runs({188, 189, 190, 203, 52}) == [(52, 52), (188, 190), (203, 203)]


def test_anchor_coverage():
    assert niimh.coverage("दारुणैः कृष्यमाणानां॥६०॥", "दारुणैः कृष्यमाणानां गदैः||६०||") >= niimh.ANCHOR_MATCH
    assert niimh.coverage("अन्यः श्लोकः सर्वथा॥६०॥", "दारुणैः कृष्यमाणानां गदैः||६०||") < niimh.ANCHOR_MATCH


def test_half_verse_neighbour_confirms_numbering():
    half = "दारुणैः कृष्यमाणानां गदैर्वैवस्वतक्षयम्"
    full_niimh = half + " छित्त्वा वैवस्वतान् पाशान् जीवितं यः प्रयच्छति॥६०॥"
    assert niimh.anchor_state(full_niimh, half + "|") == "partial"
    assert niimh.anchor_state(full_niimh, "धर्मार्थदाता सदृशस्तस्य नेहोपलभ्यते||६१||") == "mismatch"
    assert niimh.anchor_state(full_niimh, full_niimh) == "full"


def test_numbers_from_niimh_that_meet_an_existing_verse_become_parts():
    chapter = {"shlokas": [
        {"shloka_number": "23", "verse_start": 23, "verse_end": 23, "verse_part": None,
         "number_source": "niimh", "sanskrit": "…गण्डैरलसकं चितम्|"},
        {"shloka_number": "23", "verse_start": 23, "verse_end": 23, "verse_part": None,
         "sanskrit": "…दद्रुमण्डलमुद्गतम्||२३||"},
        {"shloka_number": "24", "verse_start": 24, "verse_end": 24, "verse_part": None, "sanskrit": "…"},
    ]}
    niimh._number_parts(chapter)
    assert [s["shloka_number"] for s in chapter["shlokas"]] == ["23-1", "23-2", "24"]

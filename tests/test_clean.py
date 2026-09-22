"""Phase 2 text normalisation."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "processing"))

import clean  # noqa: E402


def test_ascii_bars_become_dandas():
    assert clean.clean_sanskrit("व्याख्यास्यामः||१||\nहितम्|") == "व्याख्यास्यामः॥१॥\nहितम्।"


def test_prose_marker_with_single_bars():
    # Sutrasthana 26 closes prose segments "(१)|४३|".
    assert clean.clean_sanskrit("रसाः (१)|४३|") == "रसाः (१)।४३।"


def test_danda_text_is_unchanged():
    text = "सन्निपातज्वरस्योर्ध्वं त्रयोदशविधस्य हि।\nलक्षणं वै पृथक् पृथक्॥९०॥"
    assert clean.clean_sanskrit(text) == text


def test_transliteration_markers_normalised():
    assert clean.clean_transliteration("iti ha smāha bhagavānātrēyaḥ||2||") == "iti ha smāha bhagavānātrēyaḥ॥2॥"


def test_generated_transliteration_follows_the_site_scheme():
    assert clean.transliterate("अथातोऽभयामलकीयं रसायनपादं व्याख्यास्यामः॥१॥") == \
        "athātō'bhayāmalakīyaṁ rasāyanapādaṁ vyākhyāsyāmaḥ॥1॥"


def test_blank_lines_and_spacing_tidied():
    assert clean.clean_english("  Thus  said\n\n Lord Atreya. ") == "Thus said\nLord Atreya."


def test_is_devanagari():
    assert clean.is_devanagari("हितम्॥३॥")
    assert not clean.is_devanagari("Chikitsa (measures) हित")


def test_transliteration_is_usable_only_if_complete():
    sanskrit = "अथातो व्याख्यास्यामः॥१॥\nइति ह स्माह भगवानात्रेयः॥२॥"
    assert clean.transliteration_matches(sanskrit, "athātō vyākhyāsyāmaḥ॥1॥\niti ha smāha bhagavānātrēyaḥ॥2॥")
    assert not clean.transliteration_matches(sanskrit, "athātō vyākhyāsyāmaḥ॥1॥")  # a verse missing
    assert not clean.transliteration_matches(sanskrit, "yādyāmँllōbha॥1॥ iti॥2॥")  # Devanagari typed in
    assert not clean.transliteration_matches(sanskrit, "")

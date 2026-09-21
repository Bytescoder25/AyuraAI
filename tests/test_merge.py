"""Phase 2 merge: grouping entries into passages and the alignment check."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "processing"))

import merge  # noqa: E402


def entry(source, start, end=None, english="", sanskrit="", order=0, translit=""):
    return {"source": source, "order": order, "kind": None, "pada": None,
            "start": start, "end": end or start, "label": str(start),
            "english": english, "sanskrit": sanskrit, "transliteration": translit,
            "section": "", "page": None, "notes": []}


def spans(groups):
    return [(min(e["start"] for e in g), max(e["end"] for e in g)) for g in groups]


def test_overlapping_ranges_form_one_passage():
    # CarakaOnline "3-4" with WisdomLib "3" and "4" is one passage.
    groups = merge.group_overlapping([
        entry("carakaonline", 3, 4, order=1), entry("wisdomlib", 3, order=2),
        entry("wisdomlib", 4, order=3), entry("carakaonline", 5, order=2), entry("wisdomlib", 5, order=4),
    ])
    assert spans(groups) == [(3, 4), (5, 5)]


def test_chained_overlaps_join():
    groups = merge.group_overlapping([entry("carakaonline", 1, 3), entry("wisdomlib", 3, 5), entry("wisdomlib", 6)])
    assert spans(groups) == [(1, 5), (6, 6)]


def test_parts_of_one_verse_stay_together():
    groups = merge.group_overlapping([entry("wisdomlib", 12, order=i) for i in range(4)] + [entry("carakaonline", 12)])
    assert spans(groups) == [(12, 12)]


def test_passage_prefers_carakaonline_english_and_keeps_wisdomlib():
    passage = merge.build_passage("x_ch01", None, [
        entry("carakaonline", 1, 2, english="CO text", sanskrit="क॥१॥", translit="ka॥1॥"),
        entry("wisdomlib", 1, english="WL one", order=0), entry("wisdomlib", 2, english="WL two", order=1),
    ])
    assert passage["passage_id"] == "x_ch01_v001-002"
    assert passage["english"] == "CO text" and passage["english_source"] == "carakaonline"
    assert passage["english_alt"] == "WL one\n\nWL two"
    assert passage["sanskrit"] == "क॥१॥" and passage["sanskrit_source"] == "carakaonline"
    assert not passage["transliteration_generated"]


def test_wisdomlib_english_used_when_carakaonline_has_none():
    passage = merge.build_passage("x_ch01", None, [
        entry("wisdomlib", 16, english="WL"), entry("niimh", 16, sanskrit="ख॥१६॥")])
    assert passage["english"] == "WL" and passage["english_source"] == "wisdomlib"
    assert passage["english_alt"] is None
    assert passage["sanskrit_source"] == "niimh"
    assert passage["transliteration_generated"] and passage["transliteration"] == "kha॥16॥"


def test_niimh_only_fills_verses_carakaonline_lacks():
    passage = merge.build_passage("x_ch01", None, [
        entry("carakaonline", 5, 6, sanskrit="क॥५॥\nख॥६॥", english="CO"),
        entry("niimh", 6, sanskrit="ग॥६॥"), entry("niimh", 7, sanskrit="घ॥७॥"),
    ])
    assert passage["sanskrit"] == "क॥५॥\nख॥६॥\nघ॥७॥"
    assert passage["sanskrit_source"] == "carakaonline+niimh"


def test_quarter_goes_into_the_passage_id():
    assert merge.build_passage("chikitsasthana_ch01", 2, [entry("carakaonline", 15, english="x")])[
        "passage_id"] == "chikitsasthana_ch01_p2_v015-015"


def _passage(pid, english, alt, source="carakaonline"):
    return {"passage_id": pid, "english": english, "english_alt": alt, "english_source": source}


FEVER = "fever patients suffering thirst burning sensation headache vomiting fainting delirium giddiness"
CRAMPS = "cramps poultice applied contracted inunction medicated prepared blackgram rocksalt massage"


def test_boundary_shift_is_flagged_doubtful():
    passages = [
        _passage("a", FEVER, CRAMPS + " extra words present"),  # WisdomLib text belongs to "b"
        _passage("b", CRAMPS + " others", None),
    ]
    merge.check_alignment(passages)
    assert passages[0]["alignment"] == "doubtful"
    assert passages[0]["alignment_detail"]["wisdomlib_fits_better_with"] == "b"


def test_matching_translations_are_ok():
    passages = [_passage("a", FEVER, FEVER + " also"), _passage("b", CRAMPS, CRAMPS)]
    merge.check_alignment(passages)
    assert [p["alignment"] for p in passages] == ["ok", "ok"]


def test_neighbour_with_wisdomlib_english_is_not_evidence():
    # The neighbour's English *is* WisdomLib's: comparing would match it with itself.
    passages = [_passage("a", FEVER, CRAMPS + " words"), _passage("b", CRAMPS, None, source="wisdomlib")]
    merge.check_alignment(passages)
    assert passages[0]["alignment"] == "ok"


def test_short_passages_are_not_judged():
    passages = [_passage("a", "Thus said Lord Atreya.", "Thus declared the worshipful Atreya.")]
    merge.check_alignment(passages)
    assert passages[0]["alignment"] == "too_short_to_check"


def test_half_verse_moves_to_the_carakaonline_verse_it_matches():
    # WisdomLib "96½" (the half verse after 96) is CarakaOnline's 97.
    entries = [
        entry("carakaonline", 96, english=FEVER, order=0),
        entry("carakaonline", 97, english=CRAMPS, order=1),
        entry("wisdomlib", 96, english=FEVER + " again", order=0),
        entry("wisdomlib", 96, english=CRAMPS + " also", order=1),  # labelled 96½
    ]
    moves = merge.realign_wisdomlib(entries)
    assert [(m["moved_to"], m["similarity_new"] > m["similarity_own"]) for m in moves] == [("97", True)]
    assert (entries[3]["start"], entries[3]["end"]) == (97, 97)
    assert "edition difference" in entries[3]["notes"][0]["note"]
    assert spans(merge.group_overlapping(entries)) == [(96, 96), (97, 97)]


def test_verse_matching_its_own_passage_stays():
    entries = [entry("carakaonline", 1, english=FEVER), entry("carakaonline", 2, english=CRAMPS, order=1),
               entry("wisdomlib", 1, english=FEVER)]
    assert merge.realign_wisdomlib(entries) == []


def test_no_move_to_a_passage_far_from_the_verse_number():
    # A summary line (WisdomLib 17) resembling the closing verse 26 stays put,
    # even though CarakaOnline's 17-25 is followed directly by 26.
    entries = [entry("carakaonline", 17, 25, english=FEVER), entry("carakaonline", 26, english=CRAMPS, order=1),
               entry("wisdomlib", 17, english=CRAMPS)]
    assert merge.realign_wisdomlib(entries) == []


def test_similarity_is_fair_to_length():
    long_text = FEVER + " " + CRAMPS + " " + " ".join(f"word{i}xx" for i in range(40))
    assert merge.similarity(FEVER, long_text) < merge.similarity(FEVER, FEVER)

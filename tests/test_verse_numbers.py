"""WisdomLib verse-label normalisation — every case here occurs on the website."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scrapers"))

from charaka_scraper.verse_numbers import normalise_labels  # noqa: E402


def run(*labels, texts=None):
    verses = [
        {"verse_number": label, "text": (texts or {}).get(i, "verse text")}
        for i, label in enumerate(labels)
    ]
    normalise_labels(verses)
    return verses


def spans(verses):
    return [(v["verse_start"], v["verse_end"]) for v in verses]


def test_plain_ranges_and_halves():
    assert spans(run("1", "4-5", "8-14½")) == [(1, 1), (4, 5), (8, 14)]


def test_abbreviated_range():
    assert spans(run("134", "135-36", "137")) == [(134, 134), (135, 136), (137, 137)]


def test_sub_verse_parts_are_not_ranges():
    verses = run("3-1", "3-2", "3", "4")
    assert spans(verses) == [(3, 3), (3, 3), (3, 3), (4, 4)]
    # The bare "3" is the verse's last piece: part 3 (pass 4), not a repair.
    assert [v["verse_part"] for v in verses] == [1, 2, 3, None]
    assert verses[2]["source_label"] == "3" and "part_note" in verses[2]
    assert not any(v.get("label_note") for v in verses)


def test_two_digit_parts_with_shared_verse():
    verses = run("84-20", "84-21", "84-22")
    assert [v["verse_part"] for v in verses] == [20, 21, 22]


def test_lost_separator_recovered_from_neighbours():
    verses = run("172½", "1734731", "174-174½")
    assert verses[1]["verse_number"] == "173"
    assert verses[1]["source_label"] == "1734731"

    verses = run("105", "106408", "109")
    assert verses[1]["verse_number"] == "106-108"


def test_legitimate_jump_is_left_alone():
    # Sutrasthana 27: verses 8-308 are published as separate pages.
    verses = run("6-7", "309", "310")
    assert spans(verses)[1] == (309, 309)
    assert "label_note" not in verses[1]


def test_half_typed_as_one():
    verses = run("84", "85-851", "86-87")
    assert verses[1]["verse_number"] == "85"


def test_single_outlier_before_the_dip():
    verses = run("38", "39", "49", "41", "42")
    assert verses[2]["verse_number"] == "40"
    assert not any(v["verse_uncertain"] for v in verses)


def test_single_outlier_at_the_dip():
    verses = run("46", "47", "43", "49½", "50-51")
    assert verses[2]["verse_number"] == "48"


def test_outlier_between_parts_of_one_verse():
    verses = run("84-3", "84-4", "34-5", "84-6")
    assert verses[2]["verse_number"] == "84-5"


def test_closing_colophon_is_not_a_verse():
    verses = run(
        "139", "140", "1",
        texts={2: "Thus, in the Section on General Principles, the first chapter is completed."},
    )
    assert verses[2]["is_colophon"]
    assert not any(v["verse_uncertain"] for v in verses)


def test_ambiguous_dip_is_flagged_not_guessed():
    # Either 126-127 or 123-129 could be the typo; don't pick one.
    verses = run("120-122", "126-127", "123-129", "130")
    assert verses[2]["verse_uncertain"]
    assert verses[1]["verse_number"] == "126-127"


def test_end_of_a_whole_section_is_a_closing_line():
    verses = run("89", "90", texts={1: "In the treatise compiled by Agnivesha and revised by Caraka, "
                                       "at this point ends the whole of the Section on General Principles."})
    assert verses[1]["is_colophon"]


def test_verse_mentioning_agnivesha_is_not_a_closing_line():
    verses = run("52", "53", texts={1: "Whatever is found herein of the science of therapeutics, "
                                       "compiled by Agnivesha for the good of the world."})
    assert not verses[1]["is_colophon"]


def _labels_after(*labels):
    from charaka_scraper.verse_numbers import normalise_labels
    verses = [{"verse_number": label, "text": f"text {i}"} for i, label in enumerate(labels)]
    normalise_labels(verses)
    return [v["verse_number"] for v in verses]


def test_last_piece_printed_bare_gets_the_next_part():
    assert _labels_after("49", "50-1", "50", "51") == ["49", "50-1", "50-2", "51"]


def test_pieces_without_part_numbers_are_numbered():
    assert _labels_after("67", "68", "68", "69") == ["67", "68-1", "68-2", "69"]


def test_first_piece_printed_bare():
    assert _labels_after("8", "9", "9-2", "10") == ["8", "9-1", "9-2", "10"]


def test_part_numbers_equal_to_or_above_the_verse_are_parts():
    # "3-3" and "3-4" continue 3-1, 3-2: parts, not the ranges 3..3 and 3..4.
    assert _labels_after("2", "3-1", "3-2", "3-3", "3-4", "4") == ["2", "3-1", "3-2", "3-3", "3-4", "4"]


def test_repeated_part_number_is_renumbered():
    assert _labels_after("12", "13-4", "13-5", "13-5", "14") == ["12", "13-4", "13-5", "13-6", "14"]


def test_first_piece_out_of_line_takes_one_less_than_the_second():
    assert _labels_after("17", "18-11", "18-2", "18-3") == ["17", "18-1", "18-2", "18-3"]


def test_half_verses_are_not_parts():
    assert _labels_after("40", "41", "41½", "42") == ["40", "41", "41½", "42"]

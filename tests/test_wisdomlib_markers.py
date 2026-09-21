"""WisdomLib: the verse-marker forms the translation uses, read off whole chapter bodies."""

import sys
from pathlib import Path

from parsel import Selector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scrapers"))

from charaka_scraper.spiders.wisdomlib_spider import WisdomLibSpider  # noqa: E402


def verses(*paragraphs):
    html = '<div id="scontent">' + "".join(f"<p>{p}</p>" for p in paragraphs) + "</div>"
    content = Selector(text=html).css("#scontent")[0]
    return [(v["verse_number"], v["text"]) for v in WisdomLibSpider()._extract_verses(content)]


def test_bare_number_before_a_capital_is_the_next_verse():
    assert verses("22. The chyle is red.", "23 The nutrient fluid has no redness.") == [
        ("22", "The chyle is red."), ("23", "The nutrient fluid has no redness.")]


def test_bare_range_with_a_half():
    assert verses("103. Take ghee.", "104-105½ If the patient is suffering from splenic disorder.")[1][0] == "104-105½"


def test_semicolon_and_quarter_markers():
    assert [n for n, _ in verses("32. Enema is used.", "33; Enema is also indicated.",
                                 "34. Thus.", "35-35¼. Hence the patient")] == ["32", "33", "34", "35-35¼"]


def test_bare_quantity_stays_with_its_verse():
    # "16 tolas" is a quantity: lower case, and far from verse 46.
    assert verses("44-46. Prepare this ghee:", "16 tolas of pomegranate, 8 tolas of coriander") == [
        ("44-46", "Prepare this ghee:\n16 tolas of pomegranate, 8 tolas of coriander")]


def test_bare_number_far_from_the_sequence_stays():
    assert len(verses("5. Five kinds.", "40 Varieties are listed below.")) == 1


def test_part_number_after_the_verse_number():
    assert verses("6. Substrata.", "7.-(1) There are five modes.", "7.-(2) The fresh juice.") == [
        ("6", "Substrata."), ("7-1", "There are five modes."), ("7-2", "The fresh juice.")]


def test_letter_l_typed_for_part_one():
    assert verses("7. Then the prodrome.", "8-(l) Thereafter there is the onset of epilepsy.")[1] == (
        "8-1", "Thereafter there is the onset of epilepsy.")


def test_unnumbered_paragraph_still_continues_its_verse():
    assert verses("4-5. Daksa Prajapati obtained it.", "When diseases arose like impediments.") == [
        ("4-5", "Daksa Prajapati obtained it.\nWhen diseases arose like impediments.")]


def labels(*paragraphs):
    return [n for n, _ in verses(*paragraphs)]


def test_range_written_with_a_space():
    assert labels("53. Take ghee.", "54 56. Hereafter will be described") == ["53", "54-56"]
    assert labels("65-65½. Take oil.", "66 66½. The ghee prepared") == ["65-65½", "66-66½"]


def test_dash_as_punctuation():
    assert labels("66-69. Take milk.", "70-74- Take 128 tolas of milk") == ["66-69", "70-74"]
    assert labels("68. Take it.", "69- In impairment of the vision") == ["68", "69"]


def test_typing_slips_in_markers():
    assert labels("194-194½. Warm water.", "I95-195½.in the early stage of fever") == ["194-194½", "195-195½"]
    assert labels("11-13. The diseases.", "13-14J. Now listen to an enumeration") == ["11-13", "13-14½"]
    assert labels("89-90½. Gruel.", "91-91 ½. In a condition of perforation") == ["89-90½", "91-91½"]
    assert labels("21. Conception.", "2 2 What are the indications") == ["21", "22"]
    assert labels("195. Lightening.", "196497 Owing to the lightening therapy") == ["195", "196"]
    assert labels("34. Dose.", "35a If after taking the dose") == ["34", "35"]
    assert labels("25. Channels.", "26' In the vitiated condition") == ["25", "26"]


def test_number_before_a_bracketed_list():
    assert labels("123. The application.", "124-125 (1) White flowered lead-wort") == ["123", "124-125"]


def test_loose_forms_still_need_the_sequence():
    assert labels("5. Five kinds.", "54 56. Unrelated numbers") == ["5"]
    assert labels("5. Five kinds.", "4096 Tolas of water") == ["5"]


def test_verse_after_a_line_break_in_one_paragraph():
    assert verses("65. Bandage the wound.<br>\n66 66½. When they are replaced properly.") == [
        ("65", "Bandage the wound."), ("66-66½", "When they are replaced properly.")]


def test_numbered_list_lines_inside_a_paragraph_stay():
    assert labels("17. The twenty disorders of Kapha:-<br>\n1. Inappetence,<br>\n2. Torpor") == ["17"]


def test_sequence_after_a_garbled_half():
    # "65-651" is the website's garbled "65-65½": 66 is the next verse, not 652.
    assert labels("65-651. Bandage the wound.", "66 66½. When they are replaced") == ["65-651", "66-66½"]


def test_bracketed_part_with_full_stop():
    assert verses("67. Subjects.", "68 (1). These are the subjects that we instruct.")[1] == (
        "68-1", "These are the subjects that we instruct.")


def test_bracketed_list_without_full_stop_stays_text():
    assert verses("123. The application.", "124-125 (1) White flowered lead-wort; (2) guduch")[1] == (
        "124-125", "(1) White flowered lead-wort; (2) guduch")

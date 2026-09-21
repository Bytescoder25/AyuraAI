"""Pairing Sanskrit blocks with their English on carakasamhitaonline.com.

Each case is a layout found on the site; the HTML is trimmed to the structure.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scrapers"))

from parsel import Selector  # noqa: E402

from charaka_scraper.spiders.carakaonline_spider import CarakaOnlineSpider  # noqa: E402


def extract(body: str):
    html = (
        '<div class="mw-parser-output">'
        '<h2><span class="mw-headline">Sanskrit text, transliteration and English translation</span></h2>'
        f"{body}</div>"
    )
    return CarakaOnlineSpider()._extract_shlokas(Selector(text=html))


def block(*lines):
    sanskrit = "".join(f"<p>{line}</p>" for line in lines)
    return (f'<div class="mw-collapsible mw-collapsed">{sanskrit}'
            '<div class="mw-collapsible-content"><p>iast</p></div></div>')


def test_unnumbered_paragraphs_belong_to_the_next_marker():
    # Chikitsasthana 8, 117 / 118-122: the translation's first paragraphs carry
    # no number; only the last one does.
    shlokas = extract(
        block("एकः||११७||") + "<p>Fever is treated with ghee. [117]</p>"
        + block("द्वौ||११८||", "त्रयः||१२२||")
        + "<p>In excess expectoration give emesis.</p><p>Diet should be light. [118-122]</p>"
    )
    assert [s["shloka_number"] for s in shlokas] == ["117", "118-122"]
    assert "emesis" not in shlokas[0]["english"]
    assert "emesis" in shlokas[1]["english"] and "light" in shlokas[1]["english"]


def test_block_without_a_number_keeps_its_own_sanskrit():
    # Chikitsasthana 1, verse 5: "... सानुबाधनम्||" has no number.
    shlokas = extract(
        block("अभेषजं च द्विविधं बाधनं सानुबाधनम्||") + "<p>Abheshaja is of two types.[5]</p>"
        + block("स्वस्थस्योर्जस्करं||५||", "प्रायः||६||") + "<p>Rasayana and vrishya. [5-6]</p>"
    )
    assert shlokas[0]["sanskrit"].startswith("अभेषजं")
    assert "स्वस्थस्योर्जस्करं" not in shlokas[0]["sanskrit"]
    assert shlokas[1]["sanskrit"].startswith("स्वस्थस्योर्जस्करं")


def test_translation_in_a_list_is_kept():
    # Chikitsasthana 1, verse 4: the English is an <ol>.
    shlokas = extract(
        block("भेषजं द्विविधं||४||")
        + "<p>Therapeutics is of two categories:</p>"
        + "<ol><li>that which promotes strength,</li><li>that which alleviates disorders. [4]</li></ol>"
    )
    assert shlokas[0]["shloka_number"] == "4"
    assert "alleviates disorders" in shlokas[0]["english"]
    assert "two categories" in shlokas[0]["english"]


def test_heading_between_sanskrit_and_english():
    shlokas = extract(
        block("श्लोकः||२३||")
        + '<h4><span class="mw-headline">Who should go to Indra</span></h4>'
        + "<p>Who should go to the abode of Indra? [23]</p>"
    )
    assert len(shlokas) == 1
    assert shlokas[0]["sanskrit"] and shlokas[0]["english"]


def test_note_after_the_numbered_paragraph_stays_with_it():
    shlokas = extract(
        block("अथातो||१||") + "<p>Now we shall expound. [1]</p><p>Note: this is oral tradition.</p>"
        + block("द्वितीयः||२||") + "<p>Second verse. [2]</p>"
    )
    assert "oral tradition" in shlokas[0]["english"]
    assert "oral tradition" not in shlokas[1]["english"]


def test_one_block_split_across_parts_is_not_duplicated():
    shlokas = extract(
        block("उन्मादः||७||")
        + "<p>Features of vatika unmada. [7-1]</p><p>Features of paittika unmada. [7-2]</p>"
    )
    assert [s["verse_part"] for s in shlokas] == [1, 2]
    assert shlokas[0]["sanskrit"] and not shlokas[1]["sanskrit"]


def test_paragraphs_under_a_sub_heading_stay_with_their_verse():
    shlokas = extract(
        block("श्लोकः||१३||") + "<p>Jolting causes disorders. [13]</p>"
        + '<h4><span class="mw-headline">Walking</span></h4><p>Excess walking also causes them.</p>'
        + block("अपरः||१४||") + "<p>Next verse. [14]</p>"
    )
    assert [s["shloka_number"] for s in shlokas] == ["13", "14"]
    assert "Excess walking" in shlokas[0]["english"]


def test_unnumbered_passage_takes_the_next_number_and_is_flagged():
    # Vimanasthana 1: a prose passage split into blocks, only the last numbered.
    shlokas = extract(
        block("प्रकृतिः||२१||") + "<p>Prakriti is nature. [21]</p>"
        + block("करणम्") + "<p>Karana is processing.</p>"
        + block("संयोगः||२२||") + "<p>Samyoga is combination. [22]</p>"
    )
    middle = shlokas[1]
    assert middle["verse_start"] == 22 and middle["verse_inferred"]
    assert not shlokas[0]["verse_inferred"] and not shlokas[2]["verse_inferred"]


def test_unnumbered_passage_fills_a_gap():
    shlokas = extract(
        block("अ||४०||") + "<p>Forty. [40]</p>"
        + block("ब")
        + block("क||४३||") + "<p>Forty-three. [43]</p>"
    )
    assert (shlokas[1]["verse_start"], shlokas[1]["verse_end"]) == (41, 42)
    assert shlokas[1]["verse_inferred"]


def test_translation_as_bare_text_in_a_div():
    # Chikitsasthana 13, verses 5-7: no <p>, just text in a styled div.
    shlokas = extract(
        block("प्रश्नः||७||")
        + '<div style="text-align:justify;"> Sage Agnivesha addressing Punarvasu said. [5-7] </div>'
    )
    assert shlokas[0]["shloka_number"] == "5-7"
    assert "Agnivesha" in shlokas[0]["english"]


def test_several_blocks_then_one_translation():
    # Sharirasthana 1: Sanskrit 18, Sanskrit 19, then English "[18-19]".
    shlokas = extract(
        block("प्रथमः||१८||") + block("द्वितीयः||१९||") + "<p>Both verses explained. [18-19]</p>"
    )
    assert len(shlokas) == 1
    assert "प्रथमः" in shlokas[0]["sanskrit"] and "द्वितीयः" in shlokas[0]["sanskrit"]


def test_many_blocks_then_one_translation_keeps_order():
    # Sharirasthana 1: blocks 3, 4, 5 each alone, then one "[3-15]".
    shlokas = extract(
        block("त्रयः||३||") + block("चत्वारः||४||") + block("पञ्च||५||")
        + "<p>Questions of Agnivesha. [3-15]</p>"
    )
    assert len(shlokas) == 1
    sanskrit = shlokas[0]["sanskrit"]
    assert sanskrit.index("त्रयः") < sanskrit.index("चत्वारः") < sanskrit.index("पञ्च")


def test_block_just_before_a_translation_joins_it():
    # Sharirasthana 2: blocks 24, 25, then one translation marked "[25-26]".
    shlokas = extract(
        block("स्त्रियमेव सूते||२४||") + block("पुत्रं||२५||")
        + "<p>Signs of a female foetus; then of a male. [25-26]</p>"
    )
    assert len(shlokas) == 1
    assert (shlokas[0]["verse_start"], shlokas[0]["verse_end"]) == (24, 26)
    assert "स्त्रियमेव" in shlokas[0]["sanskrit"]


def test_summary_verse_joins_the_translated_closing_line():
    # Chikitsasthana 17: summary 151, closing line numbered 17 (the chapter),
    # then one translation of both.
    shlokas = extract(
        block("सारः||१५१||")
        + block("इत्यग्निवेशकृते तन्त्रे सप्तदशोऽध्यायः ||१७||")
        + "<p>In this chapter hikka and shwasa are explained. Thus concludes the chapter.</p>"
    )
    assert len(shlokas) == 1
    assert (shlokas[0]["verse_start"], shlokas[0]["verse_end"]) == (151, 151)
    assert "सारः" in shlokas[0]["sanskrit"] and shlokas[0]["english"]


def test_sanskrit_paragraph_outside_a_block_is_sanskrit():
    # Sutrasthana 27, last section: shlokas printed as plain paragraphs.
    shlokas = extract(
        "<p>कषायानुरसं स्वादु सूक्ष्ममुष्णं व्यवायि च॥२८६॥</p>"
        "<p>Sesame oil is astringent and sweet. [286]</p>"
    )
    assert shlokas[0]["sanskrit"].startswith("कषायानुरसं")
    assert shlokas[0]["english"] == "Sesame oil is astringent and sweet."


def test_prose_segments_are_parts_of_the_closing_verse():
    # Sutrasthana 19: prose segments "(१);" ... closed by "||४||".
    shlokas = extract(
        block("अष्टावुदराणि (१);") + "<p>Eight udara.</p>"
        + block("सप्त कुष्ठानि (२);") + "<p>Seven kushtha.</p>"
        + block("विंशतिः क्रिमयः||४||") + "<p>Twenty krimi.</p>"
        + block("सर्व एव निजा||५||") + "<p>Endogenous diseases. [5]</p>"
    )
    assert [(s["verse_start"], s["verse_part"]) for s in shlokas] == [(4, 1), (4, 2), (4, 3), (5, None)]


def test_prose_segments_with_single_bar_verse():
    # Sutrasthana 26: "(१)|४३|", "(२)|४३|", then "||४३||".
    shlokas = extract(
        block("मधुरो रसः (१)|४३|") + "<p>Madhura rasa.</p>"
        + block("अम्लो रसः (२)|४३|") + "<p>Amla rasa.</p>"
        + block("कषायो रसः||४३||") + "<p>Kashaya rasa.</p>"
    )
    assert [(s["verse_start"], s["verse_part"]) for s in shlokas] == [(43, 1), (43, 2), (43, 3)]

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


def heading(text):
    return f'<h3><span class="mw-headline">{text}</span></h3>'


def test_quarters_are_recorded_from_their_headings():
    # Chikitsasthana 1: four quarters, each restarting at verse 1, each ending
    # with a closing line numbered with the quarter.
    shlokas = extract(
        heading("Part- I: Abhayamalakiya Rasayana Pada")
        + block("अथातोऽभयामलकीयं||१||", "इति ह स्माह||२||") + "<p>Now we shall expound. [1-2]</p>"
        + heading("Summary") + block("इत्यभयामलकीयः पादः||१||") + "<p>Thus ends the first quarter.</p>"
        + heading("Part II- Pranakamiyam Rasayana pada")
        + block("अथातः प्राणकामीयं||१||", "इति ह स्माह||२||") + "<p>Now the second quarter. [1-2]</p>"
    )
    assert [(s["shloka_number"], s.get("pada")) for s in shlokas] == [("1-2", 1), ("1", 1), ("1-2", 2)]


def test_words_ending_in_pada_are_not_quarters():
    shlokas = extract(
        heading("Shlipada (elephantiasis) and its management")
        + block("श्लीपदम्||१||") + "<p>Elephantiasis. [1]</p>"
    )
    assert "pada" not in shlokas[0]


def test_untranslated_block_does_not_join_across_quarters():
    shlokas = extract(
        heading("I- Samyogasharamuliya Vajikarana pada")
        + block("अन्तिमः||५२||")
        + heading("II-Asikta Ksheerika Vajikarana pada")
        + block("आरम्भः||१||") + "<p>Beginning of the second quarter. [1-52]</p>"
    )
    assert [s.get("pada") for s in shlokas] == [1, 2]


def test_closing_line_is_marked_but_similar_verse_is_not():
    shlokas = extract(
        block("इत्यग्निवेशवचः श्रुत्वा गुरुराह||५||") + "<p>Having heard Agnivesha, the teacher said. [5]</p>"
        + block("इत्यग्निवेशकृते तन्त्रे करप्रचितीयो नाम रसायनपादस्तृतीयः||३||")
        + "<p>Thus ends the third quarter.</p>"
    )
    assert [s["is_colophon"] for s in shlokas] == [False, True]


def test_one_verse_split_over_two_blocks_becomes_two_parts():
    # Chikitsasthana 5, verse 48: "…|४८|" then "…||४८||", each marked "[48]".
    shlokas = extract(
        block("शुद्धस्य तिक्तं सक्षौद्रं|४८|") + "<p>Ghee is beneficial. [48]</p>"
        + block("शीतलैर्गुरुभिः स्निग्धैर्||४८||") + "<p>Kapha gulma. [48]</p>"
    )
    assert [(s["verse_start"], s["verse_part"]) for s in shlokas] == [(48, 1), (48, 2)]


def test_first_half_block_that_also_holds_the_previous_verse_is_widened():
    # The same split, when the first block also carries all of verse 47: it
    # holds 47 and half of 48, so it is 47-48, and the second half stays 48.
    shlokas = extract(
        block("अत ऊर्ध्वं हितं पानं||४७||", "शुद्धस्य तिक्तं सक्षौद्रं|४८|") + "<p>Ghee is beneficial. [48]</p>"
        + block("शीतलैर्गुरुभिः स्निग्धैर्||४८||") + "<p>Kapha gulma. [48]</p>"
    )
    assert [(s["verse_start"], s["verse_end"]) for s in shlokas] == [(47, 48), (48, 48)]


def test_translation_continued_without_sanskrit_is_joined():
    shlokas = extract(
        block("श्लोकः||३९||") + "<p>First half of the explanation. [39]</p>"
        + heading("Details") + "<p>Rest of the explanation. [39]</p>"
    )
    assert len(shlokas) == 1
    assert "First half" in shlokas[0]["english"] and "Rest" in shlokas[0]["english"]


def test_section_closing_line_is_marked():
    # Sutrasthana 27: "thus the third group, meats" numbered with the group.
    shlokas = extract(
        block("इति भौतिकधात्वन्नपक्तॄणां कर्म भाषितम्||३८||") + "<p>Thus ends the description. [38]</p>"
        + block("इतिमांसवर्गस्तृतीयः॥३॥") + "<p>This concludes the third category.</p>"
    )
    assert [s["is_colophon"] for s in shlokas] == [False, True]


def test_split_verse_with_guessed_entries_between():
    # Nidanasthana 1, verse 12: "…|१२|", unnumbered explanations, "…||१२||".
    shlokas = extract(
        block("सङ्ख्याप्राधान्य|१२|") + "<p>Samprapti is classified. [12]</p>"
        + block("सङ्ख्या") + "<p>Sankhya type of classification.</p>"
        + block("बलकाल||१२||") + "<p>Time of aggravation. [12]</p>"
    )
    real = [s for s in shlokas if not s["verse_inferred"]]
    assert [(s["verse_start"], s["verse_part"]) for s in real] == [(12, 1), (12, 2)]


def test_iti_fused_with_next_word_still_closes_a_section():
    shlokas = extract(block("इत्याहारयोगिवर्गोद्वादशः॥१२॥") + "<p>Thus ends the twelfth section.</p>")
    assert shlokas[0]["is_colophon"]


def test_note_without_sanskrit_is_marked():
    shlokas = extract(
        block("पेयाः कषायैः||६||") + "<p>Pills of tender leaves. [6]</p>"
        + block("अपरः||७||") + "<p>Another preparation. [7]</p>"
        + "<p>Note: Collection of fruits in spring. [6]</p>"
    )
    notes = [s for s in shlokas if s["is_note"]]
    assert len(notes) == 1 and notes[0]["verse_start"] == 6


def test_decimal_markers_are_parts_of_a_verse():
    # Nidanasthana 1: "[12.1]" ... "[12.2]".
    shlokas = extract(
        block("सङ्ख्या तावद्यथा|१२|") + "<p>Sankhya type of classification. [12.1].</p>"
        + block("प्राधान्यं पुनर्दोषाणां|१२|") + "<p>Pradhanya indicates dominance. [12.2]</p>"
    )
    assert [(s["verse_start"], s["verse_part"]) for s in shlokas] == [(12, 1), (12, 2)]
    assert not any(s["verse_inferred"] for s in shlokas)


def test_footnote_nested_in_the_verse_marker():
    # Indriyasthana 1: "... section). [7[2]]" is verse 7 carrying footnote 2.
    shlokas = extract(block("लक्ष्यनिमित्ता|७|") + "<p>Based on etiological factors. [7[2]]</p>")
    assert shlokas[0]["verse_start"] == 7 and not shlokas[0]["verse_inferred"]
    assert shlokas[0]["english"] == "Based on etiological factors."


def test_range_covers_verse_numbers_printed_in_the_sanskrit():
    # Chikitsasthana 5: English "[117]", Sanskrit carries 115, 116, 117.
    shlokas = extract(
        block("रोहिणीकटुका||११५||", "द्वे पले च मसूराणां||११६||", "पिबेत् सम्मूर्च्छितं||११७||")
        + "<p>Take one tola each of kurroa... [117]</p>"
    )
    assert (shlokas[0]["verse_start"], shlokas[0]["verse_end"]) == (115, 117)
    assert shlokas[0]["english_marked"] == "117"


def test_translated_closing_line_without_sanskrit_is_a_colophon():
    shlokas = extract(
        block("अन्तिमः||६१||") + "<p>Recapitulation. [59-61]</p>"
        + "<p>Thus, ends the sixth chapter dealing with the treatment of prameha. [6]</p>"
    )
    assert shlokas[-1]["is_colophon"] and not shlokas[-1]["sanskrit"]


def test_sanskrit_run_decides_range_both_ways():
    # Chikitsasthana 14: "[95-96]" prints only ||९५||; "[102]" prints 96 ... 102.
    shlokas = extract(
        block("रक्तशालिर्महाशालिः||९५||") + "<p>Rakta shali and other rice. [95-96]</p>"
        + block("येऽत्यर्थं||९६||", "सस्नेहैः||९७||", "गुडं||९८||", "यवानीं||९९||",
                "दुःस्पर्शकेन||१००||", "प्राग्भक्तं||१०१||", "मदिरां||१०२||")
        + "<p>Now, recipes for hard stools. [102]</p>"
    )
    assert [(s["verse_start"], s["verse_end"]) for s in shlokas] == [(95, 95), (96, 102)]
    assert [s["english_marked"] for s in shlokas] == ["95-96", "102"]


def test_does_not_narrow_away_a_verse_closed_by_a_plain_bar():
    # "अथातो ... व्याख्यास्यामः|" is verse 1 even though only ||२|| is printed.
    shlokas = extract(block("अथातो दीर्घञ्जीवितीयं व्याख्यास्यामः|", "इति ह स्माह भगवानात्रेयः||२||")
                      + "<p>Now we shall expound. Thus said Atreya. [1-2]</p>")
    assert (shlokas[0]["verse_start"], shlokas[0]["verse_end"]) == (1, 2)


def test_section_end_without_verse_number_is_a_closing_line():
    # Chikitsasthana 7: "इति सप्तमहाकुष्ठानि" labelled with the group's range.
    shlokas = extract(
        block("काकणं नैव सिध्यति||२०||") + "<p>Kakanaka kushtha. [20]</p>"
        + block("इति सप्तमहाकुष्ठानि") + "<p>This ends the explanation of seven mahakushtha. [14-20]</p>"
    )
    assert [s["is_colophon"] for s in shlokas] == [False, True]


def test_bracketed_addition_numbered_one_joins_the_verse_before():
    # Sutrasthana 7: a later addition after verse 33, numbered (1) on its own.
    shlokas = extract(
        block("ज्वरश्छर्दिश्च जायते||३३||") + "<p>Exhaustion from over-exercise. [33]</p>"
        + block("(श्रमः क्लमः इति व्यायामलक्षणम्||१||)") + "<p>Perspiration and fatigue. [1]</p>"
    )
    assert [s["shloka_number"] for s in shlokas] == ["33"]
    assert "व्यायामलक्षणम्" in shlokas[0]["sanskrit"] and "Perspiration" in shlokas[0]["english"]


def test_range_starting_before_the_previous_verse_is_cut():
    # Sutrasthana 4: "[1-9]" after verse 8, its Sanskrit closing with ||९||.
    shlokas = extract(
        block("पञ्च कषायशतानि भवन्ति||८||") + "<p>Group I. [8]</p>"
        + block("दीपनीयानि भवन्ति (६), इति षट्कः कषायवर्गः||९||") + "<p>Subgroups. [1-9]</p>"
    )
    assert [s["shloka_number"] for s in shlokas] == ["8", "9"]


def test_prose_segments_ending_in_a_lone_bar():
    # Siddhisthana 12: "(१)|१९|", "(२)|", then the block closing ||१९||.
    shlokas = extract(
        block("रसायनमुत्तमं विद्यात्(१)|१९|") + "<p>Oleating enemas. [1]</p>"
        + block("व्यापन्नयोनीनांचपथ्यतमः(२)|") + "<p>Bala oil. [2]</p>"
        + block("(३) इत्येते स्नेहबस्तयः||१९||") + "<p>These enemas. [19]</p>"
    )
    assert [s["shloka_number"] for s in shlokas] == ["19-1", "19-2", "19-3"]


def test_bracketed_addition_with_a_guessed_number_joins_the_verse_before():
    # Sutrasthana 7: the English has no marker at its end, so the entry's number
    # is guessed (34); the "||१||)" inside the brackets shows it is the addition.
    shlokas = extract(
        block("ज्वरश्छर्दिश्च जायते||३३||") + "<p>Exhaustion from over-exercise. [33]</p>"
        + block("(श्रमः इति व्यायामलक्षणम्||१||)") + "<p>Perspiration.(1) (Note: added later.)</p>"
        + block("नोचितानपि सेवेत बुद्धिमानतिमात्रया||३४||") + "<p>Exercise and laughing. [34]</p>"
    )
    assert [s["shloka_number"] for s in shlokas] == ["33", "34"]
    assert "व्यायामलक्षणम्" in shlokas[0]["sanskrit"]


def test_one_line_section_closing_with_its_number():
    # Sutrasthana 27: "इतीक्षुवर्गोदशमः॥१०॥" closes the tenth section.
    shlokas = extract(
        block("योगवाहिपरंमधु।\nइतीक्षुविकृतिप्रायोवर्गोऽयंदशमोमतः॥२४९॥") + "<p>Honey. [249]</p>"
        + block("इतीक्षुवर्गोदशमः॥१०॥") + "<p>Thus ends this tenth section dealing with sugar-cane. [10]</p>"
    )
    assert [s["is_colophon"] for s in shlokas] == [False, True]


def test_verse_with_a_bracketed_addition_at_its_end_stays():
    # Sutrasthana 17: verse 75 and a bracketed addition share one block.
    shlokas = extract(
        block("शरीरे सङ्ख्यातं तन्नाशान्ना विनश्यति||७४||") + "<p>The clear substance. [74]</p>"
        + block("प्रथमं जायते ह्योजः|\n(भ्रमरैः फलपुष्पेभ्यो गुणैः सम्भ्रियते नृणाम्||१||)") + "<p>Ojas is the first. [75]</p>"
        + "<p>(As honey is collected by bees from flowers.) [1]</p>"
    )
    assert [s["shloka_number"] for s in shlokas] == ["74", "75"]
    assert "Ojas" in shlokas[1]["english"] and "As honey" in shlokas[1]["english"]


def test_verses_under_a_section_with_another_title_are_read():
    # Nidanasthana 1 prints verses 15-44 under "Knowledge of Jwara (fever)",
    # after the Tattva/Vidhi-free verse section; Introduction text is not a verse.
    html = (
        '<div class="mw-parser-output">'
        '<h2><span class="mw-headline">Introduction</span></h2><p>The chapter on fever.</p>'
        '<h2><span class="mw-headline">Sanskrit text, transliteration and English translation</span></h2>'
        + block("अथातो ज्वरनिदानं व्याख्यास्यामः||१||") + "<p>Now the diagnosis of fever. [1]</p>"
        + '<h2><span class="mw-headline">Knowledge of Jwara (fever)</span></h2><h4>Types</h4>'
        + block("अथ खल्वष्टाभ्यः कारणेभ्यो ज्वरः सञ्जायते||१६||") + "<p>Fever arises from eight causes. [16]</p>"
        + '<h2><span class="mw-headline">Tattva Vimarsha</span></h2><ul><li>Jwara is first. [16]</li></ul>'
        + "</div>"
    )
    shlokas = CarakaOnlineSpider()._extract_shlokas(Selector(text=html))
    assert [(s["shloka_number"], s["english"]) for s in shlokas] == [
        ("1", "Now the diagnosis of fever."), ("16", "Fever arises from eight causes.")]


def test_block_printing_many_verses_before_its_label_is_widened():
    # Chikitsasthana 26: "[155]" labels a block printing 149-154, then 155, then a closing phrase.
    lines = [f"श्लोकः||{d}||" for d in ("१४९", "१५०", "१५१", "१५२", "१५३", "१५४")] + ["अन्त्यः", "इतिपीनसनासारोगचिकित्सा|"]
    shlokas = extract(block("पूर्वः||१४८||") + "<p>Before. [148]</p>" + block(*lines) + "<p>Kaphaja pinasa. [155]</p>")
    assert [s["shloka_number"] for s in shlokas] == ["148", "149-155"]


def test_long_widening_never_takes_verses_printed_in_another_block():
    # Widening by more than five verses needs numbers no other block prints.
    digits = "०१२३४५६७८९"
    dev = lambda n: "".join(digits[int(c)] for c in str(n))  # noqa: E731
    shlokas = extract(
        block(*[f"अ||{dev(n)}||" for n in range(140, 146)]) + "<p>First. [140-145]</p>"
        + block(*[f"इ||{dev(n)}||" for n in range(140, 152)], "ऊ|") + "<p>Second. [152]</p>"
    )
    assert shlokas[1]["verse_start"] == 152


def test_ascii_transliteration_mixed_into_a_line_is_dropped():
    from charaka_scraper.spiders.carakaonline_spider import _without_ascii_copy
    assert _without_ascii_copy("iti kaṇṭakārīghr̥tam| kaNTakArIguDUcIbhyAM pRuthak triMshatpalAdrase|") == \
        "iti kaṇṭakārīghr̥tam|"
    assert _without_ascii_copy("shRuNu ja~ggamasyAtaH |") == ""
    # Genuine IAST with the site's odd capital stays.
    assert _without_ascii_copy("prāṇāgnyapānān sandūṣya janayantyUdaraṁ nr̥ṇām||20||") == \
        "prāṇāgnyapānān sandūṣya janayantyUdaraṁ nr̥ṇām||20||"


def test_bracketed_verse_opening_a_clean_block_widens_it():
    # Sutrasthana 27: "(... ॥२७७॥)" opens the block of 278.
    shlokas = extract(block("(नानाद्रव्यैः समायुक्तः।", "विमर्दको गुरुर्हृद्यो॥२७७॥)", "रसाला बृंहणी वृष्या॥२७८॥")
                      + "<p>Rasala is nourishing. [278]</p>")
    assert shlokas[0]["shloka_number"] == "277-278"


def test_transliteration_given_only_in_ascii_is_left_empty():
    html = ('<div class="mw-parser-output"><h2><span class="mw-headline">Sanskrit text</span></h2>'
            '<div class="mw-collapsible mw-collapsed"><p>ततश्चिन्त्यते भेषजम् ||४||</p>'
            '<div class="mw-collapsible-content"><p>tatashcintyate bheShajam ||4||</p><p>tatrashlokau-</p></div></div>'
            '<p>Then medicine is considered. [4]</p></div>')
    [shloka] = CarakaOnlineSpider()._extract_shlokas(Selector(text=html))
    assert shloka["transliteration"] == ""


def test_ascii_copy_with_stray_diacritics_is_dropped_whole():
    from charaka_scraper.spiders.carakaonline_spider import _looks_ascii
    assert _looks_ascii("athAto VātavyādhicikitśītāM vyAkhyAsyAmaH ||1||")
    assert _looks_ascii("iti ha smAha bhagavAnAtreyaH ||2||")
    assert not _looks_ascii("prāṇāgnyapānān sandūṣya janayantyUdaraṁ nr̥ṇām||20||")


def test_old_font_transliteration_is_not_iast():
    from charaka_scraper.spiders.carakaonline_spider import _looks_ascii
    assert _looks_ascii("yadÁ puruÒo durbalo hi san balavatÁ saha vigruhnÁti")
    assert not _looks_ascii("athātō dīrghañjīvitīyam adhyāyaṁ vyākhyāsyāmaḥ||1||")  # ñ is IAST

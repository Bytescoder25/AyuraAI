"""CarakaOnline commentary: sections kept and skipped, sub-topics, footnotes, verse links."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scrapers"))

from charaka_scraper.commentary import extract_commentary, section_kind  # noqa: E402

EDIT = '<span class="mw-editsection">[edit | edit source]</span>'


def h2(title):
    return f"<h2><span class=\"mw-headline\">{title}</span>{EDIT}</h2>"


def h3(title):
    return f"<h3><span class=\"mw-headline\">{title}</span>{EDIT}</h3>"


FOOTNOTE = '<sup id="cite_ref-8" class="reference"><a href="#cite_note-8">&#91;8&#93;</a></sup>'
PAGE = (
    h2("Introduction") + "<p>The chapter Snehadhyaya is the first chapter of Kalpana Chatushka.</p>"
    + h2("Sanskrit text, Transliteration and English Translation") + "<p>verses, scraped separately</p>"
    + h2("Tattva Vimarsha (Fundamental Principles)")
    + "<ul><li>Ghee pacifies vata and pitta. [9-13]</li><li>Oil pacifies vata. [verse 14]</li></ul>"
    + h2("Vidhi Vimarsha (Applied Inferences )")
    + h3("Sources of Sneha") + "<p>Sesame oil may help blood pressure." + FOOTNOTE + " [Ka.Sa.Sutra Sthana. 22/7]</p>"
    + h3("Dose of sneha") + "<p>The dose depends on digestion. [29-31]</p>"
    + "<table><tr><th>Dose</th><th>Time</th></tr><tr><td>High</td><td>24 h</td></tr></table>"
    + h2("References") + "<ol class=\"references\"><li>Khare, Indian Medicinal Plants</li></ol>"
    + h2("Researches on Apasmara") + "<p>Studies of Brahmi in epilepsy.</p>"
)
# The chapter's verses: plain filler text, except those the commentary talks about.
TOPICS = {14: "Sesame oil pacifies vata and gives strength", 3: "The four pillars of treatment: physician, drug, attendant and patient"}
VERSES = [{"start": n, "end": n, "english": TOPICS.get(n, f"Filler verse number {n} about unrelated matters")}
          for n in range(1, 100)]


def test_sections_kept_and_skipped():
    kinds = [(s["section"], s["heading"]) for s in extract_commentary(PAGE, VERSES)]
    assert kinds == [
        ("introduction", "Introduction"),
        ("tattva_vimarsha", "Tattva Vimarsha (Fundamental Principles)"),
        ("vidhi_vimarsha", "Vidhi Vimarsha (Applied Inferences) › Sources of Sneha"),
        ("vidhi_vimarsha", "Vidhi Vimarsha (Applied Inferences) › Dose of sneha"),
        ("research", "Researches on Apasmara"),
    ]


def test_footnotes_removed_other_texts_cited_not_linked():
    sources = extract_commentary(PAGE, VERSES)[2]
    assert "[8]" not in sources["text"] and "8" not in sources["text"].replace("22/7", "")
    assert "[Ka.Sa.Sutra Sthana. 22/7]" in sources["text"]
    assert sources["verse_refs"] == []


def test_lists_tables_and_verse_links():
    sections = extract_commentary(PAGE, VERSES)
    tattva, dose = sections[1], sections[3]
    assert tattva["text"] == "- Ghee pacifies vata and pitta. [9-13]\n- Oil pacifies vata. [verse 14]"
    assert tattva["verse_refs"] == [{"start": 9, "end": 13}, {"start": 14, "end": 14}]
    assert "Dose | Time\nHigh | 24 h" in dose["text"]
    assert dose["verse_refs"] == [{"start": 29, "end": 31}]


def test_reference_to_a_verse_the_chapter_lacks_is_not_linked():
    sections = extract_commentary(PAGE, VERSES[:19])
    assert sections[3]["verse_refs"] == []  # [29-31] beyond a 19-verse chapter


def test_raw_wiki_ref_left_by_the_site_is_removed():
    page = h2("Vidhi Vimarsha") + "<p>Complications are high.&lt; ref name= chakra&gt; Chakrapani, p.687&lt;/ref&gt;</p>"
    assert extract_commentary(page, VERSES)[0]["text"] == "Complications are high."


def test_section_kinds_match_loosely():
    assert section_kind("Tattva Vimarsha(Fundamental Principles)") == "tattva_vimarsha"
    assert section_kind("Vidhi vimarsha (Applied Inferences)") == "vidhi_vimarsha"
    assert section_kind("Further reading") is None and section_kind("Related Chapters") is None
    assert section_kind("Knowledge of Jwara (fever)") == "research"


def test_full_charaka_citations_are_read():
    from charaka_scraper.commentary import charaka_refs
    text = ("Dosha: vata [Cha.Sa. Chikitsa Sthana 18/6-8]; see Cha. Sa. Sutra Sthana 7/ 6, "
            "Cha.Su. 4/9, Ca. Ci. 15/225-229 and Chikitsa Sthana 2/1/44. Not [Ka.Sa.Sutra Sthana. 22/7].")
    assert charaka_refs(text) == [
        {"sthana": "Chikitsasthana", "chapter": 18, "pada": None, "start": 6, "end": 8},
        {"sthana": "Sutrasthana", "chapter": 7, "pada": None, "start": 6, "end": 6},
        {"sthana": "Sutrasthana", "chapter": 4, "pada": None, "start": 9, "end": 9},
        {"sthana": "Chikitsasthana", "chapter": 15, "pada": None, "start": 225, "end": 229},
        {"sthana": "Chikitsasthana", "chapter": 2, "pada": 1, "start": 44, "end": 44},
    ]


def test_full_citation_of_the_same_chapter_is_a_verse_link():
    page = h2("Vidhi Vimarsha") + "<p>Pathogenesis of kasa [Cha.Sa. Chikitsa Sthana 18/6-8].</p>"
    [piece] = extract_commentary(page, VERSES, "Chikitsasthana", 18)
    assert piece["verse_refs"] == [{"start": 6, "end": 8}]
    [other] = extract_commentary(page, VERSES, "Sutrasthana", 13)
    assert other["verse_refs"] == [] and other["charaka_refs"][0]["chapter"] == 18


def test_other_books_are_not_charaka():
    from charaka_scraper.commentary import charaka_refs
    text = "Su.Sa. Sutra Sthana 15/3, A.H. Sutra Sthana 1/1, Bh.S. Siddhi Sthana 2/3, Cha.Sa. Sutra Sthana 1/1"
    assert charaka_refs(text) == [{"sthana": "Sutrasthana", "chapter": 1, "pada": None, "start": 1, "end": 1}]


def test_bibliography_number_typed_as_text_is_not_a_verse_link():
    page = h2("Vidhi Vimarsha") + (
        "<p>The cure rate of tuberculosis was 41.3% in a thirteen year study. [1]</p>"
        "<p>Physician, drug, attendant and patient are the four pillars of treatment. [3]</p>")
    [piece] = extract_commentary(page, VERSES)
    assert piece["verse_refs"] == [{"start": 3, "end": 3}]
    assert [d["start"] for d in piece["verse_refs_dropped"]] == [1]
    assert "[1]" in piece["text"]  # the text stays as written


def test_verse_section_nested_under_a_sub_heading_is_skipped():
    # Chikitsasthana 26 puts the verses under the Introduction as an <h3>.
    page = (h2("Introduction") + "<p>Overview of the chapter.</p>"
            + h3("Sanskrit Text, Transliteration and English Translation") + "<p>अथातः ॥१॥</p>"
            + "<h4>Importance of marma</h4><p>verse text</p>"
            + h2("Tattva Vimarsha") + "<ul><li>Marma are vital points.</li></ul>")
    assert [(s["heading"], s["text"]) for s in extract_commentary(page, VERSES)] == [
        ("Introduction", "Overview of the chapter."),
        ("Tattva Vimarsha (Fundamental Principles)", "- Marma are vital points."),
    ]


def test_verses_under_another_title_are_not_commentary():
    # Nidanasthana 1 prints verses 15-44 under "Knowledge of Jwara (fever)".
    block = '<div class="mw-collapsible mw-collapsed"><p>अथ खल्वष्टाभ्यः कारणेभ्यो ज्वरः ||१६||</p></div>'
    page = (h2("Knowledge of Jwara (fever)") + "<h4>Types</h4>" + block + "<p>Fever arises from eight causes. [16]</p>"
            + h2("Tattva Vimarsha") + "<ul><li>Jwara is the first of diseases.</li></ul>")
    assert [s["section"] for s in extract_commentary(page, VERSES)] == ["tattva_vimarsha"]


def test_table_caption_and_text_only_div_are_kept():
    page = (h2("Vidhi Vimarsha") + "<div>The medicated <a href='#'>ghrita</a> enhances intellect and memory.</div>"
            + "<table><caption>Table 1: Conditions denoting poor prognosis</caption><tr><td>Fever</td></tr></table>"
            + "<div><span><a href='#top'>Back to the Top</a></span></div>")
    [piece] = extract_commentary(page, VERSES)
    assert piece["text"] == ("The medicated ghrita enhances intellect and memory.\n"
                             "Table 1: Conditions denoting poor prognosis\nFever")


def test_figure_caption_is_kept():
    page = (h2("Vidhi Vimarsha") + "<p>Food quantity depends on digestion.</p>"
            + '<figure><a href="#"><img src="x.png"/></a><figcaption>Fig.1: Extrinsic factors influencing quantity of food</figcaption></figure>')
    assert extract_commentary(page, VERSES)[0]["text"] == \
        "Food quantity depends on digestion.\nFig.1: Extrinsic factors influencing quantity of food"

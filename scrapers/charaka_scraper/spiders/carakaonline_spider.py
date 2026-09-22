"""Scrape Sanskrit + transliteration + English from carakasamhitaonline.com.

The site is a MediaWiki, so we use its API rather than the rendered pages.
``Adhyaya(chapters)`` is the index of all 120 chapters, grouped by sthana.

Each chapter page carries a section titled "Sanskrit text, transliteration, and
English translation" laid out as repeating triples:

    <div class="mw-collapsible">            Devanagari shlokas, ending in ||6||
      <div class="mw-collapsible-content">  IAST transliteration, then a plain
                                            ASCII transliteration of the same
    <p>English translation ... [6-7]</p>    translation, tagged with its verses

Each Sanskrit block is paired with the translation that follows it (by position,
not by verse number: some blocks carry no number, and a translation's
unnumbered paragraphs precede its numbered one). See ``_extract_shlokas``.
"""

import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from urllib.parse import quote, urlencode

import scrapy
from parsel import Selector

from charaka_scraper.commentary import COMMENTARY_SOURCE, extract_commentary, is_verse_section
from charaka_scraper.constants import normalize_sthana, STHANA_NUMBER
from charaka_scraper.items import CarakaOnlineChapterItem
from charaka_scraper.textutils import clean_text, has_devanagari, strip_tags, word_count
from charaka_scraper.verse_numbers import parse_labels

API = "https://www.carakasamhitaonline.com/api.php"
PAGE_URL = "https://www.carakasamhitaonline.com/index.php?title="
INDEX_PAGE = "Adhyaya(chapters)"
# The heading is spelled inconsistently across chapters ("Sanskrit text,
# transliteration, and English translation" / "Sanskrit Text, Transliteration
# and English Translation"), so match it loosely.
VERSE_SECTION_RE = re.compile(r"^sanskrit\s+text", re.I)

H2_SPLIT_RE = re.compile(r"<h2[^>]*>(.*?)</h2>", re.S)
WIKILINK_RE = re.compile(r"\[\[([^\]|]+)(?:\|([^\]]*))?\]\]")
LI_RE = re.compile(r"<li>(.*?)</li>", re.S)

DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
# End-of-shloka marker: "||६||" or "|| 6 ||" or "||१२-१४||". Chapters are split
# between ASCII pipes and the Devanagari double danda "॥".
SHLOKA_MARKER_RE = re.compile(
    r"(?:\|\||॥)\s*([\d०-९]+(?:[-–][\d०-९]+)?)\s*(?:\|\||॥)\s*$"
)
# "[6-7]" / "[13]" / "(1-2)" / "||38||" at the end of an English paragraph —
# chapters differ in the style. Nidanasthana 1 numbers the parts of verse 12
# "[12.1]" ... "[12.4]" (read as 12-1 ... 12-4).
ENGLISH_MARKER_RE = re.compile(
    r"(?:[\[(]|\|\|)\s*(\d+(?:\.\d+)?(?:\s?\u00bd)?(?:\s*[-\u2013]\s*\d+(?:\s?\u00bd)?)?)"
    r"\s*(?:[\])]|\|\|)\s*\.?\s*$"
)
# A footnote link nested inside the verse marker: Indriyasthana 1 prints
# "... section). [7[2]]", i.e. verse 7 carrying footnote 2.
NESTED_FOOTNOTE_RE = re.compile(r"(\[\s*[\d.\u00bd\-\u2013\s]+?)\s*\[\d+\]\s*\]")
# Prose chapters (gadya) number their segments "(२);" instead — Sutrasthana 26
# adds the verse with single bars: "(१)|४३|", Siddhisthana 12 a lone bar: "(२)|".
SHLOKA_PAREN_MARKER_RE = re.compile(
    r"\(\s*([\d०-९]+(?:[-–][\d०-९]+)?)\s*\)\s*[;.,]?\s*(?:\|\s*[\d०-९]*\s*\|?)?\s*$"
)
# Chapter heading printed inside the first block: "सूत्रस्थानम् - १. दीर्घञ्जीवितीयोऽध्यायः"
SANSKRIT_HEADING_RE = re.compile(r"स्थानम्.*ध्यायः\s*$")
# The Sanskrit line that closes a chapter: "... हिक्काश्वासचिकित्सितं नाम सप्तदशोऽध्यायः".
CLOSING_LINE_RE = re.compile(r"ध्यायः")
# Chikitsasthana 1 and 2 are split into four quarters (pada), each restarting at
# verse 1, opened by a heading such as "Part- I: Abhayamalakiya Rasayana Pada"
# or "IV - Pumanjatabaladikam Vajikarana pada". The Roman numeral must lead and
# "pada" must be a word of its own ("Shlipada", "kakapada" are not quarters).
PADA_HEADING_RE = re.compile(r"^(?:part\s*[-:]?\s*)?(IV|I{1,3})\s*[-:\u2013]\s*\S.*\bpada\s*$", re.I)
ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4}
# A chapter's or quarter's closing line opens with the formula "इत्यग्निवेशकृते
# तन्त्रे..." ("thus, in the treatise composed by Agnivesha ..."). It is numbered
# with the chapter or quarter, not a verse. ("इत्यग्निवेशवचः श्रुत्वा", "having
# heard Agnivesha's words", is an ordinary verse.)
COLOPHON_RE = re.compile(r"^\s*(?:इत्यग्निवेशकृते|इति\s*अग्निवेशकृते)")
# A section inside a chapter closes the same way, numbered with its ordinal:
# "इतिमांसवर्गस्तृतीयः॥३॥" ("thus the third group, meats"), "इतीक्षुवर्गोदशमः॥१०॥"
# (iti fused as "इती"), "इति स्वस्थचतुष्को
# द्वितीयः||२||", "इत्याहारयोगिवर्गो द्वादशः॥१२॥" (iti fused with the next word).
# The ordinal word right before the number is what marks it; an
# ordinary verse that merely starts with "इति" ends otherwise.
SECTION_CLOSING_RE = re.compile(
    r"^\s*इ(?:ति|ती|त्य).*(?:प्रथमः|द्वितीयः|तृतीयः|चतुर्थः|पञ्चमः|षष्ठः|सप्तमः|ष्टमः|नवमः|दशमः|एकादशः|द्वादशः)"
    r"\s*(?:\|\||॥)\s*[\d०-९]+\s*(?:\|\||॥)\s*$"
)


def _printed_ranges(sanskrit: str) -> list[tuple[int, int]]:
    """Verse numbers printed as ||N|| at the end of Sanskrit lines, in order."""
    found = []
    for line in sanskrit.split("\n"):
        match = SHLOKA_MARKER_RE.search(line.strip())
        if match and (number := _to_int_range(match.group(1))):
            found.append(number)
    return found


def _clean_run(sanskrit: str) -> tuple[int, int] | None:
    """(first, last) if the Sanskrit is whole verses closed in order by ||N||."""
    lines = [line.strip() for line in sanskrit.split("\n") if line.strip()]
    if not lines or not SHLOKA_MARKER_RE.search(lines[-1]):
        return None  # text after the last closed verse
    runs = _printed_ranges(sanskrit)
    if any(later[0] != earlier[1] + 1 for earlier, later in zip(runs, runs[1:])):
        return None
    return runs[0][0], runs[-1][1]


ENGLISH_CLOSING_RE = re.compile(r"^\s*thus,?\s+ends\b.*\bchapter\b", re.I)
# The close of a section inside a chapter: "This ends the explanation of seven
# mahakushtha.", "Thus ends the treatment of udavarta".
ENGLISH_SECTION_END_RE = re.compile(r"^\s*(?:this|thus),?\s+ends\b", re.I)
# Its Sanskrit, when printed: one line opening with "iti" and carrying no verse
# number ("इति सप्तमहाकुष्ठानि", "इत्येकादश क्षुद्रकुष्ठानि").
SANSKRIT_SECTION_END_RE = re.compile(r"^\s*इ(?:ति|ती|त्य)[^\n|॥]*$")
# A later addition printed in brackets with its own number: "(... ||१||)".
BRACKETED_NUMBER_RE = re.compile(r"(?:\|\||॥)\s*([\d०-९]+)\s*(?:\|\||॥)\s*\)\s*$")


# The ASCII transliteration: no diacritics, capitals inside words for long
# vowels and retroflexes ("kaNTakArI", "pRuthak") and "~" for nasals ("pa~jca").
_ASCII_COPY_RE = re.compile(r"[a-z][A-Z]|~")


# Latin-1 letters IAST never uses (it uses ā ī ū ṛ ṣ ṇ … and ñ): the site shows
# some transliterations in an old font encoding as "yadÁ puruÒo durbalo".
_OLD_FONT_RE = re.compile("[\u00c0-\u00d0\u00d2-\u00f0\u00f2-\u00ff]")


def _looks_ascii(line: str) -> bool:
    """A line of the ASCII copy, even with a stray diacritic: "athAto Vātavyādhi...
    vyAkhyAsyAmaH". One capital inside a word is a typo in genuine IAST
    ("janayantyUdaraṁ"); the ASCII copy has several per line."""
    if _OLD_FONT_RE.search(line):
        return True  # text in an old font encoding, shown garbled: "yadÁ puruÒo"
    signals = len(_ASCII_COPY_RE.findall(line))
    return signals >= 3 or (signals >= 2 and signals > sum(1 for c in line if ord(c) > 127 and c.isalpha()))


def _mostly_ascii(line: str) -> bool:
    """More ASCII-copy capitals than diacritics: "Adito vA~alpadōṣaNAM kriyA bAhyA"
    goes, "puṣyanti tvāhārarasādRasarudhiramāṁsamēdōsthiMajjā" stays."""
    signals = len(_ASCII_COPY_RE.findall(line))
    return bool(_OLD_FONT_RE.search(line)) or (
        signals >= 2 and signals > sum(1 for c in line if ord(c) > 127 and c.isalpha()))


def _without_ascii_copy(line: str) -> str:
    """A transliteration line with its plain-ASCII parts (split at "|") removed."""
    def ascii_copy(part):
        letters = re.findall(r"[^\W\d_]", part)
        return bool(letters) and all(ord(c) < 128 for c in letters) and bool(_ASCII_COPY_RE.search(part))
    return " ".join(p for p in re.split(r"(?<=\|)\s+", line) if not ascii_copy(p)).strip()


def _is_closing_line(sanskrit: str) -> bool:
    text = sanskrit.strip()
    return bool(COLOPHON_RE.match(text) or ("\n" not in text and SECTION_CLOSING_RE.match(text)))
# Some chapters put several shlokas in one <p>, separated by <br>.
BR_RE = re.compile(r"<br\s*/?>", re.I)

# Walk headings, Sanskrit lines and translation elements in document order,
# wherever they sit: chapters differ in how deeply the body is wrapped, and one
# (Sutrasthana 11) wrongly nests several shloka blocks, with their English,
# inside another block. So a paragraph is classified by its script, not its
# position: Devanagari directly inside a shloka block is Sanskrit; anything else
# outside the transliteration area is translation. Some translations are bare
# text inside a styled <div>, so such divs count too.
COLLAPSIBLE = "contains(@class, 'mw-collapsible') and not(contains(@class, 'mw-collapsible-content'))"
CONTENT_XPATH = (
    ".//*[self::h1 or self::h2 or self::h3 or self::h4 or self::h5 or self::h6"
    " or ((self::p or self::table or self::ul or self::ol or self::dl"
    "      or (self::div and not(contains(@class, 'mw-collapsible')) and text()[normalize-space()]))"
    "     and not(ancestor::div[contains(@class, 'mw-collapsible-content')])"
    "     and not(ancestor::ul or ancestor::ol or ancestor::dl or ancestor::table))]"
)


def _is_sanskrit(text: str) -> bool:
    """More Devanagari than Latin letters: a line of the text, not of translation."""
    devanagari = sum(1 for c in text if "\u0900" <= c <= "\u097f")
    latin = sum(1 for c in text if c.isascii() and c.isalpha())
    return devanagari > latin


def _api_url(**params) -> str:
    params.setdefault("format", "json")
    params.setdefault("formatversion", "2")
    return f"{API}?{urlencode(params)}"


def _to_int_range(marker: str) -> tuple[int, int] | None:
    """'१२-१४' or '6' -> (12, 14) / (6, 6)."""
    marker = marker.translate(DEVANAGARI_DIGITS).replace("\u2013", "-")
    marker = marker.replace("\u00bd", "")  # half-verse, e.g. "6-7½"
    parts = [p.strip() for p in marker.split("-")]
    try:
        numbers = [int(p) for p in parts if p]
    except ValueError:
        return None
    if not numbers:
        return None
    return numbers[0], numbers[-1]


class CarakaOnlineSpider(scrapy.Spider):
    name = "carakaonline"
    output_dir = "carakaonline"
    allowed_domains = ["carakasamhitaonline.com"]

    async def start(self):
        yield self._index_request()

    def start_requests(self):  # Scrapy < 2.13
        yield self._index_request()

    def _index_request(self):
        return scrapy.Request(
            _api_url(action="parse", page=INDEX_PAGE, prop="wikitext"),
            callback=self.parse_index,
        )

    def parse_index(self, response):
        wikitext = json.loads(response.text)["parse"]["wikitext"]

        # The index is eight <h2> sthana headings, each followed by an ordered
        # list whose position gives the chapter number.
        pieces = H2_SPLIT_RE.split(wikitext)
        sthana = None
        for index, piece in enumerate(pieces):
            if index % 2 == 1:  # the heading itself
                sthana = normalize_sthana(piece)
                if sthana is None:
                    self.logger.warning("Unrecognised index heading: %s", piece[:80])
                continue
            if sthana is None:
                continue  # preamble before the first sthana

            for chapter_number, li in enumerate(LI_RE.findall(piece), start=1):
                link = WIKILINK_RE.search(li)
                if not link:
                    self.logger.warning("%s: list item without a wikilink: %s", sthana, li[:80])
                    continue
                page, label = link.group(1).strip(), (link.group(2) or "").strip()
                yield scrapy.Request(
                    _api_url(action="parse", page=page, prop="text", redirects="1"),
                    callback=self.parse_chapter,
                    cb_kwargs={
                        "sthana": sthana,
                        "chapter_number": chapter_number,
                        "wiki_page": page,
                        "label": label or page,
                    },
                )
            sthana = None  # a heading always precedes its own list

    def parse_chapter(self, response, sthana, chapter_number, wiki_page, label):
        payload = json.loads(response.text)
        if "error" in payload:
            self.logger.error("%s: API error %s", wiki_page, payload["error"].get("code"))
            return

        selector = Selector(text=payload["parse"]["text"])
        shlokas = self._extract_shlokas(selector)
        verse_entries = [
            {"start": s["verse_start"], "end": s["verse_end"], "english": s["english"]}
            for s in shlokas if s["verse_start"] is not None and not s["is_colophon"]
        ]
        commentary = extract_commentary(payload["parse"]["text"], verse_entries, sthana, chapter_number)

        # Labels read "English name (Sanskrit Name Adhyaya)".
        title_match = re.match(r"^(.*?)\s*\(([^)]*Adhyaya[^)]*)\)\s*$", label, re.I)
        english_title = title_match.group(1).strip() if title_match else label
        sanskrit_title = title_match.group(2).strip() if title_match else wiki_page

        yield CarakaOnlineChapterItem(
            source="carakasamhitaonline",
            sthana=sthana,
            sthana_number=STHANA_NUMBER[sthana],
            chapter_number=chapter_number,
            chapter_part="",
            chapter_title_sanskrit=sanskrit_title,
            chapter_title_english=english_title,
            wiki_page=wiki_page,
            url=PAGE_URL + quote(wiki_page.replace(" ", "_")),
            scraped_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            shlokas=shlokas,
            total_shlokas=len(shlokas),
            word_count=sum(word_count(s["english"]) for s in shlokas),
            commentary={
                "source": "carakasamhitaonline",
                "kind": "commentary",
                "commentary_source": COMMENTARY_SOURCE,
                "sections": commentary,
                "total_sections": len(commentary),
                "word_count": sum(s["word_count"] for s in commentary),
            },
        )

    # ------------------------------------------------------------------
    # Parsing of the verse section
    # ------------------------------------------------------------------

    def _extract_shlokas(self, selector):
        """Pair each Devanagari block with the English that follows it.

        The page is a run of units: a collapsible Sanskrit block, then its
        translation as one or more paragraphs, lists or tables, the last of
        which ends with the verse numbers ("[118-122]"). Pairing is by position,
        not by looking verse numbers up across the page: a block may carry no
        number at all ("... सानुबाधनम्||"), and a translation's unnumbered
        paragraphs come *before* its numbered one.
        """
        units = self._units(selector)

        entries = []
        for index, unit in enumerate(units):
            for entry in self._split_translation(unit):
                entry["_unit"] = index
                entries.append(entry)

        # "135-36" is 135-136 and "7-1" is verse 7, part 1. Only the label-reading
        # pass is used: these chapters legitimately restart their numbering.
        parse_labels(entries)
        self._infer_missing_numbers(entries)

        for index, unit in enumerate(units):
            self._attach_sanskrit(unit, [e for e in entries if e["_unit"] == index])

        self._cover_printed_verses(entries)
        entries = self._fold_untranslated_blocks(entries)
        self._number_prose_segments(entries)
        entries = self._join_split_verses(entries)
        entries = self._separate_section_endings(entries)
        entries = self._fold_bracketed_additions(entries)
        self._repair_backward_ranges(entries)

        shlokas = []
        for entry in entries:
            start, end, part = entry["verse_start"], entry["verse_end"], entry["verse_part"]
            label = "" if start is None else (str(start) if start == end else f"{start}-{end}")
            shlokas.append({
                "shloka_number": f"{label}-{part}" if part else label,
                "verse_start": start,
                "verse_end": end,
                "verse_part": part,
                "sanskrit": entry["sanskrit"],
                "transliteration": entry["transliteration"],
                "english": entry["english"],
                "section": entry["section"],
                "verse_inferred": entry.get("verse_inferred", False),
                **({"range_note": entry["range_note"], "english_marked": entry["english_marked"]}
                   if entry.get("range_note") else {}),
                # A closing line, known by its Sanskrit — or, where the site gives
                # no Sanskrit, by its English: "Thus, ends the sixth chapter ...".
                "is_colophon": _is_closing_line(entry["sanskrit"]) or entry.get("_section_end", False) or (
                    not entry["sanskrit"] and bool(ENGLISH_CLOSING_RE.match(entry["english"]))),
                # "Note: …" with no Sanskrit of its own: commentary about a
                # verse, filed under that verse's number (Kalpasthana 4, "[6]").
                "is_note": not entry["sanskrit"] and entry["english"].lower().startswith("note"),
                **({"pada": entry["pada"]} if entry.get("pada") else {}),
                **({"untranslated_on_site": True,
                    "english_note": "bracketed verses the site prints without a translation of their own"}
                   if entry.get("_untranslated") else {}),
            })
        return shlokas

    @staticmethod
    def _separate_section_endings(entries):
        """Mark the close of a section inside a chapter as a closing line.

        Chikitsasthana 7 closes its groups with "इति सप्तमहाकुष्ठानि" / "This ends
        the explanation of seven mahakushtha.", labelled with the group's range
        ("[14-20]"): not verses, so a closing line. Where such English is
        paired with verses the site prints in brackets, a later addition given
        no translation of its own (Chikitsasthana 26: "(... ||२८||" with "Thus
        ends the treatment of udavarta"), the English becomes a closing line of
        its own and the verses keep their Sanskrit. An ordinary verse may well
        translate as "Thus ends ..." ("इति ... भाषितम्||३८||") and is left alone.
        """
        result = []
        for entry in entries:
            ending = bool(ENGLISH_SECTION_END_RE.match(entry["english"] or ""))
            one_line_iti = "\n" not in entry["sanskrit"].strip() and entry["sanskrit"].lstrip().startswith(("इति", "इती", "इत्य"))
            if ending and (not entry["sanskrit"] or SANSKRIT_SECTION_END_RE.match(entry["sanskrit"])
                           or (one_line_iti and "section" in entry["english"].lower())):
                entry["_section_end"] = True
            elif ending and entry["sanskrit"].lstrip().startswith("(") and _printed_ranges(entry["sanskrit"]):
                closing = {**entry, "sanskrit": "", "transliteration": "", "_section_end": True}
                closing.pop("range_note", None)
                entry["english"] = ""
                entry["_untranslated"] = True
                result.append(entry)
                entry = closing
            result.append(entry)
        return result

    @staticmethod
    def _fold_bracketed_additions(entries):
        """Join a verse the site prints in brackets, numbered 1, to the verse before.

        Sutrasthana 7 and 17 print a later addition to the text after verse 33 /
        75 in brackets, numbered on its own: "(... इति व्यायामलक्षणम्||१||)",
        "Note: This verse seems to be added later". It is not verse 1.
        """
        result = []
        for entry in entries:
            previous = next((e for e in reversed(result) if not e.get("_section_end")), None)
            # The number printed inside the brackets restarts ("||१||)"); the
            # entry's own number may still be a guess from its neighbours.
            printed = BRACKETED_NUMBER_RE.search(entry["sanskrit"].strip())
            number = int(printed.group(1).translate(DEVANAGARI_DIGITS)) if printed else entry["verse_start"]
            # Only a block that is all addition: Sutrasthana 17 prints verse 75
            # and then the bracketed addition in one block, which stays verse 75.
            bracketed = (bool(printed) and entry["sanskrit"].lstrip().startswith("(")) or (
                not entry["sanskrit"] and entry["english"].lstrip().startswith("("))
            restarts = (
                previous is not None and number == 1 and entry.get("pada") == previous.get("pada")
                and (previous["verse_start"] or 0) > 1 and not _is_closing_line(entry["sanskrit"])
            )
            if restarts and bracketed:
                for field, joiner in (("sanskrit", "\n"), ("transliteration", "\n"), ("english", "\n\n")):
                    previous[field] = joiner.join(t for t in (previous[field], entry[field]) if t)
                continue
            result.append(entry)
        return result

    @staticmethod
    def _repair_backward_ranges(entries):
        """A range that starts before the verse printed just ahead of it.

        "1-9" after verse 8 (Sutrasthana 4) is verse 9: its Sanskrit closes with
        ||९||, and 1-8 are printed before. "35-38" after 36 (Chikitsasthana 26)
        prints no verse number: it covers 37-38. The start moves to the verse
        after the previous one. Where the Sanskrit prints numbers that are all
        earlier (Sutrasthana 27 prints 123-124 before 114), that is the site's
        own order and the numbers stay.
        """
        previous = None
        for entry in entries:
            if entry.get("_section_end") or entry["verse_start"] is None or _is_closing_line(entry["sanskrit"]):
                continue
            if previous is not None and entry.get("pada") == previous.get("pada") \
                    and entry["verse_start"] < previous["verse_start"]:
                printed = _printed_ranges(entry["sanskrit"])
                end = printed[-1][1] if printed else entry["verse_end"]
                if end > previous["verse_end"]:
                    entry["english_marked"] = entry.get("english_marked") or (
                        f"{entry['verse_start']}-{entry['verse_end']}"
                        if entry["verse_start"] != entry["verse_end"] else str(entry["verse_start"]))
                    entry["range_note"] = "range started before the verse printed ahead of it; starts after it"
                    entry["verse_start"], entry["verse_end"] = previous["verse_end"] + 1, end
                    entry["verse_part"] = None
            previous = entry

    @staticmethod
    def _cover_printed_verses(entries):
        """Let the verse numbers printed in the Sanskrit decide an entry's range.

        The English is often marked with fewer or other verses than its Sanskrit
        holds: Chikitsasthana 14 labels "[102]" a block printed ||९६|| ... ||१०२||,
        and "[95-96]" one that prints only ||९५|| (96 opens the next block).

        * When the Sanskrit is a clean run of whole verses — every line group
          closed by its own ||N||, in order — the range becomes that run. It
          may widen freely, but it only narrows by a verse whose number is
          printed in another entry: "अथातो ... व्याख्यास्यामः|" closes verse 1
          with a plain "|", so a block printing only ||२|| still holds verse 1.
        * Otherwise the range may only widen, and by at most five verses, to
          numbers printed in it — or further when the numbers printed below it
          run unbroken up to its first verse and no other entry prints them.
          Chikitsasthana 3 labels "[103-109]" a block printing ||८९|| ... ||१०२||
          and then 103-109; Chikitsasthana 26 "[155]" one printing 149-154
          and "[260-262]" one printing 252-259. A later addition in brackets,
          "(... ॥२७७॥)" opening the block of 278 (Sutrasthana 27), counts as
          printed; an addition numbered 1 ("... ||१||)") does not.

        The English label is kept in ``english_marked`` whenever the range moves.
        """
        printed_by = defaultdict(set)  # (pada, verse) -> entries whose Sanskrit prints it
        for index, entry in enumerate(entries):
            for low, high in _printed_ranges(entry["sanskrit"]):
                for n in range(low, high + 1):
                    printed_by[(entry.get("pada"), n)].add(index)

        for index, entry in enumerate(entries):
            if (entry["verse_start"] is None or not entry["sanskrit"] or entry.get("verse_part")
                    or _is_closing_line(entry["sanskrit"])):
                continue
            start, end = entry["verse_start"], entry["verse_end"]
            printed = _printed_ranges(entry["sanskrit"])
            if not printed:
                continue

            def elsewhere(n):
                return bool(printed_by[(entry.get("pada"), n)] - {index})

            numbers = [n for r in printed for n in r]
            bracketed = [int(m.group(1).translate(DEVANAGARI_DIGITS))
                         for line in entry["sanskrit"].split("\n")
                         for m in [BRACKETED_NUMBER_RE.search(line.strip())] if m]
            below = sorted({n for n in numbers + [b for b in bracketed if b > 1] if n < start})
            unbroken = bool(below) and below == list(range(below[0], start)) and not any(elsewhere(n) for n in below)

            run = _clean_run(entry["sanskrit"])
            if run:
                low, high = run
                new_start = low if low < start or all(elsewhere(n) for n in range(start, low)) else start
                new_end = high if high > end or all(elsewhere(n) for n in range(high + 1, end + 1)) else end
            else:
                new_start = min(numbers) if start - 5 <= min(numbers) < start else start
                new_end = max(numbers) if end < max(numbers) <= end + 5 else end
            if unbroken:
                new_start = min(new_start, below[0])  # an unbroken run up to the first verse

            if (new_start, new_end) != (start, end) and new_start <= new_end:
                entry["verse_start"], entry["verse_end"] = new_start, new_end
                entry["english_marked"] = str(start) if start == end else f"{start}-{end}"
                entry["range_note"] = "range set by the verse numbers printed in its Sanskrit"

    @staticmethod
    def _join_split_verses(entries):
        """Settle back-to-back entries that carry the same verse number.

        The site splits one verse over two blocks ("…|४८|" then "…||४८||"), each
        translated and marked "[48]": those become parts 1, 2 of verse 48. An
        entry of the same number with no Sanskrit of its own is the rest of the
        previous translation and is joined to it.
        """
        def key(entry):
            if entry.get("verse_inferred") or entry.get("verse_part") or _is_closing_line(entry["sanskrit"]):
                return None
            return entry.get("pada"), entry["verse_start"], entry["verse_end"]

        joined = []
        for entry in entries:
            previous = joined[-1] if joined else None
            if previous is not None and key(entry) is not None and key(entry) == key(previous) \
                    and not entry["sanskrit"]:
                previous["english"] = "\n".join(t for t in (previous["english"], entry["english"]) if t)
                continue
            joined.append(entry)

        # Guessed entries of the same number may sit between the halves
        # (Nidanasthana 1, verse 12); they are stepped over, not numbered.
        def same_verse_guess(entry, reference):
            return entry.get("verse_inferred") and (
                entry.get("pada"), entry["verse_start"], entry["verse_end"]) == reference

        index = 0
        while index < len(joined):
            reference = key(joined[index])
            members, end = [index], index + 1
            while reference is not None and end < len(joined):
                if key(joined[end]) == reference:
                    members.append(end)
                elif not same_verse_guess(joined[end], reference):
                    break
                end += 1
            if len(members) > 1:
                for part, position in enumerate(members, start=1):
                    joined[position]["verse_part"] = part
            index = members[-1] + 1
        return joined

    @staticmethod
    def _number_prose_segments(entries):
        """Prose passages are cut into segments "(१);", "(२);" ... and closed by
        the verse number "||४||". The segments are parts of that verse, not
        verses 1, 2, 3 (Sutrasthana 19: segments 1-9 are verse 4)."""
        def segment(entry):
            match = SHLOKA_PAREN_MARKER_RE.search(entry["sanskrit"].strip())
            return _to_int_range(match.group(1))[0] if match else None

        def verse(entry):
            match = SHLOKA_MARKER_RE.search(entry["sanskrit"].strip())
            return _to_int_range(match.group(1)) if match else None

        index = 0
        while index < len(entries):
            if segment(entries[index]) is None:
                index += 1
                continue
            run_end = index
            while run_end < len(entries) and segment(entries[run_end]) is not None:
                run_end += 1
            closer = entries[run_end] if run_end < len(entries) else None
            closing = verse(closer) if closer is not None else None
            if closing is None:
                index = run_end
                continue
            start, end = closing
            for entry in entries[index:run_end]:
                entry["verse_start"], entry["verse_end"] = start, end
                entry["verse_part"] = segment(entry)
            # The closing block is the verse's last segment.
            closer["verse_part"] = segment(entries[run_end - 1]) + 1
            closer["verse_start"], closer["verse_end"] = start, end
            index = run_end + 1

    @staticmethod
    def _fold_untranslated_blocks(entries):
        """Join a Sanskrit block with no English to the translation that covers it.

        Some pages print several Sanskrit blocks and then one translation for
        all of them ("18", then "[18-19]"): the earlier blocks belong with it.
        """
        # Sharirasthana 1 prints eleven blocks (3 ... 13) before one "[3-15]", so
        # look past other untranslated blocks to the next translation. Walking
        # backwards keeps the Sanskrit in its original order.
        folded = []
        target = None  # the nearest following entry that has a translation
        for index in range(len(entries) - 1, -1, -1):
            entry = entries[index]
            untranslated = not entry["english"] and entry["sanskrit"]
            following = entries[index + 1] if index + 1 < len(entries) else None
            # Chikitsasthana 17: the summary verse (151), then the chapter's
            # closing line (numbered 17, the chapter), then one translation of
            # both. The closing line's number is the chapter's, not a verse, so
            # the joined entry keeps the summary's.
            if (
                untranslated and following is not None and following is target
                and following.get("pada") == entry.get("pada")
                and following["english"] and CLOSING_LINE_RE.search(following["sanskrit"])
                and entry["verse_start"] is not None and not entry.get("verse_inferred")
            ):
                target["verse_start"], target["verse_end"] = entry["verse_start"], entry["verse_end"]
                target["sanskrit"] = "\n".join(t for t in (entry["sanskrit"], target["sanskrit"]) if t)
                target["transliteration"] = "\n".join(
                    t for t in (entry["transliteration"], target["transliteration"]) if t
                )
                continue
            numbered = (
                untranslated and target is not None
                and target.get("pada") == entry.get("pada")
                and target["verse_start"] is not None and entry["verse_start"] is not None
            )
            covered = numbered and (
                target["verse_start"] <= entry["verse_start"]
                and entry["verse_end"] <= target["verse_end"]
            )
            # Sharirasthana 2: blocks 24 and 25 back to back, then one translation
            # of both marked only "[25-26]". A block directly before the verses a
            # translation starts at belongs to it too; the range is widened.
            # Only for numbers printed on the page: widening a range from a
            # guessed number would stack one guess on another.
            adjacent = (
                numbered and not entry.get("verse_inferred")
                and entry["verse_end"] + 1 == target["verse_start"]
            )
            if covered or adjacent:
                target["verse_start"] = min(target["verse_start"], entry["verse_start"])
                target["sanskrit"] = "\n".join(t for t in (entry["sanskrit"], target["sanskrit"]) if t)
                target["transliteration"] = "\n".join(
                    t for t in (entry["transliteration"], target["transliteration"]) if t
                )
                continue
            if entry["english"]:
                target = entry
            folded.append(entry)
        folded.reverse()
        return folded

    @staticmethod
    def _infer_missing_numbers(entries):
        """Number the passages the site leaves unnumbered, and flag them.

        The site closes a group of translation with the number covering it, so
        an unnumbered passage belongs to the next number. If the neighbours
        leave a gap ("40", ?, "43"), the passage fills it (41-42) instead. At the
        end of a chapter, with nothing after, it takes the previous number.
        """
        numbered = [i for i, e in enumerate(entries) if e["verse_start"] is not None]
        same_quarter = lambda i, j: entries[i].get("pada") == entries[j].get("pada")  # noqa: E731
        for i, entry in enumerate(entries):
            if entry["verse_start"] is not None:
                continue
            before = next((entries[j] for j in reversed(numbered) if j < i and same_quarter(i, j)), None)
            after = next((entries[j] for j in numbered if j > i and same_quarter(i, j)), None)
            if before and after and before["verse_end"] + 1 <= after["verse_start"] - 1:
                start, end = before["verse_end"] + 1, after["verse_start"] - 1
            elif after:
                start, end = after["verse_start"], after["verse_end"]
            elif before:
                start, end = before["verse_start"], before["verse_end"]
            else:
                continue
            entry["verse_start"], entry["verse_end"] = start, end
            entry["verse_inferred"] = True

    def _units(self, selector):
        """Walk the verse section into [Sanskrit block + following translation] units."""
        units, current, read_blocks = [], None, set()
        pada = None
        section, inside_verse_section = "", False
        # Sections holding verse blocks under another title: Nidanasthana 1
        # prints verses 15-44 under "Knowledge of Jwara (fever)", Kalpasthana 11
        # its closing verses under "Summary".
        page = selector.css(".mw-parser-output").get() or ""
        pieces = H2_SPLIT_RE.split(page)
        verse_titles = {
            clean_text(strip_tags(pieces[i])).strip()
            for i in range(1, len(pieces), 2) if is_verse_section(pieces[i + 1])
        }

        for node in selector.css(".mw-parser-output").xpath(CONTENT_XPATH):
            tag = node.root.tag.lower()

            if tag in ("h1", "h2"):
                headline = self._headline(node)
                inside_verse_section = bool(VERSE_SECTION_RE.match(headline)) or bool(headline) and any(
                    title.startswith(headline) for title in verse_titles)
                section, current = "", None
                continue

            if tag in ("h3", "h4", "h5", "h6"):
                heading = self._headline(node)
                if VERSE_SECTION_RE.match(heading):  # some chapters demote it to h3
                    inside_verse_section, section = True, ""
                elif inside_verse_section:
                    section = heading
                    quarter = PADA_HEADING_RE.match(heading)
                    if quarter:
                        pada = ROMAN[quarter.group(1).upper()]
                # A heading does not end the unit: paragraphs under a sub-heading
                # (symptom lists, recipes) still translate the last Sanskrit block.
                continue

            if not inside_verse_section:
                continue

            parent = node.xpath(f"parent::div[{COLLAPSIBLE}]")
            is_sanskrit = tag == "p" and _is_sanskrit("".join(node.css("::text").getall()))
            if is_sanskrit and parent:
                block_root = parent[0].root
                if block_root not in read_blocks:  # a block's later lines are already read
                    read_blocks.add(block_root)
                    current = {"section": section, "pada": pada, "translation": [], **self._read_collapsible(parent[0])}
                    units.append(current)
                continue
            if is_sanskrit:
                # Sanskrit printed as a plain paragraph, outside any block
                # (Sutrasthana 19 verse 3; the last section of Sutrasthana 27).
                lines = self._lines([node])
                if current is not None and current.get("loose") and not current["translation"]:
                    lines = current.pop("lines") + lines
                    current.update(self._sanskrit_unit(lines, []), lines=lines)
                else:
                    current = {"section": section, "pada": pada, "translation": [], "loose": True,
                               "lines": lines, **self._sanskrit_unit(lines, [])}
                    units.append(current)
                continue

            text = self._block_text(node, tag)
            if not text:
                continue
            if current is None:  # a translation with no Sanskrit block before it
                current = {"section": section, "pada": pada, "translation": [], "shlokas": [],
                           "sanskrit": "", "transliteration": ""}
                units.append(current)
            current["translation"].append((text, section))
        return units

    def _split_translation(self, unit):
        """One entry per verse marker in the unit's translation."""
        entries, pending = [], []
        for text, section in unit["translation"]:
            text = NESTED_FOOTNOTE_RE.sub(r"\1]", text)
            marker = ENGLISH_MARKER_RE.search(text)
            if marker:
                body = text[: marker.start()].strip()
                label = marker.group(1).replace(" ", "").replace(".", "-")  # "12.1" -> 12, part 1
                if entries and entries[-1]["verse_number"] == label and not pending:
                    entries[-1]["parts"].append(body)  # "[13-14]" twice in a row
                else:
                    entries.append({"verse_number": label, "parts": [*pending, body],
                                    "section": section})
                pending = []
            else:
                pending.append(text)

        if pending:
            if entries:  # a note after the numbered paragraph stays with it
                entries[-1]["parts"].extend(pending)
            else:        # no number in the translation: use the block's own
                entries.append({"verse_number": None, "parts": pending,
                                "section": unit["section"]})
        if not entries and unit["sanskrit"]:
            entries.append({"verse_number": None, "parts": [],  # untranslated block
                            "section": unit["section"]})

        for entry in entries:
            if entry["verse_number"] is None:
                numbered = [(s, e) for s, e, _, _ in unit["shlokas"] if s is not None]
                if numbered:
                    low, high = min(s for s, _ in numbered), max(e for _, e in numbered)
                    entry["verse_number"] = str(low) if low == high else f"{low}-{high}"
                else:
                    entry["verse_number"] = ""
            entry["english"] = "\n".join(p for p in entry.pop("parts") if p).strip()
            entry["section"] = entry["section"] or unit["section"]
            entry["pada"] = unit.get("pada")
        return entries

    @staticmethod
    def _attach_sanskrit(unit, entries):
        """Give the unit's Sanskrit to its translation(s).

        One translation takes the whole block. When a block's translation is
        split across several markers ("[7-1]", "[7-2]"), each shloka goes to the
        first entry whose verses cover it, so nothing is attached twice.
        """
        for entry in entries:
            entry["sanskrit"] = entry["transliteration"] = ""
        if not entries:
            return
        if len(entries) == 1:
            entries[0]["sanskrit"] = unit["sanskrit"]
            entries[0]["transliteration"] = unit["transliteration"]
            return

        assigned = {id(e): ([], []) for e in entries}
        for start, end, sanskrit, translit in unit["shlokas"]:
            target = next(
                (e for e in entries
                 if start is not None and e["verse_start"] is not None
                 and e["verse_start"] <= end and start <= e["verse_end"]),
                None,
            )
            if target is None:  # unnumbered or unmatched: nearest entry by position
                target = entries[0] if start is None else min(
                    entries, key=lambda e: abs((e["verse_start"] or 0) - start)
                )
            assigned[id(target)][0].append(sanskrit)
            assigned[id(target)][1].append(translit)
        for entry in entries:
            sanskrit_parts, translit_parts = assigned[id(entry)]
            entry["sanskrit"] = "\n".join(p for p in sanskrit_parts if p)
            entry["transliteration"] = "\n".join(p for p in translit_parts if p)

    def _read_collapsible(self, node):
        """Sanskrit and IAST of one block, whole and split into shlokas."""
        sanskrit_paragraphs = [
            p for p in node.xpath("./p") if _is_sanskrit("".join(p.css("::text").getall()))
        ]
        return self._sanskrit_unit(
            self._lines(sanskrit_paragraphs),
            self._lines(node.css(".mw-collapsible-content > p")),
        )

    def _sanskrit_unit(self, sanskrit_lines, translit_lines):
        """Sanskrit and IAST of one unit, whole and split into shlokas."""
        sanskrit_lines = [
            line for line in sanskrit_lines
            if not SANSKRIT_HEADING_RE.search(line)  # chapter heading, not a shloka
        ]
        # The collapsed part holds the verses twice: IAST, then plain ASCII.
        # Keep the IAST: exactly the first half when the halves match, otherwise
        # the lines carrying diacritics (the ASCII copy has none).
        if translit_lines and len(translit_lines) == 2 * len(sanskrit_lines):
            iast_lines = translit_lines[: len(sanskrit_lines)]
        else:
            iast_lines = [l for l in translit_lines if any(ord(c) > 127 for c in l)] or translit_lines
        # The site also mixes the two inside a line ("iti kaṇṭakārīghr̥tam|
        # kaNTakArIguDUcIbhyAM ...") or gives only the ASCII copy: drop every
        # part that is the ASCII copy. Where nothing is left, the transliteration
        # is generated from the Devanagari later (processing/clean.py).
        if sum(map(_looks_ascii, iast_lines)) * 2 >= len(iast_lines):
            iast_lines = []  # mostly the ASCII copy, stray diacritics or not (Chikitsasthana 28)
        iast_lines = [line for line in (_without_ascii_copy(l) for l in iast_lines)
                      if line and not _mostly_ascii(line)]
        if not any(ord(c) > 127 for line in iast_lines for c in line):
            iast_lines = []  # no diacritic at all: only the ASCII copy was given (Sutrasthana 10)

        sanskrit = "\n".join(sanskrit_lines) if has_devanagari("".join(sanskrit_lines)) else ""
        translit_by_range = {(s, e): t for s, e, t in self._group_by_marker(iast_lines)}
        shlokas = [
            (s, e, text, translit_by_range.get((s, e), ""))
            for s, e, text in self._group_by_marker(sanskrit_lines)
            if has_devanagari(text)
        ]
        return {
            "sanskrit": sanskrit,
            "transliteration": "\n".join(iast_lines) if sanskrit else "",
            "shlokas": shlokas,
        }

    def _block_text(self, node, tag):
        """Flatten a translation element: paragraph, list or table."""
        if tag == "table":
            return self._table_text(node)
        if tag in ("ul", "ol"):
            items = [
                clean_text("".join(li.css("::text").getall()), drop_footnote_markers=False)
                for li in node.xpath("./li")
            ]
            return "\n".join(item for item in items if item)
        if tag == "dl":
            items = [
                clean_text("".join(d.css("::text").getall()), drop_footnote_markers=False)
                for d in node.xpath("./dt|./dd")
            ]
            return "\n".join(item for item in items if item)
        if tag == "div":
            # Only the div's own text: any <p> or list inside it is read separately.
            own = node.xpath(
                "./text() | ./*[not(self::p or self::div or self::ul or self::ol"
                " or self::dl or self::table)]//text()"
            ).getall()
            return clean_text("".join(own), drop_footnote_markers=False)
        return clean_text("".join(node.css("::text").getall()), drop_footnote_markers=False)

    @staticmethod
    def _table_text(node):
        """Flatten a wikitable to one " | "-joined line per row."""
        rows = []
        for row in node.xpath(".//tr"):
            cells = [
                clean_text("".join(cell.css("::text").getall()))
                for cell in row.xpath("./th|./td")
            ]
            if any(cells):
                rows.append(" | ".join(cells))
        return "\n".join(rows)

    @staticmethod
    def _lines(paragraphs):
        """Flatten paragraphs to text lines, treating <br> as a line break."""
        lines = []
        for paragraph in paragraphs:
            text = clean_text(
                strip_tags(BR_RE.sub("\n", paragraph.get() or "")),
                drop_footnote_markers=False,
            )
            lines.extend(line for line in text.split("\n") if line.strip())
        return lines

    @staticmethod
    def _group_by_marker(lines):
        """Group consecutive lines into shlokas terminated by a ``||N||`` marker."""
        grouped, buffer = [], []
        for line in lines:
            if not line:
                continue
            if not buffer and SANSKRIT_HEADING_RE.search(line):
                continue  # chapter heading, not a shloka
            buffer.append(line)
            marker = SHLOKA_MARKER_RE.search(line) or SHLOKA_PAREN_MARKER_RE.search(line)
            if marker:
                verse_range = _to_int_range(marker.group(1))
                if verse_range:
                    grouped.append((verse_range[0], verse_range[1], "\n".join(buffer)))
                    buffer = []
        if buffer:
            # Lines with no closing number ("... सानुबाधनम्||") are still text.
            grouped.append((None, None, "\n".join(buffer)))
        return grouped

    @staticmethod
    def _headline(node):
        headline = node.css(".mw-headline")
        target = headline[0] if headline else node
        text = clean_text("".join(target.css("::text").getall()))
        return re.sub(r"\[\s*edit.*$", "", text, flags=re.I).strip()

"""Scrape Sanskrit + transliteration + English from carakasamhitaonline.com.

The site is a MediaWiki, so we use its API rather than the rendered pages.
``Adhyaya(chapters)`` is the index of all 120 chapters, grouped by sthana.

Each chapter page carries a section titled "Sanskrit text, transliteration, and
English translation" laid out as repeating triples:

    <div class="mw-collapsible">            Devanagari shlokas, ending in ||6||
      <div class="mw-collapsible-content">  IAST transliteration, then a plain
                                            ASCII transliteration of the same
    <p>English translation ... [6-7]</p>    translation, tagged with its verses

so a shloka is assembled by matching those verse markers.
"""

import json
import re
from datetime import datetime, timezone
from urllib.parse import quote, urlencode

import scrapy
from parsel import Selector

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
# "[6-7]" / "[13]" / "(1-2)" at the end of an English paragraph — chapters use
# either bracket style.
ENGLISH_MARKER_RE = re.compile(
    r"[\[(]\s*(\d+\u00bd?(?:\s*[-\u2013]\s*\d+\u00bd?)?)\s*[\])]\s*$"
)
# Prose chapters (gadya) number their segments "(२);" instead.
SHLOKA_PAREN_MARKER_RE = re.compile(
    r"\(\s*([\d०-९]+(?:[-–][\d०-९]+)?)\s*\)\s*[;.,]?\s*$"
)
# Chapter heading printed inside the first block: "सूत्रस्थानम् - १. दीर्घञ्जीवितीयोऽध्यायः"
SANSKRIT_HEADING_RE = re.compile(r"स्थानम्.*ध्यायः\s*$")
# Some chapters put several shlokas in one <p>, separated by <br>.
BR_RE = re.compile(r"<br\s*/?>", re.I)

# Chapters differ in how deeply the body is wrapped (some put everything in an
# unclassed <div>), so walk headings, translation paragraphs and shloka blocks
# in document order wherever they sit. Paragraphs inside a shloka block are
# excluded: those are the Sanskrit and its transliterations.
CONTENT_XPATH = (
    ".//*[self::h1 or self::h2 or self::h3 or self::h4"
    " or ((self::p or self::table)"
    "     and not(ancestor::div[contains(@class, 'mw-collapsible')]))"
    " or (self::div and contains(@class, 'mw-collapsible')"
    "     and not(contains(@class, 'mw-collapsible-content')))]"
)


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
        )

    # ------------------------------------------------------------------
    # Parsing of the verse section
    # ------------------------------------------------------------------

    def _extract_shlokas(self, selector):
        """Pair the Devanagari/transliteration blocks with their translations."""
        sanskrit_by_verse: dict[int, dict] = {}
        entries: list[dict] = []
        section = ""
        inside_verse_section = False
        # Some translations are laid out as a table introduced by a lead-in
        # paragraph, with the verse marker in a bare paragraph after it.
        pending_tables: list[str] = []

        for node in selector.css(".mw-parser-output").xpath(CONTENT_XPATH):
            tag = node.root.tag.lower()
            classes = node.attrib.get("class", "")

            if tag in ("h1", "h2"):
                inside_verse_section = bool(VERSE_SECTION_RE.match(self._headline(node)))
                section = ""
                continue

            if tag in ("h3", "h4"):
                heading = self._headline(node)
                # A few chapters demote the verse section to an h3.
                if VERSE_SECTION_RE.match(heading):
                    inside_verse_section = True
                    section = ""
                elif inside_verse_section:
                    section = heading
                continue

            if not inside_verse_section:
                continue

            if tag == "div" and "mw-collapsible" in classes:
                for verse_start, verse_end, sanskrit, translit in self._parse_collapsible(node):
                    for verse in range(verse_start, verse_end + 1):
                        # Keep the first match: the closing colophon of a chapter
                        # is numbered with the chapter number and would otherwise
                        # overwrite the opening verses.
                        sanskrit_by_verse.setdefault(
                            verse,
                            {
                                "sanskrit": sanskrit,
                                "transliteration": translit,
                                "range": (verse_start, verse_end),
                            },
                        )
                continue

            if tag == "table":
                rendered = self._table_text(node)
                if rendered:
                    pending_tables.append(rendered)
                continue

            if tag == "p":
                text = clean_text("".join(node.css("::text").getall()), drop_footnote_markers=False)
                if not text:
                    continue
                marker = ENGLISH_MARKER_RE.search(text)
                if not marker:
                    # Unnumbered paragraphs are either a lead-in label for the
                    # shlokas that follow ("Three formulations for vata:") or a
                    # note continuing the previous translation.
                    if text.endswith(":"):
                        section = text.rstrip(":")
                    elif entries:
                        entries[-1]["english"] += "\n" + text
                    continue
                verse_range = _to_int_range(marker.group(1))
                if verse_range is None:
                    continue
                body = text[: marker.start()].strip()
                if pending_tables:
                    body = "\n".join([*pending_tables, body]).strip()
                    pending_tables = []
                entries.append(
                    {
                        "verse_number": marker.group(1),
                        "english": body,
                        "section": section,
                    }
                )

        if pending_tables and entries:  # a trailing table belongs to the last verse
            entries[-1]["english"] += "\n" + "\n".join(pending_tables)

        # "135-36" is 135-136 and "7-1" is verse 7, part 1; read naively both run
        # backwards and match no Sanskrit. Only the label-reading pass is used:
        # these chapters legitimately restart their numbering.
        parse_labels(entries)

        shlokas, sanskrit_given = [], set()
        for entry in entries:
            shloka = self._assemble(entry, sanskrit_by_verse)
            if entry["verse_part"]:
                # Parts of one verse share its Sanskrit; attach it to the first.
                if entry["verse_start"] in sanskrit_given:
                    shloka["sanskrit"] = shloka["transliteration"] = ""
                sanskrit_given.add(entry["verse_start"])
            shlokas.append(shloka)
        return shlokas

    def _assemble(self, entry, sanskrit_by_verse):
        """Attach every Sanskrit shloka covering this translation's verse range."""
        sanskrit_parts, translit_parts, seen_ranges = [], [], set()
        for verse in range(entry["verse_start"], entry["verse_end"] + 1):
            found = sanskrit_by_verse.get(verse)
            if not found or found["range"] in seen_ranges:
                continue
            seen_ranges.add(found["range"])
            sanskrit_parts.append(found["sanskrit"])
            translit_parts.append(found["transliteration"])

        start, end, part = entry["verse_start"], entry["verse_end"], entry["verse_part"]
        label = str(start) if start == end else f"{start}-{end}"
        return {
            "shloka_number": f"{label}-{part}" if part else label,
            "verse_start": start,
            "verse_end": end,
            "verse_part": part,
            "sanskrit": "\n".join(p for p in sanskrit_parts if p),
            "transliteration": "\n".join(p for p in translit_parts if p),
            "english": entry["english"],
            "section": entry["section"],
        }

    def _parse_collapsible(self, node):
        """Yield (verse_start, verse_end, sanskrit, transliteration) per shloka."""
        sanskrit_lines = self._lines(node.xpath("./p"))
        translit_lines = self._lines(node.css(".mw-collapsible-content > p"))
        # The collapsed part holds the same verses twice: IAST, then a plain
        # ASCII transliteration. Keep the IAST half.
        sanskrit_shlokas = self._group_by_marker(sanskrit_lines)
        translit_shlokas = self._group_by_marker(translit_lines)
        if len(translit_shlokas) == 2 * len(sanskrit_shlokas):
            translit_shlokas = translit_shlokas[: len(sanskrit_shlokas)]

        translit_by_range = {(s, e): text for s, e, text in translit_shlokas}
        for verse_start, verse_end, sanskrit in sanskrit_shlokas:
            if not has_devanagari(sanskrit):
                continue
            yield (
                verse_start,
                verse_end,
                sanskrit,
                translit_by_range.get((verse_start, verse_end), ""),
            )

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
        return grouped

    @staticmethod
    def _headline(node):
        headline = node.css(".mw-headline")
        target = headline[0] if headline else node
        text = clean_text("".join(target.css("::text").getall()))
        return re.sub(r"\[\s*edit.*$", "", text, flags=re.I).strip()

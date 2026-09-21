"""Scrape the English translation of the Charaka Samhita from wisdomlib.org.

The book's table of contents is a single flat, ordered list: a sthana heading
followed by its chapters, eight times over. Sutrasthana splits two of its
chapters across several pages (27a-27l, 30a-30b), so a chapter is identified by
number *and* an optional part letter.
"""

import re
from datetime import datetime, timezone

import scrapy

from charaka_scraper.constants import normalize_sthana, STHANA_NUMBER
from charaka_scraper.items import WisdomLibChapterItem
from charaka_scraper.textutils import clean_text, word_count
from charaka_scraper.verse_numbers import normalise_labels

# "Chapter 27a - The group of awned cereals (Shukadhanya)"
CHAPTER_TITLE_RE = re.compile(r"^Chapter\s+(\d+)([a-z]?)\s*[-–—:]\s*(.+)$", re.I)

# Leading verse marker of a paragraph. The translation is inconsistent about it:
# "1.", "1.We", "1, We", "4-5.", "8-14½." and "8-(10)." all occur.
VERSE_MARKER_RE = re.compile(
    r"^\s*(\d+½?(?:\s*[-–—]\s*\(?\d+½?\)?)?)\s*[.,]\s*"
)
# A few chapters open with no punctuation at all: "1 We shall now expound".
VERSE_OPENER_RE = re.compile(r"^\s*(\d+)\s+(?=We shall now expound)", re.I)
# Fully bracketed paragraphs are section labels: "[Cf. Previous chapter]".
SECTION_LABEL_RE = re.compile(r"^\[[^\]]+\]$")

# WisdomLib's table of contents omits this chapter, and the page itself names
# Kalpasthana as its parent, so it is requested explicitly.
UNLISTED_CHAPTERS = [
    {
        "path": "/hinduism/book/charaka-samhita-english/d/doc1083077.html",
        "sthana": "Siddhisthana",
        "chapter_number": 1,
        "chapter_part": "",
        "chapter_title": "Successful line of Treatment (kalpana-siddhi)",
    },
]


def _continues_a_list(label: str, body: str, previous: str) -> bool:
    """Is a paragraph opening "31 ..." item 31 of a numbered list, not verse 31?

    Sutrasthana 20 lists forty Pitta disorders inside verse 14, and a paragraph
    of that list opens "31 Metallic taste, 32 Fetor Oris, 33 polydypsia ...".
    It is a list item when the next two numbers follow closely in its own text
    and the paragraph before ends the list so far (with n-1, or with ":-" when
    the list starts at 1).
    """
    if not label.isdigit():
        return False
    n = int(label)
    head = body[:200]
    following = [re.search(rf"(?<!\d){k}\s*[.,]?\s+[A-Za-z]", head) for k in (n + 1, n + 2)]
    if not all(following) or not following[0].start() < following[1].start() < following[0].start() + 120:
        return False
    if n == 1:
        return previous.rstrip().endswith((":", ":-", "-"))
    return bool(re.search(rf"(?<!\d){n - 1}\s*[.,]?\s+[A-Za-z]", previous[-300:]))


class WisdomLibSpider(scrapy.Spider):
    name = "wisdomlib"
    output_dir = "wisdomlib"
    allowed_domains = ["wisdomlib.org"]
    start_urls = ["https://www.wisdomlib.org/hinduism/book/charaka-samhita-english"]

    def parse(self, response):
        """Walk the flat table of contents, tracking which sthana we are inside."""
        for chapter in UNLISTED_CHAPTERS:
            yield response.follow(
                chapter["path"],
                callback=self.parse_chapter,
                cb_kwargs={k: v for k, v in chapter.items() if k != "path"},
            )

        current_sthana = None

        for link in response.css('a[href*="/charaka-samhita-english/d/doc"]'):
            title = clean_text("".join(link.css("::text").getall()))
            href = link.attrib.get("href")
            if not title or not href:
                continue

            match = CHAPTER_TITLE_RE.match(title)
            if not match:
                # Not a chapter: either a sthana heading or an unrelated link.
                sthana = normalize_sthana(title)
                if sthana:
                    current_sthana = sthana
                    self.logger.info("Entering %s", sthana)
                continue

            if current_sthana is None:
                self.logger.error("Chapter before any sthana heading: %s", title)
                continue

            number, part, chapter_title = match.groups()
            yield response.follow(
                href,
                callback=self.parse_chapter,
                cb_kwargs={
                    "sthana": current_sthana,
                    "chapter_number": int(number),
                    "chapter_part": part.lower(),
                    "chapter_title": chapter_title.strip(),
                },
            )

    def parse_chapter(self, response, sthana, chapter_number, chapter_part, chapter_title):
        content = response.css("#scontent")
        if not content:
            self.logger.error("No #scontent on %s", response.url)
            return

        verses = self._extract_verses(content[0])
        normalise_labels(verses)

        yield WisdomLibChapterItem(
            source="wisdomlib",
            sthana=sthana,
            sthana_number=STHANA_NUMBER[sthana],
            chapter_number=chapter_number,
            chapter_part=chapter_part,
            chapter_title=chapter_title,
            url=response.url,
            scraped_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            content=verses,
            total_verses=len(verses),
            word_count=sum(word_count(v["text"]) for v in verses),
        )

    def _extract_verses(self, content):
        """Turn the chapter body into an ordered list of numbered verse blocks.

        Headings become the ``section`` of the verses that follow them.
        Paragraphs without a verse marker continue the preceding verse — the
        translation frequently runs a numbered verse over several paragraphs.
        """
        verses: list[dict] = []
        section = ""

        for node in content.xpath("./*"):
            tag = node.root.tag.lower()

            if tag in ("h1", "h2", "h3", "h4"):
                section = clean_text("".join(node.css("::text").getall()))
                continue

            if tag in ("script", "style", "figure", "img", "hr"):
                continue

            text = self._node_text(node, tag)
            if not text:
                continue

            if SECTION_LABEL_RE.match(text):
                section = text.strip("[]")
                continue

            marker = VERSE_MARKER_RE.match(text) or VERSE_OPENER_RE.match(text)
            if marker and verses and _continues_a_list(marker.group(1), text[marker.end():], verses[-1]["text"]):
                marker = None  # "31 Metallic taste, 32 Fetor Oris, ..." is list item 31, not verse 31
            if marker:
                verses.append(
                    {
                        "verse_number": re.sub(r"[ ()]", "", marker.group(1)),
                        "text": text[marker.end():].strip(),
                        "section": section,
                    }
                )
            elif verses:
                verses[-1]["text"] += "\n" + text
            else:
                # Text before the first numbered verse is a chapter subtitle,
                # e.g. "The first quarter of the chapter on Vitalization".
                section = text

        return verses

    def _node_text(self, node, tag):
        """Flatten one block element to text, keeping tables and lists readable."""
        if tag == "table":
            rows = []
            for row in node.xpath(".//tr"):
                cells = [
                    clean_text("".join(cell.css("::text").getall()))
                    for cell in row.xpath("./th|./td")
                ]
                if any(cells):
                    rows.append(" | ".join(cells))
            return "\n".join(rows)

        if tag in ("ul", "ol"):
            items = [
                clean_text("".join(li.css("::text").getall()))
                for li in node.xpath("./li")
            ]
            return "\n".join(item for item in items if item)

        return clean_text("".join(node.css("::text").getall()))

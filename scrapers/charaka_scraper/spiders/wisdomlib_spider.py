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
# "1.", "1.We", "1, We", "33; Enema", "4-5.", "8-14½.", "106-106¼." and
# "8-(10)." all occur.
VERSE_MARKER_RE = re.compile(
    r"^\s*(\d+[½¼¾]?(?:\s*[-–—]\s*\(?\d+[½¼¾]?\)?)?)\s*[.,;]\s*"
)
# A few chapters open with no punctuation at all: "1 We shall now expound".
VERSE_OPENER_RE = re.compile(r"^\s*(\d+)\s+(?=We shall now expound)", re.I)
# Many verses are marked more loosely still. A bare number is also how
# quantities and list items start ("16 tolas of ..."), so these forms count
# only when the number continues the sequence (see _loose_marker):
#   "23 The nutrient fluid"   "104-105½ If the patient"   "35a If after"
#   "70-74- Take 128 tolas"   "69- In impairment"         "26' In the vitiated"
#   "124-125 (1) White flowered lead-wort"
LOOSE_MARKER_RE = re.compile(
    r"^\s*(\d+[½¼¾]?(?:\s*[-–—]\s*\(?\d+[½¼¾]?\)?)?)[ab]?\s*[-'’]?\s+(?=[A-Z\"'(])"
)
#   "54 56. Hereafter"  "66 66½. The ghee"  "59 60, Prepare": a range with a space
SPACED_RANGE_RE = re.compile(r"^\s*(\d+)\s+(\d+[½¼¾]?)\s*[.,;]\s*")
#   "2 2 What are the indications" (verse 22)
SPLIT_DIGITS_RE = re.compile(r"^\s*(\d)\s(\d)\s+(?=[A-Z])")
#   "196497 Owing to" (196-197 with the separator lost): read as the next verse
GLUED_RE = re.compile(r"^\s*(\d{4,})\s+(?=[A-Z])")
# Typing slips in the website's markers, repaired before matching:
#   "8-(l)" (letter l for 1), "I95-195½." (letter I for 1),
#   "13-14J." (J for ½), "91-91 ½." (space before the half)
OCR_FIXES = [
    (re.compile(r"^(\s*\d+\s*-?\s*\()l(\))"), r"\g<1>1\2"),
    (re.compile(r"^(\s*)I(\d)"), r"\g<1>1\2"),
    (re.compile(r"^(\s*\d+(?:\s*-\s*\d+)?)J(?=[.,;])"), r"\1½"),
    (re.compile(r"^(\s*\d+(?:\s*-\s*\d+)?)\s+([½¼¾])"), r"\1\2"),
]
# How far past the previous verse a bare number may jump.
MAX_LOOSE_JUMP = 6
# The longest range a single label covers (Sutrasthana 1 has "8-14½"; 40 is generous).
MAX_RANGE = 40
# A part number printed after the verse number: "7.-(1) There are five modes",
# "4.-3. 60 Preparations", "68 (1). These are the subjects" — verse 7 part 1,
# verse 4 part 3, verse 68 part 1. A bracketed number *without* the full stop
# opens a list ("(1) Nut-grass and trailing rungia; (2) ...") and stays text.
PART_PREFIX_RE = re.compile(r"^(?:-\s*\(?(\d+)\)?\s*[.,;]?|\((\d+)\)\.)\s*")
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


def _last_verse(label: str) -> int | None:
    """The last verse a label covers: "8-14½" -> 14, "3-1" (verse 3, part 1) -> 3.

    "65-651" is the website's garbled "65-65½" (see verse_numbers.py), and no
    range runs on for dozens of verses, so both read as the first number.
    """
    numbers = [int(n) for n in re.findall(r"\d+", label)]
    if not numbers:
        return None
    first = numbers[0]
    if len(numbers) > 1 and first <= numbers[1] <= first + MAX_RANGE and str(numbers[1]) != f"{first}1":
        return numbers[1]
    return first


def _continues_sequence(label: str, previous_label: str) -> bool:
    """Is a bare "23" the next verse after "22", rather than a quantity or list item?"""
    previous = _last_verse(previous_label)
    first = int(re.match(r"\d+", label).group())
    return previous is not None and previous < first <= previous + MAX_LOOSE_JUMP


def _loose_marker(text: str, previous_label: str) -> tuple[str, int] | None:
    """(label, end of marker) for a loosely marked verse that continues the sequence."""
    candidates = []
    if match := SPACED_RANGE_RE.match(text):
        if int(re.match(r"\d+", match.group(2)).group()) >= int(match.group(1)):
            candidates.append((f"{match.group(1)}-{match.group(2)}", match.end()))
    if match := LOOSE_MARKER_RE.match(text):
        candidates.append((re.sub(r"[ ()]", "", match.group(1)), match.end()))
    if match := SPLIT_DIGITS_RE.match(text):
        candidates.append((match.group(1) + match.group(2), match.end()))
    if (match := GLUED_RE.match(text)) and (previous := _last_verse(previous_label)):
        digits = match.group(1)
        for step in range(1, MAX_LOOSE_JUMP + 1):
            if digits.startswith(str(previous + step)):
                candidates.append((str(previous + step), match.end()))
                break
    return next(((label, end) for label, end in candidates if _continues_sequence(label, previous_label)), None)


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

            # A paragraph can hold several verses separated by <br>: "... bandage
            # the wound.<br>66 66½. When they are replaced ...". A line after the
            # first starts a verse only if its number continues the sequence,
            # since such lines are also how numbered lists are printed.
            lines = text.split("\n") if tag == "p" else [text]
            for index, line in enumerate(lines):
                section = self._add_paragraph(verses, line, section, within_paragraph=index > 0)

        return verses

    @staticmethod
    def _add_paragraph(verses: list[dict], text: str, section: str, within_paragraph: bool) -> str:
        """Start a new verse or continue the last one; returns the current section."""
        for pattern, replacement in OCR_FIXES:
            text = pattern.sub(replacement, text)
        found = None
        if marker := VERSE_MARKER_RE.match(text) or VERSE_OPENER_RE.match(text):
            found = (re.sub(r"[ ()]", "", marker.group(1)), marker.end())
        elif verses:
            found = _loose_marker(text, verses[-1]["verse_number"])
        if found and verses and within_paragraph and not _continues_sequence(found[0], verses[-1]["verse_number"]):
            found = None
        if found and verses and _continues_a_list(found[0], text[found[1]:], verses[-1]["text"]):
            found = None  # "31 Metallic taste, 32 Fetor Oris, ..." is list item 31, not verse 31
        if found:
            label, body = found[0], text[found[1]:].strip()
            part = PART_PREFIX_RE.match(body) if label.isdigit() else None
            if part:
                label, body = f"{label}-{part.group(1) or part.group(2)}", body[part.end():]
            verses.append({"verse_number": label, "text": body, "section": section})
        elif verses:
            verses[-1]["text"] += "\n" + text
        else:
            # Text before the first numbered verse is a chapter subtitle,
            # e.g. "The first quarter of the chapter on Vitalization".
            section = text
        return section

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

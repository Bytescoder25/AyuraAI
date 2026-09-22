"""Extract CarakaSamhitaOnline's English commentary from a chapter page.

Every chapter page has, besides the verses, these ``<h2>`` sections:

* **Introduction** — an overview of the chapter;
* **Tattva Vimarsha** (Fundamental Principles) — the key principles, as a list;
* **Vidhi Vimarsha** (Applied Inferences) — practical and clinical discussion,
  in sub-topics under ``<h3>`` ("Dose of sneha", "Indications of oleation");
* on a few pages, research sections ("Researches on Apasmara") or a Summary.

They are modern scholars' commentary, not Charaka's words, and are kept apart
from the verses: ``commentary_source`` names whose commentary it is, so that
Chakrapani's *Ayurveda Dipika* can be added later as a separate voice.

Each section is cut at its ``<h3>``/``<h4>`` sub-headings into pieces that keep
their heading path. The commentary names the verses it explains in two ways:

* short, within the chapter: "[9-13]", "[verse 9-11]";
* in full, often to another chapter: "[Cha.Sa. Chikitsa Sthana 18/6-8]",
  "Cha.Su. 4/9", "Chikitsa Sthana 2/1/44" (chapter 2, quarter 1, verse 44).

Every full citation goes to ``charaka_refs`` (sthana, chapter, quarter, verses);
those of this chapter, and the short ones, also to ``verse_refs``. Footnotes
look like short references in plain text ("[8]" pointing to the References
list), so they are removed from the HTML first, and a verse reference of this
chapter counts only if the chapter has that verse.

Some authors also type bibliography numbers as plain text ("…the cure rate was
41.3%. [1]"), which no markup tells apart from verse 1. So a single-number
reference is kept as a link only if its sentence actually resembles that verse:
the verse must rank among the SINGLE_REF_TOP closest verses of the chapter.
The others are listed in ``verse_refs_dropped``, and the text stays as written.
Ranges ("[9-13]") are not bibliography and are kept.

One page (Chikitsasthana 26) nests the verse section under the Introduction as
a sub-heading: a sub-heading named like the verse section is skipped together
with everything under it.
"""

import math
import re
from collections import Counter

from lxml import html as lxml_html

from charaka_scraper.constants import normalize_sthana
from charaka_scraper.textutils import clean_text, word_count

COMMENTARY_SOURCE = "carakaonline_modern"

# Section kinds, matched loosely: the site spells the headings many ways
# ("Vidhi Vimarsha (Applied Inferences )", "Tattva Vimarsha(Fundamental Principles)").
SECTION_KINDS = [
    ("introduction", re.compile(r"^\s*introduction\b", re.I)),
    ("tattva_vimarsha", re.compile(r"tattva\s*vimarsha", re.I)),
    ("vidhi_vimarsha", re.compile(r"vidhi\s*vimarsha", re.I)),
    ("summary", re.compile(r"^\s*summary\b", re.I)),
]
# One spelling for each kind, used as the first part of a piece's heading.
SECTION_NAMES = {
    "introduction": "Introduction",
    "tattva_vimarsha": "Tattva Vimarsha (Fundamental Principles)",
    "vidhi_vimarsha": "Vidhi Vimarsha (Applied Inferences)",
    "summary": "Summary",
}
# Sections that are not commentary: the verses (scraped separately), reference
# lists, links and the table of contents.
SKIPPED_RE = re.compile(
    r"sanskrit\s+text|^\s*references?\b|further\s+reading|related\s+(chapters?|articles)"
    r"|^\s*contents\s*$|other\s+important\s+links|external\s+links|see\s+also",
    re.I,
)
H2_RE = re.compile(r"(<h2[^>]*>.*?</h2>)", re.S)
# Text-level tags: their words belong to the surrounding paragraph.
INLINE_TAGS = {"a", "abbr", "b", "big", "br", "em", "font", "i", "small", "span", "strong", "sub", "sup", "u", "s", "q"}
NAVIGATION_RE = re.compile(r"^\s*(back to (the )?top|go to top|top)\s*$", re.I)
VERSE_SECTION_RE = re.compile(r"sanskrit\s+text", re.I)
# A verse block: Devanagari in a collapsible box, its transliteration inside.
VERSE_BLOCK_RE = re.compile(r'<div class="mw-collapsible[ "][^>]*>\s*<p>[^<]*[\u0900-\u097f]')


DEMOTED_VERSE_SECTION_RE = re.compile(r"<h[3-6][^>]*>(?:(?!</h).)*sanskrit\s+text", re.I | re.S)


def is_verse_section(section_html: str) -> bool:
    """Verses, whatever the section is called: Nidanasthana 1 prints verses 15-44
    under "Knowledge of Jwara (fever)", Kalpasthana 11 its closing verses under
    "Summary". They are read by the verse spider, not taken as commentary.

    A section that holds the verse section as a sub-heading (Chikitsasthana 26's
    Introduction) is not itself one: its text before that sub-heading is
    commentary, and the sub-heading is cut out in ``_pieces``.
    """
    return bool(VERSE_BLOCK_RE.search(section_html)) and not DEMOTED_VERSE_SECTION_RE.search(section_html)
EDIT_RE = re.compile(r"\[\s*edit(\s*\|\s*edit source)?\s*\]", re.I)
# Wiki source the site failed to render, left in the text: "<ref name=chakra>
# Chakrapani, ... Page No.-687</ref>". A citation, not commentary.
RAW_REF_RE = re.compile(r"<\s*ref\b[^>]*>.*?<\s*/\s*ref\s*>|<\s*ref\b[^>]*/>|<\s*/\s*ref\s*>", re.S | re.I)
# "[9-13]", "[verse 9-11]", "[Verses 3-4]", "[12]" — a verse of this chapter.
# Citations of other texts ("[Ka.Sa.Sutra Sthana. 22/7]", "[Cha.Chi.3/45]")
# carry letters or a slash and are not matched.
VERSE_REF_RE = re.compile(r"\[\s*(?:verses?\s*)?(\d+)(?:\s*[-–]\s*(\d+))?\s*\]", re.I)
# "Cha.Sa. Chikitsa Sthana 18/6-8", "Cha. Sa. Sutra Sthana 7/ 6", "Cha.Su. 4/9",
# "Ca. Ci. 15/225-229", "Chikitsa Sthana 2/1/44" (with the quarter).
CHARAKA_REF_RE = re.compile(
    r"\b(?:(?:Cha|Ch|Ca|Charaka)\.?\s*(?:Sa\.|Samhita\b)?\s*,?\s*)?"
    r"(Sutra|Nidana|Vimana|Sharira|Shareera|Indriya|Chikitsa|Cikitsa|Kalpa|Siddhi)\s*Sthana\.?\s*"
    r"(\d+)\s*/\s*(?:(\d+)\s*/\s*)?(\d+)(?:\s*[-–]\s*(\d+))?"
    r"|\b(?:Cha|Ch|Ca)\.\s*(Su|Ni|Vi|Sha|Sh|In|Chi|Ci|Ka|Si)\.?\s*"
    r"(\d+)\s*/\s*(?:(\d+)\s*/\s*)?(\d+)(?:\s*[-–]\s*(\d+))?",
    re.I,
)
# Other books are cited the same way: Sushruta "Su.Sa.", Ashtanga Hridaya
# "A.H." / "A.Hr.", Ashtanga Sangraha "A.S.", Bhela "Bh.S.", Kashyapa "K.S." /
# "Ka.Sa.". A citation right after one of these is not Charaka.
OTHER_BOOK_RE = re.compile(r"\b(?:Su|A|As|Bh|Bha|K|Ka|Ha|Sha|Ma|Yo)\.\s*(?:Sa|S|H|Hr|Sam)?\.?\s*,?\s*$")
ABBREVIATIONS = {
    "su": "Sutrasthana", "ni": "Nidanasthana", "vi": "Vimanasthana", "sha": "Sharirasthana",
    "sh": "Sharirasthana", "in": "Indriyasthana", "chi": "Chikitsasthana", "ci": "Chikitsasthana",
    "ka": "Kalpasthana", "si": "Siddhisthana",
}
SINGLE_REF_TOP = 10
_STOPWORDS = set(
    "the and that this with from which have been they their there these those into when "
    "then than also such shall should would could will what whose were being other only "
    "upon after before about more most some each very over under same like even thus hence "
    "therefore said says made make does done among between through while where because".split()
)
# Elements that carry no commentary text.
DROP_XPATH = (
    ".//sup[contains(@class,'reference')] | .//span[contains(@class,'mw-editsection')]"
    " | .//div[contains(@class,'mw-references-wrap')] | .//ol[contains(@class,'references')]"
    " | .//div[contains(@class,'toc')] | .//style | .//script"
)


def section_kind(title: str) -> str | None:
    """'introduction', 'tattva_vimarsha', 'vidhi_vimarsha', 'summary', 'research' or None (skipped)."""
    if SKIPPED_RE.search(title):
        return None
    for kind, pattern in SECTION_KINDS:
        if pattern.search(title):
            return kind
    return "research"


def _text(element) -> str:
    return clean_text(" ".join(element.itertext()), drop_footnote_markers=False)


def _block_text(element) -> str:
    """One block element as text: lists as "- item" lines, tables as "a | b" rows."""
    tag = element.tag if isinstance(element.tag, str) else ""
    if tag in ("ul", "ol"):
        items = [_text(li) for li in element.xpath("./li")]
        return "\n".join(f"- {item}" for item in items if item)
    if tag == "table":
        rows = [_text(caption) for caption in element.xpath("./caption")]  # "Table 1: ..."
        for row in element.xpath(".//tr"):
            cells = [_text(cell) for cell in row.xpath("./th|./td")]
            if any(cells):
                rows.append(" | ".join(cells))
        return "\n".join(rows)
    if tag == "dl":
        return "\n".join(t for t in (_text(child) for child in element) if t)
    return _text(element)


def charaka_refs(text: str) -> list[dict]:
    """Every full citation of the Charaka Samhita, in order, without repeats."""
    refs, seen = [], set()
    for match in CHARAKA_REF_RE.finditer(text):
        if match.group(1):
            if OTHER_BOOK_RE.search(text[max(0, match.start(1) - 12):match.start(1)]):
                continue
            name, chapter, pada, start, end = match.group(1, 2, 3, 4, 5)
            sthana = normalize_sthana(name)
        else:
            name, chapter, pada, start, end = match.group(6, 7, 8, 9, 10)
            sthana = ABBREVIATIONS.get(name.lower())
        start = int(start)
        end = int(end) if end else start
        ref = {"sthana": sthana, "chapter": int(chapter), "pada": int(pada) if pada else None,
               "start": start, "end": max(start, end)}
        key = tuple(ref.values())
        if sthana and key not in seen:
            seen.add(key)
            refs.append(ref)
    return refs


def _words(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]{4,}", (text or "").lower()) if w not in _STOPWORDS]


class VerseMatcher:
    """Rank a chapter's verses by how closely their English resembles a sentence."""

    def __init__(self, verse_entries: list[dict]):
        self.entries = [e for e in verse_entries if e.get("english")]
        df = Counter(w for e in self.entries for w in set(_words(e["english"])))
        self.idf = {w: math.log((len(self.entries) + 1) / (n + 0.5)) for w, n in df.items()}
        self.vectors = [self._vector(e["english"]) for e in self.entries]

    def _vector(self, text: str) -> dict:
        counts = Counter(w for w in _words(text) if w in self.idf)
        vector = {w: (1 + math.log(n)) * self.idf[w] for w, n in counts.items()}
        norm = math.sqrt(sum(x * x for x in vector.values())) or 1.0
        return {w: x / norm for w, x in vector.items()}

    def rank(self, sentence: str, verse: int) -> int | None:
        """1 = the closest verse of the chapter; None if it lacks the verse or shares no word with it."""
        target = self._vector(sentence)
        scores = sorted(
            ((sum(x * v.get(w, 0.0) for w, x in target.items()), e) for e, v in zip(self.entries, self.vectors)),
            key=lambda pair: -pair[0],
        )
        # A sentence sharing no words with the verse is no evidence at all, whatever
        # the order of the ties.
        return next((i for i, (score, e) in enumerate(scores, start=1)
                     if e["start"] <= verse <= e["end"] and score > 0), None)


def _claim_before(text: str, position: int) -> str:
    """The sentence (or two) a reference marker closes."""
    sentences = re.split(r"(?<=[.!?])\s+|\n", text[:position].rstrip(" ."))
    return " ".join(sentences[-2:])


def _pieces(section_html: str, section_title: str):
    """(heading path, text) for each sub-topic of one <h2> section, in order."""
    root = lxml_html.fragment_fromstring(section_html, create_parent="div")
    for junk in root.xpath(DROP_XPATH):
        junk.drop_tree()

    headings = [section_title]
    blocks: list[str] = []

    def flush():
        text = "\n".join(b for b in blocks if b).strip()
        if text:
            yield " › ".join(headings), text
        blocks.clear()

    skip_below = None  # level of a verse-section sub-heading being skipped

    def keep(text):
        if skip_below is None and text and not NAVIGATION_RE.match(text):
            blocks.append(text)

    def walk(parent):
        """Blocks in order, and the loose text between them ("The medicated
        <a>ghrita</a> ...", words after a table) gathered into paragraphs."""
        nonlocal skip_below
        loose = [parent.text or ""]

        def end_loose():
            keep(clean_text(" ".join(loose), drop_footnote_markers=False))
            loose.clear()

        for element in parent:
            tag = element.tag if isinstance(element.tag, str) else ""
            if tag in INLINE_TAGS:
                loose.extend((" ".join(element.itertext()), element.tail or ""))
                continue
            end_loose()
            if tag in ("h3", "h4", "h5"):
                level = int(tag[1]) - 2  # h3 -> 1, h4 -> 2
                title = EDIT_RE.sub("", _text(element)).strip()
                if skip_below is not None and level > skip_below:
                    loose.append(element.tail or "")
                    continue  # a topic heading inside the skipped verse section
                skip_below = None
                yield from flush()
                if VERSE_SECTION_RE.search(title):
                    skip_below = level  # verses, scraped separately
                else:
                    del headings[level:]
                    headings.append(title)
            elif tag in ("div", "center", "blockquote") and element.xpath(
                    "./p|./ul|./ol|./table|./dl|./div|./blockquote|./center|./h3|./h4|./h5"):
                yield from walk(element)  # a wrapper around blocks: look inside it
            elif tag in ("p", "ul", "ol", "table", "dl", "div", "center", "blockquote", "pre"):
                keep(_block_text(element))
            elif tag == "figure":  # an image: keep its caption ("Fig.1: Extrinsic factors ...")
                for caption in element.xpath(".//figcaption"):
                    keep(_text(caption))
            loose.append(element.tail or "")
        end_loose()

    yield from walk(root)
    yield from flush()


def extract_commentary(page_html: str, verse_entries: list[dict], sthana: str | None = None,
                       chapter: int | None = None) -> list[dict]:
    """Commentary sections of one chapter page, cut into sub-topics.

    ``verse_entries``: the chapter's verses as {"start", "end", "english"}.
    """
    verses = {v for e in verse_entries for v in range(e["start"], e["end"] + 1)}
    matcher = VerseMatcher(verse_entries)
    parts = H2_RE.split(page_html)
    sections = []
    for i in range(1, len(parts), 2):
        title = EDIT_RE.sub("", clean_text(re.sub(r"<[^>]+>", "", parts[i]))).strip()
        kind = section_kind(title)
        if kind is None:
            continue
        if is_verse_section(parts[i + 1]):
            continue
        for heading, text in _pieces(parts[i + 1], SECTION_NAMES.get(kind, title)):
            text = clean_text(RAW_REF_RE.sub("", text), drop_footnote_markers=False)
            if not text:
                continue
            cited = charaka_refs(text)
            links, dropped = [], []
            for match in VERSE_REF_RE.finditer(text):
                start = int(match.group(1))
                end = int(match.group(2)) if match.group(2) else start
                ref = {"start": start, "end": end}
                if end < start or not verses.issuperset(range(start, end + 1)) or ref in links or ref in dropped:
                    continue
                if start == end:  # "[1]" may be a bibliography number typed as text
                    rank = matcher.rank(_claim_before(text, match.start()), start)
                    if rank is None or rank > SINGLE_REF_TOP:
                        dropped.append({**ref, "reason": f"sentence does not resemble verse {start} (rank {rank})"})
                        continue
                links.append(ref)
            for ref in cited:  # a full citation of this very chapter is a verse link too
                own = {"start": ref["start"], "end": ref["end"]}
                if (ref["sthana"], ref["chapter"]) == (sthana, chapter) and own not in links \
                        and verses.issuperset(range(ref["start"], ref["end"] + 1)):
                    links.append(own)
            sections.append({
                "section": kind,
                "heading": heading,
                "order": len(sections) + 1,
                "text": text,
                "verse_refs": links,
                **({"verse_refs_dropped": dropped} if dropped else {}),
                "charaka_refs": cited,
                "word_count": word_count(text),
            })
    return sections

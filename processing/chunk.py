"""Phase 2, step 3 — cut the text into chunks for search, and link verse and commentary.

    python processing/chunk.py

Reads data/processed/merged/ (verses) and data/raw/carakaonline_commentary/
(CarakaSamhitaOnline's modern commentary). Writes
data/processed/chunks/all_chunks.json and data/processed/reports/chunk_stats.json.

**Verse chunks** pack consecutive merged passages of one chapter (and one quarter
in Chikitsasthana 1-2) by English word count. CarakaOnline's section headings are
fine-grained (3,034 changes in 4,575 passages), so a heading ends a chunk only
once the chunk has TARGET_MIN words; a chunk always ends before TARGET_MAX. A
passage longer than HARD_MAX is cut at sentence ends into parts that keep its
verse range and Sanskrit. When a chunk ends for size inside one heading, the
next repeats its last passage if that is short (OVERLAP_MAX).

**Commentary chunks** pack consecutive commentary pieces of the same section kind
(Introduction, Tattva Vimarsha, Vidhi Vimarsha, research) the same way; long
pieces are cut at their own lines. Every chunk carries ``commentary_source``,
so Chakrapani's commentary can later be added as a separate voice.

**Closing lines** (the colophon that ends every chapter, "Thus, in the Section on
Therapeutics ... the third chapter ends") are not chunked: they teach nothing and
would only pollute search. They are still part of the book, so they are written
to ``closing_lines.json`` beside the chunks, to be stored and shown when browsing
a chapter — but never embedded. A handful of lines sit in the same place in the
sources yet are **not** colophons: notes that carry real instruction (Kalpasthana
4 on gathering dhamargava fruit). Those become ``note`` chunks, embedded like any
other text, so search can reach them.

**Links** between them record how they were made:

* ``explicit`` — the commentary names the verse ("[9-13]", "Cha.Sa. Sutra Sthana 13/9");
* ``cites`` — it cites a verse of another chapter;
* ``topic`` — most commentary names no verse, so each such chunk is linked to the
  verse chunk of its chapter it resembles most, if the match is clear. How clear
  is measured, not guessed: the explicit links are the answer key, and the
  thresholds are the loosest at which topic links agree with them at least
  TOPIC_PRECISION (90%) of the time. A wrong link is worse than none, since every
  commentary chunk can also be found by search on its own.

The run fails loudly if a passage or a commentary piece is left out, text is
lost, a chunk crosses a chapter or quarter, or a link points nowhere.
"""

import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scrapers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from charaka_scraper.commentary import VERSE_REF_RE, charaka_refs  # noqa: E402
from charaka_scraper.constants import STHANAS, slug  # noqa: E402

import clean  # noqa: E402

MERGED = ROOT / "data" / "processed" / "merged"
COMMENTARY = ROOT / "data" / "raw" / "carakaonline_commentary"
OUT = ROOT / "data" / "processed" / "chunks"
REPORTS = ROOT / "data" / "processed" / "reports"

TARGET_MIN = 150   # words: a heading change ends a chunk only from here on
TARGET_MAX = 350   # words: a chunk ends before passing this
HARD_MAX = 450     # words: a single passage or piece longer than this is cut
MIN_WORDS = 60     # words: a smaller last chunk joins the one before
OVERLAP_MAX = 120  # words: the longest passage repeated across a break
TOKENS_PER_WORD = 1.4
TOKEN_LIMIT = 8000
# Topic links are off for production (2026-09-22): about 1 in 10 would point to a
# loosely related verse, and only certain links are wanted. The thresholds are
# still measured and reported; switch this on to add them (pending task).
TOPIC_LINKS = False
TOPIC_PRECISION = 0.9  # a wrong link is worse than none: every commentary chunk is searchable on its own
TOPIC_MIN_EVALUATED = 30

SECTION_NAMES = {
    "introduction": "Introduction",
    "tattva_vimarsha": "Tattva Vimarsha, fundamental principles",
    "vidhi_vimarsha": "Vidhi Vimarsha, applied inferences",
    "summary": "Summary",
    "research": "Research",
}
SENTENCE_END_RE = re.compile(r"(?<=[.!?;])\s+")
# The meaning runs on across these, so a chunk does not end here: the last text
# announces what follows ("... replied as follows.", "... explained to you:"), or
# the next one starts by continuing it ("And we see with our own eyes ...").
ANNOUNCES_RE = re.compile(
    r"(:|:-|-|–|—|\bas follows|\bthe following|\bas under|\bas below|\bnamely|\bviz)\s*\.?\s*$", re.I)
CONTINUES_RE = re.compile(
    r"^\s*(And|Or|But|Also|Similarly|Further|Furthermore|Moreover|Likewise|Hence|Therefore|Besides|Again)\b")
STOPWORDS = set(
    "the and that this with from which have been they their there these those into when "
    "then than also such shall should would could will what whose were being other only "
    "upon after before about more most some each very over under same like even thus hence "
    "therefore said says made make does done among between through while where because".split()
)
LETTERS_RE = re.compile(r"[A-Za-z]")


def words(text: str) -> int:
    return clean.word_count(text)


def letters(text: str) -> int:
    return len(LETTERS_RE.findall(text or ""))


# ----------------------------------------------------------------------
# Cutting long text
# ----------------------------------------------------------------------

def announces(text: str) -> bool:
    """Ends by announcing what follows ("Case 6:", "... as below."). A table row
    ending in an empty cell ("| - | --") does not."""
    return "|" not in text and bool(ANNOUNCES_RE.search(text.strip()))


def _pieces_of(units: list[str], limit: int) -> list[str]:
    """Join consecutive units into pieces of at most ``limit`` words. A unit that
    announces the next ("Gudagata vata:") moves on with it rather than end a piece."""
    pieces, current = [], []
    for unit in units:
        if current and words(" ".join(current + [unit])) > limit:
            carried = [current.pop()] if len(current) > 1 and announces(current[-1]) else []
            pieces.append(current)
            current = carried
        current.append(unit)
    if current:
        pieces.append(current)
    return pieces


def split_sentences(text: str, limit: int = TARGET_MAX) -> list[str]:
    """Cut text at sentence ends into parts of at most ``limit`` words (a longer
    sentence is cut at words)."""
    sentences = []
    for sentence in SENTENCE_END_RE.split(text.strip()):
        tokens = sentence.split()
        while len(tokens) > limit:
            sentences.append(" ".join(tokens[:limit]))
            tokens = tokens[limit:]
        if tokens:
            sentences.append(" ".join(tokens))
    return [" ".join(p) for p in _pieces_of(sentences, limit)]


def split_evenly(text: str, parts: int) -> list[str]:
    """Cut text at sentence ends into ``parts`` pieces of about equal length."""
    if parts <= 1 or not text:
        return [text] + [""] * (parts - 1)
    sentences = [s for s in SENTENCE_END_RE.split(text.strip()) if s]
    total = sum(words(s) for s in sentences) or 1
    out, current, done = [[] for _ in range(parts)], 0, 0
    for sentence in sentences:
        out[min(parts - 1, int(done * parts / total))].append(sentence)
        done += words(sentence)
        current += 1
    return [" ".join(p) for p in out]


def split_lines(text: str, limit: int = TARGET_MAX) -> list[str]:
    """Cut commentary at its own lines (paragraphs, list items), then at sentences."""
    lines = []
    for line in text.split("\n"):
        lines.extend(split_sentences(line, limit) if words(line) > HARD_MAX else [line])
    return ["\n".join(p) for p in _pieces_of(lines, limit)]


# ----------------------------------------------------------------------
# Verse chunks
# ----------------------------------------------------------------------

def verse_units(passage: dict) -> list[dict]:
    """A passage as packing units: itself, or its parts if it is too long."""
    base = {"passage": passage, "section": passage["section"], "overlap": False}
    if passage["word_count"] <= HARD_MAX:
        return [{**base, "english": passage["english"], "english_alt": passage["english_alt"] or "",
                 "words": passage["word_count"], "part": None}]
    english_parts = split_lines(passage["english"])  # table rows and paragraphs first
    alt_parts = split_evenly(passage["english_alt"] or "", len(english_parts))
    return [
        {**base, "english": e, "english_alt": a, "words": words(e), "part": (k, len(english_parts))}
        for k, (e, a) in enumerate(zip(english_parts, alt_parts), start=1)
    ]


def pack(units: list[dict], same_heading, overlap: bool) -> list[list[dict]]:
    """Group units: break at a heading once TARGET_MIN is reached, and before
    TARGET_MAX — unless the chunk so far is under MIN_WORDS, which may then grow
    to HARD_MAX + MIN_WORDS rather than be left as a fragment."""
    groups, current, count, heading = [], [], 0, None
    for unit in units:
        new_heading = bool(unit["section"]) and not same_heading(unit["section"], heading)
        too_big = count + unit["words"] > (TARGET_MAX if count >= MIN_WORDS else HARD_MAX + MIN_WORDS)
        runs_on = bool(current) and joined(current[-1], unit)
        must_break = count + unit["words"] > HARD_MAX + MIN_WORDS
        if current and (must_break or (not runs_on and ((count >= TARGET_MIN and new_heading) or too_big))):
            if not all(u["overlap"] for u in current):
                groups.append(current)
            last = current[-1]
            carry = (overlap and not new_heading and not last["overlap"] and last["part"] is None
                     and last["words"] <= OVERLAP_MAX and len(current) > 1)
            current = [{**last, "overlap": True}] if carry else []
            count = last["words"] if carry else 0
        current.append(unit)
        count += unit["words"]
        heading = unit["section"] or heading
    if current and not all(u["overlap"] for u in current):
        groups.append(current)
    # A tiny last chunk joins the one before.
    if len(groups) > 1 and sum(u["words"] for u in groups[-1] if not u["overlap"]) < MIN_WORDS:
        tail = [u for u in groups.pop() if not u["overlap"]]
        groups[-1] = groups[-1] + tail
    return groups


def _text_of(unit: dict) -> str:
    return (unit.get("english") if "english" in unit else unit.get("text")) or ""


def joined(before: dict, after: dict) -> bool:
    """Does the meaning run on from one unit into the next (see ANNOUNCES_RE)?"""
    if before.get("part") and after.get("part") and before["passage" if "passage" in before else "piece"] is \
            after["passage" if "passage" in after else "piece"]:
        return False  # parts of one long passage are already cut at line and sentence ends
    return announces(_text_of(before)) or bool(CONTINUES_RE.match(_text_of(after)))


def _unique(items):
    seen, out = set(), []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def verse_label(start: int, end: int) -> str:
    return str(start) if start == end else f"{start}-{end}"


def make_verse_chunk(chapter: dict, group: list[dict]) -> dict:
    passages = _unique(u["passage"]["passage_id"] for u in group)
    by_id = {u["passage"]["passage_id"]: u["passage"] for u in group}
    start = min(by_id[p]["verse_start"] for p in passages)
    end = max(by_id[p]["verse_end"] for p in passages)
    pada = group[0]["passage"]["pada"]
    parts = {u["part"] for u in group if u["part"]}
    part = next(iter(parts)) if len(group) == 1 and parts else None
    place = f"{chapter['chapter_number']}.{pada}" if pada else f"{chapter['chapter_number']}"
    label = verse_label(start, end)
    english = "\n\n".join(u["english"] for u in group if u["english"])
    alt = "\n\n".join(u["english_alt"] for u in group if u["english_alt"])
    sections = _unique(u["section"] for u in group)
    title = chapter["chapter_title_english"] or chapter["chapter_title_english_alt"]
    header = (f"Charaka Samhita, {chapter['sthana']}, Chapter {chapter['chapter_number']}"
              + (f", quarter {pada}" if pada else "") + f": {title} — Verses {label}"
              + (f" (part {part[0]} of {part[1]})" if part else ""))
    embedding = "\n".join([header] + ([f"Section: {'; '.join(sections)}"] if sections else []) + ["", english]
                          + (["", "Alternative translation: " + alt] if alt else []))
    return {
        "chunk_id": (f"{chapter['chapter_slug']}{f'_p{pada}' if pada else ''}_v{start:03d}-{end:03d}"
                     + (f"_part{part[0]}" if part else "")),
        "chunk_type": "verse",
        "sthana": chapter["sthana"],
        "sthana_number": chapter["sthana_number"],
        "chapter_number": chapter["chapter_number"],
        "pada": pada,
        "chapter_title": title,
        "chapter_title_sanskrit": chapter["chapter_title_sanskrit"],
        "section": sections[0] if sections else None,
        "sections": sections,
        "verse_range": label,
        "verse_start": start,
        "verse_end": end,
        "part": {"index": part[0], "of": part[1]} if part else None,
        "citation": f"Charaka Samhita, {chapter['sthana']} {place}.{label}" + (f" (part {part[0]} of {part[1]})" if part else ""),
        "passage_ids": passages,
        "overlap_passage_id": group[0]["passage"]["passage_id"] if group[0]["overlap"] else None,
        "embedding_text": embedding,
        "english_text": english,
        "english_alt_text": alt or None,
        "sanskrit_text": "\n".join(_unique(by_id[p]["sanskrit"] for p in passages)) or None,
        "transliteration": "\n".join(_unique(by_id[p]["transliteration"] for p in passages)) or None,
        "english_sources": _unique(by_id[p]["english_source"] for p in passages),
        "sanskrit_sources": _unique(by_id[p]["sanskrit_source"] for p in passages),
        "commentary": None,
        "commentary_links": [],
        "topic_tags": [],
        "source": "charaka_samhita",
        "source_version": chapter["source_version"],
        "source_urls": _unique([chapter["sources"]["carakaonline"], chapter["sources"]["wisdomlib"],
                                chapter["sources"].get("niimh")]),
        "word_count": words(english),
        "embedding_tokens_est": round(words(embedding) * TOKENS_PER_WORD),
        "language": "english",
    }


def verse_chunks(chapter: dict) -> list[dict]:
    runs = defaultdict(list)
    for passage in chapter["passages"]:
        runs[passage["pada"]].append(passage)
    chunks = []
    for pada in sorted(runs, key=lambda p: p or 0):
        units = [u for p in runs[pada] for u in verse_units(p)]
        for group in pack(units, lambda a, b: a == b, overlap=True):
            chunks.append(make_verse_chunk(chapter, group))
    return _deduplicate_ids(chunks)


def _deduplicate_ids(chunks: list[dict]) -> list[dict]:
    seen = Counter()
    for chunk in chunks:
        seen[chunk["chunk_id"]] += 1
        if seen[chunk["chunk_id"]] > 1:
            chunk["chunk_id"] += f"_{seen[chunk['chunk_id']]}"
    return chunks


# ----------------------------------------------------------------------
# Commentary chunks
# ----------------------------------------------------------------------

def commentary_units(piece: dict) -> list[dict]:
    base = {"piece": piece, "section": piece["section"], "overlap": False, "heading": piece["heading"]}
    if piece["word_count"] <= HARD_MAX:
        return [{**base, "text": piece["text"], "words": piece["word_count"], "part": None}]
    parts = split_lines(piece["text"])
    return [{**base, "text": t, "words": words(t), "part": (k, len(parts))} for k, t in enumerate(parts, start=1)]


def commentary_chunks(record: dict, chapter: dict) -> list[dict]:
    """Pack the pieces of one chapter's commentary, one section kind at a time."""
    units = [u for piece in record["sections"] for u in commentary_units(piece)]
    runs, chunks = [], []
    for unit in units:
        if runs and runs[-1][-1]["section"] == unit["section"]:
            runs[-1].append(unit)
        else:
            runs.append([unit])
    title = chapter["chapter_title_english"] or chapter["chapter_title_english_alt"]
    for run in runs:
        # Within one section kind every sub-topic may end a chunk once it is big enough.
        for group in pack(run, lambda a, b: False, overlap=False):
            kind = group[0]["section"]
            text = "\n\n".join(u["text"] for u in group)
            headings = _unique(u["heading"] for u in group)
            # The sub-topic, or nothing when the piece sits directly under the section
            # (then the citation names the section alone).
            topics = [h.split(" › ", 1)[1] for h in headings if " › " in h]
            refs = []
            for unit in group:
                refs.extend(_refs_in(unit))
            refs = [dict(t) for t in _unique(tuple(sorted(r.items())) for r in refs)]
            explains = ", ".join(verse_label(r["start"], r["end"]) for r in refs)
            header = (f"Charaka Samhita, {chapter['sthana']}, Chapter {chapter['chapter_number']}: {title}"
                      f" — Commentary ({SECTION_NAMES.get(kind, kind)}, CarakaSamhitaOnline)")
            embedding = "\n".join([header] + ([f"Topic: {'; '.join(topics)}"] if topics else [])
                                  + ([f"Explains verses: {explains}"] if explains else []) + ["", text])
            chunks.append({
                "chunk_id": f"{chapter['chapter_slug']}_com_{kind}_{len(chunks) + 1:03d}",
                "chunk_type": "commentary",
                "commentary_source": record["commentary_source"],
                "sthana": chapter["sthana"],
                "sthana_number": chapter["sthana_number"],
                "chapter_number": chapter["chapter_number"],
                "pada": None,
                "chapter_title": title,
                "chapter_title_sanskrit": chapter["chapter_title_sanskrit"],
                "section": kind,
                "headings": headings,
                "citation": (f"CarakaSamhitaOnline commentary, {chapter['sthana']} {chapter['chapter_number']}"
                             f" — {SECTION_NAMES.get(kind, kind)}"
                             + (f": {'; '.join(topics)}" if topics else "")),
                "piece_orders": _unique(u["piece"]["order"] for u in group),
                "part": ({"index": group[0]["part"][0], "of": group[0]["part"][1]}
                         if len(group) == 1 and group[0]["part"] else None),
                "embedding_text": embedding,
                "english_text": text,
                "verse_refs": refs,
                "charaka_refs": [r for u in group for r in _citations_in(u)],
                "explains": [],
                "cites": [],
                "topic_tags": [],
                "source": "charaka_samhita",
                "source_version": chapter["source_version"],
                "source_urls": [record["url"]],
                "word_count": words(text),
                "embedding_tokens_est": round(words(embedding) * TOKENS_PER_WORD),
                "language": "english",
            })
    return chunks


def _refs_in(unit: dict) -> list[dict]:
    """The piece's verified verse links that this unit (piece or part) mentions."""
    refs = unit["piece"]["verse_refs"]
    if unit["part"] is None:
        return list(refs)
    named = {(int(m.group(1)), int(m.group(2) or m.group(1))) for m in VERSE_REF_RE.finditer(unit["text"])}
    named |= {(r["start"], r["end"]) for r in charaka_refs(unit["text"])}
    return [r for r in refs if (r["start"], r["end"]) in named]


def _citations_in(unit: dict) -> list[dict]:
    if unit["part"] is None:
        return list(unit["piece"]["charaka_refs"])
    return charaka_refs(unit["text"])


# ----------------------------------------------------------------------
# Linking
# ----------------------------------------------------------------------

def _tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]{4,}", (text or "").lower()) if w not in STOPWORDS]


class ChapterMatcher:
    """Distinctive-word similarity between a commentary chunk and the verse chunks of its chapter."""

    def __init__(self, verse_chunks: list[dict]):
        self.chunks = verse_chunks
        docs = [Counter(_tokens(c["english_text"] + " " + (c["english_alt_text"] or ""))) for c in verse_chunks]
        df = Counter(w for d in docs for w in d)
        self.idf = {w: math.log((len(docs) + 1) / (n + 0.5)) for w, n in df.items()}
        self.vectors = [self._vector(d) for d in docs]

    def _vector(self, counts: Counter) -> dict:
        v = {w: (1 + math.log(n)) * self.idf[w] for w, n in counts.items() if w in self.idf}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {w: x / norm for w, x in v.items()}

    def ranked(self, text: str) -> list[tuple[float, dict]]:
        target = self._vector(Counter(_tokens(text)))
        scores = [(sum(x * v.get(w, 0.0) for w, x in target.items()), c) for c, v in zip(self.chunks, self.vectors)]
        return sorted(scores, key=lambda pair: -pair[0])


def _verse_index(chunks: list[dict]) -> dict:
    index = defaultdict(list)
    for chunk in chunks:
        if chunk["chunk_type"] == "verse":
            for verse in range(chunk["verse_start"], chunk["verse_end"] + 1):
                index[(chunk["sthana"], chunk["chapter_number"], chunk["pada"], verse)].append(chunk["chunk_id"])
    return index


def _quarter_chapters(chunks: list[dict]) -> set:
    return {(c["sthana"], c["chapter_number"]) for c in chunks if c["chunk_type"] == "verse" and c["pada"]}


def link_explicit(chunks: list[dict]) -> None:
    index, quarters = _verse_index(chunks), _quarter_chapters(chunks)
    for chunk in (c for c in chunks if c["chunk_type"] == "commentary"):
        place = (chunk["sthana"], chunk["chapter_number"])
        if place not in quarters:  # a bare "[12]" in a chapter of quarters could be any quarter
            targets = _unique(cid for r in chunk["verse_refs"] for v in range(r["start"], r["end"] + 1)
                              for cid in index.get((*place, None, v), []))
            chunk["explains"] = [{"chunk_id": cid, "link": "explicit"} for cid in targets]
        cites = []
        for ref in chunk["charaka_refs"]:
            if (ref["sthana"], ref["chapter"]) == place:
                continue  # its own chapter: an explicit link above
            pada = ref["pada"] if (ref["sthana"], ref["chapter"]) in quarters else None
            if pada is None and (ref["sthana"], ref["chapter"]) in quarters:
                continue  # which quarter is unknown
            cites.extend(cid for v in range(ref["start"], ref["end"] + 1)
                         for cid in index.get((ref["sthana"], ref["chapter"], pada, v), []))
        chunk["cites"] = _unique(cites)


def evaluate_topic_links(chunks: list[dict], matchers: dict) -> tuple[list[dict], dict]:
    """Score every commentary chunk's best verse chunk; pick thresholds on the explicit ones."""
    scored = []
    for chunk in (c for c in chunks if c["chunk_type"] == "commentary"):
        ranking = matchers[(chunk["sthana"], chunk["chapter_number"])].ranked(chunk["english_text"])
        best, second = ranking[0], (ranking[1] if len(ranking) > 1 else (0.0, None))
        explicit = {link["chunk_id"] for link in chunk["explains"]}
        scored.append({"chunk": chunk, "best": best[1]["chunk_id"], "score": best[0],
                       "lead": best[0] - second[0], "explicit": explicit})
    answer_key = [s for s in scored if s["explicit"]]
    choice = {"score": None, "lead": None, "precision": None, "evaluated": len(answer_key), "recall": 0.0}
    if len(answer_key) < TOPIC_MIN_EVALUATED:
        return scored, choice
    best_cover = -1.0
    for score in [x / 100 for x in range(5, 61)]:
        for lead in (0.0, 0.02, 0.04, 0.06, 0.08, 0.1, 0.15):
            kept = [s for s in answer_key if s["score"] >= score and s["lead"] >= lead]
            if len(kept) < TOPIC_MIN_EVALUATED // 2:
                continue
            precision = sum(s["best"] in s["explicit"] for s in kept) / len(kept)
            cover = len(kept) / len(answer_key)
            if precision >= TOPIC_PRECISION and cover > best_cover:
                best_cover = cover
                choice = {"score": score, "lead": lead, "precision": round(precision, 3),
                          "evaluated": len(answer_key), "recall": round(cover, 3)}
    return scored, choice


def link_by_topic(scored: list[dict], choice: dict) -> None:
    if choice["score"] is None:
        return
    for s in scored:
        if not s["explicit"] and s["score"] >= choice["score"] and s["lead"] >= choice["lead"]:
            s["chunk"]["explains"] = [{"chunk_id": s["best"], "link": "topic", "score": round(s["score"], 3)}]


def link_back(chunks: list[dict]) -> None:
    by_id = {c["chunk_id"]: c for c in chunks}
    for chunk in (c for c in chunks if c["chunk_type"] == "commentary"):
        for link in chunk["explains"]:
            by_id[link["chunk_id"]]["commentary_links"].append({"chunk_id": chunk["chunk_id"], "link": link["link"]})


# ----------------------------------------------------------------------
# Checks
# ----------------------------------------------------------------------

def note_chunks(chapters: list[dict], chunks: list[dict]) -> list[dict]:
    """The lines that end a section but teach something — an editor's note on how to
    gather and store a drug, say. Unlike a colophon these are embedded, and they point
    at the verse they follow."""
    index = _verse_index(chunks)
    notes = []
    for chapter in chapters:
        for line in chapter["closing_lines"]:
            if line["kind"] != "note":
                continue
            title = chapter["chapter_title_english"] or chapter["chapter_title_english_alt"]
            place = f"{chapter['chapter_number']}.{line['pada']}" if line["pada"] else str(chapter["chapter_number"])
            label = line["label"] or ""
            numbers = [int(n) for n in re.findall(r"\d+", label)]
            start, end = (min(numbers), max(numbers)) if numbers else (0, 0)
            about = _unique(cid for verse in range(start, end + 1)
                            for cid in index.get((chapter["sthana"], chapter["chapter_number"], line["pada"], verse), []))
            text = line["english"] or line["sanskrit"]
            header = (f"Charaka Samhita, {chapter['sthana']}, Chapter {chapter['chapter_number']}"
                      + (f", quarter {line['pada']}" if line["pada"] else "") + f": {title} — Note"
                      + (f" after verse {label}" if label else ""))
            notes.append({
                "chunk_id": f"{chapter['chapter_slug']}_note_{len(notes) + 1:03d}",
                "chunk_type": "note",
                "sthana": chapter["sthana"],
                "sthana_number": chapter["sthana_number"],
                "chapter_number": chapter["chapter_number"],
                "pada": line["pada"],
                "chapter_title": title,
                "chapter_title_sanskrit": chapter["chapter_title_sanskrit"],
                "section": None,
                "sections": [],
                "verse_range": label or None,
                "verse_start": start or None,
                "verse_end": end or None,
                "part": None,
                "citation": (f"Charaka Samhita, {chapter['sthana']} {place}"
                             + (f".{label}" if label else "") + " — note"),
                "about_verses": about,
                "embedding_text": "\n".join([header, "", text]),
                "english_text": line["english"] or "",
                "english_alt_text": None,
                "sanskrit_text": line["sanskrit"] or None,
                "transliteration": None,
                "english_sources": [line["source"]] if line["english"] else [],
                "sanskrit_sources": [line["source"]] if line["sanskrit"] else [],
                "topic_tags": [],
                "source": "charaka_samhita",
                "source_version": chapter["source_version"],
                "source_urls": _unique([chapter["sources"]["carakaonline"], chapter["sources"]["wisdomlib"]]),
                "word_count": words(text),
                "embedding_tokens_est": round(words("\n".join([header, text])) * TOKENS_PER_WORD),
                "language": "english",
            })
    return notes


def closing_lines(chapters: list[dict]) -> list[dict]:
    """The colophons, for browsing and reference: stored, never embedded."""
    rows = []
    for chapter in chapters:
        for line in chapter["closing_lines"]:
            if line["kind"] == "note":
                continue  # real content, not a closing formula: it becomes a chunk instead
            place = f"{chapter['chapter_number']}.{line['pada']}" if line["pada"] else str(chapter["chapter_number"])
            rows.append({
                "closing_line_id": f"{chapter['chapter_slug']}_close_{len(rows) + 1:03d}",
                "chapter_slug": chapter["chapter_slug"],
                "sthana": chapter["sthana"], "sthana_number": chapter["sthana_number"],
                "chapter_number": chapter["chapter_number"], "pada": line["pada"],
                "chapter_title": chapter["chapter_title_english"] or chapter["chapter_title_english_alt"],
                "kind": line["kind"], "label": line["label"],
                "sanskrit": line["sanskrit"], "english": line["english"], "source": line["source"],
                "citation": f"Charaka Samhita, {chapter['sthana']} {place} — closing line",
                "source_version": chapter["source_version"],
            })
    return rows


def carry_over_tags(chunks: list[dict]) -> tuple[int, int]:
    """Keep the tags and the confirmed links of chunks whose text has not changed, so
    re-running this step never throws away the work of the steps after it
    (``tag_topics.py`` and ``link_commentary.py``).

    Links this step makes itself (``explicit``) are rebuilt from the text every run.
    A ``confirmed`` link was bought from the model, so it is carried over instead;
    ``link_commentary.py`` can also restore them from its cache without asking again.
    """
    path = OUT / "all_chunks.json"
    if not path.exists():
        return 0, 0
    before = {c["chunk_id"]: c for c in json.loads(path.read_text(encoding="utf-8"))}
    by_id = {c["chunk_id"]: c for c in chunks}
    kept = links = 0
    for chunk in chunks:
        old = before.get(chunk["chunk_id"])
        if not old or old.get("english_text") != chunk["english_text"]:
            continue
        if old.get("topic_tags") or old.get("mentions"):
            chunk["topic_tags"] = old.get("topic_tags", [])
            chunk["mentions"] = old.get("mentions", {})
            kept += 1
        for link in old.get("explains", []):
            target = by_id.get(link["chunk_id"])
            if link["link"] != "confirmed" or not target:
                continue
            # Only if the verse chunk is unchanged too: a link points at a text.
            if before.get(link["chunk_id"], {}).get("english_text") != target["english_text"]:
                continue
            chunk["explains"].append(dict(link))
            target["commentary_links"].append({"chunk_id": chunk["chunk_id"], "link": "confirmed"})
            links += 1
    return kept, links


def check(chunks: list[dict], chapters: list[dict], commentaries: list[dict]) -> list[str]:
    problems = []
    ids = Counter(c["chunk_id"] for c in chunks)
    problems += [f"duplicate chunk_id {i}" for i, n in ids.items() if n > 1]
    by_id = {c["chunk_id"]: c for c in chunks}
    covered = {p for c in chunks if c["chunk_type"] == "verse" for p in c["passage_ids"]}
    for chapter in chapters:
        for passage in chapter["passages"]:
            if passage["passage_id"] not in covered:
                problems.append(f"passage {passage['passage_id']} in no chunk")
    pieces = {(c["sthana"], c["chapter_number"], o) for c in chunks if c["chunk_type"] == "commentary" for o in c["piece_orders"]}
    for record in commentaries:
        for piece in record["sections"]:
            if (record["sthana"], record["chapter_number"], piece["order"]) not in pieces:
                problems.append(f"commentary {record['sthana']} {record['chapter_number']} piece {piece['order']} in no chunk")
    # No text lost: verse English letters = passages + the repeated overlaps; commentary letters = pieces.
    source = sum(letters(p["english"]) + letters(p["english_alt"]) for ch in chapters for p in ch["passages"])
    passages_by_id = {p["passage_id"]: p for ch in chapters for p in ch["passages"]}
    overlap = sum(letters(passages_by_id[c["overlap_passage_id"]]["english"]) + letters(passages_by_id[c["overlap_passage_id"]]["english_alt"])
                  for c in chunks if c["chunk_type"] == "verse" and c["overlap_passage_id"])
    chunked = sum(letters(c["english_text"]) + letters(c["english_alt_text"]) for c in chunks if c["chunk_type"] == "verse")
    if chunked != source + overlap:
        problems.append(f"verse English letters {chunked:,} != source {source:,} + overlap {overlap:,}")
    exported = len(closing_lines(chapters))
    lines = [l for c in chapters for l in c["closing_lines"]]
    expected = sum(1 for l in lines if l["kind"] != "note")
    if exported != expected:
        problems.append(f"{exported} closing lines exported, {expected} in the merged chapters")
    # Every note becomes a chunk, letter for letter: nothing of the book is only stored.
    note_source = sum(letters(l["english"] or l["sanskrit"]) for l in lines if l["kind"] == "note")
    note_chunked = sum(letters(c["english_text"] or c["sanskrit_text"]) for c in chunks if c["chunk_type"] == "note")
    if note_source != note_chunked:
        problems.append(f"note letters {note_chunked:,} != source {note_source:,}")
    if sum(1 for l in lines if l["kind"] == "note") != sum(1 for c in chunks if c["chunk_type"] == "note"):
        problems.append("a note line reached no chunk")
    com_source = sum(letters(p["text"]) for r in commentaries for p in r["sections"])
    com_chunked = sum(letters(c["english_text"]) for c in chunks if c["chunk_type"] == "commentary")
    if com_source != com_chunked:
        problems.append(f"commentary letters {com_chunked:,} != source {com_source:,}")
    for chunk in chunks:
        if chunk["embedding_tokens_est"] > TOKEN_LIMIT:
            problems.append(f"{chunk['chunk_id']} too long for embedding")
        if chunk["word_count"] > HARD_MAX + MIN_WORDS + OVERLAP_MAX:
            problems.append(f"{chunk['chunk_id']} has {chunk['word_count']} words")
        if chunk["chunk_type"] == "verse":
            ps = [passages_by_id[p] for p in chunk["passage_ids"]]
            if len({(p["passage_id"].rsplit("_v", 1)[0], p["pada"]) for p in ps}) > 1:
                problems.append(f"{chunk['chunk_id']} crosses a chapter or quarter")
        links = [l["chunk_id"] for l in chunk.get("explains", [])] + chunk.get("cites", []) + \
            [l["chunk_id"] for l in chunk.get("commentary_links", [])]
        problems += [f"{chunk['chunk_id']} links to missing {t}" for t in links if t not in by_id]
    return problems


# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------

def main() -> int:
    chapters, commentaries, chunks = [], [], []
    for sthana, _, count in STHANAS:
        for number in range(1, count + 1):
            name = slug(sthana, number)
            chapter = json.loads((MERGED / f"{name}.json").read_text(encoding="utf-8"))
            record = json.loads((COMMENTARY / f"{name}.json").read_text(encoding="utf-8"))
            chapters.append(chapter)
            commentaries.append(record)
            chunks.extend(verse_chunks(chapter))
            chunks.extend(commentary_chunks(record, chapter))
    chunks.extend(note_chunks(chapters, chunks))

    link_explicit(chunks)
    matchers = {}
    for chunk in chunks:
        if chunk["chunk_type"] == "verse":
            matchers.setdefault((chunk["sthana"], chunk["chapter_number"]), []).append(chunk)
    matchers = {key: ChapterMatcher(value) for key, value in matchers.items()}
    scored, choice = evaluate_topic_links(chunks, matchers)
    choice["enabled"] = TOPIC_LINKS
    if TOPIC_LINKS:
        link_by_topic(scored, choice)
    link_back(chunks)

    carried, carried_links = carry_over_tags(chunks)
    problems = check(chunks, chapters, commentaries)

    OUT.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    (OUT / "all_chunks.json").write_text(json.dumps(chunks, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    closing = closing_lines(chapters)
    (OUT / "closing_lines.json").write_text(json.dumps(closing, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    verse = [c for c in chunks if c["chunk_type"] == "verse"]
    comm = [c for c in chunks if c["chunk_type"] == "commentary"]
    notes = [c for c in chunks if c["chunk_type"] == "note"]

    def spread(values):
        values = sorted(values)
        return {"count": len(values), "min": values[0], "p10": values[len(values) // 10],
                "median": values[len(values) // 2], "p90": values[int(len(values) * 0.9)], "max": values[-1]}

    links = Counter(link["link"] for c in comm for link in c["explains"])
    stats = {
        "source_version": chapters[0]["source_version"],
        "settings": {"target_min": TARGET_MIN, "target_max": TARGET_MAX, "hard_max": HARD_MAX,
                     "min_words": MIN_WORDS, "overlap_max": OVERLAP_MAX},
        "chunks": len(chunks),
        "note_chunks": len(notes),
        "closing_lines": len(closing),
        "verse_chunks": {"words": spread([c["word_count"] for c in verse]),
                         "embedding_tokens": spread([c["embedding_tokens_est"] for c in verse]),
                         "parts_of_long_passages": sum(1 for c in verse if c["part"]),
                         "with_overlap": sum(1 for c in verse if c["overlap_passage_id"]),
                         "with_commentary": sum(1 for c in verse if c["commentary_links"])},
        "commentary_chunks": {"words": spread([c["word_count"] for c in comm]),
                              "embedding_tokens": spread([c["embedding_tokens_est"] for c in comm]),
                              "by_section": dict(Counter(c["section"] for c in comm)),
                              "explains_links": dict(links),
                              "linked_to_a_verse_chunk": sum(1 for c in comm if c["explains"]),
                              "only_chapter_level": sum(1 for c in comm if not c["explains"]),
                              "with_cross_chapter_citations": sum(1 for c in comm if c["cites"])},
        "topic_link_thresholds": choice,
        "embedding_tokens_total": sum(c["embedding_tokens_est"] for c in chunks),
        "problems": problems,
    }
    (REPORTS / "chunk_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"{len(chunks):,} chunks: {len(verse):,} verse, {len(comm):,} commentary, {len(notes)} note; "
          f"{len(closing):,} closing lines (stored, not embedded)")
    print(f"  verse words       {stats['verse_chunks']['words']}")
    print(f"  commentary words  {stats['commentary_chunks']['words']}")
    print(f"  commentary → verse links {dict(links)}; linked {stats['commentary_chunks']['linked_to_a_verse_chunk']:,}, "
          f"chapter-level only {stats['commentary_chunks']['only_chapter_level']:,}")
    print(f"  topic-link thresholds {choice}")
    print(f"  verse chunks with commentary {stats['verse_chunks']['with_commentary']:,}; "
          f"embedding tokens ≈ {stats['embedding_tokens_total']:,}")
    print(f"  tags carried over from the previous run: {carried:,}"
          + (f"; confirmed commentary links kept: {carried_links:,}" if carried_links else ""))
    print("  problems:", problems[:10] if problems else "none")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())

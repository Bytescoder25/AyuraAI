"""Finding the passages that can answer a question.

Three routes, chosen by what the question is. Each exists because the
500-question test showed the others fail at it (phase-4-feedback-plan.md §1):

1. **hybrid** — vector similarity blended with full text. The default.
2. **term filter** — when the question names something the book has a word for,
   the matched term becomes a *filter on `mentions`*, not extra words glued onto
   the embedded query. Appending them was measured and changed nothing (31% to
   30%), because a precise term is diluted by the lay phrasing around it.
3. **herb lookup** — "what is X used for". *shatavari* sits in 77 chunks, always
   inside a recipe list, never as "shatavari treats X", so similarity cannot find
   it and the tag index can: 34 chunks for *surasa*, instantly.

Every passage returned carries its citation, so an answer can always be traced.
"""

import logging
import re
from dataclasses import dataclass, field

import asyncpg

from backend.config import Settings
from backend.services.embeddings import to_pgvector

log = logging.getLogger(__name__)

# "what is X used for", "benefits of X", "X uses" - a lookup, not a question about
# a disease. These go to the tag index.
HERB_QUESTION = re.compile(
    r"\b(?:what\s+is|what\s+are|benefits?\s+of|uses?\s+of|how\s+to\s+use)\b.*?\b(?:used\s+for|for|uses|benefits)?\b",
    re.I)
STOPWORDS = set("""a an the is are was were be do does did of in on at to for from with by about as
into like through and or but if then than that this these those it its my your our their what which
who how why when where can could should would will may i me we you he she they them not no yes very
much many more most some any all each every use used using good bad best""".split())


@dataclass
class Passage:
    chunk_id: str
    citation: str
    chunk_type: str
    text: str
    sanskrit: str | None
    transliteration: str | None
    score: float
    sthana: str
    chapter_number: int
    verse_range: str | None
    topic_tags: list[str]
    route: str = "hybrid"


@dataclass
class Retrieval:
    """What came back, and how - so a complaint can be reproduced exactly."""
    passages: list[Passage]
    matched_terms: list[str] = field(default_factory=list)
    route: str = "hybrid"
    expanded_query: str = ""


# {dims} is formatted in, not bound: Postgres requires a constant type modifier.
# It comes from config, never from a request.
HYBRID_SQL = """
WITH near AS (
    SELECT chunk_id,
           1 - (embedding::halfvec({dims}) <=> $1::halfvec({dims})) AS near_score,
           NULL::real AS text_score
    FROM chunks
    WHERE embedding IS NOT NULL
    ORDER BY embedding::halfvec({dims}) <=> $1::halfvec({dims})
    LIMIT $5
), worded AS (
    SELECT chunk_id, NULL::real AS near_score,
           ts_rank(search, plainto_tsquery('english', $2)) AS text_score
    FROM chunks
    WHERE search @@ plainto_tsquery('english', $2)
    ORDER BY text_score DESC
    LIMIT $5
), blended AS (
    SELECT chunk_id,
           $3::real * coalesce(max(near_score), 0) +
           $4::real * coalesce(max(text_score), 0) AS score
    FROM (SELECT * FROM near UNION ALL SELECT * FROM worded) candidates
    GROUP BY chunk_id
)
SELECT c.chunk_id, c.citation, c.chunk_type, c.english_text, c.sanskrit_text,
       c.transliteration, c.sthana, c.chapter_number, c.verse_range, c.topic_tags, b.score
FROM blended b JOIN chunks c USING (chunk_id)
ORDER BY b.score DESC
LIMIT $6
"""

# The same blend, but only over chunks that actually name the term. This is the
# measured fix: the term constrains the candidates instead of being embedded.
TERM_SQL = """
WITH named AS (
    SELECT chunk_id FROM chunks
    WHERE mentions_flat && $7::text[] OR topic_tags && $7::text[]
), near AS (
    SELECT chunk_id,
           1 - (embedding::halfvec({dims}) <=> $1::halfvec({dims})) AS near_score,
           NULL::real AS text_score
    FROM chunks WHERE chunk_id IN (SELECT chunk_id FROM named) AND embedding IS NOT NULL
    ORDER BY embedding::halfvec({dims}) <=> $1::halfvec({dims})
    LIMIT $5
), worded AS (
    SELECT chunk_id, NULL::real AS near_score,
           ts_rank(search, plainto_tsquery('english', $2)) AS text_score
    FROM chunks
    WHERE chunk_id IN (SELECT chunk_id FROM named)
      AND search @@ plainto_tsquery('english', $2)
    ORDER BY text_score DESC
    LIMIT $5
), blended AS (
    SELECT chunk_id,
           $3::real * coalesce(max(near_score), 0) +
           $4::real * coalesce(max(text_score), 0) AS score
    FROM (SELECT * FROM near UNION ALL SELECT * FROM worded) candidates
    GROUP BY chunk_id
)
SELECT c.chunk_id, c.citation, c.chunk_type, c.english_text, c.sanskrit_text,
       c.transliteration, c.sthana, c.chapter_number, c.verse_range, c.topic_tags, b.score
FROM blended b JOIN chunks c USING (chunk_id)
ORDER BY b.score DESC
LIMIT $6
"""


def _words(question: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]+", question.lower()) if w not in STOPWORDS]


# Measured against real misspellings: "diabetis"->"diabetes" scores 0.50,
# "hairfall"->"hair fall" 0.58, "chawanprash"->"chyawanprash" 0.67, while the
# dangerous "fevar"->"fear" only reaches 0.38. 0.5 keeps the first three and
# rejects the last; a wrong term is worse than no term.
FUZZY_FLOOR = 0.5

# Words that must never drive a fuzzy match. Not stopwords - they still count for
# an *exact* match, so "cause of disease" still reaches *nidana*. The problem is
# only the near miss: these are the scaffolding of a question rather than its
# subject, and the term they land on is useless as a filter.
#
# Every one is here because it was measured over the 500 questions, with the count
# of questions it damaged:
#
#   "causes"/"caused" -> hetu ("cause")        41 questions
#   "naturally"       -> prakrita ("natural")  40
#   "health"/"healthy"-> swastha ("healthy")   18
#   "signs"           -> lakshana ("sign")      7
#   "patients"        -> rogi ("patient")       3
#   "chest"           -> chesta ("activity")    3   a false friend, not a meaning
#   "rashes"          -> rashi ("quantity")     1   likewise
#   "colds"           -> sheeta ("cold")        1   the quality, not the illness
#
# A category rule was tried first and the data refuted it: *hetu* and *prakrita*
# are `concept` and `quality` terms, but so are *nidra* (sleep), *garbha*
# (pregnancy), *viruddha* (incompatible food) and *panchamahabhuta* (the five
# elements), which are exactly the matches worth keeping. The split is not in the
# term's category, it is in whether the question word names a subject.
NEVER_FUZZY = {
    "cause", "causes", "caused", "causing",
    "natural", "naturally", "health", "healthy", "healthily", "unhealthy",
    "sign", "signs", "patient", "patients", "chest", "cold", "colds", "rash", "rashes",
}


async def match_terms(conn: asyncpg.Connection, question: str) -> list[str]:
    """What the book calls the things the question names.

    "licorice" -> yashtimadhu, "piles" -> arsha. The synonyms table is seeded from
    the vocabulary and hand-written bridges, and grows from feedback without a
    deploy - the cheapest fix in the system.
    """
    words = _words(question)
    phrases = set(words) | {" ".join(pair) for pair in zip(words, words[1:])}
    if not phrases:
        return []
    rows = await conn.fetch(
        "SELECT DISTINCT phrase, tag FROM synonyms WHERE phrase = ANY($1::text[])", list(phrases))
    direct = await conn.fetch(
        "SELECT tag FROM vocabulary WHERE tag = ANY($1::text[])", list(phrases))
    found = {r["tag"] for r in rows} | {r["tag"] for r in direct}

    # Whatever matched nothing exactly is probably a typo, or a word run together
    # ("hairfall"). Only these go to the fuzzy pass: an exactly matched word must
    # never be second-guessed.
    matched_exactly = {r["phrase"] for r in rows} | {w for w in phrases if w in
                                                     {r["tag"] for r in direct}}
    unmatched = [w for w in phrases if w not in matched_exactly and len(w) >= 5
                 and not any(part in NEVER_FUZZY for part in w.split())]
    if unmatched:
        # The last condition kills a whole class of wrong match. A single word is
        # scored against multi-word phrases too, so it can reach a phrase it is
        # simply *one of the words of*: "therapy" scores 0.57 against "leech
        # therapy", "infection" 0.56 against "urinary infection". That is not a
        # typo of the phrase, and the term it reaches has nothing to do with the
        # question - "how to treat scalp infection" went to *mutrakrichhra*, the
        # urinary one. Measured over the 500 questions: 65 picked up a term this
        # way and for 16 it decided the whole search.
        #
        # A real typo is never a word of its own phrase, so "hairfall" still
        # reaches "hair fall" and "diabetis" still reaches "diabetes". Anything
        # genuinely wanted - "reflux", "conduct" - belongs in `synonyms` as its
        # own row, where it is exact and deliberate rather than a near miss.
        near = await conn.fetch("""
            SELECT DISTINCT ON (w.word) w.word, s.tag, similarity(s.phrase, w.word) AS sim
            FROM unnest($1::text[]) AS w(word)
            JOIN synonyms s ON s.phrase % w.word
            WHERE similarity(s.phrase, w.word) >= $2
              AND NOT (w.word = ANY(string_to_array(s.phrase, ' ')))
            ORDER BY w.word, sim DESC""", unmatched, FUZZY_FLOOR)
        for row in near:
            log.info("read %r as %r (%.2f)", row["word"], row["tag"], row["sim"])
            found.add(row["tag"])
    return sorted(found)


async def retrieve(conn: asyncpg.Connection, question: str, vector: list[float],
                   settings: Settings, top: int | None = None) -> Retrieval:
    """The best passages for this question, by whichever route suits it."""
    top = top or settings.retrieve_top
    terms = await match_terms(conn, question)
    literal = to_pgvector(vector)
    dims = int(settings.embedding_dimensions)
    args = (literal, question, settings.vector_weight,
            round(1 - settings.vector_weight, 3), settings.candidate_pool, top)

    route = "hybrid"
    rows: list[asyncpg.Record] = []
    if terms:
        # Narrow to chunks that really name the term. If that is too narrow to be
        # useful, fall back rather than returning three weak passages.
        rows = await conn.fetch(TERM_SQL.format(dims=dims), *args, terms)
        route = "term-filtered"
        if len(rows) < max(3, top // 2):
            log.info("term filter %s returned %d; falling back to hybrid", terms, len(rows))
            rows, route = [], "hybrid"
    if not rows:
        rows = await conn.fetch(HYBRID_SQL.format(dims=dims), *args)

    passages = [Passage(chunk_id=r["chunk_id"], citation=r["citation"],
                        chunk_type=r["chunk_type"], text=r["english_text"],
                        sanskrit=r["sanskrit_text"], transliteration=r["transliteration"],
                        score=round(float(r["score"]), 4), sthana=r["sthana"],
                        chapter_number=r["chapter_number"], verse_range=r["verse_range"],
                        topic_tags=list(r["topic_tags"] or []), route=route)
                for r in rows]
    return Retrieval(passages=passages, matched_terms=terms, route=route,
                     expanded_query=question)


async def verse(conn: asyncpg.Connection, sthana: str, chapter: int,
                verse_number: int) -> list[Passage]:
    """One verse and the commentary linked to it, for browsing rather than asking."""
    rows = await conn.fetch("""
        SELECT c.chunk_id, c.citation, c.chunk_type, c.english_text, c.sanskrit_text,
               c.transliteration, c.sthana, c.chapter_number, c.verse_range,
               c.topic_tags, 1.0::real AS score
        FROM chunks c
        WHERE lower(c.sthana) = lower($1) AND c.chapter_number = $2
          AND c.chunk_type = 'verse' AND $3 BETWEEN c.verse_start AND c.verse_end
        UNION ALL
        SELECT k.chunk_id, k.citation, k.chunk_type, k.english_text, k.sanskrit_text,
               k.transliteration, k.sthana, k.chapter_number, k.verse_range,
               k.topic_tags, 0.9::real
        FROM chunks v
        JOIN chunk_links l ON l.to_chunk_id = v.chunk_id
        JOIN chunks k ON k.chunk_id = l.from_chunk_id
        WHERE lower(v.sthana) = lower($1) AND v.chapter_number = $2
          AND v.chunk_type = 'verse' AND $3 BETWEEN v.verse_start AND v.verse_end
        """, sthana, chapter, verse_number)
    return [Passage(chunk_id=r["chunk_id"], citation=r["citation"], chunk_type=r["chunk_type"],
                    text=r["english_text"], sanskrit=r["sanskrit_text"],
                    transliteration=r["transliteration"],
                    score=float(r["score"]), sthana=r["sthana"],
                    chapter_number=r["chapter_number"], verse_range=r["verse_range"],
                    topic_tags=list(r["topic_tags"] or []), route="browse")
            for r in rows]

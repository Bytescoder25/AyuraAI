"""The book's own shape: eight sthanas, their chapters, and what is in them.

Searching is not reading. A reader should be able to walk from "Sutrasthana" to
chapter 13 to verse 9 without knowing what to ask for. Everything here is already
in Postgres; nothing is computed that Phase 2 did not compute.
"""

from fastapi import APIRouter, HTTPException

from backend.api.deps import Conn
from backend.api.routes.chat import as_out
from backend.api.schemas.browse import ChapterOut, ChapterReadOut, SthanaOut, VerseOut

router = APIRouter(tags=["browse"])


@router.get("/browse", response_model=list[SthanaOut], summary="The eight sthanas")
async def sthanas(conn: Conn) -> list[SthanaOut]:
    rows = await conn.fetch("""
        SELECT sthana, min(sthana_number) AS number,
               count(DISTINCT chapter_number) AS chapters,
               count(*) AS verses
        FROM passages p
        JOIN (SELECT DISTINCT sthana AS s, sthana_number FROM chunks) c ON c.s = p.sthana
        GROUP BY sthana ORDER BY number""")
    return [SthanaOut(sthana=r["sthana"], number=r["number"],
                      chapters=r["chapters"], verses=r["verses"]) for r in rows]


@router.get("/browse/{sthana}", response_model=list[ChapterOut],
            summary="The chapters of one sthana")
async def chapters(conn: Conn, sthana: str) -> list[ChapterOut]:
    rows = await conn.fetch("""
        SELECT p.chapter_number AS chapter,
               max(c.chapter_title) AS title,
               max(c.chapter_title_sanskrit) AS title_sanskrit,
               -- count the passages, not the join: one chapter has many chunks,
               -- and count(*) was reporting 1,539 entries for 140 verses.
               count(DISTINCT p.passage_id) AS verses,
               min(p.verse_start) AS first_verse,
               max(p.verse_end) AS last_verse
        FROM passages p
        LEFT JOIN chunks c ON lower(c.sthana) = lower(p.sthana)
                          AND c.chapter_number = p.chapter_number
                          AND c.chunk_type = 'verse'
        WHERE lower(p.sthana) = lower($1)
        GROUP BY p.chapter_number ORDER BY p.chapter_number""", sthana)
    if not rows:
        raise HTTPException(404, f"No sthana called {sthana!r}")
    return [ChapterOut(**dict(r)) for r in rows]


@router.get("/browse/{sthana}/{chapter}", response_model=ChapterReadOut,
            summary="Read a whole chapter")
async def chapter(conn: Conn, sthana: str, chapter: int) -> ChapterReadOut:
    """The chapter as a reader wants it: verses in order with both translations
    and the Sanskrit, the colophon that closes it, and the commentary on it."""
    verses = await conn.fetch("""
        SELECT passage_id, verse_start, verse_end, pada, section,
               sanskrit, transliteration, english, english_alt
        FROM passages WHERE lower(sthana) = lower($1) AND chapter_number = $2
        ORDER BY pada NULLS FIRST, verse_start""", sthana, chapter)
    if not verses:
        raise HTTPException(404, f"No chapter {chapter} in {sthana!r}")
    heading = await conn.fetchrow("""
        SELECT chapter_title, chapter_title_sanskrit FROM chunks
        WHERE lower(sthana) = lower($1) AND chapter_number = $2 LIMIT 1""", sthana, chapter)
    closing = await conn.fetch("""
        SELECT kind, label, sanskrit, english, citation FROM closing_lines
        WHERE lower(sthana) = lower($1) AND chapter_number = $2""", sthana, chapter)
    commentary = await conn.fetch("""
        SELECT chunk_id, citation, chunk_type, english_text, sanskrit_text, transliteration,
               sthana, chapter_number, verse_range, topic_tags, 1.0::real AS score
        FROM chunks WHERE lower(sthana) = lower($1) AND chapter_number = $2
          AND chunk_type = 'commentary' ORDER BY chunk_id""", sthana, chapter)

    from backend.rag.retriever import Passage
    return ChapterReadOut(
        sthana=verses[0]["passage_id"].split("_ch")[0].title(), chapter=chapter,
        title=heading["chapter_title"] if heading else None,
        title_sanskrit=heading["chapter_title_sanskrit"] if heading else None,
        verses=[VerseOut(**dict(v)) for v in verses],
        closing_lines=[dict(c) for c in closing],
        commentary=[as_out(Passage(chunk_id=r["chunk_id"], citation=r["citation"],
                                   chunk_type=r["chunk_type"], text=r["english_text"],
                                   sanskrit=r["sanskrit_text"],
                                   transliteration=r["transliteration"],
                                   score=1.0, sthana=r["sthana"],
                                   chapter_number=r["chapter_number"],
                                   verse_range=r["verse_range"],
                                   topic_tags=list(r["topic_tags"] or [])))
                    for r in commentary])

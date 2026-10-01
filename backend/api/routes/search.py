"""Finding passages, without asking the model to write anything.

Cheaper and faster than /ask, and the honest thing to offer a reader who wants the
text itself rather than a summary of it.
"""

from fastapi import APIRouter, HTTPException, Query

from backend.api.deps import Config, Conn
from backend.api.routes.chat import as_out
from backend.api.schemas.search import SearchResponse, VerseResponse
from backend.rag import retriever
from backend.services.embeddings import EmbeddingError, embed_query

router = APIRouter(tags=["search"])


@router.get("/search", response_model=SearchResponse, summary="Search the text")
async def search(conn: Conn, settings: Config,
                 q: str = Query(min_length=2, max_length=500),
                 top: int = Query(default=8, ge=1, le=20)) -> SearchResponse:
    try:
        vector = await embed_query(q, settings)
    except EmbeddingError as error:
        raise HTTPException(503, str(error)) from error
    found = await retriever.retrieve(conn, q, vector, settings, top=top)
    return SearchResponse(query=q, matched_terms=found.matched_terms, route=found.route,
                          passages=[as_out(p) for p in found.passages])


@router.get("/verse/{sthana}/{chapter}/{verse}", response_model=VerseResponse,
            summary="One verse and its commentary")
async def verse(conn: Conn, sthana: str, chapter: int, verse: int) -> VerseResponse:
    """Browse rather than ask: the verse, plus any commentary linked to it.

    Only 537 links are certain (the commentary names the verse), so most verses
    come back alone. That is honest: a guessed link would be worse than none.
    """
    passages = await retriever.verse(conn, sthana, chapter, verse)
    if not passages:
        raise HTTPException(404, f"No verse {verse} in {sthana} chapter {chapter}")
    return VerseResponse(sthana=sthana, chapter=chapter, verse=verse,
                         passages=[as_out(p) for p in passages])

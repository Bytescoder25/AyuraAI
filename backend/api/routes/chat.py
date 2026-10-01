"""Asking a question and getting an answer that cites the text."""

import logging

from fastapi import APIRouter, HTTPException

from backend.api.deps import Config, Conn
from backend.api.schemas.chat import AskRequest, AskResponse
from backend.api.schemas.common import PassageOut
from backend.rag import pipeline
from backend.services.embeddings import EmbeddingError
from backend.services.llm import AnswerError

log = logging.getLogger(__name__)
router = APIRouter(tags=["ask"])


def as_out(passage) -> PassageOut:
    return PassageOut(chunk_id=passage.chunk_id, citation=passage.citation,
                      kind=passage.chunk_type, sthana=passage.sthana,
                      chapter=passage.chapter_number, verse_range=passage.verse_range,
                      text=passage.text, score=passage.score, tags=passage.topic_tags)


@router.post("/ask", response_model=AskResponse, summary="Ask the Charaka Samhita")
async def ask(request: AskRequest, conn: Conn, settings: Config) -> AskResponse:
    """Answer from the text, citing it.

    The answer is always logged, with the passages it was given, so that a reader
    who says "this is wrong" can be checked rather than guessed at.
    """
    try:
        result = await pipeline.answer_question(
            conn, request.question.strip(), settings,
            user_ref=request.user_ref, top=request.top)
    except EmbeddingError as error:
        raise HTTPException(503, f"Could not understand the question right now: {error}") from error
    except AnswerError as error:
        raise HTTPException(503, f"Could not write an answer right now: {error}") from error

    return AskResponse(
        answer_id=result.answer_id, question=result.question, answer=result.answer,
        citations=result.citations, passages=[as_out(p) for p in result.passages],
        matched_terms=result.matched_terms, route=result.route,
        grounded=result.grounded, latency_ms=result.latency_ms)

"""Asking a question and getting an answer that cites the text."""

import json
import logging

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from backend.api.deps import Config, Conn
from backend.api.deps_auth import MaybeUser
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
                      text=passage.text, sanskrit=passage.sanskrit,
                      transliteration=passage.transliteration,
                      score=passage.score, tags=passage.topic_tags)


@router.post("/chat", response_model=AskResponse, summary="Ask the Charaka Samhita")
async def ask(request: AskRequest, conn: Conn, settings: Config,
              user: MaybeUser) -> AskResponse:
    """Answer from the text, citing it.

    The answer is always logged, with the passages it was given, so that a reader
    who says "this is wrong" can be checked rather than guessed at.
    """
    try:
        result = await pipeline.answer_question(
            conn, request.question.strip(), settings,
            user_ref=request.user_ref, top=request.top)
        # A signed-in reader keeps their conversation; everyone else is answered
        # exactly the same way and nothing about them is stored.
        session_uuid = await pipeline.remember(
            conn, user["user_id"], request.session_uuid, request.question.strip(), result
        ) if user else None
    except EmbeddingError as error:
        raise HTTPException(503, f"Could not understand the question right now: {error}") from error
    except AnswerError as error:
        raise HTTPException(503, f"Could not write an answer right now: {error}") from error

    return AskResponse(
        answer_id=result.answer_id, question=result.question, answer=result.answer,
        citations=result.citations, passages=[as_out(p) for p in result.passages],
        matched_terms=result.matched_terms, route=result.route,
        grounded=result.grounded, latency_ms=result.latency_ms,
        session_uuid=session_uuid)


@router.post("/chat/stream", summary="Ask, and read the answer as it is written")
async def chat_stream(request: AskRequest, conn: Conn, settings: Config) -> StreamingResponse:
    """Server-sent events: the passages first, then the answer a piece at a time.

    The passages arrive before the first word, so a reader can see what the answer
    will be built from while it is being built. The final `done` event carries the
    answer after citation repair, plus the `answer_id` needed to report it.
    """
    async def events():
        try:
            async for item in pipeline.stream_answer(
                    conn, request.question.strip(), settings,
                    user_ref=request.user_ref, top=request.top):
                yield f"event: {item['event']}\ndata: {json.dumps(item['data'])}\n\n"
        except (EmbeddingError, AnswerError) as error:
            log.warning("stream failed: %s", error)
            yield f"event: error\ndata: {json.dumps({'detail': str(error)})}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream", headers={
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",      # nginx must not hold the pieces back
    })

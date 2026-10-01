"""Reporting a bad answer, and what happens to it."""

import logging

from fastapi import APIRouter, HTTPException

from backend.api.deps import Conn
from backend.api.schemas.feedback import FeedbackRequest, FeedbackResponse

log = logging.getLogger(__name__)
router = APIRouter(tags=["feedback"])


@router.post("/feedback", response_model=FeedbackResponse, summary="Report an answer")
async def leave_feedback(request: FeedbackRequest, conn: Conn) -> FeedbackResponse:
    """Record what a reader says about an answer.

    The row points at `answers_log`, which holds the question, the passages that
    were retrieved and the answer given — everything needed to decide whether the
    reader is right, mostly without a human (phase-4-feedback-plan.md §4).
    """
    if request.answer_id is not None:
        known = await conn.fetchval(
            "SELECT 1 FROM answers_log WHERE answer_id = $1", request.answer_id)
        if not known:
            raise HTTPException(404, f"No answer {request.answer_id} to report")
    feedback_id = await conn.fetchval("""
        INSERT INTO feedback (answer_id, verdict, comment) VALUES ($1,$2,$3)
        RETURNING feedback_id""", request.answer_id, request.verdict, request.comment)
    log.info("feedback %s on answer %s: %s", feedback_id, request.answer_id, request.verdict)
    return FeedbackResponse(feedback_id=feedback_id, status="new")

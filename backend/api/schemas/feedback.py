"""Telling us an answer was wrong — the first step of the loop."""

from pydantic import BaseModel, Field


class FeedbackRequest(BaseModel):
    answer_id: int | None = Field(default=None, description="from the answer you are reporting")
    verdict: str = Field(pattern="^(good|bad|unsure)$")
    comment: str | None = Field(default=None, max_length=2000,
                                examples=["it quoted the wrong verse for licorice"])


class FeedbackResponse(BaseModel):
    feedback_id: int
    status: str
    thanks: str = "Recorded. This becomes a test case, so it cannot regress."

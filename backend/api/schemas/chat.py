"""Asking a question, and what comes back."""

from pydantic import BaseModel, Field

from backend.api.schemas.common import PassageOut


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=1000,
                          examples=["what does ayurveda say about fever"])
    top: int | None = Field(default=None, ge=1, le=20,
                            description="passages to retrieve; the measured default is 8")
    user_ref: str | None = Field(default=None, max_length=100,
                                 description="whatever identifies a session, for the log")
    session_uuid: str | None = Field(default=None,
                                     description="continue this conversation; signed-in readers only")


class AskResponse(BaseModel):
    answer_id: int | None = Field(description="quote this when reporting a bad answer")
    question: str
    answer: str
    citations: list[str] = Field(description="the passages the answer actually cited")
    passages: list[PassageOut] = Field(description="everything it was given, so it can be checked")
    matched_terms: list[str] = Field(description="what the book calls the things you asked about")
    route: str = Field(description="hybrid, term-filtered or browse")
    grounded: bool = Field(description="false when the answer cited nothing it was given")
    latency_ms: int
    session_uuid: str | None = Field(default=None,
                                     description="the conversation this was kept in, if signed in")

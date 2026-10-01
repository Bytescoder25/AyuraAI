"""Searching without asking the model to write anything."""

from pydantic import BaseModel, Field

from backend.api.schemas.common import PassageOut


class SearchResponse(BaseModel):
    query: str
    matched_terms: list[str]
    route: str
    passages: list[PassageOut]


class VerseResponse(BaseModel):
    sthana: str
    chapter: int
    verse: int
    passages: list[PassageOut] = Field(description="the verse, then any commentary linked to it")

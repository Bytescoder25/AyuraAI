"""What the API promises to return. Shared shapes live here."""

from pydantic import BaseModel, Field


class PassageOut(BaseModel):
    """A passage, always with the citation that lets a reader check it."""
    chunk_id: str
    citation: str
    kind: str = Field(description="verse, commentary or note")
    sthana: str
    chapter: int
    verse_range: str | None = None
    text: str
    # The Sanskrit of the verse, so a reader can see the original rather than only
    # a translation of it. Commentary has none; it is modern English.
    sanskrit: str | None = None
    transliteration: str | None = None
    score: float
    tags: list[str] = []


class Problem(BaseModel):
    """One shape for every error, so clients need one branch, not many."""
    detail: str
    kind: str = "error"

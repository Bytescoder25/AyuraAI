"""Walking the book, rather than searching it."""

from pydantic import BaseModel, Field

from backend.api.schemas.common import PassageOut


class SthanaOut(BaseModel):
    sthana: str
    number: int = Field(description="1 to 8, in the order the book is arranged")
    chapters: int
    verses: int


class ChapterOut(BaseModel):
    chapter: int
    title: str | None
    title_sanskrit: str | None
    verses: int
    first_verse: int
    last_verse: int


class VerseOut(BaseModel):
    passage_id: str
    verse_start: int
    verse_end: int
    pada: int | None = Field(default=None, description="quarter, only Chikitsasthana 1-2")
    section: str | None
    sanskrit: str | None
    transliteration: str | None
    english: str | None
    english_alt: str | None = Field(default=None, description="the second translation")


class ChapterReadOut(BaseModel):
    sthana: str
    chapter: int
    title: str | None
    title_sanskrit: str | None
    verses: list[VerseOut]
    closing_lines: list[dict] = Field(description="the colophon that ends the chapter")
    commentary: list[PassageOut] = Field(description="the modern commentary on this chapter")

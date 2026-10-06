"""Conversations kept, and verses starred."""

from pydantic import BaseModel, Field


class SessionOut(BaseModel):
    session_uuid: str
    title: str | None
    created_at: str
    updated_at: str
    messages: int


class MessageOut(BaseModel):
    role: str
    content: str
    citations: list[str] = []
    answer_id: int | None = None
    created_at: str


class SessionDetail(BaseModel):
    session_uuid: str
    title: str | None
    messages: list[MessageOut]


class FavoriteRequest(BaseModel):
    chunk_id: str | None = Field(default=None, description="a passage of the text")
    answer_id: int | None = Field(default=None, description="an answer you were given")
    note: str | None = Field(default=None, max_length=1000)


class FavoriteOut(BaseModel):
    favorite_id: int
    kind: str
    note: str | None
    created_at: str
    citation: str | None = None
    text: str | None = None
    sanskrit: str | None = None
    tags: list[str] = []

"""A reader's own things: their conversations, and what they have starred.

Everything here requires signing in, and everything is scoped to the signed-in
reader by the query itself — never by a parameter the caller supplies. That is
what stops one reader reading another's history.
"""

import logging

from fastapi import APIRouter, HTTPException

from backend.api.deps import Conn
from backend.api.deps_auth import RequiredUser
from backend.api.schemas.account import (
    FavoriteOut, FavoriteRequest, MessageOut, SessionDetail, SessionOut)

log = logging.getLogger(__name__)
router = APIRouter(tags=["my account"])


# ----------------------------------------------------------------- history

@router.get("/history", response_model=list[SessionOut], summary="My conversations")
async def history(user: RequiredUser, conn: Conn, limit: int = 50) -> list[SessionOut]:
    rows = await conn.fetch("""
        SELECT s.session_uuid, s.title, s.created_at, s.updated_at,
               count(m.message_id) AS messages
        FROM chat_sessions s LEFT JOIN chat_messages m USING (session_id)
        WHERE s.user_id = $1
        GROUP BY s.session_id ORDER BY s.updated_at DESC LIMIT $2""",
        user["user_id"], limit)
    return [SessionOut(session_uuid=str(r["session_uuid"]), title=r["title"],
                       created_at=r["created_at"].isoformat(),
                       updated_at=r["updated_at"].isoformat(),
                       messages=r["messages"]) for r in rows]


@router.get("/history/{session_uuid}", response_model=SessionDetail,
            summary="One conversation")
async def session(user: RequiredUser, conn: Conn, session_uuid: str) -> SessionDetail:
    row = await conn.fetchrow(
        "SELECT session_id, session_uuid, title FROM chat_sessions"
        " WHERE session_uuid = $1 AND user_id = $2", session_uuid, user["user_id"])
    if not row:
        raise HTTPException(404, "No such conversation.")
    messages = await conn.fetch(
        "SELECT role, content, citations, answer_id, created_at FROM chat_messages"
        " WHERE session_id = $1 ORDER BY created_at", row["session_id"])
    return SessionDetail(
        session_uuid=str(row["session_uuid"]), title=row["title"],
        messages=[MessageOut(role=m["role"], content=m["content"],
                             citations=list(m["citations"] or []),
                             answer_id=m["answer_id"],
                             created_at=m["created_at"].isoformat()) for m in messages])


@router.delete("/history/{session_uuid}", status_code=204, summary="Forget a conversation")
async def forget(user: RequiredUser, conn: Conn, session_uuid: str) -> None:
    deleted = await conn.execute(
        "DELETE FROM chat_sessions WHERE session_uuid = $1 AND user_id = $2",
        session_uuid, user["user_id"])
    if deleted.endswith("0"):
        raise HTTPException(404, "No such conversation.")


# ----------------------------------------------------------------- favourites

@router.get("/favorites", response_model=list[FavoriteOut], summary="What I have starred")
async def favorites(user: RequiredUser, conn: Conn) -> list[FavoriteOut]:
    rows = await conn.fetch("""
        SELECT f.favorite_id, f.kind, f.note, f.created_at,
               coalesce(c.citation, 'Answer of ' || to_char(a.asked_at, 'DD Mon YYYY')) AS citation,
               coalesce(c.english_text, a.answer) AS text,
               c.sanskrit_text AS sanskrit, c.topic_tags AS tags
        FROM favorites f
        LEFT JOIN chunks c ON c.chunk_id = f.chunk_id
        LEFT JOIN answers_log a ON a.answer_id = f.answer_id
        WHERE f.user_id = $1 ORDER BY f.created_at DESC""", user["user_id"])
    return [FavoriteOut(favorite_id=r["favorite_id"], kind=r["kind"], note=r["note"],
                        created_at=r["created_at"].isoformat(), citation=r["citation"],
                        text=r["text"], sanskrit=r["sanskrit"],
                        tags=list(r["tags"] or [])) for r in rows]


@router.post("/favorites", response_model=FavoriteOut, status_code=201, summary="Star something")
async def add_favorite(user: RequiredUser, conn: Conn, request: FavoriteRequest) -> FavoriteOut:
    if bool(request.chunk_id) == bool(request.answer_id):
        raise HTTPException(422, "Star either a passage or an answer, not both.")
    kind = "chunk" if request.chunk_id else "answer"
    try:
        row = await conn.fetchrow("""
            INSERT INTO favorites (user_id, kind, chunk_id, answer_id, note)
            VALUES ($1,$2,$3,$4,$5)
            ON CONFLICT (user_id, chunk_id, answer_id) DO UPDATE SET note = EXCLUDED.note
            RETURNING favorite_id, kind, note, created_at""",
            user["user_id"], kind, request.chunk_id, request.answer_id, request.note)
    except Exception as error:   # a chunk_id that does not exist
        raise HTTPException(404, "There is no such passage or answer.") from error
    return FavoriteOut(favorite_id=row["favorite_id"], kind=row["kind"], note=row["note"],
                       created_at=row["created_at"].isoformat())


@router.delete("/favorites/{favorite_id}", status_code=204, summary="Unstar")
async def remove_favorite(user: RequiredUser, conn: Conn, favorite_id: int) -> None:
    deleted = await conn.execute(
        "DELETE FROM favorites WHERE favorite_id = $1 AND user_id = $2",
        favorite_id, user["user_id"])
    if deleted.endswith("0"):
        raise HTTPException(404, "That was not starred.")

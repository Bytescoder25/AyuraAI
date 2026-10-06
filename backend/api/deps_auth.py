"""Who is asking.

Two dependencies, because most of this site needs no account:

* `MaybeUser` - a reader, or None. Reading and asking work either way.
* `RequiredUser` - a reader, or 401. Only history and favourites need it.
"""

from typing import Annotated

import asyncpg
from fastapi import Depends, HTTPException, Request

from backend.api.deps import Config, Conn
from backend.services import auth


async def maybe_user(request: Request, conn: Conn, settings: Config) -> dict | None:
    token = request.cookies.get(auth.COOKIE)
    if not token:
        return None
    try:
        user_id = auth.read_token(token, settings)
    except auth.AuthError:
        return None          # an expired cookie is not an error while browsing
    row = await conn.fetchrow(
        "SELECT user_id, email, display_name, created_at FROM users"
        " WHERE user_id = $1 AND is_active", user_id)
    return dict(row) if row else None


async def required_user(user: Annotated[dict | None, Depends(maybe_user)]) -> dict:
    if not user:
        raise HTTPException(401, "Please sign in to see this.")
    return user


MaybeUser = Annotated[dict | None, Depends(maybe_user)]
RequiredUser = Annotated[dict, Depends(required_user)]

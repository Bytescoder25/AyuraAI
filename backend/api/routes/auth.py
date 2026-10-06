"""Accounts: register, sign in, sign out, and who am I.

The token goes into an httpOnly cookie. A script on the page cannot read it, which
is the point; a header-based token in localStorage is readable by anything that
manages to run on the page.
"""

import logging

from fastapi import APIRouter, HTTPException, Response

from backend.api.deps import Config, Conn
from backend.api.deps_auth import MaybeUser, RequiredUser
from backend.api.schemas.auth import LoginRequest, RegisterRequest, UserOut
from backend.services import auth

log = logging.getLogger(__name__)
router = APIRouter(prefix="/auth", tags=["accounts"])


def as_user(row: dict) -> UserOut:
    return UserOut(user_id=row["user_id"], email=row["email"],
                   display_name=row["display_name"],
                   created_at=row["created_at"].isoformat())


def set_cookie(response: Response, token: str, settings) -> None:
    response.set_cookie(
        auth.COOKIE, token,
        max_age=settings.session_days * 86400,
        httponly=True,                 # a script on the page cannot read it
        samesite="lax",                # not sent from another site
        secure=settings.cookie_secure, # HTTPS only, wherever there is HTTPS
        path="/")


@router.post("/register", response_model=UserOut, status_code=201, summary="Create an account")
async def register(request: RegisterRequest, response: Response,
                   conn: Conn, settings: Config) -> UserOut:
    problem = auth.password_problem(request.password)
    if problem:
        raise HTTPException(422, problem)

    email = request.email.lower().strip()
    if await conn.fetchval("SELECT 1 FROM users WHERE lower(email) = $1", email):
        # Says the address is taken, which it must to be usable. Sign-in does not
        # say which half was wrong; that is the one that matters.
        raise HTTPException(409, "There is already an account with that email.")

    row = await conn.fetchrow("""
        INSERT INTO users (email, password_hash, display_name) VALUES ($1,$2,$3)
        RETURNING user_id, email, display_name, created_at""",
        email, auth.hash_password(request.password), request.display_name)
    set_cookie(response, auth.make_token(row["user_id"], settings), settings)
    log.info("account created: user %s", row["user_id"])
    return as_user(dict(row))


@router.post("/login", response_model=UserOut, summary="Sign in")
async def login(request: LoginRequest, response: Response,
                conn: Conn, settings: Config) -> UserOut:
    row = await conn.fetchrow(
        "SELECT user_id, email, display_name, created_at, password_hash, is_active"
        " FROM users WHERE lower(email) = $1", request.email.lower().strip())

    # The same answer whether the address is unknown or the password is wrong,
    # and the password is checked either way so the timing does not differ.
    stored = row["password_hash"] if row else auth.hash_password("not-a-real-password")
    if not auth.check_password(request.password, stored) or not row or not row["is_active"]:
        raise HTTPException(401, "That email and password do not match.")

    await conn.execute("UPDATE users SET last_seen_at = now() WHERE user_id = $1", row["user_id"])
    set_cookie(response, auth.make_token(row["user_id"], settings), settings)
    return as_user(dict(row))


@router.post("/logout", status_code=204, summary="Sign out")
async def logout(response: Response) -> None:
    response.delete_cookie(auth.COOKIE, path="/")


@router.get("/me", response_model=UserOut | None, summary="Who am I")
async def me(user: MaybeUser) -> UserOut | None:
    """None rather than 401: the page asks this on load, and not being signed in
    is an ordinary state, not an error."""
    return as_user(user) if user else None


@router.delete("/me", status_code=204, summary="Delete my account")
async def delete_me(user: RequiredUser, response: Response, conn: Conn) -> None:
    """Everything of theirs goes with it — sessions, messages, favourites — by
    the cascades in the schema. Their questions stay in answers_log with the
    link to them removed, because the measurements are about the system."""
    await conn.execute("DELETE FROM users WHERE user_id = $1", user["user_id"])
    response.delete_cookie(auth.COOKIE, path="/")
    log.info("account deleted: user %s", user["user_id"])

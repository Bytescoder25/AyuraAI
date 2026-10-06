"""Passwords and tokens.

Two rules this file exists to keep:

1. **A plain password is never stored, logged, or returned.** It is hashed with
   scrypt — salted, slow by design — from the standard library, so there is no
   dependency to fall behind on security fixes.
2. **A token says who, and until when, and nothing else.** No name, no email, no
   role: anything in a token is readable by whoever holds it.

The token travels in an httpOnly cookie rather than a header, so a cross-site
script cannot read it. That is the only reason to prefer a cookie here.
"""

import hashlib
import hmac
import logging
import secrets
from datetime import UTC, datetime, timedelta

import jwt

from backend.config import Settings

log = logging.getLogger(__name__)

SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1, "dklen": 32}   # ~100ms, deliberately slow
COOKIE = "ayura_session"
ALGORITHM = "HS256"


class AuthError(Exception):
    """The credentials are wrong, or the token is not usable."""


def hash_password(password: str) -> str:
    """salt$hash, both hex. The salt is new for every password."""
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(password.encode(), salt=salt, **SCRYPT)
    return f"{salt.hex()}${derived.hex()}"


def check_password(password: str, stored: str) -> bool:
    """Constant-time, so a wrong password cannot be found a character at a time."""
    try:
        salt_hex, hash_hex = stored.split("$", 1)
        derived = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), **SCRYPT)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(derived.hex(), hash_hex)


def make_token(user_id: int, settings: Settings) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {"sub": str(user_id), "iat": now,
         "exp": now + timedelta(days=settings.session_days)},
        settings.jwt_secret, algorithm=ALGORITHM)


def read_token(token: str, settings: Settings) -> int:
    """The user id in a token, or AuthError. Expiry is enforced by the library."""
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[ALGORITHM])
        return int(payload["sub"])
    except jwt.ExpiredSignatureError as error:
        raise AuthError("Your session has expired. Please sign in again.") from error
    except (jwt.InvalidTokenError, KeyError, ValueError) as error:
        raise AuthError("That session is not valid.") from error


def password_problem(password: str) -> str | None:
    """Why this password will not do, or None.

    Length does more for safety than a zoo of character rules, which mostly teach
    people to write Password1! and reuse it everywhere.
    """
    if len(password) < 10:
        return "Use at least 10 characters."
    if password.lower() in {"password12", "1234567890", "qwertyuiop", "ayurveda12"}:
        return "That password is too easy to guess."
    return None

"""Signing in, and what comes back. A password only ever travels inwards."""

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=200)
    display_name: str | None = Field(default=None, max_length=80)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


class UserOut(BaseModel):
    """What a reader may see about themselves. Never the hash."""
    user_id: int
    email: str
    display_name: str | None
    created_at: str

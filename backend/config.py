"""Settings, read once from the environment.

Everything the service needs is here rather than scattered through the code, so
the answer to "what does this deployment actually do" is one file. Values come
from `.env` (git-ignored) or real environment variables, which win.
"""

import re
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", env_file_encoding="utf-8",
                                      extra="ignore", case_sensitive=False)

    # --- what we talk to
    database_url: str = Field(..., description="Postgres, with or without SQLAlchemy's +driver")
    openai_api_key: str = Field(..., description="embeddings and answers")

    # --- models. The embedding model must match what the chunks were embedded
    # with: a query embedded by a different model lands nowhere near them.
    embedding_model: str = "text-embedding-3-large"
    embedding_dimensions: int = 3072
    answer_model: str = "gpt-4o-mini"

    # --- retrieval, from what the 500-question test measured
    retrieve_top: int = 8          # 3 passages answered 19%, 8 answered 28%
    candidate_pool: int = 40       # how deep each half of the hybrid search looks
    vector_weight: float = 0.7     # the rest goes to full text
    max_answer_passages: int = 8

    # Caching the answer to a repeated question. Measured over 1,239 logged
    # answers: one costs about $0.0009 and 6.6 seconds, nearly all of it the
    # single model call, and a reference text gives the same answer every time.
    # A hit is a database lookup instead.
    # Which prompt serves. `prompts.VERSIONS` holds every one that has ever
    # served traffic, so a revert is this setting rather than an edit - and the
    # answer cache keys on the prompt text, so switching orphans the old answers
    # instead of serving them under the new name.
    prompt_version: str = "v2"

    cache_answers: bool = True
    cache_days: int = 30           # after this an entry is re-earned, not served

    # --- accounts
    # A token is signed with this; change it and every session ends. There is no
    # default on purpose: a shared default secret is the same as no secret.
    jwt_secret: str = Field(..., description="a long random string, from .env")
    session_days: int = 30
    cookie_secure: bool = False      # true wherever the site is served over HTTPS

    # --- service
    app_name: str = "Ayura — Charaka Samhita RAG"
    environment: str = "local"
    cors_origins: list[str] = ["http://localhost:3000"]
    db_pool_min: int = 2
    db_pool_max: int = 10
    request_timeout: int = 60
    rate_limit_per_minute: int = 30

    @field_validator("database_url")
    @classmethod
    def plain_postgres_url(cls, value: str) -> str:
        """asyncpg wants postgresql://, not SQLAlchemy's postgresql+asyncpg://."""
        return re.sub(r"^postgresql\+\w+://", "postgresql://", value)

    @property
    def is_local(self) -> bool:
        return self.environment == "local"

    def production_problems(self) -> list[str]:
        """Settings that are safe locally and wrong in production.

        Every one of these fails **silently**, which is why the service refuses to
        start rather than warning. Wrong CORS and the browser blocks every call
        with no server-side error. `cookie_secure` left false and sessions go out
        over HTTPS without the Secure flag, which nothing reports. A test rate
        limit and the limiter is decoration. None of it raises, so none of it gets
        noticed until it matters.
        """
        if self.is_local:
            return []
        problems = []

        if not self.cookie_secure:
            problems.append(
                "COOKIE_SECURE is false. Session cookies would be sent without the "
                "Secure flag, so any plain-HTTP request leaks them. Set it to true.")

        local = [o for o in self.cors_origins if "localhost" in o or "127.0.0.1" in o]
        if local:
            problems.append(
                f"CORS_ORIGINS still contains {local}. Set it to the real site's "
                "origin, or the browser blocks every call and the server logs nothing.")
        if "*" in self.cors_origins:
            problems.append(
                "CORS_ORIGINS contains '*', which cannot be combined with cookie "
                "credentials: browsers reject the response. Name the real origin.")
        if not self.cors_origins:
            problems.append("CORS_ORIGINS is empty, so the browser will block every call.")

        if len(self.jwt_secret) < 32:
            problems.append(
                f"JWT_SECRET is {len(self.jwt_secret)} characters. Use at least 32: "
                "python -c \"import secrets; print(secrets.token_urlsafe(48))\"")
        if self.jwt_secret.lower() in {"changeme", "secret", "password", "test", "dev"}:
            problems.append("JWT_SECRET is a placeholder. Generate a real one.")

        # 300 is what the end-to-end suite needs; 30 is what a reader needs.
        if self.rate_limit_per_minute > 120:
            problems.append(
                f"RATE_LIMIT_PER_MINUTE is {self.rate_limit_per_minute}, which is the "
                "test value. 30 is the measured setting for real readers.")

        return problems


@lru_cache
def get_settings() -> Settings:
    """Cached: the environment is read once per process, not per request."""
    return Settings()

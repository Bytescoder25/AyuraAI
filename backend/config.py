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


@lru_cache
def get_settings() -> Settings:
    """Cached: the environment is read once per process, not per request."""
    return Settings()

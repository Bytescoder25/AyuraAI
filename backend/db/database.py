"""One connection pool for the process, opened at startup and closed at shutdown.

Every request borrows a connection and gives it back. Nothing in the app opens its
own connection, so a slow query cannot quietly exhaust the database.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asyncpg

from backend.config import Settings

log = logging.getLogger(__name__)

_pool: asyncpg.Pool | None = None


async def connect(settings: Settings) -> asyncpg.Pool:
    """Open the pool. Called once, at startup."""
    global _pool
    if _pool is not None:
        return _pool
    _pool = await asyncpg.create_pool(
        settings.database_url,
        min_size=settings.db_pool_min,
        max_size=settings.db_pool_max,
        command_timeout=settings.request_timeout,
        # A vector comes back as its text form; the app never needs it as numbers,
        # and parsing 3,072 floats per row for nothing is pure waste.
        server_settings={"application_name": "ayura-api"},
    )
    async with _pool.acquire() as conn:
        version = await conn.fetchval("SHOW server_version")
        chunks = await conn.fetchval("SELECT count(*) FROM chunks WHERE embedding IS NOT NULL")
    log.info("database ready: Postgres %s, %s chunks with embeddings", version, f"{chunks:,}")
    return _pool


async def disconnect() -> None:
    """Close the pool. Called once, at shutdown, so connections are not left open."""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None
        log.info("database pool closed")


def pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("the database pool is not open; call connect() at startup")
    return _pool


@asynccontextmanager
async def connection() -> AsyncIterator[asyncpg.Connection]:
    """Borrow a connection for the length of one request."""
    async with pool().acquire() as conn:
        yield conn


async def healthy() -> bool:
    """True when the database answers. Used by /health, so a load balancer can tell
    the difference between 'the process is up' and 'the service actually works'."""
    try:
        async with connection() as conn:
            return await conn.fetchval("SELECT 1") == 1
    except Exception:  # noqa: BLE001 - health must never raise
        log.exception("database health check failed")
        return False

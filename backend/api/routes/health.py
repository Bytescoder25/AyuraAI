"""Is the service actually able to do its job?

Not just "the process is running": a load balancer needs to know whether the
database answers and whether the corpus is embedded with the model this process
will use to embed questions. A mismatch there silently breaks every search.
"""

from fastapi import APIRouter

from backend.api.deps import Config, Conn

router = APIRouter(tags=["service"])


@router.get("/health", summary="Liveness and readiness")
async def health(conn: Conn, settings: Config) -> dict:
    """One connection, not two.

    This used to take a pooled connection through the dependency and then call
    `database.healthy()`, which took a second from the same pool. Past the pool
    size, every request held one connection while waiting for another that could
    not come: the service stopped answering entirely. A load balancer polling this
    endpoint would have been enough to cause it. Found by backend/load_test.py.

    The dependency's connection is proof enough: if this query runs, the database
    is reachable.
    """
    chunks = await conn.fetchval("SELECT count(*) FROM chunks WHERE embedding IS NOT NULL")
    models = [r["embedding_model"] for r in await conn.fetch(
        "SELECT DISTINCT embedding_model FROM chunks WHERE embedding_model IS NOT NULL")]
    mismatch = [m for m in models if m != settings.embedding_model]
    return {
        "status": "ok" if chunks and not mismatch else "degraded",
        "database": True,
        "chunks_embedded": chunks,
        "embedding_model": settings.embedding_model,
        # A query embedded by a different model lands nowhere near the corpus.
        "corpus_embedded_with": models,
        "warning": f"corpus embedded with {mismatch}, queries use "
                   f"{settings.embedding_model}" if mismatch else None,
        "environment": settings.environment,
    }


@router.get("/stats", summary="What is in the corpus")
async def stats(conn: Conn) -> dict:
    row = await conn.fetchrow("""
        SELECT (SELECT count(*) FROM chunks) AS chunks,
               (SELECT count(*) FROM chunks WHERE chunk_type = 'verse') AS verse_chunks,
               (SELECT count(*) FROM chunks WHERE chunk_type = 'commentary') AS commentary_chunks,
               (SELECT count(*) FROM passages) AS passages,
               (SELECT count(*) FROM closing_lines) AS closing_lines,
               (SELECT count(*) FROM chunk_links) AS links,
               (SELECT count(*) FROM vocabulary) AS vocabulary,
               (SELECT count(*) FROM synonyms) AS synonyms,
               (SELECT count(*) FROM answers_log) AS answers_given,
               (SELECT count(*) FROM feedback WHERE verdict = 'bad') AS complaints""")
    return dict(row)

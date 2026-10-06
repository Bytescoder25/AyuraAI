"""The service.

    .venv/bin/uvicorn backend.main:app --reload        # local
    .venv/bin/uvicorn backend.main:app --port 8000     # anywhere else

Opens one database pool at startup and closes it at shutdown, mounts the routes,
and turns unexpected errors into one predictable shape. Everything it serves comes
from the corpus verified in Phase 3: 3,137 chunks, every one citable.
"""

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse

from backend.api.middleware.rate_limit import RateLimit
from backend.api.routes import account, auth, browse, chat, feedback, health, search
from backend.config import get_settings
from backend.db import database

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
log = logging.getLogger("ayura")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Open the pool before the first request, close it after the last."""
    settings = get_settings()
    await database.connect(settings)
    log.info("%s ready (%s), answering with %s",
             settings.app_name, settings.environment, settings.answer_model)
    try:
        yield
    finally:
        await database.disconnect()


app = FastAPI(
    title="Ayura — Charaka Samhita",
    description=(
        "Answers drawn from the Charaka Samhita, always citing the passage they come "
        "from. The corpus is 3,137 chunks covering all 120 chapters and 9,542 verses, "
        "checked against two published translations and the NIIMH edition.\n\n"
        "**Not medical advice.** This describes what a classical text says."),
    version="0.4.0",
    lifespan=lifespan,
)

settings = get_settings()
app.add_middleware(RateLimit, per_minute=settings.rate_limit_per_minute)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.middleware("http")
async def timing(request: Request, call_next):
    """How long each request took, and a header a client can show or log."""
    started = time.perf_counter()
    response = await call_next(request)
    elapsed = int((time.perf_counter() - started) * 1000)
    response.headers["X-Response-Time-ms"] = str(elapsed)
    if elapsed > 5000:
        log.warning("%s %s took %dms", request.method, request.url.path, elapsed)
    return response


@app.exception_handler(Exception)
async def unexpected(request: Request, error: Exception) -> JSONResponse:
    """One shape for every unhandled error, and the detail in the log, not the body."""
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500,
                        content={"detail": "Something went wrong on our side.", "kind": "error"})


# Everything that serves data is versioned: a URL is a promise, and changing it
# after a client exists is painful. /health and /stats describe the service
# rather than the text, so they stay where a load balancer expects them.
API = "/api/v1"
app.include_router(health.router)
app.include_router(chat.router, prefix=API)
app.include_router(search.router, prefix=API)
app.include_router(browse.router, prefix=API)
app.include_router(feedback.router, prefix=API)
app.include_router(auth.router, prefix=API)
app.include_router(account.router, prefix=API)


# The unversioned paths this service started with. Kept as redirects so nothing
# that already calls them breaks; they can go once nothing does.
@app.post("/ask", include_in_schema=False)
async def ask_moved() -> RedirectResponse:
    return RedirectResponse(f"{API}/chat", status_code=308)


@app.get("/search", include_in_schema=False)
async def search_moved(request: Request) -> RedirectResponse:
    return RedirectResponse(f"{API}/search?{request.url.query}", status_code=308)


@app.get("/verse/{sthana}/{chapter}/{verse}", include_in_schema=False)
async def verse_moved(sthana: str, chapter: int, verse: int) -> RedirectResponse:
    return RedirectResponse(f"{API}/verse/{sthana}/{chapter}/{verse}", status_code=308)


@app.post("/feedback", include_in_schema=False)
async def feedback_moved() -> RedirectResponse:
    return RedirectResponse(f"{API}/feedback", status_code=308)


@app.get("/", include_in_schema=False)
async def root() -> dict:
    return {"service": settings.app_name, "api": API, "docs": "/docs", "health": "/health"}

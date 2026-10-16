"""The service.

    .venv/bin/uvicorn backend.main:app --reload        # local
    .venv/bin/uvicorn backend.main:app --port 8000     # anywhere else

Opens one database pool at startup and closes it at shutdown, mounts the routes,
and turns unexpected errors into one predictable shape. Everything it serves comes
from the corpus verified in Phase 3: 3,137 chunks, every one citable.
"""

import logging
import time
from collections.abc import AsyncGenerator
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
async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
    """Open the pool before the first request, close it after the last.

    FastAPI passes the app positionally and this does not need it, hence the
    underscore. `AsyncGenerator` rather than `AsyncIterator` because
    `@asynccontextmanager` deprecated the latter.
    """
    settings = get_settings()
    await database.connect(settings)
    log.info("%s ready (%s), answering with %s",
             settings.app_name, settings.environment, settings.answer_model)
    try:
        yield
    finally:
        await database.disconnect()


settings = get_settings()


def _refuse_unsafe_settings(settings) -> None:
    """Stop the process before it serves anything, on settings wrong in production.

    Checked at import rather than in the lifespan: a `SystemExit` raised inside
    an async lifespan is swallowed by the event loop and surfaces as a bare
    `CancelledError` with no message, which is nearly as unhelpful as no check at
    all. Raised here, the message is the last thing on the operator's screen.

    Every setting below fails *silently* in production. Wrong CORS and the browser
    blocks every call while the server logs nothing. `cookie_secure` false and
    sessions go out over HTTPS without the Secure flag. A test rate limit and the
    limiter is decoration. None of them raises on its own.
    """
    problems = settings.production_problems()
    if not problems:
        return
    lines = "\n".join(f"  {n}. {p}" for n, p in enumerate(problems, 1))
    raise SystemExit(
        f"\nRefusing to start in {settings.environment!r}: "
        f"{len(problems)} unsafe setting(s).\n\n{lines}\n\n"
        "Fix these in the environment, or set ENVIRONMENT=local to skip the checks.\n")


_refuse_unsafe_settings(settings)

# The interactive docs are useful while building and are a free map of every
# endpoint and schema to anyone else. They stay open locally and close elsewhere.
#
# Written out one argument at a time rather than unpacked from a dict. A
# `dict[str, str | None]` cannot be matched to named parameters by a type
# checker, so `**_docs` made Pylance report an error against *every* FastAPI
# argument - about 25 of them - none of which was a real problem.
_docs_open = settings.is_local

app = FastAPI(
    title="Ayura — Charaka Samhita",
    description=(
        "Answers drawn from the Charaka Samhita, always citing the passage they come "
        "from. The corpus is 3,137 chunks covering all 120 chapters and 9,542 verses, "
        "checked against two published translations and the NIIMH edition.\n\n"
        "**Not medical advice.** This describes what a classical text says."),
    version="0.4.0",
    lifespan=lifespan,
    docs_url="/docs" if _docs_open else None,
    redoc_url="/redoc" if _docs_open else None,
    openapi_url="/openapi.json" if _docs_open else None,
)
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
async def unexpected(request: Request, _error: Exception) -> JSONResponse:
    """One shape for every unhandled error, and the detail in the log, not the body.

    `log.exception` records the live exception, so the argument is never read -
    it is in the signature because FastAPI passes it.
    """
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
    return {"service": settings.app_name, "api": API,
            "docs": "/docs" if settings.is_local else None, "health": "/health"}

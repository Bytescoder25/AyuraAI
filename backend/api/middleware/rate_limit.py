"""A ceiling on how fast one client can spend our money.

`rate_limit_per_minute` sat in the config doing nothing: a single loop against
/api/v1/chat is an embedding call plus an answer call every few seconds, with no
upper bound. This closes that.

Deliberately in-process and deliberately simple. It is honest for one instance,
which is what this is; with more than one, the counter belongs in Redis and this
file is where that change goes. Reading endpoints are not limited - /health must
answer a load balancer, and browsing the text costs nothing but a query.
"""

import logging
import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

log = logging.getLogger(__name__)

# Two reasons to limit a path: it costs money, or it can be guessed at.
#
# Note what is NOT here. /auth/me is asked on every page load - the session lives
# in an httpOnly cookie, so the page cannot read it and must ask - and it is one
# indexed SELECT. Limiting it alongside sign-in locked readers out of their own
# accounts while browsing, which the end-to-end tests caught.
COSTLY = (
    "/api/v1/chat",            # an embedding call plus an answer call
    "/api/v1/search",          # an embedding call
    "/api/v1/auth/login",      # guessable
    "/api/v1/auth/register",   # guessable, and creates rows
)


class RateLimit(BaseHTTPMiddleware):
    def __init__(self, app, per_minute: int):
        super().__init__(app)
        self.per_minute = per_minute
        self.seen: dict[str, deque[float]] = defaultdict(deque)

    def who(self, request: Request) -> str:
        """Behind a proxy the client address is the proxy, so trust the header it
        sets when there is one.

        Known limit: everyone behind one NAT - an office, a university, a phone
        network - shares a bucket. Acceptable while the limit is about cost and
        password guessing; if it ever starts refusing real readers, the counter
        should key on the account for signed-in requests.
        """
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    async def dispatch(self, request: Request, call_next):
        if not request.url.path.startswith(COSTLY):
            return await call_next(request)

        now = time.monotonic()
        recent = self.seen[self.who(request)]
        while recent and now - recent[0] > 60:
            recent.popleft()
        if len(recent) >= self.per_minute:
            wait = int(60 - (now - recent[0])) + 1
            log.warning("rate limited %s on %s", self.who(request), request.url.path)
            return JSONResponse(
                status_code=429,
                headers={"Retry-After": str(wait)},
                content={"detail": f"Too many questions. Try again in {wait} seconds.",
                         "kind": "rate_limited"})
        recent.append(now)

        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(self.per_minute)
        response.headers["X-RateLimit-Remaining"] = str(self.per_minute - len(recent))
        # Nothing accumulates forever: drop clients that have gone quiet.
        if len(self.seen) > 10_000:
            self.seen = defaultdict(deque, {k: v for k, v in self.seen.items() if v})
        return response

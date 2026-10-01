"""Turning a question into a vector, with the same model the chunks were embedded with.

If this model ever differs from the one in `embeddings_index.json`, every search
silently returns nonsense: the query lands in a different space from the corpus.
`verify_db.py` checks the stored model, and `/health` reports it.
"""

import json
import logging
import time
import urllib.error
import urllib.request

from backend.config import Settings

log = logging.getLogger(__name__)

API = "https://api.openai.com/v1/embeddings"
RETRY_ON = (408, 409, 429, 500, 502, 503, 504)
RETRIES = 4


class EmbeddingError(RuntimeError):
    """The embedding service could not be reached or refused the request."""


async def embed_query(text: str, settings: Settings) -> list[float]:
    """One vector for one question."""
    return (await embed_texts([text], settings))[0]


async def embed_texts(texts: list[str], settings: Settings) -> list[list[float]]:
    import asyncio

    def call() -> list[list[float]]:
        body = json.dumps({"model": settings.embedding_model,
                           "input": [t.replace("\n", " ")[:8000] for t in texts]}).encode()
        def build():
            return urllib.request.Request(API, data=body, headers={
                "Authorization": f"Bearer {settings.openai_api_key}",
                "Content-Type": "application/json"})
        # A question that cannot be embedded cannot be answered at all, so a
        # transient timeout must not become a 503 for the reader.
        last: Exception | None = None
        for attempt in range(RETRIES):
            try:
                with urllib.request.urlopen(build(), timeout=settings.request_timeout) as response:
                    payload = json.load(response)
                return [row["embedding"]
                        for row in sorted(payload["data"], key=lambda r: r["index"])]
            except urllib.error.HTTPError as error:
                last = error
                if error.code not in RETRY_ON or attempt == RETRIES - 1:
                    detail = error.read().decode(errors="replace")[:200]
                    raise EmbeddingError(f"embedding failed: HTTP {error.code} {detail}") from error
                wait = min(float(error.headers.get("retry-after") or 2 ** attempt), 30)
                log.warning("embedding rate limited, waiting %.0fs", wait)
                time.sleep(wait)
            except (urllib.error.URLError, TimeoutError) as error:
                last = error
                if attempt == RETRIES - 1:
                    raise EmbeddingError(f"embedding service unreachable: {error}") from error
                log.warning("embedding %s, retrying", type(error).__name__)
                time.sleep(2 ** attempt)
        raise EmbeddingError(f"embedding failed after {RETRIES} tries: {last}")

    # urllib blocks; keep the event loop free so other requests are still served.
    return await asyncio.to_thread(call)


def to_pgvector(values: list[float]) -> str:
    """pgvector reads '[0.1,0.2,...]' as text, which avoids another dependency."""
    return "[" + ",".join(f"{v:.7g}" for v in values) + "]"

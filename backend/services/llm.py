"""Asking the model for an answer.

Thin on purpose: one function, explicit errors, no framework. The retrieval is
custom SQL (hybrid search plus a tag filter) that no off-the-shelf chain
reproduces, and the generation is a single call with a strict prompt — so a chain
abstraction would add a dependency and a layer of indirection without doing any
of the work. See phase-4-feedback-plan.md.
"""

import asyncio
import json
import logging
import time
import urllib.error
import urllib.request

from backend.config import Settings

log = logging.getLogger(__name__)

API = "https://api.openai.com/v1/chat/completions"
RETRY_ON = (408, 409, 429, 500, 502, 503, 504)
RETRIES = 4


class AnswerError(RuntimeError):
    """The model could not be reached or refused the request."""


async def stream(system: str, user: str, settings: Settings,
                 temperature: float = 0.2, max_tokens: int = 900):
    """The answer as it is written, a piece at a time.

    An answer takes about seven seconds. Sending it in one block means seven
    seconds of blank screen, which reads as broken; sending it as it arrives means
    words in under a second. The text is identical either way.
    """
    import asyncio
    import queue

    pieces: queue.Queue = queue.Queue()

    def pump() -> None:
        body = json.dumps({
            "model": settings.answer_model, "temperature": temperature,
            "max_tokens": max_tokens, "stream": True,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
        }).encode()
        request = urllib.request.Request(API, data=body, headers={
            "Authorization": f"Bearer {settings.openai_api_key}",
            "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=settings.request_timeout) as response:
                for raw in response:
                    line = raw.decode("utf-8").strip()
                    if not line.startswith("data: "):
                        continue
                    payload = line[6:]
                    if payload == "[DONE]":
                        break
                    try:
                        delta = json.loads(payload)["choices"][0]["delta"].get("content")
                    except (json.JSONDecodeError, KeyError, IndexError):
                        continue
                    if delta:
                        pieces.put(delta)
        except Exception as error:  # noqa: BLE001 - reported to the caller below
            pieces.put(AnswerError(f"streaming failed: {error}"))
        finally:
            pieces.put(None)

    task = asyncio.create_task(asyncio.to_thread(pump))
    try:
        while True:
            piece = await asyncio.to_thread(pieces.get)
            if piece is None:
                break
            if isinstance(piece, Exception):
                raise piece
            yield piece
    finally:
        task.cancel()


async def complete(system: str, user: str, settings: Settings,
                   temperature: float = 0.2, max_tokens: int = 900) -> tuple[str, dict]:
    """The model's answer, plus what it cost. Retries a rate limit, raises otherwise."""

    def call() -> tuple[str, dict]:
        body = json.dumps({
            "model": settings.answer_model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
        }).encode()
        last: Exception | None = None
        for attempt in range(RETRIES):
            request = urllib.request.Request(API, data=body, headers={
                "Authorization": f"Bearer {settings.openai_api_key}",
                "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(request, timeout=settings.request_timeout) as response:
                    payload = json.load(response)
                usage = payload.get("usage", {})
                return payload["choices"][0]["message"]["content"].strip(), {
                    "model": payload.get("model", settings.answer_model),
                    "prompt_tokens": usage.get("prompt_tokens", 0),
                    "completion_tokens": usage.get("completion_tokens", 0),
                }
            except urllib.error.HTTPError as error:
                last = error
                if error.code not in RETRY_ON or attempt == RETRIES - 1:
                    detail = error.read().decode(errors="replace")[:200]
                    raise AnswerError(f"answer failed: HTTP {error.code} {detail}") from error
                wait = min(float(error.headers.get("retry-after") or 2 ** attempt), 30)
                log.warning("model rate limited, waiting %.0fs", wait)
                time.sleep(wait)
            except (urllib.error.URLError, TimeoutError) as error:
                last = error
                if attempt == RETRIES - 1:
                    raise AnswerError(f"model unreachable: {error}") from error
                time.sleep(2 ** attempt)
        raise AnswerError(f"model failed after {RETRIES} tries: {last}")

    return await asyncio.to_thread(call)

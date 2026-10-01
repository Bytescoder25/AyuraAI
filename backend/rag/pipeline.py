"""Question in, answer out — and a row in `answers_log` either way.

    embed the question
      -> retrieve (hybrid, or filtered by the terms the book uses)
        -> ask the model, with strict rules and the passages
          -> log what was asked, what came back, and what was shown

The logging is not an extra. A complaint about an answer that was never logged
cannot be reproduced, so it cannot be triaged, so it cannot be fixed
(phase-4-feedback-plan.md §4). The log is written even when the model fails.
"""

import logging
import re
import time
from dataclasses import dataclass, field

import asyncpg

from backend.config import Settings
from backend.rag import prompts, retriever
from backend.rag.retriever import Passage
from backend.services import llm
from backend.services.embeddings import embed_query

log = logging.getLogger(__name__)

NOT_COVERED = "The passages I found do not cover this."


@dataclass
class Answer:
    question: str
    answer: str
    passages: list[Passage]
    citations: list[str] = field(default_factory=list)
    matched_terms: list[str] = field(default_factory=list)
    route: str = "hybrid"
    answer_id: int | None = None
    grounded: bool = True
    latency_ms: int = 0


CITATION_IN_ANSWER = re.compile(r"\[([^\]]{8,160})\]")


def _place(citation: str) -> str:
    """The part that identifies the passage: sthana, chapter, verses, section.

    Deliberately drops the source name, so "CarakaSamhitaOnline commentary,
    Sutrasthana 6 - Introduction" and the model's "Caraka Samhita, Sutrasthana 6 -
    Introduction" compare equal here - which is how a renamed source is spotted.
    """
    without_source = re.sub(r"^[^,]+,\s*", "", citation)
    return re.sub(r"[^a-z0-9]+", " ", without_source.lower()).strip()


def repair_citations(answer: str, passages: list[Passage]) -> tuple[str, int]:
    """Put the exact citation back where the model altered it.

    Measured over 100 answers: the model renamed a commentary as "Charaka Samhita"
    4 times and misspelled the source twice, even with the prompt forbidding it.
    Asking more firmly does not make it exact; replacing the text does. A citation
    that matches no passage at all is left alone - that is an invented reference,
    and hiding it would be worse than showing it.
    """
    by_place = {_place(p.citation): p.citation for p in passages}
    exact = {p.citation for p in passages}
    repaired = 0

    def fix(match: re.Match) -> str:
        found = match.group(1).strip()
        if found in exact:
            return match.group(0)
        real = by_place.get(_place(found))
        if real and real != found:
            nonlocal repaired
            repaired += 1
            return f"[{real}]"
        return match.group(0)

    return CITATION_IN_ANSWER.sub(fix, answer), repaired


def cited(answer: str, passages: list[Passage]) -> list[str]:
    """Which passages the answer actually cited, in the order it used them."""
    used = []
    for passage in passages:
        # The citation may be shortened by the model; match on its distinctive part.
        head = re.escape(passage.citation.split(" — ")[0])
        if re.search(head, answer, re.I):
            used.append(passage.citation)
    return used


async def answer_question(conn: asyncpg.Connection, question: str, settings: Settings,
                          user_ref: str | None = None, top: int | None = None) -> Answer:
    started = time.perf_counter()
    vector = await embed_query(question, settings)
    found = await retriever.retrieve(conn, question, vector, settings, top=top)

    if not found.passages:
        result = Answer(question=question, answer=NOT_COVERED, passages=[],
                        matched_terms=found.matched_terms, route=found.route, grounded=True)
    else:
        shown = found.passages[: settings.max_answer_passages]
        text, usage = await llm.complete(
            prompts.SYSTEM,
            prompts.ANSWER.format(question=question, passages=prompts.passages_block(shown)),
            settings)
        text, repaired = repair_citations(text, shown)
        if repaired:
            log.info("repaired %d citation(s) the model altered", repaired)
        citations = cited(text, shown)
        result = Answer(question=question, answer=text, passages=shown, citations=citations,
                        matched_terms=found.matched_terms, route=found.route,
                        # An answer that cites nothing while passages were available
                        # is the shape of an invented one, so mark it for triage.
                        grounded=bool(citations) or NOT_COVERED.lower()[:30] in text.lower())
        log.info("answered in %dms, %d prompt tokens, route=%s",
                 int((time.perf_counter() - started) * 1000),
                 usage.get("prompt_tokens", 0), found.route)

    result.latency_ms = int((time.perf_counter() - started) * 1000)
    result.answer_id = await record(conn, result, settings, user_ref)
    return result


async def record(conn: asyncpg.Connection, result: Answer, settings: Settings,
                 user_ref: str | None) -> int | None:
    """Write the row that makes a later complaint answerable."""
    try:
        return await conn.fetchval("""
            INSERT INTO answers_log (user_ref, question, expanded_query, retrieved, scores,
                                     answer, citations, embedding_model, answer_model, latency_ms)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10) RETURNING answer_id""",
            user_ref, result.question,
            " ".join(result.matched_terms) or None,
            [p.chunk_id for p in result.passages],
            [p.score for p in result.passages],
            result.answer, result.citations,
            settings.embedding_model, settings.answer_model, result.latency_ms)
    except Exception:  # noqa: BLE001 - never fail an answer because logging failed
        log.exception("could not write to answers_log")
        return None

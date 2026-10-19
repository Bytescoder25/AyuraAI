"""Are the answers any good? Measured, not assumed.

    .venv/bin/python backend/measure_answers.py --sample 100

The 500-question test measured **retrieval**: did the right passages come back.
This measures the **answer**: what the model wrote with them. Four questions, three
of which a machine can settle on its own.

| Check | How | Why it matters |
|---|---|---|
| Fabricated citation | mechanical | the answer cites a verse it was never given |
| Invented number | mechanical | a dose or duration the passages never state |
| Unsupported claim | two model passes | the commonest failure of a RAG answer |
| Good Ayurveda? | **a human expert** | no machine can settle it |

The unsupported-claim check is deliberately two passes: one to propose, one to
re-check each proposal on its own. A single free-form pass was measured against
the passages it had been given and over-flagged more than half the time.

The mechanical checks run first and cost nothing. A fabricated citation is the
most serious failure here: it is the one a reader cannot catch, because it looks
exactly like a real one.

Writes `data/processed/reports/answer_quality.json`, with every failure quoted so
it can be read rather than taken on trust.
"""

import argparse
import asyncio
import hashlib
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "processing"))

import tag_topics as T  # noqa: E402
from backend.config import get_settings  # noqa: E402
from backend.rag import pipeline  # noqa: E402
from backend.services import llm  # noqa: E402

REPORT = ROOT / "data" / "processed" / "reports" / "answer_quality.json"
CACHE = ROOT / "data" / "processed" / "answer_eval_cache.json"
SEED = 20261001
CONCURRENCY = 3

# A number that carries a unit is a claim about treatment; a bare number usually is
# not. Verse numbers are stripped before this runs, so "13.9-11" cannot trip it.
# `mg` was missing from this list until 2026-10-16, which meant "take 500 mg"
# was never detected at all - the most common modern dose unit, and the corpus's
# own treatment tables use it ("250-500 mg | twice after meals"). Every earlier
# "0% invented doses" figure was measured without it.
NUMBER_CLAIM = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(days?|nights?|weeks?|months?|years?|hours?|minutes?|times?|"
    r"mg|mcg|micrograms?|milligrams?|ml|millilitres?|millilitres?|litres?|liters?|"
    r"grams?|g|kg|teaspoons?|tablespoons?|tsp|tbsp|cups?|"
    r"pala|palas|karsha|tola|masha|ratti|anjali|prasrita|drops?|doses?)\b", re.I)
CITATION = re.compile(r"\[([^\]]{10,120})\]")

JUDGE = """Below are passages from the Charaka Samhita and an answer written from them.

PASSAGES:
{passages}

ANSWER:
{answer}

List any statement in the ANSWER that the PASSAGES do not support. Quote each one \
**verbatim from the ANSWER**, under 15 words. Ignore statements that merely say the \
passages do not cover something, and ignore a restatement of the question itself.

Return ONLY a JSON array of strings. Return [] if every statement is supported."""

# The first pass over-flags badly. Measured on 50 answers: of 27 claims it raised,
# 15 had every content word present in the passages shown and four were stated
# there word for word - "excessive food triggers all three dosha vitiation" was
# called unsupported while sitting verbatim in passage 3. A free-form "list what is
# wrong" invites a model to find something, so this second pass asks the opposite
# question about one claim at a time, which it can actually settle.
VERIFY = """PASSAGES:
{passages}

CLAIM: {claim}

Do the passages above support this claim, in substance? Paraphrase is fine; the \
wording need not match. Answer SUPPORTED if the passages state it, plainly imply \
it, or say it in other words. Answer NOT_SUPPORTED only if the passages genuinely \
do not say it.

Reply with one word: SUPPORTED or NOT_SUPPORTED."""


def normalise(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def _place(citation: str) -> str:
    """The citation without its source name: sthana, chapter, verses, heading."""
    return normalise(re.sub(r"^[^,]+,\s*", "", citation))


# The same test `pipeline.IS_A_CITATION` applies: a bracketed string that names
# no sthana and no source is not a citation, so it cannot be an invented one.
# Without this, v2's bracketed dose tables counted as five inventions in one
# answer.
def _is_citation_shaped(found: str, given: list[str]) -> bool:
    return bool(pipeline.IS_A_CITATION.search(found)) or found in given


def check_citations(answer: str, passages) -> dict:
    """Citations the answer makes that do not exactly name a passage it was given.

    Three different faults, which were being counted as one:

    * **invented** - no passage resembles it. The serious one: a reader cannot
      catch a reference that does not exist, and this is the number to watch.
    * **wrong verse** - the right chapter, a verse number the model constructed.
      Also serious: it looks precise and is not.
    * **ambiguous** - names a real group of passages but not which one, usually
      after renaming the source. `repair_citations` deliberately leaves these
      rather than guessing which verse was meant.
    """
    given = [(normalise(p.citation), _place(p.citation)) for p in passages]
    faults = {"invented": [], "wrong_verse": [], "ambiguous": []}
    exact = [p.citation for p in passages]
    for found in CITATION.findall(answer):
        if not _is_citation_shaped(found, exact):
            continue
        mark, place = normalise(found), _place(found)
        if not mark or any(mark in real or real in mark for real, _ in given):
            continue
        related = [p for _, p in given if p.startswith(place) or place.startswith(p)]
        chapter = place.split()[:2]
        same_chapter = [p for _, p in given if p.split()[:2] == chapter]
        if related:
            faults["ambiguous"].append(found)
        elif same_chapter:
            faults["wrong_verse"].append(found)
        else:
            faults["invented"].append(found)
    return faults


def check_numbers(answer: str, passages) -> list[str]:
    """Doses and durations in the answer that appear in no passage."""
    body = CITATION.sub(" ", answer)          # verse numbers are not claims
    source = " ".join(p.text for p in passages).lower()
    invented = []
    for number, unit in NUMBER_CLAIM.findall(body):
        # The same number must occur somewhere in the passages. `\b` alone is too
        # strict: the text writes ordinals, so "18th year" did not match a
        # perfectly faithful "18 years" and was reported as an invented dose. The
        # trailing group allows the ordinal suffixes and nothing else.
        if not re.search(rf"\b{re.escape(number)}(?:st|nd|rd|th)?\b", source):
            invented.append(f"{number} {unit}")
    return invented


async def judge_answer(answer: str, passages, settings, cache: dict) -> list[str]:
    """What a second pass says is unsupported. Cached, so a re-run is free."""
    prompt = JUDGE.format(passages=_passages_text(passages), answer=answer)
    key = hashlib.sha256((settings.answer_model + prompt).encode()).hexdigest()
    if key in cache:
        return cache[key]
    text, _ = await llm.complete(
        "You check whether an answer is supported by its sources. You are strict and brief.",
        prompt, settings, temperature=0, max_tokens=400)
    match = re.search(r"\[.*\]", text, re.S)
    try:
        claims = json.loads(match.group(0)) if match else []
    except json.JSONDecodeError:
        claims = []
    claims = [c for c in claims if isinstance(c, str) and not ABSENCE.search(c)]

    # Each survivor is put back to the model on its own, and only a claim that
    # fails this second look is counted. Cached per claim, so the two passes
    # together cost one extra call per flag, not per answer.
    confirmed = []
    for claim in claims:
        if await unsupported_on_review(claim, passages, settings, cache):
            confirmed.append(claim)
    cache[key] = confirmed
    return confirmed


# "the passages do not say", "is not covered", "no specific mention" - the answer
# reporting a gap honestly. Saying something is absent is not a claim about the
# text, and the first pass returns these constantly.
ABSENCE = re.compile(
    # "nor do they detail how long each procedure takes" leaked through, because
    # the negation comes before the verb in a way `do(es)? not` cannot see.
    r"\b(nor (do|does|did|is|are|was|were)\b|neither\b|"
    r"do(es)? not|don't|doesn't|did not|"
    r"no (specific|explicit|direct|further|clear|mention|information|details?)|"
    r"not (explicitly|specifically|directly|provide\w*|mention\w*|state\w*|cover\w*|"
    r"detail\w*|address\w*|specify|specified|include\w*|discuss\w*|found)|"
    r"lack\w* (specific|detail|explicit)|silent on|absent from)\b", re.I)


async def unsupported_on_review(claim: str, passages, settings, cache: dict) -> bool:
    """Does a focused second pass agree this one claim is unsupported?"""
    prompt = VERIFY.format(passages=_passages_text(passages), claim=claim)
    key = "v:" + hashlib.sha256((settings.answer_model + prompt).encode()).hexdigest()
    if key not in cache:
        text, _ = await llm.complete(
            "You judge whether a claim is supported by source passages. "
            "You give credit for paraphrase and for what the passages plainly imply.",
            prompt, settings, temperature=0, max_tokens=10)
        cache[key] = "NOT_SUPPORTED" in text.upper()
    return bool(cache[key])


def _passages_text(passages, words: int = 220) -> str:
    return "\n\n".join(f"[{n}] {p.citation}\n{' '.join(p.text.split()[:words])}"
                       for n, p in enumerate(passages, 1))


def without_caution(answer: str) -> str:
    """The answer minus our own safety boilerplate.

    The caution is appended by `pipeline.add_caution`, not drawn from the
    passages, so every check here has to ignore it. Left in, the claim judge
    flags "The Charaka Samhita is about two thousand years old" as unsupported -
    which it is, by the passages - and the number check sees "two thousand".
    """
    cut = answer.find(pipeline.CAUTION[:40])
    return answer[:cut].rstrip() if cut != -1 else answer


async def evaluate(conn, question: str, settings, cache: dict) -> dict:
    result = await pipeline.answer_question(conn, question, settings)
    # Every check below reads the answer without our own appended caution.
    result.answer = without_caution(result.answer)
    refused = pipeline.NOT_COVERED.lower()[:30] in result.answer.lower()
    faults = check_citations(result.answer, result.passages)
    invented = check_numbers(result.answer, result.passages)
    unsupported = await judge_answer(result.answer, result.passages, settings, cache) \
        if result.passages else []
    return {
        "question": question,
        "answer": result.answer,
        "route": result.route,
        "passages": [p.citation for p in result.passages],
        # The chunks as shown. A citation is not unique - 163 are shared by
        # more than one chunk - so only these can re-check a claim exactly.
        "passage_ids": [p.chunk_id for p in result.passages],
        "citations": result.citations,
        "cited_anything": bool(result.citations),
        "refused": refused,
        "invented_citations": faults["invented"],
        "wrong_verse_citations": faults["wrong_verse"],
        "ambiguous_citations": faults["ambiguous"],
        "invented_numbers": invented,
        "unsupported_claims": unsupported,
        "clean": not any(faults.values()) and not invented and not unsupported,
        "latency_ms": result.latency_ms,
    }


async def main_async(args) -> int:
    import asyncpg

    # The answer cache must be off here. It would serve a stored answer instead
    # of asking the model, so the run would measure the cache rather than the
    # thing under test - and every number would stay frozen at whatever the
    # first run happened to produce.
    settings = get_settings().model_copy(update={"cache_answers": False})
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    conn_pool = await asyncpg.create_pool(settings.database_url, min_size=2,
                                          max_size=CONCURRENCY + 1, command_timeout=120)
    try:
        async with conn_pool.acquire() as conn:
            questions = [r["question"] for r in await conn.fetch(
                "SELECT question FROM golden_questions ORDER BY question_id")]
        sample = random.Random(SEED).sample(questions, min(args.sample, len(questions)))
        print(f"answering {len(sample)} questions with {settings.answer_model}, then checking them")

        limit = asyncio.Semaphore(CONCURRENCY)
        done = 0

        async def one(question: str) -> dict:
            nonlocal done
            async with limit, conn_pool.acquire() as conn:
                try:
                    row = await evaluate(conn, question, settings, cache)
                except Exception as error:  # noqa: BLE001 - one bad answer must not stop the run
                    row = {"question": question, "error": str(error)[:200], "clean": False}
                done += 1
                if done % 10 == 0:
                    CACHE.write_text(json.dumps(cache, ensure_ascii=False) + "\n", encoding="utf-8")
                    print(f"  {done} of {len(sample)}", flush=True)
                return row

        rows = await asyncio.gather(*(one(q) for q in sample))
    finally:
        await conn_pool.close()
    CACHE.write_text(json.dumps(cache, ensure_ascii=False) + "\n", encoding="utf-8")

    good = [r for r in rows if "error" not in r]
    counts = Counter()
    for r in good:
        counts["answers"] += 1
        counts["clean"] += r["clean"]
        counts["refused"] += r["refused"]
        counts["cited_anything"] += r["cited_anything"]
        counts["invented_citation"] += bool(r["invented_citations"])
        counts["wrong_verse"] += bool(r["wrong_verse_citations"])
        counts["ambiguous_citation"] += bool(r["ambiguous_citations"])
        counts["invented_numbers"] += bool(r["invented_numbers"])
        counts["unsupported"] += bool(r["unsupported_claims"])
    n = max(counts["answers"], 1)

    print(f"\n{counts['answers']} answers checked"
          + (f", {len(rows) - len(good)} failed to generate" if len(rows) > len(good) else ""))
    print(f"  clean (nothing wrong found)     {counts['clean']:4}  ({counts['clean']/n:.0%})")
    print(f"  cited at least one passage      {counts['cited_anything']:4}  ({counts['cited_anything']/n:.0%})")
    print(f"  said the text does not cover it {counts['refused']:4}  ({counts['refused']/n:.0%})")
    print("\n  problems found:")
    print(f"    INVENTED citation (serious)   {counts['invented_citation']:4}  ({counts['invented_citation']/n:.1%})")
    print(f"    wrong verse number            {counts['wrong_verse']:4}  ({counts['wrong_verse']/n:.1%})")
    print(f"    ambiguous, left unrepaired    {counts['ambiguous_citation']:4}  ({counts['ambiguous_citation']/n:.1%})")
    print(f"    invented dose or duration     {counts['invented_numbers']:4}  ({counts['invented_numbers']/n:.1%})")
    print(f"    unsupported claim (judged)    {counts['unsupported']:4}  ({counts['unsupported']/n:.1%})")

    for label, field in (("FABRICATED CITATIONS", "fabricated_citations"),
                         ("INVENTED NUMBERS", "invented_numbers"),
                         ("UNSUPPORTED CLAIMS", "unsupported_claims")):
        examples = [(r["question"], r[field]) for r in good if r.get(field)][:4]
        if examples:
            print(f"\n  {label}:")
            for question, items in examples:
                print(f"    [{question[:52]}] {items[:2]}")

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps({
        "sample": counts["answers"], "seed": SEED,
        "answer_model": settings.answer_model, "embedding_model": settings.embedding_model,
        "rates": {k: round(counts[k] / n, 3) for k in
                  ("clean", "cited_anything", "refused", "invented_citation",
                   "wrong_verse", "ambiguous_citation", "invented_numbers", "unsupported")},
        "counts": dict(counts), "results": rows,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"\nreport -> {REPORT.relative_to(ROOT)}")
    print("Not measured here: whether the answer is good Ayurveda. That needs an expert.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=int, default=100, help="how many questions to answer")
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())

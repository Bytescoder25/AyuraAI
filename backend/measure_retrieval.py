"""Does retrieval find the material, measured through the code that actually runs.

    python backend/measure_retrieval.py --label before
    python backend/measure_retrieval.py --label after --compare before

`embedding/retest_questions.py` also runs the 500 questions, but it carries its
**own copy** of the search: it appends synonym tags to the query text - the
approach that was measured useless, 31% to 30% - and has no fuzzy pass and no
term filter at all. So it cannot measure a change to `backend/rag/retriever.py`,
which is the code serving real questions. This calls that code.

The judge is the one from `retest_questions.py`, word for word, so a number here
is comparable with the numbers already recorded:

- **yes**    - a passage directly addresses the question
- **partly** - a passage touches the topic but does not really answer it
- **no**     - none of them is about this

Two caches do the heavy lifting. Question embeddings are keyed by text, so they
are paid for once ever. Verdicts are keyed by the **set of chunks retrieved**, so
a question whose retrieval did not change costs nothing on a second run, and a
before/after comparison only pays for what actually moved. That is what makes
measuring a retrieval change cheap enough to do every time.
"""

import argparse
import asyncio
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import asyncpg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.config import get_settings  # noqa: E402
from backend.rag import retriever  # noqa: E402
from backend.services import llm  # noqa: E402
from backend.services.embeddings import embed_query  # noqa: E402

REPORTS = ROOT / "data" / "processed" / "reports"
VECTORS = ROOT / "data" / "processed" / "question_vectors.json"
VERDICTS = ROOT / "data" / "processed" / "retrieval_verdicts.json"
CONCURRENCY = 6

PROMPT = """A person searched: "{question}"

Here are the best passages our Charaka Samhita corpus can offer:

{passages}

Judging ONLY by these passages, can this search be answered from our text?
- "yes"    - a passage directly addresses it
- "partly" - a passage touches the topic but does not really answer
- "no"     - none of them is about this

Return ONLY a JSON array with one word: ["yes"] or ["partly"] or ["no"]"""


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data) + "\n", encoding="utf-8")


async def vector_for(question: str, settings, cache: dict) -> list[float]:
    """The question's embedding, bought once and kept."""
    if question not in cache:
        cache[question] = await embed_query(question, settings)
    return cache[question]


async def judge(question: str, passages, settings, cache: dict) -> str:
    """yes / partly / no, keyed by what was retrieved rather than by the question.

    Keying on the chunks is the whole trick: change retrieval and only the
    questions whose passages moved need judging again.
    """
    key = hashlib.sha256(
        (question + "|" + "|".join(sorted(p.chunk_id for p in passages))).encode()).hexdigest()
    if key in cache:
        return cache[key]
    block = "\n\n".join(f"[{n}] {p.citation}\n{' '.join(p.text.split()[:170])}"
                        for n, p in enumerate(passages, 1))
    text, _ = await llm.complete(
        "You judge whether a search can be answered from the passages given. Be strict.",
        PROMPT.format(question=question, passages=block), settings,
        temperature=0, max_tokens=12)
    found = re.search(r"yes|partly|no", text.lower())
    cache[key] = found.group(0) if found else "no"
    return cache[key]


async def one(pool, question: str, category: str, settings,
              vectors: dict, verdicts: dict) -> dict:
    async with pool.acquire() as conn:
        vector = await vector_for(question, settings, vectors)
        found = await retriever.retrieve(conn, question, vector, settings)
    verdict = await judge(question, found.passages, settings, verdicts) \
        if found.passages else "no"
    return {"question": question, "category": category, "verdict": verdict,
            "route": found.route, "terms": found.matched_terms,
            "retrieved": [p.chunk_id for p in found.passages],
            "top_score": round(found.passages[0].score, 4) if found.passages else 0.0}


def diff_only(first: str, second: str) -> int:
    """Compare two reports already on disk. No embeddings, no judging, no cost."""
    paths = [REPORTS / f"retrieval_{label}.json" for label in (first, second)]
    for path in paths:
        if not path.exists():
            print(f"missing: {path.relative_to(ROOT)}")
            return 1
    before, after = (json.loads(p.read_text(encoding="utf-8")) for p in paths)
    compare(before, after)
    return 0


async def main_async(args) -> int:
    settings = get_settings()
    vectors, verdicts = load(VECTORS), load(VERDICTS)
    started_with = len(verdicts)
    pool = await asyncpg.create_pool(settings.database_url, min_size=2,
                                     max_size=CONCURRENCY + 2, command_timeout=120)
    try:
        async with pool.acquire() as conn:
            questions = await conn.fetch(
                "SELECT question, coalesce(category, '-') AS category"
                " FROM golden_questions ORDER BY question_id")
        if args.sample:
            questions = questions[: args.sample]
        print(f"{len(questions)} questions, through backend/rag/retriever.py\n")

        limit = asyncio.Semaphore(CONCURRENCY)
        done = 0

        async def guarded(row):
            nonlocal done
            async with limit:
                result = await one(pool, row["question"], row["category"],
                                   settings, vectors, verdicts)
            done += 1
            if done % 50 == 0:
                print(f"  {done} of {len(questions)}")
            return result

        results = await asyncio.gather(*(guarded(r) for r in questions))
    finally:
        await pool.close()
        save(VECTORS, vectors)
        save(VERDICTS, verdicts)

    counts = Counter(r["verdict"] for r in results)
    n = len(results)
    print(f"\n{n} questions")
    for name in ("yes", "partly", "no"):
        print(f"  {name:7} {counts[name]:4}  ({counts[name] / n:.1%})")
    print(f"\n  judgements bought this run: {len(verdicts) - started_with}")

    routes = Counter(r["route"] for r in results)
    print("  routes: " + ", ".join(f"{k} {v}" for k, v in routes.most_common()))

    report = REPORTS / f"retrieval_{args.label}.json"
    save(report, {"label": args.label, "questions": n,
                  "rates": {k: round(counts[k] / n, 4) for k in ("yes", "partly", "no")},
                  "counts": dict(counts), "routes": dict(routes), "results": results})
    print(f"\nreport -> {report.relative_to(ROOT)}")

    if args.compare:
        other = REPORTS / f"retrieval_{args.compare}.json"
        if not other.exists():
            print(f"nothing to compare: {other.relative_to(ROOT)} does not exist")
            return 0
        compare(json.loads(other.read_text(encoding="utf-8")),
                {"label": args.label, "results": results, "counts": dict(counts)})
    return 0


RANK = {"no": 0, "partly": 1, "yes": 2}


def compare(before: dict, after: dict) -> None:
    """What moved, in both directions. A net gain that hides losses is not a gain."""
    was = {r["question"]: r for r in before["results"]}
    now = {r["question"]: r for r in after["results"]}
    shared = [q for q in now if q in was]

    better = [q for q in shared if RANK[now[q]["verdict"]] > RANK[was[q]["verdict"]]]
    worse = [q for q in shared if RANK[now[q]["verdict"]] < RANK[was[q]["verdict"]]]
    moved = [q for q in shared
             if set(now[q]["retrieved"]) != set(was[q]["retrieved"])]

    print(f"\n{before['label']} -> {after['label']}, over {len(shared)} questions")
    for name in ("yes", "partly", "no"):
        b = before["counts"].get(name, 0)
        a = after["counts"].get(name, 0)
        print(f"  {name:7} {b:4} -> {a:4}   {a - b:+d}")
    print(f"\n  passages changed for {len(moved)} questions")
    print(f"  better: {len(better)}    worse: {len(worse)}")

    for name, group in (("BETTER", better), ("WORSE", worse)):
        if not group:
            continue
        print(f"\n  {name}:")
        for q in sorted(group)[:15]:
            print(f"    {was[q]['verdict']:>6} -> {now[q]['verdict']:<6} {q[:54]}")
            print(f"           terms {was[q]['terms'] or '[]'} -> {now[q]['terms'] or '[]'}")

    verdict = ("a clear gain" if len(better) > len(worse) * 2 and len(better) > 3 else
               "a clear loss" if len(worse) > len(better) else
               "too close to call - not worth shipping on this evidence")
    print(f"\n  {verdict}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--label", help="name this run, e.g. before / after")
    p.add_argument("--diff", nargs=2, metavar=("EARLIER", "LATER"),
                   help="compare two reports already on disk, without running anything")
    p.add_argument("--compare", help="an earlier label to compare against")
    p.add_argument("--sample", type=int, help="only the first N questions")
    args = p.parse_args()
    if args.diff:
        return diff_only(*args.diff)
    if not args.label:
        p.error("--label is required unless --diff is given")
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())

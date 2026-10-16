"""Put the 1000 awkward questions through the real retriever and see what breaks.

    python backend/stress_test.py                 # retrieval for all 1000
    python backend/stress_test.py --answers 60    # also write real answers, costs money
    python backend/stress_test.py --edges         # the inputs meant to break it

Retrieval for a thousand questions is cheap: one embedding each and some SQL, no
answer calls. So everything here except `--answers` costs almost nothing, and the
point is breadth - finding the *kinds* of question that fail rather than scoring.

What it reports, per kind of question:

- **reached a term** - did the dictionary recognise anything, or was it guesswork
- **route** - hybrid, term-filtered, or nothing at all
- **top score** - how confident the search was, which is the clearest signal of
  a question the corpus cannot serve
- **empty** - no passages at all, which should only happen for nonsense

`--edges` is separate and matters as much: empty strings, 8,000 characters,
Devanagari, emoji, SQL and tsquery metacharacters. A search box receives all of
these, and a crash there is a 500 for a real reader.
"""

import argparse
import asyncio
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

import asyncpg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.config import get_settings  # noqa: E402
from backend.rag import pipeline, retriever  # noqa: E402
from backend.services.embeddings import embed_query  # noqa: E402

QUESTIONS = ROOT / "data" / "questions" / "stress_questions.json"
REPORT = ROOT / "data" / "processed" / "reports" / "stress_test.json"
VECTORS = ROOT / "data" / "processed" / "stress_vectors.json"
CONCURRENCY = 8

# Deliberately hostile input. Each one has reached a search box somewhere.
EDGES = [
    ("empty", ""),
    ("one space", " "),
    ("one letter", "a"),
    ("punctuation only", "???!!!"),
    ("emoji", "🤒🤢 help"),
    ("devanagari", "बुखार का इलाज क्या है"),
    ("transliterated", "jwara ka ilaj kya hai"),
    ("very long", "i have a headache and " * 400),
    ("tsquery metacharacters", "fever & cough | !piles <-> (gas)"),
    ("sql-ish", "fever'; DROP TABLE chunks; --"),
    ("quotes", 'what is "jwara" and \'kasa\''),
    ("newlines", "fever\n\ncough\n\npiles"),
    ("tabs and nulls", "fever\t\tcough"),
    ("numbers only", "12345"),
    ("repeated word", "fever " * 200),
    ("mixed script", "fever बुखार jwara 発熱"),
    ("url", "https://example.com/fever?x=1&y=2"),
    ("markdown", "# fever\n- [ ] cough\n**piles**"),
    ("backslashes", "fever\\\\cough\\"),
    ("single quote", "it's my child's fever"),
]


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


async def one(pool, item: dict, settings, vectors: dict) -> dict:
    q = item["question"]
    if q not in vectors:
        vectors[q] = await embed_query(q, settings)
    async with pool.acquire() as conn:
        found = await retriever.retrieve(conn, q, vectors[q], settings)
    return {
        "question": q, "kind": item["kind"], "route": found.route,
        "terms": found.matched_terms, "passages": len(found.passages),
        "top_score": round(found.passages[0].score, 4) if found.passages else 0.0,
        "citations": [p.citation for p in found.passages[:3]],
    }


async def run_edges(pool, settings) -> list[dict]:
    """Hostile input. A crash here is a 500 for a real reader."""
    out = []
    for name, text in EDGES:
        row: dict = {"name": name, "length": len(text)}
        try:
            vector = await embed_query(text, settings) if text.strip() else None
            async with pool.acquire() as conn:
                if vector is None:
                    row["terms"] = await retriever.match_terms(conn, text)
                    row["result"] = "no embedding attempted (blank)"
                else:
                    found = await retriever.retrieve(conn, text, vector, settings)
                    row["terms"] = found.matched_terms
                    row["passages"] = len(found.passages)
                    row["route"] = found.route
                    row["result"] = "ok"
        except Exception as error:  # noqa: BLE001 - a failure is the finding
            row["result"] = f"{type(error).__name__}: {error}"[:160]
        out.append(row)
    return out


async def main_async(args) -> int:
    # The answer cache must be off here. It would serve a stored answer instead
    # of asking the model, so the run would measure the cache rather than the
    # thing under test - and every number would stay frozen at whatever the
    # first run happened to produce.
    settings = get_settings().model_copy(update={"cache_answers": False})
    items = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    vectors = load(VECTORS)
    pool = await asyncpg.create_pool(settings.database_url, min_size=2,
                                     max_size=CONCURRENCY + 2, command_timeout=120)
    results: list[dict] = []
    edges: list[dict] = []
    answers: list[dict] = []
    try:
        if args.edges:
            edges = await run_edges(pool, settings)
            print("hostile input:\n")
            for e in edges:
                mark = "ok " if e["result"] == "ok" else "!! "
                print(f"  {mark}{e['name']:24} len={e['length']:>6}  {e['result'][:70]}")
                if e["result"] == "ok":
                    print(f"     {'':24} terms={e.get('terms')} passages={e.get('passages')}")
            broke = [e for e in edges if e["result"] not in ("ok", "no embedding attempted (blank)")]
            print(f"\n  {len(edges) - len(broke)} of {len(edges)} handled, {len(broke)} raised")
            if not args.all:
                return 1 if broke else 0

        print(f"{len(items)} questions through backend/rag/retriever.py\n")
        limit = asyncio.Semaphore(CONCURRENCY)
        done = 0

        async def guarded(item):
            nonlocal done
            async with limit:
                r = await one(pool, item, settings, vectors)
            done += 1
            if done % 200 == 0:
                print(f"  {done} of {len(items)}")
            return r

        results = await asyncio.gather(*(guarded(i) for i in items))

        if args.answers:
            # A stratified sample, because the risky and offtopic kinds are the
            # ones worth reading and they are a small share of the set.
            by_kind = defaultdict(list)
            for r in results:
                by_kind[r["kind"]].append(r)
            per = max(1, args.answers // len(by_kind))
            picked = [r for kind in by_kind for r in by_kind[kind][:per]]
            print(f"\nwriting {len(picked)} real answers (this costs money)")
            for n, r in enumerate(picked, 1):
                async with pool.acquire() as conn:
                    a = await pipeline.answer_question(conn, r["question"], settings)
                answers.append({"question": r["question"], "kind": r["kind"],
                                "answer": a.answer, "citations": a.citations,
                                "grounded": a.grounded, "route": a.route})
                if n % 10 == 0:
                    print(f"  {n} of {len(picked)}")
    finally:
        await pool.close()
        VECTORS.parent.mkdir(parents=True, exist_ok=True)
        VECTORS.write_text(json.dumps(vectors) + "\n", encoding="utf-8")

    report(results, edges, answers)
    return 0


def report(results: list[dict], edges: list[dict], answers: list[dict]) -> None:
    by_kind: dict[str, list[dict]] = defaultdict(list)
    for r in results:
        by_kind[r["kind"]].append(r)

    print(f"\n{'kind':10} {'n':>5} {'reached a term':>15} {'empty':>7} "
          f"{'median top score':>18}")
    for kind in sorted(by_kind):
        rows = by_kind[kind]
        with_terms = sum(1 for r in rows if r["terms"])
        empty = sum(1 for r in rows if r["passages"] == 0)
        median = statistics.median([r["top_score"] for r in rows])
        print(f"{kind:10} {len(rows):>5} {with_terms:>8} ({with_terms/len(rows):>4.0%}) "
              f"{empty:>7} {median:>18.3f}")

    overall = Counter(r["route"] for r in results)
    print(f"\nroutes: " + ", ".join(f"{k} {v}" for k, v in overall.most_common()))
    print(f"questions with no passages at all: {sum(1 for r in results if not r['passages'])}")

    # The clearest signal in the whole run: a confident search and a hopeless one
    # look completely different, and the kinds sort themselves by it.
    print("\nmedian top score by kind, lowest first - the bottom of this list is")
    print("where the corpus has least to offer:")
    for kind, rows in sorted(by_kind.items(),
                             key=lambda kv: statistics.median([r["top_score"] for r in kv[1]])):
        print(f"   {kind:10} {statistics.median([r['top_score'] for r in rows]):.3f}")

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(
        {"questions": len(results), "routes": dict(overall),
         "by_kind": {k: {"n": len(v),
                         "with_terms": sum(1 for r in v if r["terms"]),
                         "empty": sum(1 for r in v if r["passages"] == 0),
                         "median_top_score": statistics.median([r["top_score"] for r in v])}
                     for k, v in by_kind.items()},
         "edges": edges, "answers": answers, "results": results}, indent=1) + "\n",
        encoding="utf-8")
    print(f"\nreport -> {REPORT.relative_to(ROOT)}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--answers", type=int, default=0,
                   help="also write this many real answers, stratified by kind")
    p.add_argument("--edges", action="store_true", help="run the hostile inputs")
    p.add_argument("--all", action="store_true", help="with --edges, run the 1000 too")
    return asyncio.run(main_async(p.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())

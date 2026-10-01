"""Re-run the 500 questions against the database, the way Phase 4 will search.

    python processing/retest_questions.py            # hybrid search, judged
    python processing/retest_questions.py --plain    # no query expansion, to compare

This is the same test as `check_coverage.py`, but through Postgres instead of a
numpy file, with the production embeddings (`text-embedding-3-large`) and the three
retrieval fixes the earlier run argued for:

1. **8 passages**, not 3 — the earlier test showed 19% -> 28% from depth alone.
2. **Query expansion** through the `synonyms` table before searching, so "licorice"
   reaches *yashtimadhu* and "loose motions" reaches *atisara*.
3. **Hybrid**: vector similarity and full text, blended, so an exact Sanskrit term
   is not blurred away by the embedding.

Each question's verdict is written back to `golden_questions`, which turns the set
into a standing regression test: after any change, run this and compare.
"""

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "processing"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import tag_topics as T  # noqa: E402
from ingest import dsn  # noqa: E402

CACHE = ROOT / "data" / "processed" / "retest_cache.json"
REPORT = ROOT / "data" / "processed" / "reports" / "retest_questions.json"
EMBED_API = "https://api.openai.com/v1/embeddings"
EMBED_MODEL = "text-embedding-3-large"
TOP = 8
WORDS = 130
VECTOR_WEIGHT = 0.7      # the rest goes to full text

PROMPT = """A person searched: "{question}"

Here are the best passages our Charaka Samhita corpus can offer:

{passages}

Judging ONLY by these passages, can this search be answered from our text?
- "yes"    - a passage directly addresses it
- "partly" - a passage touches the topic but does not really answer
- "no"     - none of them is about this

Return ONLY a JSON array with one word: ["yes"] or ["partly"] or ["no"]"""


def embed(texts: list[str], key: str) -> list[list[float]]:
    body = json.dumps({"model": EMBED_MODEL, "input": [t.replace("\n", " ") for t in texts]}).encode()
    request = urllib.request.Request(EMBED_API, data=body, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=180) as response:
        payload = json.load(response)
    return [row["embedding"] for row in sorted(payload["data"], key=lambda r: r["index"])]


async def expand(conn, question: str) -> tuple[str, list[str]]:
    """Add what the book calls the things the user typed.

    A user types "licorice"; the text says "liquorice", *yashtimadhu*, *madhuka*.
    The synonyms table was seeded from the vocabulary for exactly this.
    """
    words = re.findall(r"[a-z]+", question.lower())
    phrases = set(words) | {" ".join(pair) for pair in zip(words, words[1:])}
    rows = await conn.fetch("SELECT phrase, tag FROM synonyms WHERE phrase = ANY($1)", list(phrases))
    added = sorted({r["tag"] for r in rows})
    return (question + (" " + " ".join(added) if added else ""), added)


SEARCH_SQL = """
    WITH near AS (
        SELECT chunk_id, 1 - (embedding::halfvec(3072) <=> $1::halfvec(3072)) AS near_score,
               NULL::real AS text_score
        FROM chunks ORDER BY embedding::halfvec(3072) <=> $1::halfvec(3072) LIMIT 40
    ), worded AS (
        SELECT chunk_id, NULL::real AS near_score,
               ts_rank(search, plainto_tsquery('english', $2)) AS text_score
        FROM chunks WHERE search @@ plainto_tsquery('english', $2)
        ORDER BY text_score DESC LIMIT 40
    ), blended AS (
        SELECT chunk_id,
               $3::real * coalesce(max(near_score), 0) +
               $4::real * coalesce(max(text_score), 0) AS score
        FROM (SELECT * FROM near UNION ALL SELECT * FROM worded) candidates
        GROUP BY chunk_id
    )
    SELECT c.chunk_id, c.citation, b.score, c.english_text
    FROM blended b JOIN chunks c USING (chunk_id)
    ORDER BY b.score DESC LIMIT $5
"""


async def search(conn, vector: list[float], expanded: str, top: int) -> list[dict]:
    """Vector similarity and full text, blended. One query, so Phase 4 can copy it.

    The weights and the limit are bound parameters rather than formatted into the
    SQL: the query text stays constant, which is what lets Postgres reuse the plan.
    """
    literal = "[" + ",".join(f"{v:.7g}" for v in vector) + "]"
    rows = await conn.fetch(SEARCH_SQL, literal, expanded,
                            VECTOR_WEIGHT, round(1 - VECTOR_WEIGHT, 3), top)
    return [dict(r) for r in rows]


async def main_async(args) -> int:
    import asyncpg
    T.load_env()
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise SystemExit("OPENAI_API_KEY not found (put it in .env)")
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    conn = await asyncpg.connect(dsn(), timeout=30)
    try:
        questions = [dict(r) for r in await conn.fetch(
            "SELECT question, category FROM golden_questions ORDER BY question_id")]
        if args.limit:
            questions = questions[: args.limit]
        print(f"{len(questions)} questions against {await conn.fetchval('SELECT count(*) FROM chunks'):,}"
              f" chunks ({'plain' if args.plain else 'expanded'} queries, top {args.top})")

        results, expansions = [], 0
        for start in range(0, len(questions), 64):
            batch = questions[start:start + 64]
            prepared = []
            for row in batch:
                expanded, added = (row["question"], []) if args.plain else await expand(conn, row["question"])
                expansions += bool(added)
                prepared.append((row, expanded, added))
            vectors = embed([e for _, e, _ in prepared], key)
            for (row, expanded, added), vector in zip(prepared, vectors):
                hits = await search(conn, vector, expanded, args.top)
                results.append({"question": row["question"], "category": row["category"],
                                "expanded_with": added,
                                "passages": [{"chunk_id": h["chunk_id"], "citation": h["citation"],
                                              "score": round(float(h["score"]), 3),
                                              "text": " ".join(h["english_text"].split()[:WORDS])}
                                             for h in hits]})
            print(f"  searched {min(start + 64, len(questions))} of {len(questions)}", flush=True)
        print(f"  {expansions} questions gained a Sanskrit term from the synonyms table")

        # ---- judge
        asked = 0
        for row in results:
            passages = "\n\n".join(f"[{n}] {p['citation']}\n{p['text']}"
                                   for n, p in enumerate(row["passages"], 1))
            prompt = PROMPT.format(question=row["question"], passages=passages)
            digest = hashlib.sha256((T.MODEL + prompt).encode()).hexdigest()
            if digest not in cache:
                answer, _, _ = T.ask(prompt, key)
                cache[digest] = answer[0].strip().lower() if answer else "no"
                asked += 1
                if asked % 50 == 0:
                    CACHE.write_text(json.dumps(cache, ensure_ascii=False) + "\n", encoding="utf-8")
                    print(f"    judged {asked} new", flush=True)
            row["verdict"] = cache[digest] if cache[digest] in ("yes", "partly", "no") else "no"
        CACHE.write_text(json.dumps(cache, ensure_ascii=False) + "\n", encoding="utf-8")

        # ---- write the verdicts back: the question set is now a regression test
        await conn.executemany(
            "UPDATE golden_questions SET last_verdict = $2, last_checked = now() WHERE question = $1",
            [(r["question"], r["verdict"]) for r in results])

        overall = Counter(r["verdict"] for r in results)
        total = sum(overall.values())
        print(f"\n{total} questions judged, retrieving {args.top} passages from Postgres")
        for name in ("yes", "partly", "no"):
            print(f"  {name:7} {overall[name]:4}  ({overall[name] / total:.0%})")
        by_cat = defaultdict(Counter)
        for r in results:
            by_cat[r["category"]][r["verdict"]] += 1
        print("\nweakest categories:")
        for category in sorted(by_cat, key=lambda c: by_cat[c]["yes"])[:6]:
            counts = by_cat[category]
            print(f"   {category:18} {counts['yes']:3} yes / {counts['partly']:3} partly / {counts['no']:3} no")
        print("\nstill unanswered:")
        for r in results:
            if r["verdict"] == "no":
                print(f"   [{r['category']}] {r['question']}")

        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text(json.dumps({
            "retrieval": f"{EMBED_MODEL} + full text, blended {VECTOR_WEIGHT}/{round(1 - VECTOR_WEIGHT, 2)}",
            "top": args.top, "expanded": not args.plain,
            "summary": dict(overall), "results": results,
        }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"\nreport -> {REPORT.relative_to(ROOT)}")
    finally:
        await conn.close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plain", action="store_true", help="skip query expansion, to measure its effect")
    parser.add_argument("--top", type=int, default=TOP, help="passages to retrieve")
    parser.add_argument("--limit", type=int, help="only the first N questions")
    args = parser.parse_args()
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())

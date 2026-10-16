"""Check the database against the files that produced it.

    python processing/verify_db.py

``ingest.py`` reports what it wrote. This reads the database back and compares it
with ``data/processed/`` independently: counts, text letter for letter, embeddings
present and the right size, links resolving, tags intact, and the search index
working. Exits non-zero if anything differs, so a bad load cannot pass quietly.
"""

import asyncio
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "processing"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from ingest import dsn  # noqa: E402

PROC = ROOT / "data" / "processed"
LETTERS = re.compile(r"[A-Za-z]")


def letters(text: str) -> int:
    return len(LETTERS.findall(text or ""))


async def main_async() -> int:
    import asyncpg
    chunks = json.loads((PROC / "chunks" / "all_chunks.json").read_text(encoding="utf-8"))
    closing = json.loads((PROC / "chunks" / "closing_lines.json").read_text(encoding="utf-8"))
    vocab = json.loads((ROOT / "processing" / "vocab.json").read_text(encoding="utf-8"))["entries"]
    passages = [p for path in sorted((PROC / "merged").glob("*.json"))
                for p in json.loads(path.read_text(encoding="utf-8"))["passages"]]
    links = {(c["chunk_id"], l["chunk_id"], l["link"]) for c in chunks for l in c.get("explains", [])}
    links |= {(c["chunk_id"], cited, "cites") for c in chunks for cited in c.get("cites", [])}

    results = []

    def check(name, bad, note=""):
        results.append((name, list(bad) if not isinstance(bad, bool) else ([] if bad else ["differs"]), note))

    conn = await asyncpg.connect(dsn(), timeout=20)
    try:
        # ---- counts
        for table, expected in (("chunks", len(chunks)), ("passages", len(passages)),
                                ("closing_lines", len(closing)), ("vocabulary", len(vocab)),
                                ("chunk_links", len(links))):
            got = await conn.fetchval(f"SELECT count(*) FROM {table}")
            check(f"{table}: {got:,} rows (files say {expected:,})", got == expected)

        # ---- the text itself, letter for letter
        rows = {r["chunk_id"]: r for r in await conn.fetch(
            "SELECT chunk_id, english_text, english_alt_text, sanskrit_text, citation,"
            " embedding_text, topic_tags, mentions FROM chunks")}
        missing = [c["chunk_id"] for c in chunks if c["chunk_id"] not in rows]
        check("every chunk from the files is in the database", missing)
        differs = [c["chunk_id"] for c in chunks if c["chunk_id"] in rows
                   and (rows[c["chunk_id"]]["english_text"] != c["english_text"]
                        or rows[c["chunk_id"]]["sanskrit_text"] != c.get("sanskrit_text")
                        or rows[c["chunk_id"]]["citation"] != c["citation"])]
        check("chunk text and citation identical to the files", differs)
        total_db = sum(letters(r["english_text"]) + letters(r["english_alt_text"]) for r in rows.values())
        total_file = sum(letters(c["english_text"]) + letters(c.get("english_alt_text")) for c in chunks)
        check(f"English letters in the database ({total_db:,}) = in the files ({total_file:,})",
              total_db == total_file)
        check("embedding_text identical to the files",
              [c["chunk_id"] for c in chunks if c["chunk_id"] in rows
               and rows[c["chunk_id"]]["embedding_text"] != c["embedding_text"]])

        # ---- tags survived the trip
        check("topic tags identical to the files",
              [c["chunk_id"] for c in chunks if c["chunk_id"] in rows
               and list(rows[c["chunk_id"]]["topic_tags"]) != c["topic_tags"]])
        check("mentions identical to the files",
              [c["chunk_id"] for c in chunks if c["chunk_id"] in rows
               and json.loads(rows[c["chunk_id"]]["mentions"]) != (c.get("mentions") or {})])

        # ---- embeddings
        embedded = await conn.fetchval("SELECT count(*) FROM chunks WHERE embedding IS NOT NULL")
        check(f"every chunk has an embedding ({embedded:,} of {len(chunks):,})", embedded == len(chunks))
        if embedded:
            dims = await conn.fetchval("SELECT vector_dims(embedding) FROM chunks"
                                       " WHERE embedding IS NOT NULL LIMIT 1")
            check(f"embeddings are {dims} dimensions", dims == 3072)
            models = [r["embedding_model"] for r in await conn.fetch(
                "SELECT DISTINCT embedding_model FROM chunks WHERE embedding IS NOT NULL")]
            check(f"one embedding model only: {models}", len(models) == 1)
            # A dead vector would silently retrieve nothing. vector_norm, not
            # l2_norm: the latter is ambiguous across vector/halfvec/sparsevec here.
            check("no embedding is an all-zero vector",
                  [r["chunk_id"] for r in await conn.fetch(
                      "SELECT chunk_id FROM chunks WHERE embedding IS NOT NULL"
                      " AND vector_norm(embedding) = 0")])

        # ---- links resolve both ends
        check("every link points at chunks that exist",
              [r["from_chunk_id"] for r in await conn.fetch("""
                  SELECT from_chunk_id FROM chunk_links l
                  WHERE NOT EXISTS (SELECT 1 FROM chunks c WHERE c.chunk_id = l.from_chunk_id)
                     OR NOT EXISTS (SELECT 1 FROM chunks c WHERE c.chunk_id = l.to_chunk_id)""")])
        explicit = await conn.fetchval("SELECT count(*) FROM chunk_links WHERE kind = 'explicit'")
        check(f"the 537 verified commentary links are there ({explicit})", explicit == 537)

        # ---- the learning tables exist and are seeded
        # Not an equality: the set grows. It started at 500 written by hand, and 92
        # built from Google's most-searched health queries were added on
        # 2026-10-16 because the original set could not see the lay-phrasing work
        # - it scored "0 better, 0 worse" on rows that raised real-world coverage
        # from 55% to 67%. Every confirmed complaint becomes another. So the check
        # is that the regression set is loaded and has not *shrunk*.
        questions = await conn.fetchval("SELECT count(*) FROM golden_questions")
        check(f"the question set is loaded as a regression test ({questions})",
              questions >= 500)
        synonyms = await conn.fetchval("SELECT count(*) FROM synonyms")
        check(f"synonyms seeded for query expansion ({synonyms:,})", synonyms > 1000)
        for table in ("answers_log", "feedback"):
            exists = await conn.fetchval("SELECT to_regclass($1) IS NOT NULL", table)
            check(f"{table} table exists, ready for the first answer", exists)

        # ---- the indexes actually work
        # The query Phase 4 will really run: a vector handed in by the application.
        # What must be true is that the HNSW index WORKS; whether the planner picks
        # it is its own business. With only 3,137 rows a scan costs about 12ms and
        # Postgres reasonably prefers it. The index wins (about 1ms) and will be
        # chosen on its own once the corpus grows.
        if embedded:
            sample = await conn.fetchval(
                "SELECT embedding::text FROM chunks WHERE embedding IS NOT NULL LIMIT 1")
            nearest = f"""SELECT chunk_id FROM chunks
                ORDER BY embedding::halfvec(3072) <=> '{sample}'::halfvec(3072) LIMIT 8"""
            # SET LOCAL would need a transaction; plain SET, then put it back.
            await conn.execute("SET enable_seqscan = off")
            plan = await conn.fetchval(f"EXPLAIN (FORMAT JSON) {nearest}")
            rows_back = await conn.fetch(nearest)
            await conn.execute("SET enable_seqscan = on")
            check("the HNSW vector index answers a nearest-neighbour search",
                  "Index Scan" in str(plan) and len(rows_back) == 8)
            natural = await conn.fetchval(f"EXPLAIN (FORMAT JSON) {nearest}")
            print(f"     (planner's own choice at this size: "
                  f"{'index' if 'Index Scan' in str(natural) else 'sequential scan, about 12ms'})")
        hits = await conn.fetchval(
            "SELECT count(*) FROM chunks WHERE search @@ plainto_tsquery('english', 'fever')")
        check(f"full-text search works ('fever' matches {hits:,} chunks)", hits > 100)
    finally:
        await conn.close()

    failed = 0
    for name, bad, note in results:
        failed += bool(bad)
        print(("OK   " if not bad else "FAIL ") + name + (f"   {bad[:3]}" if bad else "")
              + (f"   [{note}]" if note and bad else ""))
    print("\nRESULT:", "database matches the files" if not failed else f"{failed} checks failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main_async()))

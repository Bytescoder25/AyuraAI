"""Load the corpus into Postgres.

    python processing/ingest.py --schema     # create the tables (safe to repeat)
    python processing/ingest.py              # load everything
    python processing/ingest.py --counts     # what is in the database right now

Reads what Phase 2 produced and writes it to the database named by ``DATABASE_URL``
in ``.env``. **Idempotent**: every row is written by primary key, so running this
twice leaves exactly the same database and a reload after a Phase 2 fix is boring.

Loaded: 3,137 chunks with their embeddings, 4,575 passages, 220 closing lines, the
537 commentary links, 1,242 vocabulary terms, the 500 questions as a regression
test, and the synonyms seeded from the vocabulary so a query can be expanded from
day one. See phase-3-plan.md.
"""

import argparse
import asyncio
import json
import os
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "processing"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import tag_topics as T  # noqa: E402

PROC = ROOT / "data" / "processed"
DIMENSIONS = 3072
CHUNK_COLUMNS = [
    "chunk_id", "chunk_type", "sthana", "sthana_number", "chapter_number", "pada",
    "chapter_title", "chapter_title_sanskrit", "verse_start", "verse_end", "verse_range",
    "part_index", "part_of", "section", "sections", "headings", "citation",
    "commentary_source", "english_text", "english_alt_text", "sanskrit_text",
    "transliteration", "embedding_text", "embedding", "embedding_model", "topic_tags",
    "mentions", "mentions_flat", "passage_ids", "english_sources", "sanskrit_sources", "source_urls",
    "word_count", "embedding_tokens_est", "source_version",
]
SCHEMA = Path(__file__).resolve().parent / "db_setup.sql"
QUESTIONS = ROOT / "data" / "questions" / "user_questions.json"
BATCH = 200


def dsn() -> str:
    """asyncpg wants a plain postgresql:// URL, not SQLAlchemy's +driver form."""
    T.load_env()
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL not found (put it in .env)")
    return re.sub(r"^postgresql\+\w+://", "postgresql://", url)


def vector_literal(values) -> str:
    """pgvector accepts '[0.1,0.2,...]' as text; cheaper than another dependency."""
    return "[" + ",".join(f"{v:.7g}" for v in values) + "]"


async def apply_schema(conn) -> None:
    await conn.execute(SCHEMA.read_text(encoding="utf-8"))
    print(f"  schema applied from {SCHEMA.relative_to(ROOT)}")


async def load_chunks(conn) -> int:
    chunks = json.loads((PROC / "chunks" / "all_chunks.json").read_text(encoding="utf-8"))
    index_path, vectors_path = PROC / "embeddings_index.json", PROC / "embeddings.npy"
    rows, vectors, model = {}, None, None
    if index_path.exists() and vectors_path.exists():
        index = json.loads(index_path.read_text(encoding="utf-8"))
        rows, model = index["chunks"], index["model"]
        vectors = np.load(vectors_path)
    missing = [c["chunk_id"] for c in chunks if c["chunk_id"] not in rows]
    if missing:
        print(f"  WARNING: {len(missing)} chunks have no embedding yet "
              f"(run processing/embed.py); loading their text anyway")

    payload = []
    for c in chunks:
        row = rows.get(c["chunk_id"])
        payload.append((
            c["chunk_id"], c["chunk_type"], c["sthana"], c["sthana_number"], c["chapter_number"],
            c.get("pada"), c.get("chapter_title"), c.get("chapter_title_sanskrit"),
            c.get("verse_start"), c.get("verse_end"), c.get("verse_range"),
            (c.get("part") or {}).get("index"), (c.get("part") or {}).get("of"),
            c.get("section"), c.get("sections") or [], c.get("headings") or [],
            c["citation"], c.get("commentary_source"),
            c["english_text"], c.get("english_alt_text"), c.get("sanskrit_text"),
            c.get("transliteration"), c["embedding_text"],
            vector_literal(vectors[row["row"]]) if row is not None and vectors is not None else None,
            model if row is not None else None,
            c.get("topic_tags") or [], json.dumps(c.get("mentions") or {}),
            sorted({term for terms in (c.get("mentions") or {}).values() for term in terms}),
            c.get("passage_ids") or [], c.get("english_sources") or [], c.get("sanskrit_sources") or [],
            c.get("source_urls") or [], c.get("word_count"), c.get("embedding_tokens_est"),
            c.get("source_version"),
        ))

    # asyncpg's binary COPY has no encoder for pgvector's type, so the vector is
    # staged as text and cast on the way in. COPY is still worth it: 3,137 rows with
    # a 3,072-dimension vector each is a lot of bytes for INSERT round trips.
    await conn.execute("CREATE TEMP TABLE staged_chunks (LIKE chunks INCLUDING DEFAULTS)"
                       " ON COMMIT DROP")
    await conn.execute("ALTER TABLE staged_chunks DROP COLUMN search")
    await conn.execute("ALTER TABLE staged_chunks ALTER COLUMN embedding TYPE text")
    await conn.copy_records_to_table("staged_chunks", records=payload, columns=CHUNK_COLUMNS)
    columns = ", ".join(CHUNK_COLUMNS)
    select = ", ".join(f"embedding::vector({DIMENSIONS})" if c == "embedding" else c
                       for c in CHUNK_COLUMNS)
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in CHUNK_COLUMNS if c != "chunk_id")
    await conn.execute(f"""
        INSERT INTO chunks ({columns}) SELECT {select} FROM staged_chunks
        ON CONFLICT (chunk_id) DO UPDATE SET {updates}""")
    return len(payload)


async def load_passages(conn) -> int:
    rows = []
    for path in sorted((PROC / "merged").glob("*.json")):
        chapter = json.loads(path.read_text(encoding="utf-8"))
        for p in chapter["passages"]:
            rows.append((p["passage_id"], chapter["sthana"], chapter["chapter_number"], p.get("pada"),
                         p["verse_start"], p["verse_end"], p.get("section"), p.get("english"),
                         p.get("english_alt"), p.get("sanskrit"), p.get("transliteration"),
                         p.get("english_source"), p.get("sanskrit_source"), p.get("word_count")))
    await conn.executemany("""
        INSERT INTO passages (passage_id, sthana, chapter_number, pada, verse_start, verse_end,
                              section, english, english_alt, sanskrit, transliteration,
                              english_source, sanskrit_source, word_count)
        VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)
        ON CONFLICT (passage_id) DO UPDATE SET
            english = EXCLUDED.english, english_alt = EXCLUDED.english_alt,
            sanskrit = EXCLUDED.sanskrit, transliteration = EXCLUDED.transliteration,
            section = EXCLUDED.section, word_count = EXCLUDED.word_count""", rows)
    return len(rows)


async def load_closing_lines(conn) -> int:
    rows = [(r["closing_line_id"], r["chapter_slug"], r["sthana"], r["sthana_number"],
             r["chapter_number"], r.get("pada"), r.get("chapter_title"), r["kind"], r.get("label"),
             r.get("sanskrit"), r.get("english"), r.get("source"), r["citation"],
             r.get("source_version"))
            for r in json.loads((PROC / "chunks" / "closing_lines.json").read_text(encoding="utf-8"))]
    await conn.executemany("""
        INSERT INTO closing_lines (closing_line_id, chapter_slug, sthana, sthana_number,
                                   chapter_number, pada, chapter_title, kind, label, sanskrit,
                                   english, source, citation, source_version)
        VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14)
        ON CONFLICT (closing_line_id) DO UPDATE SET
            sanskrit = EXCLUDED.sanskrit, english = EXCLUDED.english,
            citation = EXCLUDED.citation, source_version = EXCLUDED.source_version""", rows)
    return len(rows)


async def load_links(conn) -> int:
    chunks = json.loads((PROC / "chunks" / "all_chunks.json").read_text(encoding="utf-8"))
    rows = {(c["chunk_id"], link["chunk_id"], link["link"])
            for c in chunks for link in c.get("explains", [])}
    rows |= {(c["chunk_id"], cited, "cites") for c in chunks for cited in c.get("cites", [])}
    await conn.execute("DELETE FROM chunk_links")      # links are rebuilt, never appended
    await conn.executemany("""
        INSERT INTO chunk_links (from_chunk_id, to_chunk_id, kind) VALUES ($1,$2,$3)
        ON CONFLICT DO NOTHING""", sorted(rows))
    return len(rows)


async def load_vocabulary(conn) -> int:
    entries = json.loads((ROOT / "processing" / "vocab.json").read_text(encoding="utf-8"))["entries"]
    rows = [(e["tag"], e["category"], e.get("english"), e.get("variants") or [],
             e.get("chunks"), bool(e.get("reviewed"))) for e in entries]
    await conn.executemany("""
        INSERT INTO vocabulary (tag, category, english, variants, chunks, reviewed)
        VALUES ($1,$2,$3,$4,$5,$6)
        ON CONFLICT (tag) DO UPDATE SET category = EXCLUDED.category, english = EXCLUDED.english,
            variants = EXCLUDED.variants, chunks = EXCLUDED.chunks, reviewed = EXCLUDED.reviewed""",
        rows)
    return len(rows)


async def seed_synonyms(conn) -> int:
    """What a user types -> what the book calls it. Seeded so query expansion works
    from day one; feedback adds to it later without a deploy."""
    entries = json.loads((ROOT / "processing" / "vocab.json").read_text(encoding="utf-8"))["entries"]
    known = {e["tag"] for e in entries}
    rows = {}
    for phrase, tag in T.ALIASES.items():          # "purgation" -> virechana
        if tag in known:
            rows[phrase.lower()] = (tag, "alias")
    for e in entries:                              # "fever" -> jwara, from the vocabulary itself
        english = re.sub(r"^(the|a|an)\s+", "", (e["english"] or "").lower()).strip()
        if english and len(english) > 3 and english not in rows and english not in known \
                and not re.search(r"[(),;]", english):
            rows[english] = (e["tag"], "vocabulary")
        for variant in e.get("variants") or []:    # spellings the book does not use
            if variant not in rows and variant not in known:
                rows[variant] = (e["tag"], "vocabulary")
    # Hand-written bridges for what people actually type: "piles", "loose motions",
    # "licorice". These win over the automatic ones, and a target that is not a real
    # vocabulary term is refused rather than silently stored.
    lay = json.loads((ROOT / "processing" / "lay_synonyms.json").read_text(encoding="utf-8"))["terms"]
    unknown = sorted({tag for tag in lay.values() if tag not in known})
    if unknown:
        raise SystemExit(f"lay_synonyms.json points at terms that do not exist: {unknown}")
    rows.update({phrase.lower(): (tag, "lay") for phrase, tag in lay.items()})
    await conn.executemany("""
        INSERT INTO synonyms (phrase, tag, source) VALUES ($1,$2,$3)
        ON CONFLICT (phrase) DO UPDATE SET tag = EXCLUDED.tag, source = EXCLUDED.source""",
        [(p, t, s) for p, (t, s) in rows.items()])
    return len(rows)


async def load_known_gaps(conn) -> int:
    """What the text does not contain, so the service can say so."""
    path = ROOT / "processing" / "known_gaps.json"
    gaps = json.loads(path.read_text(encoding="utf-8"))["gaps"] if path.exists() else {}
    await conn.executemany("""
        INSERT INTO known_gaps (phrase, note, related) VALUES ($1,$2,$3)
        ON CONFLICT (phrase) DO UPDATE SET note = EXCLUDED.note, related = EXCLUDED.related""",
        [(phrase.lower(), g["note"], g.get("related")) for phrase, g in gaps.items()])
    return len(gaps)


async def load_questions(conn) -> int:
    sets = json.loads(QUESTIONS.read_text(encoding="utf-8"))["categories"]
    rows = [(q, category) for category, questions in sets.items() for q in questions]
    await conn.executemany("""
        INSERT INTO golden_questions (question, category) VALUES ($1,$2)
        ON CONFLICT (question) DO UPDATE SET category = EXCLUDED.category""", rows)
    return len(rows)


async def counts(conn) -> None:
    for table in ("chunks", "passages", "closing_lines", "chunk_links", "vocabulary",
                  "synonyms", "golden_questions", "known_gaps", "answers_log", "feedback"):
        n = await conn.fetchval(f"SELECT count(*) FROM {table}")
        print(f"  {table:18} {n:>7,}")
    embedded = await conn.fetchval("SELECT count(*) FROM chunks WHERE embedding IS NOT NULL")
    print(f"  {'(with embedding)':18} {embedded:>7,}")


async def main_async(args) -> int:
    import asyncpg
    conn = await asyncpg.connect(dsn(), timeout=20)
    try:
        if args.schema or args.all:
            await apply_schema(conn)
        if args.counts:
            await counts(conn)
            return 0
        if args.schema and not args.all:
            return 0
        async with conn.transaction():
            print(f"  chunks           {await load_chunks(conn):>7,}")
            print(f"  passages         {await load_passages(conn):>7,}")
            print(f"  closing lines    {await load_closing_lines(conn):>7,}")
            print(f"  links            {await load_links(conn):>7,}")
            print(f"  vocabulary       {await load_vocabulary(conn):>7,}")
            print(f"  synonyms seeded  {await seed_synonyms(conn):>7,}")
            print(f"  questions        {await load_questions(conn):>7,}")
            print(f"  known gaps       {await load_known_gaps(conn):>7,}")
        # Without statistics the planner guesses badly on a freshly loaded table.
        for table in ("chunks", "passages", "closing_lines", "chunk_links", "vocabulary"):
            await conn.execute(f"ANALYZE {table}")
        print("  analyzed")
        print("\nin the database now:")
        await counts(conn)
    finally:
        await conn.close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schema", action="store_true", help="create the tables and stop")
    parser.add_argument("--counts", action="store_true", help="show row counts and stop")
    args = parser.parse_args()
    args.all = not args.schema and not args.counts
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    raise SystemExit(main())

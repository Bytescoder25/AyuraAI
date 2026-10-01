"""Embed every chunk, once, and keep the vectors beside the data.

    python processing/embed.py            # embed what is missing
    python processing/embed.py --check    # report, embed nothing

Model: **text-embedding-3-large**, 3,072 dimensions, about **$0.22** for the whole
corpus of 1.69M tokens. What is embedded is each chunk's ``embedding_text`` exactly
as Phase 2 wrote it: the citation header, then the English. Tags are deliberately
not in it, so a tag fix never costs a re-embedding.

**Resumable, deliberately.** Vectors are written to disk after every batch and a
re-run continues where it stopped. The coverage test lost 2,560 chunks of work to a
rate limit because an earlier version of this code did not do that.

**Only changed text is re-embedded.** Each vector is stored against a hash of the
text it was made from, so re-running after a Phase 2 fix pays only for the chunks
whose text actually changed.

Writes ``data/processed/embeddings.npy`` and ``embeddings_index.json``
(chunk_id -> row, plus the text hash and the model).
"""

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "processing"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from tag_topics import load_env  # noqa: E402

CHUNKS = ROOT / "data" / "processed" / "chunks" / "all_chunks.json"
VECTORS = ROOT / "data" / "processed" / "embeddings.npy"
INDEX = ROOT / "data" / "processed" / "embeddings_index.json"
API = "https://api.openai.com/v1/embeddings"
MODEL = "text-embedding-3-large"
DIMENSIONS = 3072
BATCH = 64          # the corpus is token-heavy; small batches stay under the limit
PAUSE = 0.5
RETRIES = 6
TIMEOUT = 180
PER_MILLION = 0.13  # dollars, text-embedding-3-large


def digest(text: str) -> str:
    return hashlib.sha256((MODEL + text).encode()).hexdigest()[:16]


def embed_batch(texts: list[str], key: str) -> list[list[float]]:
    """One API call, waiting and trying again on a rate limit or a server error."""
    body = json.dumps({"model": MODEL, "input": [t.replace("\n", " ") for t in texts]}).encode()
    for attempt in range(RETRIES):
        request = urllib.request.Request(API, data=body, headers={
            "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                payload = json.load(response)
            return [row["embedding"] for row in sorted(payload["data"], key=lambda r: r["index"])]
        except urllib.error.HTTPError as error:
            if error.code not in (408, 409, 429, 500, 502, 503, 504) or attempt == RETRIES - 1:
                raise
            wait = min(float(error.headers.get("retry-after") or 2 ** attempt), 60)
            print(f"    rate limited, waiting {wait:.0f}s", flush=True)
            time.sleep(wait)
        except (urllib.error.URLError, TimeoutError) as error:
            if attempt == RETRIES - 1:
                raise
            print(f"    {type(error).__name__}, retrying", flush=True)
            time.sleep(2 ** attempt)
    raise RuntimeError("unreachable")


def load_existing() -> tuple[dict, np.ndarray | None]:
    """What has already been embedded: chunk_id -> {row, hash}, and the vectors."""
    if not INDEX.exists() or not VECTORS.exists():
        return {}, None
    index = json.loads(INDEX.read_text(encoding="utf-8"))
    if index.get("model") != MODEL:
        print(f"  the stored vectors are {index.get('model')}, not {MODEL}: starting again")
        return {}, None
    return index["chunks"], np.load(VECTORS)


def save(rows: dict, vectors: np.ndarray) -> None:
    np.save(VECTORS, vectors)
    INDEX.write_text(json.dumps({"model": MODEL, "dimensions": DIMENSIONS,
                                 "count": len(rows), "chunks": rows},
                                ensure_ascii=False) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report what is missing, embed nothing")
    args = parser.parse_args()

    chunks = json.loads(CHUNKS.read_text(encoding="utf-8"))
    rows, vectors = load_existing()
    wanted = {c["chunk_id"]: digest(c["embedding_text"]) for c in chunks}

    fresh = [c for c in chunks
             if c["chunk_id"] not in rows or rows[c["chunk_id"]]["hash"] != wanted[c["chunk_id"]]]
    stale = [cid for cid in rows if cid not in wanted]
    tokens = sum(c["embedding_tokens_est"] for c in fresh)
    print(f"{len(chunks):,} chunks | already embedded {len(rows) - len(stale):,}"
          f" | to embed {len(fresh):,} | gone {len(stale)}")
    if fresh:
        print(f"  about {tokens:,} tokens, ${tokens / 1e6 * PER_MILLION:.2f} with {MODEL}")
    if args.check or not fresh:
        if not fresh and not stale:
            print("  nothing to do: every chunk has a current vector")
        return 0

    key = (load_env(), os.environ.get("OPENAI_API_KEY"))[1]
    if not key:
        raise SystemExit("OPENAI_API_KEY not found (put it in .env)")

    # Rebuild the table: keep the vectors still wanted, append the new ones.
    keep = [(cid, rows[cid]["row"]) for cid in rows if cid in wanted and rows[cid]["hash"] == wanted[cid]]
    table = [vectors[row] for _, row in keep] if keep else []
    new_rows = {cid: {"row": i, "hash": wanted[cid]} for i, (cid, _) in enumerate(keep)}

    done = 0
    for start in range(0, len(fresh), BATCH):
        batch = fresh[start:start + BATCH]
        got = embed_batch([c["embedding_text"] for c in batch], key)
        for chunk, vector in zip(batch, got):
            new_rows[chunk["chunk_id"]] = {"row": len(table), "hash": wanted[chunk["chunk_id"]]}
            table.append(np.asarray(vector, dtype="float32"))
        done += len(batch)
        save(new_rows, np.vstack(table))      # after every batch, on purpose
        print(f"    embedded {done:,} of {len(fresh):,}", flush=True)
        time.sleep(PAUSE)

    final = np.vstack(table)
    save(new_rows, final)
    print(f"\n{len(new_rows):,} vectors of {final.shape[1]} dimensions -> {VECTORS.relative_to(ROOT)}")
    missing = [c["chunk_id"] for c in chunks if c["chunk_id"] not in new_rows]
    if missing:
        print(f"  WARNING: {len(missing)} chunks still have no vector: {missing[:3]}")
        return 1
    print(f"  every chunk has a current vector; spent about ${tokens / 1e6 * PER_MILLION:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

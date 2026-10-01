"""Does the corpus actually answer what people ask?

    python processing/check_coverage.py --llm

Written before Phase 3 on purpose. The search system does not exist yet, so this
stands in for it: BM25 keyword retrieval over the 3,137 chunks, then a second
model pass judging whether the passages it found really answer the question.

`data/questions/user_questions.json` holds 500 questions in everyday English —
what people type into a search box, written without looking at the corpus, so
coverage is judged against real demand rather than against what we happen to hold.

Two retrievers, because the difference matters:

* ``--bm25`` keyword search. Cheap, and a **floor**: it cannot know that "loose
  motions" is *atisara* or that "bloating" is *adhmana*, so it understates badly.
* ``--embed`` the real thing — OpenAI embeddings over the same ``embedding_text``
  Phase 3 will use. About 4 cents for the whole corpus with text-embedding-3-small.
  This is a **test** run; production may use text-embedding-3-large, which scores
  a little better.

Use ``--embed --llm`` for the number worth quoting.

Writes `data/processed/reports/coverage.json` and prints a summary by category.
"""

import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import tag_topics as T  # noqa: E402

QUESTIONS = ROOT / "data" / "questions" / "user_questions.json"
VECTORS = ROOT / "data" / "processed" / "coverage_vectors.npy"
VECTOR_IDS = ROOT / "data" / "processed" / "coverage_vectors_ids.json"
EMBED_MODEL = "text-embedding-3-small"
EMBED_API = "https://api.openai.com/v1/embeddings"
BATCH = 128       # smaller batches sit under the per-minute token limit
PAUSE = 1.0       # seconds between batches, same reason
RETRIES = 6
CHUNKS = ROOT / "data" / "processed" / "chunks" / "all_chunks.json"
CACHE = ROOT / "data" / "processed" / "coverage_cache.json"
REPORT = ROOT / "data" / "processed" / "reports" / "coverage.json"
TOP = 3           # passages shown to the judge
WORDS = 130       # of each passage
WORKERS = 2       # judging 8 passages at a time is token-heavy; stay under the limit
K1, B = 1.5, 0.75

STOP = set("""a an the is are was were be been being do does did of in on at to for from with
by about as into like through after before and or but if then than that this these those it its
my your our their what which who whom how why when where can could should would will shall may
i me we you he she they them not no yes very much many more most some any all each every""".split())

PROMPT = """A person searched: "{question}"

Here are the best passages our Charaka Samhita corpus can offer:

{passages}

Judging ONLY by these passages, can this search be answered from our text?
- "yes"    - a passage directly addresses it
- "partly" - a passage touches the topic but does not really answer
- "no"     - none of them is about this

Return ONLY a JSON array with one word: ["yes"] or ["partly"] or ["no"]"""


def embed_batch(texts: list[str], key: str):
    """One API call, waiting and trying again on a rate limit or a server error."""
    import urllib.error
    import urllib.request
    body = json.dumps({"model": EMBED_MODEL,
                       "input": [t.replace("\n", " ")[:8000] for t in texts]}).encode()
    for attempt in range(RETRIES):
        request = urllib.request.Request(EMBED_API, data=body, headers={
            "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                payload = json.load(response)
            return [row["embedding"] for row in sorted(payload["data"], key=lambda r: r["index"])]
        except urllib.error.HTTPError as error:
            if error.code not in (408, 409, 429, 500, 502, 503, 504) or attempt == RETRIES - 1:
                raise
            wait = float(error.headers.get("retry-after") or 2 ** attempt)
            print(f"    rate limited, waiting {min(wait, 60):.0f}s", flush=True)
            time.sleep(min(wait, 60))
        except (urllib.error.URLError, TimeoutError):
            if attempt == RETRIES - 1:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError("unreachable")


def embed(texts: list[str], key: str):
    out = []
    for start in range(0, len(texts), BATCH):
        out.extend(embed_batch(texts[start:start + BATCH], key))
    return out


def chunk_vectors(chunks: list[dict], key: str):
    """Embed every chunk once, saving after each batch so a rate limit costs nothing.

    The corpus is 1.69M tokens, which can trip the per-minute token limit, so the
    vectors are written to disk as they arrive and a re-run continues where it
    stopped instead of paying for the same chunks twice.
    """
    import numpy as np
    ids = [c["chunk_id"] for c in chunks]
    done = json.loads(VECTOR_IDS.read_text(encoding="utf-8")) if VECTOR_IDS.exists() else []
    have = np.load(VECTORS) if VECTORS.exists() else None
    if done == ids and have is not None and len(have) == len(ids):
        return have
    # Continue only if what is on disk is a clean prefix of what we need.
    start = len(done) if (have is not None and done == ids[:len(done)] and len(have) == len(done)) else 0
    rows = [have[:start]] if start else []
    if start:
        print(f"  {start:,} chunks already embedded, continuing from there")
    else:
        print(f"  embedding {len(chunks):,} chunks with {EMBED_MODEL} (about $0.04)")
    for i in range(start, len(chunks), BATCH):
        batch = [c["embedding_text"] for c in chunks[i:i + BATCH]]
        vectors = np.array(embed_batch(batch, key), dtype="float32")
        vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
        rows.append(vectors)
        np.save(VECTORS, np.vstack(rows))
        VECTOR_IDS.write_text(json.dumps(ids[:i + len(batch)]) + "\n", encoding="utf-8")
        print(f"    embedded {min(i + BATCH, len(chunks)):,} of {len(chunks):,}", flush=True)
        time.sleep(PAUSE)
    return np.vstack(rows)


def words_of(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP and len(w) > 2]


class BM25:
    """Keyword search, standing in for the embeddings that do not exist yet."""

    def __init__(self, documents: list[list[str]]):
        self.docs = documents
        self.length = [len(d) for d in documents]
        self.average = sum(self.length) / len(documents)
        self.freq = [Counter(d) for d in documents]
        seen = Counter(w for d in documents for w in set(d))
        self.idf = {w: math.log(1 + (len(documents) - n + 0.5) / (n + 0.5)) for w, n in seen.items()}

    def top(self, query: list[str], n: int) -> list[tuple[float, int]]:
        scores = defaultdict(float)
        for word in query:
            if word not in self.idf:
                continue
            idf = self.idf[word]
            for i, freq in enumerate(self.freq):
                f = freq.get(word)
                if not f:
                    continue
                scores[i] += idf * f * (K1 + 1) / (f + K1 * (1 - B + B * self.length[i] / self.average))
        return sorted(((s, i) for i, s in scores.items()), reverse=True)[:n]


def main() -> int:
    global TOP
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llm", action="store_true", help="have a second pass judge the passages")
    parser.add_argument("--embed", action="store_true", help="retrieve with real embeddings, as Phase 3 will")
    parser.add_argument("--bm25", action="store_true", help="retrieve with keyword search (a floor)")
    parser.add_argument("--top", type=int, default=TOP, help="how many passages the judge sees")
    parser.add_argument("--limit", type=int, help="only the first N questions, for a quick look")
    args = parser.parse_args()
    TOP = args.top

    chunks = json.loads(CHUNKS.read_text(encoding="utf-8"))
    sets = json.loads(QUESTIONS.read_text(encoding="utf-8"))["categories"]
    questions = [(cat, q) for cat, qs in sets.items() for q in qs]
    if args.limit:
        questions = questions[: args.limit]

    if not args.embed and not args.bm25:
        args.embed = True  # the honest default: retrieve the way production will
    key = None
    if args.embed or args.llm:
        T.load_env()
        key = os.environ.get("OPENAI_API_KEY")
        if not key:
            raise SystemExit("OPENAI_API_KEY not found (put it in .env)")
    print(f"searching {len(chunks):,} chunks for {len(questions)} questions"
          f" ({'embeddings' if args.embed else 'keywords'})")

    if args.embed:
        import numpy as np
        vectors = chunk_vectors(chunks, key)
        asked = np.array(embed([q for _, q in questions], key), dtype="float32")
        asked /= np.linalg.norm(asked, axis=1, keepdims=True)
        ranking = (asked @ vectors.T)
        order = np.argsort(-ranking, axis=1)[:, :TOP]
        hits_per_question = [[(float(ranking[r, i]), int(i)) for i in order[r]]
                             for r in range(len(questions))]
    else:
        # The index holds what a search would see: the text, the titles, and the tags.
        index = BM25([words_of(T.searchable(c) + " " + " ".join(c.get("topic_tags") or [])
                               + " " + " ".join(t for v in (c.get("mentions") or {}).values() for t in v))
                      for c in chunks])
        hits_per_question = [index.top(words_of(q), TOP) for _, q in questions]

    found = []
    for (category, question), hits in zip(questions, hits_per_question):
        found.append({"category": category, "question": question,
                      "passages": [{"chunk_id": chunks[i]["chunk_id"], "citation": chunks[i]["citation"],
                                    "score": round(s, 3),
                                    "text": " ".join(chunks[i]["english_text"].split()[:WORDS])}
                                   for s, i in hits]})

    verdicts = {}
    if args.llm:
        cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
        stats = Counter()

        def judge(row):
            if not row["passages"]:
                return row["question"], "no"
            passages = "\n\n".join(f"[{n}] {p['citation']}\n{p['text']}"
                                   for n, p in enumerate(row["passages"], 1))
            prompt = PROMPT.format(question=row["question"], passages=passages)
            digest = hashlib.sha256((T.MODEL + prompt).encode()).hexdigest()
            if digest in cache:
                stats["cached"] += 1
            else:
                time.sleep(PAUSE)
                answer, _, _ = T.ask(prompt, key)
                cache[digest] = (answer[0].strip().lower() if answer else "no")
                stats["asked"] += 1
            return row["question"], cache[digest]

        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            for n, (question, verdict) in enumerate(pool.map(judge, found), 1):
                verdicts[question] = verdict if verdict in ("yes", "partly", "no") else "no"
                if n % 100 == 0:
                    CACHE.write_text(json.dumps(cache, ensure_ascii=False) + "\n", encoding="utf-8")
                    print(f"  judged {n} of {len(found)}", flush=True)
        CACHE.write_text(json.dumps(cache, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"  GPT-4o-mini: {stats['asked']} asked, {stats['cached']} cached"
              f" (about ${stats['asked'] * 0.00006:.2f})")

    for row in found:
        row["verdict"] = verdicts.get(row["question"])

    if verdicts:
        by_cat = defaultdict(Counter)
        for row in found:
            by_cat[row["category"]][row["verdict"]] += 1
        overall = Counter(v for v in verdicts.values())
        total = sum(overall.values())
        print(f"\n{total} questions judged against the corpus")
        print(f"  answered        {overall['yes']:4}  ({overall['yes']/total:.0%})")
        print(f"  partly answered {overall['partly']:4}  ({overall['partly']/total:.0%})")
        print(f"  not answered    {overall['no']:4}  ({overall['no']/total:.0%})")
        print("\nby category (answered / partly / not):")
        for category in sorted(by_cat, key=lambda c: -by_cat[c]["yes"]):
            counts = by_cat[category]
            n = sum(counts.values())
            print(f"   {category:18} {counts['yes']:3} / {counts['partly']:3} / {counts['no']:3}"
                  f"   {counts['yes']/n:4.0%} answered")
        print("\nsearches the corpus could not answer:")
        for row in found:
            if row["verdict"] == "no":
                print(f"   [{row['category']}] {row['question']}")

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps({
        "questions": len(found),
        "retrieval": f"{EMBED_MODEL} embeddings" if args.embed else "BM25 keyword",
        "note": ("production may use text-embedding-3-large, which scores a little better"
                 if args.embed else
                 "a floor, not a ceiling: keyword search cannot know that 'loose motions' is atisara"),
        "summary": dict(Counter(v for v in verdicts.values())) if verdicts else None,
        "results": found,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"\nreport -> {REPORT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

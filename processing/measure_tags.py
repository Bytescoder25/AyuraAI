"""Measure how accurate the topic tags are, instead of asserting that they read well.

    python processing/measure_tags.py --sample 100

Takes a random sample of chunks (fixed seed, so the number is reproducible), shows
each one's text and its tags to a second pass that never saw the tagging prompt,
and asks tag by tag: is this really a main subject of this passage?

It reports four numbers, because they answer different questions:

* **overall** — how many tags are right;
* **dictionary tags vs the model's own words** — whether the 9% invented tags are
  worse than the rest, which decides whether they are worth keeping;
* **named vs inferred** — whether a tag the passage never writes out is less
  reliable than one it names, which is the real doubt about inferred tags.

Honest limits: the judge is the same model family that did the tagging, so it is a
second opinion, not an independent expert; and it sees the first 400 words of a
chunk. It writes `reports/tag_accuracy.json` and a short list for a human to
spot-check, so the number has a person behind it.
"""

import argparse
import hashlib
import json
import os
import random
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import tag_topics as T  # noqa: E402

CHUNKS = ROOT / "data" / "processed" / "chunks" / "all_chunks.json"
VOCAB = Path(__file__).resolve().parent / "vocab.json"
CACHE = ROOT / "data" / "processed" / "judge_cache.json"
REPORT = ROOT / "data" / "processed" / "reports" / "tag_accuracy.json"
SPOT_CHECK = ROOT / "data" / "processed" / "reports" / "tag_spot_check.md"
SEED = 20260930
WORDS = 400
WORKERS = 4

PROMPT = """Here is a passage from the Charaka Samhita, a classical Ayurveda text.

PASSAGE ({citation}):
{text}

A search system labelled the passage with these subjects:
{tags}

For each label, judge whether it names something this passage is really ABOUT.
Judge it wrong if the passage only mentions it in passing, or if it is not in the passage at all.
Judge it right if it names a main subject, even when the passage uses another word for it.

Return ONLY a JSON array of the words "yes" or "no", one per label, in the same order.
Example for three labels: ["yes", "no", "yes"]"""


def judge_one(chunk: dict, cache: dict, key: str, stats: Counter) -> list[dict]:
    tags = chunk["topic_tags"]
    prompt = PROMPT.format(citation=chunk["citation"],
                           text=" ".join(chunk["english_text"].split()[:WORDS]),
                           tags="\n".join(f"{i}. {t}" for i, t in enumerate(tags, 1)))
    digest = hashlib.sha256((T.MODEL + prompt).encode()).hexdigest()
    if digest in cache:
        stats["cached"] += 1
        verdicts = cache[digest]
    else:
        verdicts, _, _ = T.ask(prompt, key)
        cache[digest] = verdicts
        stats["asked"] += 1
    # One yes/no per label, in our order; anything else counts as unjudged.
    out = []
    for i, tag in enumerate(tags):
        answer = verdicts[i].strip().lower() if i < len(verdicts) else ""
        correct = True if answer.startswith("yes") else False if answer.startswith("no") else None
        out.append({"tag": tag, "correct": correct})
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=int, default=100, help="how many chunks to judge")
    args = parser.parse_args()

    T.load_env()
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise SystemExit("OPENAI_API_KEY not found (put it in .env)")
    chunks = [c for c in json.loads(CHUNKS.read_text(encoding="utf-8")) if c["topic_tags"]]
    known = {e["tag"] for e in json.loads(VOCAB.read_text(encoding="utf-8"))["entries"]}
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    sample = random.Random(SEED).sample(chunks, min(args.sample, len(chunks)))
    stats = Counter()

    print(f"judging {len(sample)} chunks ({sum(len(c['topic_tags']) for c in sample)} tags)")
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(lambda c: judge_one(c, cache, key, stats), sample))
    CACHE.write_text(json.dumps(cache, ensure_ascii=False) + "\n", encoding="utf-8")

    counts = Counter()
    wrong = []
    for chunk, verdicts in zip(sample, results):
        named = {t for tags in chunk["mentions"].values() for t in tags}
        for verdict in verdicts:
            if verdict["correct"] is None:
                counts["unjudged"] += 1
                continue
            kind = "dictionary" if verdict["tag"] in known else "model's own word"
            source = "named in the text" if verdict["tag"] in named else "inferred"
            counts["all"] += 1
            counts[f"all_ok"] += verdict["correct"]
            counts[kind] += 1
            counts[f"{kind}_ok"] += verdict["correct"]
            counts[source] += 1
            counts[f"{source}_ok"] += verdict["correct"]
            if not verdict["correct"]:
                wrong.append({"chunk_id": chunk["chunk_id"], "citation": chunk["citation"],
                              "tag": verdict["tag"], "kind": kind, "source": source})

    def rate(name):
        return counts[f"{name}_ok"] / counts[name] if counts[name] else 0.0

    print(f"\n  overall            {rate('all'):6.1%}  ({counts['all_ok']} of {counts['all']} tags)")
    for name in ("dictionary", "model's own word", "named in the text", "inferred"):
        print(f"  {name:18} {rate(name):6.1%}  ({counts[f'{name}_ok']} of {counts[name]})")
    if counts["unjudged"]:
        print(f"  not judged         {counts['unjudged']}")

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps({
        "sample_chunks": len(sample), "seed": SEED, "judge": T.MODEL,
        "tags_judged": counts["all"],
        "accuracy": {name: round(rate(name), 3) for name in
                     ("all", "dictionary", "model's own word", "named in the text", "inferred")},
        "counts": dict(counts), "wrong": wrong,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    # A short list for a person to check, so the number is not only machine-made.
    lines = ["# Tag spot check", "",
             "Twenty tags from the measured sample, for a human to confirm. Tick the ones",
             "you disagree with and tell Claude; the measurement is only as good as this.", ""]
    for row in random.Random(SEED).sample(wrong or [], min(10, len(wrong))):
        lines.append(f"- **{row['tag']}** on {row['citation']} — the judge called this **wrong** ({row['source']})")
    for chunk, verdicts in list(zip(sample, results))[:10]:
        ok = [v["tag"] for v in verdicts if v["correct"]]
        if ok:
            lines.append(f"- **{', '.join(ok[:4])}** on {chunk['citation']} — judged right")
    SPOT_CHECK.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nreport -> {REPORT.relative_to(ROOT)} | spot check -> {SPOT_CHECK.relative_to(ROOT)}")
    print(f"GPT-4o-mini: {stats['asked']} asked, {stats['cached']} cached")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

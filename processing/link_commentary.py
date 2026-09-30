"""Link a commentary chunk to the verses it explains, and measure before trusting it.

    python processing/link_commentary.py --measure   # score the method, write nothing
    python processing/link_commentary.py --apply     # write the links it earns

Only 537 links are certain, because the commentary names the verse ("[9-13]",
"Cha.Sa. Sutra Sthana 13/9"). The other 1,212 commentary chunks know their chapter
and nothing more, so opening a verse does not bring its explanation along.

Text similarity alone was measured at 90% precision — one wrong reference in ten,
which is too many for a citation. This asks the model a narrower question instead:
*does this commentary explain these verses, yes or no?* A yes/no judgement on one
pair is far easier to get right than picking the best verse out of many.

**The method is scored before it is used.** The 537 certain links are the answer
key: the same procedure runs on the chunks that have them, and its yes/no answers
are compared with what the commentary itself declares. Links are written only if
precision reaches PRECISION_FLOOR on that key.

Precision there is a *lower bound*: a commentary may genuinely explain a verse it
never names, so some "wrong" answers are really the method finding an unnamed link.

Every answer is cached in `data/processed/link_cache.json`, so re-running costs
nothing and `chunk.py` can restore the links without asking again.
"""

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import chunk as chunking  # noqa: E402
from tag_topics import load_env  # noqa: E402

CHUNKS = ROOT / "data" / "processed" / "chunks" / "all_chunks.json"
CACHE = ROOT / "data" / "processed" / "link_cache.json"
REPORT = ROOT / "data" / "processed" / "reports" / "link_report.json"
API = "https://api.openai.com/v1/chat/completions"
MODEL = "gpt-4o-mini"
CANDIDATES = 3          # verses per commentary chunk to consider
VERSE_WORDS = 160       # how much of each side the model sees
COMMENT_WORDS = 220
PRECISION_FLOOR = 0.95  # below this the links are not written
WORKERS = 4
RETRIES = 6
TIMEOUT = 60

PROMPT = """Below are verses from the Charaka Samhita and a piece of a modern commentary on the SAME chapter.

VERSES ({citation}):
{verse}

COMMENTARY:
{commentary}

Does the commentary explain, discuss or elaborate on THESE PARTICULAR verses?
Answer "no" if it only belongs to the same chapter or discusses a different topic.
Answer with one word: yes or no."""


def shorten(text: str, words: int) -> str:
    return " ".join(text.split()[:words])


def ask(prompt: str, key: str) -> str:
    body = json.dumps({"model": MODEL, "temperature": 0, "max_tokens": 3,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    request = urllib.request.Request(API, data=body, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    for attempt in range(RETRIES):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                answer = json.load(response)["choices"][0]["message"]["content"]
                return answer.strip().lower()[:3]
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == RETRIES - 1:
                raise
            wait = float(error.headers.get("retry-after") or 2 ** attempt)
            time.sleep(min(wait, 60))
        except (urllib.error.URLError, TimeoutError):
            if attempt == RETRIES - 1:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError("unreachable")


def pairs_for(chunks: list[dict]) -> dict:
    """Commentary chunk -> its best CANDIDATES verse chunks in the same chapter."""
    verses = {}
    for c in chunks:
        if c["chunk_type"] == "verse":
            verses.setdefault((c["sthana"], c["chapter_number"]), []).append(c)
    matchers = {place: chunking.ChapterMatcher(group) for place, group in verses.items()}
    out = {}
    for c in chunks:
        if c["chunk_type"] != "commentary":
            continue
        matcher = matchers.get((c["sthana"], c["chapter_number"]))
        if not matcher:
            continue
        out[c["chunk_id"]] = [v for _, v in matcher.ranked(c["english_text"])[:CANDIDATES]]
    return out


def judge(todo: list[tuple], cache: dict, key: str, stats: Counter) -> None:
    """Fill the cache with a yes/no for every (commentary, verse) pair given."""
    def one(pair):
        commentary, verse = pair
        prompt = PROMPT.format(citation=verse["citation"],
                               verse=shorten(verse["english_text"], VERSE_WORDS),
                               commentary=shorten(commentary["english_text"], COMMENT_WORDS))
        digest = hashlib.sha256((MODEL + prompt).encode()).hexdigest()
        if digest in cache:
            stats["cached"] += 1
            return
        cache[digest] = ask(prompt, key).startswith("yes")
        stats["asked"] += 1

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for n, _ in enumerate(pool.map(one, todo), 1):
            if n % 200 == 0:
                CACHE.write_text(json.dumps(cache) + "\n", encoding="utf-8")
                print(f"    {n:,} of {len(todo):,} pairs", flush=True)
    CACHE.write_text(json.dumps(cache) + "\n", encoding="utf-8")


def says_yes(commentary: dict, verse: dict, cache: dict):
    prompt = PROMPT.format(citation=verse["citation"],
                           verse=shorten(verse["english_text"], VERSE_WORDS),
                           commentary=shorten(commentary["english_text"], COMMENT_WORDS))
    return cache.get(hashlib.sha256((MODEL + prompt).encode()).hexdigest())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--measure", action="store_true", help="score against the 537 certain links")
    parser.add_argument("--apply", action="store_true", help="write the links, if the score allows")
    args = parser.parse_args()

    load_env()
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise SystemExit("OPENAI_API_KEY not found (put it in .env)")
    chunks = json.loads(CHUNKS.read_text(encoding="utf-8"))
    by_id = {c["chunk_id"]: c for c in chunks}
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    candidates = pairs_for(chunks)
    stats = Counter()

    # ---- measure on the chunks whose links the commentary itself declares
    known = [c for c in chunks if c["chunk_type"] == "commentary"
             and any(l["link"] == "explicit" for l in c["explains"])]
    todo = [(c, v) for c in known for v in candidates.get(c["chunk_id"], [])]
    print(f"measuring on {len(known)} commentary chunks with certain links ({len(todo):,} pairs)")
    judge(todo, cache, key, stats)

    true_positive = false_positive = missed = 0
    for c in known:
        truth = {l["chunk_id"] for l in c["explains"] if l["link"] == "explicit"}
        for verse in candidates.get(c["chunk_id"], []):
            answer = says_yes(c, verse, cache)
            if answer and verse["chunk_id"] in truth:
                true_positive += 1
            elif answer:
                false_positive += 1
            elif verse["chunk_id"] in truth:
                missed += 1
    precision = true_positive / max(true_positive + false_positive, 1)
    recall = true_positive / max(true_positive + missed, 1)
    print(f"  agreed with the commentary's own reference: {true_positive}")
    print(f"  said yes to a verse it does not name:       {false_positive}   (some are real, unnamed links)")
    print(f"  said no to a verse it does name:            {missed}")
    print(f"  precision {precision:.1%} (floor {PRECISION_FLOOR:.0%}) | recall {recall:.1%}")

    report = {"model": MODEL, "candidates_per_chunk": CANDIDATES, "precision_floor": PRECISION_FLOOR,
              "measured": {"chunks": len(known), "pairs": len(todo), "precision": round(precision, 3),
                           "recall": round(recall, 3), "agreed": true_positive,
                           "yes_to_unnamed": false_positive, "no_to_named": missed},
              "asked": stats["asked"], "cached": stats["cached"]}

    if args.apply:
        if precision < PRECISION_FLOOR:
            print(f"\nprecision below the floor: writing nothing, links stay chapter-level")
            report["applied"] = False
        else:
            unlinked = [c for c in chunks if c["chunk_type"] == "commentary" and not c["explains"]]
            todo = [(c, v) for c in unlinked for v in candidates.get(c["chunk_id"], [])]
            print(f"\nasking about {len(unlinked):,} unlinked commentary chunks ({len(todo):,} pairs)")
            judge(todo, cache, key, stats)
            added = 0
            for c in unlinked:
                for verse in candidates.get(c["chunk_id"], []):
                    if says_yes(c, verse, cache):
                        c["explains"].append({"chunk_id": verse["chunk_id"], "link": "confirmed"})
                        by_id[verse["chunk_id"]]["commentary_links"].append(
                            {"chunk_id": c["chunk_id"], "link": "confirmed"})
                        added += 1
            CHUNKS.write_text(json.dumps(chunks, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            linked = sum(1 for c in chunks if c["chunk_type"] == "commentary" and c["explains"])
            withcom = sum(1 for c in chunks if c["chunk_type"] == "verse" and c["commentary_links"])
            print(f"  added {added:,} confirmed links")
            print(f"  commentary chunks now tied to a verse: {linked:,} of "
                  f"{sum(1 for c in chunks if c['chunk_type'] == 'commentary'):,}")
            print(f"  verse chunks with commentary attached: {withcom:,}")
            report.update({"applied": True, "confirmed_links_added": added,
                           "commentary_linked": linked, "verse_with_commentary": withcom})

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"\nGPT-4o-mini: {stats['asked']:,} asked, {stats['cached']:,} cached"
          f" (about ${stats['asked'] * 0.00012:.2f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

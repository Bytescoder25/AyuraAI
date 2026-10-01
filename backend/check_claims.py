"""Did the answer add something the passages never said?

Two checks, deliberately narrow, because a broad one was measured and found
useless: asking a model "is this supported?" flagged 40% of answers, and reading
them showed most flags were ordinary rewording.

**Rewording is the job, not a fault.** "Ghee is the best among fats" and "the text
considers ghee the finest of the fats" are the same statement. Neither check below
looks at phrasing.

1. **A name the passages never used** — mechanical and exact. The answer says
   "rasayana therapies like chyawanprash"; the passages never say chyawanprash.
   Checked against the 1,249-term vocabulary and the `mentions_flat` column, so
   there is no opinion involved.
2. **A contradiction or a dropped condition** — this one needs a model, because
   "should be avoided in the vata type" and "is recommended for fever" share their
   words and reverse the instruction. The question asked is narrow on purpose.

Each flagged name is then sorted into a bucket that says what to do about it:

* **in the text, another spelling** - add one line to `lay_synonyms.json`; free,
  no re-embedding, fixes it for everyone. (Measured: "chyawanprash" is absent, but
  "chyavanaprasha" is in 6 chunks. The answer was not invented - search missed it.)
* **not in the text at all** - a real gap; record it so the system says so.
* **false alarm** - an ordinary English word that happens to be a term.
"""

import argparse
import asyncio
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "processing"))

from backend.config import get_settings  # noqa: E402
from backend.rag import pipeline  # noqa: E402
from backend.services import llm  # noqa: E402

REPORT = ROOT / "data" / "processed" / "reports" / "claim_check.json"
SUGGESTIONS = ROOT / "data" / "processed" / "reports" / "suggested_synonyms.json"
CONCURRENCY = 3
SEED = 20261001

CONTRADICTION = """Below are passages from a classical text and an answer written from them.

PASSAGES:
{passages}

ANSWER:
{answer}

Find places where the answer REVERSES a passage, or DROPS a condition the passage
attaches. Nothing else is a fault.

A fault looks like this:
  passage: "in the vata type of fever, fasting should be avoided"
  answer:  "fasting is advised in fever"              <- condition dropped, meaning reversed

NOT faults, and you must not report them:
  - the answer using different words for the same thing;
  - the answer summarising or combining passages;
  - the answer saying something is not covered;
  - any statement that is simply true of the passages.

For each real fault return an object with the exact passage wording and the answer
wording:
[{{"passage_says": "...", "answer_says": "...", "fault": "reversed"}}]

Return [] if there are no faults. Most answers have none; [] is the normal result."""


def _verified(claims: list, passages) -> list[dict]:
    """Keep only the faults whose quoted passage really is in the passages.

    The judge was measured listing ordinary statements as faults. Requiring it to
    quote the passage, and then checking that quote exists, throws out the ones it
    simply made up - the judge is checked the same way the answer is.
    """
    body = re.sub(r"\s+", " ", " ".join(p.text for p in passages).lower())
    kept = []
    for claim in claims:
        if not isinstance(claim, dict):
            continue
        quote = re.sub(r"\s+", " ", str(claim.get("passage_says", "")).lower()).strip(' ."')
        if len(quote) < 15:
            continue
        words = quote.split()
        # the judge paraphrases its own quote, so match on a distinctive run of it
        if any(" ".join(words[i:i + 5]) in body for i in range(max(1, len(words) - 4))):
            kept.append({"passage": claim.get("passage_says"),
                         "answer": claim.get("answer_says"),
                         "fault": claim.get("fault", "reversed")})
    return kept


async def vocabulary(conn) -> dict[str, set[str]]:
    """Every term we know, and the spellings that reach it."""
    terms: dict[str, set[str]] = {}
    for row in await conn.fetch("SELECT tag, variants FROM vocabulary"):
        terms[row["tag"]] = {row["tag"], *(row["variants"] or [])}
    return terms


# Words that are about the book rather than in it.
NOT_A_CLAIM = {"charaka", "caraka", "samhita", "sthana", "ayurveda", "ayurvedic", "sutrasthana",
               "chikitsasthana", "nidanasthana", "vimanasthana", "sharirasthana", "indriyasthana",
               "kalpasthana", "siddhisthana", "vimarsha", "tattva", "vidhi", "commentary",
               "carakasamhitaonline", "passages", "passage", "citation", "chapter", "verse"}


def names_in(text: str, terms: dict[str, set[str]]) -> set[str]:
    """Which vocabulary terms this text names, by any of their spellings."""
    lowered = f" {re.sub(r'[^a-z ]+', ' ', text.lower())} "
    found = set()
    for tag, spellings in terms.items():
        for spelling in spellings:
            if len(spelling) > 4 and f" {spelling} " in lowered:
                found.add(tag)
                break
    return found


SUFFIXES = ("ationally", "ication", "ations", "ation", "ingly", "ically", "ities", "ity",
            "ness", "ments", "ment", "edly", "ing", "ely", "est", "ers", "er", "ed", "ly",
            "es", "s", "d")


def looks_english(word: str, english: set[str]) -> bool:
    """The system word list holds base forms only: "recommend" is there, but not
    "recommended". Strip the ending and ask again, or every past tense in the
    answer is reported as a Sanskrit term."""
    if word in english:
        return True
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            stem = word[: -len(suffix)]
            if stem in english or f"{stem}e" in english:
                return True
            if len(stem) > 3 and stem[-1] == stem[-2] and stem[:-1] in english:
                return True          # "stopped" -> "stopp" -> "stop"
    # -y words: injuries -> injury, healthier -> healthy, identifies -> identify
    for suffix in ("ies", "ier", "iest", "ied"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            if f"{word[: -len(suffix)]}y" in english:
                return True
    return False


# English the 1913 word list never heard of. A shape heuristic was tried instead
# and rejected: it matched "chyawanprash" but not "virechana", so it would have
# missed real inventions - and a checker that misses is worse than one that is noisy.
MODERN_ENGLISH = {
    "lifestyle", "lifestyles", "detox", "detoxification", "mindset", "autoimmune",
    "wellness", "antioxidant", "antioxidants", "probiotic", "probiotics", "metabolic",
    "metabolism", "immunity", "immune", "stress", "stressors", "holistic", "dyslipidemia",
    "hypertension", "diabetes", "diabetic", "cholesterol", "nutrient", "nutrients",
    "nutrition", "nutritional", "hormonal", "hormone", "hormones", "inflammation",
    "inflammatory", "psychological", "psychosomatic", "cognitive", "wellbeing",
}


def term_key(word: str) -> str:
    """One key for "dosha" and "doshas", so a plural is not reported as new."""
    return re.sub(r"s$", "", word)      # doshas -> dosha, not dosh


def sanskrit_words(text: str, english: set[str]) -> set[str]:
    """Every non-English word the text uses.

    The vocabulary cannot be the only net: the word that started all this,
    *chyawanprash*, is not a vocabulary entry, which is exactly why it slipped
    through. Anything that is not an English word and not a name for the book
    itself is a term the answer is asserting, and it must come from the passages.
    """
    words = set(re.findall(r"[a-z]{5,}", re.sub(r"\[[^\]]*\]", " ", text.lower())))
    return {w for w in words
            if w not in NOT_A_CLAIM
            and w not in MODERN_ENGLISH
            and not looks_english(w, english)}


async def bucket_for(conn, name: str) -> tuple[str, str | None]:
    """What to do about a name the passages never used.

    The question "is this word anywhere in the corpus?" is mechanical, and it is
    what separates a search failure from an invention.
    """
    row = await conn.fetchrow("""
        SELECT citation FROM chunks
        WHERE english_text ILIKE '%'||$1||'%' OR mentions_flat && ARRAY[$1]
        LIMIT 1""", name)
    if row:
        return "in_the_text", row["citation"]

    # The same word under another spelling. "chyawanprash" is nowhere in the
    # corpus; "chyavanaprasha" is, in six chunks - so this is a search failure to
    # fix with a synonym, not an invention. w/v and sh/s are the usual swaps.
    for variant in {name.replace("w", "v"), name.replace("v", "w")}:
        stem = variant[:6]
        if len(stem) < 5:
            continue
        row = await conn.fetchrow(
            "SELECT citation FROM chunks WHERE english_text ILIKE '%'||$1||'%' LIMIT 1", stem)
        if row:
            return "in_the_text_differently_spelled", row["citation"]
    return "not_in_the_text", None


async def check_one(conn, question: str, settings, terms: dict, english: set) -> dict:
    result = await pipeline.answer_question(conn, question, settings)
    if not result.passages:
        return {"question": question, "added_names": [], "contradictions": [], "clean": True}

    given = set()
    for row in await conn.fetch(
            "SELECT mentions_flat FROM chunks WHERE chunk_id = ANY($1::text[])",
            [p.chunk_id for p in result.passages]):
        given |= set(row["mentions_flat"] or [])
    # ...plus anything the passage text names, in case tagging missed it
    given |= names_in(" ".join(p.text for p in result.passages), terms)

    # Two nets: known vocabulary terms, and any non-English word at all.
    passage_text = " ".join(p.text for p in result.passages)
    said_in_passages = sanskrit_words(passage_text, english)
    said_keys = {term_key(w) for w in said_in_passages} | {term_key(g) for g in given}
    fresh = {w for w in sanskrit_words(result.answer, english) if term_key(w) not in said_keys}
    added = sorted((names_in(result.answer, terms) - given) | fresh)
    contradictions = []
    if result.answer.strip():
        from backend.rag.prompts import passages_block
        text, _ = await llm.complete(
            "You check an answer against its sources. You are brief and you ignore rewording.",
            CONTRADICTION.format(passages=passages_block(result.passages, 220),
                                 answer=result.answer),
            settings, temperature=0, max_tokens=300)
        match = re.search(r"\[.*\]", text, re.S)
        try:
            contradictions = _verified(json.loads(match.group(0)), result.passages) if match else []
        except json.JSONDecodeError:
            contradictions = []

    return {"question": question, "answer": result.answer,
            "added_names": added, "contradictions": contradictions,
            "clean": not added and not contradictions}


async def main_async(args) -> int:
    import asyncpg
    import random

    settings = get_settings()
    pool = await asyncpg.create_pool(settings.database_url, min_size=2,
                                     max_size=CONCURRENCY + 1, command_timeout=120)
    try:
        async with pool.acquire() as conn:
            terms = await vocabulary(conn)
            import vocab as V
            english = V.english_words(json.loads(
                (ROOT / "processing" / "vocab.json").read_text(encoding="utf-8")))
            questions = [r["question"] for r in await conn.fetch(
                "SELECT question FROM golden_questions ORDER BY question_id")]
        sample = random.Random(SEED).sample(questions, min(args.sample, len(questions)))
        print(f"checking {len(sample)} answers against {len(terms):,} terms and {len(english):,} English words")

        limit = asyncio.Semaphore(CONCURRENCY)
        done = 0

        async def one(question):
            nonlocal done
            async with limit, pool.acquire() as conn:
                try:
                    row = await check_one(conn, question, settings, terms, english)
                except Exception as error:  # noqa: BLE001
                    row = {"question": question, "error": str(error)[:150], "clean": False}
                done += 1
                if done % 10 == 0:
                    print(f"  {done} of {len(sample)}", flush=True)
                return row

        rows = await asyncio.gather(*(one(q) for q in sample))

        # ---- sort every added name into the bucket that says what to do
        async with pool.acquire() as conn:
            buckets: dict[str, dict] = {}
            for name in sorted({n for r in rows for n in r.get("added_names", [])}):
                kind, where = await bucket_for(conn, name)
                buckets[name] = {"bucket": kind, "example": where,
                                 "answers": [r["question"] for r in rows
                                             if name in r.get("added_names", [])]}
    finally:
        await pool.close()

    good = [r for r in rows if "error" not in r]
    counts = Counter()
    for r in good:
        counts["answers"] += 1
        counts["clean"] += r["clean"]
        counts["added_a_name"] += bool(r["added_names"])
        counts["contradicted"] += bool(r["contradictions"])
    n = max(counts["answers"], 1)

    print(f"\n{counts['answers']} answers checked")
    print(f"  clean                              {counts['clean']:4}  ({counts['clean']/n:.0%})")
    print(f"  named something not in the passages {counts['added_a_name']:4}  ({counts['added_a_name']/n:.0%})")
    print(f"  contradicted or dropped a condition {counts['contradicted']:4}  ({counts['contradicted']/n:.0%})")

    by_bucket = Counter(b["bucket"] for b in buckets.values())
    print(f"\n{len(buckets)} distinct names added. What to do about them:")
    print(f"  in the text, same spelling      {by_bucket['in_the_text']:3}  -> retrieval missed it")
    print(f"  in the text, SPELLED DIFFERENTLY {by_bucket['in_the_text_differently_spelled']:3}"
          f"  -> add a synonym, free")
    print(f"  not in the text at all          {by_bucket['not_in_the_text']:3}  -> a real gap")
    for name, info in list(buckets.items())[:10]:
        where = f" e.g. {info['example'][:46]}" if info["example"] else ""
        print(f"    {name:18} [{info['bucket']}]{where}")

    fixable = {name: info for name, info in buckets.items()
               if info["bucket"].startswith("in_the_text")}
    SUGGESTIONS.parent.mkdir(parents=True, exist_ok=True)
    SUGGESTIONS.write_text(json.dumps({
        "how": "Each of these is already in the corpus; the search did not reach it. "
               "Add the spelling a user would type to processing/lay_synonyms.json, "
               "then re-run embedding/ingest.py. No re-embedding is needed.",
        "candidates": fixable}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    REPORT.write_text(json.dumps({
        "sample": counts["answers"], "counts": dict(counts),
        "buckets": buckets, "results": rows}, ensure_ascii=False, indent=1) + "\n",
        encoding="utf-8")
    print(f"\nreport -> {REPORT.relative_to(ROOT)}")
    print(f"things to fix -> {SUGGESTIONS.relative_to(ROOT)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=int, default=40)
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())

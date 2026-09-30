"""Phase 2, step 4b — tag every chunk: what it mentions, and what it is mainly about.

    python processing/tag_topics.py                 # dictionary tags only (free)
    python processing/tag_topics.py --llm           # add main topics with GPT-4o-mini
    python processing/tag_topics.py --llm --sample 30   # try it on 30 chunks first

Two fields, because they answer different questions:

* ``mentions`` — every vocabulary term the chunk names, by category (dosha, taste,
  disease, therapy, herb, diet, body, concept …). Exact, repeatable, free. One
  chunk can name thirty herbs, and all thirty belong here.
* ``topic_tags`` — the 3 to 8 subjects the chunk is *mainly* about. GPT-4o-mini
  chooses them from the terms the chunk mentions (so they stay grounded in our
  vocabulary) and may add at most two it finds missing.

Neither goes into ``embedding_text``, so tags can be re-generated at any time
without re-embedding. Answers are cached by model and text, so a second run
costs nothing, and the run can be stopped and resumed.

Needs ``OPENAI_API_KEY`` in .env for --llm. Reports to
data/processed/reports/topic_tags_summary.json.
"""

import argparse
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHUNKS = ROOT / "data" / "processed" / "chunks" / "all_chunks.json"
VOCAB = Path(__file__).resolve().parent / "vocab.json"
REPORTS = ROOT / "data" / "processed" / "reports"
CACHE = ROOT / "data" / "processed" / "tag_cache.json"
ENV = ROOT / ".env"

MODEL = "gpt-4o-mini"
API = "https://api.openai.com/v1/chat/completions"
PRICES = {"gpt-4o-mini": (0.15 / 1_000_000, 0.60 / 1_000_000)}  # per input / output token
MAX_WORDS = 400      # of the chunk text sent to the model
MAX_TAGS = 8
MAX_NEW_TAGS = 2      # and NEW_TAGS_WITHOUT_MENTIONS where the chunk names no known term
NEW_TAGS_WITHOUT_MENTIONS = 5
GENERIC_TAGS = {"disease", "diseases", "therapy", "therapies", "treatment", "diet", "medicine",
                "health", "ayurveda", "classification", "description", "management", "general",
                "pain", "symptoms", "signs", "properties", "qualities", "effects",
                # Sanskrit-looking words the model builds that the book never uses.
                "avarna", "majjadhatu"}
# What the model tends to propose -> the term this project uses. Its own suggestions
# showed what was missing; the rest were added to the vocabulary instead.
ALIASES = {
    "purgation": "virechana", "purgative": "virechana", "purgatives": "virechana",
    "emesis": "vamana", "purification": "shodhana", "oleation": "snehana", "unction": "snehana",
    "fomentation": "swedana", "sudation": "swedana", "enema": "basti", "errhine": "nasya",
    "vatika": "vataja", "paittika": "pittaja", "kaphika": "kaphaja", "shlaishmika": "kaphaja",
    "digestion": "agni", "indigestion": "ajirna", "obesity": "sthaulya", "emaciation": "karshya",
    "edema": "shotha", "oedema": "shotha", "anemia": "pandu", "anaemia": "pandu",
    "dyspnea": "shwasa", "dyspnoea": "shwasa", "cough": "kasa", "fever": "jwara",
    "physician": "bhishaja", "pregnancy": "garbha", "conception": "garbha", "progeny": "apatya",
    "virility": "vajikarana", "virilification": "vajikarana", "longevity": "ayu",
    "prognosis": "sadhyasadhyata", "knowledge": "jnana", "immunity": "vyadhikshamatva",
    "sharira": "shareera", "veerya": "virya", "santarpaniya": "santarpana",
    "santarpanajanya": "santarpana",
    # Spellings the model reached for that we already hold under another one.
    # "samana" (samana vata) is deliberately NOT folded into "shamana" (pacifying):
    # the spelling key collapses sh/s, but they are two different words.
    "shvasa": "shwasa", "sotha": "shotha", "aragwadha": "aragvadha", "dhumapana": "dhoomapana",
    "marmas": "marma", "teekshna": "tikshna", "tvacha": "twacha", "shaithilya": "saithilya",
    "amalaka": "aamalaka", "yonivyapat": "yonivyapad", "sattva": "satva", "vayu": "vata",
    # English words the model used for a term we hold in Sanskrit.
    "anorexia": "arochaka", "ghee": "ghrita", "soul": "atma", "diabetes": "madhumeha",
    "mind": "manas", "constipation": "vibandha", "heart": "hridaya", "surgery": "shastra",
    "hemorrhoids": "arsha", "haemorrhoids": "arsha", "diarrhea": "atisara", "diarrhoea": "atisara",
    "impotency": "klaibya", "phthisis": "rajayakshma", "debate": "vada",
    "ushira": "usheera", "atman": "atma", "consciousness": "sanjna", "diagnosis": "nidana",
    "therapeutics": "chikitsa", "medicated ghee": "ghrita", "herbs": "aushadhi",
    "bottle gourd": "alabu", "ropan": "ropana",
}
WORKERS = 4
SAVE_EVERY = 100      # answers, so an interrupted run keeps what it paid for
TIMEOUT = 60
RETRIES = 6
BACKOFF = 4           # seconds, doubling: the API answers 429 when asked too fast

# An English meaning too general to match on: "oil", "water", "food" would tag everything.
COMMON_SURFACE = 0.15   # an English meaning found in more chunks than this is not searched for
TOO_GENERAL = {
    "oil", "water", "milk", "food", "time", "season", "action", "disease", "measure", "site",
    "body", "quality", "taste", "strength", "medicine", "substance", "sign", "cause", "stage",
    "wine", "salt", "sugar", "honey", "curd", "whey", "soul", "mind", "age", "memory", "mobile",
    "soft", "hard", "rough", "light", "heavy", "cold", "hot", "dry", "slow", "sharp", "stable",
    "subtle", "gross", "liquid", "dense", "sweet", "sour", "salty", "pungent", "bitter", "wind",
    "bile", "phlegm", "blood", "bone", "fat", "muscle", "semen", "urine", "sweat", "hair", "skin",
    "eye", "ear", "nose", "mouth", "tooth", "tongue", "vein", "joint", "limb", "head", "heart",
    "navel", "stomach", "colon", "liver", "spleen", "rectum", "vagina", "uterus", "treatment",
    "world", "swelling", "conduct", "example", "debate",
    "procedure", "powder", "pill", "paste", "formulation", "healthy", "patient", "physician",
    "person", "people", "knowledge", "progeny", "liberation", "prognosis", "attendant", "site",
}

PROMPT = """You tag passages of the Charaka Samhita, a classical Ayurveda text, for a search system.

Return ONLY a JSON array of {low} to {high} lowercase tags naming what this passage is MAINLY about.
Choose from the terms it mentions, listed below. You may add at most {new} tags of your own if a main
subject is missing from that list; use the classical Sanskrit term where there is one.

Rules:
- Prefer the disease, therapy, body system or concept the passage is about.
- Do not tag something merely named in passing: a herb, a taste or a quality
  (guru, snigdha, ushna) belongs in the tags only if the passage is about it.
- Judge a term by how it is used here, not by its dictionary meaning.
- Fewer, accurate tags are better than many.
- Never use a generic word as a tag: disease, therapy, treatment, diet, medicine,
  health, ayurveda, classification, description.

Terms mentioned: {mentions}

Passage ({kind}, {citation}):
{text}"""


def load_env(path: Path = ENV) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.strip().startswith("#"):
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


# ----------------------------------------------------------------------
# Dictionary tags
# ----------------------------------------------------------------------

def surfaces(entry: dict) -> list[str]:
    """The forms of a vocabulary entry to look for in a chunk."""
    forms = [entry["tag"], *entry["variants"]]
    english = re.sub(r"^(the|a|an)\s+", "", (entry["english"] or "").lower().strip())
    if entry["category"] != "herb" and english and english not in TOO_GENERAL and len(english) > 4 \
            and not re.search(r"[(),]", english):
        forms.append(english)
    return sorted({f for f in forms if len(f) > 3})


def matcher(vocab: dict, chunks: list[dict] | None = None):
    """One regular expression per entry; entries still to review are not used.

    An English meaning is only searched for when it is distinctive in this text.
    Some meanings come from a rough gloss ("graha" glossed as "diseases",
    "pana" as "administration") and would otherwise tag most of the book, so a
    meaning found in more than COMMON_SURFACE of the chunks is dropped. The
    Sanskrit forms are always searched for.
    """
    usable = [e for e in vocab["entries"] if e["category"] != "candidate"]
    texts = [searchable(c).lower() for c in (chunks or [])]
    limit = COMMON_SURFACE * len(texts)
    # A meaning two entries both claim ("swelling" for shopha and for shvayathu)
    # cannot say which one a chunk names, so it is used for neither. Same rule as
    # for spelling variants in vocab.py.
    shared = {form for form, n in Counter(
        f for e in usable for f in surfaces(e) if f not in {e["tag"], *e["variants"]}).items() if n > 1}

    def wanted(entry):
        forms = [f for f in surfaces(entry)
                 if f not in shared or f in {entry["tag"], *entry["variants"]}]
        english = [f for f in forms if " " in f or f == (entry["english"] or "").lower().strip()]
        if texts:
            for form in english:
                pattern = re.compile(r"\b%s\b" % re.escape(form))
                if sum(1 for t in texts if pattern.search(t)) > limit:
                    forms.remove(form)
        return forms

    out = []
    for entry in usable:
        forms = wanted(entry)
        if forms:
            out.append((entry, re.compile(r"\b(?:%s)\b" % "|".join(re.escape(f) for f in forms), re.I)))
    return out


def searchable(chunk: dict) -> str:
    """Everything a term may be found in — the same fields for counting and matching."""
    return " ".join(filter(None, [
        chunk.get("english_text"), chunk.get("english_alt_text"), chunk.get("chapter_title"),
        " ".join(chunk.get("sections") or []), " ".join(chunk.get("headings") or [])]))


def mentions_of(chunk: dict, entries) -> dict:
    text = searchable(chunk)
    found = defaultdict(list)
    for entry, pattern in entries:
        if pattern.search(text):
            found[entry["category"]].append(entry["tag"])
    return {category: sorted(tags) for category, tags in sorted(found.items())}


# ----------------------------------------------------------------------
# Main topics, with GPT-4o-mini
# ----------------------------------------------------------------------

def new_tags_allowed(chunk: dict) -> int:
    """A passage naming no known term (philosophy, ethics) needs room for its own words."""
    return MAX_NEW_TAGS if chunk["mentions"] else NEW_TAGS_WITHOUT_MENTIONS


KINDS = {"verse": "verses", "commentary": "commentary", "note": "an editorial note"}


def prompt_for(chunk: dict) -> str:
    mentioned = [tag for tags in chunk["mentions"].values() for tag in tags]
    text = " ".join(chunk["english_text"].split()[:MAX_WORDS])
    return PROMPT.format(low=3, high=MAX_TAGS, new=new_tags_allowed(chunk),
                         mentions=", ".join(mentioned) or "(none found)",
                         kind=KINDS.get(chunk["chunk_type"], chunk["chunk_type"]),
                         citation=chunk["citation"], text=text)


def ask(prompt: str, key: str) -> tuple[list[str], int, int]:
    """Ask the model, waiting and trying again on a rate limit or a server error."""
    body = json.dumps({"model": MODEL, "temperature": 0,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    request = urllib.request.Request(API, data=body, headers={
        "Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    last = None
    for attempt in range(RETRIES):
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                payload = json.loads(response.read())
            content = payload["choices"][0]["message"]["content"]
            usage = payload.get("usage", {})
            match = re.search(r"\[.*\]", content, re.S)
            tags = json.loads(match.group(0)) if match else []
            return ([t for t in tags if isinstance(t, str)],
                    usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))
        except urllib.error.HTTPError as error:
            last = error
            if error.code not in (408, 409, 429, 500, 502, 503, 504):
                raise RuntimeError(f"OpenAI request refused: HTTP {error.code} {error.reason}") from error
            wait = float(error.headers.get("retry-after") or BACKOFF * 2 ** attempt)
            time.sleep(min(wait, 60))
        except (urllib.error.URLError, json.JSONDecodeError, KeyError, TimeoutError) as error:
            last = error
            time.sleep(BACKOFF * 2 ** attempt)
    raise RuntimeError(f"OpenAI request failed after {RETRIES} tries: {last}")


def canonical(tag: str) -> str:
    """Lowercase, without diacritics ("kuṣṭha" -> "kushtha"), under its project name."""
    spelled = tag.strip().lower().replace("ṣ", "sh").replace("ś", "sh").replace("ḥ", "h")
    plain = "".join(c for c in unicodedata.normalize("NFD", spelled) if not unicodedata.combining(c))
    return ALIASES.get(re.sub(r"\s+", " ", plain), re.sub(r"\s+", " ", plain))


def clean_tags(tags: list[str], known: set[str], mentioned: set[str],
               allowance: int = MAX_NEW_TAGS) -> tuple[list[str], list[str]]:
    """(tags to keep, tags the model invented) — lowercase, short, at most MAX_TAGS."""
    kept, new = [], []
    for tag in tags:
        tag = canonical(tag)
        if not tag or len(tag) < 3 or len(tag.split()) > 3 or tag in kept or tag in GENERIC_TAGS:
            continue
        if tag not in known:
            if len(new) >= allowance:
                continue
            new.append(tag)
        kept.append(tag)
    ordered = [t for t in kept if t in mentioned] + [t for t in kept if t not in mentioned]
    return ordered[:MAX_TAGS], new


def digest_of(chunk: dict) -> str:
    """The key of the answer for this chunk exactly as it stands now."""
    return hashlib.sha256((MODEL + prompt_for(chunk)).encode()).hexdigest()


def answered_for_this_version(chunk: dict, cache: dict) -> bool:
    """False when the chunk's text or mentions changed after the model answered:
    the kept tags then belong to an older version and must be asked again."""
    return digest_of(chunk) in cache


def add_topics(chunks: list[dict], vocab: dict, sample: int | None) -> dict:
    load_env()
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise SystemExit("OPENAI_API_KEY not found (put it in .env)")
    known = {e["tag"] for e in vocab["entries"]}
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    todo = [c for c in chunks if not c.get("topic_tags") or not answered_for_this_version(c, cache)]
    if sample:
        todo = todo[::max(1, len(todo) // sample)][:sample]

    stats = Counter()
    new_tags = Counter()

    def one(chunk):
        prompt = prompt_for(chunk)
        digest = digest_of(chunk)
        if digest in cache:
            stats["cached"] += 1
            return chunk, cache[digest], 0, 0
        tags, sent, back = ask(prompt, key)
        cache[digest] = tags
        stats["asked"] += 1
        return chunk, tags, sent, back

    def save_cache():
        CACHE.write_text(json.dumps(cache, ensure_ascii=False) + "\n", encoding="utf-8")

    failure = None
    try:
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            for done, (chunk, tags, sent, back) in enumerate(pool.map(one, todo), start=1):
                mentioned = {t for tags_ in chunk["mentions"].values() for t in tags_}
                chunk["topic_tags"], invented = clean_tags(tags, known, mentioned,
                                                           new_tags_allowed(chunk))
                new_tags.update(invented)
                stats["input_tokens"] += sent
                stats["output_tokens"] += back
                if done % SAVE_EVERY == 0:
                    save_cache()
                    print(f"  {done:,} of {len(todo):,} tagged", flush=True)
    except (RuntimeError, KeyboardInterrupt) as error:
        # Keep what is already tagged and paid for; run again to carry on.
        failure = f"{type(error).__name__}: {error}"
        print(f"  stopped: {failure}", flush=True)
    finally:
        save_cache()

    price_in, price_out = PRICES[MODEL]
    cost = stats["input_tokens"] * price_in + stats["output_tokens"] * price_out
    return {"model": MODEL, "chunks_tagged": len(todo), "asked": stats["asked"], "from_cache": stats["cached"],
            "input_tokens": stats["input_tokens"], "output_tokens": stats["output_tokens"],
            "cost_usd": round(cost, 4), "stopped_early": failure,
            "new_tags_proposed": dict(new_tags.most_common(40))}


# ----------------------------------------------------------------------
# Main
# ----------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llm", action="store_true", help="add main topics with GPT-4o-mini")
    parser.add_argument("--sample", type=int, help="with --llm: try N chunks spread over the text")
    args = parser.parse_args()

    chunks = json.loads(CHUNKS.read_text(encoding="utf-8"))
    vocab = json.loads(VOCAB.read_text(encoding="utf-8"))
    entries = matcher(vocab, chunks)

    known_tags = {e["tag"] for e in vocab["entries"]}
    for chunk in chunks:
        chunk["mentions"] = mentions_of(chunk, entries)
        # Earlier tags are put under their canonical name as well, so a new alias
        # or vocabulary term takes effect without asking the model again.
        mentioned = {t for tags in chunk["mentions"].values() for t in tags}
        chunk["topic_tags"] = clean_tags(chunk.get("topic_tags", []), known_tags, mentioned,
                                         new_tags_allowed({"mentions": chunk["mentions"]}))[0]

    llm = add_topics(chunks, vocab, args.sample) if args.llm else None

    counts = Counter(tag for c in chunks for tags in c["mentions"].values() for tag in tags)
    by_category = Counter(category for c in chunks for category in c["mentions"])
    per_chunk = sorted(sum(len(v) for v in c["mentions"].values()) for c in chunks)
    never = sorted({e["tag"] for e in vocab["entries"] if e["category"] != "candidate"} - set(counts))
    topics = Counter(tag for c in chunks for tag in c["topic_tags"])
    report = {
        "vocabulary": {"entries": len(vocab["entries"]), "used": len(entries),
                       "candidates_to_review": sum(1 for e in vocab["entries"] if e["category"] == "candidate")},
        "mentions": {
            "chunks_with_none": sum(1 for c in chunks if not c["mentions"]),
            "per_chunk": {"median": per_chunk[len(per_chunk) // 2], "p90": per_chunk[int(len(per_chunk) * 0.9)],
                          "max": per_chunk[-1]},
            "chunks_by_category": dict(by_category.most_common()),
            "most_common": dict(counts.most_common(40)),
            "never_matched": never,
        },
        "topic_tags": {"chunks_with_tags": sum(1 for c in chunks if c["topic_tags"]),
                       "most_common": dict(topics.most_common(40)), "llm": llm},
    }
    CHUNKS.write_text(json.dumps(chunks, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "topic_tags_summary.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                                     encoding="utf-8")

    print(f"{len(chunks):,} chunks tagged from {len(entries):,} vocabulary entries")
    print(f"  mentions per chunk: median {report['mentions']['per_chunk']['median']}, "
          f"90% ≤ {report['mentions']['per_chunk']['p90']}, max {report['mentions']['per_chunk']['max']}")
    print(f"  chunks with no mention: {report['mentions']['chunks_with_none']}; "
          f"vocabulary never matched: {len(never)}")
    print(f"  most common: {list(counts.most_common(12))}")
    if llm:
        print(f"  GPT-4o-mini: {llm['chunks_tagged']:,} chunks ({llm['asked']} asked, {llm['from_cache']} cached), "
              f"cost ${llm['cost_usd']}")
        print(f"  most common topics: {list(topics.most_common(12))}")
        print(f"  new tags proposed: {list(llm['new_tags_proposed'].items())[:10]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

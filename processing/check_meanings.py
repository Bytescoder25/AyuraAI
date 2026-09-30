"""Check every vocabulary meaning against the book's own glosses.

    python processing/check_meanings.py

A vocabulary entry is a Sanskrit word **and** its English meaning, and tagging
matches on both — so a wrong meaning is a tagging bug, not a cosmetic one:
*agnimandya* glossed "power" tagged 316 chunks that merely said "power".

The sources gloss their own Sanskrit inline ("hridya (cardiac tonic)"), which is
evidence the meanings can be checked against instead of anybody's memory. This
script sorts all 1,210 entries into three lists:

* **agrees** — the book's gloss and ours share meaning. Nothing to do.
* **differs** — the book says something else. Read these, fix in `vocab_review.json`.
* **not glossed** — the book never explains the word, so the meaning rests on a
  dictionary. Fine for a herb with a Latin name; worth a look for anything that
  drives a lot of tagging.

Each row carries `drives`: how many chunks are tagged through the meaning alone.
That is the blast radius if the meaning is wrong, so the lists are sorted by it.

Writes `data/processed/reports/meaning_check.json` and prints a summary.
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import tag_topics as T  # noqa: E402
import vocab as V  # noqa: E402

REPORT = ROOT / "data" / "processed" / "reports" / "meaning_check.json"
WORD_RE = re.compile(r"[a-z]{4,}")
# Words that carry no meaning of their own, so sharing them proves nothing.
EMPTY = {"type", "types", "kind", "kinds", "used", "using", "with", "that", "this", "which",
         "from", "into", "also", "other", "same", "like", "form", "forms", "part", "parts",
         "having", "made", "something", "person", "thing", "things", "etc"}


def stem(word: str) -> str:
    """One spelling for both sides of the Atlantic and for plurals, so that
    "faeces"/"feces", "cauterisation"/"cauterization" and "gargling"/"gargles"
    are not reported as disagreements."""
    word = word.replace("ae", "e").replace("oe", "e").replace("our", "or").replace("ise", "ize")
    for ending in ("ization", "isation", "ations", "ation", "ing", "ers", "ies", "es", "s"):
        if word.endswith(ending) and len(word) - len(ending) >= 4:
            return word[: -len(ending)]
    return word


def meaning_words(text: str) -> set:
    return {stem(w) for w in WORD_RE.findall((text or "").lower()) if w not in EMPTY}


def agrees(ours: str, theirs: str) -> bool:
    """The two meanings share a real word, or one contains the other."""
    a, b = (ours or "").lower().strip(), (theirs or "").lower().strip()
    if a and b and (a in b or b in a):
        return True
    return bool(meaning_words(a) & meaning_words(b))


def main() -> int:
    chunks = json.loads((ROOT / "data" / "processed" / "chunks" / "all_chunks.json")
                        .read_text(encoding="utf-8"))
    vocab = json.loads(V.VOCAB.read_text(encoding="utf-8"))
    book, _, _ = V.harvest(chunks, V.english_words(vocab))

    # How much of the tagging each meaning carries on its own.
    texts = [T.searchable(c).lower() for c in chunks]
    drives = {}
    for entry, pattern in T.matcher(vocab, chunks):
        forms = re.compile("|".join(r"\b%s\b" % re.escape(f) for f in [entry["tag"], *entry["variants"]]))
        drives[entry["tag"]] = sum(1 for t in texts if pattern.search(t) and not forms.search(t))

    agree, differ, silent = [], [], []
    for entry in vocab["entries"]:
        found = Counter()
        for form in [entry["tag"], *entry["variants"]]:
            found += book.get(form, Counter())
        row = {"tag": entry["tag"], "category": entry["category"], "ours": entry["english"],
               "book": [g for g, _ in found.most_common(3)], "drives": drives.get(entry["tag"], 0),
               "reviewed": bool(entry.get("reviewed"))}
        if not found:
            silent.append(row)
        elif any(agrees(entry["english"], gloss) for gloss in found):
            agree.append(row)
        else:
            differ.append(row)
    for rows in (agree, differ, silent):
        rows.sort(key=lambda r: -r["drives"])

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps({
        "entries": len(vocab["entries"]),
        "summary": {"agrees": len(agree), "differs": len(differ), "not_glossed": len(silent)},
        "differs": differ, "not_glossed": silent, "agrees": agree,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    print(f"{len(vocab['entries']):,} meanings checked against the book's own glosses")
    print(f"  agrees      {len(agree):5}  ({len(agree)/len(vocab['entries']):.1%})")
    print(f"  differs     {len(differ):5}  <- read these")
    print(f"  not glossed {len(silent):5}  (the book never explains the word)")
    risky = [r for r in differ if r["drives"] >= 31] + [r for r in silent if r["drives"] >= 31]
    print(f"\nunconfirmed meanings that tag 31 chunks or more: {len(risky)}")
    for row in sorted(risky, key=lambda r: -r["drives"])[:25]:
        book = f"book says {row['book']}" if row["book"] else "never glossed"
        print(f"   {row['drives']:4} chunks  {row['tag']:18} ours {row['ours']!r:38} {book}")
    print(f"\nfull report -> {REPORT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

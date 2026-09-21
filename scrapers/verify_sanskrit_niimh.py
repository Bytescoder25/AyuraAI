#!/usr/bin/env python3
"""Cross-check our scraped Sanskrit against NIIMH e-Caraka (plan section 3.3).

    python scrapers/verify_sanskrit_niimh.py [--sample 20] [--seed 0]

NIIMH (niimh.nic.in/ebooks/ecaraka) is the National Institute of Indian Medical
Heritage's edition — an independent witness to the Devanagari we scraped from
carakasamhitaonline.com. This script samples shlokas, fetches the same verses
from NIIMH and reports a character-level comparison.

It does NOT decide who is right. Sanskrit recensions legitimately differ, so a
mismatch may be a scraping bug or a variant reading. The report lists every
difference for a human to judge; treat the similarity score as a triage signal.

NIIMH serves its text as one ITRANS word per hidden <div>, in a dialect that
differs from standard ITRANS in a handful of ways (see NIIMH_TO_ITRANS), and
renders the Devanagari in the browser. We transliterate server-side instead.
"""

import argparse
import difflib
import json
import random
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

from indic_transliteration import sanscript
from indic_transliteration.sanscript import transliterate

sys.path.insert(0, str(Path(__file__).resolve().parent))

from charaka_scraper.constants import STHANA_NUMBER  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "carakaonline"
REPORTS = ROOT / "data" / "reports"

BASE = "https://niimh.nic.in/ebooks/ecaraka/?mod=read"
USER_AGENT = "CharakaSamhitaRAGBot/1.0 (+educational-project)"
REQUEST_DELAY = 3.0  # be gentle with a government server

# NIIMH's transliteration dialect -> standard ITRANS. Longest first.
NIIMH_TO_ITRANS = [("~g", "~N"), ("~j", "~n"), ("RU", "R^I"), ("Ru", "R^i"), ("~a", ".a"), ("C", "Ch")]

SLOKA_DIV_RE = re.compile(r'<div id="sloka_trans_\d+" class="hidden">(.*?)</div>', re.S)
# <option trans="6 (8-14)" value="6"> — an adhikarana index and the verses it holds
ADHIKARANA_RE = re.compile(r'<option[^>]*trans="(\d+)\s*\(([\d\s,-]+)\)"[^>]*value="(\d+)"')
# selAdhyaya takes a book-wide chapter id (Kalpasthana 1-12 are 97-108), not the
# chapter number, so each sthana's list has to be read first.
# "5. ..." for a chapter; "1/3. ..." for quarter 3 of chapter 1 (Chikitsasthana 1
# and 2 are listed quarter by quarter).
CHAPTER_OPTION_RE = re.compile(r'<option[^>]*trans="(\d+)(?:/(\d+))?\.\s*[^"]*"[^>]*value="(\d+)"')
SELECT_RE = re.compile(r'name="selAdhyaya".*?</select>', re.S)

# A mismatch below this is worth a human's attention.
SIMILARITY_THRESHOLD = 0.98


def post(**fields) -> str:
    """POST the site's form and return the HTML."""
    data = urllib.parse.urlencode(fields).encode()
    request = urllib.request.Request(
        BASE,
        data=data,
        headers={"User-Agent": USER_AGENT, "Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        return response.read().decode("utf-8", errors="replace")


def to_devanagari(itrans: str) -> str:
    for source, target in NIIMH_TO_ITRANS:
        itrans = itrans.replace(source, target)
    return transliterate(itrans, sanscript.ITRANS, sanscript.DEVANAGARI)


def normalize(text: str) -> str:
    """Strip everything that is not a Devanagari letter, for comparison only."""
    text = unicodedata.normalize("NFC", text)
    return re.sub(r"[^ऀ-ॣॱ-ॿ]", "", text)


def fetch_chapter_ids(sthana_number: int) -> dict[tuple[int, int | None], int]:
    """Map chapter number -> NIIMH's book-wide chapter id, for one sthana."""
    html = post(selSthana=sthana_number, selSthOld=1, selAdhOld=1, scriptName="Devanagari")
    select = SELECT_RE.search(html)
    if not select:
        return {}
    return {
        (int(number), int(quarter) if quarter else None): int(value)
        for number, quarter, value in CHAPTER_OPTION_RE.findall(select.group(0))
    }


def fetch_adhikaranas(sthana_number: int, chapter_id: int) -> list[tuple[int, int, int]]:
    """Return (adhikarana_value, verse_start, verse_end) for one chapter."""
    html = post(
        selSthana=sthana_number, selAdhyaya=chapter_id,
        selSthOld=sthana_number, selAdhOld=chapter_id, scriptName="Devanagari",
    )
    found = []
    for _, verses, value in ADHIKARANA_RE.findall(html):
        numbers = [int(n) for n in re.findall(r"\d+", verses)]
        if numbers:
            found.append((int(value), numbers[0], numbers[-1]))
    return found


def fetch_shloka(sthana_number: int, chapter_id: int, adhikarana: int) -> str:
    html = post(
        selSthana=sthana_number, selAdhyaya=chapter_id, selAdhi=adhikarana,
        selSthOld=sthana_number, selAdhOld=chapter_id, scriptName="Devanagari",
    )
    words = [w.strip() for w in SLOKA_DIV_RE.findall(html)]
    return to_devanagari(" ".join(w for w in words if w))


def load_our_chapters() -> list[dict]:
    return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(RAW.glob("*.json"))]


def describe_differences(ours: str, theirs: str, limit: int = 6) -> list[str]:
    """Human-readable list of where the two readings diverge."""
    notes = []
    # autojunk would discard any character occurring in >1% of a sequence over
    # 200 chars — which is most of an alphabet — so it must be off here.
    matcher = difflib.SequenceMatcher(None, ours, theirs, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        notes.append(f"{tag}: ours={ours[i1:i2][:40]!r} niimh={theirs[j1:j2][:40]!r}")
        if len(notes) >= limit:
            notes.append("...")
            break
    return notes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=int, default=20, help="how many shlokas to check")
    parser.add_argument("--seed", type=int, default=0, help="seed, so a run is reproducible")
    args = parser.parse_args()

    chapters = load_our_chapters()
    if not chapters:
        print("No scraped data in data/raw/carakaonline — run the spider first.")
        return 1

    rng = random.Random(args.seed)
    picks = rng.sample(chapters, min(args.sample, len(chapters)))

    results, checked = [], 0
    chapter_ids: dict[int, dict] = {}
    for chapter in picks:
        sthana_number = STHANA_NUMBER[chapter["sthana"]]
        label = f"{chapter['sthana']} ch{chapter['chapter_number']}"
        with_sanskrit = [
            s for s in chapter["shlokas"]
            if s["sanskrit"].strip() and isinstance(s.get("verse_start"), int) and not s.get("is_colophon")
        ]
        if not with_sanskrit:
            continue
        ours = rng.choice(with_sanskrit)
        if ours.get("pada"):
            label += f" quarter {ours['pada']}"

        try:
            if sthana_number not in chapter_ids:
                chapter_ids[sthana_number] = fetch_chapter_ids(sthana_number)
                time.sleep(REQUEST_DELAY)
            chapter_id = chapter_ids[sthana_number].get((chapter["chapter_number"], ours.get("pada")))
            if chapter_id is None:
                print(f"  {label}: not listed on NIIMH")
                continue
            adhikaranas = fetch_adhikaranas(sthana_number, chapter_id)
            time.sleep(REQUEST_DELAY)
        except Exception as error:  # noqa: BLE001 - report and carry on
            print(f"  {label}: could not list verses ({error})")
            continue

        # NIIMH splits a chapter into adhikaranas; take those covering our verses.
        overlapping = [
            value for value, start, end in adhikaranas
            if start <= ours["verse_end"] and end >= ours["verse_start"]
        ]
        if not overlapping:
            print(f"  {label} v{ours['shloka_number']}: no matching passage on NIIMH")
            continue

        try:
            theirs = " ".join(
                fetch_shloka(sthana_number, chapter_id, value)
                for value in overlapping[:3]
            )
            time.sleep(REQUEST_DELAY)
        except Exception as error:  # noqa: BLE001
            print(f"  {label}: fetch failed ({error})")
            continue

        our_text, their_text = normalize(ours["sanskrit"]), normalize(theirs)
        if not their_text:
            print(f"  {label} v{ours['shloka_number']}: NIIMH returned no text")
            continue

        # Our shloka is usually a subset of NIIMH's wider passage, so score how
        # much of ours is found in theirs rather than comparing lengths.
        matcher = difflib.SequenceMatcher(None, our_text, their_text, autojunk=False)
        covered = sum(block.size for block in matcher.get_matching_blocks())
        score = covered / len(our_text) if our_text else 0.0
        checked += 1

        mark = "OK  " if score >= SIMILARITY_THRESHOLD else "CHECK"
        print(f"  [{mark}] {label} v{ours['shloka_number']:<8} coverage {score:.1%}")

        results.append({
            "chapter": label,
            "shloka": ours["shloka_number"],
            "coverage": round(score, 4),
            "needs_review": score < SIMILARITY_THRESHOLD,
            "our_sanskrit": ours["sanskrit"],
            "niimh_sanskrit": theirs,
            "differences": describe_differences(our_text, their_text) if score < SIMILARITY_THRESHOLD else [],
            "niimh_query": {
                "selSthana": sthana_number,
                "selAdhyaya": chapter_id,
                "selAdhi": overlapping[:3],
                "url": BASE,
            },
        })

    flagged = [r for r in results if r["needs_review"]]
    REPORTS.mkdir(parents=True, exist_ok=True)
    report = {
        "source": "niimh.nic.in/ebooks/ecaraka",
        "compared_against": "data/raw/carakaonline",
        "sample_size": checked,
        "seed": args.seed,
        "threshold": SIMILARITY_THRESHOLD,
        "matched": checked - len(flagged),
        "needs_human_review": len(flagged),
        "results": results,
    }
    (REPORTS / "sanskrit_verification.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    print(f"\nChecked {checked} shlokas: {checked - len(flagged)} match, {len(flagged)} need a human eye.")
    if flagged:
        print("\nFlagged for review (a difference may be a scraping bug OR a variant reading):")
        for result in flagged:
            print(f"\n  {result['chapter']} v{result['shloka']} — coverage {result['coverage']:.1%}")
            for note in result["differences"]:
                print(f"    {note}")
    print(f"\nFull report: {REPORTS / 'sanskrit_verification.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Settle uncertain WisdomLib verse numbers using CarakaSamhitaOnline.

    python scrapers/resolve_uncertain_verses.py

Run after both spiders. ``verse_numbers.normalise_labels`` marks a WisdomLib
verse ``verse_uncertain`` when its number is out of order and more than one
repair would fit. CarakaSamhitaOnline is an independent translation of the same
text with its own verse numbers, so for each uncertain verse we look for the
passage there with the most words in common.

A match is used only when it is clearly the best (score and margin thresholds
below) and it agrees either with the verse's neighbours or with the verse's own
label. Anything weaker stays uncertain — the two translations are worded
differently, so a weak match is a guess, not evidence.

Updates data/raw/wisdomlib/*.json in place and writes
data/reports/verse_resolution.json. Safe to re-run.
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from charaka_scraper.constants import slug  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WISDOMLIB = ROOT / "data" / "raw" / "wisdomlib"
CARAKAONLINE = ROOT / "data" / "raw" / "carakaonline"
REPORTS = ROOT / "data" / "reports"

MIN_SCORE = 0.35   # share of the shorter passage's content words found in the other
MIN_MARGIN = 0.12  # lead over the second-best passage

_STOPWORDS = set(
    "the and that this with from which have been they their there these those into when "
    "then than also such shall should would could will what whose were being other only "
    "upon after before about more most some each very over under same like even thus hence "
    "therefore said says made make does done among between through while where because".split()
)


def content_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{4,}", (text or "").lower()) if w not in _STOPWORDS}


def overlap(a: str, b: str) -> float:
    words_a, words_b = content_words(a), content_words(b)
    if not words_a or not words_b:
        return 0.0
    return len(words_a & words_b) / min(len(words_a), len(words_b))


def ranges_touch(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start <= b_end and b_start <= a_end


def resolve_chapter(path: Path) -> list[dict]:
    chapter = json.loads(path.read_text(encoding="utf-8"))
    counterpart = CARAKAONLINE / f"{slug(chapter['sthana'], chapter['chapter_number'])}.json"
    if not counterpart.exists():
        return []
    shlokas = json.loads(counterpart.read_text(encoding="utf-8"))["shlokas"]

    decisions = []
    for pada in sorted({v.get("pada") for v in chapter["content"]}, key=lambda p: p or 0):
        running = [
            v for v in chapter["content"]
            if not v.get("is_colophon") and v.get("pada") == pada
        ]
        # In a chapter of quarters, compare only with the same quarter: every
        # quarter has its own verse 4.
        candidates = [s for s in shlokas if s.get("pada") == pada] if pada else shlokas
        decisions.extend(_resolve_run(path, running, candidates))
        _reflag(running)

    path.write_text(json.dumps(chapter, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return decisions


def _resolve_run(path: Path, running: list[dict], shlokas: list[dict]) -> list[dict]:
    """Settle the uncertain verses of one run of numbering (a chapter or a quarter)."""
    decisions = []
    for index, verse in enumerate(running):
        if not verse.get("verse_uncertain"):
            continue

        before = running[index - 1] if index else None
        after = running[index + 1] if index + 1 < len(running) else None
        low = before["verse_end"] if before else 0
        high = max(after["verse_start"], low) if after else 10**6

        scored = sorted(
            ((overlap(verse["text"], s["english"]), s) for s in shlokas),
            key=lambda pair: pair[0],
            reverse=True,
        )
        if not scored:
            continue
        (best_score, best), second_score = scored[0], (scored[1][0] if len(scored) > 1 else 0.0)

        decision = {
            "chapter": path.stem,
            "website_label": verse.get("source_label", verse["verse_number"]),
            "best_match": best["shloka_number"],
            "score": round(best_score, 2),
            "margin": round(best_score - second_score, 2),
        }

        clear = best_score >= MIN_SCORE and best_score - second_score >= MIN_MARGIN
        fits_neighbours = ranges_touch(best["verse_start"], best["verse_end"], low, high)
        confirms_label = ranges_touch(
            best["verse_start"], best["verse_end"], verse["verse_start"], verse["verse_end"]
        )

        # Fitting the gap between the neighbours is checked first: "123-129"
        # between 127 and 130 matches CarakaOnline's 128-129, which overlaps the
        # label but shows the "123" is the typo. Only when the match falls
        # outside the gap does it vouch for the label and put the blame on a
        # neighbour instead.
        if clear and fits_neighbours:
            verse.setdefault("source_label", verse["verse_number"])
            verse["verse_start"], verse["verse_end"] = best["verse_start"], best["verse_end"]
            verse["verse_part"] = None
            verse["verse_number"] = (
                str(best["verse_start"])
                if best["verse_start"] == best["verse_end"]
                else f"{best['verse_start']}-{best['verse_end']}"
            )
            verse["verse_uncertain"] = False
            verse["verse_confirmed"] = True
            verse["label_note"] = (
                f"number out of sequence on the website; matched to CarakaSamhitaOnline "
                f"verse {best['shloka_number']}"
            )
            decision["outcome"] = f"renumbered to {verse['verse_number']}"
        elif clear and confirms_label:
            # The website's own number was right; a neighbour is the odd one out.
            verse["verse_uncertain"] = False
            verse["verse_confirmed"] = True
            verse["label_note"] = (
                f"number confirmed by CarakaSamhitaOnline verse {best['shloka_number']}"
            )
            decision["outcome"] = "label confirmed"
        else:
            decision["outcome"] = "left uncertain (no clear match)"
        decisions.append(decision)
    return decisions


def _reflag(running: list[dict]) -> None:
    """After confirmations, blame the unconfirmed side of any backwards step."""
    for before, here in zip(running, running[1:]):
        if here["verse_start"] >= before["verse_start"]:
            continue
        if here.get("verse_confirmed") and not before.get("verse_confirmed"):
            culprit = before
        elif before.get("verse_confirmed") and not here.get("verse_confirmed"):
            culprit = here
        else:
            continue  # already flagged, or nothing to tell them apart
        if not culprit.get("verse_uncertain"):
            culprit["verse_uncertain"] = True
            culprit.setdefault("source_label", culprit["verse_number"])
            culprit["label_note"] = (
                "number out of sequence on the website; its neighbour is confirmed by "
                "CarakaSamhitaOnline, so this one is the typo"
            )


def main() -> int:
    decisions = []
    for path in sorted(WISDOMLIB.glob("*.json")):
        chapter = json.loads(path.read_text(encoding="utf-8"))
        if any(v.get("verse_uncertain") for v in chapter["content"]):
            decisions.extend(resolve_chapter(path))

    for d in decisions:
        print(
            f"  {d['chapter']:22} '{d['website_label']}': best CarakaOnline match "
            f"{d['best_match']} (score {d['score']}, lead {d['margin']}) -> {d['outcome']}"
        )

    remaining = sum(
        1
        for path in WISDOMLIB.glob("*.json")
        for v in json.loads(path.read_text(encoding="utf-8"))["content"]
        if v.get("verse_uncertain")
    )
    settled = sum(1 for d in decisions if not d["outcome"].startswith("left"))
    print(f"\nSettled {settled} of {len(decisions)} uncertain verses; {remaining} remain uncertain.")

    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "verse_resolution.json").write_text(
        json.dumps(
            {"min_score": MIN_SCORE, "min_margin": MIN_MARGIN, "decisions": decisions,
             "remaining_uncertain": remaining},
            ensure_ascii=False, indent=2,
        ) + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

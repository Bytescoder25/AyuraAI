"""Give WisdomLib's unnumbered paragraphs the verse they belong to.

    python scrapers/split_unnumbered_paragraphs.py

Run after resolve_uncertain_verses.py. WisdomLib often prints a verse number on
one paragraph and none on the next, although the next is a different verse:

    4-5.  Daksa Prajapati ... first obtained the Science of Life ...
          When diseases arose like so many impediments ...     <- verses 6-7
    8-14½. Angiras, Jamadagni, ...

The spider cannot tell such a paragraph from a verse that runs over several
paragraphs, so it joins it to the verse before, and the numbering shows a gap
(no 6-7). CarakaSamhitaOnline numbers every verse, so a paragraph is moved into
the gap when it clearly matches the CarakaOnline passage for a verse in that gap:

* only paragraphs after the first of a verse that is followed by a gap;
* the match must be clear (score and lead thresholds as in
  resolve_uncertain_verses.py) and fall on a verse inside the gap;
* the paragraph and the ones after it, up to the next such match, become a new
  entry numbered from that CarakaOnline passage, clipped to the gap.

When no paragraph matches that clearly, a narrower test looks at the verse's
closing paragraphs (find_tail_cut): compared with only two candidates, its own
CarakaOnline passage and the one for the skipped verses, they move when they
clearly fit the skipped one better. A paragraph with no such match stays where it is. Each new entry records
``split_from`` (the website label it was printed under) and a ``label_note``.

Updates data/raw/wisdomlib/*.json in place and writes
data/reports/unnumbered_paragraphs.json. Safe to re-run: a filled gap is no
longer a gap.
"""

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from charaka_scraper.constants import slug  # noqa: E402
from resolve_uncertain_verses import MIN_MARGIN, MIN_SCORE, overlap  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WISDOMLIB = ROOT / "data" / "raw" / "wisdomlib"
CARAKAONLINE = ROOT / "data" / "raw" / "carakaonline"
REPORTS = ROOT / "data" / "reports"

MIN_PARAGRAPH_WORDS = 6  # shorter paragraphs are too short to match; they stay with their verse
# The narrower test for a verse's closing paragraphs: against only two
# candidates (the verse's own CarakaOnline passage and the one for the skipped
# numbers), they must match the skipped one by TAIL_MATCH, TAIL_LEAD ahead.
TAIL_MATCH = 0.25
TAIL_LEAD = 0.1
# "Here are two verses again-", "Here are the recapitulatory verses:-": an
# introduction that belongs with the verses after it.
INTRO_RE = re.compile(r"^here (?:is|are)\b.*[-:]\s*$", re.I)
NOT_VERSES = ("is_colophon", "is_note", "is_heading")


def _label(start: int, end: int) -> str:
    return str(start) if start == end else f"{start}-{end}"


def find_cuts(paragraphs: list[str], gap: tuple[int, int], shlokas: list[dict]) -> list[dict]:
    """Where to cut a verse's paragraphs, and the verse range each new piece gets."""
    gap_low, gap_high = gap
    cuts, floor = [], gap_low
    for index in range(1, len(paragraphs)):
        paragraph = paragraphs[index]
        if len(paragraph.split()) < MIN_PARAGRAPH_WORDS:
            continue
        scored = sorted(((overlap(paragraph, s["english"]), n) for n, s in enumerate(shlokas)), reverse=True)
        if not scored:
            return cuts
        best_score, best_index = scored[0]
        second = scored[1][0] if len(scored) > 1 else 0.0
        if best_score < MIN_SCORE or best_score - second < MIN_MARGIN:
            continue
        best = shlokas[best_index]
        start, end = max(best["verse_start"], floor), min(best["verse_end"], gap_high)
        if start > end:
            continue  # matches a verse outside the gap, or the piece before: a continuation
        cuts.append({"index": index, "start": start, "end": end, "matched": best["shloka_number"],
                     "score": round(best_score, 2), "lead": round(best_score - second, 2)})
        floor = end + 1
    return cuts


def find_tail_cut(paragraphs: list[str], own: tuple[int, int], gap: tuple[int, int],
                  shlokas: list[dict]) -> list[dict]:
    """The verse's last paragraphs, if they fit the skipped verses better than its own.

    Used when find_cuts finds no clear match among all the chapter's passages.
    Position is part of the evidence: the paragraphs sit right before the next
    numbered verse, where the skipped verses belong. Only the CarakaOnline
    passages for the skipped verses count, and only those that do not also
    cover the verse's own number (else both land in one passage anyway).
    """
    touches = lambda s, low, high: s["verse_start"] <= high and s["verse_end"] >= low  # noqa: E731
    own_text = " ".join(s["english"] for s in shlokas if touches(s, *own))
    skipped = [s for s in shlokas if touches(s, *gap) and not touches(s, *own)]
    if not own_text or not skipped:
        return []
    skipped_text = " ".join(s["english"] for s in skipped)
    for index in range(1, len(paragraphs)):
        tail = "\n".join(paragraphs[index:])
        if len(tail.split()) < MIN_PARAGRAPH_WORDS:
            break
        fit, own_fit = overlap(tail, skipped_text), overlap(tail, own_text)
        if fit >= TAIL_MATCH and fit >= own_fit + TAIL_LEAD:
            start = max(gap[0], min(s["verse_start"] for s in skipped))
            end = min(gap[1], max(s["verse_end"] for s in skipped))
            return [{"index": index, "start": start, "end": end,
                     "matched": ", ".join(s["shloka_number"] for s in skipped),
                     "score": round(fit, 2), "lead": round(fit - own_fit, 2)}]
    return []


def split_run(name: str, run: list[dict], shlokas: list[dict]) -> list[tuple[dict, list[dict], list[dict]]]:
    """(verse, new entries, cuts) for every verse of one run of numbering that gets split."""
    last_verse = max((s["verse_end"] for s in shlokas), default=0)
    splits = []
    for i, verse in enumerate(run):
        next_start = run[i + 1]["verse_start"] if i + 1 < len(run) else last_verse + 1
        gap = (verse["verse_end"] + 1, next_start - 1)
        paragraphs = verse["text"].split("\n")
        if gap[0] > gap[1] or len(paragraphs) < 2:
            continue
        cuts = find_cuts(paragraphs, gap, shlokas) or find_tail_cut(
            paragraphs, (verse["verse_start"], verse["verse_end"]), gap, shlokas)
        if not cuts:
            continue
        for cut in cuts:
            # "Here are two verses again-" introduces the verses after it.
            if cut["index"] > 1 and INTRO_RE.match(paragraphs[cut["index"] - 1]):
                cut["index"] -= 1
        pieces = []
        bounds = [c["index"] for c in cuts] + [len(paragraphs)]
        for cut, stop in zip(cuts, bounds[1:]):
            piece = {
                "verse_number": _label(cut["start"], cut["end"]),
                "text": "\n".join(paragraphs[cut["index"]:stop]),
                "section": verse.get("section", ""),
                "verse_start": cut["start"],
                "verse_end": cut["end"],
                "verse_part": None,
                "is_colophon": False,
                "verse_uncertain": False,
                **{key: verse[key] for key in ("page", "pada") if key in verse},
                "split_from": verse["verse_number"],
                "number_source": "carakaonline",
                "label_note": (
                    f"unnumbered paragraph on the website, printed under verse {verse['verse_number']}; "
                    f"numbered from CarakaSamhitaOnline verse {cut['matched']} "
                    f"(word overlap {cut['score']}, lead {cut['lead']})"
                ),
            }
            pieces.append(piece)
        verse["text"] = "\n".join(paragraphs[:cuts[0]["index"]])
        splits.append((verse, pieces, cuts))
    return splits


def split_chapter(path: Path) -> list[dict]:
    chapter = json.loads(path.read_text(encoding="utf-8"))
    counterpart = CARAKAONLINE / f"{slug(chapter['sthana'], chapter['chapter_number'])}.json"
    if not counterpart.exists():
        return []
    all_shlokas = json.loads(counterpart.read_text(encoding="utf-8"))["shlokas"]

    decisions = []
    for pada in sorted({v.get("pada") for v in chapter["content"]}, key=lambda p: p or 0):
        run = [v for v in chapter["content"]
               if v.get("pada") == pada and not any(v.get(flag) for flag in NOT_VERSES)]
        shlokas = [s for s in all_shlokas
                   if s.get("pada") == pada and s.get("english") and not any(s.get(f) for f in NOT_VERSES)]
        for verse, pieces, cuts in split_run(path.stem, run, shlokas):
            position = chapter["content"].index(verse) + 1
            chapter["content"][position:position] = pieces
            for piece, cut in zip(pieces, cuts):
                decisions.append({
                    "chapter": path.stem, "pada": pada, "printed_under": verse["verse_number"],
                    "new_verse": piece["verse_number"], "carakaonline_match": cut["matched"],
                    "score": cut["score"], "lead": cut["lead"], "text_starts": piece["text"][:100],
                })

    if decisions:
        chapter["total_verses"] = len(chapter["content"])
        path.write_text(json.dumps(chapter, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return decisions


def main() -> int:
    decisions = []
    for path in sorted(WISDOMLIB.glob("*.json")):
        decisions.extend(split_chapter(path))
    for d in decisions:
        print(f"  {d['chapter']:24} under '{d['printed_under']}' -> verse {d['new_verse']} "
              f"(CarakaOnline {d['carakaonline_match']}, score {d['score']}, lead {d['lead']})")
    # The report lists every split in the data, not only this run's: a re-run
    # finds nothing new but should not lose the record.
    moved = [
        {"chapter": path.stem, "pada": v.get("pada"), "printed_under": v["split_from"],
         "new_verse": v["verse_number"], "note": v["label_note"], "text_starts": v["text"][:100]}
        for path in sorted(WISDOMLIB.glob("*.json"))
        for v in json.loads(path.read_text(encoding="utf-8"))["content"] if v.get("split_from")
    ]
    print(f"\nMoved {len(decisions)} unnumbered paragraphs to their own verse this run; {len(moved)} in total.")
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "unnumbered_paragraphs.json").write_text(
        json.dumps({"min_score": MIN_SCORE, "min_margin": MIN_MARGIN, "moved": moved},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

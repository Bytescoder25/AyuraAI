#!/usr/bin/env python3
"""Items in the scraped data that need a human decision, and applying the answers.

    python scrapers/manual_review.py build   # write data/manual_review/manual_fixes.json
    python scrapers/manual_review.py apply   # copy your answers into data/raw/

Fill in the ``your_fix`` fields of the JSON file, then run ``apply``. Answers
live in that file, not in data/raw/, because every crawl rewrites data/raw/;
``apply`` can be run again after any crawl to restore them. ``build`` keeps
answers you have already written.

Run order: crawl -> resolve_uncertain_verses.py -> fill_from_niimh.py
           -> manual_review.py build / apply -> verify_scrape.py
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from charaka_scraper.verse_numbers import number_parts  # noqa: E402
from fill_from_niimh import _number_parts  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
REVIEW_FILE = ROOT / "data" / "manual_review" / "manual_fixes.json"
RESOLUTION_REPORT = ROOT / "data" / "reports" / "verse_resolution.json"
NIIMH = "https://niimh.nic.in/ebooks/ecaraka/"

INSTRUCTIONS = [
    "Each item below needs a decision the scraper could not make safely.",
    "Fill in the fields under 'your_fix' and leave the rest as it is.",
    "Leave a field null to decide later. Then run: python scrapers/manual_review.py apply",
    "uncertain_verse_number / inferred_verse_number: set verse_start and verse_end "
    "(same number for a single verse). To keep the current number, copy it in.",
    "missing_sanskrit: paste the Devanagari into 'sanskrit' (NIIMH e-Caraka is a good source), "
    "or set 'not_available' to true if no edition has it.",
    "missing_english: paste a translation into 'english', or set 'not_available' to true.",
    "For the verse-number types you may also give 'verse_part' (verse 21, part 1), or set "
    "'not_a_verse' to true for a heading that is not a verse at all.",
    "verse_number_correction: a number that looked fine but is wrong against the Sanskrit; "
    "'your_fix' holds the corrected number (items marked 'proposed_by' were filled in for you to check).",
    "sanskrit_gap: WisdomLib translates these verses but no source has their Sanskrit (the "
    "editions number this stretch differently). Paste the Devanagari into 'sanskrit' and the "
    "verse numbers it covers into 'verse_start'/'verse_end', or set 'not_available' to true.",
    "Your answers are kept when this file is rebuilt, and 'apply' can be re-run after any crawl.",
]


# ----------------------------------------------------------------------
# Locating an entry again after a re-crawl
# ----------------------------------------------------------------------

def _text_of(entry: dict) -> str:
    return entry.get("text") or entry.get("english") or entry.get("sanskrit") or ""


def _match_key(entry: dict, label_field: str) -> dict:
    """What identifies an entry across crawls: its website label and opening text."""
    return {
        "label": entry.get("source_label") or entry.get(label_field) or "",
        "text_starts": _text_of(entry)[:80],
    }


def _find(entries: list[dict], match: dict, label_field: str) -> dict | None:
    for entry in entries:
        key = _match_key(entry, label_field)
        if key["label"] == match["label"] and key["text_starts"] == match["text_starts"]:
            return entry
    return None


def _neighbour(entries, index, label_field, text_field):
    if 0 <= index < len(entries):
        e = entries[index]
        return f"{e.get(label_field)}: {(e.get(text_field) or e.get('sanskrit') or '')[:120]}"
    return None


# ----------------------------------------------------------------------
# build
# ----------------------------------------------------------------------

def build() -> int:
    hints = {}
    if RESOLUTION_REPORT.exists():
        for decision in json.loads(RESOLUTION_REPORT.read_text(encoding="utf-8"))["decisions"]:
            hints[(decision["chapter"], decision["website_label"])] = (
                f"closest CarakaOnline passage: {decision['best_match']} "
                f"(word overlap {decision['score']}, lead {decision['margin']}) — too weak to use"
            )

    # Verses whose Sanskrit NIIMH supplied (fill_from_niimh.py), or that were
    # supplied by hand earlier, need no review.
    from_niimh = set()
    for folder in ("niimh", "manual"):
        for path in sorted((RAW / folder).glob("*.json")):
            record = json.loads(path.read_text(encoding="utf-8"))
            for verse in record["verses"]:
                for n in range(verse["verse"], verse.get("verse_end", verse["verse"]) + 1):
                    from_niimh.add((record["sthana"], record["chapter_number"], verse.get("pada"), n))

    # Every verse number that has Sanskrit somewhere, per chapter and quarter.
    has_sanskrit = set(from_niimh)
    for path in sorted((RAW / "carakaonline").glob("*.json")):
        chapter = json.loads(path.read_text(encoding="utf-8"))
        for shloka in chapter["shlokas"]:
            if shloka["sanskrit"].strip() and isinstance(shloka.get("verse_start"), int):
                for n in range(shloka["verse_start"], shloka["verse_end"] + 1):
                    has_sanskrit.add((chapter["sthana"], chapter["chapter_number"], shloka.get("pada"), n))

    items = []

    for path in sorted((RAW / "wisdomlib").glob("*.json")):
        chapter = json.loads(path.read_text(encoding="utf-8"))
        content = chapter["content"]
        pages = {p["page"]: p["url"] for p in chapter.get("pages", [])}
        for index, verse in enumerate(content):
            if not verse.get("verse_uncertain"):
                continue
            items.append({
                "type": "uncertain_verse_number",
                "source": "wisdomlib",
                "file": str(path.relative_to(ROOT)),
                "chapter": f"{chapter['sthana']} {chapter['chapter_number']}"
                + (f", quarter {verse['pada']}" if verse.get("pada") else ""),
                "website_label": verse.get("source_label", verse["verse_number"]),
                "current": {"verse_start": verse["verse_start"], "verse_end": verse["verse_end"]},
                "why": verse.get("label_note"),
                "verse_before": _neighbour(content, index - 1, "verse_number", "text"),
                "text": verse["text"][:400],
                "verse_after": _neighbour(content, index + 1, "verse_number", "text"),
                "hint": hints.get((path.stem, verse.get("source_label", verse["verse_number"]))),
                "check_on": pages.get(verse.get("page"), chapter["url"]),
                "match": _match_key(verse, "verse_number"),
                "your_fix": {"verse_start": None, "verse_end": None},
            })

    for path in sorted((RAW / "wisdomlib").glob("*.json")):
        chapter = json.loads(path.read_text(encoding="utf-8"))
        content = chapter["content"]
        pages = {p["page"]: p["url"] for p in chapter.get("pages", [])}
        for index, verse in enumerate(content):
            if verse.get("is_colophon") or verse.get("verse_uncertain") or not isinstance(verse.get("verse_start"), int):
                continue
            missing = [
                n for n in range(verse["verse_start"], verse["verse_end"] + 1)
                if (chapter["sthana"], chapter["chapter_number"], verse.get("pada"), n) not in has_sanskrit
            ]
            if not missing:
                continue
            items.append({
                "type": "sanskrit_gap",
                "source": "wisdomlib",
                "file": str(path.relative_to(ROOT)),
                "chapter": f"{chapter['sthana']} {chapter['chapter_number']}"
                + (f", quarter {verse['pada']}" if verse.get("pada") else ""),
                "sthana": chapter["sthana"],
                "chapter_number": chapter["chapter_number"],
                "pada": verse.get("pada"),
                "verses_without_sanskrit": missing,
                "why": "no source has Sanskrit for these verse numbers; around here the editions "
                       "number the verses differently, so it could not be filled automatically",
                "verse_before": _neighbour(content, index - 1, "verse_number", "text"),
                "english": verse["text"][:400],
                "verse_after": _neighbour(content, index + 1, "verse_number", "text"),
                "hint": f"find this passage on {NIIMH} ({chapter['sthana']} {chapter['chapter_number']})",
                "check_on": pages.get(verse.get("page"), chapter["url"]),
                "match": _match_key(verse, "verse_number"),
                "your_fix": {"sanskrit": None, "verse_start": None, "verse_end": None, "not_available": None},
            })

    for path in sorted((RAW / "carakaonline").glob("*.json")):
        chapter = json.loads(path.read_text(encoding="utf-8"))
        shlokas = chapter["shlokas"]
        where = f"{chapter['sthana']} {chapter['chapter_number']}"
        for index, shloka in enumerate(shlokas):
            common = {
                "source": "carakaonline",
                "file": str(path.relative_to(ROOT)),
                "chapter": where,
                "section": shloka.get("section"),
                "verse_before": _neighbour(shlokas, index - 1, "shloka_number", "english"),
                "verse_after": _neighbour(shlokas, index + 1, "shloka_number", "english"),
                "check_on": chapter["url"],
                "match": _match_key(shloka, "shloka_number"),
            }
            if shloka.get("verse_inferred"):
                items.append({
                    "type": "inferred_verse_number", **common,
                    "current": {"verse_start": shloka["verse_start"], "verse_end": shloka["verse_end"]},
                    "why": "the website prints no verse number here; the scraper took the next "
                           "number (or the gap between its neighbours)",
                    "english": shloka["english"][:400],
                    "sanskrit": shloka["sanskrit"][:300],
                    "your_fix": {"verse_start": None, "verse_end": None},
                })
            # Its verses may have Sanskrit elsewhere: in another entry (the other
            # half of a split verse), from NIIMH, or added by hand.
            covered_by_niimh = isinstance(shloka.get("verse_start"), int) and all(
                (chapter["sthana"], chapter["chapter_number"], shloka.get("pada"), n) in has_sanskrit
                for n in range(shloka["verse_start"], shloka["verse_end"] + 1)
            )
            # A note, or a closing line, needs no Sanskrit of its own.
            needs_sanskrit = not (shloka.get("is_note") or shloka.get("is_colophon"))
            if not shloka["sanskrit"].strip() and not covered_by_niimh and needs_sanskrit:
                items.append({
                    "type": "missing_sanskrit", **common,
                    "verse": shloka["shloka_number"],
                    "why": "the website has an English translation here but no Devanagari",
                    "english": shloka["english"][:400],
                    "hint": f"look up {where}, verse {shloka['shloka_number']} on {NIIMH}",
                    "your_fix": {"sanskrit": None, "not_available": None},
                })
            # A chapter's closing line the site never translated is not a gap.
            if not shloka["english"].strip() and not shloka.get("is_colophon") \
                    and not shloka.get("untranslated_on_site"):
                items.append({
                    "type": "missing_english", **common,
                    "verse": shloka["shloka_number"],
                    "why": "the website has the Sanskrit here but no translation",
                    "sanskrit": shloka["sanskrit"],
                    "your_fix": {"english": None, "not_available": None},
                })

    # Keep answers already written in an earlier version of the file. An
    # answered item stays even when its entry is no longer flagged — once the
    # answer is applied it is not — because the next crawl rewrites data/raw and
    # the answer must be there to apply again.
    def key(item):
        return item["type"], item["file"], json.dumps(item["match"], ensure_ascii=False)

    def answered(item):
        return any(value is not None for value in item["your_fix"].values())

    previous = []
    if REVIEW_FILE.exists():
        previous = [old for old in json.loads(REVIEW_FILE.read_text(encoding="utf-8")).get("items", [])
                    if answered(old)]
    by_key = {key(old): old for old in previous}
    kept = 0
    for item in items:
        old = by_key.pop(key(item), None)
        if old is not None:
            item["your_fix"] = old["your_fix"]
            for field in ("proposed_by", "evidence", "decided_by"):
                if field in old:
                    item[field] = old[field]
            kept += 1
    for old in by_key.values():  # answered earlier, no longer flagged: keep as is
        old.pop("id", None)
        items.append(old)
        kept += 1
    for number, item in enumerate(items, start=1):
        item["id"] = f"{number:03d}"

    # id first, for readability
    items = [{"id": item.pop("id"), **item} for item in items]
    summary = {}
    for item in items:
        summary[item["type"]] = summary.get(item["type"], 0) + 1

    REVIEW_FILE.parent.mkdir(parents=True, exist_ok=True)
    REVIEW_FILE.write_text(
        json.dumps({"instructions": INSTRUCTIONS, "summary": summary, "items": items},
                   ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(items)} items to {REVIEW_FILE.relative_to(ROOT)}: {summary}")
    if kept:
        print(f"Kept {kept} answers from the previous file.")
    return 0


# ----------------------------------------------------------------------
# apply
# ----------------------------------------------------------------------

def apply() -> int:
    if not REVIEW_FILE.exists():
        print("No review file yet — run: python scrapers/manual_review.py build")
        return 1
    items = json.loads(REVIEW_FILE.read_text(encoding="utf-8"))["items"]

    applied, waiting, missing = 0, 0, []
    chapters: dict[str, dict] = {}
    by_hand: dict[tuple[str, int], dict] = {}
    for item in items:
        fix = item["your_fix"]
        if all(value is None for value in fix.values()):
            waiting += 1
            continue
        if item["type"] == "sanskrit_gap":
            if fix.get("sanskrit"):
                start = fix.get("verse_start") or item["verses_without_sanskrit"][0]
                end = fix.get("verse_end") or item["verses_without_sanskrit"][-1]
                record = by_hand.setdefault((item["sthana"], item["chapter_number"]), {
                    "source": "manual", "sthana": item["sthana"], "chapter_number": item["chapter_number"],
                    "verses": [],
                })
                record["verses"].append({
                    "verse": start, "verse_end": end, "sanskrit": fix["sanskrit"].strip(),
                    "checked_against": ["by hand"], "item": item["id"],
                    **({"pada": item["pada"]} if item.get("pada") else {}),
                })
            applied += 1
            continue
        path = ROOT / item["file"]
        chapter = chapters.setdefault(item["file"], json.loads(path.read_text(encoding="utf-8")))
        entries = chapter.get("content") or chapter.get("shlokas")
        label_field = "verse_number" if "content" in chapter else "shloka_number"
        entry = _find(entries, item["match"], label_field)
        if entry is None:
            missing.append(item["id"])
            continue

        if item["type"] in ("uncertain_verse_number", "inferred_verse_number", "verse_number_correction"):
            if fix.get("not_a_verse"):
                # A heading such as "दशप्राणायतनीयाध्यायोपक्रमः" ("the chapter ... begins").
                entry["is_heading"] = True
                entry["verse_uncertain"] = entry["verse_inferred"] = False
                entry["label_note"] = f"not a verse, marked by hand (manual_fixes.json item {item['id']})"
                applied += 1
                continue
            start = fix["verse_start"]
            end = fix["verse_end"] if fix["verse_end"] is not None else start
            if start is None:  # only the end filled in: not answered yet
                waiting += 1
                continue
            part = fix.get("verse_part")
            entry.setdefault("source_label", entry.get(label_field))
            entry["verse_start"], entry["verse_end"], entry["verse_part"] = start, end, part
            label = str(start) if start == end else f"{start}-{end}"
            entry[label_field] = f"{label}-{part}" if part else label
            entry["verse_uncertain"] = entry["verse_inferred"] = False
            entry["number_source"] = "manual"
            entry["label_note"] = f"fixed by hand (manual_fixes.json item {item['id']})"
        elif item["type"] == "missing_sanskrit" and fix.get("sanskrit"):
            entry["sanskrit"] = fix["sanskrit"].strip()
            entry["sanskrit_note"] = f"added by hand (manual_fixes.json item {item['id']})"
        elif item["type"] == "missing_english" and fix.get("english"):
            entry["english"] = fix["english"].strip()
            entry["english_note"] = f"added by hand (manual_fixes.json item {item['id']})"
        elif fix.get("not_available"):
            entry["not_available_note"] = f"checked by hand: not available (item {item['id']})"
        applied += 1

    for relative, chapter in chapters.items():
        if "shlokas" in chapter:
            # A number set by hand can meet another entry's: pieces of one verse.
            _number_parts(chapter)
        (ROOT / relative).write_text(json.dumps(chapter, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Numbers set by hand, by resolve_uncertain_verses.py or by
    # split_unnumbered_paragraphs.py can make two pieces of one verse meet
    # ("26", "26"): number the pieces of every WisdomLib chapter once more.
    for path in sorted((RAW / "wisdomlib").glob("*.json")):
        chapter = json.loads(path.read_text(encoding="utf-8"))
        before = json.dumps(chapter["content"], ensure_ascii=False)
        number_parts(chapter["content"])
        if json.dumps(chapter["content"], ensure_ascii=False) != before:
            path.write_text(json.dumps(chapter, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Sanskrit supplied by hand lives in its own folder, rebuilt from the answers.
    manual_dir = RAW / "manual"
    for old in manual_dir.glob("*.json"):
        old.unlink()
    for (sthana, chapter_number), record in by_hand.items():
        manual_dir.mkdir(parents=True, exist_ok=True)
        (manual_dir / f"{sthana.lower()}_ch{chapter_number:02d}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"Applied {applied}, waiting for an answer {waiting}.")
    if missing:
        print(f"Could not find items {missing} — the data changed since the file was built; "
              "run 'build' again (your answers are kept).")
    return 1 if missing else 0


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "build":
        raise SystemExit(build())
    if command == "apply":
        raise SystemExit(apply())
    print(__doc__)
    raise SystemExit(2)

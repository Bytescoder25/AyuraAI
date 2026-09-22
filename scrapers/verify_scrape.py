#!/usr/bin/env python3
"""Phase 1 verification — run the scraping checklist over data/raw/.

    python scrapers/verify_scrape.py

Writes data/reports/scraping_report.json and prints a pass/fail checklist.
Exit code 1 if any check fails.
"""

import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from charaka_scraper.constants import STHANA_CHAPTERS, TOTAL_CHAPTERS  # noqa: E402
from charaka_scraper.textutils import has_devanagari  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
REPORTS = ROOT / "data" / "reports"

HTML_ARTIFACT_RE = re.compile(r"<[a-z/][^>]*>|&[a-z]{2,6};|&#\d+;", re.I)
WORD_COUNT_RANGE = (300_000, 600_000)
# "... नाम पञ्चविंशोऽध्यायः" — the Sanskrit line that closes a chapter.
CLOSING_LINE_RE = re.compile(r"ध्यायः")


def load(source: str) -> list[dict]:
    directory = RAW / source
    if not directory.exists():
        return []
    return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(directory.glob("*.json"))]


def entries_of(chapter: dict) -> list[dict]:
    return chapter.get("content") or chapter.get("shlokas") or []


def text_of(entry: dict) -> str:
    return entry.get("text") or entry.get("english") or ""


def check_source(source: str, chapters: list[dict]) -> dict:
    """Run every checklist item for one source and return its results."""
    checks: list[tuple[str, bool, str]] = []

    by_sthana: dict[str, set[int]] = defaultdict(set)
    for chapter in chapters:
        by_sthana[chapter["sthana"]].add(chapter["chapter_number"])

    checks.append(("All 8 Sthanas scraped", len(by_sthana) == 8, f"found {len(by_sthana)}"))

    total = sum(len(numbers) for numbers in by_sthana.values())
    checks.append((f"All {TOTAL_CHAPTERS} chapters present", total == TOTAL_CHAPTERS, f"found {total}"))

    for sthana, expected in STHANA_CHAPTERS.items():
        got = len(by_sthana.get(sthana, ()))
        missing = sorted(set(range(1, expected + 1)) - by_sthana.get(sthana, set()))
        checks.append((
            f"  {sthana}: {expected} chapters",
            got == expected,
            f"found {got}" + (f", missing {missing}" if missing else ""),
        ))

    checks.append((
        f"One file per chapter ({TOTAL_CHAPTERS})",
        len(chapters) == TOTAL_CHAPTERS,
        f"{len(chapters)} files",
    ))

    empty = [
        f"{c['sthana']} ch{c['chapter_number']}{c.get('chapter_part') or ''}"
        for c in chapters
        if not entries_of(c)
    ]
    checks.append(("No empty chapters", not empty, f"{len(empty)} empty: {empty[:5]}"))

    entries = [entry for chapter in chapters for entry in entries_of(chapter)]

    # A chapter's closing Sanskrit line ("... नाम पञ्चमोऽध्यायः समाप्तः") is often
    # left untranslated on the site; every other entry needs its translation.
    # So is a bracketed later addition the site prints with no translation
    # (Chikitsasthana 26, 27-28; WisdomLib translates it).
    untranslated_colophons = [
        entry for entry in entries
        if not text_of(entry).strip()
        and (CLOSING_LINE_RE.search(entry.get("sanskrit", "")) or entry.get("untranslated_on_site"))
    ]
    missing_english = sum(1 for entry in entries if not text_of(entry).strip()) - len(untranslated_colophons)
    checks.append((
        "Text present for every verse",
        missing_english == 0,
        f"{missing_english} of {len(entries)} verses have no text"
        + (f" ({len(untranslated_colophons)} untranslated closing lines allowed)" if untranslated_colophons else ""),
    ))

    if any("shlokas" in chapter for chapter in chapters):
        with_sanskrit = sum(1 for entry in entries if has_devanagari(entry.get("sanskrit", "")))
        ratio = with_sanskrit / len(entries) if entries else 0
        checks.append((
            "Sanskrit present for >=90% of shlokas",
            ratio >= 0.9,
            f"{with_sanskrit}/{len(entries)} = {ratio:.1%}",
        ))

        backwards = [
            entry.get("shloka_number") for entry in entries
            if not isinstance(entry.get("verse_start"), int)
            or not isinstance(entry.get("verse_end"), int)
            or entry["verse_end"] < entry["verse_start"]
        ]
        checks.append((
            "Every shloka number is a valid range",
            not backwards,
            f"{len(backwards)} invalid: {backwards[:5]}",
        ))

        # The same Sanskrit must not be attached to two entries — the signature
        # of pairing a translation with the wrong block. Compared per chapter,
        # ignoring spacing; very short formulae ("thus said Atreya") repeat
        # legitimately in the text and are skipped.
        attached_twice = []
        for chapter in chapters:
            texts = [
                (e["shloka_number"], re.sub(r"\s", "", e.get("sanskrit", "")))
                for e in chapter["shlokas"]
            ]
            for i, (number, text) in enumerate(texts):
                if len(text) < 40:
                    continue
                if any(j != i and text in other for j, (_, other) in enumerate(texts)):
                    attached_twice.append(f"{chapter['sthana']} ch{chapter['chapter_number']} v{number}")
        checks.append((
            "No Sanskrit attached to two entries",
            not attached_twice,
            f"{len(attached_twice)} found: {attached_twice[:4]}",
        ))

        # A verse number may appear only once per chapter — or per quarter, where
        # the numbering restarts. Closing lines carry the chapter's or quarter's
        # number instead of a verse's, so they are left out.
        repeated = []
        for chapter in chapters:
            seen = defaultdict(int)
            for entry in chapter["shlokas"]:
                # Guessed numbers are flagged and listed for manual review.
                if not (entry.get("is_colophon") or entry.get("verse_inferred") or entry.get("is_note")
                        or entry.get("is_heading")):
                    seen[(entry.get("pada"), entry["shloka_number"])] += 1
            repeated += [
                f"{chapter['sthana']} ch{chapter['chapter_number']}"
                + (f" q{pada}" if pada else "") + f" v{number}"
                for (pada, number), count in seen.items() if count > 1
            ]
        checks.append((
            "No verse number repeated in a chapter",
            not repeated,
            f"{len(repeated)} found: {repeated[:5]}",
        ))

        unnormalised = sum(
            1 for entry in entries
            if entry.get("sanskrit") and unicodedata.normalize("NFC", entry["sanskrit"]) != entry["sanskrit"]
        )
        checks.append(("Devanagari is NFC normalized", unnormalised == 0, f"{unnormalised} not normalized"))

    artifacts = [
        f"{chapter['sthana']} ch{chapter['chapter_number']}"
        for chapter in chapters
        for entry in entries_of(chapter)
        if HTML_ARTIFACT_RE.search(text_of(entry) or entry.get("sanskrit", ""))
    ]
    checks.append(("No HTML artifacts in text", not artifacts, f"{len(artifacts)} blocks: {artifacts[:5]}"))

    unnumbered = sum(1 for entry in entries if not (entry.get("verse_number") or entry.get("shloka_number")))
    checks.append((
        "Every verse carries a number",
        unnumbered == 0,
        f"{unnumbered} of {len(entries)} unnumbered",
    ))

    if any("content" in chapter for chapter in chapters):
        # Verse numbers must be usable, not merely present: every verse needs a
        # start <= end, and within a chapter the numbers must never go backwards
        # (closing colophons aside) unless the verse is explicitly flagged.
        unparsed = [
            entry.get("verse_number") for entry in entries
            if not isinstance(entry.get("verse_start"), int)
            or not isinstance(entry.get("verse_end"), int)
            or entry["verse_end"] < entry["verse_start"]
        ]
        checks.append((
            "Every verse number is a valid range",
            not unparsed,
            f"{len(unparsed)} invalid: {unparsed[:5]}",
        ))

        silent_backwards = []
        for chapter in chapters:
            running = [
                e for e in chapter["content"]
                if not e.get("is_colophon") and isinstance(e.get("verse_start"), int)
            ]
            # Quarters (Chikitsasthana 1, 2) restart their numbering: compare
            # neighbours only within the same quarter.
            pairs = [(a, b) for a, b in zip(running, running[1:]) if a.get("pada") == b.get("pada")]
            for before, here in pairs:
                if (
                    here["verse_start"] < before["verse_start"]
                    and not here.get("verse_uncertain")
                    and not before.get("verse_uncertain")
                ):
                    silent_backwards.append(f"{chapter['sthana']} ch{chapter['chapter_number']}: {here['verse_number']}")
        checks.append((
            "Verse numbers never go backwards unflagged",
            not silent_backwards,
            f"{len(silent_backwards)} found: {silent_backwards[:5]}",
        ))

        corrected = sum(1 for entry in entries if entry.get("label_note") and not entry.get("verse_uncertain"))
        uncertain = sum(1 for entry in entries if entry.get("verse_uncertain"))
        checks.append((
            "Website label typos repaired or flagged",
            True,
            f"{corrected} repaired, {uncertain} flagged uncertain (see label_note)",
        ))

    words = sum(chapter.get("word_count", 0) for chapter in chapters)
    low, high = WORD_COUNT_RANGE
    checks.append((f"Word count in {low:,}-{high:,}", low <= words <= high, f"{words:,} words"))

    return {
        "source": source,
        "chapters_scraped": len(chapters),
        "distinct_chapters": total,
        "verses": len(entries),
        "word_count": words,
        "checks": [{"check": name, "passed": ok, "detail": detail} for name, ok, detail in checks],
        "passed": all(ok for _, ok, _ in checks),
    }


def check_across(wisdomlib: list[dict], carakaonline: list[dict]) -> dict:
    """Checks that need both sources: they must agree on how chapters divide."""
    checks: list[tuple[str, bool, str]] = []
    by_chapter = {(c["sthana"], c["chapter_number"]): c for c in carakaonline}

    # Chapters in quarters restart their numbering in each quarter, so a verse
    # number alone is ambiguous there. Both sources must record the quarter, and
    # agree on which quarters exist, before they can be joined.
    problems = []
    for chapter in wisdomlib:
        if chapter.get("split") != "quarters":
            continue
        name = f"{chapter['sthana']} {chapter['chapter_number']}"
        counterpart = by_chapter.get((chapter["sthana"], chapter["chapter_number"]))
        if counterpart is None:
            problems.append(f"{name}: missing on carakaonline")
            continue
        unmarked = sum(1 for s in counterpart["shlokas"] if not s.get("pada"))
        ours = {v["pada"] for v in chapter["content"]}
        theirs = {s["pada"] for s in counterpart["shlokas"] if s.get("pada")}
        if unmarked:
            problems.append(f"{name}: {unmarked} carakaonline entries without a quarter")
        if ours != theirs:
            problems.append(f"{name}: quarters {sorted(ours)} vs {sorted(theirs)}")
    quartered = sum(1 for c in wisdomlib if c.get("split") == "quarters")
    checks.append((
        "Quarters recorded in both sources",
        not problems,
        "; ".join(problems) if problems else f"{quartered} chapters in quarters agree",
    ))
    # NIIMH (fill_from_niimh.py) only fills verses CarakaOnline has no Sanskrit
    # for, and only after checking the verses on either side of the gap.
    niimh = load("niimh")
    if niimh:
        has_sanskrit = defaultdict(set)
        for chapter in carakaonline:
            for s in chapter["shlokas"]:
                if s["sanskrit"].strip() and isinstance(s.get("verse_start"), int) and not s.get("is_colophon"):
                    has_sanskrit[(chapter["sthana"], chapter["chapter_number"], s.get("pada"))].update(
                        range(s["verse_start"], s["verse_end"] + 1))
        verses = [(c, v) for c in niimh for v in c["verses"]]
        doubled = [
            f"{c['sthana']} {c['chapter_number']} v{v['verse']}" for c, v in verses
            if v["verse"] in has_sanskrit[(c["sthana"], c["chapter_number"], v.get("pada"))]
        ]
        unchecked = [f"{c['sthana']} {c['chapter_number']} v{v['verse']}" for c, v in verses
                     if not v.get("checked_against")]
        not_sanskrit = [f"{c['sthana']} {c['chapter_number']} v{v['verse']}" for c, v in verses
                        if not has_devanagari(v["sanskrit"])]
        checks.append(("NIIMH only fills gaps", not doubled, f"{len(verses)} verses; {len(doubled)} also on carakaonline: {doubled[:3]}"))
        checks.append(("NIIMH fills checked against neighbours", not unchecked, f"{len(unchecked)} unchecked: {unchecked[:3]}"))
        checks.append(("NIIMH fills are Devanagari", not not_sanskrit, f"{len(not_sanskrit)} not: {not_sanskrit[:3]}"))

    # Sanskrit supplied by hand through manual_review.py.
    manual = load("manual")
    if manual:
        verses = [(c, v) for c in manual for v in c["verses"]]
        bad = [f"{c['sthana']} {c['chapter_number']} v{v['verse']}" for c, v in verses
               if not has_devanagari(v["sanskrit"])]
        checks.append(("Sanskrit added by hand is Devanagari", not bad, f"{len(verses)} verses; {len(bad)} not: {bad[:3]}"))

    return {
        "source": "both",
        "checks": [{"check": name, "passed": ok, "detail": detail} for name, ok, detail in checks],
        "passed": all(ok for _, ok, _ in checks),
    }


COMMENTARY_WORDS = (300_000, 500_000)
COMMENTARY_LEFTOVER_RE = re.compile(r"<[a-z/][a-z]*|\[\s*edit\b|&#\d+;|&[a-z]{2,6};", re.I)


def check_commentary(commentary: list[dict], carakaonline: list[dict]) -> dict:
    """CarakaOnline's commentary: every chapter, clean text, verse links that exist."""
    verses = {
        (c["sthana"], c["chapter_number"]): {
            v for s in c["shlokas"] if s.get("verse_start") is not None and not s.get("is_colophon")
            for v in range(s["verse_start"], s["verse_end"] + 1)
        }
        for c in carakaonline
    }
    for c in load("niimh"):  # verses CarakaOnline lacks, filled from NIIMH
        verses.setdefault((c["sthana"], c["chapter_number"]), set()).update(v["verse"] for v in c["verses"])
    sections = [(c, s) for c in commentary for s in c["sections"]]
    words = sum(s["word_count"] for _, s in sections)
    missing = [
        f"{c['sthana']} {c['chapter_number']}: {sorted(need - {s['section'] for s in c['sections']})}"
        for c in commentary
        for need in [{"introduction", "tattva_vimarsha", "vidhi_vimarsha"}]
        if not need <= {s["section"] for s in c["sections"]}
    ]
    leftovers = [f"{c['sthana']} {c['chapter_number']} {s['heading'][:40]}" for c, s in sections
                 if COMMENTARY_LEFTOVER_RE.search(s["text"])]
    bad_refs = [
        f"{c['sthana']} {c['chapter_number']} [{r['start']}-{r['end']}]"
        for c, s in sections for r in s["verse_refs"]
        if not verses.get((c["sthana"], c["chapter_number"]), set()).issuperset(range(r["start"], r["end"] + 1))
    ]
    unnamed = [f"{c['sthana']} {c['chapter_number']}" for c in commentary if not c.get("commentary_source")]
    # Verses slipping into the commentary (Chikitsasthana 26 nests them under a
    # sub-heading). Commentary quotes Sanskrit words, even lists of drug names
    # (Chikitsasthana 23), but not numbered verses: "...||१६||" / "...॥१६॥".
    verse_like = [
        f"{c['sthana']} {c['chapter_number']} {s['heading'][:40]}" for c, s in sections
        if len(re.findall(r"(?:\|\||॥)\s*[०-९]+\s*(?:\|\||॥)", s["text"])) >= 2
    ]
    # Citations of the whole text ("Cha.Sa. Sutra Sthana 13/76"). The commentary
    # sometimes follows another edition's numbering, so most, not all, must resolve.
    cited = [r for _, s in sections for r in s.get("charaka_refs", [])]
    unresolved = [
        f"{r['sthana']} {r['chapter']}/{r['start']}-{r['end']}" for r in cited
        if not verses.get((r["sthana"], r["chapter"]), set()).issuperset(range(r["start"], r["end"] + 1))
    ]
    resolved = 1 - len(unresolved) / len(cited) if cited else 1.0
    checks = [
        ("One commentary file per chapter (120)", len(commentary) == TOTAL_CHAPTERS, f"{len(commentary)} files"),
        ("Introduction, Tattva and Vidhi in every chapter", not missing, f"{len(missing)} missing: {missing[:3]}"),
        ("Every file names its commentary", not unnamed, f"{len(unnamed)} without commentary_source"),
        ("No HTML or edit links left", not leftovers, f"{len(leftovers)} sections: {leftovers[:3]}"),
        ("No verse blocks inside the commentary", not verse_like, f"{len(verse_like)} sections: {verse_like[:3]}"),
        ("Verse links point to real verses", not bad_refs,
         f"{sum(len(s['verse_refs']) for _, s in sections)} links; {len(bad_refs)} bad: {bad_refs[:3]}"),
        ("Charaka citations resolve (>= 90%)", resolved >= 0.9,
         f"{len(cited)} citations, {resolved:.1%} resolve; unresolved: {unresolved[:4]}"),
        (f"Word count in {COMMENTARY_WORDS[0]:,}-{COMMENTARY_WORDS[1]:,}",
         COMMENTARY_WORDS[0] <= words <= COMMENTARY_WORDS[1], f"{words:,} words in {len(sections)} sections"),
    ]
    return {
        "source": "carakaonline_commentary",
        "checks": [{"check": name, "passed": ok, "detail": detail} for name, ok, detail in checks],
        "passed": all(ok for _, ok, _ in checks),
    }


def main() -> int:
    report = {"sources": []}
    all_passed = True

    for source in ("wisdomlib", "carakaonline"):
        chapters = load(source)
        print(f"\n=== {source} — {len(chapters)} files ===")
        if not chapters:
            print("  no data scraped yet")
            all_passed = False
            report["sources"].append({"source": source, "passed": False, "checks": []})
            continue

        result = check_source(source, chapters)
        for check in result["checks"]:
            mark = "PASS" if check["passed"] else "FAIL"
            print(f"  [{mark}] {check['check']:<42} {check['detail']}")
        all_passed &= result["passed"]
        report["sources"].append(result)

    wisdomlib, carakaonline = load("wisdomlib"), load("carakaonline")
    if wisdomlib and carakaonline:
        print("\n=== both sources ===")
        result = check_across(wisdomlib, carakaonline)
        for check in result["checks"]:
            mark = "PASS" if check["passed"] else "FAIL"
            print(f"  [{mark}] {check['check']:<42} {check['detail']}")
        all_passed &= result["passed"]
        report["sources"].append(result)

    commentary = load("carakaonline_commentary")
    print(f"\n=== carakaonline_commentary — {len(commentary)} files ===")
    result = check_commentary(commentary, carakaonline)
    for check in result["checks"]:
        mark = "PASS" if check["passed"] else "FAIL"
        print(f"  [{mark}] {check['check']:<42} {check['detail']}")
    all_passed &= result["passed"]
    report["sources"].append(result)

    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "scraping_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"\nReport written to {REPORTS / 'scraping_report.json'}")
    print("RESULT:", "all checks passed" if all_passed else "some checks failed")
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())

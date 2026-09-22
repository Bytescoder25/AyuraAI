"""Phase 2, step 2 — merge the sources into one record per chapter.

    python processing/merge.py

Reads data/raw/{carakaonline,wisdomlib,niimh,manual}/ and writes
data/processed/merged/<sthana>_chNN.json plus data/processed/reports/merge_report.json.
data/raw/ is only read.

**Passages.** The sources group verses differently: CarakaOnline has one entry
for "3-4" where WisdomLib has "3" and "4", and CarakaOnline's passages can span
dozens of verses. So entries are matched by *overlapping* verse ranges, not by
equal numbers: every set of entries whose ranges overlap (within one chapter,
and one quarter in Chikitsasthana 1-2) becomes one passage covering the union.
A passage therefore never splits a Sanskrit block from its translation.

**What a passage holds.**

* ``sanskrit``: CarakaOnline's; for verses it lacks, NIIMH's (or Sanskrit
  supplied by hand through manual_fixes.json).
* ``english``: CarakaOnline's translation (the project plan's rule: the more
  scholarly one); WisdomLib's when CarakaOnline has none.
* ``english_alt``: WisdomLib's translation whenever both exist.
* Verse numbers: CarakaOnline's, which Phase 1 reconciled with the printed
  Sanskrit and with NIIMH (the project plan's rule when numbering differs).

**Edition differences.** Both translations number verses alike, but the
editions split a few verses differently: WisdomLib's "90½" (the half verse
after 90) is the start of CarakaOnline's 91, and in Chikitsasthana 28
WisdomLib runs half a verse behind from 96½ on. Before grouping, a WisdomLib
verse whose text clearly matches the CarakaOnline verse next to its own is
placed with that verse (``realign_wisdomlib``; each move is noted on the
passage and listed in the report). data/raw/ keeps WisdomLib's own numbering,
which is right for its edition.

**Alignment check.** After merging, each passage holding both translations is
scored by the words they share; when a neighbouring passage's English fits the
WisdomLib text clearly better, the passage is marked ``alignment: "doubtful"``
and listed in the report for review.

Chapter closing lines, editor's notes and headings are not verses: they are
kept apart under ``closing_lines``.
"""

import json
import math
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scrapers"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from charaka_scraper.constants import STHANAS, slug  # noqa: E402
from resolve_uncertain_verses import content_words  # noqa: E402

import clean  # noqa: E402

RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed" / "merged"
REPORTS = ROOT / "data" / "processed" / "reports"
NIIMH_URL = "https://niimh.nic.in/ebooks/ecaraka/"

# Alignment. A WisdomLib verse is moved to a neighbouring CarakaOnline verse,
# and a merged passage is reported doubtful, when the other text matches with
# a similarity of at least MATCH and LEAD more than its own. Low similarity
# alone proves nothing: the translations word things differently
# ("bhallataka" / "marking-nut"). A neighbour counts only if its numbers are
# within ADJACENT of the WisdomLib verse's own. Texts with fewer than MIN_CONTENT_WORDS
# content words are too short to judge.
MATCH = 0.3
LEAD = 0.15
ADJACENT = 2
MIN_CONTENT_WORDS = 8

SPECIAL_KINDS = (("is_colophon", "colophon"), ("is_note", "note"), ("is_heading", "heading"))
SOURCE_RANK = {"carakaonline": 0, "wisdomlib": 1, "niimh": 2, "manual": 3}
NOTE_FIELDS = ("label_note", "range_note", "sanskrit_note", "english_note", "not_available_note")


# ----------------------------------------------------------------------
# Loading
# ----------------------------------------------------------------------

def _read(path: Path) -> dict | None:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _kind(entry: dict) -> str | None:
    return next((kind for field, kind in SPECIAL_KINDS if entry.get(field)), None)


def _notes(source: str, entry: dict) -> list[dict]:
    label = entry.get("source_label") or entry.get("verse_number") or entry.get("shloka_number")
    notes = [{"source": source, "label": label, "note": entry[f]} for f in NOTE_FIELDS if entry.get(f)]
    if entry.get("number_source"):
        notes.append({"source": source, "label": label,
                      "note": f"verse number set by {entry['number_source']}"})
    return notes


def load_entries(name: str) -> tuple[list[dict], dict]:
    """All entries of one chapter, from every source, in one shape."""
    carakaonline = _read(RAW / "carakaonline" / f"{name}.json")
    wisdomlib = _read(RAW / "wisdomlib" / f"{name}.json")
    extra = {source: _read(RAW / source / f"{name}.json") for source in ("niimh", "manual")}

    entries = []
    for order, e in enumerate(carakaonline["shlokas"]):
        entries.append({
            "source": "carakaonline", "order": order, "kind": _kind(e), "pada": e.get("pada"),
            "start": e["verse_start"], "end": e["verse_end"], "label": e["shloka_number"],
            "english": clean.clean_english(e.get("english")),
            "sanskrit": clean.clean_sanskrit(e.get("sanskrit")),
            "transliteration": clean.clean_transliteration(e.get("transliteration")),
            "section": (e.get("section") or "").strip(), "page": None,
            "notes": _notes("carakaonline", e),
        })
    for order, e in enumerate(wisdomlib["content"]):
        entries.append({
            "source": "wisdomlib", "order": order, "kind": _kind(e), "pada": e.get("pada"),
            "start": e["verse_start"], "end": e["verse_end"], "label": e["verse_number"],
            "english": clean.clean_english(e.get("text")), "sanskrit": "", "transliteration": "",
            "section": (e.get("section") or "").strip(), "page": e.get("page"),
            "notes": _notes("wisdomlib", e),
        })
    for source, record in extra.items():
        for order, e in enumerate((record or {}).get("verses", [])):
            end = e.get("verse_end") or e["verse"]
            entries.append({
                "source": source, "order": order, "kind": None, "pada": e.get("pada"),
                "start": e["verse"], "end": end,
                "label": str(e["verse"]) if end == e["verse"] else f"{e['verse']}-{end}",
                "english": "", "sanskrit": clean.clean_sanskrit(e["sanskrit"]), "transliteration": "",
                "section": "", "page": None,
                "notes": [{"source": source, "label": str(e["verse"]),
                           "note": f"Sanskrit from {source}, checked against {e.get('checked_against')}"}],
            })
    return entries, {"carakaonline": carakaonline, "wisdomlib": wisdomlib, **extra}


# ----------------------------------------------------------------------
# Grouping into passages
# ----------------------------------------------------------------------

def group_overlapping(entries: list[dict]) -> list[list[dict]]:
    """Split entries of one run of numbering into groups of overlapping ranges."""
    ordered = sorted(entries, key=lambda e: (e["start"], e["end"], SOURCE_RANK[e["source"]], e["order"]))
    groups, current, current_end = [], [], None
    for entry in ordered:
        if current and entry["start"] > current_end:
            groups.append(current)
            current = []
        if not current:
            current_end = entry["end"]
        current.append(entry)
        current_end = max(current_end, entry["end"])
    if current:
        groups.append(current)
    return groups


def _in_source_order(entries: list[dict], source: str) -> list[dict]:
    return sorted((e for e in entries if e["source"] == source), key=lambda e: e["order"])


def build_passage(name: str, pada: int | None, group: list[dict]) -> dict:
    start = min(e["start"] for e in group)
    end = max(e["end"] for e in group)
    carakaonline = _in_source_order(group, "carakaonline")
    wisdomlib = _in_source_order(group, "wisdomlib")

    # Sanskrit: CarakaOnline's blocks, plus gap-filled verses it does not cover.
    pieces = [e for e in carakaonline if e["sanskrit"]]
    covered = {v for e in pieces for v in range(e["start"], e["end"] + 1)}
    fills = [e for e in group if e["source"] in ("niimh", "manual")
             and not covered.issuperset(range(e["start"], e["end"] + 1))]
    pieces = sorted(pieces + fills, key=lambda e: (e["start"], SOURCE_RANK[e["source"]], e["order"]))

    transliterations, generated = [], False
    for piece in pieces:
        if clean.transliteration_matches(piece["sanskrit"], piece["transliteration"]):
            transliterations.append(piece["transliteration"])
        else:
            # none on the site, or one missing a verse / carrying a stray Devanagari
            # letter ("āmँll"): generated from the Devanagari instead
            transliterations.append(clean.transliterate(piece["sanskrit"]))
            generated = True

    co_english = [e["english"] for e in carakaonline if e["english"]]
    wl_english = [e["english"] for e in wisdomlib if e["english"]]
    if co_english:
        english, english_source = "\n\n".join(co_english), "carakaonline"
        english_alt = "\n\n".join(wl_english) or None
    else:
        english, english_source, english_alt = "\n\n".join(wl_english), "wisdomlib", None

    section = next((e["section"] for e in carakaonline if e["section"]), None) or next(
        (e["section"] for e in wisdomlib if e["section"]), None)
    sanskrit_sources = sorted({p["source"] for p in pieces}, key=SOURCE_RANK.get)
    label = str(start) if start == end else f"{start}-{end}"
    quarter = f"_p{pada}" if pada else ""

    return {
        "passage_id": f"{name}{quarter}_v{start:03d}-{end:03d}",
        "pada": pada,
        "verse_start": start,
        "verse_end": end,
        "verse_label": label,
        "section": section,
        "sanskrit": "\n".join(p["sanskrit"] for p in pieces) or None,
        "transliteration": "\n".join(transliterations) or None,
        "transliteration_generated": generated,
        "english": english or None,
        "english_source": english_source if english else None,
        "english_alt": english_alt,
        "english_alt_source": "wisdomlib" if english_alt else None,
        "sanskrit_source": "+".join(sanskrit_sources) or None,
        "source_labels": {
            source: [e["label"] for e in _in_source_order(group, source)]
            for source in ("carakaonline", "wisdomlib", "niimh", "manual")
            if any(e["source"] == source for e in group)
        },
        "wisdomlib_pages": sorted({e["page"] for e in wisdomlib if e["page"]}) or None,
        "alignment": None,
        "alignment_score": None,
        "notes": [n for e in group for n in e["notes"]],
        "word_count": clean.word_count(english),
    }


# ----------------------------------------------------------------------
# Alignment check
# ----------------------------------------------------------------------

def similarity(a: str, b: str) -> float:
    """Content words shared by two translations, fair to texts of unequal length.

    |A & B| / sqrt(|A| * |B|): unlike the share of the shorter text, a very
    short or very long passage cannot score high merely by its length.
    """
    words_a, words_b = content_words(a), content_words(b)
    if not words_a or not words_b:
        return 0.0
    return len(words_a & words_b) / math.sqrt(len(words_a) * len(words_b))


def _clearly_better(own: float, other: float) -> bool:
    return other >= MATCH and other >= own + LEAD


def realign_wisdomlib(entries: list[dict]) -> list[dict]:
    """Move WisdomLib verses to the neighbouring CarakaOnline verse they match.

    The editions split a few verses differently: WisdomLib's "90½" (the half
    verse after 90) is the start of CarakaOnline's 91, and Chikitsasthana 28
    runs half a verse behind from 96½ on. A WisdomLib entry takes the verse
    range of the CarakaOnline passage right next to its own (by number) when
    its text clearly matches that one instead. Decisions are made on the
    original numbering, then applied. Returns what was moved.
    """
    co = sorted((e for e in entries if e["source"] == "carakaonline" and e["english"]),
                key=lambda e: (e["start"], e["order"]))
    moves = []
    for entry in entries:
        if entry["source"] != "wisdomlib" or len(content_words(entry["english"])) < MIN_CONTENT_WORDS:
            continue
        own = [i for i, c in enumerate(co) if c["start"] <= entry["end"] and entry["start"] <= c["end"]]
        if not own:
            continue
        own_score = similarity(entry["english"], " ".join(co[i]["english"] for i in own))
        # Only the passages either side, and only if they are next to this
        # verse's own number: a summary line matching the chapter's closing
        # verse ten verses on is not an edition difference.
        candidates = [
            co[i] for i in (own[0] - 1, own[-1] + 1)
            if 0 <= i < len(co)
            and co[i]["start"] <= entry["end"] + ADJACENT and co[i]["end"] >= entry["start"] - ADJACENT
        ]
        scored = [(similarity(entry["english"], c["english"]), c) for c in candidates]
        best_score, best = max(scored, key=lambda pair: pair[0], default=(0.0, None))
        if best and _clearly_better(own_score, best_score):
            moves.append((entry, best, own_score, best_score))

    for entry, target, own_score, best_score in moves:
        entry["notes"].append({
            "source": "wisdomlib", "label": entry["label"],
            "note": (f"edition difference: WisdomLib verse {entry['label']} matches CarakaSamhitaOnline "
                     f"verse {target['label']} (similarity {best_score:.2f} against {own_score:.2f}); "
                     f"placed with it"),
        })
        entry["start"], entry["end"] = target["start"], target["end"]
    return [{"wisdomlib": e["label"], "moved_to": t["label"], "pada": e["pada"],
             "similarity_own": round(o, 2), "similarity_new": round(b, 2), "text": e["english"][:100]}
            for e, t, o, b in moves]


def check_alignment(passages: list[dict]) -> None:
    """Score each passage's two translations against each other and its neighbours."""
    for i, passage in enumerate(passages):
        alt = passage["english_alt"]
        if not alt:
            passage["alignment"] = "single_translation"
            continue
        if min(len(content_words(passage["english"])), len(content_words(alt))) < MIN_CONTENT_WORDS:
            passage["alignment"] = "too_short_to_check"
            continue
        score = similarity(passage["english"], alt)
        passage["alignment_score"] = round(score, 2)
        # Only a neighbour's CarakaOnline English is evidence: where its English
        # is WisdomLib's own, the WisdomLib text would be compared with itself.
        neighbours = [passages[j] for j in (i - 1, i + 1)
                      if 0 <= j < len(passages) and passages[j]["english_source"] == "carakaonline"]
        scored = [(similarity(n["english"], alt), n) for n in neighbours]
        best_score, best = max(scored, key=lambda pair: pair[0], default=(0.0, None))
        if best and _clearly_better(score, best_score):
            passage["alignment"] = "doubtful"
            passage["alignment_detail"] = {
                "wisdomlib_fits_better_with": best["passage_id"],
                "score_there": round(best_score, 2),
            }
        else:
            passage["alignment"] = "ok"


# ----------------------------------------------------------------------
# Chapters
# ----------------------------------------------------------------------

def source_version() -> str:
    """The commit data/raw/ was last changed in, '+dirty' if it has uncommitted changes."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    commit = git("log", "-1", "--format=%h", "--", "data/raw") or "unknown"
    return commit + ("+dirty" if git("status", "--porcelain", "--", "data/raw") else "")


def merge_chapter(sthana: str, sthana_number: int, chapter_number: int, version: str) -> dict:
    name = slug(sthana, chapter_number)
    entries, raw = load_entries(name)
    carakaonline, wisdomlib = raw["carakaonline"], raw["wisdomlib"]

    verses = [e for e in entries if not e["kind"]]
    closing = [e for e in entries if e["kind"]]

    passages = []
    by_pada = defaultdict(list)
    for entry in verses:
        by_pada[entry["pada"]].append(entry)
    realigned = []
    for pada in sorted(by_pada, key=lambda p: p or 0):
        realigned.extend(realign_wisdomlib(by_pada[pada]))
        run = [build_passage(name, pada, g) for g in group_overlapping(by_pada[pada])]
        check_alignment(run)
        passages.extend(run)

    quarters = None
    if wisdomlib.get("split") == "quarters":
        quarters = [{"pada": i, "title": page["title"], "wisdomlib_url": page["url"]}
                    for i, page in enumerate(wisdomlib["pages"], start=1)]

    checked = [p for p in passages if p["alignment"] in ("ok", "doubtful")]
    doubtful = [p for p in passages if p["alignment"] == "doubtful"]
    stats = {
        "passages": len(passages),
        "verses": len({(p["pada"], v) for p in passages for v in range(p["verse_start"], p["verse_end"] + 1)}),
        "both_english": sum(1 for p in passages if p["english_alt"]),
        "carakaonline_english_only": sum(1 for p in passages if p["english_source"] == "carakaonline" and not p["english_alt"]),
        "wisdomlib_english_only": sum(1 for p in passages if p["english_source"] == "wisdomlib"),
        "no_english": sum(1 for p in passages if not p["english"]),
        "no_sanskrit": sum(1 for p in passages if not p["sanskrit"]),
        "sanskrit_gap_filled": sum(1 for p in passages if p["sanskrit_source"] and p["sanskrit_source"] != "carakaonline"),
        "alignment_checked": len(checked),
        "alignment_doubtful": len(doubtful),
        "realigned": len(realigned),
        "agreement_score": round(1 - len(doubtful) / len(checked), 3) if checked else None,
        "closing_lines": len(closing),
        "words_english": sum(p["word_count"] for p in passages),
        "words_english_alt": sum(clean.word_count(p["english_alt"]) for p in passages),
    }

    return {
        "sthana": sthana,
        "sthana_number": sthana_number,
        "chapter_number": chapter_number,
        "chapter_slug": name,
        "chapter_title_english": carakaonline.get("chapter_title_english"),
        "chapter_title_english_alt": wisdomlib.get("chapter_title"),
        "chapter_title_sanskrit": carakaonline.get("chapter_title_sanskrit"),
        "quarters": quarters,
        "sources": {
            "carakaonline": carakaonline["url"],
            "wisdomlib": wisdomlib["url"],
            "wisdomlib_pages": wisdomlib.get("pages"),
            "niimh": NIIMH_URL if raw.get("niimh") else None,
            "manual": bool(raw.get("manual")),
        },
        "source_version": version,
        "passages": passages,
        "closing_lines": [
            {"source": e["source"], "kind": e["kind"], "pada": e["pada"], "label": e["label"],
             "sanskrit": e["sanskrit"] or None, "english": e["english"] or None}
            for e in sorted(closing, key=lambda e: (SOURCE_RANK[e["source"]], e["order"]))
        ],
        "realigned": realigned,
        "merge_stats": stats,
    }


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    version = source_version()

    chapters, totals = [], defaultdict(int)
    for sthana, sthana_number, count in STHANAS:
        for chapter_number in range(1, count + 1):
            chapter = merge_chapter(sthana, sthana_number, chapter_number, version)
            (OUT / f"{chapter['chapter_slug']}.json").write_text(
                json.dumps(chapter, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            stats = chapter["merge_stats"]
            for key, value in stats.items():
                if isinstance(value, int):
                    totals[key] += value
            chapters.append({
                "chapter": f"{sthana} {chapter_number}",
                "file": f"data/processed/merged/{chapter['chapter_slug']}.json",
                **stats,
                "realigned_verses": chapter["realigned"],
                "doubtful": [
                    {"passage_id": p["passage_id"], "score": p["alignment_score"], **p["alignment_detail"],
                     "english": p["english"][:120], "english_alt": p["english_alt"][:120]}
                    for p in chapter["passages"] if p["alignment"] == "doubtful"
                ],
            })

    totals = dict(totals)
    totals["agreement_score"] = round(1 - totals["alignment_doubtful"] / totals["alignment_checked"], 3)
    report = {
        "source_version": version,
        "thresholds": {"match": MATCH, "lead": LEAD, "adjacent": ADJACENT,
                       "min_content_words": MIN_CONTENT_WORDS},
        "totals": totals,
        "lowest_agreement": [
            {"chapter": c["chapter"], "agreement_score": c["agreement_score"],
             "doubtful": c["alignment_doubtful"], "checked": c["alignment_checked"]}
            for c in sorted((c for c in chapters if c["agreement_score"] is not None),
                            key=lambda c: c["agreement_score"])[:15]
        ],
        "chapters": chapters,
    }
    (REPORTS / "merge_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                               encoding="utf-8")

    print(f"Merged {len(chapters)} chapters from data/raw @ {version}")
    for key in ("passages", "verses", "both_english", "carakaonline_english_only", "wisdomlib_english_only",
                "no_english", "no_sanskrit", "sanskrit_gap_filled", "realigned", "alignment_checked", "alignment_doubtful",
                "closing_lines", "words_english", "words_english_alt"):
        print(f"  {key:26} {totals[key]:>8,}")
    print(f"  {'agreement_score':26} {totals['agreement_score']:>8}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

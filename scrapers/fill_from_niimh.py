#!/usr/bin/env python3
"""Fill Sanskrit gaps from NIIMH e-Caraka, and settle guessed verse numbers.

    python scrapers/fill_from_niimh.py

CarakaSamhitaOnline leaves out some verses entirely (Chikitsasthana 26 has
nothing for 188-203) and prints no number for a few passages. NIIMH e-Caraka,
the National Institute of Indian Medical Heritage's edition, has the complete
text with verse numbers, so it fills both gaps:

* **Sanskrit for verses WisdomLib translates but CarakaOnline lacks** is written
  to data/raw/niimh/<chapter>.json as a third source. Before a run of verses is
  filled, the NIIMH verses on either side of it are compared with
  CarakaOnline's Sanskrit for the same numbers; the run is filled only if they
  match, which shows the two editions number that stretch alike. Otherwise it
  is reported and skipped.
* **Guessed verse numbers** in data/raw/carakaonline are replaced by the number
  NIIMH gives the same Sanskrit.

Run after the crawls and resolve_uncertain_verses.py. Pages are cached under
scrapers/.scrapy/niimh_cache, so a re-run does not contact NIIMH again.
"""

import difflib
import hashlib
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from charaka_scraper.constants import STHANA_NUMBER, slug  # noqa: E402
from verify_sanskrit_niimh import (  # noqa: E402
    ADHIKARANA_RE, BASE, CHAPTER_OPTION_RE, SELECT_RE, SLOKA_DIV_RE, USER_AGENT, normalize, to_devanagari,
)

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = RAW / "niimh"
REPORTS = ROOT / "data" / "reports"
CACHE = Path(__file__).resolve().parent / ".scrapy" / "niimh_cache"
REQUEST_DELAY = 2.0

VERSE_END_RE = re.compile(r"॥\s*([०-९]+)\s*॥")
DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
ANCHOR_MATCH = 0.85  # share of a NIIMH anchor verse found in CarakaOnline's Sanskrit
# A neighbouring verse can also confirm the numbering when CarakaOnline has only
# part of it (a half-verse): then a long stretch is shared. Measured on this
# data, unrelated Sanskrit shares at most 7 letters in a row; a real half-verse
# 34 or more. 20 sits well clear of both.
SHARED_STRETCH = 20


# ----------------------------------------------------------------------
# NIIMH, cached
# ----------------------------------------------------------------------

def _post(**fields) -> str:
    body = urllib.parse.urlencode(sorted(fields.items()))
    path = CACHE / (hashlib.sha1(body.encode()).hexdigest() + ".html")
    if path.exists():
        return path.read_text(encoding="utf-8")
    request = urllib.request.Request(
        BASE, data=body.encode(),
        headers={"User-Agent": USER_AGENT, "Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        html = response.read().decode("utf-8", errors="replace")
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
    time.sleep(REQUEST_DELAY)
    return html


def chapter_ids(sthana_number: int) -> dict[tuple[int, int | None], int]:
    """(chapter, quarter or None) -> NIIMH's book-wide chapter id."""
    html = _post(selSthana=sthana_number, selSthOld=1, selAdhOld=1, scriptName="Devanagari")
    select = SELECT_RE.search(html)
    ids = {}
    for chapter, quarter, value in CHAPTER_OPTION_RE.findall(select.group(0) if select else ""):
        ids[(int(chapter), int(quarter) if quarter else None)] = int(value)
    return ids


def adhikaranas(sthana_number: int, chapter_id: int) -> list[tuple[int, int, int]]:
    html = _post(selSthana=sthana_number, selAdhyaya=chapter_id,
                 selSthOld=sthana_number, selAdhOld=chapter_id, scriptName="Devanagari")
    found = []
    for _, verses, value in ADHIKARANA_RE.findall(html):
        numbers = [int(n) for n in re.findall(r"\d+", verses)]
        if numbers:
            found.append((int(value), numbers[0], numbers[-1]))
    return found


def passage(sthana_number: int, chapter_id: int, adhikarana: int) -> str:
    html = _post(selSthana=sthana_number, selAdhyaya=chapter_id, selAdhi=adhikarana,
                 selSthOld=sthana_number, selAdhOld=chapter_id, scriptName="Devanagari")
    return to_devanagari(" ".join(w.strip() for w in SLOKA_DIV_RE.findall(html) if w.strip()))


def verse_texts(sthana_number: int, chapter_id: int, wanted: set[int]) -> dict[int, str]:
    """NIIMH's text for each wanted verse (and its neighbours), split at ॥N॥.

    NIIMH's passages sometimes break mid-verse, so the passage before each one
    needed is read too, and consecutive passages are joined before splitting.
    """
    listed = adhikaranas(sthana_number, chapter_id)
    positions = {
        index for index, (_, start, end) in enumerate(listed)
        if any(start - 1 <= n <= end + 1 for n in wanted)
    }
    positions |= {p - 1 for p in positions if p > 0}

    groups: list[list[int]] = []  # runs of consecutive passages
    for index in sorted(positions):
        if groups and index == groups[-1][-1] + 1:
            groups[-1].append(index)
        else:
            groups.append([index])

    verses: dict[int, str] = {}
    for group in groups:
        text = " ".join(passage(sthana_number, chapter_id, listed[i][0]) for i in group)
        parts = VERSE_END_RE.split(text)  # [text, number, text, number, ..., tail]
        for body, number in zip(parts[0::2], parts[1::2]):
            # First occurrence wins: a closing line reuses the chapter's number.
            verses.setdefault(int(number.translate(DIGITS)), f"{body.strip()}॥{number}॥")
    return verses


# ----------------------------------------------------------------------
# What is needed
# ----------------------------------------------------------------------

def _has_number(entry) -> bool:
    return isinstance(entry.get("verse_start"), int) and isinstance(entry.get("verse_end"), int)


def load(source: str) -> dict[tuple[str, int], dict]:
    chapters = {}
    for path in sorted((RAW / source).glob("*.json")):
        chapter = json.loads(path.read_text(encoding="utf-8"))
        chapters[(chapter["sthana"], chapter["chapter_number"])] = chapter
    return chapters


def sanskrit_gaps(wisdomlib, carakaonline):
    """(sthana, chapter, pada) -> verses WisdomLib translates but CarakaOnline has no Sanskrit for."""
    gaps = {}
    for key, chapter in wisdomlib.items():
        english, sanskrit = defaultdict(set), defaultdict(set)
        for verse in chapter["content"]:
            if _has_number(verse) and not verse.get("is_colophon"):
                english[verse.get("pada")].update(range(verse["verse_start"], verse["verse_end"] + 1))
        for shloka in carakaonline.get(key, {}).get("shlokas", []):
            if _has_number(shloka) and shloka["sanskrit"].strip() and not shloka.get("is_colophon"):
                sanskrit[shloka.get("pada")].update(range(shloka["verse_start"], shloka["verse_end"] + 1))
        for pada, verses in english.items():
            missing = verses - sanskrit[pada]
            if missing:
                gaps[(*key, pada)] = missing
    return gaps


def runs(numbers: set[int]) -> list[tuple[int, int]]:
    found = []
    for n in sorted(numbers):
        if found and n == found[-1][1] + 1:
            found[-1][1] = n
        else:
            found.append([n, n])
    return [tuple(r) for r in found]


def longest_shared(a: str, b: str) -> int:
    a, b = normalize(a), normalize(b)
    return difflib.SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b)).size


def anchor_state(theirs: str, ours: str) -> str:
    """Does NIIMH's verse N match CarakaOnline's verse N? full / partial / mismatch."""
    if coverage(theirs, ours) >= ANCHOR_MATCH:
        return "full"
    return "partial" if longest_shared(theirs, ours) >= SHARED_STRETCH else "mismatch"


def coverage(part: str, whole: str) -> float:
    part, whole = normalize(part), normalize(whole)
    if not part:
        return 0.0
    matcher = difflib.SequenceMatcher(None, part, whole, autojunk=False)
    return sum(block.size for block in matcher.get_matching_blocks()) / len(part)


# ----------------------------------------------------------------------
# main
# ----------------------------------------------------------------------

def main() -> int:
    wisdomlib, carakaonline = load("wisdomlib"), load("carakaonline")

    guessed = defaultdict(list)
    for key, chapter in carakaonline.items():
        for shloka in chapter["shlokas"]:
            if shloka.get("verse_inferred") and shloka["sanskrit"].strip():
                guessed[(*key, shloka.get("pada"))].append(shloka)

    ids: dict[int, dict] = {}
    report = {"filled": [], "skipped": [], "numbers_settled": [], "numbers_unsettled": [],
              "beyond_chapter_end": []}
    written = defaultdict(list)

    # Two passes: settle guessed numbers first, since a corrected number can
    # cover a verse that would otherwise count as a gap.
    for settle in (True, False):
        gaps = {} if settle else sanskrit_gaps(wisdomlib, carakaonline)
        keys = set(guessed) if settle else set(gaps)
        _pass(settle, keys, gaps, guessed, carakaonline, ids, report, written)

    flagged = _flag_beyond_chapter_end(wisdomlib, carakaonline, ids, report)
    _write(written, carakaonline, report)
    for key in flagged:
        chapter = wisdomlib[key]
        (RAW / "wisdomlib" / f"{slug(*key)}.json").write_text(
            json.dumps(chapter, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


def _flag_beyond_chapter_end(wisdomlib, carakaonline, ids, report) -> set:
    """Flag WisdomLib verses numbered past the chapter's last verse on NIIMH.

    Kalpasthana 12 ends at verse 107 on NIIMH, yet WisdomLib has a "108" (from
    its typo "108-107"); Indriyasthana 1 ends at 26, WisdomLib's summary is
    "27". Such a number cannot be right as it stands, so the verse goes to
    manual review. NIIMH is asked only about chapters where WisdomLib runs
    past CarakaOnline's last verse, which normally agrees with NIIMH.
    """
    changed = set()
    for key, chapter in wisdomlib.items():
        sthana, chapter_number = key
        by_quarter = defaultdict(list)
        for verse in chapter["content"]:
            if _has_number(verse) and not verse.get("is_colophon"):
                by_quarter[verse.get("pada")].append(verse)
        for pada, verses in by_quarter.items():
            co_last = max((s["verse_end"] for s in carakaonline.get(key, {}).get("shlokas", [])
                           if _has_number(s) and s.get("pada") == pada and not s.get("is_colophon")), default=0)
            if max(v["verse_end"] for v in verses) <= co_last:
                continue
            sthana_number = STHANA_NUMBER[sthana]
            ids.setdefault(sthana_number, chapter_ids(sthana_number))
            chapter_id = ids[sthana_number].get((chapter_number, pada))
            if chapter_id is None:
                continue
            niimh_last = max((end for _, _, end in adhikaranas(sthana_number, chapter_id)), default=0)
            for verse in verses:
                if niimh_last and verse["verse_end"] > niimh_last and not verse.get("verse_uncertain"):
                    verse["verse_uncertain"] = True
                    verse.setdefault("source_label", verse["verse_number"])
                    verse["label_note"] = (
                        f"numbered past the end of the chapter: NIIMH's last verse is {niimh_last}"
                    )
                    report["beyond_chapter_end"].append(
                        {"chapter": f"{sthana} {chapter_number}", "verse": verse["verse_number"],
                         "niimh_last": niimh_last})
                    changed.add(key)
    return changed


def _pass(settle, keys, gaps, guessed, carakaonline, ids, report, written):
    for key in sorted(keys, key=lambda k: (STHANA_NUMBER[k[0]], k[1], k[2] or 0)):
        sthana, chapter_number, pada = key
        sthana_number = STHANA_NUMBER[sthana]
        name = f"{sthana} {chapter_number}" + (f" quarter {pada}" if pada else "")
        if sthana_number not in ids:
            ids[sthana_number] = chapter_ids(sthana_number)
        chapter_id = ids[sthana_number].get((chapter_number, pada))
        if chapter_id is None:
            report["skipped"].append({"chapter": name, "reason": "chapter not found on NIIMH"})
            continue

        wanted = set(gaps.get(key, ()))
        for shloka in (guessed.get(key, ()) if settle else ()):
            wanted.update(range(shloka["verse_start"] - 8, shloka["verse_end"] + 9))
        verses = verse_texts(sthana_number, chapter_id, {n for n in wanted if n > 0})
        co_shlokas = [s for s in carakaonline[(sthana, chapter_number)]["shlokas"] if s.get("pada") == pada]

        def co_sanskrit_for(n):
            return next((s["sanskrit"] for s in co_shlokas
                         if _has_number(s) and s["verse_start"] <= n <= s["verse_end"] and s["sanskrit"].strip()),
                        None)

        # --- fill gaps, run by run, only where the neighbours line up ---
        for start, end in runs(gaps.get(key, set())):
            anchors = []
            # The verse on each side of the gap; one step further out when the
            # nearest has no Sanskrit on one of the two sites.
            for candidates in ((start - 1, start - 2), (end + 1, end + 2)):
                for n in candidates:
                    ours, theirs = co_sanskrit_for(n), verses.get(n)
                    if ours and theirs:
                        anchors.append((n, anchor_state(theirs, ours)))
                        break
            aligned = [a for a in anchors if a[1] != "mismatch"]
            misaligned = [a for a in anchors if a[1] == "mismatch"]
            missing = [n for n in range(start, end + 1) if n not in verses]
            label = f"{start}" if start == end else f"{start}-{end}"
            if misaligned or not aligned or missing:
                report["skipped"].append({
                    "chapter": name, "verses": label,
                    "reason": ("NIIMH has no text for " + str(missing)) if missing else
                              ("neighbouring verses do not match: " + str(anchors)) if misaligned else
                              "no neighbouring verse to check the numbering against",
                })
                continue
            for n in range(start, end + 1):
                written[key].append({"verse": n, "sanskrit": verses[n], "checked_against": [a[0] for a in aligned]})
            report["filled"].append({"chapter": name, "verses": label, "anchors": aligned})

        # --- settle guessed numbers (first pass only) ---
        for shloka in (guessed.get(key, ()) if settle else ()):
            lines = [l for l in shloka["sanskrit"].split("\n") if normalize(l)]
            first, last = normalize(lines[0])[:24], normalize(lines[-1])[-24:]

            def only_verse_with(probe):
                # A probe must be long enough to be distinctive and found in
                # exactly one verse; otherwise the number stays a guess.
                hits = [n for n, t in verses.items() if len(probe) >= 12 and probe in normalize(t)]
                return hits[0] if len(hits) == 1 else None

            start, end = only_verse_with(first), only_verse_with(last)
            record = {"chapter": name, "guessed": f"{shloka['verse_start']}-{shloka['verse_end']}"}
            if start is not None and end is not None and start <= end:
                shloka["verse_start"], shloka["verse_end"] = start, end
                shloka["shloka_number"] = str(start) if start == end else f"{start}-{end}"
                shloka["verse_inferred"] = False
                shloka["number_source"] = "niimh"
                record["niimh"] = shloka["shloka_number"]
                report["numbers_settled"].append(record)
            else:
                report["numbers_unsettled"].append(record)



def _number_parts(chapter: dict) -> None:
    """Entries that now share one verse number are pieces of that verse.

    Applies where a number came from NIIMH or was set by hand; parts already
    numbered are renumbered in page order to take the newcomer in.

    A passage NIIMH places in verse 23 sits beside CarakaOnline's own entry 23:
    the first half of the verse ("…गण्डैरलसकं चितम्|") and its close ("…||२३||").
    They become parts 1, 2 of verse 23, in page order.
    """
    groups = defaultdict(list)
    for shloka in chapter["shlokas"]:
        if _has_number(shloka) and not (shloka.get("is_colophon") or shloka.get("is_note")
                                        or shloka.get("verse_inferred")):
            groups[(shloka.get("pada"), shloka["verse_start"], shloka["verse_end"])].append(shloka)
    for (_, start, end), members in groups.items():
        if len(members) < 2 or not any(m.get("number_source") in ("niimh", "manual") for m in members):
            continue
        label = str(start) if start == end else f"{start}-{end}"
        for part, shloka in enumerate(members, start=1):
            shloka["verse_part"] = part
            shloka["shloka_number"] = f"{label}-{part}"


def _write(written, carakaonline, report):
    for chapter in carakaonline.values():
        _number_parts(chapter)
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    for (sthana, chapter_number, pada), rows in written.items():
        path = OUT / f"{slug(sthana, chapter_number)}.json"
        record = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {
            "source": "niimh", "sthana": sthana, "sthana_number": STHANA_NUMBER[sthana],
            "chapter_number": chapter_number, "url": BASE, "verses": [],
        }
        record["verses"] += [{**row, **({"pada": pada} if pada else {})} for row in rows]
        path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for key, chapter in carakaonline.items():
        path = RAW / "carakaonline" / f"{slug(*key)}.json"
        path.write_text(json.dumps(chapter, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / "niimh_fill.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    filled = sum(len(rows) for rows in written.values())
    print(f"Sanskrit filled from NIIMH: {filled} verses in {len(report['filled'])} runs "
          f"({len(report['skipped'])} runs skipped)")
    print(f"Guessed numbers settled by NIIMH: {len(report['numbers_settled'])} "
          f"({len(report['numbers_unsettled'])} not found)")
    for skip in report["skipped"]:
        print(f"  skipped {skip['chapter']} {skip.get('verses', '')}: {skip['reason']}")
    for flag in report["beyond_chapter_end"]:
        print(f"  flagged {flag['chapter']} verse {flag['verse']}: NIIMH's chapter ends at {flag['niimh_last']}")


if __name__ == "__main__":
    raise SystemExit(main())

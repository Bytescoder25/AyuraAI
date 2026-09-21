"""Turn WisdomLib's free-text verse labels into structured verse numbers.

The translation labels verses in several ways, all of which occur:

    "12"        single verse              -> 12..12
    "4-5"       range                     -> 4..5
    "8-14½"     range ending on a half    -> 8..14
    "135-36"    abbreviated range         -> 135..136
    "3-1"       verse 3, part 1           -> 3..3, part 1
    "84-22"     verse 84, part 22         -> 84..84, part 22

Some labels are wrong on the website itself. Three passes deal with them:

1. Read each label on its own, fixing what is recognisable from the label:
   a lost separator ("1734731" is 173), a half typed as "1" ("85-851" is
   85-85½), a range running backwards ("84-81½").
2. Mark each chapter's closing line ("Thus, in the Section on ...") as a
   colophon. The website numbers it with the chapter number, so it is not
   part of the verse sequence.
3. Repair single outliers: one number that does not fit between its
   neighbours while the neighbours agree with each other ("49, 41, 42" —
   the 49 is the typo). Only that one label is changed.
4. Number the parts of a verse printed in pieces. The website numbers most
   pieces but prints the last one bare ("50-1", "50"), sometimes the first
   ("9", "9-2"), sometimes none ("68", "68"), and now and then twice ("13-5",
   "13-5"). Where the pieces do not count up by one, they are numbered in page
   order, so "50-1", "50" reads "50-1", "50-2" and "68", "68" reads "68-1",
   "68-2"; numbering that already counts up ("84-20", "84-21") is kept. The
   website's label stays in ``source_label`` with a ``part_note``.

Anything still out of order afterwards cannot be settled from this source
alone and is marked ``verse_uncertain``. Every change keeps the website's
own label in ``source_label`` with a ``label_note`` saying what was done.
"""

import re

_NUM_RE = re.compile(r"\d+")
# A chapter's closing line: "Thus, in the Section on ...", "Thus the first
# chapter on Vitalization is completed", "Thus ends the tetrad of chapters".
# ("Thug" is an OCR slip on the website.)
_COLOPHON_START_RE = re.compile(r"^\s*thu[sg]\b", re.I)
_COLOPHON_WORDS_RE = re.compile(
    r"section on|\bchapters?\b.*\b(completed|ends|entitled)|\btetrad\b|\bquartet\b|is completed|thus ends",
    re.I,
)


# The end of a whole section: "In the treatise compiled by Agnivesha and revised
# by Caraka, at this point ends the whole of the Section on General Principles."
# (Two real verses of Siddhisthana 12 mention "compiled by Agnivesha" too, so
# the line must open with it and say "ends".)
_SECTION_END_RE = re.compile(r"^\s*in the treatise compiled by agnivesha\b.*\bends\b", re.I)


def _is_colophon(text: str) -> bool:
    head = (text or "")[:250]
    return bool(
        (_COLOPHON_START_RE.match(head) and _COLOPHON_WORDS_RE.search(head))
        or _SECTION_END_RE.match(head)
    )


# ----------------------------------------------------------------------
# Pass 1 — each label on its own
# ----------------------------------------------------------------------

def _numbers(label: str) -> list[int]:
    return [int(n) for n in _NUM_RE.findall(label or "")]


def _parse_label(label: str, previous_end: int, prev_first: int | None, next_first: int | None) -> dict:
    """Return verse_start / verse_end / verse_part, plus a note if corrected."""
    numbers = _numbers(label)
    if not numbers:
        return {"verse_start": None, "verse_end": None, "verse_part": None, "note": None}

    first = numbers[0]
    second = numbers[1] if len(numbers) > 1 else None
    start, end, part, note = first, first, None, None

    if second is None:
        if _looks_glued(first, previous_end, next_first):
            start, end, note = _recover_glued(label, previous_end, next_first)
    elif str(second) == f"{first}1":
        # "85-851": the "½" of "85-85½" became a "1". It is one verse.
        note = "half-verse mark garbled on the website; read as a single verse"
    elif second >= first:
        end = second
        if next_first and next_first > first and end >= next_first + 5:
            # "150-551" is 150-151: a range cannot run past the next verse.
            end = max(first, next_first - 1)
            note = "range ran past the next verse on the website; ended it before the next verse"
    elif second < 10:
        part = second  # "3-1": verse 3, part 1
    elif len(str(second)) < len(str(first)):
        prefix = str(first)[: len(str(first)) - len(str(second))]
        expanded = int(prefix + str(second))
        if expanded >= first:
            end = expanded  # "135-36" -> 135-136
        else:
            note = "range ran backwards on the website; kept the first verse"
    elif first in (prev_first, next_first):
        part = second  # "84-22" among "84-21", "84-23": verse 84, part 22
    else:
        note = "range ran backwards on the website; kept the first verse"

    return {"verse_start": start, "verse_end": end, "verse_part": part, "note": note}


def _looks_glued(first: int, previous_end: int, next_first: int | None) -> bool:
    """'1734731' after verse 172: the website dropped the separator.

    It must be far above the verse before it *and* the verse after it.
    Sutrasthana 27 jumps from verse 7 to 309 legitimately, because verses
    8-308 are published as separate pages (27a-27l).
    """
    far_above_previous = (
        bool(previous_end)
        and first > previous_end * 5
        and len(str(first)) > len(str(previous_end)) + 1
    )
    next_continues = next_first is not None and next_first > previous_end
    return far_above_previous and (not next_continues or first > next_first * 5)


def _recover_glued(label: str, previous_end: int, next_first: int | None) -> tuple[int, int, str]:
    """'1734731' between 172½ and 174 -> 173..173."""
    digits = "".join(_NUM_RE.findall(label))
    upper = next_first if next_first and next_first > previous_end else None
    for length in range(len(digits) - 1, 0, -1):
        start = int(digits[:length])
        if start > previous_end and (upper is None or start < upper):
            end = max(start, upper - 1) if upper else start
            return start, end, "separator missing on the website; recovered from neighbouring verses"
    start = previous_end + 1
    return start, start, "unreadable label on the website; placed after the previous verse"


# ----------------------------------------------------------------------
# Pass 3 — single outliers
# ----------------------------------------------------------------------

def _key(verse: dict) -> int:
    # Verse number only. The website lists a verse's parts before the verse
    # itself ("4-1", "4-2", then "4"), so part numbers are not ordered.
    return verse["verse_start"]


def _repair_outliers(sequence: list[dict]) -> None:
    """Fix one number that breaks an otherwise ordered run of verses."""
    for _ in range(3):  # a repair can expose the next one; a few passes suffice
        changed = False
        for i in range(1, len(sequence)):
            before, here = sequence[i - 1], sequence[i]
            if _key(here) >= _key(before):
                continue
            after = sequence[i + 1] if i + 1 < len(sequence) else None
            earlier = sequence[i - 2] if i >= 2 else None

            # Two explanations: `before` is the typo ("39, 49, 41": the 49), or
            # `here` is ("47, 43, 49": the 43). Repair only when exactly one of
            # them leaves the run in order; if both do, the label is ambiguous
            # and is left for the uncertainty check rather than guessed.
            before_is_typo = (
                earlier is not None
                and _key(earlier) <= _key(here)
                and (after is None or _key(here) <= _key(after))
            )
            here_is_typo = (
                after is not None
                and _key(before) <= _key(after)
                and (earlier is None or _key(earlier) <= _key(before))
            )
            if before_is_typo and not here_is_typo:
                changed |= _refit(before, earlier, here)
            elif here_is_typo and not before_is_typo:
                changed |= _refit(here, before, after)
        if not changed:
            return


def _refit(verse: dict, lower: dict, upper: dict) -> bool:
    """Move `verse` into the gap between `lower` and `upper`, if there is one."""
    if lower["verse_start"] == upper["verse_start"]:
        # Between two parts of the same verse ("84-4, 34-5, 84-6").
        start = end = lower["verse_start"]
    else:
        start = lower["verse_end"] + 1
        if start >= upper["verse_start"]:
            return False  # no gap to put it in: leave it for the uncertainty check
        end = upper["verse_start"] - 1
    _note(verse, "number out of sequence on the website; fitted between its neighbours")
    verse["verse_start"], verse["verse_end"] = start, end
    if lower["verse_start"] != upper["verse_start"]:
        verse["verse_part"] = None
    return True


# ----------------------------------------------------------------------
# Entry point
# ----------------------------------------------------------------------

def _note(verse: dict, note: str) -> None:
    verse.setdefault("source_label", verse.get("verse_number"))
    verse["label_note"] = note


def _display(verse: dict) -> str:
    start, end, part = verse["verse_start"], verse["verse_end"], verse["verse_part"]
    label = str(start) if start == end else f"{start}-{end}"
    return f"{label}-{part}" if part else label


def parse_labels(verses: list[dict]) -> None:
    """Pass 1 only: read each label into verse_start / verse_end / verse_part.

    Safe for CarakaOnline, whose chapters legitimately restart their numbering
    (Chikitsasthana 1 and 2 hold four quarters, each starting again at 1), so
    the ordering passes of ``normalise_labels`` must not run there.
    """
    _read_labels(verses)
    for verse in verses:
        if "label_note" in verse:
            verse["verse_number"] = _display(verse)


def normalise_labels(verses: list[dict]) -> None:
    """Add verse_start / verse_end / verse_part / is_colophon, in place."""
    _read_labels(verses)
    _mark_and_repair(verses)
    number_parts(verses)


_FRACTION_RE = re.compile(r"[½¼¾]")


def number_parts(verses: list[dict]) -> None:
    """Pass 4: make consecutive pieces of one verse count up by one, in page order."""
    def single(verse):
        label = verse.get("source_label") or verse.get("verse_number") or ""
        return (not verse.get("is_colophon") and verse.get("verse_start") is not None
                and verse["verse_start"] == verse["verse_end"] and not _FRACTION_RE.search(label))

    runs, run = [], []
    for verse in verses:
        if run and single(verse) and verse["verse_start"] == run[-1]["verse_start"]:
            run.append(verse)
            continue
        runs.append(run)
        run = [verse] if single(verse) else []
    runs.append(run)

    for run in runs:
        if len(run) < 2:
            continue
        # Keep the website's numbering where it counts up; the first piece
        # takes one less than the second when it is bare or out of line
        # ("9", "9-2"; "18-11", "18-2"), every later piece one more than the last.
        second = run[1]["verse_part"]
        first = run[0]["verse_part"]
        if first is None or (second is not None and first >= second):
            first = second - 1 if second and second > 1 else 1
        expected = [first]
        for verse in run[1:]:
            given = verse["verse_part"]
            expected.append(given if given is not None and given == expected[-1] + 1 else expected[-1] + 1)
        for part, verse in zip(expected, run):
            if verse["verse_part"] == part:
                continue
            verse.setdefault("source_label", verse.get("verse_number"))
            verse["part_note"] = (
                f"piece {part} of verse {verse['verse_start']}, printed "
                + (f"as part {verse['verse_part']}" if verse["verse_part"] else "without a part number")
                + " on the website"
            )
            verse["verse_part"] = part
            verse["verse_number"] = f"{verse['verse_start']}-{part}"


def _continues_parts(parsed: dict, label: str, previous: dict | None) -> bool:
    """Is "3-3" after "3-2" verse 3 part 3 (not the range 3..3), "3-4" part 4?"""
    numbers = _numbers(label)
    return (
        previous is not None and len(numbers) == 2 and parsed["verse_part"] is None
        and previous.get("verse_part") is not None
        and previous["verse_start"] == previous["verse_end"] == numbers[0]
        and numbers[1] == previous["verse_part"] + 1
    )


def _read_labels(verses: list[dict]) -> None:
    labels = [v.get("verse_number") or "" for v in verses]
    previous_end = 0
    for index, verse in enumerate(verses):
        prev_numbers = _numbers(labels[index - 1]) if index else []
        next_numbers = _numbers(labels[index + 1]) if index + 1 < len(labels) else []
        parsed = _parse_label(
            labels[index],
            previous_end,
            prev_numbers[0] if prev_numbers else None,
            next_numbers[0] if next_numbers else None,
        )
        if _continues_parts(parsed, labels[index], verses[index - 1] if index else None):
            first, part = _numbers(labels[index])
            parsed = {"verse_start": first, "verse_end": first, "verse_part": part, "note": None}
        verse["verse_start"] = parsed["verse_start"]
        verse["verse_end"] = parsed["verse_end"]
        verse["verse_part"] = parsed["verse_part"]
        if parsed["note"]:
            _note(verse, parsed["note"])
        if verse["verse_end"]:
            previous_end = max(previous_end, verse["verse_end"])


def _mark_and_repair(verses: list[dict]) -> None:
    # Pass 2
    for verse in verses:
        verse["is_colophon"] = _is_colophon(verse.get("text"))

    # Pass 3
    sequence = [v for v in verses if not v["is_colophon"] and v["verse_start"] is not None]
    _repair_outliers(sequence)

    for i, verse in enumerate(sequence):
        out_of_order = i > 0 and _key(verse) < _key(sequence[i - 1])
        verse["verse_uncertain"] = out_of_order
        if out_of_order and "label_note" not in verse:
            _note(verse, "number goes backwards on the website and could not be repaired from this source")

    for verse in verses:
        verse.setdefault("verse_uncertain", False)
        if "label_note" in verse:
            verse["verse_number"] = _display(verse)

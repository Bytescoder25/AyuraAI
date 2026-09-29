"""Phase 2, step 1 — normalise text before merging.

Phase 1 already removed HTML, entities and footnote markers, collapsed
whitespace and NFC-normalised everything (scrapers/charaka_scraper/textutils.py).
What is left is small and specific to the merged output:

* Sanskrit verse markers are mixed: carakasamhitaonline.com prints ASCII bars
  ("||६||", "|") in most chapters and the Devanagari danda ("॥६॥", "।") in a
  few; NIIMH uses the danda. Everything becomes the danda, in the Devanagari
  and in its transliteration alike.
* Some Sanskrit has no usable transliteration: none on the site, only the
  site's plain-ASCII copy (dropped by the spider), one missing a verse, or one
  with a Devanagari letter typed into it ("āmँll"); NIIMH verses have none.
  It is generated from the Devanagari in ISO 15919, the scheme the site's own
  transliteration follows ("vyākhyāsyāmaḥ", "ātrēyaḥ", "saṁ").

These are pure functions; merge.py applies them.
"""

import re
import unicodedata

from indic_transliteration import sanscript

_WS_RE = re.compile(r"[ \t]+")
_DEVANAGARI_LETTER_RE = re.compile(r"[ऀ-ॣॱ-ॿ]")
_LATIN_LETTER_RE = re.compile(r"[A-Za-z]")


def _tidy(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")
    lines = (_WS_RE.sub(" ", line).strip() for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def normalise_markers(text: str) -> str:
    """'||६||' -> '॥६॥', a lone '|' -> '।'."""
    return (text or "").replace("||", "॥").replace("|", "।")


def clean_sanskrit(text: str) -> str:
    return _tidy(normalise_markers(text))


def clean_transliteration(text: str) -> str:
    return _tidy(normalise_markers(text))


# Typos on the source pages themselves, each one seen and checked by hand. Kept
# here rather than edited into data/raw/, so a re-scrape cannot undo the fix and
# the correction stays visible. A stray "<" would also break naive HTML rendering.
SOURCE_TYPOS = {
    "for <he embryo": "for the embryo",  # wisdomlib, Sharirasthana 8.23
}


def clean_english(text: str) -> str:
    text = _tidy(text)
    for wrong, right in SOURCE_TYPOS.items():
        text = text.replace(wrong, right)
    return text


def transliterate(devanagari: str) -> str:
    """ISO 15919 transliteration of cleaned Devanagari (markers kept, digits Latin)."""
    return _tidy(sanscript.transliterate(devanagari, sanscript.DEVANAGARI, sanscript.ISO))


_VERSE_NUMBER_RE = re.compile(r"॥\s*[0-9०-९]+")


def transliteration_matches(sanskrit: str, transliteration: str) -> bool:
    """The site's transliteration is usable: present, free of Devanagari, and
    carrying the same verse numbers as the Sanskrit (none missing)."""
    return bool(transliteration) and not _DEVANAGARI_LETTER_RE.search(transliteration) and (
        len(_VERSE_NUMBER_RE.findall(sanskrit)) == len(_VERSE_NUMBER_RE.findall(transliteration)))


def is_devanagari(text: str) -> bool:
    """Mostly Devanagari letters: a Sanskrit line, not English that slipped in."""
    devanagari = len(_DEVANAGARI_LETTER_RE.findall(text or ""))
    return devanagari > 0 and devanagari > len(_LATIN_LETTER_RE.findall(text))


def word_count(text: str) -> int:
    return len((text or "").split())

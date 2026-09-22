"""Text cleaning shared by the spiders and pipelines."""

import html
import re
import unicodedata

_TAG_RE = re.compile(r"<[^>]+>")
# Reference markers: "[1]" on wisdomlib, "[[1]]" on the wiki (a bracketed link).
_FOOTNOTE_RE = re.compile(r"\[\s*\[?\s*\d+\s*\]?\s*\]")
_EMPTY_BRACKETS_RE = re.compile(r"\[\s*\]")
_WS_RE = re.compile(r"[ \t ]+")
_BLANKLINES_RE = re.compile(r"\n{3,}")
# Removing a reference marker leaves "Bharadwaja , a great scholar".
_SPACE_BEFORE_PUNCT_RE = re.compile(r"\s+([,.;:!?)\]])")
_DEVANAGARI_RE = re.compile(r"[ऀ-ॿ]")
# Invisible formatting characters left by the sites (left-to-right mark, zero-width
# space, byte-order mark). Zero-width joiner/non-joiner are kept: Devanagari uses them.
_INVISIBLE_RE = re.compile("[\u200b\u200e\u200f\u2060\ufeff]")

_SMART_QUOTES = {
    "‘": "'", "’": "'", "“": '"', "”": '"',
    "–": "-", "—": "-", "…": "...",
}


def strip_tags(fragment: str) -> str:
    return _TAG_RE.sub("", fragment or "")


def clean_text(raw: str, *, drop_footnote_markers: bool = True) -> str:
    """Normalise a scraped text fragment (HTML entities, whitespace, Unicode)."""
    if not raw:
        return ""
    text = html.unescape(raw)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if drop_footnote_markers:
        text = _FOOTNOTE_RE.sub("", text)
        text = _EMPTY_BRACKETS_RE.sub("", text)
    for bad, good in _SMART_QUOTES.items():
        text = text.replace(bad, good)
    text = unicodedata.normalize("NFC", text)
    text = _INVISIBLE_RE.sub("", text)
    text = _WS_RE.sub(" ", text)
    text = _SPACE_BEFORE_PUNCT_RE.sub(r"\1", text)
    text = _BLANKLINES_RE.sub("\n\n", text)
    return "\n".join(line.strip() for line in text.split("\n")).strip()


def has_devanagari(text: str) -> bool:
    return bool(_DEVANAGARI_RE.search(text or ""))


def word_count(text: str) -> int:
    return len((text or "").split())

"""Join a chapter that WisdomLib publishes over several pages into one record.

Six chapters are split, in two different ways:

* **Quarters** (Chikitsasthana 1 and 2): each page is a *pada* with its own
  numbering starting again at 1. The pages are joined in order and every verse
  records its ``pada`` (1-4), so "quarter 2, verse 15" stays unambiguous.
* **One numbering over several pages** (Sutrasthana 27 and 30, Kalpasthana 1
  and 12): the pages are joined by verse number. The order does not follow the
  pages — Kalpasthana 1 prints verses 1-2 on its second page, ahead of 13-30,
  while 3-12 sit on the first.

The two are told apart by whether the pages share verse numbers.
"""

from charaka_scraper.verse_numbers import number_parts

# Pages sharing more than this fraction of their verses restart their numbering.
_QUARTER_OVERLAP = 0.2


def _covered(page: dict) -> set[int]:
    verses = set()
    for verse in page["content"]:
        if not verse.get("is_colophon") and isinstance(verse.get("verse_start"), int):
            verses.update(range(verse["verse_start"], verse["verse_end"] + 1))
    return verses


def is_quarters(pages: list[dict]) -> bool:
    covered = [_covered(p) for p in pages]
    for i in range(len(covered)):
        for j in range(i + 1, len(covered)):
            smaller = min(len(covered[i]), len(covered[j])) or 1
            if len(covered[i] & covered[j]) / smaller > _QUARTER_OVERLAP:
                return True
    return False


def merge_pages(pages: list[dict]) -> dict:
    """Return one chapter record built from its pages (already sorted a, b, c...)."""
    if len(pages) == 1:
        chapter = dict(pages[0])
        chapter.pop("chapter_part", None)
        chapter["pages"] = [_page_summary(pages[0])]
        return chapter

    quarters = is_quarters(pages)
    content = []
    for number, page in enumerate(pages, start=1):
        for verse in page["content"]:
            verse = dict(verse)
            verse["page"] = page["chapter_part"] or "-"
            if quarters:
                verse["pada"] = number
            content.append(verse)

    if not quarters:
        # Sort by verse number; closing lines ("Thus ends ...") go last, in page order.
        body = [v for v in content if not v.get("is_colophon")]
        closing = [v for v in content if v.get("is_colophon")]
        body.sort(key=lambda v: v["verse_start"])  # stable: equal numbers keep page order
        content = body + closing
    # A verse printed in pieces can run across a page break: number its pieces
    # again over the joined chapter.
    number_parts(content)

    # The chapter's title is the page that opens it: the one with verse 1 when the
    # numbering is shared, the first quarter otherwise.
    opening = pages[0] if quarters else min(
        pages, key=lambda p: min(_covered(p) or {10**6})
    )
    base = next((p for p in pages if not p["chapter_part"]), opening)

    chapter = {
        key: value for key, value in base.items()
        if key not in ("chapter_part", "content", "url", "scraped_at", "total_verses", "word_count")
    }
    chapter["chapter_title"] = base["chapter_title"]
    chapter["url"] = base["url"]
    chapter["scraped_at"] = max(p["scraped_at"] for p in pages)
    chapter["split"] = "quarters" if quarters else "pages"
    chapter["pages"] = [_page_summary(p) for p in pages]
    chapter["content"] = content
    chapter["total_verses"] = len(content)
    chapter["word_count"] = sum(p["word_count"] for p in pages)
    return chapter


def _page_summary(page: dict) -> dict:
    return {
        "page": page.get("chapter_part") or "-",
        "title": page["chapter_title"],
        "url": page["url"],
        "verses": len(page["content"]),
    }

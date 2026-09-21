"""Joining WisdomLib chapters published over several pages."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scrapers"))

from charaka_scraper.merge_parts import merge_pages  # noqa: E402


def page(part, *verses, title="t"):
    content = [
        {"verse_number": str(n), "verse_start": n, "verse_end": n, "text": f"v{n}",
         "is_colophon": colophon}
        for n, colophon in verses
    ]
    return {"source": "wisdomlib", "sthana": "Kalpasthana", "sthana_number": 7,
            "chapter_number": 1, "chapter_part": part, "chapter_title": title,
            "url": f"u{part}", "scraped_at": "2026-09-21", "content": content,
            "total_verses": len(content), "word_count": len(content)}


def numbers(chapter):
    return [v["verse_start"] for v in chapter["content"]]


def test_shared_numbering_is_sorted_across_pages():
    # Kalpasthana 1: page a holds 3-12, page b holds 1-2 then 13-30.
    chapter = merge_pages([
        page("a", (3, False), (4, False), title="Introduction"),
        page("b", (1, False), (2, False), (13, False), (1, True), title="Madana kalpa"),
    ])
    assert numbers(chapter) == [1, 2, 3, 4, 13, 1]  # colophon last
    assert chapter["split"] == "pages"
    assert chapter["chapter_title"] == "Madana kalpa"  # the page that holds verse 1
    assert [v["page"] for v in chapter["content"][:3]] == ["b", "b", "a"]


def test_quarters_keep_page_order_and_record_the_quarter():
    # Chikitsasthana 1: every quarter restarts at verse 1.
    chapter = merge_pages([
        page("a", (1, False), (2, False), (3, False)),
        page("b", (1, False), (2, False)),
    ])
    assert chapter["split"] == "quarters"
    assert numbers(chapter) == [1, 2, 3, 1, 2]
    assert [v["pada"] for v in chapter["content"]] == [1, 1, 1, 2, 2]


def test_nothing_is_lost_in_a_merge():
    pages = [page("a", *[(n, False) for n in range(3, 13)]),
             page("b", *[(n, False) for n in (1, 2, *range(13, 31))])]
    chapter = merge_pages(pages)
    assert len(chapter["content"]) == sum(len(p["content"]) for p in pages)
    assert "chapter_part" not in chapter
    assert [p["page"] for p in chapter["pages"]] == ["a", "b"]

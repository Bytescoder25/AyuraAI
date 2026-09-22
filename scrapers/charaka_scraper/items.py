"""Scraped items — one item per chapter, matching the Phase 1 output formats."""

import scrapy


class WisdomLibChapterItem(scrapy.Item):
    """English translation of one chapter from wisdomlib.org."""

    source = scrapy.Field()
    sthana = scrapy.Field()
    sthana_number = scrapy.Field()
    chapter_number = scrapy.Field()
    chapter_part = scrapy.Field()  # "" or "a"/"b"/... for split chapters (27a, 30b)
    chapter_title = scrapy.Field()
    url = scrapy.Field()
    scraped_at = scrapy.Field()
    content = scrapy.Field()  # [{verse_number, text, section}]
    total_verses = scrapy.Field()
    word_count = scrapy.Field()


class CarakaOnlineChapterItem(scrapy.Item):
    """Sanskrit + transliteration + English of one chapter from carakasamhitaonline.com."""

    source = scrapy.Field()
    sthana = scrapy.Field()
    sthana_number = scrapy.Field()
    chapter_number = scrapy.Field()
    chapter_part = scrapy.Field()
    chapter_title_sanskrit = scrapy.Field()
    chapter_title_english = scrapy.Field()
    wiki_page = scrapy.Field()
    url = scrapy.Field()
    scraped_at = scrapy.Field()
    shlokas = scrapy.Field()  # [{shloka_number, sanskrit, transliteration, english, section}]
    total_shlokas = scrapy.Field()
    word_count = scrapy.Field()
    # The page's commentary sections (see commentary.py); saved to their own
    # folder, data/raw/carakaonline_commentary/, not into the verse file.
    commentary = scrapy.Field()

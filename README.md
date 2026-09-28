# AyuraAI

A Charaka Samhita RAG agent — answers questions about Ayurveda grounded in the
text itself, with citations down to Sthana, chapter and verse.

See [project-plan.md](project-plan.md) for the full ten-phase plan and
[decisions.md](decisions.md) for the locked-in stack.

## Status

| Phase | Scope | State |
|-------|-------------------------------|-------------|
| 1 | Data collection (scraping) | complete |
| 2 | Processing & chunking | complete: merge, chunking, tags |
| 3 | Embedding & database | not started |
| 4 | RAG backend (FastAPI) | not started |
| 5 | Multilingual support | not started |
| 6 | Auth & user features | not started |
| 7 | Frontend (Next.js) | not started |
| 8 | Testing & QA | not started |
| 9 | Deployment | not started |

## Phase 1 — Scraping

Two sources, one Scrapy project:

| Spider | Source | Yields |
|-----------------|-------------------------------|---------------------------------------|
| `wisdomlib` | wisdomlib.org (static HTML) | English translation, all 120 chapters |
| `carakaonline` | carakasamhitaonline.com (MediaWiki API) | Devanagari + IAST + English |

### Setup

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r scrapers/requirements.txt
```

### Run

```bash
cd scrapers
../.venv/bin/scrapy crawl wisdomlib      # ~150 pages, 3s delay, ~10 min
../.venv/bin/scrapy crawl carakaonline   # 120 chapters via api.php (verses + commentary)

../.venv/bin/python resolve_uncertain_verses.py # settle doubtful English verse numbers
../.venv/bin/python split_unnumbered_paragraphs.py # number paragraphs WisdomLib printed without one
../.venv/bin/python fill_from_niimh.py          # Sanskrit gaps + guessed numbers from NIIMH
../.venv/bin/python manual_review.py build      # list what needs a human -> data/manual_review/
../.venv/bin/python manual_review.py apply      # copy your answers into data/raw/
../.venv/bin/python verify_scrape.py            # Phase 1 checklist -> data/reports/
../.venv/bin/python verify_sanskrit_niimh.py   # Sanskrit cross-check (section 3.3)
```

`verify_scrape.py` runs the plan's section 3.5 checklist over `data/raw/` and
exits non-zero if anything fails.

`verify_sanskrit_niimh.py` samples shlokas and compares them against
[NIIMH e-Caraka](https://niimh.nic.in/ebooks/ecaraka/), an independent edition
published by the National Institute of Indian Medical Heritage, so a typo in our
only Sanskrit source cannot pass unnoticed. NIIMH serves its text as ITRANS in
hidden elements (in a dialect of its own) and renders the Devanagari in the
browser, so the script transliterates server-side instead. It reports coverage
per shloka and flags anything under 98% — **it does not decide who is correct**.
Sanskrit recensions legitimately differ, so a flagged line needs a human to say
whether it is a scraping bug or a variant reading.

Both crawls obey `robots.txt`, send a descriptive User-Agent and rate-limit to
one request every three seconds. Output lands in `data/raw/<source>/`, one JSON
file per chapter (`sutrasthana_ch01.json`), 120 per source.

WisdomLib publishes six chapters over several pages; the crawl joins them
(`charaka_scraper/merge_parts.py`). Where the pages share one numbering
(Sutrasthana 27 and 30, Kalpasthana 1 and 12) verses are ordered by number —
Kalpasthana 1 prints verses 1-2 on its second page. Where each page is a
quarter with its own numbering (Chikitsasthana 1 and 2) the pages stay in order
and every verse records its `pada`. Every verse keeps the `page` it came from.

CarakaSamhitaOnline pairs each Sanskrit block with the English that follows it,
by position rather than verse number (see the docstring of
`carakaonline_spider.py` for the page layouts this handles).

While developing a parser, crawl once with `-s HTTPCACHE_ENABLED=1`, then
rebuild from the cache without touching the site:

```bash
../.venv/bin/scrapy crawl carakaonline -s HTTPCACHE_ENABLED=1 \
    -s HTTPCACHE_IGNORE_MISSING=1 -s DOWNLOAD_DELAY=0 -s AUTOTHROTTLE_ENABLED=0
```

## Phase 2 — Processing

See [phase-2-plan.md](phase-2-plan.md).

```bash
.venv/bin/python processing/merge.py   # 120 merged chapters -> data/processed/merged/
.venv/bin/python processing/chunk.py   # verse + commentary chunks, linked -> data/processed/chunks/
.venv/bin/python processing/vocab.py       # Ayurveda vocabulary from the text -> processing/vocab.json
.venv/bin/python processing/tag_topics.py --llm   # mentions (free) + main topics (GPT-4o-mini, ~$0.22)
```

Tests: `.venv/bin/python -m pytest tests`.

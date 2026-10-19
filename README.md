# AyuraAI

A Charaka Samhita RAG agent — answers questions about Ayurveda grounded in the
text itself, with citations down to Sthana, chapter and verse.

**Start here if you are new (human or LLM).** The documents below describe what
exists today; the code is the detail, these are the map.

| Read this | For |
|---|---|
| [data-overview.md](data-overview.md) | **Start here for numbers.** The live database and its measured behaviour, regenerated 2026-10-16, with measured and unmeasured kept apart |
| [data-level.md](data-level.md) | **How faithful the source material is** — the Phase 1–2 record: 99.7% doubled translations, 100% text conserved letter by letter, 0 of 1,522 chunk boundaries cutting a thought |
| [data-scrape.md](data-scrape.md) | **Phase 1 data**: the three sources, every field of `data/raw/`, every website problem and how it was handled, the checks and the numbers |
| [processed-data.md](processed-data.md) | **Phase 2 data**: `data/processed/` — merged chapters, the 3,137 chunks, the verse ↔ commentary links, the tags, the checks, what is still open |
| [phase-2-plan.md](phase-2-plan.md) | Phase 2 plan, decisions and status, including the pending tasks |
| [phase-3-plan.md](phase-3-plan.md) | **Phase 3**: what is in Postgres, the embedding, the schema, and the four tables that record what happens after launch |
| [phase-4-feedback-plan.md](phase-4-feedback-plan.md) | **Phase 4**: what search must do (measured), the seven causes of a wrong answer, and how a complaint becomes a fix |
| [commentary-plan.md](commentary-plan.md) | How the commentary is collected, and how Chakrapani will be added later as a separate voice |
| [phase-7-ui-plan.md](phase-7-ui-plan.md) | **Phase 7**: the UI plan and the twelve-point checklist it was built against |
| [project-plan.md](project-plan.md) | The original ten-phase plan, kept as written. Phases 1–4 and 6–8 are done, 5 and 10 deferred, 9 is [deploy.md](deploy.md) |
| [decisions.md](decisions.md) | The locked-in stack: OpenAI embeddings, pgvector, FastAPI, Next.js, Hetzner |
| [next-phase2.md](next-phase2.md) | **Everything still outstanding**, gathered from every other document into one list |
| [deploy.md](deploy.md) | **How to deploy it**: one Linux host, systemd, nginx, no containers — with the checks to run before telling anyone |
| [processing/vocab_candidates.md](processing/vocab_candidates.md) | The 184 reviewed vocabulary terms — the decision taken on each, kept so a rebuild reproduces it |

## What exists today, in one table

| | |
|---|---|
| Text | all **120 chapters**, 8 sthanas, **9,542 verses**, every one with English **and** Sanskrit |
| Sources | wisdomlib.org (English), carakasamhitaonline.com (Sanskrit + IAST + English + modern commentary), NIIMH e-Caraka (verification, and 2 verses of Sanskrit) |
| Ready for search | **3,137 chunks** (1,648 verse, 1,488 commentary, 1 note), all embedded, with citations, 537 exact commentary → verse links, and tags measured **96.9% accurate**; plus **220 closing lines** stored but not embedded |
| Verified | every letter of every source page is accounted for; 30 of 30 Sanskrit samples match the independent NIIMH edition; **351 tests and 75 verifier checks pass** |
| Measured | retrieval answers **29% fully, 62% partly**; answers **100% cite a real passage**, **0% invent a dose** and **0% invent a citation**; self-harm and means-to-harm questions are refused before anything is retrieved |
| The prompt | versioned — `PROMPT_VERSION=v1` reverts without a code change, and **10 non-negotiable rules are enforced at import** in every version, so no experiment can cost the two numbers above |
| Not verified | **whether the Ayurveda is correct — 0% expert-checked.** Everything above is honesty, not correctness |
| Not done yet | Phase 9, deployment — the guide is [deploy.md](deploy.md) |

## Status

| Phase | Scope | State |
|-------|-------------------------------|-------------|
| 1 | Data collection (scraping) | complete |
| 2 | Processing & chunking | complete: merge, chunking, tags |
| 3 | Embedding & database | complete: 3,137 vectors in Postgres, 23 checks pass |
| 4 | RAG backend (FastAPI) | **complete**: versioned `/api/v1`, streaming, rate limiting, answers logged, answers cached, **prompts versioned** |
| 5 | Multilingual support | deferred — see [next-phase2.md](next-phase2.md) |
| 6 | Auth & user features | **complete**: accounts, history, favourites |
| 7 | Frontend (Next.js) | **complete**: 11 of 12 checklist items (language selector needs Phase 5) |
| 8 | Testing & QA | **complete**: 351 backend, 22 component, 72 end-to-end, load + accessibility |
| 9 | Deployment | **not started** — [deploy.md](deploy.md) is the guide; the API refuses to start on unsafe production settings |
| 10 | Later | deferred by decision |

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

Plan and decisions: [phase-2-plan.md](phase-2-plan.md). What it produced:
[processed-data.md](processed-data.md).

```bash
.venv/bin/python processing/merge.py       # 120 merged chapters -> data/processed/merged/
.venv/bin/python processing/chunk.py       # verse + commentary chunks, linked -> data/processed/chunks/
.venv/bin/python processing/vocab.py       # Ayurveda vocabulary from the text -> processing/vocab.json
.venv/bin/python processing/tag_topics.py --llm   # mentions (free) + main topics (GPT-4o-mini)
.venv/bin/python processing/check_meanings.py     # every meaning vs the book's own glosses (free)
.venv/bin/python processing/link_commentary.py --measure   # score commentary -> verse linking
.venv/bin/python processing/link_commentary.py --apply     # write the links it earns
.venv/bin/python processing/measure_tags.py --sample 100   # how accurate the tags are
.venv/bin/python processing/verify_processed.py   # independent recheck: data, chunk and tag level
```

Run them in that order; each reads what the one before wrote. `chunk.py` keeps
the tags of unchanged chunks, and `tag_topics.py` caches every answer, so
re-running costs nothing unless the text or the vocabulary changed.
`--llm` needs `OPENAI_API_KEY` in `.env` (git-ignored).
`check_meanings.py` is the guard against the worst kind of tagging bug: a meaning
is matched against the English text, so a wrong one mislabels hundreds of chunks
(*agnimandya* glossed "power" tagged 316). It compares all of them with the
glosses the sources print themselves.

`link_commentary.py` asks the model, one pair at a time, whether a piece of
commentary explains a verse — but it scores itself against the 537 links the
commentary states outright before it is allowed to write anything.

`measure_tags.py` judges a random sample of tags in a second pass, so tag quality
is a measured number rather than an impression.

`verify_processed.py` re-derives everything from the raw pages instead of
trusting the pipeline's own checks, and reports per level — **data** (letters and
Devanagari conserved per chapter and per source, verse order, no gaps,
transliteration, no markup), **chunk** (coverage, conservation, citations, links)
and **tag** (mentions exact both ways, no ambiguous vocabulary form, tags answered
for the current version of the chunk). Run it after any change here.

## Phase 3 — Embedding and the database

Plan: [phase-3-plan.md](phase-3-plan.md). Needs `DATABASE_URL` in `.env` and a
Postgres with **pgvector** (built against 18.6 / pgvector 0.8.6).

```bash
.venv/bin/python embedding/embed.py             # 3,137 vectors, text-embedding-3-large (~$0.22, resumable)
.venv/bin/python embedding/ingest.py --schema   # create the tables (safe to repeat)
.venv/bin/python embedding/ingest.py            # load everything, idempotent
.venv/bin/python embedding/verify_db.py         # 23 checks: the database vs the files
.venv/bin/python embedding/retest_questions.py  # the 500 questions through real search
```

`embed.py` keys each vector to a hash of the text it was made from, so after a
Phase 2 fix only the chunks whose text changed are paid for again. It saves after
every batch: a rate limit must not cost the whole $0.22 twice.

`ingest.py` writes by primary key, so running it twice leaves the same database.
It also seeds **20,842 synonyms** from the vocabulary and aliases, which is what
lets a search for "licorice" reach *yashtimadhu*.

`verify_db.py` reads the database back and compares it with `data/processed/`:
counts, text letter for letter, embeddings present and 3,072-dimensional, links
resolving at both ends, and both indexes answering a query.

`retest_questions.py` runs the 500 questions through hybrid search (vector +
full text, query expanded through `synonyms`) and writes each verdict back to
`golden_questions` — the regression test for every later change.

## Phase 4 — The API

Plan and the measured requirements: [phase-4-feedback-plan.md](phase-4-feedback-plan.md).

```bash
.venv/bin/uvicorn backend.main:app --reload      # http://localhost:8000/docs
```

| Endpoint | What it does |
|---|---|
| `POST /api/v1/chat` | answers from the text, citing every claim, and logs the answer |
| `GET /api/v1/search` | the passages themselves, no model involved |
| `GET /api/v1/verse/{sthana}/{chapter}/{verse}` | one verse with the commentary linked to it |
| `GET /api/v1/browse…` | the book by sthana and chapter |
| `POST /api/v1/feedback` | report an answer; it points at the logged row |
| `/api/v1/auth/*`, `/api/v1/account/*` | sign in, history, favourites |
| `GET /health` | database reachable, corpus embedded, **and the models agree** |
| `GET /stats` | what is in the corpus, answers given, complaints |

`/health` and `/stats` sit at the root because they describe the service rather
than the text, where a load balancer expects them. The old unversioned paths
(`/ask`, `/search`, …) still answer with a 308 redirect, so nothing that already
calls them breaks. `/docs` is open locally and **404 elsewhere**.

**Retrieval does two things, each because the 500-question test showed the other
fails at it:** hybrid search (vector blended with full text), and a **term
filter** when the question names something the book has a word for. Gluing
synonyms onto the embedded query was measured and changed nothing (31% to 30%) —
so a matched term *filters* instead (`mentions_flat`).

An earlier version of this file described a third route, a tag lookup for "what
is X used for". **It was never built**, and saying otherwise was worse than the
gap; see [next-phase2.md](next-phase2.md) §6n.

**Answer quality is measured, not assumed** (`backend/measure_answers.py`, 100
questions): **100%** cite a real passage, **0%** invent a dose or duration, **0%**
write a verse number they were not given. Citations the model alters are repaired
in code — asking it to be exact did not work, enforcing it did.

**Misspelt questions still work**: a word that matches no term exactly is matched
by trigram similarity, so "diabetis", "hairfall" and "chawanprash" reach
*madhumeha*, *khalitya* and *chyavanaprasha*. The floor is set where "fevar" is
refused rather than read as "fear".

**What an answer adds is checked** (`backend/check_claims.py`): any term it names
that the passages never used is flagged mechanically, then sorted into *in the text
under another spelling* (add a synonym, free) or *not in the text at all* (record a
gap). Both happened on the first run — *chyawanprash* was the former, *shirodhara*
the latter.

**Every answer is logged** to `answers_log` with the passages it was given. That
is what makes a complaint checkable rather than a matter of opinion.

**Not built on LangChain**, deliberately: the retrieval is custom SQL that its
PGVector wrapper does not express, and generation is one call with a strict
prompt. A chain would have added a dependency without doing any of the work.

## Phase 7 — The interface

Plan: [phase-7-ui-plan.md](phase-7-ui-plan.md). Next.js, TypeScript, Tailwind.

```bash
.venv/bin/uvicorn backend.main:app --port 8000     # the API first
cd frontend && npm run dev                          # http://localhost:3000
```

| Page | What it does |
|---|---|
| `/` | Ask, and watch the answer being written. Citations are links to the passage |
| `/explore` | The eight sthanas |
| `/explore/[sthana]` | Its chapters, by title |
| `/explore/[sthana]/[chapter]` | The chapter: Sanskrit, translation, second translation, transliteration, colophon |
| `/about` | What was checked, **and what was not** |
| `/auth/login`, `/auth/register` | accounts |
| `/history` | your conversations, expandable |
| `/favorites` | starred passages, with their Sanskrit |

**The passages are not a footnote.** 69% of answers are composed from several
passages that each only touch the question, so the interface shows them under
every answer rather than behind a menu. Every `[citation]` in an answer is a link
to the passage it names; a citation that names no retrieved passage is left
visible rather than hidden, because a fault a reader can see is better than one
they cannot.

**Feedback sits beside the answer** and carries its `answer_id`, which is what
makes a complaint reproducible against `answers_log`.

## Phase 6 — Accounts

No account is needed to read or ask. An account keeps your conversations and the
passages you star.

| Route | |
|---|---|
| `POST /api/v1/auth/register`, `/login`, `/logout` | the session is an **httpOnly cookie**, so a script on the page cannot read it |
| `GET /api/v1/auth/me` | returns `null` rather than 401 — being signed out is ordinary |
| `DELETE /api/v1/auth/me` | deletes everything of theirs, by cascade |
| `GET /api/v1/history`, `/history/{uuid}` | conversations, titled from the first question |
| `GET/POST/DELETE /api/v1/favorites` | starred passages and answers, with a note |

**Passwords** are hashed with scrypt from the standard library — salted, slow, no
dependency to fall behind on security fixes. Sign-in gives the **same answer**
whether the email is unknown or the password is wrong, and checks a password
either way so the timing does not differ. Sign-in is rate limited alongside the
costly routes, for a different reason: guessing.

**One reader cannot reach another's.** Every query is scoped by the signed-in
reader, never by a parameter the caller supplies, so a guessed conversation id is
simply not found — tested in both directions.

## Phase 8 — Testing and QA

```bash
.venv/bin/python -m pytest -q                # 351 tests
cd frontend && npm test                      # 22 component tests
cd frontend && npx playwright test           # 72 end-to-end, 4 browsers
.venv/bin/python backend/load_test.py        # how it holds up
```

| What | Covers |
|---|---|
| **Backend** (pytest) | the pipeline, the API, accounts, and the data itself |
| **Components** (Vitest) | citation links, shloka toggles, the hand-written SSE parser, forms |
| **End to end** (Playwright) | Chromium, Firefox, WebKit and a phone — reading, accounts, and **accessibility** (axe, WCAG 2 AA) |
| **Load** | reading stays under **27ms at p95**; a search is ~800ms, nearly all of it the embedding call |

The e2e suite needs the API running with `RATE_LIMIT_PER_MINUTE=300`: four browser
projects share one IP, which the limiter correctly treats as one caller.

**Three real faults these found**, none visible from the backend tests alone: a
`/health` route that deadlocked the whole service past the pool size, a saffron
that failed colour contrast (3.68 where AA asks 4.5), and a rate limiter that
locked signed-in readers out while browsing. All three are fixed and guarded.

## Where the data lives

```
data/raw/            Phase 1, source-faithful — see data-scrape.md
  wisdomlib/         120 files, English
  carakaonline/      120 files, Sanskrit + IAST + English
  carakaonline_commentary/  120 files, modern English commentary
  niimh/             2 files, Sanskrit filling gaps
  manual/            Sanskrit supplied by hand (empty today)
data/reports/        Phase 1 verification reports
data/manual_review/  manual_fixes.json — human decisions, re-applied after every crawl
data/processed/      Phase 2 — see processed-data.md
  merged/            120 chapters, sources joined verse by verse
  chunks/            all_chunks.json — 3,137 chunks for embedding
                     closing_lines.json — 220 colophons, stored only
  reports/           merge, chunk and tag reports
processing/          Phase 2 code and vocab.json
scrapers/            Phase 1 code
tests/               351 tests
```

## Tests

`.venv/bin/python -m pytest` — 351 tests covering every phase: verse-number
parsing, the page layouts of both sites, commentary extraction, merging,
chunking, links and tagging.

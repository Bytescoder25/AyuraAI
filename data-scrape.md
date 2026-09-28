# Data Scrape — Phase 1, complete reference

This document describes **everything Phase 1 produced and how**: the sources,
the output files and every field in them, the pipeline and run order, each
problem found in the source websites and how it was handled, the verification
checks, the final numbers, and what is still open.

It is written so that a developer or another LLM can pick up the data
**without reading the scraper code**. For what Phase 2 then made of it — the
merged chapters, the 3,136 chunks and their tags — see
[processed-data.md](processed-data.md).

- Project: AyuraAI, a RAG agent over the *Charaka Samhita* (see
  [project-plan.md](project-plan.md), [decisions.md](decisions.md))
- Phase 1 status: **complete and verified** (September 2026)
- Code: [scrapers/](scrapers/) · Tests: [tests/](tests/) · Data: [data/](data/)

---

## 1. Summary

| | |
|---|---|
| Chapters | **120 / 120** in each source, all 8 sthanas |
| Distinct verse numbers covered | **9,542** (chapter-, quarter- and verse-level) |
| Verses with English **and** Sanskrit | **9,542 (100%)** |
| Verses with English but no Sanskrit | **0** |
| Uncertain / guessed verse numbers left | **0** |
| English words | WisdomLib 375,096 · CarakaOnline 371,584 |
| Automated checks (`verify_scrape.py`) | **all pass** (exit 0) |
| Unit tests | **151 / 151 pass** (Phase 1 and Phase 2 so far) |
| Sanskrit spot-check vs NIIMH | **30 / 30 match** on a fresh sample (seed 2026), and 20 / 20 before |
| Data size | 13 MB (`data/raw/`) |

**Every verse number has text.** Chikitsasthana 26 verse 254, once thought
missing from all sources, is on CarakaOnline inside the block for 260-262
(§6.2 item 19).

A full audit of all data was run on 2026-09-22; its findings and what was done
about each are in §7a.

---

## 2. The Charaka Samhita structure (what is being scraped)

| # | Sthana (section) | Chapters | Notes |
|---|---|---|---|
| 1 | Sutrasthana | 30 | Ch 27 is very long (WisdomLib: 13 pages) |
| 2 | Nidanasthana | 8 | |
| 3 | Vimanasthana | 8 | |
| 4 | Sharirasthana | 8 | |
| 5 | Indriyasthana | 12 | |
| 6 | Chikitsasthana | 30 | Ch 1 and 2 are split into **4 quarters (pada)** each; each quarter restarts verse numbering at 1 |
| 7 | Kalpasthana | 12 | |
| 8 | Siddhisthana | 12 | |

A verse reference is therefore **(sthana, chapter, [pada], verse)**. `pada` is
only set in Chikitsasthana 1 and 2 (values 1–4). Everywhere else it is absent
or `null`.

Canonical names and counts live in
[scrapers/charaka_scraper/constants.py](scrapers/charaka_scraper/constants.py)
(`STHANAS`, `normalize_sthana`, `slug`). The file name for a chapter is
`slug(sthana, chapter)` → e.g. `sutrasthana_ch01.json`,
`chikitsasthana_ch26.json`.

---

## 3. Sources

| Source | Site | Role | How fetched | Output |
|---|---|---|---|---|
| **WisdomLib** | wisdomlib.org (`charaka-samhita-english`) | English translation (P.V. Sharma-style numbering), verse by verse | Scrapy spider `wisdomlib`, static HTML | `data/raw/wisdomlib/` (120 files) |
| **CarakaSamhitaOnline** | carakasamhitaonline.com (MediaWiki) | **Sanskrit (Devanagari)** + IAST transliteration + a second, more scholarly English translation | Scrapy spider `carakaonline`, MediaWiki API (`api.php?action=parse&prop=text&redirects=1`) | `data/raw/carakaonline/` (120 files) |
| **NIIMH e-Caraka** | niimh.nic.in/ebooks/ecaraka (Govt. of India, National Institute of Indian Medical Heritage) | Independent edition. Used to (a) **verify** our Sanskrit, (b) **fill** Sanskrit that CarakaOnline lacks, (c) **settle** verse numbers | Plain HTTP POSTs from `fill_from_niimh.py` / `verify_sanskrit_niimh.py`, cached | `data/raw/niimh/` (2 files, 2 verses) |
| Internet Archive PDF | — | Backup only | **Not used** (not needed) | — |

**Commentary:** CarakaOnline's modern English commentary (Introduction,
*Tattva Vimarsha*, *Vidhi Vimarsha*, research sections) **is collected**, into
`data/raw/carakaonline_commentary/` (§4.5). **Pending for later:** Chakrapani's
classical Sanskrit commentary (*Ayurveda Dipika*), §9. The two are kept apart
as separate voices ([commentary-plan.md](commentary-plan.md) §4a).

Crawling etiquette (both spiders, [settings.py](scrapers/charaka_scraper/settings.py)):
`ROBOTSTXT_OBEY = True`, 3 s delay, 1 concurrent request, AutoThrottle on,
User-Agent `CharakaSamhitaRAGBot/1.0 (+educational-project)`. NIIMH requests
are also 2–3 s apart and cached on disk.

---

## 4. Output files and every field

```
data/
├── raw/
│   ├── wisdomlib/<sthana>_chNN.json      120 files — English
│   ├── carakaonline/<sthana>_chNN.json   120 files — Sanskrit + IAST + English
│   ├── carakaonline_commentary/<sthana>_chNN.json  120 files — modern English commentary
│   └── niimh/<sthana>_chNN.json            2 files — Sanskrit filling gaps
├── reports/
│   ├── scraping_report.json              all checks, per source (verify_scrape.py)
│   ├── sanskrit_verification.json        NIIMH spot-check (verify_sanskrit_niimh.py)
│   ├── verse_resolution.json             uncertain WisdomLib numbers settled (resolve_uncertain_verses.py)
│   ├── unnumbered_paragraphs.json        WisdomLib paragraphs given their own verse (split_unnumbered_paragraphs.py)
│   └── niimh_fill.json                   what NIIMH filled / settled / skipped (fill_from_niimh.py)
└── manual_review/
    └── manual_fixes.json                 human decisions, re-applied after every crawl
```

All text is UTF-8, **NFC-normalised**, free of HTML tags and entities. Smart
quotes and dashes are changed to plain ASCII quotes and hyphens, footnote markers (`[1]`,
`[[1]]`) are removed, and whitespace is collapsed
([textutils.py](scrapers/charaka_scraper/textutils.py) `clean_text`).

### 4.1 Verse-number model (shared by all sources)

Every entry carries a structured number in addition to the website's label:

| Field | Type | Meaning |
|---|---|---|
| `verse_start` | int | First verse the entry covers |
| `verse_end` | int | Last verse (`== verse_start` for a single verse) |
| `verse_part` | int \| null | Part of a verse that the source splits into pieces: WisdomLib "3-1" = verse 3 part 1; CarakaOnline "[12.1]" = verse 12 part 1 |
| `pada` | int \| absent | Quarter 1–4, only in Chikitsasthana 1 and 2 |

Label forms that were parsed: `12`, `4-5`, `8-14½` (→ 8..14), `135-36`
(→ 135..136), `3-1` (part), `84-22` (part, when the neighbours are 84-21 / 84-23),
`[6-7]`, `(1-2)`, `||38||`, `[12.1]`, `[7[2]]` (verse 7 carrying footnote 2).

Rules to rely on:

- In a chapter (or in a quarter), non-colophon entries are **ordered by verse number**
  and never go backwards.
- Entries can overlap. CarakaOnline often has one passage for `3-4` and
  WisdomLib two entries, `3` and `4`. The two sources group verses differently,
  so **ranges must be matched by overlap, not by equality**.
- Several entries can share one number if each has a different `verse_part`.
  In WisdomLib the pieces of one verse always count up by one (`50-1`, `50-2`).
- WisdomLib counts in half-verses, so neighbouring labels can share a verse:
  `144-145½` then `145-146½` means the second entry starts halfway through
  verse 145. This is correct, not an ordering error.

### 4.2 WisdomLib file (`data/raw/wisdomlib/*.json`)

```json
{
  "source": "wisdomlib",
  "sthana": "Chikitsasthana", "sthana_number": 6, "chapter_number": 1,
  "chapter_title": "The Virtues of the Chebulic (abhaya) and Emblic Myrobalans (amalaki)",
  "url": "https://www.wisdomlib.org/.../doc1083024.html",
  "scraped_at": "2026-09-21T11:31:24+00:00",
  "split": "quarters",            // only on multi-page chapters: "quarters" | "pages"
  "pages": [ {"page": "a", "title": "...", "url": "...", "verses": 31}, ... ],
  "content": [ { ...entry... } ],
  "total_verses": 133, "word_count": 10842
}
```

Entry fields (`content[]`, 8,292 entries):

| Field | Always? | Meaning |
|---|---|---|
| `verse_number` | yes | Display label (the website's label, or the corrected one) |
| `text` | yes | English translation of the verse(s) |
| `verse_start`, `verse_end`, `verse_part` | yes | See §4.1 |
| `section` | mostly (7,545) | Nearest heading above the verse on the page |
| `is_colophon` | yes | Chapter or section closing line ("Thus, in the Section on …"). **Its number is the chapter number, not a verse.** Always placed last. |
| `verse_uncertain` | yes | `true` if the number is doubtful. **Currently 0 are true.** |
| `page`, `pada` | multi-page chapters | The page (`a`, `b`, …) it came from, and the quarter in quarter-split chapters |
| `source_label` + `label_note` | when corrected (85) | The website's original label and what was done to it |
| `number_source` | when set by a later step | `"manual"` (16): number set by a human decision in `manual_fixes.json`. `"carakaonline"` (13): an unnumbered paragraph numbered from CarakaOnline (§6.4) |
| `part_note` | 442 | This piece of a verse got its part number from its position: the website printed it bare or out of line (`50-1`, `50` → `50-1`, `50-2`). The website label is in `source_label` |
| `split_from` | 13 | The website label this paragraph was printed under before it got its own verse (§6.4) |
| `verse_confirmed` | rare (7) | Number confirmed by matching CarakaOnline's English |
| `is_heading` | rare | Not a verse (e.g. a heading printed like a verse). Skip it when counting verses. |

### 4.3 CarakaOnline file (`data/raw/carakaonline/*.json`)

```json
{
  "source": "carakasamhitaonline",
  "sthana": "Sutrasthana", "sthana_number": 1, "chapter_number": 1, "chapter_part": "",
  "chapter_title_sanskrit": "Deerghanjiviteeya Adhyaya",
  "chapter_title_english": "Longevity",
  "wiki_page": "Deerghanjiviteeya Adhyaya",
  "url": "https://www.carakasamhitaonline.com/index.php?title=Deerghanjiviteeya_Adhyaya",
  "scraped_at": "...", "shlokas": [ { ...entry... } ],
  "total_shlokas": 87, "word_count": 3553
}
```

Entry fields (`shlokas[]`, 5,111 entries):

| Field | Always? | Meaning |
|---|---|---|
| `shloka_number` | yes | Display label, e.g. `"1-2"`, `"12-3"` (verse 12 part 3) |
| `verse_start`, `verse_end`, `verse_part`, `pada` | yes / quarters | See §4.1 |
| `sanskrit` | 5,093 | Devanagari. One line per half-verse. Lines end in the site's verse markers: mostly ASCII `\|\|६\|\|` (4,663 entries) and some Devanagari `॥६॥` (287). Prose segments end `(२);`. **The markers are kept as printed.** Phase 2 standardises them. |
| `transliteration` | 5,002 | IAST (`athātō dīrghañjīvitīyam…`), same lines and markers as `sanskrit` |
| `english` | 5,082 | English translation. The trailing verse markers (`[6-7]`, etc.) have been removed. |
| `section` | 4,950 | Nearest heading above (e.g. "Synonyms of Bheshaja") |
| `is_colophon` | yes (80 true) | Closing line of a chapter/quarter/section (`इत्यग्निवेशकृते तन्त्रे…`, `इति सप्तमहाकुष्ठानि`, or "Thus ends … chapter" / "This ends the explanation of …"). Numbered with the chapter or section, not a verse. |
| `is_note` | yes (1 true) | An editor's note, not a verse |
| `is_heading` | rare (1) | Not a verse (a heading, by manual decision) |
| `verse_inferred` | yes (0 true now) | Number was guessed from neighbours. All guesses were later settled by NIIMH or by hand. |
| `range_note` + `english_marked` | 190 | The range was corrected: to the verse numbers printed in the Sanskrit, or to start after the verse printed just ahead of it (§6.2). `english_marked` keeps the range the English bracket gave. |
| `untranslated_on_site` + `english_note` | 1 | Verses the site prints in brackets with no translation of their own (Chikitsasthana 26, 27-28). WisdomLib translates them. |
| `number_source` | 13 | `"niimh"` (10): number taken from NIIMH, which has the same Sanskrit. `"manual"` (3): a human decision. |
| `source_label`, `label_note` | rare | Original label and the correction note |

### 4.4 NIIMH file (`data/raw/niimh/*.json`)

Only for chapters where CarakaOnline was missing Sanskrit for verses that
WisdomLib translates.

```json
{
  "source": "niimh", "sthana": "Chikitsasthana", "sthana_number": 6, "chapter_number": 3,
  "url": "https://niimh.nic.in/ebooks/ecaraka/?mod=read",
  "verses": [
    {"verse": 90, "sanskrit": "सन्निपातज्वरस्योर्ध्वं … ॥९०॥", "checked_against": [89, 103]}
  ]
}
```

`checked_against` lists the neighbouring verse numbers whose NIIMH Sanskrit was
compared with CarakaOnline's and found to match (§6.5). NIIMH files have no
transliteration and no English. The English for these verses is in WisdomLib.

Only **2 verses** need it now: Sutrasthana 27 v32 and Kalpasthana 2 v11.
Earlier NIIMH filled up to 61 verses. Most of them turned out to be on
CarakaOnline after all: under another section title (§6.2 item 18), or inside
a block labelled only with its last verses (§6.2 item 19).

### 4.5 CarakaOnline commentary file (`data/raw/carakaonline_commentary/*.json`)

The **modern scholars' commentary** from each chapter page. It is **not
Charaka's words**, and must always be presented as commentary. It is taken from
the same pages as the verses (`charaka_scraper/commentary.py`), and the verse
files are unchanged by it.

```json
{
  "source": "carakasamhitaonline", "kind": "commentary",
  "commentary_source": "carakaonline_modern",
  "sthana": "Sutrasthana", "sthana_number": 1, "chapter_number": 13,
  "chapter_title_sanskrit": "Snehadhyaya", "chapter_title_english": "...", "wiki_page": "...",
  "url": "...", "scraped_at": "...",
  "sections": [
    {"section": "vidhi_vimarsha",
     "heading": "Vidhi Vimarsha (Applied Inferences) › Sources of Sneha",
     "order": 5, "text": "...",
     "verse_refs": [{"start": 9, "end": 11}],
     "charaka_refs": [{"sthana": "Sutrasthana", "chapter": 13, "pada": null, "start": 9, "end": 11}],
     "word_count": 119}
  ],
  "total_sections": 18, "word_count": 4210
}
```

| Field | Meaning |
|---|---|
| `commentary_source` | Whose commentary: `carakaonline_modern`. Chakrapani will later be `chakrapani_ayurveda_dipika`, in its own files, never merged |
| `section` | `introduction`, `tattva_vimarsha` (key principles), `vidhi_vimarsha` (applied, clinical), `summary` or `research` |
| `heading` | Path of headings: the section, then the `<h3>`/`<h4>` sub-topic ("… › Dose of sneha") |
| `text` | Clean text. Lists are `- item` lines, tables `a \| b` rows. Short verse references such as `[9-13]` are **kept in the text** |
| `verse_refs` | Verses **of this chapter** it explains, from `[9-13]`, `[verse 9-11]` or a full citation of this chapter. Only verses the chapter has. A **single** number such as `[3]` counts only if its sentence resembles that verse (see below) |
| `verse_refs_dropped` | Single numbers not taken as verse links, with the reason. They are mostly bibliography numbers typed as text ("…cure rate was 41.3%. [1]"). The text keeps them as written |
| `charaka_refs` | **Every** full citation of the Charaka Samhita, often to other chapters: `Cha.Sa. Sutra Sthana 13/76`, `Cha.Su. 4/9`, `Chikitsa Sthana 2/1/44` (chapter 2, quarter 1). Some are the commentary's own mistakes (for example "Sutrasthana 33", which doesn't exist). Chunking links only the ones that resolve |

Numbers: **120 files, 1,697 sections, 370,950 words**. That is 123 introduction
pieces, 124 Tattva Vimarsha, 1,440 Vidhi Vimarsha sub-topics and 10 research
pieces. There are 724 verse links (67 single numbers dropped) and 794 Charaka
citations, of which 98.5% resolve.

**Alignment checked** (2026-09-22):
- **Same page:** every commentary file comes from the same page as its verse
  file (page name, URL and titles are equal for all 120).
- **Same chapter:** measured by the words specific to a chapter, 115 of 120
  commentaries match their own chapter's verses best. The other 5 match a
  sister chapter on the same topic (treatment ↔ diagnosis of prameha), or use
  modern medical wording (Indriyasthana 10 on signs of death).
- **Same verses:** for each link, the named verse is among the 10 closest verses
  of the chapter in 92% of cases. The rest are ranges explained in modern terms
  that were read and found correct.

Handled while extracting:
- Footnotes (`<sup class="reference">[8]</sup>`) are removed **at the HTML
  level**. In plain text they look exactly like a verse reference `[8]`.
- **Bibliography numbers typed as plain text** ("…cure rate was 41.3%. [1]")
  have no markup at all. So a single-number reference is kept as a link only
  if its sentence resembles that verse: the verse must rank among the 10
  closest verses of the chapter by distinctive words (`VerseMatcher`). A
  sentence that shares no words with the verse never counts. Ranges such as
  `[9-13]` are always kept.
- **Verses are never taken as commentary.** A section holding verse blocks is a
  verse section, whatever its title (Nidanasthana 1 "Knowledge of Jwara",
  Kalpasthana 11 "Summary"). A verse section placed under another section as a
  sub-heading (Chikitsasthana 26's Introduction) is cut out with everything
  under it. A check fails if any commentary piece holds numbered verses (`॥१६॥`).
- Wiki source that the site failed to render (`<ref name=chakra>…</ref>`) is removed.
- `[edit | edit source]` links and the table of contents are removed.
- The section headings are spelled many ways on the site; each is stored under one name.
- Citations of **other books** are not read as Charaka: Sushruta `Su.Sa.`,
  Ashtanga Hridaya `A.H.`/`A.Hr.`, Ashtanga Sangraha `A.S.`, Bhela `Bh.S.`,
  Kashyapa `K.S.`/`Ka.Sa.`.
- Skipped sections: References, Further reading, Related chapters and articles,
  Contents, and the verses (scraped separately).
- Nothing on the page is lost: table captions ("Table 1: …"), figure captions
  ("Fig.1: …"), and loose text between blocks or inside a box with links
  ("The medicated <a>ghrita</a> …") are all kept, in page order. Navigation
  such as "Back to the Top" is left out. The letter-count check in §7b confirms
  every English letter of every commentary section is in the file.

### 4.6 `manual_fixes.json`

Holds decisions that code cannot make safely. `build` writes the items;
a human fills `your_fix`; `apply` writes the answers into `data/raw/`.
Answers survive every re-crawl, because they live here rather than in `data/raw/`.

Current file: **20 items, all answered.** 10 are `uncertain_verse_number`,
6 are `verse_number_correction` and 4 are `inferred_verse_number`. 2 were
decided by the user. 18 were **proposed by Claude from evidence** (CarakaOnline
English overlap, NIIMH Sanskrit, neighbouring numbers). They are marked "proposed by
Claude — please confirm or change". Each item has `why`, `verse_before`,
`text`, `verse_after`, `hint`/`evidence`, a `check_on` URL, and `match` (the
website label plus opening text, used to find the entry again after a re-crawl).

Decisions given by the user:
- Kalpasthana 12 WisdomLib "108" → **106-107**
- Indriyasthana 1 WisdomLib "27" → **26**
- Chikitsasthana 14 CarakaOnline "95-96" → **95**, and "102" → **96-102** (by the Sanskrit numbers)

---

## 5. Pipeline and run order

```bash
# one-time setup (Python 3.12 — the code uses `X | None` type syntax)
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r scrapers/requirements.txt

cd scrapers
../.venv/bin/scrapy crawl wisdomlib            # ~150 pages, ~10 min
../.venv/bin/scrapy crawl carakaonline         # 120 chapters via api.php
../.venv/bin/python resolve_uncertain_verses.py
../.venv/bin/python split_unnumbered_paragraphs.py
../.venv/bin/python fill_from_niimh.py
../.venv/bin/python manual_review.py build
../.venv/bin/python manual_review.py apply
../.venv/bin/python verify_scrape.py           # exit 1 if any check fails
../.venv/bin/python verify_sanskrit_niimh.py   # optional spot-check, --sample N --seed S
cd .. && .venv/bin/python -m pytest tests
```

**The order matters.** Each step reads what the one before it wrote. Every step
is safe to re-run. A crawl rewrites `data/raw/<source>/`, so after a crawl run
all the steps that follow it again.

Rebuilding from the HTTP cache while developing a parser (no requests to the site):

```bash
../.venv/bin/scrapy crawl carakaonline -s HTTPCACHE_ENABLED=1 \
    -s HTTPCACHE_IGNORE_MISSING=1 -s DOWNLOAD_DELAY=0 -s AUTOTHROTTLE_ENABLED=0
```

Write these flags out in full. zsh does not word-split a `$VAR` holding
them, so putting them in a variable silently runs the slow crawl.

| Step | File | Reads | Writes |
|---|---|---|---|
| Crawl English | `charaka_scraper/spiders/wisdomlib_spider.py` | wisdomlib.org | `data/raw/wisdomlib/` |
| Crawl Sanskrit + English | `charaka_scraper/spiders/carakaonline_spider.py` | carakasamhitaonline.com API | `data/raw/carakaonline/` |
| Item pipelines | `charaka_scraper/pipelines.py` | items | Clean → Validate → Save. Joins WisdomLib multi-page chapters at close. |
| Settle doubtful English numbers | `resolve_uncertain_verses.py` | both raw sources | WisdomLib in place, `reports/verse_resolution.json` |
| Number unnumbered English paragraphs | `split_unnumbered_paragraphs.py` | both raw sources | WisdomLib in place, `reports/unnumbered_paragraphs.json` |
| NIIMH fill + settle | `fill_from_niimh.py` | both raw sources, NIIMH | `data/raw/niimh/`, CarakaOnline numbers in place, `reports/niimh_fill.json` |
| Human decisions | `manual_review.py build/apply` | raw + reports | `manual_review/manual_fixes.json`; answers into raw |
| Checklist | `verify_scrape.py` | raw | `reports/scraping_report.json` |
| Sanskrit spot-check | `verify_sanskrit_niimh.py` | CarakaOnline + NIIMH | `reports/sanskrit_verification.json` |

Library notes: Scrapy 2.19 needs `async def start()`, because the old `start_requests` is
ignored. `indic-transliteration` converts NIIMH's text to Devanagari.

---

## 6. How each part works, and every problem handled

### 6.1 WisdomLib spider

1. **Table of contents.** The book index is one flat list: a sthana heading, then its
   chapters, eight times. The spider tracks the current sthana while it walks the
   list. Titles look like `Chapter 27a - The group of awned cereals`, so a chapter
   is identified by its number plus an optional part letter.
2. **A chapter missing from the index.** Siddhisthana 1 (`doc1083077`) is not
   listed, and its page names Kalpasthana as its parent. It is requested
   explicitly (`UNLISTED_CHAPTERS`).
3. **Verse markers at the start of paragraphs.** These are inconsistent:
   `1.`, `1.We`, `1, We`, `33; Enema`, `4-5.`, `8-14½.`, `106-106¼.`, `8-(10).`,
   and `1 We shall now expound` with no punctuation (`VERSE_MARKER_RE`,
   `VERSE_OPENER_RE`).
   - **Bare numbers** (`23 The nutrient fluid…`, `104-105½ If the patient…`) are
     common too. A bare number is also how quantities start (`16 tolas of…`), so
     `LOOSE_MARKER_RE` accepts it only before a capital letter **and** when it
     continues the sequence: above the previous verse and at most 6 past it
     (`_continues_sequence`).
   - More loose forms, each accepted only when the number continues the
     sequence (`_loose_marker`): a range with a space (`54 56.`, `66 66½.`), a
     dash as punctuation (`70-74- Take…`, `69- In…`), a letter or apostrophe
     after the number (`35a If…`, `26' In…`), a bracket after it (`124-125 (1)
     White…`), digits split by a space (`2 2 What…` = 22), and digits glued
     together (`196497 Owing…` = 196).
   - **Part numbers after the verse number**: `7.-(1) There are five modes` and
     `68 (1). These are…` are verse 7 part 1 and verse 68 part 1 (`PART_PREFIX_RE`).
     A bracketed number without the full stop, `(1) Nut-grass…; (2) …`, opens a
     recipe list and stays in the text.
   - **Typing slips** repaired before matching (`OCR_FIXES`): the letter "l" for 1
     (`8-(l)`), the letter "I" for 1 (`I95-195½.`), "J" for ½ (`13-14J.`), and a
     space before ½ (`91-91 ½.`).
   - **Several verses in one paragraph**, separated by a line break: each line is
     checked for a marker, but a line after the first counts only if its number
     continues the sequence, because numbered lists are printed the same way.
   - The sequence check reads a garbled half such as `65-651` (really 65–65½) as
     verse 65, not 651.
   - Before these rules, about 290 verses were missed and joined to the verse
     before them. The next verse number then looked "skipped".
4. **Numbered lists inside a verse.** "31 Metallic taste, 32 Fetor oris…" (Sutrasthana 20)
   is a list item, not verse 31. `_continues_a_list` treats a paragraph as a list
   item when the next two numbers follow closely in its text and the paragraph
   before ended the list so far.
5. **Section labels.** A paragraph that is fully in brackets, like `[Cf. Previous chapter]`,
   is a label, not a verse.
6. **Verse-label typos on the website.** These are handled by
   [verse_numbers.py](scrapers/charaka_scraper/verse_numbers.py) `normalise_labels`
   in three passes:
   - **Pass 1, each label on its own.** Lost separators: `1734731` → 173 (recovered
     from its neighbours). A garbled half: `85-851` → 85–85½. Ranges running past
     the next verse: `150-551` → 150–151. Backward ranges: the first verse is kept.
     Abbreviated ranges: `135-36` → 135–136. Part numbers: `3-1`, `84-22`.
   - **Pass 2, colophons.** Closing lines ("Thus, in the Section on…", "Thus ends the
     tetrad…", "In the treatise compiled by Agnivesha … ends", and the OCR slip
     "Thug") are marked `is_colophon`. They carry the chapter number and are
     left out of the verse sequence.
   - **Pass 3, single outliers.** Take "39, 49, 41": the 49 is fixed only
     when exactly one reading leaves the run in order. If both readings fit, the
     label is ambiguous, so it is flagged `verse_uncertain` rather than guessed.
   - **Pass 4, pieces of a verse** (`number_parts`). The website numbers most
     pieces of a long verse but prints the last one bare (`50-1`, `50`),
     sometimes the first one (`9`, `9-2`), sometimes none (`68`, `68`), and now
     and then twice (`13-5`, `13-5`). Consecutive pieces are made to count up by
     one in page order: `50-1`, `50-2`; `68-1`, `68-2`; `9-1`, `9-2`; `13-5`, `13-6`.
     Numbering that already counts up (`84-20`, `84-21`) is kept. `3-3` and `3-4`
     after `3-2` are parts, not the ranges 3..3 and 3..4. Half-verse labels
     (`41`, `41½`) are not pieces and stay as they are. It runs per page, again
     after the pages of a chapter are joined, and again at the end of
     `manual_review.py apply`. That last run catches pieces that meet only after
     a number was changed by hand or by the resolver (your "27 → 26" makes two pieces of 26).
     Each renumbered piece keeps `source_label` and a `part_note`, **442 in total**.
   - Every change of passes 1–3 keeps `source_label` and a `label_note`. **85 labels were repaired.**
7. **Chapters on several pages** ([merge_parts.py](scrapers/charaka_scraper/merge_parts.py)).
   These are joined into one file per chapter, in two ways:
   - **Quarters** (Chikitsasthana 1 and 2, 4 pages each): each page restarts at
     verse 1. The pages are kept in order and every verse gets `pada` 1–4.
   - **One numbering over several pages** (Sutrasthana 27 has 13 pages,
     Sutrasthana 30 has 2, Kalpasthana 1 has 2, Kalpasthana 12 has 3). Verses are
     sorted by number and colophons go last. Kalpasthana 1 prints verses 1–2 on
     its second page.
   - The two cases are told apart automatically: pages that share more than 20% of their
     verse numbers are quarters.
   - Every verse keeps the `page` it came from, and the file lists `pages`.

### 6.2 CarakaOnline spider

The site is a MediaWiki, so the spider uses the API rather than the rendered HTML.
`Adhyaya(chapters)` is the index of all 120 chapters. On each chapter page, the
section "Sanskrit text, transliteration and English translation" repeats this
pattern: a collapsible block of Devanagari (with the IAST hidden inside it),
then the English paragraph or paragraphs.

Problems handled, in processing order:

1. **Loose layout.** Chapters nest the content differently, and one of them
   (Sutrasthana 11) wrongly nests several shloka blocks inside another. The spider
   walks headings h1–h6, paragraphs, tables, lists and bare-text divs in document
   order, and **classifies each paragraph by its script** (more Devanagari than
   Latin means Sanskrit), not by its position.
2. **Several shlokas in one `<p>`** are split at `<br>`.
3. **Positional pairing.** Each Sanskrit block is paired with the English that
   follows it. The pairing goes by position, not number, because some blocks have
   no number and unnumbered English paragraphs can come before the numbered one.
4. **English verse markers** at the end of a paragraph: `[6-7]`, `(1-2)`,
   `||38||`, `[12.1]` (→ verse 12 part 1), with an optional trailing `.`. There is
   also the nested footnote `[7[2]]` in Indriyasthana 1, which means verse 7 plus
   footnote 2. At first this looked like an unclosed bracket.
5. **Sanskrit verse markers** `||६||` / `॥६॥` / `||१२-१४||`, and in prose chapters
   `(२);` or `(१)|४३|` (Sutrasthana 26).
6. **Quarters** (Chikitsasthana 1 and 2). A heading like `Part- I: Abhayamalakiya
   Rasayana Pada` or `IV - … Vajikarana pada` sets `pada`. The Roman numeral must
   come first and "pada" must be a separate word, so "Shlipada" is not a quarter.
   `parse_labels` (pass 1 only) is used here, because the ordering passes
   would wrongly "repair" a numbering that restarts at 1.
7. **Missing numbers** are inferred from the neighbours in the same quarter
   (`verse_inferred`). All of these were later settled by NIIMH or by hand; 0 remain.
8. **English range vs Sanskrit numbers** (`_cover_printed_verses`). When the
   Sanskrit prints `||70||…||72||` but the English says `[68-72]`, the range
   follows the Sanskrit. It widens only for a clean, in-order run and
   narrows only if the dropped verses are printed elsewhere. The English's
   range is kept in `english_marked`, and 187 entries carry a `range_note`.
9. **Sanskrit blocks with no English after them** (`_fold_untranslated_blocks`).
   Such a block is folded into its neighbour when its verses are already covered,
   when it is adjacent to one, or when it is a summary block plus a closing line.
10. **Prose segments** are numbered from their `(N)` markers (`_number_prose_segments`).
11. **A verse split across two blocks** is joined (`_join_split_verses`).
12. **Colophons.** `इत्यग्निवेशकृते तन्त्रे…` closes a chapter or quarter, and a
    closing line with an ordinal (`इति … द्वितीयः॥२॥`) closes a section. Both
    are marked `is_colophon`. So is English "Thus ends … chapter" when there is no Sanskrit.
    An ordinary verse that merely starts with "इति" (for example `इत्यग्निवेशवचः
    श्रुत्वा`) is **not** marked.
13. **Chapter heading inside the first block** (`सूत्रस्थानम् - १. …ध्यायः`)
    is recognised and not treated as a verse.
14. **Numbered prose closed by a lone bar.** Siddhisthana 12 numbers its prose
    `(१)|१९|`, `(२)|`, then closes with `॥१९॥`. These are verse 19, parts 1-3, not
    verses 1 and 2 (`SHLOKA_PAREN_MARKER_RE` accepts the lone `|`).
15. **Section closings inside a chapter** (`_separate_section_endings`). Examples:
    `इति सप्तमहाकुष्ठानि` / "This ends the explanation of seven mahakushtha",
    labelled with the group's range `[14-20]`, and `इतीक्षुवर्गोदशमः॥१०॥` / "Thus ends
    this tenth section". They are closing lines, not verses. ("इती" is "iti" joined
    to the next word.) An ordinary verse that translates as "Thus ends …"
    (`इति … भाषितम्॥३८॥`) stays a verse. If "Thus ends the treatment of udavarta"
    comes with verses the site prints in brackets and leaves untranslated
    (Chikitsasthana 26, 27-28), the English becomes its own closing line and the
    verses are marked `untranslated_on_site`.
16. **Later additions printed in brackets** (`_fold_bracketed_additions`). A block
    that is entirely `(… ॥१॥)`, or an English paragraph that is entirely
    bracketed, numbered 1 in the middle of a chapter, is an addition to the verse
    before. Sutrasthana 7 puts one after verse 33: "Note: This verse seems to be
    added later". It is joined to that verse, not read as verse 1. A verse whose
    block merely ends with such an addition (Sutrasthana 17 v75, Sutrasthana 1
    v66) keeps its own number.
17. **A range starting before the verse just ahead of it** (`_repair_backward_ranges`).
    `[1-9]` after verse 8, with Sanskrit closing `॥९॥`, is verse 9 (Sutrasthana 4).
    `[35-38]` after 36, with no printed number, is 37-38 (Chikitsasthana 26). The
    site prints some verses of Sutrasthana 27 out of order (123-124 before 114,
    and similar). Their Sanskrit numbers are right, so they stay. The merge sorts by number.

18. **Verses under another section title.** Nidanasthana 1 prints verses
    15–44 under "Knowledge of Jwara (fever)", and Kalpasthana 11 its closing
    verses 18–19 under "Summary", in the normal verse layout. Any section that
    holds verse blocks is read as verses (`is_verse_section`). The first version
    looked only at the section titled "Sanskrit text…", so those 32 verses had
    been taken from WisdomLib and NIIMH instead.

19. **Blocks labelled with only their last verses.** Chikitsasthana 3 labels
    `[103-109]` a block that prints ॥८९॥…॥१०२॥ and then 103-109. Chikitsasthana
    26 does the same with `[155]` (printing 149-154) and `[260-262]` (printing
    252-259, including 254). Sutrasthana 27 opens the block of 278 with the
    bracketed verse `(… ॥२७७॥)`. A block now widens beyond the 5-verse limit
    when the numbers printed below its label run **unbroken** up to its first
    verse and **no other entry prints them**, so it can never take another
    block's Sanskrit.
20. **Transliteration.** The site prints the Roman transliteration (IAST) and a
    plain-ASCII copy (`kaNTakArIguDUcIbhyAM`). It sometimes mixes them in one
    line, gives only the ASCII copy (Sutrasthana 10), gives ASCII with stray
    diacritics (`athAto VātavyādhicikitśītāM`), or shows an old font encoding
    (`yadÁ puruÒo`, Nidanasthana 6). ASCII parts and lines are dropped: a line
    goes when its in-word capitals outnumber its diacritics, and a whole block
    goes when most of its lines are like that. A single site typo such as
    `janayantyUdaraṁ` stays. What is left empty is generated from the
    Devanagari in Phase 2. The merge also generates it when the site's version
    misses a verse or has a Devanagari letter typed in, so every merged passage
    has a transliteration that matches its Sanskrit.

**Result:** no Sanskrit is attached to two entries (265 such cases before the
fixes), no verse number repeats in a chapter, and ~51,000 words of English
that were missing or attached to the wrong verse were recovered.

### 6.3 `resolve_uncertain_verses.py`: settling doubtful WisdomLib numbers

CarakaOnline is an independent translation with its own numbering. For each
`verse_uncertain` WisdomLib verse, the script looks in the **same chapter and
quarter** for the CarakaOnline passage with the most content words in common.
Content words are words of 4 letters or more, minus stopwords. The match must
score ≥ 0.35 and lead the runner-up by ≥ 0.12.

- The match is used only when it **fits the gap between the neighbours**, which
  is checked first, or when it confirms the verse's own label.
- The first version of this rule order made wrong fixes, like "123-129". The
  order was changed and those files were restored.
- `_reflag` then blames the unconfirmed side of any backward step.
- Anything weaker stays uncertain and goes to `manual_fixes.json`.

### 6.4 `split_unnumbered_paragraphs.py`: paragraphs printed without a number

Sometimes WisdomLib prints no number at all on a paragraph that is a separate
verse. The spider cannot tell this from a verse running over several
paragraphs, so it joins the paragraph to the verse before it, and a number is
skipped:

```
4-5.  Daksa Prajapati … first obtained the Science of Life …
      When diseases arose like so many impediments …     <- really verses 6-7
8-14½. Angiras, Jamadagni, …
```

For each WisdomLib verse followed by such a skip, each later paragraph is compared
with CarakaOnline's English. It gets its own entry when it clearly matches (score
≥ 0.35, lead ≥ 0.12) a CarakaOnline passage for a verse **inside the skipped
numbers**. The new entry takes that passage's range, cut to fit the skip.
If no paragraph matches that clearly, a narrower test (`find_tail_cut`) looks
at the verse's closing paragraphs. It compares them with only two candidates:
the verse's own CarakaOnline passage, and the one for the skipped numbers.
They move if they fit the skipped one clearly better (≥ 0.25, and 0.1 ahead).
Where they sit, just before the next numbered verse, is part of the evidence.
An intro line just before them ("Here are two verses again-") moves with them.
Paragraphs that match neither way stay where they are. **13 paragraphs were
moved.** Each one keeps `split_from`, `number_source: "carakaonline"` and a `label_note`.

### 6.5 `fill_from_niimh.py`: Sanskrit gaps and guessed numbers

- **NIIMH quirks.** The page shows Devanagari rendered in the browser from
  ITRANS words hidden in `<div id="sloka_trans_N">`. The ITRANS is a
  site-specific dialect, mapped to standard ITRANS by `NIIMH_TO_ITRANS`:
  `~g→~N`, `~j→~n`, `RU→R^I`, `Ru→R^i`, `~a→.a`, `C→Ch`. The script then
  transliterates it with `indic_transliteration`.
- **Chapter ids are numbered across the whole book**, not restarting in each
  sthana, and quarters are listed as `1/1.`, `1/2.`. An early version silently
  read chapter 1 for everything. Ids are now looked up from the chapter
  dropdown (`CHAPTER_OPTION_RE`). The text is fetched in passages
  (*adhikarana*) for each chapter.
- **Splitting verses.** Verses are split at `॥N॥`. Consecutive passages are joined, so a
  verse that crosses a passage boundary stays whole.
- **Pass 1 settles guessed numbers.** A CarakaOnline entry with a guessed number
  takes the number NIIMH gives to the same Sanskrit. 10 entries now have
  `number_source: "niimh"`.
- **Pass 2 fills gaps.** It finds verses that WisdomLib translates but
  CarakaOnline has no Sanskrit for. Before filling a run of such verses, it
  checks the **anchor verses on either side**. Is NIIMH's verse N the same text as
  CarakaOnline's verse N? That proves the two editions number the stretch alike.
  An anchor matches when **coverage ≥ 0.85** or when the two texts **share an
  unbroken stretch of ≥ 20 Devanagari letters**. Unrelated verses never share
  more than about 7. The stretch test was added because coverage alone could not
  tell a half-verse from an unrelated verse. A run with no matching anchor is
  skipped and reported.
- **`difflib` must run with `autojunk=False` on Devanagari.** With the default
  setting, common letters are treated as junk and similarity is badly
  under-reported. This caused false "mismatch" alarms early on.
- `_flag_beyond_chapter_end` reports WisdomLib verses numbered past NIIMH's last
  verse: Indriyasthana 1 "27" (NIIMH ends at 26) and Kalpasthana 12 "108" (NIIMH
  ends at 107). The user settled both in `manual_fixes.json`.
- `_number_parts`: entries that end up sharing a verse number become parts of that verse.
- NIIMH pages are cached in `scrapers/.scrapy/niimh_cache`, so a re-run makes no requests.

### 6.6 `manual_review.py`

`build` collects every decision that code could not make:

| Item type | When it is raised |
|---|---|
| `uncertain_verse_number` | still `verse_uncertain` |
| `inferred_verse_number` | still `verse_inferred` |
| `missing_sanskrit` | verse has no Sanskrit anywhere (not for notes or colophons) |
| `missing_english` | Sanskrit with no English (not for colophons) |
| `sanskrit_gap` | a run NIIMH could not fill safely |
| `verse_number_correction` | a number shown to be wrong (for example, past NIIMH's chapter end) |

`build` keeps answered items, with `proposed_by`, `evidence` and `decided_by`.
`apply` accepts `verse_start` / `verse_end` / `verse_part`, and `not_a_verse`,
which sets `is_heading`. It re-numbers parts in CarakaOnline chapters, and writes
`sanskrit_gap` answers to `data/raw/manual/`. That folder is not present now,
because no such answers are pending.

### 6.7 Verification (`verify_scrape.py`)

These checks run on each source:

- 8 sthanas are present, with 120 chapters and the correct count per sthana
- there is one file per chapter
- no chapter is empty
- every entry has text (2 untranslated CarakaOnline closing lines are allowed)
- every entry has a number, and every number is a valid range
- numbers never go backwards unless flagged (checked per quarter)
- CarakaOnline has Sanskrit on ≥ 90% of entries: it has **99.6%**, 5,093 of 5,111
- no Sanskrit is attached to two entries
- no verse number repeats in a chapter (colophons, inferred numbers, notes and headings excepted)
- all Devanagari is NFC
- there are no HTML artifacts
- the total word count is between 300,000 and 600,000

These checks look across sources:

- both sources record the same chapters as quarters
- NIIMH fills only real gaps
- NIIMH Sanskrit agrees with the neighbouring verses and is Devanagari
- Sanskrit added by hand is Devanagari

`verify_sanskrit_niimh.py` compares a random sample of CarakaOnline shlokas with
NIIMH, letter by letter, and flags anything under 98%. It understands quarters.
**It reports; it does not decide.** Different recensions of the Sanskrit
can differ legitimately. The latest run matched 20 out of 20. An earlier focused run
on quarter chapters matched 8 out of 8 at 100%.

### 6.8 Tests (`tests/`, 151 passing)

| File | What it tests |
|---|---|
| `test_verse_numbers.py` | Label parsing, glued numbers, colophons, outlier repair and ambiguity, numbering the pieces of a verse |
| `test_carakaonline_pairing.py` | Sanskrit/English pairing, markers, quarters, folding, nested footnotes |
| `test_merge_parts.py` | Joining multi-page chapters: quarters vs shared numbering |
| `test_resolve_uncertain.py` | Rule order for settling uncertain numbers |
| `test_fill_from_niimh.py` | Anchor checks, splitting verses, numbering parts |
| `test_manual_review.py` | build/apply round trip; answers survive a rebuild |
| `test_wisdomlib_lists.py` | Numbered lists are not mistaken for verses |
| `test_wisdomlib_markers.py` | Every verse-marker form and typing slip above; quantities and list lines stay with their verse |
| `test_split_unnumbered.py` | Unnumbered paragraphs moved only into a skipped number they clearly match |
| `test_commentary.py` | Commentary sections kept and skipped, sub-topics, footnotes removed, verse links, Charaka citations vs other books |
| `test_clean.py`, `test_merge.py` | Phase 2: marker normalisation, transliteration, passages, realignment, alignment check |

---

## 7. Final numbers

| Source | Files | Entries | English words | Sanskrit |
|---|---|---|---|---|
| WisdomLib | 120 | 8,292 (139 colophons) | 375,096 | — |
| CarakaOnline | 120 | 5,111 (80 colophons) | 371,584 | on 5,093 entries (99.6%) |
| NIIMH | 2 | 2 verses | — | 2 |

Coverage by distinct verse number, across all 120 chapters and counting quarters separately:

| | Verses |
|---|---|
| Verse numbers with English in either source | **9,541** |
| … English in **both** sources | 9,509 |
| … English only in CarakaOnline | 30 |
| … English only in WisdomLib | 3 |
| … with Sanskrit (CarakaOnline or NIIMH) | **9,541 (all)** |

Entry sizes (English words per entry):

| | median | 90th pct | 99th pct | max |
|---|---|---|---|---|
| WisdomLib | 35 | 82 | 190 | 525 |
| CarakaOnline | 45 | 151 | 378 | 2,284 |

26 CarakaOnline entries and 1 WisdomLib entry exceed 500 words. They are
long prose passages. Chunking must split them.

Verses per entry: WisdomLib median 1 (max 13), CarakaOnline median 1 (max 33).

---

## 7a. Full audit (2026-09-22)

Every source was checked again, one check at a time. The audit code is in
the session scratchpad; the checks that matter are also in `verify_scrape.py`.

| Check | Result |
|---|---|
| Files: 120 per source, commentary and merged | ✅ all present |
| Both sources hold the same chapter (their first verses share words) | ✅ 120 / 120 |
| Chapter's last verse agrees between the sources (within 2) | ✅ 120 / 120 |
| A verse's own printed ॥N॥ agrees with its number | ✅ after fix 19. The 16 left are expected: 6 bracketed later additions numbered 1, 6 Sutrasthana 27 section closings (`इतिशाकवर्गश्चतुर्थः॥४॥`), 4 chapter closing lines glued to the last verse |
| CarakaOnline entries without Sanskrit | ✅ 11. Each is an English-only piece of a verse whose Sanskrit is in its other piece, or is filled from NIIMH |
| Verse numbers with no text in any source | ✅ 0 |
| The same English twice in a chapter | ✅ 0 |
| Transliteration matches its Sanskrit in every merged passage | ✅ after fix 20 |
| Manual answers applied | ✅ 20 / 20 |
| Merged verses = raw verses | ✅ 9,542 = 9,542 |

Flagged but correct, and left as printed:
- WisdomLib Sutrasthana 4 ends lines with `(3)`, `(8)`: the numbers of the 50 groups of decoctives.
- WisdomLib Sutrasthana 20 "1. dryness, 2. coldness…" and CarakaOnline Kalpasthana 12 "20. Churna Yoga…": list and formulation numbers.
- WisdomLib Sharirasthana 8 v23 "for <he embryo": a typo on the website.
- Sutrasthana 2 and 22 share a 49-word research paragraph: the website reuses it.
- 48 site transliterations miss a verse number. They stay in `data/raw/`; the merged output uses a generated one.

Fixed: invisible left-to-right marks (U+200E) are stripped by `clean_text`.

## 7b. Final independent check (2026-09-22): every letter accounted for

The checks above ask whether the data *looks* right. This one asks whether
**anything was lost or added**. It counts letters on the cached web pages with
plain `lxml` code, independent of the spiders, and compares them with the files.

| What | Web pages | Our files | Result |
|---|---|---|---|
| CarakaOnline Devanagari letters (verse boxes, plus Sanskrit printed outside a box, minus the chapter heading line) | 962,377 | 962,377 | ✅ all 120 chapters exact |
| CarakaOnline English letters in the verse sections | 1,944,377 | 1,944,377 | ✅ 120 exact. Sutrasthana 11 keeps 1,827 letters the site nests inside verse boxes |
| WisdomLib English letters (142 pages) | 1,860,833 | 1,860,820 | ✅ the 13 letters are exactly the known typing slips in verse markers (`8-(l)`, `I95`, `13-14J`, `35a`) |
| CarakaOnline commentary English letters | 1,942,586 | 1,942,586 | ✅ 120 exact (after keeping captions and loose text, §4.5) |
| Merged output vs raw: Sanskrit lines | 19,789 | 19,789 | ✅ the same lines, each once |
| Merged output vs raw: English letters (CarakaOnline / WisdomLib) | 1,944,377 / 1,860,820 | the same | ✅ |

Printed verse numbers, read in page order across every chapter:
- A number going backwards happens 8 times, and each is the website's own order
  (6 in Sutrasthana 27, the bracketed verse in Chikitsasthana 26, and the
  addition in Sutrasthana 7).
- A number printed twice happens 5 times, and each is the site's layout: prose
  parts that each end with the verse number (Nidanasthana 8 v8, Sharirasthana 3
  v4), a verse split over two blocks (Nidanasthana 2 v21), a typo
  (Chikitsasthana 26 v256), and an addition (Sutrasthana 7).
- 29 verses never print `॥N॥`. All 29 have their Sanskrit: 21 end in a single
  bar `|N|`, 6 are unnumbered inside a block's range, and 2 come from NIIMH.

## 8. Numbering agreement between the sources (important for Phase 2)

The two English translations follow slightly different editions. To measure
this, each WisdomLib verse was matched to the CarakaOnline passage with the most
content words in common. Only clear winners counted: score ≥ 0.45 and a lead
of ≥ 0.15. On those 2,090 clear matches, **95% have the same verse number in both
sources.** Most of the other 5% are matching noise.

The Phase 2 merge (`processing/merge.py`) then checked every passage holding
both translations. **The sources number verses alike everywhere.** Two
chapters that first looked "numbered differently" turned out to be **missing
text in one source**, with the same numbering:

- **Nidanasthana 1.** CarakaOnline seemed to stop at verse 14. In fact its
  verses 15–44 sit under another section title; they are now read from it (§6.2 item 18).
- **Sharirasthana 6.** CarakaOnline has an extra summary, verses 31–34, that
  WisdomLib leaves out.

What remains are **edition differences**: the two editions split a few verses
in different places. WisdomLib's "90½" (the half-verse after 90) is the start of
CarakaOnline's 91, and in Chikitsasthana 28 WisdomLib runs half a verse behind
from 96½ onward. The Phase 2 merge (`realign_wisdomlib`) places such a
WisdomLib verse with the CarakaOnline verse next to it when its text clearly
matches that one. It uses a similarity measure that is fair to short and long
texts, and the target must be within 2 of the WisdomLib verse's own number.
**21 verses were placed this way**, and afterwards **0 of 4,441 checked passages
are doubtful.** `data/raw/` keeps WisdomLib's own numbering, which is right
for its edition. Every move is listed in `data/processed/reports/merge_report.json`.
Where the sources differ, **CarakaOnline's numbering wins**, because it matches
the printed Sanskrit and NIIMH (plan §4.2.3).

---

## 9. Known limits and open items

1. **18 manual answers proposed by Claude** need a human to confirm them
   (`manual_fixes.json`, marked "proposed by Claude").
2. **Four places where WisdomLib skips a verse number and the verse before it
   has extra paragraphs.** Three (Chikitsasthana 3 v268, Sutrasthana 21 v8,
   Sutrasthana 26 v105) don't matter: CarakaOnline has one passage covering
   both numbers, so the merge puts them in the same passage anyway. The
   fourth, Chikitsasthana 15 v73 ("Or with the decoction of emetic-nut…"),
   reads as an alternative recipe for verse 73 and matches nothing else, so it stays.
3. **Every verse number has text.** Chikitsasthana 26 v254 was found inside
   CarakaOnline's block for 260-262.
4. **Translation accuracy is not verified.** The checks confirm the text is
   complete and attached to the right verse, not that the translation is correct.
   That needs an Ayurveda expert.
5. **Commentary.**
   - **CarakaOnline's English commentary: collected** (§4.5).
   - **PENDING, to add later: Chakrapani's *Ayurveda Dipika*** (the classical
     Sanskrit commentary, 11th century). It was skipped for now because it is
     in Sanskrit (so it needs translation) and is not published with clean
     verse numbers. It must be added as its own `commentary_source`, with separate
     files and chunks, and never merged with the modern commentary, since the
     two can explain a verse differently (commentary-plan.md §4a).
6. **82 CarakaOnline entries have no IAST transliteration**, and the NIIMH
   verses have none either. Phase 2 (`processing/clean.py`) generates it from
   the Devanagari and marks it `transliteration_generated`.
7. **Sanskrit verse markers are mixed.** 4,663 entries use `||N||` and 287 use `॥N॥`.
   Phase 2 standardises them all to `॥N॥` / `।`.
8. **Sutrasthana 27 in WisdomLib** is assembled from 13 pages, so its `page`
   field is useful for citing the page.

---

## 10. Gotchas for whoever continues

- Use the project venv with **Python 3.12**. The system `python3` is older and fails on
  the `str | None` type syntax.
- **Never compare verse ranges for equality across the sources.** Always use overlap,
  within the same chapter **and the same `pada`**.
- Leave out entries with `is_colophon`, `is_note` or `is_heading` when counting or
  chunking verses. A colophon's number is the chapter number.
- `data/raw/` is **source-faithful**: each file reflects one website plus the
  documented repairs. Do the merging and restructuring in `data/processed/`
  (Phase 2), never by editing `data/raw/` by hand. Any hand decision
  belongs in `manual_fixes.json`.
- A re-crawl rewrites `data/raw/<source>/`. After one, always run the full order in §5.

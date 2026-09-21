# Phase 2 — Processing & Chunking: implementation plan

**Input:** `data/raw/` from Phase 1 (see [data-scrape.md](data-scrape.md)).
**Output:** `data/processed/`: 120 merged chapter files, one chunk file ready
for embedding in Phase 3, and reports.
**Rule:** `data/raw/` is never edited. Phase 2 only reads it.

This plan follows [project-plan.md §4](project-plan.md). Where it differs from that section, the
reason is given, based on what Phase 1 found in the real data.

---

## 0. What the data tells us (measured on `data/raw/`)

| Finding | Consequence for Phase 2 |
|---|---|
| The two sources group verses differently: CarakaOnline has `3-4` where WisdomLib has `3` and `4` | Merge by **overlapping ranges**, not by equal verse numbers |
| Grouping overlapping ranges gives **4,584 passages**: median 1 verse, 90% ≤ 4, 99% ≤ 12, max 37 | A "passage" is a good unit: small and never splits a Sanskrit block |
| On clear text matches, **95% of verses have the same number** in both sources; Nidanasthana 1 and Sharirasthana 6 are numbered differently | Join by number, then **check each chapter by text similarity** and report the chapters that drift |
| CarakaOnline English per passage: median 48 words, 99th percentile 461, max 2,284 (26 passages > 500) | Chunks are sized by **word count**, not a fixed 4 verses, and very long passages are split |
| Every entry has a `section` heading from the source (about 2,000 in WisdomLib, 3,400 in CarakaOnline) | Chunk boundaries can follow **the book's own headings**, with no LLM needed to detect topic changes |
| Sanskrit markers are mixed: `\|\|N\|\|` in 4,663 entries, `॥N॥` in 287 | Standardise them in step 1 |
| No commentary was scraped | `commentary` stays empty (optional later task) |

---

## 1. Step 1: Normalise (`processing/clean.py`)

Most cleaning was already done in Phase 1 (HTML, entities, footnotes, NFC,
whitespace, quotes). This step is small:

1. **Sanskrit markers.** `||६||` → `॥६॥` and a lone `|` → `।`, in both
   `sanskrit` and `transliteration` (IAST uses the same bars).
2. **NFC** again, as a safety net, and whitespace trimmed.
3. **IAST for Sanskrit that has none** (82 CarakaOnline entries plus 57 NIIMH verses),
   generated from the Devanagari with `indic_transliteration` and marked
   `transliteration_generated: true`.
4. Validation: every Sanskrit string is Devanagari and every English string is non-empty.

This step is a pure function used by `merge.py`. It writes no files of its own.

## 2. Step 2: Merge (`processing/merge.py`)

For each of the 120 chapters, and for each quarter separately in Chikitsasthana 1–2:

1. **Load** the WisdomLib, CarakaOnline and NIIMH entries (if any). Colophons,
   notes and headings are set apart. They are kept in the file under
   `closing_lines` and are **not** verses.
2. **Group** entries whose verse ranges overlap into one **passage**, covering
   verses `start`–`end`.
3. **Fill each passage:**
   - `sanskrit`: CarakaOnline; for verses it lacks, NIIMH (`sanskrit_source` records which)
   - `transliteration`: CarakaOnline, or generated
   - `english`: **CarakaOnline** (the plan's rule: more scholarly); WisdomLib if CarakaOnline has none
   - `english_alt`: WisdomLib, kept whenever both exist
   - `section`: the CarakaOnline heading, or the WisdomLib heading
   - `flags`: anything carried over from the raw data (`number_source`, `range_note`, …)
4. **Check the alignment** of each passage that has both translations, by
   word overlap between `english` and `english_alt`, using the same measure as
   `resolve_uncertain_verses.py`. If the overlap is weak and a neighbouring
   passage matches much better, mark it `alignment: "doubtful"`. Each chapter
   gets an agreement score in the report. Doubtful passages **stay in the
   data**, because chunks of several verses usually contain both halves anyway.
   The report lists them for review.
5. **Numbering:** CarakaOnline's numbers are the reference. They match the printed
   Sanskrit and NIIMH, as the plan's conflict rules require.

Merged file (`data/processed/merged/<sthana>_chNN.json`):

```json
{
  "sthana": "Sutrasthana", "sthana_number": 1, "chapter_number": 1,
  "chapter_title_english": "Longevity",
  "chapter_title_english_alt": "The Quest for Longevity (Dirgha-jivita)",
  "chapter_title_sanskrit": "Deerghanjiviteeya Adhyaya",
  "sources": {"carakaonline": "<url>", "wisdomlib": "<url>", "niimh": null},
  "passages": [
    {
      "passage_id": "sutrasthana_ch01_v001-002",
      "pada": null, "verse_start": 1, "verse_end": 2, "verse_label": "1-2",
      "section": "...",
      "sanskrit": "अथातो दीर्घञ्जीवितीयमध्यायं व्याख्यास्यामः॥१॥ ...",
      "transliteration": "...",
      "english": "...", "english_source": "carakaonline",
      "english_alt": "...", "english_alt_source": "wisdomlib",
      "sanskrit_source": "carakaonline",
      "alignment": "ok",
      "word_count": 42
    }
  ],
  "closing_lines": [ {"source": "...", "sanskrit": "...", "english": "..."} ],
  "merge_stats": {"passages": 38, "both_english": 35, "carakaonline_only": 2,
                  "wisdomlib_only": 1, "niimh_sanskrit": 0, "doubtful_alignment": 0,
                  "agreement_score": 0.97}
}
```

`passage_id` = `{sthana}_ch{NN}[_p{pada}]_v{start:03d}-{end:03d}`.

## 3. Step 3: Chunk (`processing/chunk.py`)

The project plan fixes 4 verses per chunk. Verse lengths here vary from about 10 to
2,000 words, so this plan packs **passages by word count** and **breaks at
section headings**.

| Setting | Value | Why |
|---|---|---|
| Unit | passage (never split, unless it is too long) | keeps each Sanskrit block whole with its translation |
| Target size | **150–350 words** of primary English | the plan's "~200–400" |
| Hard maximum | 450 words of primary English | so that both translations together stay well under the embedding limit |
| Minimum | 60 words; smaller chunks merge with a neighbour in the same section | no fragment chunks |
| Boundaries | a new `section` heading starts a new chunk once the current one is ≥ 60 words; never across chapters or quarters | topics follow the book's own headings |
| Overlap | 1 passage, **only when one section runs over several chunks** | keeps context without near-duplicate hits across topics |
| Passages > 450 words (~26) | split at sentence ends into parts `k/n`; each part keeps the full verse range and Sanskrit | there is no per-verse English to split by |

**Text that gets embedded** (`embedding_text`):

```
Charaka Samhita, Sutrasthana, Chapter 1: Longevity — Verses 1-4
Section: <section heading>

<CarakaOnline English>

Alternative translation: <WisdomLib English>
```

Sanskrit is **stored but not embedded**. Queries will be in English or be translated to English
(Phase 5), and Devanagari adds noise to the embedding vector.

Chunk record (`data/processed/chunks/all_chunks.json`). The fields match the `chunks` table in plan §5.2:

```json
{
  "chunk_id": "sutrasthana_ch01_v001-004",
  "sthana": "Sutrasthana", "sthana_number": 1, "chapter_number": 1, "pada": null,
  "chapter_title": "Longevity",
  "section": "...",
  "verse_range": "1-4", "verse_start": 1, "verse_end": 4,
  "citation": "Charaka Samhita, Sutrasthana 1.1-4",
  "passage_ids": ["sutrasthana_ch01_v001-002", "sutrasthana_ch01_v003-004"],
  "embedding_text": "...",
  "english_text": "...", "english_alt_text": "...",
  "sanskrit_text": "...", "transliteration": "...",
  "commentary": null,
  "topic_tags": [],
  "source": "charaka_samhita", "source_version": "<git commit of data/raw>",
  "source_urls": ["..."],
  "word_count": 280, "embedding_tokens_est": 520,
  "language": "english"
}
```

For quarter chapters, `chunk_id` gets `_p{pada}` and the citation reads
`Chikitsasthana 1.2.15-18`, meaning chapter 1, quarter 2, verses 15–18. This is the standard form
for citing the Charaka Samhita.

**Expected size:** about 1,600–2,200 chunks (the plan estimated 2,000–3,000), and about 1.2M embedding
tokens, which costs **about $0.16** with text-embedding-3-large in Phase 3.

## 4. Step 4: Topic tags (`processing/tag_topics.py`)

Two layers. The free one always runs. The LLM one is optional.

1. **Dictionary tags (free, no API key).** A curated vocabulary is matched in the
   English and section text, including spelling variants:
   - doshas: vata, pitta, kapha
   - dhatus
   - agni, ojas, srotas, prakriti
   - rasas
   - disease names (jvara/fever, kushtha/skin disease, …)
   - treatments (panchakarma, rasayana, vajikarana, …)
   - the main herbs

   The list is stored in `processing/vocab.json` so it can be edited.
2. **GPT-4o-mini tags (plan §4.4).** These use the Batch API at a 50% discount, costing
   **under $0.50** for all chunks. The model must pick from the same vocabulary
   plus free tags, and the output is validated as a JSON array of 3–8 lowercase
   tags. Results are cached per `chunk_id` and text hash, so a re-run costs nothing.
   This layer runs only when `OPENAI_API_KEY` is set.

`topic_tags` is the union of the two layers, and the report counts how often each tag is used.

## 5. Step 5: Validate (`processing/validate.py`)

Exit 1 if any check fails:

- 120 merged files exist, one for each chapter
- **Every verse number with text in `data/raw/` appears in exactly one passage.**
  The count must equal Phase 1's **9,537**.
- every passage has `english` and `sanskrit` (all 9,537 verses have both)
- every passage appears in at least one chunk
- `chunk_id` values are unique
- no chunk crosses a chapter or quarter
- chunk sizes are within bounds, apart from documented split parts
- all Sanskrit is Devanagari and NFC, with only `॥`/`।` markers
- `embedding_text` stays under 8,000 tokens (it should be far below)
- no HTML, and no empty strings
- the numbers in reports match the data

## 6. Deliverables

```
processing/
  clean.py  merge.py  chunk.py  tag_topics.py  validate.py  vocab.json  run_all.py
tests/
  test_merge.py  test_chunk.py  test_clean.py  test_tags.py
data/processed/
  merged/<sthana>_chNN.json          120 files
  chunks/all_chunks.json             all chunks
  reports/merge_report.json          per chapter: stats, agreement score, doubtful passages
  reports/chunk_stats.json           count, size distribution, split passages
  reports/topic_tags_summary.json    tag frequencies
```

The run order is `python processing/run_all.py` (clean → merge → chunk → tag → validate).
Each step is deterministic and can also be run on its own.

## 7. Build order and effort

| # | Task | Output you can check |
|---|---|---|
| 1 | `clean.py` + tests | marker and IAST changes on sample verses |
| 2 | `merge.py` + tests | 120 merged files and `merge_report.json`. **Pause here for a look at the drifting chapters.** |
| 3 | `chunk.py` + tests | `all_chunks.json` and `chunk_stats.json`, plus 10 random chunks shown to you |
| 4 | `tag_topics.py` (dictionary layer) | tag summary |
| 5 | `validate.py` + `run_all.py` + README update | everything green |
| 6 | (optional) GPT-4o-mini tagging | needs `OPENAI_API_KEY` |

This is roughly 2–3 working sessions. The only external cost is the optional tagging (< $1).

## 8. Decisions needed from you (with my recommendation)

| # | Question | Recommendation |
|---|---|---|
| 1 | Which English goes into the embedded text? | **Both.** CarakaOnline is the main text and WisdomLib is added as "Alternative translation". Two phrasings improve search, and the extra cost is about $0.08. |
| 2 | Where do chunks break? | **At the book's section headings**, packed by word count, instead of the plan's LLM topic detection. It is free, deterministic and uses the authors' own structure. |
| 3 | Topic tags | **The dictionary layer now**, with GPT-4o-mini added later when the API key is ready |
| 4 | Where numbering disagrees | **CarakaOnline numbering** (the plan's rule), with WisdomLib's label kept in `english_alt` |
| 5 | Commentary | **Skip for now.** It would need a new scrape of CarakaOnline's commentary sections, which can be a later task. |

## 9. Risks

| Risk | Mitigation |
|---|---|
| WisdomLib English attached to the wrong passage in chapters that drift | agreement score for each chapter, `alignment: doubtful` flags, a review list; multi-verse chunks absorb ±1 shifts |
| Very long passages give poor embeddings | split at sentences, keeping the full citation |
| Near-duplicate chunks from overlap | overlap only inside one section |
| Tag noise from the LLM | a controlled vocabulary, JSON validation, cached and reviewable output |

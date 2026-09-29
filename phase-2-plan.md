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

## 3. Step 3: Chunk (`processing/chunk.py`), verse chunks and commentary chunks, linked

Measured on the merged data (2026-09-22). There are 4,575 verse passages, with a
median of 49 English words (90% ≤ 169, 46 over 450, 2,690 under 60), and 1,697
commentary pieces, with a median of 130 words (174 over 450, 395 under 60).
CarakaOnline's section headings are very fine-grained: 3,034 heading changes
in 4,575 passages. So a heading ends a chunk only once the chunk is big enough.

### 3a. Verse chunks (`chunk_type: "verse"`)

| Rule | Value | Why |
|---|---|---|
| Unit | a merged passage, never split unless it is over 450 words | keeps Sanskrit and its translations together |
| Packing | consecutive passages of one chapter (and one quarter in Chikitsasthana 1–2) | a chunk never crosses a chapter or quarter |
| Break | once the chunk has **≥ 150** words, at the next heading change; always before it would pass **350** | simulated: about 1,650 chunks, median 207 words |
| Hard maximum | 450 words (primary English) | both translations stay well under the embedding limit |
| Tiny tail | a last chunk under 60 words joins the one before it | no fragment chunks |
| Overlap | when a chunk breaks for size **inside one heading**, the next one repeats its last passage, if that passage is ≤ 120 words | context across the break, without duplicating long text |
| Long passage (> 450) | split at sentence ends into parts `k/n`. The WisdomLib English is cut in the same proportion. Each part keeps the full verse range and Sanskrit | 46 passages |

`embedding_text`: `Charaka Samhita, <Sthana>, Chapter N: <title> — Verses a-b` +
`Section: <headings>` + the CarakaOnline English + `Alternative translation:` + the WisdomLib English.

### 3b. Commentary chunks (`chunk_type: "commentary"`)

| Rule | Value |
|---|---|
| Unit | a commentary piece (one sub-topic, with its heading path) |
| Packing | consecutive pieces of the **same section kind** (Introduction / Tattva / Vidhi / research) until ≥ 150 words, never past 350. Different kinds never mix |
| Long piece (> 450) | split at its own lines (paragraphs, list items), then at sentences |
| Label | `commentary_source: "carakaonline_modern"` on every chunk. Chakrapani will later have his own source name and his own chunks |

`embedding_text`: `Charaka Samhita, <Sthana>, Chapter N: <title> — Commentary
(<section>, CarakaSamhitaOnline)` + `Topic: <headings>` + `Explains verses: …` + text.

### 3c. Linking verse ↔ commentary (the grouping)

Every link records **how** it was made:

1. **`explicit`**: the commentary names the verse (`[9-13]`, `[verse 14]`, or
   `Cha.Sa. Sutra Sthana 13/9`, all already verified in Phase 1). This links to
   every verse chunk holding one of those verses.
2. **`cites`**: a citation of **another** chapter (`Cha.Sa. Sutra Sthana 20/8`).
   It resolves to that chapter's verse chunk and is stored apart from
   "explains". Citations that don't resolve (the commentary's own mistakes) are dropped.
3. **`topic`**: 85% of the commentary names no verse. Each commentary chunk is
   compared by distinctive-word similarity with the verse chunks of **its own
   chapter**. The best match becomes a link only if its score passes a
   threshold and clearly beats the second best. The threshold is **measured,
   not guessed**: the explicit links are the answer key, and it is set where
   topic links agree with them at least 80% of the time. The measured
   precision goes in the report.

Links go both ways. A commentary chunk has `explains_chunk_ids` and `cites_chunk_ids`; a verse
chunk has `commentary_chunk_ids`. Each carries its link type, so retrieval can
trust `explicit` more than `topic`. In Chikitsasthana 1–2 a bare `[12]` could be
any of four quarters, so there it is not used as an explicit link (none occur).

### 3d. Checks (in `chunk.py`, failing loudly)

- Every merged passage is in at least one verse chunk. Every commentary piece
  is in at least one commentary chunk, and **no text is lost**: the chunk
  English letters equal the source letters, apart from the known overlap.
- No chunk crosses a chapter or quarter. Sizes are within the bounds (parts of
  long passages excepted).
- `chunk_id` values are unique, and every link points to an existing chunk.
- The `embedding_text` estimate stays under 8,000 tokens.

Output: `data/processed/chunks/all_chunks.json` and
`data/processed/reports/chunk_stats.json` (counts, sizes, links by type, topic-link precision).

### 3e. Status (2026-09-22): done

`python processing/chunk.py` gives **3,137 chunks**, and every check passes:

| | Result |
|---|---|
| Verse chunks | 1,648. Median 213 words (10% ≤ 153, 90% ≤ 337). Parts of long passages end at a line or sentence end; 109 chunks repeat a short passage across a break |
| Commentary chunks | 1,488: Introduction, Tattva, Vidhi and research, never mixed. Median 253 words. 18 are under 60 words because they are whole, short sections; they are kept |
| Meaning kept together | A chunk never ends on something that announces what follows ("replied as follows.", "explained to you:", a label line such as "Gudagata vata:"), and never starts with a continuation ("And we see…", "Moreover…"). The hard limit still applies (`ANNOUNCES_RE`, `CONTINUES_RE`). Checked: 0 boundaries cut a thought. The only chunk ending in ":" is the last verse of Kalpasthana 7 ("Colophon:") |
| No verse split | every passage is in a chunk; a passage is in two chunks only when it is a long one cut into parts (46) or a short one repeated on purpose (109); no verse number is in two passages |
| Commentary → verse links | 537 explicit and 355 topic; 631 commentary chunks are linked to verse chunks, and 540 verse chunks have commentary. The rest are linked at chapter level only and can still be found by search. **No link is a guess**: topic links need 90% measured precision (thresholds score ≥ 0.21, lead ≥ 0.08, measured on 276 explicit links) |
| Cross-chapter citations | commentary chunks citing other chapters' verse chunks (`cites`) |
| Embedding size | about 1.69M tokens, at most about 1,700 in one chunk (limit 8,000). About $0.22 with text-embedding-3-large |
| No text lost | verse English letters equal the passages plus the repeated overlaps; commentary letters equal the pieces |

Tests: `tests/test_chunk.py`.

## 4. Step 4: Topic tags (`processing/vocab.py`, `processing/tag_topics.py`)

### 4a. What the data gives us (measured 2026-09-29)

CarakaOnline's translation glosses its Sanskrit: "jwara (fever)", "pippali
(Piper longum)". Over the chunks there are **13,721 such term–meaning
pairs**, so the vocabulary is **built from our own text**, not typed from memory.

- **1,010 terms are glossed with a Latin plant name** → they are herbs, found automatically.
- 771 terms are glossed in 5 or more chunks; 315 in 10 or more.
- A 200-term vocabulary appears in **99%** of chunks, a 400-term one in 100%.
- But one chunk can name 30 herbs, so matching every term gives noisy tags.

### 4b. Two fields, because they answer different questions

| Field | Made by | What it holds | Use |
|---|---|---|---|
| `mentions` | dictionary matching (free, deterministic) | **every** vocabulary term the chunk names, by category: dosha, taste, disease, therapy, body, herb, concept | filters ("show chunks naming haritaki"), analytics, an audit trail |
| `topic_tags` | GPT-4o-mini | the **3-8 main topics** of the chunk, from the controlled list (plus at most 2 new ones) | browsing, showing a chunk's subject, boosting search |

Both are **kept out of `embedding_text`** and stored as their own fields, so they
can be added, corrected or re-generated **without re-embedding**.

### 4c. Building the vocabulary (`processing/vocab.py` → `processing/vocab.json`)

1. Harvest every "term (gloss)" pair from the merged text and the commentary.
2. Categorise: a Latin plant gloss ⇒ **herb**; a term in the curated seed list ⇒
   its category (dosha, taste, dhatu, mala, srotas, agni, therapy, disease,
   body, concept, life stage, diet); anything else stays a **candidate** for review.
3. Keep a term when it is in the seed list, or is a herb, or is glossed in at
   least 5 chunks. English words that slip in ("body", "factors") are dropped by
   a stop list.
4. Each entry: canonical Sanskrit tag, English meaning, category, spelling
   variants (jwara / jvara, shwasa / svasa), and how many chunks name it.
5. `vocab.json` is committed and editable by hand; re-running never overwrites a
   hand-made change (a `reviewed` flag).

### 4d. Dictionary tagging

Match every vocabulary entry (canonical form, variants, English meaning) in the
chunk's English, its alternative translation and its headings. Store them in
`mentions` by category, with the chapter title's disease or subject added as a
chapter-level tag. This is exact, repeatable and free.

### 4e. LLM tagging (GPT-4o-mini, `OPENAI_API_KEY` from `.env`)

For each chunk: the header, the text (up to 400 words) and the allowed tag list;
it returns a JSON array of 3-8 tags, preferring the list, with at most 2 new
lowercase tags allowed. Answers are validated (lowercase, length, known or new),
cached by model and text hash (so a re-run is free), and the run is resumable.
Cost estimate: about 1.9M input tokens ⇒ **about $0.35** (about half that through
the Batch API). A sample of 30 chunks is run first, with its cost and quality
shown, before the full run.

Report: `data/processed/reports/topic_tags_summary.json` — tag frequencies, how
many chunks got tags, new tags the model proposed (for review), and the cost.

### 4f. Status (2026-09-28): done

`python processing/vocab.py` then `python processing/tag_topics.py --llm`.

| | Result |
|---|---|
| Vocabulary | **1,210 entries**, 201 meanings reviewed one by one, 1,203 found in the text: 716 herbs, 105 diseases (plus the ones the model showed were missing: sthaulya, gridhrasi, kshatakshina, pradara, karshya), 105 concepts, 76 therapies, 51 diet, 42 quality, 37 body, and doshas, tastes, dhatus, srotas, agni, seasons. **0 candidates left** — all 184 reviewed, 163 marked `reviewed` |
| `mentions` | median **13** per chunk (90% ≤ 31, max 116; 48,668 in total). By category: concept 2,567 chunks, disease 2,220, therapy 1,864, dosha 1,862, herb 1,325, quality 1,229, body 1,009, diet 973, dhatu 905, taste 714, agni 535, mala 323, season 232, srotas 114. 25 chunks name no known term (philosophy, ethics, debate) |
| `topic_tags` | **all 3,137** chunks, 1 to 8 each (most have 5). 1,763 distinct tags. Most common: vata 715, dosha 590, kapha 517, pitta 436, agni 282, basti 275, jwara 245 |
| Cost | **about $0.66** in total for 3,137 chunks with GPT-4o-mini, re-tagging included |
| Where they live | `mentions` and `topic_tags` on each chunk, **not** in `embedding_text`: they can be regenerated at any time without re-embedding |

Learned while running it:
- The API answers **429 Too Many Requests** when asked too fast. The run now waits
  (honouring `retry-after`, then 4s, 8s, 16s…), uses 4 parallel requests, saves the
  cache every 100 answers and keeps what it has if it stops. A re-run resumes free.
- The model's own suggestions were the best guide to what the vocabulary lacked.
  Its English proposals are folded into our terms by `ALIASES` ("purgation" →
  virechana, "obesity" → sthaulya), and diacritics are folded too ("kuṣṭha" → kushtha).
  A new alias takes effect on a plain re-run, without asking the model again.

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

## 10. Pending tasks (to add later)

| # | Task | State | How |
|---|---|---|---|
| 1 | **Topic links** between commentary and verses | Built but **off** (`TOPIC_LINKS = False` in `chunk.py`). About 90% precise, so about 1 in 10 would be loosely related | Switch on, or improve first (for example, confirm each link with an LLM), then re-run `chunk.py` |
| 2 | **Topic tags** (step 4) | Not started | §4: a free dictionary layer, then optional GPT-4o-mini |
| 3 | **Chakrapani's *Ayurveda Dipika*** | Not started | A new source with its own `commentary_source`, never merged with the modern commentary (commentary-plan.md §4a) |

Production uses only certain links: 537 explicit commentary → verse links.

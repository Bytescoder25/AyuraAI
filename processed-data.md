# Processed Data — Phase 2, complete reference

Phase 1 collected the text ([data-scrape.md](data-scrape.md)). **Phase 2 turns it
into search-ready chunks.** This document describes everything in
`data/processed/`: every file, every field, the rules that produced it, the
checks it passed, and what is still open — so a developer or another LLM can use
it **without reading the code**.

- Phase 2 status: **complete** (merge → chunk → tags), verified 2026-09-28
- Code: [processing/](processing/) · Tests: [tests/](tests/) · Plan and decisions: [phase-2-plan.md](phase-2-plan.md)
- Next: Phase 3, embedding and the database ([project-plan.md](project-plan.md) §5)

---

## 1. Summary

| | |
|---|---|
| Merged chapters | **120** files, `data/processed/merged/` |
| Passages (a verse, or verses the sources group together) | **4,575** |
| Verses covered | **9,542**, every one with English **and** Sanskrit |
| Chunks for search | **3,137** — 1,648 verse, 1,488 commentary, 1 note (`data/processed/chunks/all_chunks.json`, 26 MB) |
| Closing lines (colophons) | **220** in `data/processed/chunks/closing_lines.json` — stored and shown when browsing, never embedded |
| Commentary → verse links | **537**, all `explicit` (the commentary names the verse) |
| Tags | `mentions` on 3,111 chunks (median 12), `topic_tags` on all 3,137, **96.9% accurate** when measured |
| Embedding size | about **1.69M tokens** (about $0.22 with text-embedding-3-large) |
| Tests | **198 pass** |
| Checks | every one passes: no text lost, no verse split, every link resolves |

Everything here is rebuilt from `data/raw/` by three commands, in order:

```bash
.venv/bin/python processing/merge.py              # 120 merged chapters
.venv/bin/python processing/chunk.py              # chunks, verse ↔ commentary links
.venv/bin/python processing/vocab.py              # vocabulary (only when it changed)
.venv/bin/python processing/tag_topics.py --llm   # mentions (free) + topics (GPT-4o-mini)
```

`chunk.py` carries the tags of unchanged chunks over from the previous run, so
re-running it never throws away paid work. `tag_topics.py` caches every answer
(`data/processed/tag_cache.json`), so a re-run is free unless a chunk's text or
the vocabulary changed.

---

## 2. `data/processed/merged/<sthana>_chNN.json` — the sources joined

One file per chapter. Verses are matched **by overlapping ranges**, never by
equal numbers, because the sources group verses differently (CarakaOnline has
one entry for "3-4" where WisdomLib has "3" and "4").

```json
{
  "sthana": "Sutrasthana", "sthana_number": 1, "chapter_number": 13,
  "chapter_slug": "sutrasthana_ch13",
  "chapter_title_english": "Oleation therapies",
  "chapter_title_english_alt": "The Oleation Procedure (sneha)",
  "chapter_title_sanskrit": "Snehadhyaya",
  "quarters": null,
  "sources": {"carakaonline": "<url>", "wisdomlib": "<url>", "wisdomlib_pages": [...],
              "niimh": null, "manual": false},
  "source_version": "73e5655",
  "passages": [ { ...passage... } ],
  "closing_lines": [ {"source": "...", "kind": "colophon", "pada": null,
                      "label": "13", "sanskrit": "...", "english": "..."} ],
  "merge_stats": { ... }
}
```

### A passage

| Field | Meaning |
|---|---|
| `passage_id` | `sutrasthana_ch13_v009-012`, with `_p2` before `_v` in a chapter of quarters |
| `pada` | quarter 1–4, only in Chikitsasthana 1 and 2; otherwise `null` |
| `verse_start`, `verse_end`, `verse_label` | the verses it covers ("9-12") |
| `section` | the heading above it on the source page |
| `sanskrit` | Devanagari, one line per half-verse, markers standardised to `॥N॥` / `।` |
| `transliteration` | ISO 15919. `transliteration_generated` says it was made from the Devanagari (the site's was missing, ASCII-only or incomplete) |
| `english` + `english_source` | CarakaOnline's translation (the plan's rule: the more scholarly one), or WisdomLib's where CarakaOnline has none |
| `english_alt` + `english_alt_source` | WisdomLib's translation, where both exist |
| `sanskrit_source` | `carakaonline`, `niimh`, `manual`, or a combination |
| `source_labels` | what each source called these verses, e.g. `{"carakaonline": ["9-12"], "wisdomlib": ["9-10", "11", "12"]}` |
| `alignment` | `ok`, `single_translation`, `too_short_to_check`, or `doubtful` (**0 are doubtful**) |
| `notes` | anything carried from Phase 1: a repaired label, a NIIMH fill, a hand decision, an edition difference |
| `word_count` | words of `english` |

**Numbers:** 4,575 passages, 9,542 verses, 4,566 with both translations, **0
without English, 0 without Sanskrit**. 369,618 words of primary English and
370,522 of the alternative.

**Edition differences.** The editions split a few verses differently (WisdomLib's
"90½" is the start of CarakaOnline's 91). Before grouping, a WisdomLib verse
whose text clearly matches the CarakaOnline verse next to it is placed with that
verse: **22 verses**, each noted on its passage and listed in
`reports/merge_report.json`. `data/raw/` keeps WisdomLib's own numbering, which
is right for its edition.

---

## 3. `data/processed/chunks/all_chunks.json` — what the search will hold

One list of **3,137** chunks. Three kinds, told apart by `chunk_type`: verse, commentary,
and one `note` (§3.5).

### 3.1 A verse chunk (1,648)

Consecutive passages of one chapter (and one quarter), packed by English word
count: a heading ends a chunk once it has 150 words, and a chunk always ends
before 350 (hard limit 450).

```json
{
  "chunk_id": "sutrasthana_ch13_v009-012",
  "chunk_type": "verse",
  "sthana": "Sutrasthana", "sthana_number": 1, "chapter_number": 13, "pada": null,
  "chapter_title": "Oleation therapies", "chapter_title_sanskrit": "Snehadhyaya",
  "section": "Sources of lipids", "sections": ["Sources of lipids", "Oils"],
  "verse_range": "9-12", "verse_start": 9, "verse_end": 12, "part": null,
  "citation": "Charaka Samhita, Sutrasthana 13.9-12",
  "passage_ids": ["sutrasthana_ch13_v009-010", "sutrasthana_ch13_v011-012"],
  "overlap_passage_id": null,
  "embedding_text": "Charaka Samhita, Sutrasthana, Chapter 13: ... — Verses 9-12\nSection: ...\n\n<English>\n\nAlternative translation: <English>",
  "english_text": "...", "english_alt_text": "...",
  "sanskrit_text": "...", "transliteration": "...",
  "english_sources": ["carakaonline"], "sanskrit_sources": ["carakaonline"],
  "commentary": null,
  "commentary_links": [{"chunk_id": "sutrasthana_ch13_com_vidhi_vimarsha_005", "link": "explicit"}],
  "mentions": {"dosha": ["kapha", "pitta", "vata"], "herb": ["bilva", "tila"], "therapy": ["snehana"]},
  "topic_tags": ["snehana", "sneha", "tila"],
  "source": "charaka_samhita", "source_version": "73e5655", "source_urls": ["...", "..."],
  "word_count": 194, "embedding_tokens_est": 520, "language": "english"
}
```

- **A verse is never split.** A passage appears in two chunks only when it is
  longer than 450 words and cut into `part`s (113 chunks), or when a short
  passage is repeated across a break for context (107 chunks,
  `overlap_passage_id`). Sizes: median 213 words, 10% ≤ 153, 90% ≤ 337.
- **The meaning is not cut.** A chunk never ends on something announcing what
  follows ("replied as follows.", "Gudagata vata:") and never starts with a
  continuation ("And we see…"). Long tables are cut at row ends.
- `citation` is what the agent shows a user: `Chikitsasthana 1.2.15-18` means
  chapter 1, quarter 2, verses 15-18.

### 3.2 A commentary chunk (1,488)

CarakaOnline's **modern** commentary, packed the same way, never mixing section
kinds.

| Field | Meaning |
|---|---|
| `chunk_id` | `sutrasthana_ch13_com_vidhi_vimarsha_005` |
| `commentary_source` | `carakaonline_modern`. Chakrapani will be `chakrapani_ayurveda_dipika`, in its own chunks, never merged (commentary-plan.md §4a) |
| `section` | `introduction`, `tattva_vimarsha`, `vidhi_vimarsha`, `summary`, `research` |
| `headings` | the heading path on the page ("Vidhi Vimarsha (Applied Inferences) › Dose of sneha") |
| `piece_orders` | which commentary pieces it holds |
| `verse_refs` | verses of this chapter the commentary names ("[9-13]") |
| `charaka_refs` | every Charaka citation it makes, including other chapters |
| `explains` | verse chunks it explains, each with `link`: `explicit` |
| `cites` | verse chunks of **other** chapters it cites (190 chunks) |
| `english_text`, `embedding_text`, `mentions`, `topic_tags`, … | as for a verse chunk |

Sizes: median 253 words. 18 chunks are under 60 words because they are whole,
short sections (a one-bullet Tattva Vimarsha), kept rather than mixed with another kind.

### 3.3 How verse and commentary are grouped

| Link | Count | Rule |
|---|---|---|
| `explicit` | **537** | The commentary names the verse: "[9-13]", "[verse 14]" or "Cha.Sa. Sutra Sthana 13/9". Verified in Phase 1 against the chapter's real verse numbers |
| `cites` | 190 chunks | A citation of another chapter, resolved to that chapter's verse chunk |
| `topic` | **off** | Text-similarity links exist in the code (`TOPIC_LINKS = False`) but are not used: about 1 in 10 would be loosely related. Pending task |

Links go both ways: **359 verse chunks** carry `commentary_links`. The other
1,212 commentary chunks are tied to their chapter only and are still found by
search.

### 3.4 `data/processed/chunks/closing_lines.json` — the colophons

Every chapter (and every quarter) ends with a line such as "Thus, in the Section
on Therapeutics in the treatise compiled by Agnivesha and revised by Caraka, the
third chapter ends". There are **220**, 75 of them with Sanskrit.

They are **not chunked**: they teach nothing and would only pollute search
results. They are still part of the book, so each is exported with
`closing_line_id`, its chapter and quarter, `kind` (colophon or heading), the
website's `label`, `sanskrit`, `english`, `source` and a `citation`. Store them
for browsing a chapter; do not embed them.

### 3.5 `note` chunks (1)

Not every line in that position is a closing formula. One is an editor's note
carrying real instruction — Kalpasthana 4, after verse 6, on when and where to
gather *dhamargava* fruit and how to store it, credited to the Bhela Samhita. A
line like that would be lost to search if it were only stored, so it becomes a
chunk of its own: `chunk_type: "note"`, the same fields as a verse chunk, tagged
and embedded like any other text, with `about_verses` naming the verse chunk it
follows (`kalpasthana_ch04_v001-010`).

`verify_processed.py` fails if a `note` line ever ends up in `closing_lines.json`
instead, so a future re-scrape cannot quietly bury content there again.

---

## 4. Tags: `mentions` and `topic_tags`

Both live on the chunk and **not** inside `embedding_text`, so they can be
rebuilt at any time **without re-embedding**.

### 4.1 `processing/vocab.json` — the vocabulary

Built from our own text: the translation glosses its Sanskrit as it goes ("jwara
(fever)", "pippali (Piper longum)"), which gave about 13,700 term–meaning pairs.

| Field | Meaning |
|---|---|
| `tag` | the canonical term, e.g. `jwara` |
| `category` | `dosha`, `taste`, `quality`, `dhatu`, `mala`, `srotas`, `agni`, `therapy`, `disease`, `body`, `concept`, `season`, `diet`, `herb`, or `candidate` |
| `english` | its meaning ("fever"), or the Latin name for a herb |
| `variants` | other spellings (jvara, jwaras) |
| `chunks` | how many chunks name it |
| `from` | `seed`, `curated`, `latin gloss`, `glossed often` |
| `reviewed` | a hand-edited entry; **a rebuild never overwrites it** |

**1,242 entries**, 1,236 of them actually found in the text: 716 herbs (recognised
by their Latin names), 105 diseases, 105 concepts, 76 therapies, 51 diet terms, 42
qualities, 37 body terms, and the classical categories (dosha 20, srotas 14, dhatu
12, agni 11, season 9, taste 7, mala 5). **No `candidate` entries are left** — all
184 were reviewed and either given a category or dropped. **201 entries carry
`reviewed: true`**: the 184 candidates, plus the 4 meanings found to be wrong and
the 37 whose meaning does most of their matching (§4.2), all recorded in
`processing/vocab_review.json`.

### 4.2 `mentions` — everything the chunk names

Exact, free, repeatable: every vocabulary term found in the chunk's English, the
alternative translation, the chapter title and the headings, grouped by
category. Median **12** per chunk (46,880 in total). By
category, the number of chunks: concept 2,567, disease 2,220, therapy 1,864,
dosha 1,862, herb 1,325, quality 1,229, body 1,009, diet 973, dhatu 905, taste
714, agni 535, mala 323, season 232, srotas 114. **26** chunks name no known term
(philosophy, ethics, the chapters on debate).

A term is matched by its own spellings **and by its English meaning**, because the
translation often uses the English word ("skin" finds *twacha*). That makes a wrong
meaning a tagging bug: *agnimandya* was glossed "power", which tagged 316 chunks
that merely said "power". Every meaning that carries 3% of the chunks or more has
now been read and recorded, and `verify_processed.py` fails if a new one appears
unreviewed. They were checked **against the book's own parenthetical glosses**
rather than from memory: of the 56, **53 are confirmed by the text itself**
("hridya (cardiac tonic)", "vishamashana (irregular diet)"), and the other three
(*chesta* activity, *upakrama* line of treatment, *vataja* caused by vata) the text
never glosses. Meanings matched in more than 15% of chunks are never used at all, so
*shareera* ("body", 48%) is only ever found by its Sanskrit spellings.

Three rules keep a match from landing on the wrong word. Each was added after a
real mistake, and `verify_processed.py` enforces all three:

1. **A spelling variant may not be another entry's headword, nor a form two
   entries both claim.** The ri/ru rule is right for *brihati*/*bruhati* but also
   turns *purisha* (faeces) into *purusha* (the person) — 74 chunks were tagged
   with the wrong word.
2. **An English meaning two entries both claim is used for neither.** *shopha* and
   *shvayathu* both mean swelling, and "swelling" cannot say which is meant.
3. **A meaning found in more than 15% of chunks is never used**, and plain English
   words (body, world, heart, swelling …) are blocked outright, so a term is then
   found only by its Sanskrit spellings.

Use it for filters ("chunks naming haritaki"), for analytics, and as an audit trail.

### 4.3 `topic_tags` — what the chunk is mainly about

GPT-4o-mini picks 3 to 8 subjects from the terms the chunk mentions, and may add
at most 2 of its own (5 where the chunk names no known term). **All 3,137**
chunks are tagged (1 to 8 each, median 5), 1,763 distinct tags, most common vata
715, dosha 590, kapha 517, pitta 436, agni 282, basti 275, jwara 245.

- **90.4%** of the 15,928 tags are terms the chunk itself mentions and **92.5%**
  exist in the vocabulary; the rest are words the model added (jivaniya, mental
  health). Measured against a second pass, the model's own words were **100%**
  correct and inferred tags **98.4%** — the softest-looking tags are the best ones
  (`reports/tag_accuracy.json`).
- English or diacritic forms are folded into our terms by `ALIASES`
  ("purgation" → virechana, "obesity" → sthaulya, "kuṣṭha" → kushtha). A new
  alias takes effect on a plain re-run, without asking the model again.
- Generic words (disease, therapy, treatment, pain …) are rejected.
- Total cost so far: **about $1.10** for 3,137 chunks, including every re-tagging
  the vocabulary corrections of 2026-09-29 and 2026-09-30 made necessary, the
  accuracy measurement and the linking experiment.

---

## 5. Reports in `data/processed/reports/`

| File | What it holds |
|---|---|
| `merge_report.json` | per chapter: passages, both-translation counts, the 22 realigned verses, agreement score, doubtful passages (none) |
| `chunk_stats.json` | chunk counts and sizes, links by type, the measured topic-link thresholds, embedding tokens, problems (none) |
| `topic_tags_summary.json` | vocabulary size, mentions per chunk and per category, the most common tags, tags never matched, and the model's cost and its proposed new tags |

---

## 6. What was checked (2026-09-29)

Run again with the scripts' own checks (`chunk.py` fails loudly) and with
`processing/verify_processed.py`, an independent pass that recomputes everything
from `data/processed` and `data/raw` with its own code (50 checks across data,
chunk and tag level, exit 1 on any failure) — re-run it after any change to the
pipeline. The whole pipeline is also **reproducible**: `merge.py`, `chunk.py` and
`tag_topics.py` re-run to byte-identical files and no API spend.

| Check | Result |
|---|---|
| Every passage in a chunk; every commentary piece in a chunk | ✅ |
| No English lost: verse letters = passages + repeated overlaps; commentary letters = pieces | ✅ 3,824,460 and 1,942,586 |
| Every chunk's Sanskrit comes from its own passages, and no passage's Sanskrit is missing | ✅ |
| Verse range, quarter and citation match the passages | ✅ |
| `embedding_text` holds the chunk's English; tags are not in it | ✅ |
| Chunk ids unique | ✅ |
| Every `explicit` link covers a verse the commentary names, and the back link exists | ✅ |
| Every cross-chapter citation resolves to the right chapter and verse | ✅ |
| Every `mentions` tag exists in the vocabulary, with that category, and really occurs in the text | ✅ |
| No generic, long or upper-case topic tags; at most 8 per chunk | ✅ |
| All 220 closing lines exported, and the 1 note line became a chunk instead | ✅ |
| Closing-line text found verbatim in the raw pages; no raw colophon lost | ✅ |
| Note letters conserved into its chunk; every chunk has topic tags | ✅ 453 letters |
| **Data level:** per chapter and per source, every letter of every raw page is in a passage or a closing line | ✅ 120/120 chapters |
| **Data level:** Devanagari conserved per chapter; Sanskrit NFC; no HTML, edit links or ASCII pipes left | ✅ |
| **Data level:** passages in verse order, no range twice, no gap in 1..max, transliteration matches its Sanskrit | ✅ |
| **Chunk level:** every verse number of every chapter is in a chunk; citations unique | ✅ |
| **Tag level:** no spelling variant is another entry's headword or a form two entries claim | ✅ after the fix |
| **Tag level:** no headword sits in a chunk's text without a `mentions` entry (false negatives) | ✅ |
| **Tag level:** no term mentioned in more than 40% of chunks; tags answered for the current chunk | ✅ |
| **Tag level:** every meaning that tags 3% of the chunks or more has been reviewed | ✅ 56 entries |

---

## 7. Known limits and pending tasks

1. **Commentary is linked to its chapter, not its verse, in 1,212 of 1,488 cases.**
   Two methods were built and measured against the 537 links the commentary states
   outright: text similarity reached 90% precision, and asking the model verse by
   verse (`link_commentary.py`) reached **70.9%** — 85% at best when the answers
   are read by hand. A citation may not be wrong one time in seven, so **neither is
   used**. The experiment is kept, cached and re-runnable; a stronger model or a
   human pass over the 326 proposed links would settle it.
2. **Chakrapani's *Ayurveda Dipika*** is not collected. It will be its own
   `commentary_source`, in its own chunks, never merged with the modern
   commentary (commentary-plan.md §4a).
3. **Translations are not expert-checked.** The text is complete and attached to
   the right verse; whether a translation is faithful needs an Ayurveda expert.
4. **25 chunks name no vocabulary term** (philosophy, ethics, the chapters on
   debate). Every chunk does have topic tags, and search finds them either way.
5. **Tags and links are metadata.** They may be regenerated after embedding; the
   embedded text does not contain them.

---

## 7a. Two small things found in the final audit (2026-09-30)

- **110 passages (2.4%) carry their verse number twice**, once mid-line and once at
  the end, because CarakaOnline prints the marker where the half-verse ends. The
  English for such a half-line sometimes sits with the *previous* passage
  (Kalpasthana 4.9 is the clearest case: its first half-line is translated inside
  verses 7-8). Nothing is missing — the Sanskrit-to-English letter ratio of those
  passages is exactly the corpus median, 0.54 — but a reader of one verse may see
  a Sanskrit line whose translation is next door.
- **NIIMH cross-check: 29 of 30 sampled shlokas match** the government edition
  letter for letter. The one flagged (Kalpasthana 4.9) is this same half-verse
  boundary, not a scraping fault.

---

## 8. Gotchas for whoever continues

- **Run the steps in order.** `merge.py` reads `data/raw/`, `chunk.py` reads the
  merged files, `tag_topics.py` reads the chunks. Each step rewrites its own output.
- **Re-running `chunk.py` keeps tags** for chunks whose text is unchanged; a
  changed chunk loses its tags and `tag_topics.py --llm` re-tags it (free if the
  text and vocabulary are unchanged, because of the cache).
- **`tag_topics.py` also re-asks a chunk whose mentions changed**, even if it
  still has tags: the answer is cached under a hash of the exact prompt, so a
  vocabulary change makes the kept tags stale and they are replaced
  (`answered_for_this_version`). `verify_processed.py` fails while any chunk still
  holds tags answered for an older version of itself.
- **A wrong English meaning is a tagging bug, not a cosmetic one**: meanings are
  matched against the translation, so *agnimandya* glossed "power" tagged 316
  chunks. `verify_processed.py` fails if any meaning carrying 3% of the chunks or
  more is not marked `reviewed`. Record the fix in `vocab_review.json`, never by
  editing `vocab.json` (it is rebuilt).
- **A spelling variant may never be another entry's headword, nor a form two
  entries both claim.** `vocab.py`'s ri/ru rule is right for brihati/bruhati but
  also turns *purisha* (faeces) into *purusha* (the person); the guard in `build()`
  drops such forms from both entries. It fixed 74 mis-tagged chunks.
- **Typos on the source pages are corrected in `clean.py`'s `SOURCE_TYPOS`**
  (one so far: wisdomlib's "for <he embryo" in Sharirasthana 8.23) rather than
  edited into `data/raw/`, so a re-scrape cannot undo them and the change stays
  visible in code review.
- `source_version` on every chunk is the commit `data/raw/` was last changed in
  (`73e5655`); `+dirty` means it was built from uncommitted data.
- **`.env` holds `OPENAI_API_KEY`** and is git-ignored. Only `tag_topics.py --llm` uses it.
- Sanskrit markers in `data/processed` are always `॥N॥` and `।`; `data/raw` keeps
  what each site printed.
- A chunk of a quarter chapter (Chikitsasthana 1 and 2) always carries its `pada`;
  a bare verse number there is ambiguous and is never used as a link.

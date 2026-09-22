# CarakaOnline Commentary — implementation plan

**Goal:** add CarakaSamhitaOnline's English commentary to the knowledge base, so
the agent can explain *why* and *how*, not only *what* Charaka says, while
still telling the verse (Charaka's words) apart from the commentary (modern
scholars' interpretation).

**Not in scope:** Chakrapani's *Ayurveda Dipika*. It is pending for later; see
[data-scrape.md](data-scrape.md) §9. The data is shaped now so that it can be
added later **as a separate voice** (§4a).

**Decisions (2026-09-22):** collect Introduction, Tattva Vimarsha, Vidhi
Vimarsha and the research sections. Keep the modern research lines, labelled as
CarakaOnline's modern commentary. Do it now, before chunking.

---

## 1. What is there (measured on the HTTP cache, no website requests)

Every one of the 120 chapter pages has the same sections, as `<h2>` headings:

| Section | Pages | Words | What it is | Take it? |
|---|---|---|---|---|
| Introduction | 120 | 69K | Overview of the chapter, its context and main topics | **Yes** |
| Sanskrit text, Transliteration and English Translation | 120 | ~680K | The verses | Already scraped |
| **Tattva Vimarsha** (Fundamental Principles) | 120 | 42K | A bullet list of the chapter's key principles, often with verse refs `[9-13]` | **Yes** |
| **Vidhi Vimarsha** (Applied Inferences) | 120 | 295K | Detailed practical and clinical discussion: 946 sub-topics under `<h3>` (for example "Dose of sneha", "Indications of oleation"), with a median of 159 words each | **Yes** |
| Research sections (`Researches on Apasmara`, `Knowledge of Jwara`, …) | 4 | 6K | Special topics | **Yes** |
| References, Further reading, Related chapters, Contents | ~120 | 64K | Book lists, links, table of contents | No |

- The verse section has **no commentary mixed in**, so nothing we already
  scraped changes.
- The heading spellings vary ("Vidhi Vimarsha (Applied Inferences )",
  "Vidhi vimarsha", "Tattva Vimarsha(Fundamental Principles)"), so they are matched loosely.
- **Verse references:** the commentary often names the verses it explains
  as `[9-13]` or `[verse 9-11]` (about 270 of them). Other texts are cited as
  `[Ka.Sa.Sutra Sthana. 22/7]`, which is the Kashyapa Samhita, not a Charaka verse.
- **Footnotes:** `<sup class="reference">[8]</sup>` points to the References list.
  In plain text it looks exactly like a verse reference `[8]`, so it must be
  removed **at the HTML level**, before the text is flattened.

Total to add: about **410K words**, roughly as much as the translations themselves.

## 2. Step A — Extract (Phase 1, `carakaonline` spider)

The spider already receives the whole chapter page, so no extra requests are needed.
It can be rebuilt from the cache.

1. After extracting the verses, walk the other `<h2>` sections. Keep Introduction,
   Tattva Vimarsha, Vidhi Vimarsha and the research sections. Skip References,
   Further reading, Related and Contents.
2. Inside a section, split at `<h3>` (and `<h4>`) sub-headings. Each piece keeps
   its `heading` path, for example "Vidhi Vimarsha › Dose of sneha".
3. Text cleaning:
   - remove `<sup class="reference">` footnotes and `[edit | edit source]`
   - keep lists as lines starting with "- "
   - keep tables as `cell | cell` rows (the same as for verses)
   - apply `clean_text` as everywhere else
4. **Verse links:** read `[9-13]`, `[verse 9-11]` and `[9]` inside the text into
   `verse_refs: [{start, end}]`. Only accept numbers that exist in that
   chapter (or quarter). Leave other texts' citations (`Ka.Sa.`, `Su.Sa.`, …)
   as text, not links.
5. Output: **a new folder** `data/raw/carakaonline_commentary/<sthana>_chNN.json`.
   The verse files stay untouched.

```json
{
  "source": "carakasamhitaonline", "kind": "commentary",
  "commentary_source": "carakaonline_modern",
  "sthana": "Sutrasthana", "chapter_number": 13, "url": "...",
  "sections": [
    {"section": "vidhi_vimarsha", "heading": "Vidhi Vimarsha › Dose of sneha",
     "order": 9, "text": "...", "verse_refs": [{"start": 29, "end": 31}],
     "word_count": 212}
  ]
}
```

6. **Checks** (added to `verify_scrape.py`):
   - 120 commentary files exist, each with Introduction, Tattva and Vidhi
   - no HTML and no leftover `[edit` or footnote markers
   - every verse reference falls inside its chapter's verses
   - the word count is in the expected range (about 350K–450K)

## 3. Step B — Chunk (Phase 2, `processing/chunk.py`)

Commentary becomes its **own chunks**, separate from verse chunks, with
`chunk_type: "commentary"`. Verse chunks get `chunk_type: "verse"`.

| Setting | Commentary |
|---|---|
| Unit | one sub-topic (`<h3>` piece) |
| Size | 150–350 words. A long sub-topic (the maximum is 16,705 words) is split at paragraph or list boundaries. A short one (under 60 words) joins the next sub-topic of the same section |
| Chunk id | `sutrasthana_ch13_com_vidhi_009` (chapter, section, order) |
| Source | `commentary_source: "carakaonline_modern"` on every chunk (§4a) |
| Links | `verse_refs` → the ids of the verse chunks it explains, plus the chapter |
| Citation | "CarakaSamhitaOnline commentary, Sutrasthana 13 — Vidhi Vimarsha: Dose of sneha" |

Embedded text:

```
Charaka Samhita, Sutrasthana, Chapter 13: Snehadhyaya — Commentary (Vidhi Vimarsha, applied inferences)
Topic: Dose of sneha
Explains verses: 29-31

<commentary text>
```

The words "Commentary" and "Explains verses" in the embedded text help search
match a question to the right kind of chunk.

**Expected numbers:** about 1,400–1,800 commentary chunks, alongside about
1,600–2,200 verse chunks. The extra embedding cost is about **$0.07**.

## 4. Step C — How the agent uses it (Phase 3–4, for later)

This is noted here so that the data is shaped for it now.

- **Database:** a `chunk_type` column (`verse` / `commentary`) and a
  `linked_chunk_ids` column in the `chunks` table (plan §5.2).
- **Retrieval:** search both kinds. When a verse chunk is found, also bring in
  commentary chunks linked to it (and the other way round), so the LLM gets
  the verse **and** its explanation together.
- **Prompt rule:** "Quote and cite Charaka from verse chunks. Use commentary
  chunks to explain, and say so ('The CarakaSamhitaOnline commentary
  explains…'). Never present commentary as Charaka's words."
- **Citations** in the answer: verse citations first, then the commentary as a
  supporting source.

## 4a. Room for Chakrapani later: separate voices, never merged

The Sanskrit commentary, Chakrapani's *Ayurveda Dipika*, will be added later.
Its explanation of a verse **may differ** from CarakaOnline's modern commentary,
so the two are never treated as one:

- Every commentary record and chunk carries `commentary_source`:
  `carakaonline_modern` now, and `chakrapani_ayurveda_dipika` later.
- The two are kept in **separate files and separate chunks**. They are never
  joined into one text, and never deduplicated against each other.
- Both link to the same verses through `verse_refs`, so for one verse the agent
  can retrieve each commentary on its own.
- Prompt rule for later: when both are found, **present each one separately,
  with its name** ("Chakrapani explains… ; the modern CarakaSamhitaOnline
  commentary adds…"). Where they differ, say so. Never assume they agree.
- Chakrapani needs its own translation step, because it is in Sanskrit. The
  translation must also be labelled as a translation.

## 5. Order of work

**Status (2026-09-22):** steps 1–5 are done. There are 120 files in
`data/raw/carakaonline_commentary/`, the verse data is unchanged (checked by a
diff), and the checks pass. Step 6 comes with Phase 2 chunking.

| # | Task | Result you can check |
|---|---|---|
| 1 | Spider: extract the commentary sections, plus tests | 120 files in `data/raw/carakaonline_commentary/` |
| 2 | Rebuild CarakaOnline from the cache, then run all Phase 1 steps | The verse data is unchanged (checked by a diff) |
| 3 | Checks in `verify_scrape.py` | All pass |
| 4 | Show you 5 random commentary sections next to the website | You confirm the text is clean |
| 5 | `data-scrape.md` updated | The document stays complete |
| 6 | Then Phase 2 step 3 (chunking) handles both kinds | Verse and commentary chunks |

## 6. Risks

| Risk | Handling |
|---|---|
| The commentary includes **modern research claims** (for example "sesame oil could help control blood pressure") | They are labelled as commentary, never as Charaka. The prompt rule above covers this |
| A footnote `[8]` taken for verse 8 | Footnotes are removed at the HTML level; refs are checked against the chapter's verse numbers |
| Very long sub-topics | Split by paragraph |
| Chakrapani and the modern commentary disagreeing later | Separate `commentary_source`, separate chunks, each presented under its own name (§4a) |

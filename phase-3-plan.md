# Phase 3 — embedding and the database

Phase 1 collected the text, Phase 2 cut it into 3,137 chunks and tagged them.
Phase 3 puts all of it into Postgres with embeddings, so Phase 4 can search it.

- What is being loaded: [processed-data.md](processed-data.md)
- How good it is: [data-level.md](data-level.md) — 50 checks, 198 tests, 96.9% tag accuracy
- What people actually ask: [data/questions/user_questions.json](data/questions/user_questions.json) — 500 questions

**Target:** local Postgres **18.6** with **pgvector 0.8.6**, `DATABASE_URL` in `.env`.

---

## 1. What goes in, and what does not

| Stored | Why |
|---|---|
| **3,137 chunks** with their text, citation, tags and embedding | what search returns |
| **4,575 passages** (verse by verse) | so a reader can open a single verse, and chunks can be rebuilt |
| **220 closing lines** | part of the book; shown when browsing, never embedded |
| **537 commentary → verse links** | "this commentary explains that verse" |
| **1,242 vocabulary terms** | filters, synonyms, and the glossary a reader sees |
| **500 questions** | the regression test, from day one |

Not stored: anything derivable (word counts stay as columns because they are cheap,
but nothing is computed in the database that `processing/` already computed).

### The rule that keeps this cheap to change

**Tags, links and synonyms live beside the text, never inside `embedding_text`.**
That is why a wrong tag, a new synonym or a new link costs nothing: only a change
to the *text* of a chunk forces a re-embedding, and that is one chunk at a time.

---

## 2. The embedding

| | |
|---|---|
| Model | `text-embedding-3-large`, 3,072 dimensions |
| What is embedded | `embedding_text` — the header (citation, chapter, verse range) followed by the English, exactly as Phase 2 wrote it |
| Size | 3,137 vectors, about 1.69M tokens |
| Cost | **about $0.22**, once |
| Index | HNSW over `halfvec(3072)` with cosine distance |

**Why halfvec.** pgvector cannot index a 3,072-dimension `vector` (the limit is
2,000), but it can index a `halfvec` up to 4,000. The vector is stored at full
precision and the index is built on a cast, which is the supported recipe. At 3,137
rows an exact scan would also be fast; the index is for when Chakrapani's
commentary doubles the corpus.

**Resumable.** Embeddings are written in batches and a re-run continues where it
stopped, because a rate limit mid-way must not cost the whole $0.22 again. This was
not hypothetical — the coverage test hit exactly that and lost 2,560 chunks of work.

---

## 3. The schema

### The text

| Table | Holds | Key columns |
|---|---|---|
| `chunks` | 3,137 rows | `chunk_id` PK, `chunk_type`, sthana/chapter/pada, `verse_start`/`verse_end`, `citation`, `english_text`, `english_alt_text`, `sanskrit_text`, `transliteration`, `embedding_text`, `embedding vector(3072)`, `topic_tags text[]`, `mentions jsonb`, `word_count`, `source_version`, `search tsvector` |
| `passages` | 4,575 rows | `passage_id` PK, verse range, `english`, `english_alt`, `sanskrit`, `transliteration`, sources |
| `closing_lines` | 220 rows | `closing_line_id` PK, chapter, `kind`, `sanskrit`, `english`, `citation` |
| `chunk_links` | 537 rows | `from_chunk_id`, `to_chunk_id`, `kind` (`explicit` / later `aligned`) |
| `vocabulary` | 1,242 rows | `tag` PK, `category`, `english`, `variants text[]`, `reviewed` |

`chunk_id` is derived from content (`sutrasthana_ch13_v009-011`), so it survives a
rebuild. **Nothing may key off a row number**: saved links, pins and logs must stay
valid when Phase 2 is re-run.

### Learning from real use — built now, used later

| Table | Holds | Why it must exist on day one |
|---|---|---|
| `answers_log` | every question asked, the chunk ids retrieved, the answer, the citations shown, model versions, timestamp | **a complaint cannot be reproduced if it was never logged** |
| `feedback` | a pointer to the answer, what the user said was wrong, triage state, what was done | the complaint queue |
| `synonyms` | `phrase` → `tag`, editable without a deploy | the commonest fix: "licorice" → *yashtimadhu*, "loose motions" → *atisara* |
| `golden_questions` | the 500 questions, plus chunk ids that must be retrieved | regression test and pinned routes in one |

These four are cheap now and painful to retrofit: columns can be added later, but
**history that was never written cannot be recovered**.

---

## 4. Search, when Phase 4 builds it

Hybrid from the start, because the coverage test showed why:

1. **vector similarity** over the embedding — finds meaning;
2. **`tsvector` full text** — finds exact Sanskrit terms a vector may blur;
3. **tag filters** from `topic_tags` and `mentions` — "only chunks naming haritaki".

The five findings from the 500-question test, which Phase 4 must implement:

| # | Finding | Action |
|---|---|---|
| 1 | top 3 passages answered 19%, top 8 answered 28% | retrieve **8–10** |
| 2 | "anxiety", "licorice" missed although the text has them | expand the query through `vocabulary` + `synonyms` first |
| 3 | *shatavari* sits in 77 recipe lists, never "shatavari treats X" | answer herb questions from `mentions`, not similarity |
| 4 | the text writes "liquorice", users type "licorice" | normalise British/American spelling in the query |
| 5 | the test used `text-embedding-3-small` | production uses `-large` |

---

## 5. Order of work

| # | Step | Produces | Check |
|---|---|---|---|
| 1 | `embedding/db_setup.sql` | the tables above | applies twice without error |
| 2 | `embedding/embed.py` | 3,137 vectors, resumable | every chunk has one, 3,072 dims |
| 3 | `embedding/ingest.py` | all rows loaded, idempotent | counts match the JSON files exactly |
| 4 | `embedding/verify_db.py` | independent recheck | text in the database equals text in the files, letter for letter |
| 5 | re-run the 500 questions **against the database** | a comparable coverage number | compared with the 28% measured before |
| 6 | `phase-4-feedback-plan.md` | the loop, written against a system that exists | done |

**Done 2026-10-01.** The files moved into `embedding/` to match project-plan.md §15,
and `chunks` gained `mentions_flat` (every term a chunk names, category flattened)
so retrieval can filter by term in one index lookup — the fix Phase 4 needed.

**Idempotent means:** running ingest twice leaves the same rows, so a reload after a
Phase 2 fix is safe and boring.

---

## 6. What this phase does not do

No API, no search endpoint, no answering. Those are Phases 4 and 5. This phase ends
when the data is in Postgres, verified against the files, and the 500 questions have
been re-run through real database retrieval.

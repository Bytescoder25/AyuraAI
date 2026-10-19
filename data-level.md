# Data level — how faithful the source material is

**This is the source-fidelity record**: how completely and how accurately the text
was collected and chunked, measured on 2026-09-29 from `data/raw/`,
`data/processed/` and `processing/vocab.json`, before embedding. Every number is
computed from the files, not estimated.

It answers a different question from [data-overview.md](data-overview.md), which
describes the **live database and its measured behaviour**. Nothing here changes
unless the text is re-collected or re-chunked; everything there changes when the
code does. The numbers below are the ones nothing since has altered.

- Phase 1 detail: [data-scrape.md](data-scrape.md) · Phase 2 detail: [processed-data.md](processed-data.md)
- Current state and open items: [data-overview.md](data-overview.md) · [next-phase2.md](next-phase2.md)
- **Verdict at the time: ready for production embedding.** Embedding was done on
  2026-10-01; all 3,137 chunks carry a vector.

---

## 1. Data level — 100% complete, 99.7% doubled

| Measure | Result |
|---|---|
| Chapters | **100%** — 120 of 120, all 8 sthanas |
| Verses with English **and** Sanskrit | **100%** — 9,542 of 9,542 |
| Verses with **two** independent English translations | **99.7%** — 9,509 |
| Sanskrit from CarakaOnline itself | **99.96%** — only 2 verses needed NIIMH |
| Text conserved from the source pages, letter by letter | **100%** |
| Verse alignment between the two sources | **100% agree** — 0 doubtful; 87 passages are too short or single-source to judge |
| Uncertain or guessed verse numbers left | **0%** |
| Sanskrit checked against the independent NIIMH edition | **100% of the sample** — 30 of 30, and 20 of 20 before |
| Translation accuracy verified by an expert | **0%** — still true, [next-phase2.md](next-phase2.md) §3 |

Passages (a verse, or verses the sources group together): **4,575**, every one
with both Sanskrit and English.

## 2. Chunk level — 100% covered, 99.3% within size

| Measure | Result |
|---|---|
| Passages placed in a chunk | **100%** — 4,575 |
| Collected text that is either embedded or stored | **100%** — nothing lives only in the merged files |
| Commentary pieces placed in a chunk | **100%** |
| English preserved into the chunks | **100%** |
| Verses split across chunks without a reason | **0%** |
| Chunk boundaries that cut a thought | **0%** of 1,522 |
| Chunks within the 60–450 word range | **99.3%** — the other 21 are whole, short sections |
| Verse chunks with commentary attached | **21.8%** — 359 of 1,648 |
| Commentary chunks tied to a specific verse | **18.5%** — 276 of 1,488; the rest are tied to their chapter and **still searchable** |
| Links that are exact (the commentary names the verse) | **100%** — 537 links; the uncertain kind is switched off |

3,137 chunks: 1,648 verse (median 213 words), 1,488 commentary (median 253) and
1 note, about 1.69M embedding tokens (about $0.22 with text-embedding-3-large).
The 220 closing lines (colophons) are exported separately, to be stored and
browsed but never embedded, so **100% of the collected text reaches the
database** — and everything that teaches something is embedded, including the one
note (Kalpasthana 4.6, gathering dhamargava fruit) that had been filed as a
closing line.

## 3. Tag level — 100% tagged, 89% grounded

| Measure | Result |
|---|---|
| Chunks with topic tags | **100%** — 3,137 of 3,137, 1 to 8 each (median 5) |
| Chunks with dictionary `mentions` | **99.2%** — median 12 terms each, 46,880 in total |
| Vocabulary terms decided | **100%** — 1,242 entries, 0 candidates left, **208** meanings reviewed one by one |
| Topic tags that are terms the chunk really mentions | **90.4%** of 15,928 |
| Topic tags that exist in the vocabulary | **92.5%** — the other 7.5% are words the model added (for example *hanugraha*, jaw stiffness) |
| `mentions` verified to really occur in the chunk text | **100%** |
| **Topic-tag accuracy, measured** | **96.9%** — 506 of 522 tags on 100 random chunks, judged in a second pass |
| Meanings that drive 3% or more of the tagging, reviewed | **100%** — 56 of 56 (4 were wrong and were corrected) |
| **All** meanings confirmed by the book's own glosses, not from memory | **90.7%** — 1,126 of 1,242 agree, 88 the book never glosses, 28 differ and were read one by one |

## 4. What is missing, and what it costs

| # | Gap | Effect | Where |
|---|---|---|---|
| 1 | **The accuracy number is machine-judged** | 96.9% comes from a second model pass, not an expert; the error is always a term named in passing promoted to a subject | `reports/tag_spot_check.md` is ready for a human |
| 2 | **81.5% of commentary is linked to its chapter only** | A verse does not always pull its commentary along; search still finds it. Automatic linking was built and **measured at 70.9% precision**, below the 95% a citation needs, so nothing was written | [next-phase2.md](next-phase2.md) §4 |
| 3 | **Translations not expert-checked** | Wording may be imperfect; the text and its place are correct | [next-phase2.md](next-phase2.md) §3 |
| 4 | **Chakrapani's commentary not collected** | The classical explanation is missing; the modern one is present | [next-phase2.md](next-phase2.md) §5 |
| 5 | **7.5% of topic tags are the model's own words** | Measured at **100% correct** on the sample — the most accurate tags there are | keep as they are |
| 6 | **26 chunks name no vocabulary term** | Philosophy, ethics and debate passages; every chunk still has topic tags, and search finds them | — |

## 4a. The 2026-09-30 audit, in numbers

Six improvements were planned and carried out in order. What each produced:

| # | Step | Result |
|---|---|---|
| 1 | Check every meaning against the book's own glosses | **1,126 of 1,242 agree**; 28 differ and were read one by one — **7 were wrong** and corrected (*pramana* had the general sense "means of knowledge" where Charaka means measure and dosage) |
| 2 | Fix the terms that never match | 1 was a real defect (`yavashakam-` kept a trailing dash — fixed in the harvester); the other 6 are correct by design |
| 3 | Make the unlabelled chunks findable | **29 terms added** (sattvavajaya, svarabheda, the debate terms vada/jalpa/vitanda …), each verified to occur in the text |
| 4 | **Measure tag accuracy** | **96.9%** (506 of 522 tags, 100 random chunks) |
| 5 | Promote the model's recurring words | **24 aliases** (atman → atma, diagnosis → nidana …) and 2 blocked coinages; invented tags fell from 1,452 to 1,188 |
| 6 | Link commentary to verses | Built and **measured at 70.9% precision**, below the 95% a citation needs → **nothing was written**, links stay chapter-level |

Three bugs were found by this audit and fixed: *samana* (a wind) was being merged
with *shamana* (pacifying treatment) by the spelling rules, `loka` was tagging 131
chunks through the ordinary words "the world", and *shopha*/*shvayathu* both
claimed the meaning "swelling". All three now have general rules and tests.

## 4b. Coverage against 500 real questions — **superseded**

This section measured coverage with `text-embedding-3-small` before the search
system existed: 28% fully answered on the top 8 passages, 1.6% finding nothing.

**Those figures have been replaced.** The production retriever uses
`text-embedding-3-large`, the question set has grown to 593, and the current
measurement is [data-overview.md](data-overview.md) §6 — **29.3% yes, 61.7%
partly, 8.9% no**. The one conclusion that survived intact is how to read
"partly": several passages touch the question without one answering it alone,
which is exactly the case a model answers by composing. It is the normal shape of
a classical text meeting a modern question, and three days of retrieval work
moved it very little.

## 5. Feedback, plainly

- The **data layer is as good as these sources allow**: complete, faithful
  letter for letter, cross-checked against a government edition, every verse aligned.
- The **chunk layer is sound**: nothing lost, no verse and no sentence cut, every
  citation correct.
- The **tag layer is good but the least verified**. It is metadata, so a mistake
  degrades browsing rather than answers, and it can be rebuilt at any time
  **without re-embedding**.

**Recommendation at the time: go ahead with Phase 3 (embedding).** That was done
on 2026-10-01. What remains of this verdict: the data layer is still as good as
these sources allow, the chunk layer is still sound, and **the tag layer is still
the least verified** — 96.9% by a second model's judgement, 0% by a scholar's.

## 6. How these numbers were produced

- `scrapers/verify_scrape.py` — the Phase 1 checklist over `data/raw/` (exit 1 on any failure).
- `scrapers/verify_sanskrit_niimh.py --sample 30` — Sanskrit against NIIMH e-Caraka.
- `processing/chunk.py` — fails loudly if a passage is left out, text is lost, a
  chunk crosses a chapter or a link points nowhere; writes `reports/chunk_stats.json`.
- `processing/tag_topics.py` — writes `reports/topic_tags_summary.json`.
- `processing/check_meanings.py` — every meaning against the book's own glosses.
- `processing/measure_tags.py` — the 96.9% accuracy, on a fixed random sample.
- `processing/link_commentary.py` — scores commentary → verse linking before writing.
- Meanings were verified against the sources' own parenthetical glosses
  ("hridya (cardiac tonic)"), which is evidence from the text rather than an
  assistant's recollection; `processing/vocab_review.json` records each decision.
- `processing/verify_processed.py` — the independent second opinion: it reads the
  *written* files and recomputes coverage, letter counts, Sanskrit, chunk
  boundaries, citations, links and tags from `data/raw/` and `data/processed/`
  with its own code, grouped into data, chunk and tag level. **52 checks, all
  passing** as of 2026-10-19 (exit 1 on any failure).
- Reproducibility: `merge.py`, `chunk.py` and `tag_topics.py` re-run to
  byte-identical files with no API spend.
- Tests: **351 pass** as of 2026-10-19 (`.venv/bin/python -m pytest`).

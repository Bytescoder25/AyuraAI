# Phase 4 — search, and learning from what goes wrong

Phase 3 put 3,137 chunks into Postgres with embeddings and built the four tables
that record what happens next. This is how the system gets better after launch
instead of staying frozen.

It is written **after** measuring, not before: everything below is grounded in the
500-question test ([data/questions/user_questions.json](data/questions/user_questions.json)),
which ran against the real database.

---

## 1. Where it stands today, measured

500 everyday-English searches, retrieved from Postgres with
`text-embedding-3-large` and judged passage by passage:

| | Fully answered | Partly | Nothing |
|---|---|---|---|
| numpy, `3-small`, 3 passages | 19% | 78% | 14 |
| numpy, `3-small`, 8 passages | 28% | 71% | 8 |
| **Postgres, `3-large`, 8 passages, hybrid** | **31%** | **69%** | **3 (0.6%)** |

**99.4% of real searches find relevant material.** "Partly" is the normal verdict
for a classical text: several passages touch the question and none answers it
alone, which is exactly the case an LLM answers by composing. Do not read it as
failure — but do not read it as success either: **what matters is answer quality,
and that cannot be measured until Phase 5 exists.**

### The thing that did not work, and why it matters

Expanding the query through the `synonyms` table raised the number of questions
carrying a Sanskrit term from 324 to 350 — **and changed the verdicts not at all**
(31% to 30%, inside the noise).

The *tulsi* case shows why. The query was correctly expanded with *surasa*, yet:

| Route | What it found |
|---|---|
| Embedding of "what is tulsi used for surasa" | unrelated drug tables, score 0.30 |
| Full-text `surasa` | the right chunks, but ranked 0.08 — too low for a 30% weight to lift |
| **`mentions @> '{"herb": ["surasa"]}'`** | **34 chunks, instantly** |

**A synonym glued onto the text that gets embedded is diluted by the lay phrasing
around it.** The term is precise information and belongs where precision lives: a
filter on `mentions`, or the keyword half weighted to win when an exact classical
term is present. Phase 4 must route it that way — gluing it to the query was
measured and does not work.

---

## 2. What Phase 4 must build

| # | Requirement | Why, measured |
|---|---|---|
| 1 | Retrieve **8–10** passages | 3 passages answered 19%, 8 answered 28% |
| 2 | **Route a matched synonym to a `mentions` filter**, not into the embedded text | §1: appending changed nothing; the tag index found 34 chunks instantly |
| 3 | Answer "what is X used for" from `mentions`, aggregated | *shatavari* is in 77 chunks, always inside recipe lists, never as "shatavari treats X" |
| 4 | Normalise British/American spelling | the text says "liquorice" 311 times; users type "licorice" |
| 5 | Log every answer to `answers_log` | a complaint that was not logged cannot be reproduced |

---

## 3. When an answer is wrong — the seven causes

Mixing these up is why teams "fix" things and nothing improves. Each has its own
signature and its own fix.

| # | Cause | Signature | Fix | Re-embed? |
|---|---|---|---|---|
| 1 | `retrieval_missed` | the right chunk exists, was not retrieved | a line in `lay_synonyms.json`, or a pin | ❌ |
| 2 | `retrieval_wrong` | off-topic chunks came back | weights, filters, more passages | ❌ |
| 3 | `model_misread` | right chunk, wrong reading | prompt rule, grounding check | ❌ |
| 4 | `not_in_corpus` | the text genuinely lacks it (*shirodhara*) | say so honestly; record in known gaps | ❌ |
| 5 | `needs_list_not_passage` | "what is X used for" | answer from `mentions` | ❌ |
| 6 | `translation` | the English renders the Sanskrit poorly | show the second translation; expert review | ⚠️ only if text changes |
| 7 | `user_expectation` | modern medicine expected of a classical text | explain the scope | ❌ |

**Six of seven cost nothing to fix.** That is the dividend of keeping tags, links
and synonyms beside the text rather than inside `embedding_text` — proved in
practice on 2026-10-01, when adding 8 vocabulary terms cost **$0.005** in tagging
and **zero** re-embedding.

---

## 4. Verifying the user, mostly without a human

Three of the four checks are automatic, because every answer carries its citations.

| Step | Question | How | Outcome |
|---|---|---|---|
| 1 | Is the answer grounded? | a second pass checks each sentence against the cited chunks | fails → cause 3 |
| 2 | Was something better available? | re-run the search with 20 passages and the synonym filter | finds better → cause 1 or 2 |
| 3 | Is the topic in the corpus at all? | word counts over `chunks`, as done for *tulsi* and *anxiety* | nothing → cause 4 |
| 4 | Is the content right? | **an Ayurveda expert** | → cause 6 or 7 |

Only step 4 needs a person. Steps 1–3 answer "is the user right?" in seconds.

---

## 5. The loop

```
1. COLLECT   thumbs-down  ->  feedback (answer_id, verdict, comment)
2. TRIAGE    the three automatic checks  ->  cause
3. FIX       synonym / filter / prompt rule / gap note      (minutes)
4. PROVE     add the question to golden_questions
5. RE-RUN    processing/retest_questions.py  ->  verdicts written back
6. TRACK     complaint rate, causes, and the yes/partly/no split over time
```

**Step 4 is the one that is usually skipped and the one that matters.** The 500
questions are already in `golden_questions` with their verdicts; every real
complaint becomes 501, 502, 503. Re-running costs nothing for questions whose
retrieval did not change, because the judgements are cached.

### A worked example, from today

*"what is licorice used for in ayurveda"* returned nothing, although the text uses
the British "liquorice" 311 times plus *yashtimadhu* and *madhuka*.

1. Triage step 3 showed the material exists → cause 1, `retrieval_missed`.
2. Fix: one line in `processing/lay_synonyms.json` — `"licorice": "yashtimadhu"`.
3. Reload: `ingest.py` seeds it, and **refuses a target that is not a real
   vocabulary term** — which it did, catching `"sesame oil": "tila taila"` and
   rolling the whole load back rather than storing a broken mapping.
4. Cost: no re-embedding, no deploy, correct for every later user.

---

## 6. What to watch, weekly

| Measure | Healthy |
|---|---|
| thumbs-down rate | falling |
| share of complaints that are `retrieval_missed` | falling as synonyms grow |
| share that are `not_in_corpus` | stable — it is a property of the text |
| `golden_questions` yes / partly / no | yes rising, no at zero |
| time from complaint to fix | hours, not releases |

---

## 7. Open questions, honestly

- **"Partly" is 69% and may not move.** A classical text rarely answers a modern
  lay question in one passage. The real measure is whether the composed answer is
  good, which needs Phase 5 and a human judging a sample.
- **The judge is a model, not an expert.** Tag accuracy (96.9%) and these verdicts
  are second opinions. An Ayurveda expert reviewing 100 answers would be worth more
  than any further retrieval tuning.
- **1,212 commentary pieces are still chapter-level** ([TODO.md](TODO.md) item 1).
  Whether that hurts real answers is now measurable: log which answers would have
  pulled a commentary chunk and did not.

# What is left

Everything still outstanding, gathered from [TODO.md](TODO.md),
[data-level.md](data-level.md), [processed-data.md](processed-data.md),
[phase-4-feedback-plan.md](phase-4-feedback-plan.md), [phase-7-ui-plan.md](phase-7-ui-plan.md)
and [project-plan.md](project-plan.md), so there is one list rather than six.

**Nothing here blocks going live.** Phases 1–4 and 6–8 are complete and verified:
262 backend tests, 22 frontend component tests, 72 end-to-end tests across four
browsers, and a database checked against the files that produced it.

---

## 1. Deployment — you are doing this (Phase 9)

Not started in the repo: no Dockerfile, no compose file, no nginx config, no CI,
no HTTPS. Four things the code already expects, which are easy to miss:

| Setting | Why |
|---|---|
| `COOKIE_SECURE=true` | the session cookie must be HTTPS-only in production; it defaults to false for local work |
| `CORS_ORIGINS` | currently `["http://localhost:3000"]`; the real domain has to be added or the browser blocks every call |
| `JWT_SECRET` | a fresh one, not the local one. Changing it signs everyone out |
| `RATE_LIMIT_PER_MINUTE` | 30 is right for real readers; the end-to-end suite needs 300 |

**Two known limits of the current design**, neither urgent, both worth knowing
before traffic arrives:

- **The rate limiter is in-process.** Correct for one instance. With two, each
  keeps its own count and the real limit doubles. Redis is where this goes.
- **It counts by IP**, so everyone behind one NAT — an office, a university, a
  mobile network — shares a bucket. If it ever refuses real readers, key it on
  the account for signed-in requests.

**Also not done:** `data/backups/` has one dump, taken by hand. Nothing schedules
it. `answers_log` and `feedback` are the only tables that cannot be rebuilt from
the files, so they are the only reason this matters.

---

## 2. Multilingual (Phase 5) — deferred by decision

Nothing built. A Hindi or Devanagari question finds nothing today, and the
language selector is the one unticked box on the Phase 7 checklist.

Needs: detecting the language, translating the question into English before
search, translating the answer back, and keeping the citations intact through
both.

**The reason it was deferred:** it adds a third layer of trust — a Hindi answer,
citing a Sanskrit verse, through an English translation — and the quality of the
middle layer is already unmeasured (see §3). Worth doing once real questions show
people are asking in Hindi.

---

## 3. The expert gap — the largest unknown

Everything measured so far was measured by machines. Three numbers would change if
an Ayurveda scholar looked, and only a scholar can:

| Question | What is known | What is not |
|---|---|---|
| Are the translations faithful? | They come from two published sources, are attached to the right verses, and the Sanskrit matches the NIIMH edition | Whether a given English sentence renders the Sanskrit well. **0% expert-checked** |
| Are the tags right? | **96.9%** on 100 chunks, judged by a second model | Whether a scholar would agree. `reports/tag_spot_check.md` is ready for one |
| Are the answers good Ayurveda? | **94% clean** on 50 answers, re-measured after the §6c/§6d retrieval fixes: 100% cite a real passage, 0% invent a dose or a verse number. On inspection one of the two remaining flags is a judge error, so the true figure is nearer 96% | Whether the advice they describe is correctly characterised |

**This is the single highest-value thing left.** An afternoon of a scholar reading
50 answers and 50 translations would tell you more than any further tuning.

---

## 4. The commentary links (TODO item 1)

1,212 of 1,488 commentary pieces know their chapter but not their verse, so
opening a verse does not always bring its explanation.

Two methods were built and measured against the 537 links the commentary states
outright: text similarity reached **90%**, asking the model pair by pair reached
**70.9%**. A citation may not be wrong one time in seven, so **neither is used**.

**The plan that has not been tried** is in [TODO.md](TODO.md) item 1: sequence
alignment rather than guessing. The commentary and the verses come from the same
page and run in the same order — measured at **90.7% monotonic** — and 259
sections state their verse numbers outright and can anchor the rest. It is free,
deterministic, and the measurement harness already exists.

Bar agreed: **95% for a link shown as a citation, 85% for one shown as "related"**.

---

## 5. Chakrapani's commentary (TODO item 2)

The classical Sanskrit commentary, the *Ayurveda Dipika*, is not collected. It
would roughly double the commentary corpus.

It is **in Sanskrit**, so it needs a translation step, which must be labelled as a
machine translation. It must never be merged with the modern commentary: separate
`commentary_source`, separate chunks, each presented under its own name.

One thing in its favour: Chakrapani comments **verse by verse**, so its links
would be exact — the problem of §4 would not arise.

---

## 6. Smaller things, carried over

| | From |
|---|---|
| 26 chunks name no vocabulary term — philosophy, ethics, debate. They still have topic tags and search finds them | data-level.md |
| 7.5% of topic tags are the model's own words. Measured **100% correct** on the sample; keep them | data-level.md |
| 110 passages (2.4%) mark their verse number twice, so a half-line's translation can sit with the previous passage. Nothing is missing | processed-data.md §7a |
| Citing a chapter it was not given: **2% (1 of 50)** on 2026-10-15, down from 10%. Left visible on purpose: a fault a reader can see beats one they cannot. 50 answers is a wide error bar — treat it as "a few percent", not as 2% | phase-4-feedback-plan.md |
| "Partly" is 69% of answers and may never move. It is the normal shape of a classical text answering a modern question | phase-4-feedback-plan.md |
| `processing/validate.py` from the original plan was never needed — `chunk.py` and `verify_processed.py` fail loudly already | TODO.md |

---

## 6a-bis. Answer quality re-measured after the retrieval fixes

Re-run on 50 answers once §6c and §6d were in:

| | before | after |
|---|---|---|
| clean | 90% | **94%** |
| cites a real passage | 100% | 100% |
| unsupported claim (judged) | 8% | **4%** |
| invented citation | 2% | 2% |
| invented dose or verse number | 0% | 0% |

**The difference is two answers, so it is not evidence on its own.** 50 answers
cannot separate 90% from 94%; the retrieval numbers in §6d, where 24 questions
improved and none got worse, are the real measurement. This run says the answer
layer did not get worse, which is what it was for.

Both remaining flags were read by hand. One is a judge error - the passage says
*"is vata alleviating in nature and is light on oil, fat and salt"* word for word.
**The other is a genuine catch**: asked about water retention, the answer said
rainwater is "heavy and viscid" where the text calls it *"cold, pure, wholesome,
palatable, clear, and light in digestion"* - the opposite. So the true clean rate
is around 96%, and the judge earned its keep on that one.

**That citation fault is now repaired too.** It was the same question both times:
asked for oil for dry skin, the model takes the *Sharirasthana 7* commentary on
skin and attributes it to "Charaka Samhita, **Sutrasthana** 7 — Vidhi Vimarsha,
applied inferences: Special significance of skin in Ayurveda" - the right heading,
the wrong sthana, a renamed source. The place and chapter rules both declined,
because no passage came from Sutrasthana 7, but the heading after the dash names
**exactly one** passage that was given, so `_heading()` repairs it.

Replayed against the answer stored in the report: 2 repairs, nothing left pointing
at a passage that was never supplied. Re-measured on 50 answers:

| | before §6c/§6d | after | after the heading repair |
|---|---|---|---|
| clean | 90% | 94% | **98%** |
| invented citation | 2% | 2% | **0%** |
| unsupported (judged) | 8% | 4% | **2%** |

**Each step is one or two answers out of 50, so the percentages are not the
evidence** - the replay is, and it is deterministic. The one remaining flag is a
hedge the model reached for: "which could potentially relate to conditions
involving excessive mental activity".

The guard is what keeps this from hiding faults rather than fixing them. A heading
is used only when it names exactly one passage given, so a generic one such as
"Tattva Vimarsha, fundamental principles" - which many chapters carry - still
repairs nothing, and a heading from no supplied passage stays visible as the
invention it is. Three tests cover those refusals.

---

## 6b. The feedback loop is now closed (2026-10-15)

`feedback` had held `cause`, `status` and `resolution` since Phase 3 and **nothing
ever wrote to them** - every complaint sat at `new` forever, which looks like a
feedback loop while being a drawer. [backend/triage.py](backend/triage.py) closes
it:

    python backend/triage.py                  # what is waiting
    python backend/triage.py --id 4           # replay it, with evidence
    python backend/triage.py --id 4 --cause retrieval_missed \
        --add-synonym "acid reflux=amlapitta" --golden
    python backend/triage.py --verify         # did the fixes actually work?

It replays a complaint from `answers_log`, gathers the evidence for which of the
seven causes it is, applies the cheap fixes itself (`synonyms`, `known_gaps`), and
**proves them**: `--verify` re-asks the question and checks the claim. The proof
depends on the cause - a missing synonym is proved by the terms now being reached,
a gap in the text by the note firing.

Three complaints were triaged and verified end to end:

| Complaint | Cause | Fix | Result |
|---|---|---|---|
| "what is leech therapy used for" | retrieval_missed | `leech -> jalauka` | route became term-filtered, 5 of 8 passages replaced |
| "home remedy for acid reflux" | retrieval_missed | `acid reflux -> amlapitta` | 8 of 8 replaced; the answer now names *amlapitta* and its causes from Nidanasthana 3 instead of answering from the vomiting chapters |
| "what is shirodhara…" | not_in_corpus | gap note | the note fires and the answer declines honestly, offering *shirobasti* |

**`jalauka` is glossed "Hirudinea medicinalis"**, so no English bridge to "leech"
could ever have existed. `--find leech` finds no term by gloss, then reads the
book's own text: 17 chunks use the word, and *jalauka* is tagged on 7 of them.
That path is how a term with a Latin gloss gets found at all.

---

## 6c. The fuzzy matcher routed on words that are part of a phrase — **fixed and measured**

Found while verifying the first triage fix. `match_terms` scores a question's
words against synonym phrases by trigram similarity, to survive typos, so a
single word could reach a phrase it is merely *one of the words of*: "therapy"
scores **0.57** against "leech therapy", "infection" **0.56** against "urinary
infection". That is not a typo of the phrase, and the term it reaches has nothing
to do with the question — "how to treat scalp infection" went to *mutrakrichhra*,
the urinary one.

The fix is one condition in the fuzzy pass
([backend/rag/retriever.py](backend/rag/retriever.py)):

```sql
AND NOT (w.word = ANY(string_to_array(s.phrase, ' ')))
```

A real typo is never a word of its own phrase, so "hairfall" still reaches *hair
fall* and "diabetis" still reaches *madhumeha*.

**Measured over all 502 questions, through the production retriever:**

| | before | after |
|---|---|---|
| yes | 142 (28.3%) | **144 (28.7%)** |
| partly | 301 (60.0%) | 301 (60.0%) |
| no | 59 (11.8%) | **57 (11.4%)** |

Retrieval changed for 27 questions: **4 better, 0 worse.** Small, and shipped on
the strength of having no regressions rather than on the size of the gain.

Two predictions it falsified, which is why it was measured rather than argued:

1. **The losses did not materialise.** Dropping a *correct* fuzzy match — "good
   conduct" to *sadvritta* — changed no verdict, because the hybrid fallback finds
   that material anyway. The term filter matters less than assumed when the
   fallback is sound. So the explicit rows planned to recover those matches were
   **not added**: there is no measured benefit, and an unmeasured change is what
   this file exists to prevent.
2. **Removing the bad term was not enough to clean the question.** "how to treat
   scalp infection naturally" stopped matching *mutrakrichhra* and immediately
   matched *prakrita* instead. Which leads to the next item.

The harness built for this is
[backend/measure_retrieval.py](backend/measure_retrieval.py). It exists because
`embedding/retest_questions.py` carries its **own stale copy** of the search — it
appends synonym tags to the query text, the approach measured useless at 31% to
30%, and has no fuzzy pass and no term filter at all — so it cannot measure a
change to the code that actually serves questions. Verdicts are cached by *which
chunks came back*, so the second run bought only **27** judgements instead of 502.

---

## 6d. The fuzzy matcher routed on question scaffolding — **fixed and measured**

The §6c measurement exposed a larger class than the one it fixed: **61 of 502
questions were routed *only* by a fuzzy match**, often onto a term that is useless
as a filter. "how to treat scalp infection naturally", "how to lose weight
naturally" and "how to treat thyroid problems naturally" were all filtered to
*prakrita* — which is to say, filtered by the word "naturally".

**The first hypothesis was wrong, and the data said so before any code was
written.** The plan was to reuse the `GENERIC_TAGS` idea from
`processing/tag_topics.py` by refusing the `concept` and `quality` categories as
filters. Those categories do hold the offenders — *hetu* (cause), *prakrita*
(natural), *swastha* (healthy) — but they also hold the matches most worth
keeping:

| | |
|---|---|
| `'sleeping'` → *nidra* | correct |
| `'pregnant'` → *garbha* | correct |
| `'incompatible foods'` → *viruddha* | correct |
| `'five elements'` → *panchamahabhuta* | correct |
| `'boost immunity'` → *vyadhikshamatva* | correct |

**175 of 502** questions touch that path, so a category rule would have been a
large and confident regression.

The real split is on the **question** side: does the word name the *subject* of
the question, or its *scaffolding*? "naturally", "causes", "health", "patients"
are scaffolding; "pregnancy", "sleep", "immunity", "incompatible" are subjects.
So `NEVER_FUZZY` in [backend/rag/retriever.py](backend/rag/retriever.py) blocks
those words from the **fuzzy pass only** — they still count for an exact match, so
"cause of disease" still reaches *nidana*.

**Measured over all 502 questions:**

| | baseline | §6c | §6d |
|---|---|---|---|
| yes | 142 (28.3%) | 144 (28.7%) | **150 (29.9%)** |
| partly | 301 (60.0%) | 301 (60.0%) | **312 (62.2%)** |
| **no** | 59 (11.8%) | 57 (11.4%) | **40 (8.0%)** |

Cumulatively **24 questions better, 0 worse**, and outright failures fell by
roughly a third. Far more than §6c, from a change that is no cleverer.

**It is a measured list, not a principle**, and that is worth being honest about:
a general rule was wanted and attempted, and the data refused it. Every entry
carries the count of questions it damaged, so the list can be re-judged when the
question mix changes.

Two things it does not fix:

- **False friends.** `'chest'` → *chesta* ("activity") and `'rashes'` → *rashi*
  ("quantity") are spelling coincidences, not meanings. They are in the list by
  name, which does not generalise to the next one.
- **The remaining 40 "no" questions.** Some are genuinely absent from the text
  (§3's expert gap), not retrieval faults, and telling the two apart needs a
  reader rather than a judge model.

Comparing saved runs costs nothing: `python backend/measure_retrieval.py --diff
before after-generic`.

---

## 6e. Tested against what people actually search (2026-10-15)

92 questions built from Google's most-searched health queries - bronchitis,
lupus, hydration, fatigue, hair loss, cholesterol, kidney stones, dandruff - plus
common symptom searches. Run through the real `match_terms`:

| | |
|---|---|
| dictionary found a term | 51 of 92 (55%) |
| **found nothing, so the search ran on guesswork** | **41 of 92 (45%)** |

**Three corrections came out of this, each one of mine.**

**1. Eight of the 27 mappings I proposed would have made the system worse.** Only
reading each term's gloss and a sample caught them:

| proposed | what it means *in this corpus* | would have answered from |
|---|---|---|
| anxiety → **vishada** | a `quality`: "non-slimy" | **bloodletting passages** |
| gallstones → **ashmari** | **urinary** calculus | urination, semen obstruction |
| white discharge → **pradara** | excessive menstrual **bleeding** | the opposite symptom |
| ovulation → **artava** | menstrual **blood** | menstruation |
| eyesight → **timira** | **cataract** | one eye disease |
| cancer → **arbuda** | tumour | *udara roga*, abdominal swelling |
| cholesterol → **meda** | body fat | a modern concept |
| bronchitis → **kasa** | cough | a modern diagnosis |

*vishada* is the warning. It reads like "dejection" and classical Sanskrit allows
that, but here it is a property word used of blood texture. `add_synonym` now
prints the gloss and a sample for every addition and **refuses a `quality` or
`taste` term** unless forced.

**2. My "14 genuine gaps" were almost all wrong.** Only **2** are - covid and dark
circles. The rest are in the corpus, in the modern commentary, and writing a gap
note would have made the system state a falsehood:

| | chunks | reality |
|---|---|---|
| cholesterol | 36 | retrieval already finds it |
| vitamin D | 43 | works |
| smoking | 39 | works |
| anxiety | 61 | works - so the *vishada* row was needless as well as harmful |
| **hormones** | **44** | **retrieval misses it** |
| **bad breath** | **91** | misses |
| **depression** | **79** | misses |
| **gallstones** | **49** | misses |
| lupus | 5 | misses |

**3. `fragment_risk` had gone stale and refused a safe row.** It blocked
`"gain weight" → karshya` because its own word "weight" looked dangerous - a risk
the §6c retriever fix had already made impossible. The file also held **two
definitions** of it, the stale one winning. Removed, and the two tests asserting
the old behaviour were rewritten to assert the new truth, one of them proving the
*retriever* refuses the hijack, since that is the only reason dropping the guard
is safe.

**What was applied:** 21 rows over 10 verified mappings (*bhrama*, *galaganda*,
*karshya*, *shukra*, *vatarakta*, *pandu*, *visha*, *karna*, *artava*,
*rasayana*), and 2 gap notes.

| | before | after |
|---|---|---|
| real-world questions reaching a term | 51 of 92 (55%) | **62 of 92 (67%)** |
| the 502-question set | 150 yes / 40 no | **151 yes / 40 no** |

**On the old set: 0 better, 0 worse** - the harness says *"too close to call."*
That is the honest reading. These rows target phrasings the 502-question set
barely contains, so its verdict is silence, not approval. The coverage figure is
what moved, and coverage is not yet accuracy.

Opposite directions were checked, because this is where a wrong row does real
harm: "gain weight" reaches *karshya* (emaciation) and "lose weight" reaches
*sthaulya* (obesity). Mapping the bare word "weight" would have sent people
wanting to gain to the chapter on reducing. It was deliberately not added.

---

## 6f. Rare words sink in the blend - **the biggest retrieval fault found so far**

The §6e work exposed something larger than any dictionary gap. **The material is
there and retrieval cannot reach it:**

- *hormones* - **44 chunks**, 1 returned
- *bad breath* - **91 chunks**, 1 returned
- *depression* - **79 chunks**, 1 returned
- *gallstones* - **49 chunks**, 1 returned
- *lupus* - 5 chunks, **0** returned

A rare word mentioned once inside a long passage earns a low `ts_rank`, and the
vector half carries 70% of the blend, so the chunk that literally contains the
word loses to eight that are vaguely on topic. No synonym fixes this: these are
English words in the modern commentary, with no Sanskrit term to bridge to.

**The shape of a fix:** guarantee a place in the candidate pool for chunks that
contain a question word which is *rare* in the corpus - the same genericness
measure `fragment_risk` already uses, read the other way round. Then re-run the
502 and keep it only if it wins.

This is now the first retrieval item, ahead of anything in §6e.

---

## 7. What Phase 8 found, so it is not forgotten

Three real faults, each found by a kind of test that did not exist before:

1. **`/health` deadlocked the service.** It took a pooled connection through its
   dependency and a second through `database.healthy()`. Past the pool size every
   request held one while waiting for another: the API stopped answering
   entirely, and a load balancer polling it would have been enough. Found by
   `backend/load_test.py`, fixed, and guarded by a test that reads the AST of
   every route.
2. **The saffron failed colour contrast** — 3.68 against cream where WCAG AA asks
   4.5. It would have shipped excluding people. Found by the axe audit, fixed to
   `#a85512`.
3. **The rate limiter blocked `/api/v1/auth/me`**, which the app asks on every
   page load, locking readers out of their own accounts while browsing. Found by
   the end-to-end suite.

**None of these were visible from the backend tests alone**, which is the argument
for keeping all three kinds.

---

## 8. If you want an order

1. **Deploy** (yours), with the four settings in §1.
2. **An expert reads 50 answers and 50 translations** (§3). Largest unknown,
   smallest effort.
3. **Stop rare words sinking in the blend** (§6f). 44 chunks on hormones, 1
   returned. Larger than any dictionary gap, and measurable with one command.
4. **Sort the remaining 40 "no" questions** into "retrieval missed it" and "the
   text does not contain it" (§6d). The second kind is §3's expert gap, and only
   a reader can tell them apart.
5. **Watch `feedback` and `answers_log`.** `backend/triage.py` reads them now
   (§6b); they still hold nothing but test traffic.
6. Then whichever of §4, §5 and §2 real questions say matters.

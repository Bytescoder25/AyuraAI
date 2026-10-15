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
| Are the answers good Ayurveda? | **90% clean** on 50 answers (2026-10-15): 100% cite a real passage, 0% invent a dose or a verse number | Whether the advice they describe is correctly characterised |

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

## 6d. The fuzzy matcher still routes on abstract terms — **next, and larger**

The same measurement exposed a bigger class than the one just fixed.

**61 of 502 questions are routed *only* by a fuzzy match**, and many of those
matches are real vocabulary terms that are useless — or wrong — as a filter:

| Question word | reaches | why it is bad |
|---|---|---|
| "naturally" | *prakrita* ("natural") | in at least 6 questions; means nothing here |
| "causes" | *hetu* ("cause") | a concept word, not a subject |
| "patients" | *rogi* ("patient") | same |
| "colds" | *sheeta* ("cold") | the quality, not the illness |
| **"chest"** | **chesta ("activity")** | a false friend: a spelling coincidence, not a meaning |

"how to treat scalp infection naturally", "how to lose weight naturally" and "how
to treat thyroid problems naturally" are all filtered to *prakrita* — which is to
say, filtered by the word "naturally".

**The mechanism already exists in the codebase.**
`processing/tag_topics.py` has `GENERIC_TAGS` for exactly this: terms too general
to be worth tagging. The fix is to refuse them as *retrieval filters* too, and to
require a fuzzy match onto an abstract term to be exact. Then re-run:

    python backend/measure_retrieval.py --label after-generic --compare after

Cheap now — only the questions whose retrieval moves get judged again.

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
3. **Stop routing on abstract terms** (§6d). 61 of 502 questions, the mechanism
   already exists, and the measurement is one command.
4. **Watch `feedback` and `answers_log`.** `backend/triage.py` reads them now
   (§6b); they still hold nothing but test traffic.
5. Then whichever of §4, §5 and §2 real questions say matters.

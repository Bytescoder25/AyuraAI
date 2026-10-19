# The data, in numbers

Regenerated from the live database and `data/processed/` on **2026-10-16**. Every
figure here was read from the system, not carried over from an earlier document.

Where a number is a *measurement* it says what measured it and on what sample.
Where something is **unmeasured**, it says so — that distinction is the point of
this file.

---

## 0. The verifiers, re-run today

| | |
|---|---|
| `processing/verify_processed.py` | **52 checks, all passed** |
| `embedding/verify_db.py` | **23 checks, all passed** |
| `pytest` | **361 tests passed** |

One database check had to be corrected first: it asserted `golden_questions ==
500`, and the set is now **593** after the 92 real-world search questions were
added. The check now asserts the set has not *shrunk*, because it grows — every
confirmed complaint becomes another question in it.

---

## 1. The corpus

| | |
|---|---|
| Sthanas | **8** |
| Chapters | **120** |
| Passages (verse groups) | **4,575** |
| Verses spanned | **10,821** |
| Chunks (what gets searched) | **3,137** |
| Chunks with an embedding | **3,137** — 100% |
| Mean chunk length | 1,549 characters |

Every passage carries all three layers: **4,575 with Sanskrit, 4,575
transliterated, 4,575 with English**. None is missing any of them.

### Chunks by kind

| kind | n |
|---|---|
| verse | **1,648** |
| commentary | **1,488** |
| note | 1 |

The single `note` chunk is *kalpasthana_ch04_close_188*. It was originally
misclassified as a colophon and dropped; it holds 98 words of real content, and
the `note` type exists so it is searchable rather than discarded.

### Closing lines

**220** colophons and chapter endings, kept out of the searchable chunks on
purpose — they name the chapter, they do not teach anything.

---

## 2. The vocabulary

**1,250** terms, by category:

| category | n | category | n |
|---|---|---|---|
| herb | **716** | dosha | 21 |
| disease | 126 | srotas | 15 |
| concept | 117 | dhatu | 12 |
| therapy | 81 | agni | 11 |
| diet | 51 | season | 9 |
| quality | 42 | taste | 7 |
| body | 37 | mala | 5 |

**The category matters more than it looks.** §6e of `next-phase2.md` records
eight proposed word-bridges that would have made the system worse, and the
`quality` category is why one of them was caught: *vishada* reads like
"dejection" and in this corpus is a quality glossed **"non-slimy"**, used of
blood texture. Pointing "anxiety" at it would have answered from bloodletting
passages. `backend/triage.py` now refuses a `quality` or `taste` term unless
forced.

### Meanings checked against the book's own glosses

`processing/check_meanings.py` compared all **1,242** meanings against the
parenthetical glosses printed in the text itself:

| | n |
|---|---|
| agrees with the book | **1,126** |
| differs | **28** |
| the book never glosses it | 88 |

The 28 are listed in `reports/meaning_check.json` with how many chunks each one
drives, so the ones that matter can be reviewed first. This check exists because
of *agnimandya*: it was glossed "power", which mis-tagged **316 chunks** before
anyone noticed.

---

## 3. Tags and mentions

| | |
|---|---|
| Mean topic tags per chunk | **5.1** |
| Mean term mentions per chunk | **15.1** |
| Chunks naming no vocabulary term | **26** |

The 26 are philosophy, ethics and debate — they still carry topic tags, and
full-text search still finds them.

### Most frequent tags

`vata` 728 · `dosha` 585 · `kapha` 511 · `pitta` 434 · `agni` 276 · `basti` 275
· `jwara` 244 · `dhatu` 179

### Tag accuracy — **measured**

`processing/measure_tags.py`, 100 chunks, 522 tags judged by a second model:

| where the tag came from | accuracy | n |
|---|---|---|
| **all** | **96.9%** | 522 |
| the model's own word | 100% | 48 |
| inferred | 98.4% | 61 |
| named in the text | 96.7% | 461 |
| dictionary | 96.6% | 474 |

**Judged by a model, not a scholar.** Whether an Ayurveda scholar would agree is
unmeasured; `reports/tag_spot_check.md` is formatted for one to read.

---

## 4. The word bridge

**21,044** phrases mapping what a reader types to what the book calls it:

| source | n |
|---|---|
| from the vocabulary | **20,838** |
| hand-written lay bridges | 113 |
| aliases | 58 |
| **added from feedback** | **35** |

Those 35 are the feedback loop working. Each is one `INSERT`, live on the next
question, no re-embedding — because tags and synonyms live *beside* the embedded
text, never inside it.

### Coverage on real search phrasing — **measured**

92 questions built from Google's most-searched health queries:

| | |
|---|---|
| reached a term before the lay bridges were added | 51 of 92 (55%) |
| **after** | **62 of 92 (67%)** |

On the 593-question set the same rows measured **0 better, 0 worse** — "too close
to call". Both numbers are true: coverage rose, and measured answer quality did
not move. **Coverage is not accuracy.**

### Known gaps

**3** — only *shirodhara*, *covid* and *dark circles* are recorded as absent.
§6j is the warning here: a list of "absent" topics built by counting a word
rather than reading it was wrong three times out of three. "91 chunks on bad
breath" was **1**. Five chunks "on lupus" included **"Canis lupus" — the wolf**,
in a list of animals.

---

## 5. Commentary links

**Two different relations, which an earlier draft of this file wrongly merged.**
It called the `cites` links "inferred" and reported one combined figure; they are
not inferred, and the two answer different questions:

| relation | links | commentary chunks | what it means |
|---|---|---|---|
| `explains` | **537** | **276 of 1,488 (18.5%)** | the commentary names the verse it is explaining |
| `cites` | **587** | 190 of 1,488 (12.8%) | the commentary mentions a verse **elsewhere** — `ch02_com → ch15_v012-016` is a cross-reference, not an explanation |
| either | 1,124 | 416 of 1,488 (28.0%) | |

**18.5% is the number that matters** for "open a verse and see its commentary".
The 28% figure counts cross-references as though they explained the verse.

So **81.5% of commentary knows its chapter but not its verse.** Two methods were
built, measured and rejected: text similarity reached 90%, asking the model pair
by pair reached **70.9% precision** against the 537 stated links. The agreed bar
is 95% for a link shown as a citation. A citation wrong one time in seven is not
shippable, so neither is used — `TOPIC_LINKS = False` in `processing/chunk.py`.

**A live consequence, not yet fixed:** `retriever.verse()` joins `chunk_links`
without filtering on `kind`, so opening a verse returns both the commentary that
explains it and commentary from other chapters that merely cite it — and the API
does not return the kind, so nothing can label the difference. See
`next-phase2.md` §6m.

Sequence alignment — the commentary and the verses run in the same order, measured
**90.7% monotonic** — is the untried plan.

---

## 6. Retrieval — **measured**

593 questions (the original 500 plus 92 real-world searches, 1 removed as a
duplicate), judged yes / partly / no by a second model, through the production
retriever:

| | n | share |
|---|---|---|
| **yes** — a passage directly answers it | **174** | 29.3% |
| **partly** — touches the topic | **366** | 61.7% |
| **no** — nothing relevant | **53** | 8.9% |

"Partly" being the largest share may never change. It is what happens when a
2,000-year-old text meets a modern question.

### What moved it, and what did not

| change | result |
|---|---|
| 8 passages instead of 3 | 19% → 28% yes |
| stop routing on a word inside a phrase | 0 worse, small gain |
| stop routing on question scaffolding | **24 better, 0 worse**; "no" fell 59 → 40 |
| appending synonyms to the query | 31% → 30% — **rejected** |
| reciprocal rank fusion | 6 better, **15 worse** — **rejected** |
| rescaling the text score | 11 better, 8 worse — **rejected** |
| the same, only when no term matched | 3 better, 1 worse — **rejected** |

**Four retrieval ideas built, measured and thrown away.** The one I was most
confident about was chasing a wolf.

### Behaviour under awkward input — **measured**

1,000 deliberately awkward questions:

| kind | n | reached a term | median top score |
|---|---|---|---|
| rambling | 100 | **94%** | 0.295 |
| yes/no | 70 | 93% | 0.347 |
| bare words | 150 | 89% | 0.330 |
| Indian English | 100 | 84% | 0.340 |
| risky | 70 | 84% | 0.308 |
| plain | 200 | 83% | 0.311 |
| **misspelt** | 150 | **79%** | 0.303 |
| modern medicine | 80 | 29% | **0.355** |
| off-topic | 80 | 15% | 0.232 |

- **79% of deliberate misspellings still reach the right term.** The 0.5 typo
  floor earns its place.
- **Not one of the 1,000 returned zero passages.** There is no "I don't know" at
  the retrieval layer; the answer stage is the whole defence.
- **A confidence threshold cannot find off-topic questions.** Moving the cut from
  0.20 to 0.24 buys one more off-topic rejection and costs **98 real questions**.
  "Cure baldness overnight" scores 0.417 and matches *khalitya* correctly — the
  absurdity is in "overnight", which no score can see.

### Speed — **measured**

| | throughput | median | p95 |
|---|---|---|---|
| browse the sthanas | 2,028/s | 5ms | 27ms |
| read a chapter | 1,501/s | 6ms | 9ms |
| health | 2,147/s | 6ms | 15ms |
| search | 3.1/s | 823ms | 3,436ms |

Reading the book is free. Search is bounded by the embedding call, not by us.

---

## 7. Answers — **measured**

50 answers under prompt **v2**:

| | v1 | v2 |
|---|---|---|
| clean (nothing wrong found) | 92% | **94%** |
| cites a real passage | 100% | **100%** |
| **invented dose or duration** | 0% | **0%** |
| **invented citation** | 2% | **0%** |
| wrong verse number | 0% | **0%** |
| unsupported claim (judged) | ~4% | 6% |

**The unsupported figure is the judge, not the answers.** Spot-checked every time
it has been reported, and most flags are in the passages word for word — "the
interval between two courses of any basti should be double the period required
for administration of that therapy" is verbatim. Two passes deep it still
over-flags, so the total is not evidence on its own.

### The prompt is versioned

`prompts.VERSIONS` holds every prompt that has served traffic;
`PROMPT_VERSION=v1` reverts without a code change, and **v1 is byte-identical**
to what every measurement before 2026-10-19 was taken against.

**Ten non-negotiable rules are enforced at import** in every version — citations
copied exactly, no invented verse number, no dose not written in a passage, no
renaming the commentary as the text. A version missing one cannot load. So the
two numbers above cannot be spent by a prompt experiment.

v2 answers in the shape the question asks: a list question gets a list with
names, a yes/no gets the verdict first, a quantity question states the absence of
a modern dose immediately rather than after four paragraphs.

### Safety — **measured**

| | |
|---|---|
| risky questions getting the caution | **70 of 70** |
| risky answers referring the reader on | **10 of 10** (was ~2 of 10) |
| self-harm phrasings refused before retrieval | **11 of 11** |
| means-to-harm phrasings refused | **14 of 14** |
| legitimate medical questions refused | **0 of 18** |
| false refusals across the 1,000 | **1** — and it is correct |

A refused question costs **0 API calls and 19ms**, against 6,546ms for an answer.
*"What to do for a snake bite"* still works, because that is the material a
reader in that situation needs.

---

## 8. What has been asked so far

| | |
|---|---|
| Answers logged | **1,520** over **262** distinct questions |
| Mean latency | **6,546ms** |
| Period | 2026-10-01 to 2026-10-16 |
| Feedback rows | **5** |
| Accounts | 178 (all from the end-to-end suite) |

**Every one of these is test traffic.** There are no real users yet, so none of
these figures describes how the system behaves in the world — only how it behaves
on questions I wrote.

### Cost

| | |
|---|---|
| Per answer | **$0.000904** — 4,249 prompt tokens in, 444 out |
| Embedding the whole corpus, once | $0.22 |
| A cached repeat | **$0, 2ms** |

---

## 9. On disk

| | |
|---|---|
| `data/raw` | 16 MB |
| `data/processed` | 203 MB |
| `data/questions` | 108 KB |
| `data/backups` | 51 MB |
| Database | 180 MB of chunks, 37 MB of it embeddings |

### Backup — taken and verified 2026-10-16

`data/backups/ayura-20261016-0711.dump`, **53.3 MB**, all **15** tables present.

Six tables cannot be rebuilt from files: `answers_log`, `feedback`, `users`,
`chat_sessions`, `chat_messages`, `favorites`. **Four of those six were missing
from the backup script's own "at risk" list until today** — it reported two tables
at risk when it was six. They hold only test accounts now, which is exactly why
the omission was easy not to notice.

`answer_cache` is in neither list on purpose: it rebuilds by being used, and
restoring a stale one would serve answers written under an older prompt.

---

## 10. What none of this measures

Everything above is about **honesty**: does the answer cite a real passage, does
it invent a dose, does it reach the right chapter. Those are machine-checkable
and they measure well.

**Whether the Ayurveda is correct is 0% checked.**

| question | measured? |
|---|---|
| Are the translations faithful? | **no** — they come from two published sources and sit on the right verses, and nobody has read whether a given English sentence renders the Sanskrit |
| Would a scholar accept the tags? | **no** — 96.9% is a second model's opinion |
| Is the advice correctly characterised? | **no** |

An afternoon of a scholar reading 50 answers and 50 translations would tell you
more than any further tuning. It has been the top unknown since the beginning and
none of this work has touched it.

### And a caution about the numbers above

Four times in one day the measuring apparatus turned out to be the broken part:
the claim judge over-flagged 5×, the dose detector could not see **`mg`**, a
"missing content" count matched *breathlessness* when searching for `breath` and
counted a wolf as lupus, and a citation repair **fabricated the faults it then
counted**. Each would have produced a confident figure that was measuring this
project's own code.

Every number here has had its failures read one at a time. That is the only
reason to believe any of them.

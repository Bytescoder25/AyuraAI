# Phase 7 — The interface, and the API it needs

What a reader actually sees, and the API work that must come first.

Written against a system that exists: 3,137 chunks in Postgres, `/ask` answering
with citations, 236 tests, and — more useful than any opinion — the measurements
from Phase 4. Every design decision below points at one of them.

---

## 1. What the measurements say the interface must do

| Measured | What it means for the screen |
|---|---|
| **69% of answers are "partly"** — several passages touch the question, none answers it alone | The passages are not a footnote. The reader must see **what the text actually says**, not only the model's paragraph |
| **100% of answers cite**, and citations are repaired in code | Every citation is a **link**, not decoration. Clicking it must show the passage |
| **~10% still invent a reference** | The reader needs a way to say "this is wrong" **on the spot**, tied to that answer |
| **Answers take about 7 seconds** | Either stream, or show what is happening. A blank screen for 7s reads as broken |
| **45% of questions touch something the text covers only partly**, and some not at all | "The text does not cover shirodhara" must look like a **deliberate answer**, not an error |
| Typos are handled by fuzzy matching, and the matched term is returned | Show it: *"searched for: chyavanaprasha"* tells the reader why they got what they got |
| The corpus is a **classical text**, not medical advice | A disclaimer that is visible without being in the way |

**The one-line principle:** this is a reading tool for a 2,000-year-old book, not a
chatbot that happens to quote it. When the answer and the passage disagree in
prominence, the passage wins.

---

## 2. API work, first

The interface cannot be built on the current routes. Four things, in order.

### 2.1 Versioned paths

Everything moves under `/api/v1/`. Changing a URL after a frontend ships is
painful; doing it now costs nothing.

| Now | Becomes |
|---|---|
| `POST /ask` | `POST /api/v1/chat` |
| `GET /search` | `GET /api/v1/search` |
| `GET /verse/{sthana}/{chapter}/{verse}` | `GET /api/v1/verse/{sthana}/{chapter}/{verse}` |
| `POST /feedback` | `POST /api/v1/feedback` |
| `GET /health`, `GET /stats` | stay unversioned — they are about the service, not its data |

### 2.2 Browsing the book

The reader must be able to walk the text, not only search it. Three new routes:

```
GET /api/v1/browse                       -> the 8 sthanas, with chapter counts
GET /api/v1/browse/{sthana}              -> that sthana's chapters, with titles
GET /api/v1/browse/{sthana}/{chapter}    -> the chapter: verses in order,
                                            its closing line, its commentary
```

All of it is already in Postgres; nothing new is computed.

### 2.3 Rate limiting

`rate_limit_per_minute` sits in the config and **nothing uses it**. One loop
against `/ask` is real money. A simple in-process limiter per client, returning
`429` with `Retry-After`. (In-process is honest for one instance; Redis when there
is more than one.)

### 2.4 Streaming

`POST /api/v1/chat/stream` — the same answer, sent as it is written, so the reader
sees words in under a second instead of a blank screen for seven.

**Not doing:** the Gemini fallback from project-plan.md §6. A second provider means
a second key and a second prompt to keep in step with the rules that took a week to
measure. Worth it under real traffic; not before.

---

## 3. The screens

### Built now

| Route | What it is | Why first |
|---|---|---|
| `/` | Ask a question. Sample questions from the 500-question set | The product in one screen |
| `/chat` | The conversation: answer, citations, passages, feedback | Where the work shows |
| `/explore` | The eight sthanas | The book has a shape; show it |
| `/explore/[sthana]` | Chapters, with titles | |
| `/explore/[sthana]/[chapter]` | The chapter: verse, Sanskrit, translation, commentary | The reading experience |
| `/about` | What this is, what it is not, how it was checked | The honesty page: **99.4% of searches find material, 0% invented doses, translations not expert-checked** |

### Deliberately later

Login, history, favourites — they need Phase 6 (auth), and a reader does not need
an account to read a classical text. Multilingual is Phase 5.

---

## 4. What a chat answer looks like

The layout follows from "69% partly":

```
┌──────────────────────────────────────────────────────┐
│  How is fever treated in the first stage?            │
├──────────────────────────────────────────────────────┤
│  searched for: jwara, langhana          ← the terms  │
│                                                      │
│  Fasting (langhana) is prescribed in the first       │
│  stage of jwara, except in fever caused by           │
│  kshaya, vata, fear, anger or exertion.              │
│  [Charaka Samhita, Chikitsasthana 3.112-142]  ← link │
│                                                      │
│  ─────────────────────────────────────────────       │
│  The passages this came from              (8)  ▾     │
│    ▸ Charaka Samhita, Chikitsasthana 3.112-142       │
│      "In the first stage of fever, langhana..."      │
│      Sanskrit ▾                                      │
│                                                      │
│  Was this right?   👍  👎          ← writes feedback │
└──────────────────────────────────────────────────────┘
│  Describes a classical text. Not medical advice.     │
└──────────────────────────────────────────────────────┘
```

Four things that are not negotiable, each from a measurement:

1. **Citations are links.** Click one, the passage opens beneath.
2. **The passages are always one click away**, never hidden behind a menu.
3. **Feedback sits next to the answer** and carries its `answer_id`, so a
   complaint is reproducible — the whole point of `answers_log`.
4. **"Not covered" is styled as an answer**, not an error. It is often the
   correct one.

---

## 5. Build order

| # | Step | Produces |
|---|---|---|
| 1 | API: versioned paths, with the old ones redirecting | nothing breaks |
| 2 | API: `/browse` (3 routes) | the book has a structure |
| 3 | API: rate limiting | the bill is bounded |
| 4 | API: streaming | words in under a second |
| 5 | Next.js app, API client, layout, disclaimer | it runs |
| 6 | Ask and answer, with citations and passages | the product |
| 7 | Feedback buttons | the loop closes |
| 8 | Explore: sthanas, chapters, chapter reader | the book is readable |
| 9 | About page with the real numbers | the honesty page |
| 10 | Tests, error states, empty states, mobile | finished rather than demoed |

---

## 6. Choices, and why

| Choice | Why |
|---|---|
| **Next.js (App Router) + TypeScript** | project-plan.md §9; types across the API boundary catch the mistakes that cost most |
| **Tailwind** | the design is small; a component library would be more weight than help |
| **No state library** | the server holds the state; a chat page needs `useState` |
| **Server components for reading, client for chat** | the chapter reader is static; only the chat is interactive |
| **One generated API client** | the FastAPI schema is the contract; hand-written fetch calls drift from it |

**Design:** warm off-white, deep saffron, forest green (project-plan.md §9.3).
Serif for the text itself, sans for the interface — the book should read like a
book. Sanskrit in Devanagari with its transliteration underneath, collapsed by
default.

---

## 7. Done means

- A reader can ask, see the answer, click a citation, read the passage, and
  disagree — without a sign-in.
- A reader can walk from "Sutrasthana" to chapter 13 to verse 9 and read both
  translations with the Sanskrit.
- Every answer carries its citations; every citation resolves to a real passage.
- The disclaimer is visible on every screen that gives an answer.
- It works on a phone.
- The about page states what is **not** verified: translations are not
  expert-checked, and about 1 answer in 10 may still cite loosely.

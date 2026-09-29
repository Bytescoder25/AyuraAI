# TODO — after production

Nothing here blocks going live. These are improvements to make **once the agent
is running and real users show what matters**.

## 1. Topic links between commentary and verses
**State:** built and measured, switched off (`TOPIC_LINKS = False` in `processing/chunk.py`).
**Why off:** about 1 in 10 links would point to a loosely related verse. Production
uses only the 537 exact links, where the commentary names the verse itself.
**To do later:** improve them (for example, have an LLM confirm each proposed link),
then switch on and re-run `chunk.py`. Every commentary chunk is already findable by
search without a link.

## 2. Chakrapani's *Ayurveda Dipika*
**State:** not collected. The classical Sanskrit commentary, verse by verse.
**To do later:** find the source (NIIMH e-Caraka first), collect it into
`data/raw/chakrapani/`, translate it (labelled as a machine translation), and chunk it
with `commentary_source: chakrapani_ayurveda_dipika`. It is **never merged** with the
modern commentary: the two are separate voices, presented under their own names
([commentary-plan.md](commentary-plan.md) §4a). Its links to verses will be exact,
because it comments verse by verse. Only the new chunks need embedding.

## 3. Expert check of the translations
**State:** not done, and accepted. The text is complete and attached to the right
verse, and the Sanskrit matches the independent NIIMH edition. Whether a translation
is faithful is a separate question.
**To do later:** have an Ayurveda expert review, guided by what users actually ask.
Both translations are kept on every chunk, so a reader can compare.

## 4. Vocabulary candidates — done (2026-09-28)
All 184 were reviewed: each was given a category or dropped, with the meanings you
supplied for the doubtful Sanskrit terms. `processing/vocab.json` now holds 1,210
entries, 0 candidates, 163 marked `reviewed`. The review itself is kept in
`processing/vocab_review.json` and `processing/vocab_candidates.md` so a rebuild
reproduces it. Nothing left to do here.

## 5. Smaller things
- `data/processed/reports/topic_tags_summary.json` lists the new tags the model
  proposed; the good ones can be added to the vocabulary.
- 25 chunks name no vocabulary term (philosophy, ethics, debate); every chunk has topic tags.
- `processing/validate.py` from the plan was not needed: `chunk.py` and
  `verify_scrape.py` already fail loudly on any problem.

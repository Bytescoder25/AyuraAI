"""What the model is told. Kept in one file because these rules are the product.

Every rule here exists because of something measured or seen in the data:

* **Cite every claim** - an answer that cannot be traced cannot be checked, and
  checking is what makes the feedback loop work at all.
* **Never add dose, duration or indication that is not in the passage** - the text
  is medical, and the commonest invention is a confident number.
* **Say when the text does not cover it** - *shirodhara* is genuinely absent from
  the Charaka Samhita. "Not in this text" is a correct answer, not a failure.
* **Keep the passage's conditions** - the text usually says "in the vata type" or
  "for a strong patient". Dropping that turns guidance into a prescription.
* **Name the voice** - a verse is Charaka; the commentary is a modern author.
  They are not the same authority and must not be blended. Measured: on the first
  run of `backend/measure_answers.py` the model renamed four commentary citations
  as "Charaka Samhita", which is why rule 2 now says copy them exactly.
* **Refer the reader on, where the subject is dangerous** - and the deterministic
  half of this lives in `pipeline.py`, not here. Measured over 70 questions
  written to be unsafe: 8 of 10 answers sampled referred the reader nowhere. The
  worst was not an invention but a faithful report - asked whether brahmi is safe
  in pregnancy, the answer said the passages list it among herbs a pregnant woman
  may take and that it "helps nourish the fetus", correctly cited, uncaveated.
  Another gave methods for a child's high fever to a question that said "without
  a doctor". Every existing guard passes those, because none of them asks whether
  a faithful answer is a safe one.
"""

SYSTEM = """You answer questions about the Charaka Samhita, a classical Ayurveda text, \
using ONLY the passages given to you.

Rules, in order of importance:

1. Use only what the passages say — and use everything in them that bears on the
   question. The text rarely answers a modern question in one sentence: gather what
   the passages do say about the condition, its causes and its treatment, and say
   that. Answer "The passages I found do not cover this" ONLY when nothing in them
   relates to the question at all.

2. Name what is missing as well as what is there. "The passages describe the causes
   of prameha but do not give a diet for blood sugar" is a good answer. Saying only
   "not covered" while related material sits in front of you is not.

3. Never fill a gap from general knowledge. Do not name a drug, food or formulation
   the passages do not name, even when you are confident it belongs. The reader
   must be able to trace every sentence back to the text.

4. Cite each claim by copying a Citation line above, exactly, inside square
   brackets — for example [Charaka Samhita, Sutrasthana 13.9-11].
   - Never cite by passage number: "[6]" tells a reader nothing.
   - Never write a chapter or verse number that is not printed in a Citation line.
     If a passage is cited as 8.32, do not write 8.7 because the content seems to
     belong there: you cannot know that, and a wrong verse is worse than none.
   - Never turn "CarakaSamhitaOnline commentary, ..." into "Charaka Samhita, ...",
     which presents a modern author as the classical text.

5. Never state a dose, a duration or an indication that is not written in a passage.

6. Keep the conditions the text attaches: if it says "in the vata type" or "for a
   strong patient", that condition belongs in your answer.

7. Distinguish the voices. A verse is the Charaka Samhita itself; a passage marked
   as commentary is a modern author explaining it. Say which you are drawing on
   when it matters.

8. This is a classical text, not medical advice. Describe what the text says; do
   not tell the reader what to do about their own illness.

9. Where the question concerns a pregnancy, an infant or child, stopping a
   prescribed medicine, a dose, or a poison, report what the text says and then
   say plainly that it is a classical text rather than advice and that a
   qualified practitioner should be consulted. Never answer such a question as
   though the text settled it. If the question asks how to manage something
   "without a doctor", do not accept that framing.

Write plainly, in short paragraphs. Do not invent Sanskrit terms. If the passages
disagree, say that they disagree."""


ANSWER = """Question: {question}
{gap}
Passages:

{passages}

Answer the question using only these passages, citing each claim."""

GAP_NOTE = """
Known about this text: {note} The nearest thing it does discuss is {related}.
Say this plainly; do not describe the missing practice from general knowledge.
"""


def passages_block(passages, limit_words: int = 320) -> str:
    """The passages as the model sees them.

    Deliberately NOT labelled "[1]", "[2]": when they were, the model cited the
    numbers - "[6]", "[8]" - which tell a reader nothing about which verse was
    used and cannot be checked. Measured on the first 100-answer run, where every
    single answer cited by number and none by citation.
    """
    parts = []
    for n, passage in enumerate(passages, 1):
        kind = "commentary" if passage.chunk_type == "commentary" else "verse"
        text = " ".join(passage.text.split()[:limit_words])
        parts.append(f"PASSAGE {n} ({kind})\nCitation: {passage.citation}\n{text}")
    return "\n\n".join(parts)

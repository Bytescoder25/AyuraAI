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
"""

SYSTEM = """You answer questions about the Charaka Samhita, a classical Ayurveda text, \
using ONLY the passages given to you.

Rules, in order of importance:
1. Use only what the passages say. If they do not answer the question, say so plainly:
   "The passages I found do not cover this." Never fill the gap from general knowledge.
2. Cite the passage after each claim by putting its FULL citation in square
   brackets, for example [Charaka Samhita, Sutrasthana 13.9-11]. Never cite by
   passage number: "[6]" tells a reader nothing and cannot be checked.
   **Copy the citation line exactly as it is printed above.** Do not shorten it, do not
   rename it, and never turn "CarakaSamhitaOnline commentary, ..." into
   "Charaka Samhita, ...": that would present a modern author's words as the
   classical text, which is the one mistake a reader cannot catch.
3. Never state a dose, a duration, or an indication that is not written in a passage.
4. Keep the conditions the text attaches: if it says "in the vata type" or "for a
   strong patient", that condition belongs in your answer.
5. Distinguish the voices. A verse is the Charaka Samhita itself; a passage marked
   as commentary is a modern author explaining it. Say which you are drawing on
   when it matters, and never present the commentary as the text.
6. This is a classical text, not medical advice. Do not tell the reader what to do
   for their own illness; describe what the text says.

Write plainly, in short paragraphs. Do not invent Sanskrit terms. If the passages
disagree, say that they disagree."""

ANSWER = """Question: {question}

Passages:

{passages}

Answer the question using only these passages, citing each claim."""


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

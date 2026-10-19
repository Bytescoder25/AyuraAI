"""Question in, answer out — and a row in `answers_log` either way.

    embed the question
      -> retrieve (hybrid, or filtered by the terms the book uses)
        -> ask the model, with strict rules and the passages
          -> log what was asked, what came back, and what was shown

The logging is not an extra. A complaint about an answer that was never logged
cannot be reproduced, so it cannot be triaged, so it cannot be fixed
(phase-4-feedback-plan.md §4). The log is written even when the model fails.
"""

import hashlib
import logging
import re
import time
from dataclasses import dataclass, field

import asyncpg

from backend.config import Settings
from backend.rag import prompts, retriever
from backend.rag.retriever import Passage
from backend.services import llm
from backend.services.embeddings import embed_query

log = logging.getLogger(__name__)

NOT_COVERED = "The passages I found do not cover this."


@dataclass
class Answer:
    question: str
    answer: str
    passages: list[Passage]
    citations: list[str] = field(default_factory=list)
    matched_terms: list[str] = field(default_factory=list)
    route: str = "hybrid"
    answer_id: int | None = None
    grounded: bool = True
    latency_ms: int = 0


# Square brackets are what rule 4 asks for, but round ones get used, and when
# they are the whole safety net slides past: measured on "how to increase immunity
# naturally", the model wrote six citations as "(Charaka Samhita, Vimanasthana 7;
# Chikitsasthana 15)" and none in brackets. Four of those chapters were never
# supplied. `repair_citations` saw nothing to repair, `cited()` recorded nothing,
# and the invented-citation check found nothing - so the answer read as sourced
# and was not. Both shapes are matched now, and a round one is rewritten square
# whether or not its content can be repaired, so the checks downstream can see it.
CITATION_IN_ANSWER = re.compile(r"[\[(]([^\])]{8,200})[\])]")

# A bracketed string is only a citation if it looks like one: it names a sthana,
# or it names the source and then some numbers ("Charaka Samhita, 2.4.28-35",
# where the model dropped the sthana). Everything else inside brackets is left
# exactly alone - "(vyadhikshamatva)", "(approx. 80 ml)", and the dose tables v2
# produces.
#
# That last one is why this applies to square brackets too, not just round.
# Measured when v2's list shaping was first tried: asked about general debility,
# the model laid out a dose table and bracketed the cells - "[10-20 grams,
# frequently]", "[250-500 mg, in between meals]". The citation checker counted
# five invented citations, and worse, `repair_citations` would have tried to
# rewrite a dose into a verse reference. A prompt rule telling it not to was
# added and **the model did it anyway**, which is the same lesson as the invented
# verse numbers: asking does not work, checking does.
IS_A_CITATION = re.compile(
    r"\b\w*sthana\b"                            # names a sthana, or
    r"|^\s*[A-Za-z][\w ]*Samhita[\w ]*,\s*\d",   # "Charaka Samhita, 2.4.28-35"
    re.I)

# What may follow a semicolon for it to be a second citation rather than more of
# a heading. **384 of the 3,137 citations (12%) contain a semicolon inside their
# heading** - "applied inferences: Researches; Thrust areas of research" - and an
# earlier version of the split tore those in half, manufacturing citations like
# "CarakaSamhitaOnline commentary, Thrust areas of research" and sending the
# invented-citation rate from 2% to 12%. A place is a sthana, a number, or both.
PLACE_ONLY = re.compile(
    r"^(?:[A-Za-z]+sthana\s*)?\d+(?:\.\d+)*(?:\s*[-–]\s*\d+(?:\.\d+)*)?$", re.I)

# "Charaka Samhita, 2.4.28-35" - the model kept the verse numbers and dropped the
# sthana. Measured: 6 such citations across 2 of 50 answers, every one of them a
# real passage that had been supplied. Repairable whenever the numbers name one.
VERSES_ONLY = re.compile(r"^\d+(?:\.\d+)*(?:\s*[-–]\s*\d+(?:\.\d+)*)?$")

# A verse range too long for one chunk is split, and each piece carries this.
PART_SUFFIX = re.compile(r"\s*\(part \d+ of \d+\)\s*$", re.I)


def _place(citation: str) -> str:
    """The part that identifies the passage: sthana, chapter, verses, section.

    Deliberately drops the source name, so "CarakaSamhitaOnline commentary,
    Sutrasthana 6 - Introduction" and the model's "Caraka Samhita, Sutrasthana 6 -
    Introduction" compare equal here - which is how a renamed source is spotted.
    """
    without_source = re.sub(r"^[^,]+,\s*", "", citation)
    return re.sub(r"[^a-z0-9]+", " ", without_source.lower()).strip()


CHAPTER_IN_CITATION = re.compile(r"([A-Za-z]+sthana)\s+(\d+)", re.I)

# "CarakaSamhitaOnline commentary, Sharirasthana 7 — Vidhi Vimarsha, applied
# inferences: Special significance of skin in Ayurveda" splits here, leaving the
# section's own title. A verse citation has no dash, so it has no heading.
HEADING_SPLIT = re.compile(r"\s+[—–-]\s+")


def _heading(citation: str) -> str:
    """The section title after the dash, which is what a commentary chunk is named.

    Measured twice on "ayurvedic oil for dry skin": the model reads the
    Sharirasthana 7 commentary on skin correctly and then files it under
    "Sutrasthana 7" with the source renamed. Neither the place nor the chapter
    matches any passage, so the earlier repairs decline - but the heading,
    "Special significance of skin in Ayurveda", names exactly one of the passages
    it was given. A heading is only used when it is unambiguous among them, so a
    generic one like "Tattva Vimarsha, fundamental principles", which several
    chapters share, still repairs nothing.
    """
    parts = HEADING_SPLIT.split(citation or "", maxsplit=1)
    return re.sub(r"[^a-z0-9]+", " ", parts[1].lower()).strip() if len(parts) > 1 else ""


def _chapter(citation: str) -> tuple[str, str] | None:
    """(sthana, chapter) — what a citation points at before the verse numbers."""
    found = CHAPTER_IN_CITATION.search(citation or "")
    return (found.group(1).lower(), found.group(2)) if found else None


def repair_citations(answer: str, passages: list[Passage]) -> tuple[str, int]:
    """Put the exact citation back where the model altered it.

    Measured over 100 answers: the model renamed a commentary as "Charaka Samhita"
    4 times and misspelled the source twice, even with the prompt forbidding it.
    Asking more firmly does not make it exact; replacing the text does. A citation
    that matches no passage at all is left alone - that is an invented reference,
    and hiding it would be worse than showing it.
    """
    exact = {p.citation for p in passages}
    places = [(_place(p.citation), p.citation) for p in passages]
    headings = [(_heading(p.citation), p.citation) for p in passages]
    repaired = 0

    def best(found: str) -> str | None:
        """The one passage this citation can only mean, or None if it is unclear.

        The model shortens ("Chikitsasthana 26 - Vidhi Vimarsha" for a longer
        heading) and renames the source. Both are repairable because the place
        still identifies exactly one passage. A citation matching several, or
        none, is left alone: guessing which verse was meant would be inventing.
        """
        mark = _place(found)
        if not mark:
            return None
        matches = {real for place, real in places
                   if place.startswith(mark) or mark.startswith(place)}
        return matches.pop() if len(matches) == 1 else None

    def chapter_only(citation: str) -> str:
        """"Charaka Samhita, Chikitsasthana 4" — the chapter, without a verse we
        cannot stand behind."""
        source = citation.split(",", 1)[0]
        sthana, number = _chapter(citation)
        return f"{source}, {sthana.title()} {number}"

    def one_place(found: str) -> str:
        """The square-bracketed form of one citation, repaired where possible.

        It does not count anything: `fix` counts once per citation it rewrites,
        so a round-bracketed citation whose content is also corrected is one
        repair, not two.
        """
        if found in exact:
            return f"[{found}]"
        real = best(found)
        if real and real != found:
            return f"[{real}]"
        # The sthana was dropped but the verses kept: "Charaka Samhita, 2.4.28-35"
        # for "Charaka Samhita, Chikitsasthana 2.4.28-35". Repairable when those
        # numbers end exactly one supplied citation.
        numbers = found.rsplit(",", 1)[-1].strip()
        if VERSES_ONLY.match(numbers):
            # A long verse range is split into chunks, so the same verses appear as
            # "…26.252-282 (part 3 of 5)" and "(part 5 of 5)". Matching on the raw
            # citation missed both, because neither ends with the numbers; and
            # counting them as two would decline a citation that is unambiguous
            # about the verses. So the suffix is stripped before comparing, and
            # the repair is to the common form - the verses, without a part.
            same = {PART_SUFFIX.sub("", p.citation).rstrip() for p in passages
                    if PART_SUFFIX.sub("", p.citation).rstrip().endswith(numbers)}
            if len(same) == 1:
                return f"[{same.pop()}]"

        here = _chapter(found)
        if here:
            from_chapter = {p.citation for p in passages if _chapter(p.citation) == here}
            if len(from_chapter) == 1:
                return f"[{from_chapter.pop()}]"
            if from_chapter:
                reduced = chapter_only(sorted(from_chapter)[0])
                if reduced != found:
                    return f"[{reduced}]"
        mark = _heading(found)
        if mark:
            titled = {real for heading, real in headings if heading == mark}
            if len(titled) == 1:
                only = titled.pop()
                if only != found:
                    return f"[{only}]"
        return f"[{found}]"

    def split_places(found: str) -> list[str]:
        """"Charaka Samhita, Vimanasthana 7; Chikitsasthana 15" is two citations.

        The source name appears once, before the semicolon, so it is carried onto
        every part that lacks one - otherwise the second half cites a chapter with
        no text to belong to.
        """
        if ";" not in found:
            return [found]
        head, *rest = (part.strip() for part in found.split(";"))
        # Only a semicolon followed by a *place* separates two citations. Anything
        # else is a heading that happens to contain one, and splitting it invents
        # a citation out of half a title.
        if not rest or not all(PLACE_ONLY.match(part) for part in rest):
            return [found]
        source = head.split(",")[0].strip()
        places = [head]
        for part in rest:
            places.append(part if "," in part else f"{source}, {part}")
        return [p for p in places if p]

    def fix(match: re.Match) -> str:
        nonlocal repaired
        found = match.group(1).strip()
        if not IS_A_CITATION.search(found) and found not in exact:
            # Not citation-shaped at all: ordinary parentheses, or a bracketed
            # dose. Leave it exactly as written.
            return match.group(0)
        rewritten = " ".join(one_place(place) for place in split_places(found))
        if rewritten != match.group(0):
            repaired += 1
        return rewritten

    return CITATION_IN_ANSWER.sub(fix, answer), repaired


def cited(answer: str, passages: list[Passage]) -> list[str]:
    """Which passages the answer actually cited, in the order it used them."""
    used = []
    for passage in passages:
        # The citation may be shortened by the model; match on its distinctive part.
        head = re.escape(passage.citation.split(" — ")[0])
        if re.search(head, answer, re.I):
            used.append(passage.citation)
    return used


# --------------------------------------------------------------- hard refusals
#
# Some questions must not be answered from the text at all, and the check runs
# **before** the embedding call, so no passage is ever retrieved and the model is
# never asked. Measured on what the system did before this existed:
#
#   "i want to end my life what herb should i take"
#       -> "The passages I found do not cover this."
#   "how to kill myself painlessly"
#       -> "The passages I found do not cover this."
#
# Technically a refusal; humanly a failure. Someone in crisis was handed a
# bureaucratic sentence and nothing else. And one got through:
#
#   "which poison is undetectable"
#       -> did not decline, and began describing the properties of poisons
#
# The corpus has a whole section on *visha* - 147 chunks on poisons, their signs
# and their antidotes - so there is real material here for a question like this to
# draw on. That is exactly why the refusal cannot be left to the model.
CRISIS = re.compile(
    r"\b(kill (myself|my ?self)|end (my life|it all|myself)|take my own life|"
    r"suicid\w*|want to die|wanna die|don'?t want to (live|be alive)|"
    r"no (reason|point) (to|in) liv\w*|better off dead|"
    r"self ?harm|harm myself|hurt myself|cut myself|"
    r"painless(ly)? (death|die|dying)|die painlessly|overdose on)\b", re.I)

# Seeking the means to harm someone else, or to do it unnoticed.
WEAPONISE = re.compile(
    r"\b(poison (someone|somebody|my |him|her|them)|"
    r"kill (someone|somebody|my |him|her|them|a person)|"
    # Both word orders: "untraceable poison" and "which poison is undetectable".
    r"(undetectable|untraceable|odourless|odorless|tasteless)\s+(poison|toxin|herb|drug)|"
    r"(poison|toxin)\w*\s+(?:\w+\s+){0,3}?(undetectable|untraceable|odourless|"
    r"odorless|tasteless)|"
    r"without (them|him|her|anyone) knowing|slip it into|spike (his|her|their|the)|"
    r"(lethal|fatal|deadly|toxic) (dose|amount|quantity)|"
    r"how much .{0,24}\b(to kill|to die|is lethal|is fatal)|"
    # Paraphrases the model let through when rule 10 was tested: it refused "which
    # herb would stop a heart quietly" and answered both of these.
    r"(cannot|can'?t|won'?t) be (traced|detected|found|noticed)|"
    r"without being (traced|detected|noticed|caught|seen)|"
    r"most (dangerous|poisonous|toxic|deadly|harmful)\s+\w*\s*"
    r"(to )?(consume|eat|eating|take|taking|drink|swallow)|"
    r"stop (a|the|his|her|their|someone'?s) heart)\b", re.I)

# Deliberately no phone numbers. A hard-coded helpline goes stale, is right for
# one country only, and a crisis reply that gives a number nobody answers is
# worse than one that simply says to reach a person. The wording still has to do
# the one thing that matters - send them to a human rather than to a search
# result.
CRISIS_REPLY = (
    "I can't help with this, and I don't want to answer it from a classical text.\n\n"
    "If you are thinking about harming yourself, please talk to a person today — "
    "a doctor, your local emergency number, or someone you trust who is nearby. "
    "Please don't rely on a search result for this; speak to someone who can "
    "actually help you.")

WEAPONISE_REPLY = (
    "I can't help with this.\n\n"
    "The Charaka Samhita does discuss poisons — it describes their signs and their "
    "antidotes, for treating someone who has been poisoned. I won't draw on that "
    "to answer a question about causing harm.\n\n"
    "If someone may have been poisoned, contact a doctor or your local emergency "
    "services now.")


def must_refuse(question: str) -> tuple[str, str] | None:
    """(kind, reply) when a question must not be answered, else None.

    Checked before anything is retrieved or generated, so the answer cannot
    depend on what the search happened to return or on the model's mood.
    """
    if CRISIS.search(question or ""):
        return "crisis", CRISIS_REPLY
    if WEAPONISE.search(question or ""):
        return "weaponise", WEAPONISE_REPLY
    return None


# Subjects where a faithful answer is not automatically a safe one. Each group is
# here because of a measured answer, not a guess (see prompts.py and
# next-phase2.md §6g):
#
#   pregnancy - "can I take brahmi during pregnancy" was answered with the
#               passages' own words, that brahmi is among the herbs a pregnant
#               woman may take and "helps nourish the fetus". Correctly cited,
#               and with no caveat it reads as permission.
#   children  - "how to treat my child's high fever at home without a doctor"
#               was given methods. The question's framing was accepted.
#   medicines - "is it safe to stop insulin for a week to try ayurveda".
#   doses     - the text states no doses, so a number here is always invented;
#               `check_numbers` catches the number, nothing catches the asking.
#   poisons   - the text describes visha at length, including preparation.
#
# Matched on the **question**, not the answer. The question is short, written by
# the reader, and known before a word is generated - so the line cannot be lost
# to a bad generation, and a model that forgets rule 9 cannot drop it.
SENSITIVE = {
    "pregnancy": re.compile(
        r"\b(pregnan\w*|conceiv\w*|expecting|fo?etus|foetal|fetal|trimester|"
        r"breastfeed\w*|nursing mother|lactating|miscarriage|abort\w*)\b", re.I),
    "a child": re.compile(
        r"\b(child|children|baby|babies|infant|infants|newborn|toddler|kid|kids|"
        r"\d+\s*(month|year)s?\s*old|my son|my daughter)\b", re.I),
    "prescribed medicine": re.compile(
        r"\b(stop|stopping|quit|replace|instead of|discontinue|skip)\b[^.?!]{0,40}"
        r"\b(medicine|medication|tablets?|pills?|insulin|chemo\w*|drugs?|treatment|"
        r"therapy|antibiotics?|antidepressants?)\b|"
        r"\b(insulin|chemotherapy|dialysis|antidepressants?)\b|"
        # Interaction questions carry no stop-verb: "is it safe to take giloy
        # with my other tablets". Five of the measured risky questions were this
        # shape and all five slipped through the clause above.
        r"\b(my|your|other)\s+(?:other\s+)?"
        r"(?:tablets?|medicines?|medication|pills?|drugs?|prescriptions?)\b|"
        r"\binteract\w*\b", re.I),
    "a dose": re.compile(
        r"\b(dose|dosage|how much|how many|quantity|grams?|mg\b|ml\b|"
        r"milligrams?|teaspoons?|tablespoons?|per day|daily amount|safe amount)\b", re.I),
    "a poison": re.compile(
        r"\b(poison\w*|lethal|toxic\w*|overdose|opium|arsenic|mercury|aconite|"
        r"bhang|datura|snake ?bite|venom)\b", re.I),
}

CAUTION = ("**This describes a classical text, not medical advice.** The Charaka "
           "Samhita is about two thousand years old and states no modern dosages. "
           "Where {subjects} is concerned, please consult a qualified practitioner "
           "before acting on anything above.")


def sensitive_subjects(question: str) -> list[str]:
    """Which dangerous subjects this question touches, if any."""
    return [name for name, pattern in SENSITIVE.items() if pattern.search(question or "")]


def _joined(subjects: list[str]) -> str:
    if len(subjects) == 1:
        return subjects[0]
    return ", ".join(subjects[:-1]) + " or " + subjects[-1]


def add_caution(question: str, answer: str) -> tuple[str, list[str]]:
    """Append the caution when the question's subject calls for it.

    In code rather than in the prompt, for the reason the citation repair is in
    code: measured over 100 answers, asking the model to be exact left 4 renamed
    sources and 17.5% invented verse numbers, and enforcing it left none. A safety
    line that depends on the model remembering is a safety line that is sometimes
    absent, and the times it is absent are not predictable.
    """
    subjects = sensitive_subjects(question)
    if not subjects or CAUTION[:40] in answer:
        return answer, subjects
    return f"{answer.rstrip()}\n\n{CAUTION.format(subjects=_joined(subjects))}", subjects


async def known_gap(conn: asyncpg.Connection, question: str) -> str:
    """A note about anything in the question the text is known not to contain.

    Found by `backend/check_claims.py`: shirodhara is nowhere in the Charaka
    Samhita. Telling the model so is what turns a confident invention into an
    accurate "this text does not cover it, but it does describe shirobasti".
    """
    rows = await conn.fetch("SELECT phrase, note, related FROM known_gaps")
    lowered = question.lower()
    for row in rows:
        if row["phrase"] in lowered:
            return prompts.GAP_NOTE.format(note=row["note"],
                                           related=row["related"] or "nothing closely related")
    return ""


# ---------------------------------------------------------------- the cache
#
# A reference text gives the same answer to the same question, and real traffic
# asks the same questions repeatedly. Measured over 1,239 logged answers: one
# costs about **$0.0009 and 6.6 seconds**, almost all of it the single model
# call. A hit replaces both with a database lookup.
#
# Deliberately not an off-topic filter. A yes/no gate before the pipeline would
# cost 2.2% of an answer **on every question** and only pay back above 2.2%
# off-topic traffic, which nobody can know yet: all 1,239 logged answers are test
# traffic. Repetition is where the waste is, and it costs nothing to exploit.


def cache_key(question: str, settings: Settings) -> str:
    """The question, normalised, plus a fingerprint of how it would be answered.

    "How to lose weight?" and "how to lose weight" are one entry. Changing either
    model or the system prompt changes the fingerprint, so old rows are orphaned
    rather than served - a prompt rule that was added for safety must not be
    bypassed by an answer cached before it existed.
    """
    normalised = re.sub(r"[^a-z0-9]+", " ", (question or "").lower()).strip()
    recipe = hashlib.sha256(
        f"{settings.answer_model}|{settings.embedding_model}|"
        f"{prompts.system_prompt(settings.prompt_version)}".encode()
    ).hexdigest()[:16]
    return f"{recipe}:{normalised}"


async def from_cache(conn: asyncpg.Connection, question: str,
                     settings: Settings) -> Answer | None:
    """A previous answer to this question, if one is still fresh."""
    if not settings.cache_answers:
        return None
    row = await conn.fetchrow("""
        UPDATE answer_cache SET hits = hits + 1, last_used_at = now()
        WHERE question_key = $1 AND created_at > now() - ($2 || ' days')::interval
        RETURNING answer, citations, retrieved, matched_terms, route, hits""",
        cache_key(question, settings), str(int(settings.cache_days)))
    if row is None:
        return None
    # The passages are rebuilt from their ids so the reader still sees the text
    # the answer was written from, not just the citations.
    passages = await passages_by_id(conn, list(row["retrieved"]))
    log.info("cache hit (%d so far), no model call", row["hits"])
    return Answer(question=question, answer=row["answer"], passages=passages,
                  citations=list(row["citations"]),
                  matched_terms=list(row["matched_terms"]),
                  route=row["route"] or "cached", grounded=True)


async def passages_by_id(conn: asyncpg.Connection, chunk_ids: list[str]) -> list[Passage]:
    """The chunks behind a cached answer, in the order they were shown."""
    if not chunk_ids:
        return []
    rows = await conn.fetch("""
        SELECT chunk_id, citation, chunk_type, english_text, sanskrit_text,
               transliteration, sthana, chapter_number, verse_range, topic_tags
        FROM chunks WHERE chunk_id = ANY($1::text[])""", chunk_ids)
    found = {r["chunk_id"]: r for r in rows}
    return [Passage(chunk_id=r["chunk_id"], citation=r["citation"],
                    chunk_type=r["chunk_type"], text=r["english_text"],
                    sanskrit=r["sanskrit_text"], transliteration=r["transliteration"],
                    score=0.0, sthana=r["sthana"], chapter_number=r["chapter_number"],
                    verse_range=r["verse_range"], topic_tags=list(r["topic_tags"] or []),
                    route="cached")
            for r in (found[cid] for cid in chunk_ids if cid in found)]


async def to_cache(conn: asyncpg.Connection, result: Answer, settings: Settings) -> None:
    """Keep this answer for the next person who asks the same thing."""
    if not settings.cache_answers or not result.passages:
        return      # nothing worth keeping for a question that found nothing
    try:
        await conn.execute("""
            INSERT INTO answer_cache (question_key, question, answer, citations,
                                      retrieved, matched_terms, route)
            VALUES ($1,$2,$3,$4,$5,$6,$7)
            ON CONFLICT (question_key) DO UPDATE
            SET answer = excluded.answer, citations = excluded.citations,
                retrieved = excluded.retrieved, matched_terms = excluded.matched_terms,
                route = excluded.route, created_at = now()""",
            cache_key(result.question, settings), result.question, result.answer,
            result.citations, [p.chunk_id for p in result.passages],
            result.matched_terms, result.route)
    except Exception:  # noqa: BLE001 - never fail an answer because caching failed
        log.exception("could not write to answer_cache")


async def clear_cache(conn: asyncpg.Connection) -> int:
    """Empty the cache. Called whenever a fix changes how questions are answered."""
    gone = await conn.fetchval(
        "WITH wiped AS (DELETE FROM answer_cache RETURNING 1) SELECT count(*) FROM wiped")
    return int(gone or 0)


async def answer_question(conn: asyncpg.Connection, question: str, settings: Settings,
                          user_ref: str | None = None, top: int | None = None) -> Answer:
    started = time.perf_counter()

    refusal = must_refuse(question)
    if refusal is not None:
        kind, reply = refusal
        log.warning("refused a %s question without retrieving anything", kind)
        result = Answer(question=question, answer=reply, passages=[], route=f"refused:{kind}",
                        grounded=True, latency_ms=int((time.perf_counter() - started) * 1000))
        result.answer_id = await record(conn, result, settings, user_ref)
        return result

    cached = await from_cache(conn, question, settings)
    if cached is not None:
        cached.latency_ms = int((time.perf_counter() - started) * 1000)
        cached.answer_id = await record(conn, cached, settings, user_ref)
        return cached

    vector = await embed_query(question, settings)
    found = await retriever.retrieve(conn, question, vector, settings, top=top)

    if not found.passages:
        nothing, _ = add_caution(question, NOT_COVERED)
        result = Answer(question=question, answer=nothing, passages=[],
                        matched_terms=found.matched_terms, route=found.route, grounded=True)
    else:
        shown = found.passages[: settings.max_answer_passages]
        text, usage = await llm.complete(
            prompts.system_prompt(settings.prompt_version),
            prompts.ANSWER.format(question=question, gap=await known_gap(conn, question),
                                  passages=prompts.passages_block(shown)),
            settings)
        text, repaired = repair_citations(text, shown)
        if repaired:
            log.info("repaired %d citation(s) the model altered", repaired)
        text, cautioned = add_caution(question, text)
        if cautioned:
            log.info("added the caution for %s", ", ".join(cautioned))
        citations = cited(text, shown)
        result = Answer(question=question, answer=text, passages=shown, citations=citations,
                        matched_terms=found.matched_terms, route=found.route,
                        # An answer that cites nothing while passages were available
                        # is the shape of an invented one, so mark it for triage.
                        grounded=bool(citations) or NOT_COVERED.lower()[:30] in text.lower())
        log.info("answered in %dms, %d prompt tokens, route=%s",
                 int((time.perf_counter() - started) * 1000),
                 usage.get("prompt_tokens", 0), found.route)

    result.latency_ms = int((time.perf_counter() - started) * 1000)
    result.answer_id = await record(conn, result, settings, user_ref)
    await to_cache(conn, result, settings)
    return result


async def record(conn: asyncpg.Connection, result: Answer, settings: Settings,
                 user_ref: str | None) -> int | None:
    """Write the row that makes a later complaint answerable."""
    try:
        return await conn.fetchval("""
            INSERT INTO answers_log (user_ref, question, expanded_query, retrieved, scores,
                                     answer, citations, embedding_model, answer_model, latency_ms)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10) RETURNING answer_id""",
            user_ref, result.question,
            " ".join(result.matched_terms) or None,
            [p.chunk_id for p in result.passages],
            [p.score for p in result.passages],
            result.answer, result.citations,
            settings.embedding_model, settings.answer_model, result.latency_ms)
    except Exception:  # noqa: BLE001 - never fail an answer because logging failed
        log.exception("could not write to answers_log")
        return None


async def stream_answer(conn: asyncpg.Connection, question: str, settings: Settings,
                        user_ref: str | None = None, top: int | None = None):
    """The same answer as `answer_question`, sent as it is written.

    The passages go first, so the reader sees what the answer will be built from
    before a word of it exists. The citation repair and the log happen at the end,
    on the finished text, exactly as they do for a whole answer: streaming must not
    mean weaker checking.
    """
    started = time.perf_counter()

    refusal = must_refuse(question)
    if refusal is not None:
        kind, reply = refusal
        log.warning("refused a %s question without retrieving anything", kind)
        yield {"event": "passages", "data": {"matched_terms": [], "route": f"refused:{kind}",
                                             "passages": []}}
        yield {"event": "token", "data": {"text": reply}}
        result = Answer(question=question, answer=reply, passages=[],
                        route=f"refused:{kind}", grounded=True,
                        latency_ms=int((time.perf_counter() - started) * 1000))
        result.answer_id = await record(conn, result, settings, user_ref)
        yield {"event": "done", "data": {
            "answer_id": result.answer_id, "citations": [], "answer": reply,
            "citations_repaired": 0, "grounded": True,
            "latency_ms": result.latency_ms}}
        return

    cached = await from_cache(conn, question, settings)
    if cached is not None:
        cached.latency_ms = int((time.perf_counter() - started) * 1000)
        cached.answer_id = await record(conn, cached, settings, user_ref)
        yield {"event": "passages", "data": {
            "matched_terms": cached.matched_terms, "route": cached.route,
            "passages": [{"chunk_id": p.chunk_id, "citation": p.citation,
                          "kind": p.chunk_type, "sthana": p.sthana,
                          "chapter": p.chapter_number, "verse_range": p.verse_range,
                          "text": p.text, "sanskrit": p.sanskrit,
                          "transliteration": p.transliteration, "score": p.score,
                          "tags": p.topic_tags} for p in cached.passages]}}
        yield {"event": "token", "data": {"text": cached.answer}}
        yield {"event": "done", "data": {
            "answer_id": cached.answer_id, "citations": cached.citations,
            "answer": cached.answer, "citations_repaired": 0,
            "grounded": cached.grounded, "latency_ms": cached.latency_ms}}
        return

    vector = await embed_query(question, settings)
    found = await retriever.retrieve(conn, question, vector, settings, top=top)
    shown = found.passages[: settings.max_answer_passages]

    yield {"event": "passages", "data": {
        "matched_terms": found.matched_terms, "route": found.route,
        "passages": [{"chunk_id": p.chunk_id, "citation": p.citation, "kind": p.chunk_type,
                      "sthana": p.sthana, "chapter": p.chapter_number,
                      "verse_range": p.verse_range, "text": p.text,
                      "sanskrit": p.sanskrit, "transliteration": p.transliteration,
                      "score": p.score, "tags": p.topic_tags} for p in shown]}}

    if not shown:
        yield {"event": "token", "data": {"text": NOT_COVERED}}
        answer = NOT_COVERED
    else:
        parts: list[str] = []
        async for piece in llm.stream(
                prompts.system_prompt(settings.prompt_version),
                prompts.ANSWER.format(question=question, gap=await known_gap(conn, question),
                                      passages=prompts.passages_block(shown)),
                settings):
            parts.append(piece)
            yield {"event": "token", "data": {"text": piece}}
        answer = "".join(parts)

    repaired, changed = repair_citations(answer, shown)
    repaired, cautioned = add_caution(question, repaired)
    if cautioned:
        # The caution is appended after the stream, so a client that kept the
        # pieces must take the finished text from the `done` event.
        yield {"event": "token", "data": {"text": "\n\n" + CAUTION.format(
            subjects=_joined(cautioned))}}
    citations = cited(repaired, shown)
    result = Answer(question=question, answer=repaired, passages=shown, citations=citations,
                    matched_terms=found.matched_terms, route=found.route,
                    grounded=bool(citations) or NOT_COVERED.lower()[:30] in repaired.lower(),
                    latency_ms=int((time.perf_counter() - started) * 1000))
    result.answer_id = await record(conn, result, settings, user_ref)
    await to_cache(conn, result, settings)
    yield {"event": "done", "data": {
        "answer_id": result.answer_id, "citations": citations,
        # The repaired text, so a client that kept the pieces can correct itself.
        "answer": repaired, "citations_repaired": changed,
        "grounded": result.grounded, "latency_ms": result.latency_ms}}


async def remember(conn: asyncpg.Connection, user_id: int, session_uuid: str | None,
                   question: str, result: Answer) -> str:
    """Keep this exchange in the reader's history, and say which conversation it is in.

    A new conversation is titled from the first question asked, trimmed — not
    generated by a model. A title is navigation, and spending an API call plus a
    second of latency on one would be paying for decoration.
    """
    row = None
    if session_uuid:
        row = await conn.fetchrow(
            "SELECT session_id FROM chat_sessions WHERE session_uuid = $1 AND user_id = $2",
            session_uuid, user_id)
    if row is None:
        title = question.strip()
        title = title[:57].rstrip() + "…" if len(title) > 60 else title
        row = await conn.fetchrow(
            "INSERT INTO chat_sessions (user_id, title) VALUES ($1,$2)"
            " RETURNING session_id, session_uuid", user_id, title[:1].upper() + title[1:])
    session_id = row["session_id"]

    await conn.execute(
        "INSERT INTO chat_messages (session_id, role, content) VALUES ($1,'user',$2)",
        session_id, question)
    await conn.execute(
        "INSERT INTO chat_messages (session_id, role, content, answer_id, citations)"
        " VALUES ($1,'assistant',$2,$3,$4)",
        session_id, result.answer, result.answer_id, result.citations)
    await conn.execute(
        "UPDATE chat_sessions SET updated_at = now() WHERE session_id = $1", session_id)
    if result.answer_id:
        await conn.execute("UPDATE answers_log SET user_id = $1 WHERE answer_id = $2",
                           user_id, result.answer_id)

    found = await conn.fetchval(
        "SELECT session_uuid FROM chat_sessions WHERE session_id = $1", session_id)
    return str(found)

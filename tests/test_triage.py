"""The triage tool, and the two bugs it had on its first run.

Both were found by using it rather than by reading it, which is the argument for
these tests existing at all:

1. It said *"every word in the question is already in the dictionary"* for
   "home remedy for acid reflux", where the dictionary knew **no** word of it.
   It only listed phrases that had a lookalike, then reported the absence of a
   list as the absence of a problem.
2. Adding `"leech therapy" -> jalauka` sent *"smoking therapy in ayurveda"* to
   jalauka, because the fuzzy matcher scores "therapy" against "leech therapy" at
   0.57, over the 0.5 typo floor. A fix that breaks other questions is not a fix.

These need Postgres, because the thing under test is trigram similarity and the
real vocabulary; a fake would be testing the fake.
"""

import asyncio
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend import triage  # noqa: E402
from backend.rag import retriever  # noqa: E402
from backend.config import get_settings  # noqa: E402


def run(coro):
    return asyncio.run(coro)


async def _with_conn(work):
    import asyncpg
    conn = await asyncpg.connect(get_settings().database_url)
    try:
        return await work(conn)
    finally:
        await conn.close()


def ask(work):
    return run(_with_conn(work))


try:
    ask(lambda c: c.fetchval("SELECT 1"))
except Exception as error:  # noqa: BLE001 - no database, no point running these
    pytest.skip(f"triage tests need Postgres: {error}", allow_module_level=True)


# --- the fragment guard -----------------------------------------------------

def test_a_word_of_the_phrase_is_no_longer_the_guard_s_business():
    """The retriever fixed this class structurally, so the guard must not re-flag it.

    "therapy" does score 0.57 against "leech therapy", and that once sent "smoking
    therapy in ayurveda" to *jalauka*. `match_terms` now refuses a probe that **is**
    a word of the phrase, so the hijack is impossible. While `fragment_risk` still
    flagged it, it refused `"gain weight" -> karshya` as well - correct and safe,
    blocked because its own word "weight" looked dangerous.
    """
    assert ask(lambda c: triage.fragment_risk(c, "leech therapy", "jalauka")) == []
    assert ask(lambda c: triage.fragment_risk(c, "gain weight", "karshya")) == []


def test_the_retriever_is_what_now_protects_that_case():
    """The guard was dropped only because the real code refuses it. Prove that."""
    try:
        ask(lambda c: triage.add_synonym(c, "leech therapy=jalauka"))
        # "therapy" alone must still reach nothing, with the phrase in the table.
        assert ask(lambda c: retriever.match_terms(c, "smoking therapy in ayurveda")) == []
        assert ask(lambda c: retriever.match_terms(c, "steam therapy benefits")) == []
        # and the phrase itself still works
        assert "jalauka" in ask(lambda c: retriever.match_terms(c, "what is leech therapy used for"))
    finally:
        ask(lambda c: c.execute("DELETE FROM synonyms WHERE phrase = 'leech therapy'"))


def test_a_single_word_phrase_has_no_fragment_risk():
    """There is no fragment of a one-word phrase, so nothing to collide with."""
    assert ask(lambda c: triage.fragment_risk(c, "leech", "jalauka")) == []
    assert ask(lambda c: triage.fragment_risk(c, "acidity", "amlapitta")) == []


def test_a_phrase_of_two_distinctive_words_is_allowed():
    """The guard must not refuse every multi-word phrase, only ambiguous ones.

    "reflux" resembles only "acid reflux", so it reaches exactly one term and
    carries no risk. An earlier version of the guard refused this too, which would
    have made it useless: almost every two-word phrase trips a length-based rule.
    """
    assert ask(lambda c: triage.fragment_risk(c, "acid reflux", "amlapitta")) == []


def test_add_synonym_refuses_a_property_word():
    """The measured near miss: *vishada* reads like "dejection" and in this corpus
    is a `quality` glossed "non-slimy", used of blood texture. Pointing "anxiety"
    at it would have answered from bloodletting passages."""
    with pytest.raises(SystemExit):
        ask(lambda c: triage.add_synonym(c, "anxiety=vishada"))


def test_a_property_word_can_still_be_forced():
    """Sometimes the property really is the subject, so the refusal is not absolute."""
    try:
        ask(lambda c: triage.add_synonym(c, "non slimy=vishada", force=True))
        assert ask(lambda c: c.fetchval(
            "SELECT tag FROM synonyms WHERE phrase = 'non slimy'")) == "vishada"
    finally:
        ask(lambda c: c.execute("DELETE FROM synonyms WHERE phrase = 'non slimy'"))


def test_add_synonym_rejects_a_tag_that_is_not_a_real_term():
    with pytest.raises(SystemExit):
        ask(lambda c: triage.add_synonym(c, "whatever=not_a_real_tag"))


def test_add_synonym_wants_a_phrase_and_a_tag():
    with pytest.raises(SystemExit):
        ask(lambda c: triage.add_synonym(c, "no equals sign here"))


# --- the evidence it gathers ------------------------------------------------

def test_plain_english_words_are_reported_as_unknown():
    """The first bug: a question of ordinary words must not look fully understood.

    Nothing in the dictionary knows "acid reflux" as English, so every phrase of
    it is unknown and the tool has to say so.
    """
    seen = ask(lambda c: triage.dictionary_check(c, "home remedy for reflux"))
    unknown = {u["phrase"] for u in seen["unknown"]}
    assert "reflux" in unknown
    assert "remedy" in unknown


def test_a_known_phrase_is_reported_as_known():
    seen = ask(lambda c: triage.dictionary_check(c, "is licorice good for cough"))
    assert any(k["phrase"] == "licorice" and k["tag"] == "yashtimadhu"
               for k in seen["known"])


def test_the_terms_a_question_landed_on_are_reported():
    """So an operator can see where the search drifted to."""
    ids = ask(lambda c: c.fetch(
        "SELECT chunk_id FROM chunks WHERE 'jalauka' = ANY(mentions_flat) LIMIT 3"))
    landed = ask(lambda c: triage.terms_landed_on(c, [r["chunk_id"] for r in ids]))
    assert "jalauka" in dict(landed)


# --- the tool and the schema must not drift apart ---------------------------

def test_the_seven_causes_match_the_schema():
    """`CAUSES` and the CHECK constraint have to name the same seven things.

    If someone adds a cause to one and not the other, triage writes a value the
    database rejects - at the moment of recording a complaint, which is the worst
    moment to discover it.
    """
    sql = (ROOT / "embedding" / "db_setup.sql").read_text(encoding="utf-8")
    block = re.search(r"cause\s+text\s+CHECK\s*\(cause\s+IN\s*\((.*?)\)\)", sql, re.S)
    assert block, "could not find the cause CHECK constraint in db_setup.sql"
    assert set(re.findall(r"'([a-z_]+)'", block.group(1))) == set(triage.CAUSES)


def test_every_cause_says_what_it_is_and_what_to_do():
    for name, pair in triage.CAUSES.items():
        what, fix = pair
        assert what and fix, name

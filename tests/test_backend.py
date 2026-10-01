"""The API: what it promises, and the rules that must not drift.

Pure logic is tested directly. The tests that need Postgres skip themselves when
it is not reachable, so the suite still runs on a machine without a database.
"""

import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.config import Settings  # noqa: E402
from backend.rag import pipeline, prompts  # noqa: E402
from backend.rag.retriever import Passage, _words  # noqa: E402


def passage(citation="Charaka Samhita, Sutrasthana 13.9-11", kind="verse", text="Ghee is best."):
    return Passage(chunk_id="x", citation=citation, chunk_type=kind, text=text, score=0.5,
                   sthana="Sutrasthana", chapter_number=13, verse_range="9-11", topic_tags=[])


# ---------------------------------------------------------------- settings

def test_sqlalchemy_url_is_converted_for_asyncpg():
    """asyncpg cannot parse SQLAlchemy's +driver form; the service must not care."""
    s = Settings(database_url="postgresql+asyncpg://u:p@localhost:5432/db", openai_api_key="k")
    assert s.database_url == "postgresql://u:p@localhost:5432/db"


def test_a_plain_url_is_left_alone():
    s = Settings(database_url="postgresql://u:p@localhost/db", openai_api_key="k")
    assert s.database_url == "postgresql://u:p@localhost/db"


def test_the_measured_defaults_are_the_defaults():
    """8 passages and 0.7 vector weight are what the 500-question test settled on."""
    s = Settings(database_url="postgresql://x", openai_api_key="k")
    assert s.retrieve_top == 8
    assert s.vector_weight == 0.7
    assert s.embedding_model == "text-embedding-3-large"


# ---------------------------------------------------------------- retrieval helpers

def test_question_words_drop_the_noise_and_keep_the_subject():
    """Only words that could name something the book has a term for survive;
    "best" is a judgement, not a subject, so it goes with the rest of the noise."""
    assert _words("what is the best treatment for fever?") == ["treatment", "fever"]


def test_an_empty_question_matches_nothing():
    assert _words("what is the ???") == []


# ---------------------------------------------------------------- grounding

def test_an_answer_is_credited_to_the_passages_it_cites():
    passages = [passage(), passage(citation="Charaka Samhita, Nidanasthana 1.35-36")]
    answer = "Fasting is advised [Charaka Samhita, Sutrasthana 13.9-11]."
    assert pipeline.cited(answer, passages) == ["Charaka Samhita, Sutrasthana 13.9-11"]


def test_an_answer_citing_nothing_is_reported_as_such():
    """An answer with passages available but no citation is the shape of an
    invented one, and must be visible to triage rather than silently fine."""
    assert pipeline.cited("Ghee is good for you.", [passage()]) == []


# ---------------------------------------------------------------- the prompt

def test_the_prompt_shows_each_passage_with_its_citation_and_kind():
    block = prompts.passages_block([passage(), passage(kind="commentary")])
    assert "PASSAGE 1 (verse)" in block
    assert "Citation: Charaka Samhita, Sutrasthana 13.9-11" in block
    assert "PASSAGE 2 (commentary)" in block


def test_passages_are_not_labelled_with_brackets():
    """Bracketed labels made the model cite "[6]" instead of the verse - useless
    to a reader and impossible to check. Measured over 100 answers."""
    block = prompts.passages_block([passage(), passage()])
    assert "[1]" not in block and "[2]" not in block


def test_the_prompt_forbids_citing_by_number():
    assert "never cite by" in prompts.SYSTEM.lower()


def test_the_rules_that_protect_the_reader_are_in_the_prompt():
    """Each of these exists because of something measured. If one disappears,
    the measurement that justified it is in backend/measure_answers.py."""
    import re
    for rule in ("use only what the passages say",          # no outside knowledge
                 "never state a dose",                       # 0% invented doses, keep it
                 "not medical advice",
                 "never cite by passage number",             # it cited "[6]" 100/100 times
                 "presents a modern author as the classical text",
                 "never write a chapter or verse number that is not printed"):
        assert rule in re.sub(r"\s+", " ", prompts.SYSTEM.lower())


def test_the_prompt_tells_it_to_use_partial_material():
    """15% of answers gave nothing while holding relevant chapters. The rule that
    fixes that must stay: say what the passages DO cover."""
    import re
    # the prompt is wrapped for reading; a rule must not depend on where it wraps
    lowered = re.sub(r"\s+", " ", prompts.SYSTEM.lower())
    assert "use everything in them that bears on the question" in lowered
    assert "only when nothing in them" in lowered
    assert "name what is missing as well as what is there" in lowered


# ---------------------------------------------------------------- the API, if a database is there

@pytest.fixture(scope="module")
def client():
    if not os.environ.get("DATABASE_URL") and not (ROOT / ".env").exists():
        pytest.skip("no DATABASE_URL")
    from fastapi.testclient import TestClient

    from backend.main import app
    try:
        with TestClient(app) as c:
            c.get("/health").raise_for_status()
            yield c
    except Exception as error:  # noqa: BLE001
        pytest.skip(f"database not reachable: {error}")


def test_health_reports_the_corpus_and_the_model(client):
    body = client.get("/health").json()
    assert body["database"] is True
    assert body["chunks_embedded"] == 3137
    # A query embedded by a different model than the corpus silently breaks search.
    assert body["corpus_embedded_with"] == [body["embedding_model"]]
    assert body["warning"] is None


def test_search_routes_a_known_term_to_the_tag_filter(client):
    """"tulsi" is not in the text; "surasa" is. The term must filter, not be
    glued onto the embedded query - that was measured and did nothing."""
    body = client.get("/search", params={"q": "what is tulsi used for", "top": 4}).json()
    assert "surasa" in body["matched_terms"]
    assert body["route"] == "term-filtered"
    assert body["passages"]


def test_every_passage_comes_back_with_a_citation(client):
    body = client.get("/search", params={"q": "treatment for fever", "top": 5}).json()
    assert body["passages"]
    for p in body["passages"]:
        assert p["citation"].startswith(("Charaka Samhita", "CarakaSamhitaOnline"))
        assert p["chunk_id"] and p["text"]


def test_a_browsed_verse_brings_its_commentary(client):
    body = client.get("/verse/Sutrasthana/13/9").json()
    kinds = {p["kind"] for p in body["passages"]}
    assert "verse" in kinds


def test_a_verse_that_does_not_exist_is_a_404(client):
    assert client.get("/verse/Sutrasthana/13/9999").status_code == 404


def test_a_question_that_is_too_short_is_refused(client):
    assert client.post("/ask", json={"question": "hi"}).status_code == 422


def test_feedback_about_an_unknown_answer_is_refused(client):
    assert client.post("/feedback", json={"answer_id": 10**9, "verdict": "bad"}).status_code == 404


# ---------------------------------------------------------------- citation repair

def test_a_renamed_source_is_put_back():
    """The model turned "CarakaSamhitaOnline commentary, ..." into "Charaka
    Samhita, ..." four times in 100 answers - presenting a modern author as the
    classical text. The code restores the real citation rather than asking nicely."""
    given = [passage(citation="CarakaSamhitaOnline commentary, Sutrasthana 6 — Introduction",
                     kind="commentary")]
    answer = "Seasons matter [Charaka Samhita, Sutrasthana 6 — Introduction]."
    fixed, repaired = pipeline.repair_citations(answer, given)
    assert repaired == 1
    assert "CarakaSamhitaOnline commentary, Sutrasthana 6 — Introduction" in fixed


def test_a_misspelled_source_is_put_back():
    given = [passage(citation="CarakaSamhitaOnline commentary, Sutrasthana 14 — Vidhi Vimarsha",
                     kind="commentary")]
    answer = "See [CharakaSamhitaOnline commentary, Sutrasthana 14 — Vidhi Vimarsha]."
    fixed, repaired = pipeline.repair_citations(answer, given)
    assert repaired == 1
    assert "[CarakaSamhitaOnline commentary, Sutrasthana 14 — Vidhi Vimarsha]" in fixed


def test_an_invented_citation_is_left_visible():
    """A reference to a verse that was never given is not repaired: it must stay
    visible, because hiding it would turn a detectable fault into a silent one."""
    given = [passage(citation="Charaka Samhita, Sutrasthana 13.9-11")]
    answer = "It says so [Charaka Samhita, Chikitsasthana 8.111-119]."
    fixed, repaired = pipeline.repair_citations(answer, given)
    assert repaired == 0
    assert "Chikitsasthana 8.111-119" in fixed


def test_an_exact_citation_is_untouched():
    given = [passage()]
    answer = "Ghee is best [Charaka Samhita, Sutrasthana 13.9-11]."
    assert pipeline.repair_citations(answer, given) == (answer, 0)


def test_a_shortened_citation_is_expanded_to_the_real_one():
    """The model writes "Chikitsasthana 26 — Vidhi Vimarsha" for a passage whose
    heading continues. It means exactly one passage, so it can be repaired."""
    given = [passage(citation="CarakaSamhitaOnline commentary, Chikitsasthana 26 — "
                              "Vidhi Vimarsha, applied inferences: Hair care", kind="commentary")]
    answer = "See [Charaka Samhita, Chikitsasthana 26 — Vidhi Vimarsha]."
    fixed, repaired = pipeline.repair_citations(answer, given)
    assert repaired == 1
    assert "applied inferences: Hair care" in fixed


def test_an_ambiguous_citation_is_not_guessed():
    """Two passages from the same chapter: a bare chapter citation could mean
    either, so it stays as it is - and counts as no repair, because nothing changed."""
    given = [passage(citation="Charaka Samhita, Chikitsasthana 26.1-10"),
             passage(citation="Charaka Samhita, Chikitsasthana 26.11-20")]
    answer = "It says [Charaka Samhita, Chikitsasthana 26]."
    fixed, repaired = pipeline.repair_citations(answer, given)
    assert repaired == 0
    assert "Chikitsasthana 26]" in fixed


def test_a_constructed_verse_number_is_corrected_when_only_one_passage_fits():
    """17.5% of answers cited a verse they were never given - "Sharirasthana 8.7"
    for a passage cited as 8.32. One passage from that chapter means we know what
    was meant."""
    given = [passage(citation="Charaka Samhita, Sharirasthana 8.32 (part 1 of 3)")]
    fixed, repaired = pipeline.repair_citations("It says [Charaka Samhita, Sharirasthana 8.7].", given)
    assert repaired == 1
    assert "Sharirasthana 8.32 (part 1 of 3)" in fixed


def test_a_constructed_verse_number_falls_back_to_the_chapter():
    """Several passages from that chapter: which verse was meant is not knowable,
    so the citation claims only the chapter rather than guessing."""
    given = [passage(citation="Charaka Samhita, Chikitsasthana 4.100-110"),
             passage(citation="Charaka Samhita, Chikitsasthana 4.120-130")]
    fixed, repaired = pipeline.repair_citations("See [Charaka Samhita, Chikitsasthana 4.197-209].", given)
    assert repaired == 1
    assert "[Charaka Samhita, Chikitsasthana 4]" in fixed
    assert "4.197-209" not in fixed


def test_a_citation_to_an_unrelated_chapter_is_still_left_visible():
    given = [passage(citation="Charaka Samhita, Sutrasthana 13.9-11")]
    fixed, repaired = pipeline.repair_citations("Wrong [Charaka Samhita, Kalpasthana 7.2].", given)
    assert repaired == 0 and "Kalpasthana 7.2" in fixed


# ---------------------------------------------------------------- claim checking

def test_english_inflections_are_not_mistaken_for_sanskrit():
    """The system word list holds base forms only, so "recommended" and
    "emphasizes" were being reported as added Sanskrit terms."""
    import json as _json
    import sys as _sys
    _sys.path.insert(0, str(ROOT / "processing"))
    import vocab as V

    from backend.check_claims import looks_english
    english = V.english_words(_json.loads((ROOT / "processing" / "vocab.json").read_text()))
    for word in ("recommended", "emphasizes", "obstructing", "aggravated", "properties"):
        assert looks_english(word, english), word
    for word in ("chyawanprash", "virechana", "prameha"):
        assert not looks_english(word, english), word


def test_modern_english_is_not_treated_as_a_claim_but_every_term_is():
    """"lifestyle" and "detox" are missing from a 1913 word list yet are not claims
    about the text. Every real term must survive, including ones with no
    Sanskrit-looking letters: a checker that misses is worse than a noisy one."""
    from backend.check_claims import sanskrit_words
    found = sanskrit_words("a lifestyle detox with chyawanprash and virechana", {"the", "of"})
    assert found == {"chyawanprash", "virechana"}


def test_a_plural_term_is_not_reported_as_new():
    from backend.check_claims import term_key
    assert term_key("doshas") == term_key("dosha") == "dosha"


def test_the_book_itself_is_not_a_claim():
    from backend.check_claims import sanskrit_words
    assert sanskrit_words("Charaka Samhita, Sutrasthana — Vidhi Vimarsha", {"the"}) == set()


# ---------------------------------------------------------------- misspelled questions

@pytest.mark.parametrize("typed, expected", [
    ("is chawanprash good for immunty", "chyavanaprasha"),   # two typos in one question
    ("how to stop hairfall", "khalitya"),                    # two words run together
    ("what causes diabetis", "madhumeha"),
    ("treatment for piless", "arsha"),
])
def test_a_misspelled_question_still_reaches_the_right_term(client, typed, expected):
    """People misspell. Without fuzzy matching the term routing collapsed and the
    question fell back to plain similarity search."""
    body = client.get("/search", params={"q": typed, "top": 4}).json()
    assert expected in body["matched_terms"], body["matched_terms"]
    assert body["route"] == "term-filtered"


def test_a_near_miss_that_means_something_else_is_refused(client):
    """"fevar" is 0.38 similar to "fear" and 0.33 to "fever". Below the floor, so
    neither is used: a wrong term is worse than no term, and the embedding still
    finds the passages."""
    body = client.get("/search", params={"q": "fevar remedy", "top": 3}).json()
    assert "bhaya" not in body["matched_terms"]      # bhaya = fear
    assert body["passages"]                           # still answers, via similarity


def test_an_exactly_matched_word_is_never_second_guessed(client):
    body = client.get("/search", params={"q": "treatment for piles", "top": 3}).json()
    assert "arsha" in body["matched_terms"]

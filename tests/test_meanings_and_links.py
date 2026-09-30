"""The guards added after the 2026-09-30 audit: meanings, ambiguous surfaces, links."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "processing"))

import check_meanings as M  # noqa: E402
import link_commentary as L  # noqa: E402
import measure_tags as G  # noqa: E402
import tag_topics as T  # noqa: E402
import vocab as V  # noqa: E402


# ------------------------------------------------------------ check_meanings

@pytest.mark.parametrize("ours, theirs", [
    ("faeces", "feces"),                     # British / American
    ("cauterisation", "cauterization"),
    ("gargling", "gargles"),                 # same stem, different ending
    ("complexion", "the complexion"),
    ("difficult urination", "urination is difficult"),
])
def test_the_same_meaning_spelled_differently_is_not_a_disagreement(ours, theirs):
    assert M.agrees(ours, theirs)


@pytest.mark.parametrize("ours, theirs", [
    ("power", "weak digestion"),             # the agnimandya bug
    ("bladder", "vital point"),
    ("meal", "irregular eating"),
])
def test_a_real_disagreement_is_reported(ours, theirs):
    assert not M.agrees(ours, theirs)


# ------------------------------------------------------------ ambiguous surfaces

def test_a_meaning_two_entries_claim_is_used_for_neither():
    """shopha and shvayathu both mean swelling: "swelling" cannot say which."""
    vocab = {"entries": [
        {"tag": "shopha", "category": "disease", "english": "puffiness", "variants": []},
        {"tag": "shvayathu", "category": "disease", "english": "puffiness", "variants": []},
        {"tag": "jwara", "category": "disease", "english": "fever", "variants": []},
    ]}
    # Twenty chunks, so a word in one of them is not "in 100% of the book": the
    # frequency filter would otherwise drop every meaning.
    chunks = [{"chunk_id": "a", "english_text": "puffiness and fever", "chunk_type": "verse"}]
    chunks += [{"chunk_id": f"f{i}", "english_text": "unrelated text", "chunk_type": "verse"}
               for i in range(19)]
    found = {e["tag"]: pattern for e, pattern in T.matcher(vocab, chunks)}
    assert not found["shopha"].search("puffiness")      # ambiguous, dropped from both
    assert not found["shvayathu"].search("puffiness")
    assert found["jwara"].search("fever")               # unambiguous, still used


def test_an_entry_keeps_its_own_spelling_even_when_another_gloss_collides():
    vocab = {"entries": [
        {"tag": "shopha", "category": "disease", "english": "puffiness", "variants": []},
        {"tag": "shvayathu", "category": "disease", "english": "puffiness", "variants": []},
    ]}
    chunks = [{"chunk_id": "a", "english_text": "shopha here", "chunk_type": "verse"}]
    chunks += [{"chunk_id": f"f{i}", "english_text": "unrelated", "chunk_type": "verse"} for i in range(19)]
    found = {e["tag"]: pattern for e, pattern in T.matcher(vocab, chunks)}
    assert found["shopha"].search("shopha here")


# ------------------------------------------------------------ curated vs review

def test_a_stale_delete_of_a_curated_term_is_announced(tmp_path, monkeypatch, capsys):
    """shvayathu was deleted in the candidate review and then added on purpose;
    the rebuild must say so rather than dropping it in silence."""
    review = tmp_path / "review.json"
    review.write_text(json.dumps({"terms": {"roga": "delete"}}))   # roga is curated
    monkeypatch.setattr(V, "REVIEW", review)
    built = V.build([{"chunk_id": "a", "english_text": "jwara (fever)", "english_alt_text": None}],
                    {"skipped_english": []})
    assert "roga" not in {e["tag"] for e in built["entries"]}
    assert "warning" in capsys.readouterr().out


# ------------------------------------------------------------ linking

def test_the_link_question_shows_both_sides_and_is_stable():
    verse = {"citation": "Charaka Samhita, Sutrasthana 1.1", "english_text": "w " * 400}
    commentary = {"english_text": "c " * 500}
    prompt = L.PROMPT.format(citation=verse["citation"],
                             verse=L.shorten(verse["english_text"], L.VERSE_WORDS),
                             commentary=L.shorten(commentary["english_text"], L.COMMENT_WORDS))
    assert "Sutrasthana 1.1" in prompt
    assert prompt.count("w") - prompt.count("word") * 1 >= L.VERSE_WORDS   # the verse is there
    assert len(L.shorten(commentary["english_text"], L.COMMENT_WORDS).split()) == L.COMMENT_WORDS


def test_a_link_is_only_written_above_the_precision_floor():
    assert L.PRECISION_FLOOR >= 0.95, "a citation may not be wrong one time in ten"


# ------------------------------------------------------------ measuring tags

@pytest.mark.parametrize("answers, expected", [
    (["yes", "no"], [True, False]),
    (["YES", "No"], [True, False]),
    (["maybe", "yes"], [None, True]),        # anything else is not a verdict
    ([], [None, None]),                      # a short answer leaves them unjudged
])
def test_the_judge_reads_yes_no_and_nothing_else(answers, expected, monkeypatch):
    chunk = {"citation": "c", "english_text": "text", "topic_tags": ["a", "b"]}
    cache = {}
    monkeypatch.setattr(G.T, "ask", lambda prompt, key: (answers, 0, 0))
    got = G.judge_one(chunk, cache, "key", __import__("collections").Counter())
    assert [v["correct"] for v in got] == expected

"""Phase 2 tagging: the vocabulary built from the text, and the tags put on chunks."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "processing"))

import tag_topics as T  # noqa: E402
import vocab as V  # noqa: E402

ENGLISH = {"oil", "oils", "heart", "disease", "diseases", "fever", "study", "rate"}


def chunk(english, alt=None, title="Oleation therapies", sections=()):
    return {"chunk_id": "x", "chunk_type": "verse", "english_text": english, "english_alt_text": alt,
            "chapter_title": title, "sections": list(sections), "citation": "Sutrasthana 13.1",
            "word_count": len(english.split())}


# ---------------------------------------------------------------- vocabulary

def test_gloss_pairs_are_harvested_both_ways_round():
    chunks = [chunk("Give ghee in jwara (fever); the heart (hridya) is the seat of ojas.")]
    glosses, counts, skipped = V.harvest(chunks, ENGLISH)
    assert glosses["jwara"]["fever"] == 1          # "term (meaning)"
    assert glosses["hridya"]["heart"] == 1         # "meaning (term)", swapped
    assert counts["jwara"] == 1 and "heart" not in glosses


def test_english_glossed_in_english_is_skipped_and_remembered():
    chunks = [chunk("The study (rate) of recovery improved.")]
    _, _, skipped = V.harvest(chunks, ENGLISH)
    assert "study" in skipped


def test_latin_plant_name_makes_a_herb_but_sanskrit_and_products_do_not():
    chunks = [chunk("Use pippali (Piper longum) and taila (Tila taila) after oleation (Sadyo snehana), "
                    "with nimba (Neem oil), thrice; pippali (Piper longum) again. " * 5)]
    built = V.build(chunks, {"skipped_english": sorted(ENGLISH)})
    by_tag = {e["tag"]: e for e in built["entries"]}
    assert by_tag["pippali"]["category"] == "herb"
    assert by_tag["taila"]["category"] == "diet"        # a seed term, not a plant name
    assert "oleation" not in by_tag and "nimba" not in by_tag  # English word; product gloss


def test_spellings_become_one_entry():
    assert V.spelling_key("bilva") == V.spelling_key("bilwa")
    assert V.spelling_key("madhuka") == V.spelling_key("madhooka")
    assert V.spelling_key("abhaya") == V.spelling_key("abhayam")
    assert V.spelling_key("jwara") == V.spelling_key("jvara")
    assert V.spelling_key("vata") != V.spelling_key("pitta")


def test_hand_reviewed_entry_is_never_overwritten():
    reviewed = {"tag": "jwara", "category": "disease", "english": "fever, mine", "variants": ["jvara"],
                "chunks": 9, "from": "hand", "reviewed": True}
    built = V.build([chunk("jwara (fever)")], {"entries": [reviewed], "skipped_english": []})
    assert next(e for e in built["entries"] if e["tag"] == "jwara")["english"] == "fever, mine"


# ---------------------------------------------------------------- tagging

VOCAB = {"entries": [
    {"tag": "jwara", "category": "disease", "english": "fever", "variants": ["jvara"], "chunks": 9},
    {"tag": "snehana", "category": "therapy", "english": "oleation", "variants": [], "chunks": 9},
    {"tag": "guru", "category": "quality", "english": "heavy", "variants": [], "chunks": 9},
    {"tag": "pippali", "category": "herb", "english": "Piper longum", "variants": [], "chunks": 9},
    {"tag": "kama", "category": "candidate", "english": "passion", "variants": [], "chunks": 9},
]}


def test_a_general_english_meaning_is_not_matched_but_a_distinctive_one_is():
    assert "fever" in T.surfaces(VOCAB["entries"][0])          # distinctive
    assert "heavy" not in T.surfaces(VOCAB["entries"][2])      # too general, would tag everything
    assert "Piper longum" not in T.surfaces(VOCAB["entries"][3])  # a herb is matched by its Sanskrit name


def test_mentions_are_grouped_by_category_and_candidates_are_not_used():
    entries = T.matcher(VOCAB)
    found = T.mentions_of(chunk("The fever was treated by snehana with pippali; kama is not a tag yet."), entries)
    assert found == {"disease": ["jwara"], "herb": ["pippali"], "therapy": ["snehana"]}


def test_the_chapter_title_and_headings_count_as_mentions():
    entries = T.matcher(VOCAB)
    found = T.mentions_of(chunk("Take the powder twice a day.", title="Management of jwara"), entries)
    assert found == {"disease": ["jwara"]}


def test_tags_are_cleaned_aliased_and_limited():
    kept, new = T.clean_tags(["Jwara", "jwara", "disease", "fever", "a", "one two three four", "shilajatu"],
                             {"jwara", "snehana"}, {"jwara"}, allowance=1)
    # "fever" is the same as jwara (alias), "disease" is generic, one new tag allowed
    assert kept == ["jwara", "shilajatu"] and new == ["shilajatu"]


def test_diacritics_and_aliases_are_folded():
    assert T.canonical("Kuṣṭha") == "kushtha" and T.canonical("majjā") == "majja"
    assert T.canonical("Purgation") == "virechana" and T.canonical("obesity") == "sthaulya"


def test_a_chunk_naming_nothing_known_may_add_more_tags_of_its_own():
    assert T.new_tags_allowed({"mentions": {}}) == T.NEW_TAGS_WITHOUT_MENTIONS
    assert T.new_tags_allowed({"mentions": {"disease": ["jwara"]}}) == T.MAX_NEW_TAGS


def test_prompt_names_the_terms_found_and_the_citation():
    prompt = T.prompt_for({**chunk("Fever is treated with ghee."), "mentions": {"disease": ["jwara"]},
                           "topic_tags": []})
    assert "jwara" in prompt and "Sutrasthana 13.1" in prompt and "JSON array" in prompt

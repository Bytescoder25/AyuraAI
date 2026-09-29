"""Phase 2 chunking: packing rules, long passages, commentary kinds, verse ↔ commentary links."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "processing"))

import chunk  # noqa: E402


def passage(start, n_words, section="Topic", pada=None, end=None, alt=True, name="x_ch01"):
    text = " ".join(f"w{start}x{i}." if i % 12 == 11 else f"w{start}x{i}" for i in range(n_words))
    return {"passage_id": f"{name}_v{start:03d}-{(end or start):03d}", "pada": pada,
            "verse_start": start, "verse_end": end or start, "section": section,
            "english": text, "english_alt": text if alt else None, "word_count": n_words,
            "sanskrit": f"श्लोकः॥{start}॥", "transliteration": f"ślōkaḥ॥{start}॥",
            "english_source": "carakaonline", "sanskrit_source": "carakaonline"}


CHAPTER = {"sthana": "Sutrasthana", "sthana_number": 1, "chapter_number": 1, "chapter_slug": "x_ch01",
           "chapter_title_english": "Longevity", "chapter_title_english_alt": None,
           "chapter_title_sanskrit": "Deerghanjiviteeya", "source_version": "test",
           "sources": {"carakaonline": "co", "wisdomlib": "wl", "niimh": None}}


def chunks_of(passages):
    return chunk.verse_chunks({**CHAPTER, "passages": passages})


def test_heading_ends_a_chunk_only_once_it_is_big_enough():
    # Every passage has its own heading (as on the site): packed until >= 150 words.
    result = chunks_of([passage(v, 40, section=f"H{v}") for v in range(1, 11)])
    assert [c["verse_range"] for c in result] == ["1-4", "5-8", "9-10"]
    assert all(c["word_count"] >= 60 for c in result)


def test_chunk_ends_before_the_maximum():
    result = chunks_of([passage(v, 120, section="Same") for v in range(1, 6)])
    assert all(c["word_count"] <= chunk.TARGET_MAX + chunk.OVERLAP_MAX for c in result)


def test_short_passage_repeats_across_a_break_inside_one_heading():
    result = chunks_of([passage(1, 100, "Same"), passage(2, 100, "Same"), passage(3, 100, "Same"),
                        passage(4, 100, "Same"), passage(5, 100, "Same")])
    assert result[1]["overlap_passage_id"] == result[0]["passage_ids"][-1]


def test_no_overlap_across_a_heading():
    result = chunks_of([passage(1, 100, "A"), passage(2, 100, "A"), passage(3, 100, "B"), passage(4, 100, "B")])
    assert all(c["overlap_passage_id"] is None for c in result)


def test_long_passage_is_cut_into_parts_that_keep_verses_and_sanskrit():
    result = chunks_of([passage(1, 900, end=5)])
    assert [c["part"]["index"] for c in result] == list(range(1, len(result) + 1)) and len(result) >= 3
    assert all(c["verse_range"] == "1-5" and c["sanskrit_text"] == "श्लोकः॥1॥" for c in result)
    assert sum(chunk.words(c["english_text"]) for c in result) == 900


def test_tiny_tail_joins_the_chunk_before():
    result = chunks_of([passage(1, 200, "A"), passage(2, 30, "B")])
    assert [c["verse_range"] for c in result] == ["1-2"]


def test_quarters_never_mix():
    result = chunks_of([passage(1, 50, pada=1), passage(2, 50, pada=1), passage(1, 50, pada=2)])
    assert [(c["pada"], c["verse_range"]) for c in result] == [(1, "1-2"), (2, "1")]


def piece(order, section, words_, heading=None, refs=()):
    text = " ".join(f"c{order}x{i}" for i in range(words_))
    return {"section": section, "heading": heading or section, "order": order, "text": text,
            "verse_refs": [{"start": a, "end": b} for a, b in refs], "charaka_refs": [], "word_count": words_}


def test_commentary_kinds_never_mix_and_pack_to_size():
    record = {"commentary_source": "carakaonline_modern", "url": "u", "sections": [
        piece(1, "introduction", 100), piece(2, "introduction", 80),
        piece(3, "tattva_vimarsha", 40), piece(4, "vidhi_vimarsha", 200), piece(5, "vidhi_vimarsha", 200)]}
    result = chunk.commentary_chunks(record, CHAPTER)
    assert [(c["section"], c["piece_orders"]) for c in result] == [
        ("introduction", [1, 2]), ("tattva_vimarsha", [3]), ("vidhi_vimarsha", [4]), ("vidhi_vimarsha", [5])]
    assert all(c["commentary_source"] == "carakaonline_modern" for c in result)


def test_explicit_links_go_both_ways():
    verses = chunks_of([passage(v, 80, section=f"H{v}") for v in range(1, 9)])
    record = {"commentary_source": "carakaonline_modern", "url": "u",
              "sections": [piece(1, "vidhi_vimarsha", 150, refs=[(3, 3)])]}
    comments = chunk.commentary_chunks(record, CHAPTER)
    everything = verses + comments
    chunk.link_explicit(everything)
    chunk.link_back(everything)
    target = next(c for c in verses if c["verse_start"] <= 3 <= c["verse_end"])
    assert comments[0]["explains"] == [{"chunk_id": target["chunk_id"], "link": "explicit"}]
    assert target["commentary_links"] == [{"chunk_id": comments[0]["chunk_id"], "link": "explicit"}]


def test_long_commentary_piece_is_cut_at_its_lines():
    text = "\n".join(" ".join(f"l{n}w{i}" for i in range(100)) for n in range(6))  # 600 words, 6 lines
    record = {"commentary_source": "carakaonline_modern", "url": "u", "sections": [
        {"section": "vidhi_vimarsha", "heading": "Vidhi › Dose", "order": 1, "text": text,
         "verse_refs": [], "charaka_refs": [], "word_count": 600}]}
    result = chunk.commentary_chunks(record, CHAPTER)
    assert len(result) == 2 and all("\n" in c["english_text"] or c["word_count"] == 100 for c in result)
    assert sum(c["word_count"] for c in result) == 600


def _with_text(p, text):
    return {**p, "english": text, "english_alt": text, "word_count": chunk.words(text)}


def test_no_break_after_an_announcement_or_before_a_continuation():
    filler = " ".join(f"w{i}" for i in range(140)) + "."
    ps = [_with_text(passage(1, 0, "A"), filler + " The sage replied as follows."),
          _with_text(passage(2, 0, "B"), "Health is the root of virtue. " + " ".join(f"v{i}" for i in range(40))),
          _with_text(passage(3, 0, "C"), filler),
          _with_text(passage(4, 0, "D"), "And we see with our own eyes that patients recover. " + " ".join(f"u{i}" for i in range(20)))]
    result = chunks_of(ps)
    assert [c["verse_range"] for c in result] == ["1-2", "3-4"]


def test_long_table_passage_is_cut_at_its_rows():
    rows = "\n".join(f"Group {n} | " + " ".join(f"herb{n}x{i}" for i in range(40)) for n in range(15))
    result = chunks_of([_with_text(passage(1, 0, end=9), rows)])
    assert len(result) > 1 and all(c["english_text"].split("\n")[-1].startswith("Group") for c in result)


def test_label_line_moves_on_with_its_content():
    lines = [" ".join(f"a{i}" for i in range(200)), "Case 6:", " ".join(f"b{i}" for i in range(200))]
    parts = chunk.split_lines("\n".join(lines))
    assert parts[0].endswith("a199") and parts[1].startswith("Case 6:")
    assert not chunk.announces("Sneha | Unction therapy | -- | --")


# --- closing lines and notes -------------------------------------------------

def _chapter_with(lines, passages):
    return {**CHAPTER, "passages": passages, "closing_lines": lines, "quarters": False}


def _line(kind, label, english, sanskrit="", pada=None):
    return {"kind": kind, "label": label, "english": english, "sanskrit": sanskrit,
            "pada": pada, "source": "carakaonline"}


def test_a_colophon_is_stored_but_never_chunked():
    chapter = _chapter_with([_line("colophon", "1", "Thus ends the first chapter")], [passage(1, 200)])
    rows = chunk.closing_lines([chapter])
    assert [r["kind"] for r in rows] == ["colophon"]
    assert rows[0]["citation"] == "Charaka Samhita, Sutrasthana 1 — closing line"
    assert chunk.note_chunks([chapter], chunks_of([passage(1, 200)])) == []


def test_a_note_becomes_a_chunk_instead_of_a_closing_line():
    """A line that teaches something must be searchable, not merely stored."""
    note = _line("note", "6", "Note: fruits are plucked in spring.", sanskrit="फलम्॥६॥")
    chapter = _chapter_with([_line("colophon", "12", "Thus ends the chapter"), note], [passage(6, 200)])
    assert [r["kind"] for r in chunk.closing_lines([chapter])] == ["colophon"]
    notes = chunk.note_chunks([chapter], chunks_of([passage(6, 200)]))
    assert len(notes) == 1
    made = notes[0]
    assert made["chunk_type"] == "note"
    assert made["english_text"] == note["english"]
    assert note["english"] in made["embedding_text"]          # it is embedded
    assert made["citation"] == "Charaka Samhita, Sutrasthana 1.6 — note"
    assert made["about_verses"] == ["x_ch01_v006-006"]         # points at the verse it follows
    assert made["verse_start"] == made["verse_end"] == 6

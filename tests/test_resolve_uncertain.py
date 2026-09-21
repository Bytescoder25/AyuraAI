"""Cross-source settling of uncertain WisdomLib verse numbers."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scrapers"))

import resolve_uncertain_verses as resolver  # noqa: E402


def verse(label, start, end, text, uncertain=False):
    return {"verse_number": label, "verse_start": start, "verse_end": end, "verse_part": None,
            "text": text, "is_colophon": False, "verse_uncertain": uncertain}


def shloka(label, start, end, english):
    return {"shloka_number": label, "verse_start": start, "verse_end": end, "english": english}


def setup(tmp_path, monkeypatch, content, shlokas):
    wl, co = tmp_path / "wl", tmp_path / "co"
    wl.mkdir(), co.mkdir()
    monkeypatch.setattr(resolver, "WISDOMLIB", wl)
    monkeypatch.setattr(resolver, "CARAKAONLINE", co)
    path = wl / "sutrasthana_ch05.json"
    path.write_text(json.dumps({"sthana": "Sutrasthana", "chapter_number": 5, "content": content}))
    (co / "sutrasthana_ch05.json").write_text(json.dumps({"shlokas": shlokas}))
    return path


FEVER = "fever with shivering thirst headache burning sensation treated with ginger decoction"
OTHER = "cooling ointment applied over swelling with sandal paste lotus stalks"


def test_clear_match_inside_the_gap_renumbers(tmp_path, monkeypatch):
    path = setup(tmp_path, monkeypatch,
        [verse("104", 104, 104, OTHER), verse("99", 99, 99, FEVER, uncertain=True),
         verse("108", 108, 108, OTHER)],
        [shloka("105-107", 105, 107, FEVER + " given warm"), shloka("30", 30, 30, OTHER)])
    resolver.resolve_chapter(path)
    fixed = json.loads(path.read_text())["content"][1]
    assert (fixed["verse_start"], fixed["verse_end"]) == (105, 107)
    assert not fixed["verse_uncertain"]
    assert fixed["source_label"] == "99"


def test_weak_match_is_not_used(tmp_path, monkeypatch):
    path = setup(tmp_path, monkeypatch,
        [verse("104", 104, 104, OTHER), verse("99", 99, 99, FEVER, uncertain=True),
         verse("108", 108, 108, OTHER)],
        [shloka("105-107", 105, 107, "an entirely different passage about seasons and rivers")])
    resolver.resolve_chapter(path)
    assert json.loads(path.read_text())["content"][1]["verse_uncertain"]


def test_confirmed_label_moves_blame_to_neighbour(tmp_path, monkeypatch):
    # "19, 29, 21": CarakaOnline confirms 21, so 29 is the typo.
    path = setup(tmp_path, monkeypatch,
        [verse("19", 19, 19, OTHER), verse("29", 29, 29, OTHER),
         verse("21", 21, 21, FEVER, uncertain=True), verse("22", 22, 22, OTHER)],
        [shloka("21", 21, 21, FEVER), shloka("40", 40, 40, OTHER)])
    resolver.resolve_chapter(path)
    content = json.loads(path.read_text())["content"]
    assert content[2]["verse_confirmed"] and not content[2]["verse_uncertain"]
    assert content[1]["verse_uncertain"]


def test_overlapping_label_is_renumbered_not_confirmed(tmp_path, monkeypatch):
    # "126-127, 123-129, 130": CarakaOnline's 128-129 overlaps the label but
    # fits the gap, so the "123" is the typo.
    path = setup(tmp_path, monkeypatch,
        [verse("126-127", 126, 127, OTHER), verse("123-129", 123, 129, FEVER, uncertain=True),
         verse("130", 130, 130, OTHER)],
        [shloka("128-129", 128, 129, FEVER), shloka("40", 40, 40, OTHER)])
    resolver.resolve_chapter(path)
    fixed = json.loads(path.read_text())["content"][1]
    assert (fixed["verse_start"], fixed["verse_end"]) == (128, 129)

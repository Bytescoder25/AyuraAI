"""Manual fixes: answers are applied, and survive a rebuild of the review file."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scrapers"))

import manual_review  # noqa: E402


def setup(tmp_path, monkeypatch):
    raw = tmp_path / "data" / "raw"
    (raw / "wisdomlib").mkdir(parents=True)
    (raw / "carakaonline").mkdir(parents=True)
    (raw / "wisdomlib" / "sutrasthana_ch20.json").write_text(json.dumps({
        "sthana": "Sutrasthana", "chapter_number": 20, "url": "u", "content": [
            {"verse_number": "17", "verse_start": 17, "verse_end": 17, "text": "Seventeen."},
            {"verse_number": "1", "verse_start": 1, "verse_end": 1, "text": "Inappetence, torpor.",
             "verse_uncertain": True, "label_note": "goes backwards"},
        ]}))
    (raw / "carakaonline" / "sutrasthana_ch20.json").write_text(json.dumps({
        "sthana": "Sutrasthana", "chapter_number": 20, "url": "u", "shlokas": [
            {"shloka_number": "5", "verse_start": 5, "verse_end": 5, "english": "Five.", "sanskrit": ""},
        ]}))
    monkeypatch.setattr(manual_review, "ROOT", tmp_path)
    monkeypatch.setattr(manual_review, "RAW", raw)
    monkeypatch.setattr(manual_review, "REVIEW_FILE", tmp_path / "data" / "manual_review" / "fixes.json")
    monkeypatch.setattr(manual_review, "RESOLUTION_REPORT", tmp_path / "none.json")
    return raw


def answer(review_file, **by_type):
    data = json.loads(review_file.read_text())
    for item in data["items"]:
        if item["type"] in by_type:
            item["your_fix"].update(by_type[item["type"]])
    review_file.write_text(json.dumps(data))


def test_answers_are_applied(tmp_path, monkeypatch):
    raw = setup(tmp_path, monkeypatch)
    manual_review.build()
    answer(manual_review.REVIEW_FILE,
           uncertain_verse_number={"verse_start": 18, "verse_end": 18},
           missing_sanskrit={"sanskrit": "पञ्च||५||"})
    assert manual_review.apply() == 0

    verse = json.loads((raw / "wisdomlib" / "sutrasthana_ch20.json").read_text())["content"][1]
    assert (verse["verse_start"], verse["verse_number"], verse["verse_uncertain"]) == (18, "18", False)
    assert verse["source_label"] == "1"
    shloka = json.loads((raw / "carakaonline" / "sutrasthana_ch20.json").read_text())["shlokas"][0]
    assert shloka["sanskrit"] == "पञ्च||५||"


def test_rebuild_keeps_answers(tmp_path, monkeypatch):
    setup(tmp_path, monkeypatch)
    manual_review.build()
    answer(manual_review.REVIEW_FILE, missing_sanskrit={"not_available": True})
    manual_review.build()
    items = json.loads(manual_review.REVIEW_FILE.read_text())["items"]
    kept = next(i for i in items if i["type"] == "missing_sanskrit")
    assert kept["your_fix"]["not_available"] is True


def test_sanskrit_gap_answer_goes_to_its_own_folder(tmp_path, monkeypatch):
    raw = setup(tmp_path, monkeypatch)
    # verse 17 of Sutrasthana 20 has English but no Sanskrit anywhere
    manual_review.build()
    items = json.loads(manual_review.REVIEW_FILE.read_text())["items"]
    gap = next(i for i in items if i["type"] == "sanskrit_gap" and 17 in i["verses_without_sanskrit"])
    answer(manual_review.REVIEW_FILE, sanskrit_gap={"sanskrit": "सप्तदशः||१७||"})
    manual_review.apply()
    record = json.loads((raw / "manual" / "sutrasthana_ch20.json").read_text())
    assert record["source"] == "manual"
    assert record["verses"][0]["verse"] == 17 and record["verses"][0]["item"] == gap["id"]
    # once supplied, a rebuild keeps the answered item (so it can be applied
    # again after a crawl) and does not add a second, unanswered one
    manual_review.build()
    items = json.loads(manual_review.REVIEW_FILE.read_text())["items"]
    gaps = [i for i in items if i["type"] == "sanskrit_gap" and 17 in i["verses_without_sanskrit"]]
    assert len(gaps) == 1 and gaps[0]["your_fix"]["sanskrit"] == "सप्तदशः||१७||"


def test_applied_answer_survives_a_rebuild(tmp_path, monkeypatch):
    raw = setup(tmp_path, monkeypatch)
    manual_review.build()
    answer(manual_review.REVIEW_FILE, uncertain_verse_number={"verse_start": 18, "verse_end": 18})
    manual_review.apply()           # the verse is no longer flagged uncertain...
    manual_review.build()           # ...so a rebuild must still keep the answer
    items = json.loads(manual_review.REVIEW_FILE.read_text())["items"]
    kept = [i for i in items if i["type"] == "uncertain_verse_number"]
    assert kept and kept[0]["your_fix"]["verse_start"] == 18

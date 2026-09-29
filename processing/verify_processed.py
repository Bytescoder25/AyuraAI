"""Phase 2 verification — recheck the processed files against the raw data.

    python processing/verify_processed.py

`merge.py`, `chunk.py` and `tag_topics.py` each check their own work while they
run. This script is the independent second opinion: it reads the *written* files
and recomputes everything from `data/raw/` and `data/processed/` with its own
code, so a bug in the pipeline cannot hide a bug in its own checks.

It prints one line per check and exits non-zero if any fails.
"""

import collections
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import tag_topics as tags  # noqa: E402

RAW = ROOT / "data" / "raw"
MERGED = ROOT / "data" / "processed" / "merged"
CHUNKS = ROOT / "data" / "processed" / "chunks"
VOCAB = Path(__file__).resolve().parent / "vocab.json"
LETTERS = re.compile(r"[A-Za-z]")
GENERIC = {"disease", "therapy", "treatment", "diet", "medicine", "health", "ayurveda", "pain"}


def letters(text: str) -> int:
    return len(LETTERS.findall(text or ""))


def squeeze(text: str) -> str:
    """For comparing with the raw pages: clean.py turns ASCII pipes into dandas."""
    text = unicodedata.normalize("NFC", text or "").replace("||", "॥").replace("|", "।")
    return re.sub(r"[\s\u200b\u200c\u200d]+", "", text)


def main() -> int:
    chunks = json.loads((CHUNKS / "all_chunks.json").read_text(encoding="utf-8"))
    closing = json.loads((CHUNKS / "closing_lines.json").read_text(encoding="utf-8"))
    chapters = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(MERGED.glob("*.json"))]
    commentaries = [json.loads(p.read_text(encoding="utf-8"))
                    for p in sorted((RAW / "carakaonline_commentary").glob("*.json"))]
    co = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted((RAW / "carakaonline").glob("*.json"))}
    wl = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted((RAW / "wisdomlib").glob("*.json"))}
    vocab = {e["tag"]: e for e in json.loads(VOCAB.read_text(encoding="utf-8"))["entries"]}

    verse = [c for c in chunks if c["chunk_type"] == "verse"]
    commentary = [c for c in chunks if c["chunk_type"] == "commentary"]
    notes = [c for c in chunks if c["chunk_type"] == "note"]
    lines = [line for c in chapters for line in c["closing_lines"]]
    passages = {p["passage_id"]: p for c in chapters for p in c["passages"]}
    by_id = {c["chunk_id"]: c for c in chunks}
    results: list[tuple[str, list | int]] = []

    def check(name, bad):
        results.append((name, bad))

    # ---- coverage
    check("passages in no chunk", [p for p in passages if p not in {x for c in verse for x in c["passage_ids"]}])
    in_chunks = {(c["sthana"], c["chapter_number"], o) for c in commentary for o in c["piece_orders"]}
    check("commentary pieces in no chunk",
          [f"{r['sthana']} {r['chapter_number']} #{s['order']}" for r in commentaries for s in r["sections"]
           if (r["sthana"], r["chapter_number"], s["order"]) not in in_chunks])
    check("closing lines not exported",
          [] if len(closing) == sum(1 for line in lines if line["kind"] != "note") else ["count differs"])
    check("note lines that became no chunk",
          [] if sum(1 for line in lines if line["kind"] == "note") == len(notes) else ["count differs"])
    check("closing lines that are really content, not a closing formula",
          [r["closing_line_id"] for r in closing if r["kind"] == "note"])

    # Closing lines must come from the raw pages, and no raw colophon may go missing.
    bad = []
    for r in closing:
        pool = ([squeeze(s["sanskrit"]) for s in co[r["chapter_slug"]]["shlokas"]]
                + [squeeze(s["english"]) for s in co[r["chapter_slug"]]["shlokas"]]
                if r["source"] == "carakaonline" else
                [squeeze(s["text"]) for s in wl[r["chapter_slug"]]["content"]])
        for field in ("sanskrit", "english"):
            value = squeeze(r.get(field))
            if value and not any(value in x or x in value for x in pool if x):
                bad.append((r["closing_line_id"], field))
    check("closing line text not found in its raw page", bad)
    kept = {squeeze(r["sanskrit"]) for r in closing if r["sanskrit"]} | {squeeze(r["english"]) for r in closing if r["english"]}
    kept |= {squeeze(c["english_text"]) for c in notes} | {squeeze(c["sanskrit_text"]) for c in notes if c["sanskrit_text"]}

    def reached(text):
        text = squeeze(text)
        return not text or any(text in k or k in text for k in kept if k)

    check("raw colophons that reached neither a closing line nor a note chunk",
          [f"{slug} {s.get('shloka_number') or s.get('verse_number')}"
           for slug, d in co.items() for s in d["shlokas"] if (s.get("is_colophon") or s.get("is_note"))
           and not (reached(s.get("sanskrit")) or reached(s.get("english")))]
          + [f"{slug} {s.get('verse_number')}" for slug, d in wl.items() for s in d["content"]
             if s.get("is_colophon") and not reached(s.get("text"))])

    # A note carries real instruction, so it must be embedded, letter for letter.
    note_source = sum(letters(line["english"] or line["sanskrit"]) for line in lines if line["kind"] == "note")
    note_got = sum(letters(c["english_text"] or c["sanskrit_text"]) for c in notes)
    check(f"note letters (source {note_source:,} = chunks {note_got:,})",
          [] if note_source == note_got else ["differs"])
    check("note chunks pointing at a verse chunk that is missing or elsewhere",
          [(c["chunk_id"], cid) for c in notes for cid in c["about_verses"]
           if cid not in by_id or (by_id[cid]["sthana"], by_id[cid]["chapter_number"])
           != (c["sthana"], c["chapter_number"])])
    check("chunks with no topic tags", [c["chunk_id"] for c in chunks if not c.get("topic_tags")])

    # ---- nothing lost
    source = sum(letters(p["english"]) + letters(p["english_alt"]) for p in passages.values())
    overlap = sum(letters(passages[c["overlap_passage_id"]]["english"])
                  + letters(passages[c["overlap_passage_id"]]["english_alt"])
                  for c in verse if c["overlap_passage_id"])
    got = sum(letters(c["english_text"]) + letters(c["english_alt_text"]) for c in verse)
    check(f"verse English letters (source {source:,} + overlap {overlap:,} = chunks {got:,})",
          [] if got == source + overlap else ["differs"])
    com_source = sum(letters(s["text"]) for r in commentaries for s in r["sections"])
    com_got = sum(letters(c["english_text"]) for c in commentary)
    check(f"commentary letters (source {com_source:,} = chunks {com_got:,})",
          [] if com_source == com_got else ["differs"])

    # ---- Sanskrit
    bad = []
    for c in verse:
        lines = {line for p in c["passage_ids"] for line in (passages[p]["sanskrit"] or "").split("\n") if line}
        if {line for line in (c["sanskrit_text"] or "").split("\n") if line} - lines:
            bad.append(c["chunk_id"])
    check("chunks whose Sanskrit is not from their passages", bad)
    seen = {line for c in verse for line in (c["sanskrit_text"] or "").split("\n") if line}
    check("passage Sanskrit lines in no chunk",
          [p for p, x in passages.items() if {line for line in (x["sanskrit"] or "").split("\n") if line} - seen])

    # ---- a verse is never split, and the meaning is not cut
    bad = []
    for pid, holders in collections.Counter(p for c in verse for p in c["passage_ids"]).items():
        if holders > 1 and passages[pid]["word_count"] <= 450 \
                and not any(c["overlap_passage_id"] == pid for c in verse):
            bad.append(pid)
    check("passages in two chunks without a reason", bad)
    runs = collections.defaultdict(list)
    for c in verse:
        runs[(c["sthana"], c["chapter_number"], c["pada"])].append(c)
    cut = []
    for chunk_run in runs.values():
        for before, after in zip(chunk_run, chunk_run[1:]):
            if after["overlap_passage_id"] or (before["part"] and after["part"]):
                continue
            last, first = passages[before["passage_ids"][-1]], passages[after["passage_ids"][0]]
            import chunk as chunking
            if chunking.announces(last["english"]) or chunking.CONTINUES_RE.match(first["english"]):
                cut.append(before["chunk_id"])
    check("chunk boundaries that cut a thought", cut)

    # ---- ranges, citations, ids, embedding text
    bad = []
    for c in verse:
        ps = [passages[p] for p in c["passage_ids"]]
        if (c["verse_start"], c["verse_end"]) != (min(p["verse_start"] for p in ps), max(p["verse_end"] for p in ps)):
            bad.append((c["chunk_id"], "range"))
        if len({p["pada"] for p in ps}) > 1 or c["pada"] != ps[0]["pada"]:
            bad.append((c["chunk_id"], "quarter"))
        place = f"{c['chapter_number']}.{c['pada']}" if c["pada"] else str(c["chapter_number"])
        label = c["verse_range"]
        if not c["citation"].startswith(f"Charaka Samhita, {c['sthana']} {place}.{label}"):
            bad.append((c["chunk_id"], "citation"))
    check("verse chunks with a wrong range, quarter or citation", bad)
    body = squeeze(" ".join((c.get("english_text") or "") + (c.get("sanskrit_text") or "")
                            + (c.get("english_alt_text") or "") for c in chunks))
    check("closing lines whose text also sits inside a chunk",
          [r["closing_line_id"] for r in closing for field in ("english", "sanskrit")
           if r.get(field) and len(squeeze(r[field])) > 40 and squeeze(r[field]) in body])
    check("duplicate chunk ids", [i for i, n in collections.Counter(c["chunk_id"] for c in chunks).items() if n > 1])
    check("chunks whose embedding text lacks their English",
          [c["chunk_id"] for c in chunks if c["english_text"][:60] not in c["embedding_text"]])

    # ---- links
    bad = []
    for c in commentary:
        for link in c["explains"]:
            target = by_id.get(link["chunk_id"])
            if not target or target["chunk_type"] != "verse" \
                    or (target["sthana"], target["chapter_number"]) != (c["sthana"], c["chapter_number"]):
                bad.append((c["chunk_id"], "target"))
                continue
            if link["link"] == "explicit" and not any(
                    r["start"] <= target["verse_end"] and target["verse_start"] <= r["end"] for r in c["verse_refs"]):
                bad.append((c["chunk_id"], "the commentary does not name that verse"))
            if {"chunk_id": c["chunk_id"], "link": link["link"]} not in target["commentary_links"]:
                bad.append((c["chunk_id"], "missing back link"))
    check("bad commentary -> verse links", bad)
    bad = []
    for c in commentary:
        for cid in c["cites"]:
            target = by_id.get(cid)
            if not target or not any(
                    (r["sthana"], r["chapter"]) == (target["sthana"], target["chapter_number"])
                    and r["start"] <= target["verse_end"] and target["verse_start"] <= r["end"]
                    for r in c["charaka_refs"]):
                bad.append((c["chunk_id"], cid))
    check("bad cross-chapter citations", bad)

    # ---- tags
    bad, absent = [], []
    for c in chunks:
        text = tags.searchable(c).lower()
        for category, found in (c.get("mentions") or {}).items():
            for tag in found:
                entry = vocab.get(tag)
                if not entry or entry["category"] != category or category == "candidate":
                    bad.append((c["chunk_id"], category, tag))
                    continue
                forms = [entry["tag"], *entry["variants"]]
                if category != "herb" and entry["english"]:
                    forms.append(re.sub(r"^(the|a|an)\s+", "", entry["english"].lower()))
                if not any(re.search(r"\b%s\b" % re.escape(f), text) for f in forms if len(f) > 3):
                    absent.append((c["chunk_id"], tag))
    check("mentions with an unknown tag or wrong category", bad)
    check("mentions whose term is not in the chunk text", absent)
    check("topic tags that are generic, long or upper case",
          [(c["chunk_id"], t) for c in chunks for t in c.get("topic_tags", [])
           if t in GENERIC or t != t.lower() or len(t.split()) > 3])
    check("chunks with more than 8 topic tags",
          [c["chunk_id"] for c in chunks if len(c.get("topic_tags", [])) > 8])

    total = sum(len(c.get("topic_tags", [])) for c in chunks)
    grounded = sum(1 for c in chunks for t in c.get("topic_tags", [])
                   if t in {x for v in (c.get("mentions") or {}).values() for x in v})
    print(f"{len(chunks):,} chunks ({len(verse):,} verse, {len(commentary):,} commentary, {len(notes)} note), "
          f"{len(closing)} closing lines, {len(passages):,} passages")
    print(f"topic tags: {total:,}; {grounded / total:.0%} are terms the chunk mentions")
    failed = 0
    for name, bad in results:
        failed += bool(bad)
        print(("OK  " if not bad else "FAIL") + f" {len(bad) if bad else 0:>5}  {name}"
              + (f"  {list(bad)[:3]}" if bad else ""))
    print("RESULT:", "all checks passed" if not failed else f"{failed} checks failed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

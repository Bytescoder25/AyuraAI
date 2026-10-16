"""Turning a 👎 into a fix.

    python backend/triage.py                        # what is waiting
    python backend/triage.py --id 7                 # replay it, with evidence
    python backend/triage.py --id 7 --cause retrieval_missed \
        --add-synonym "acid reflux=amlapitta" --golden
    python backend/triage.py --verify               # did the fixes actually work?

`feedback` has held `cause`, `status` and `resolution` columns since Phase 3 and
**nothing ever wrote to them**: every complaint sat at `new` forever. A complaint
nobody reads is worse than no complaint, because it looks like a feedback loop
while being a drawer.

This closes it. Every answer is logged with the question, the chunk ids it
retrieved and the text it produced, so a complaint can be replayed exactly rather
than argued about. The tool does three things in order:

1. **Replays** the complaint and gathers evidence for *which* of the seven causes
   it is - including what full-text search would have found, which is how a
   missing word in the dictionary gives itself away.
2. **Applies** the cheap fixes itself: a row in `synonyms` or in `known_gaps`.
   Both are read per request, so a fix is live with no deploy and no re-embedding.
3. **Proves** it, with `--verify`: the question is asked again and the terms that
   should now come back are checked against what does. A fix nobody re-measured
   is a hope.

Six of the seven causes need no re-embedding, because tags, synonyms and links
were deliberately kept beside the text instead of inside it. Only `translation`
is expensive, and only an expert can settle it.
"""

import argparse
import asyncio
import sys
from pathlib import Path

import asyncpg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.config import get_settings  # noqa: E402
from backend.rag import pipeline, retriever  # noqa: E402
from backend.services.embeddings import embed_query  # noqa: E402

# The seven, as the schema's CHECK constraint already names them. The fix column
# is what this tool can do about each one without a human reading Sanskrit.
CAUSES = {
    "retrieval_missed": ("the passage exists, the search missed it",
                         "add a synonym so the question reaches the term"),
    "retrieval_wrong": ("found passages, but the wrong ones",
                        "fix the tags, or tune the blend"),
    "model_misread": ("right passages, badly written answer",
                      "enforce it in code; asking the model does not work"),
    "not_in_corpus": ("the text genuinely does not say it",
                      "add a known gap so it says so honestly"),
    "needs_list_not_passage": ("wanted a list of herbs, got a paragraph",
                               "route it through the term index"),
    "translation": ("the English rendering itself is poor",
                    "needs an Ayurveda scholar - the one expensive case"),
    "user_expectation": ("the answer was right; a different thing was wanted",
                         "the wording on screen, not the data"),
}


async def waiting(conn: asyncpg.Connection, status: str) -> None:
    """Everything in the drawer, oldest first."""
    rows = await conn.fetch("""
        SELECT f.feedback_id, f.created_at, f.verdict, f.comment, f.cause, f.status,
               a.question, a.answer_id
        FROM feedback f LEFT JOIN answers_log a USING (answer_id)
        WHERE ($1 = 'all' OR f.status = $1)
        ORDER BY f.created_at""", status)
    if not rows:
        print(f"nothing with status {status!r}.")
        return
    print(f"{len(rows)} complaint(s), status {status!r}:\n")
    for r in rows:
        print(f"  #{r['feedback_id']:<4} {r['verdict']:<6} {r['created_at']:%Y-%m-%d} "
              f"{(r['question'] or '(no logged answer)')[:52]:52} "
              f"{r['cause'] or '-':<22} {r['status']}")
        if r["comment"]:
            print(f"        said: {r['comment'][:92]}")
    print(f"\nreplay one:  python backend/triage.py --id {rows[0]['feedback_id']}")


async def dictionary_check(conn: asyncpg.Connection, question: str) -> dict:
    """Which phrases the dictionary knows, which it does not, and any near misses.

    The single most useful piece of evidence. A question that matched no term at
    all went through plain similarity search, which is exactly the failure mode
    "licorice" had before the bridge to *yashtimadhu* existed.

    An unknown phrase is reported **whether or not anything resembles it**. An
    earlier version only listed phrases that had a candidate and then said "every
    word is already in the dictionary", which was false for every question whose
    words are plain English - "acid reflux" among them.
    """
    words = retriever._words(question)
    phrases = sorted(set(words) | {" ".join(p) for p in zip(words, words[1:])})
    if not phrases:
        return {"known": [], "unknown": []}
    known = [dict(r) for r in await conn.fetch(
        "SELECT phrase, tag FROM synonyms WHERE phrase = ANY($1::text[])", phrases)]
    heard = {k["phrase"] for k in known}
    unknown = []
    for phrase in phrases:
        if phrase in heard or len(phrase) < 4:
            continue
        # Two ways a term can resemble a lay phrase: its English gloss reads like
        # it, or the phrase appears in the book's own text near a tagged term.
        # Two signals, and they are not equal. A gloss that *contains* the word is
        # worth acting on ("hyperacidity" for "acid"); a trigram resemblance is
        # mostly noise, because "Piper longum" resembles "long". So the containment
        # matches are kept whatever they score, and the rest must clear a higher
        # bar than the typo floor to be shown at all.
        near = await conn.fetch("""
            SELECT tag, english, chunks, similarity(coalesce(english, tag), $1) AS sim,
                   (english ILIKE '%' || $1 || '%') AS by_word
            FROM vocabulary
            WHERE coalesce(chunks, 0) > 0
              AND (english ILIKE '%' || $1 || '%'
                   OR similarity(coalesce(english, tag), $1) >= 0.45)
            ORDER BY by_word DESC, sim DESC, chunks DESC NULLS LAST LIMIT 3""", phrase)
        unknown.append({"phrase": phrase, "candidates": [dict(n) for n in near]})
    return {"known": known, "unknown": unknown}


async def terms_landed_on(conn: asyncpg.Connection, retrieved: list[str]) -> list[tuple[str, int]]:
    """The terms the passages it was given actually talk about.

    When nothing in the question matched the dictionary, this says where the
    search drifted to - "we answered about chhardi (vomiting) when you asked about
    acidity" - which is usually enough to see the right term.
    """
    rows = await conn.fetch("""
        SELECT t.term, count(*) AS n FROM chunks c, unnest(c.mentions_flat) AS t(term)
        WHERE c.chunk_id = ANY($1::text[]) GROUP BY t.term
        ORDER BY n DESC, t.term LIMIT 8""", retrieved)
    return [(r["term"], r["n"]) for r in rows]


async def find_term(conn: asyncpg.Connection, word: str) -> None:
    """Look a term up by its English meaning, so the right tag can be found by hand.

    The automatic suggestion only works when a gloss resembles the lay phrase.
    Nothing in the vocabulary glosses the word "reflux", so for that case a person
    has to search - and this is how.
    """
    rows = await conn.fetch("""
        SELECT tag, english, category, chunks FROM vocabulary
        WHERE coalesce(chunks, 0) > 0
          AND (english ILIKE '%' || $1 || '%' OR tag ILIKE '%' || $1 || '%')
        ORDER BY chunks DESC NULLS LAST LIMIT 12""", word)
    if not rows:
        print(f"no vocabulary term glossed like {word!r}.")
    else:
        print(f"terms glossed like {word!r}:")
        for r in rows:
            print(f"  {r['tag']:<22} {r['chunks']:>4} chunks  {r['category']:<12} "
                  f"{(r['english'] or '')[:54]}")
    hits = await conn.fetchval(
        "SELECT count(*) FROM chunks WHERE english_text ILIKE '%' || $1 || '%'", word)
    print(f"\n{hits} chunk(s) use the word {word!r} in their English text.")
    if not hits:
        return
    # The glosses are not always English. *jalauka* is glossed "Hirudinea
    # medicinalis", so searching for "leech" finds no term - but the chunks that
    # say "leech" are tagged with it, and that is what names the term.
    rows = await conn.fetch("""
        SELECT t.term, count(*) AS n, v.english FROM chunks c, unnest(c.mentions_flat) AS t(term)
        LEFT JOIN vocabulary v ON v.tag = t.term
        WHERE c.english_text ILIKE '%' || $1 || '%'
        GROUP BY t.term, v.english ORDER BY n DESC, t.term LIMIT 8""", word)
    print(f"terms most often tagged on those chunks:")
    for r in rows:
        print(f"  {r['term']:<22} {r['n']:>4} of them   {(r['english'] or '')[:46]}")


async def missed_by_search(conn: asyncpg.Connection, question: str,
                           retrieved: list[str]) -> list[asyncpg.Record]:
    """Chunks full-text search ranks highly that the answer never saw.

    Cheap, and it settles `retrieval_missed` against `not_in_corpus`: if plain
    word search finds strong material that the blend did not return, the text has
    it and we failed to reach it. If this is empty too, the text may simply not
    cover it.
    """
    return await conn.fetch("""
        SELECT chunk_id, citation, ts_rank(search, plainto_tsquery('english', $1)) AS rank,
               left(english_text, 150) AS peek
        FROM chunks
        WHERE search @@ plainto_tsquery('english', $1) AND NOT (chunk_id = ANY($2::text[]))
        ORDER BY rank DESC LIMIT 5""", question, retrieved)


async def replay(conn: asyncpg.Connection, feedback_id: int, settings) -> dict | None:
    """Show the complaint, what it was answered with, and the evidence for a cause."""
    row = await conn.fetchrow("""
        SELECT f.feedback_id, f.verdict, f.comment, f.cause, f.status, f.resolution,
               a.answer_id, a.question, a.retrieved, a.scores, a.answer, a.citations,
               a.expanded_query, a.asked_at
        FROM feedback f LEFT JOIN answers_log a USING (answer_id)
        WHERE f.feedback_id = $1""", feedback_id)
    if row is None:
        print(f"no complaint #{feedback_id}")
        return None
    if row["question"] is None:
        print(f"complaint #{feedback_id} has no logged answer, so it cannot be replayed.")
        return None

    print(f"complaint #{row['feedback_id']}  ({row['verdict']}, {row['status']})")
    print(f"  asked      : {row['question']!r}  on {row['asked_at']:%Y-%m-%d %H:%M}")
    if row["comment"]:
        print(f"  reader said: {row['comment']}")
    print(f"  terms matched: {row['expanded_query'] or '(none - plain similarity search)'}")

    print(f"\n  the {len(row['retrieved'])} passages it was given:")
    shown = await conn.fetch("""
        SELECT chunk_id, citation, mentions_flat FROM chunks WHERE chunk_id = ANY($1::text[])""",
        list(row["retrieved"]))
    by_id = {r["chunk_id"]: r for r in shown}
    for n, chunk_id in enumerate(row["retrieved"]):
        got = by_id.get(chunk_id)
        score = row["scores"][n] if row["scores"] and n < len(row["scores"]) else 0
        cited = "*" if got and got["citation"] in (row["citations"] or []) else " "
        print(f"   {cited}{score:.3f}  {(got['citation'] if got else chunk_id)[:88]}")
    print("   (* = the answer actually cited it)")

    print(f"\n  what it wrote:\n    {(row['answer'] or '')[:420].replace(chr(10), ' ')}…")

    print("\n  --- evidence ---")
    seen = await dictionary_check(conn, row["question"])
    if seen["known"]:
        print("  the dictionary already knows: " + ", ".join(
            f"{k['phrase']!r} -> {k['tag']}" for k in seen["known"]))
    else:
        print("  !! the dictionary knew NO phrase in this question, so the search ran")
        print("     on similarity alone - the classic retrieval_missed shape.")
    # Suggestions, not conclusions: a gloss can contain a word by accident
    # ("Celastrus" contains "last"). Use --find to search the vocabulary properly.
    for g in seen["unknown"]:
        if g["candidates"]:
            best = ", ".join(
                f"{c['tag']} ({c['chunks']} chunks, \"{c['english']}\")"
                + ("" if c["by_word"] else " [resembles only]")
                for c in g["candidates"])
            print(f"    {g['phrase']!r} is unknown; worth checking: {best}")
        else:
            print(f"    {g['phrase']!r} is unknown, and no term's meaning resembles it")

    landed = await terms_landed_on(conn, list(row["retrieved"]))
    if landed:
        print("  the passages it answered from are about: " + ", ".join(
            f"{t} x{n}" for t, n in landed))

    missed = await missed_by_search(conn, row["question"], list(row["retrieved"]))
    if missed:
        print("  word search ranks these highly, and the answer never saw them:")
        for m in missed:
            print(f"    {m['rank']:.4f}  {m['citation'][:76]}")
            print(f"            {' '.join(m['peek'].split())[:88]}…")
    else:
        print("  word search finds nothing the answer was not already given.")

    if not row["citations"]:
        print("  !! the answer cited nothing while holding passages - looks like model_misread.")

    print("\n  causes:")
    for name, (what, fix) in CAUSES.items():
        print(f"    {name:<24} {what}\n      {'':24} fix: {fix}")
    print(f"\n  record it:\n    python backend/triage.py --id {feedback_id} "
          "--cause <cause> --resolution \"...\" [--add-synonym \"phrase=tag\"] [--golden]")
    return dict(row)


# A word this common in the book is ordinary English, not a term. Measured over
# the 3,137 chunks: "therapy" appears in 411 (13%), "treatment" in 791 (25%),
# "disease" in 848 (27%) - while "reflux" appears in 7 (0.2%) and "leech" in 9.
GENERIC_SHARE = 0.05


async def fragment_risk(conn: asyncpg.Connection, phrase: str, tag: str) -> list[str]:
    """Words of a phrase that would reach it by fuzzy match and route by accident.

    **Most of what this guarded is now handled in the retriever.** When it was
    written, a single word could reach a phrase it is merely one of the words of -
    "therapy" scores 0.57 against "leech therapy" - and adding that phrase sent
    "smoking therapy in ayurveda" to *jalauka*. `match_terms` now rejects a probe
    that **is** a word of the phrase (retriever.py, the `string_to_array`
    condition), so that whole class is impossible and this must not re-flag it:
    doing so refused `"gain weight" -> karshya`, which is correct and safe,
    because its own word "weight" looked dangerous.

    What is left is the near miss: a word that is *not* a word of the phrase but
    still resembles it, such as "therapies" against "leech therapy". That one the
    retriever will still use, so it is still worth refusing when the word is
    ordinary English or already claimed by another term.
    """
    words = phrase.split()
    if len(words) < 2:
        return []
    own = set(words)
    total = await conn.fetchval("SELECT count(*) FROM chunks")
    risky = []
    # Plural and -ing forms are the near misses that actually occur; a word of the
    # phrase itself is skipped, because the retriever already refuses it.
    for word in {w + "s" for w in words} | {w + "es" for w in words}:
        if word in own or len(word) < 5:
            continue
        if not await conn.fetchval("SELECT similarity($1, $2) >= $3",
                                   phrase, word, retriever.FUZZY_FLOOR):
            continue
        used_in = await conn.fetchval(
            r"SELECT count(*) FROM chunks WHERE english_text ~* ('\m' || $1 || '\M')", word)
        rows = await conn.fetch("""
            SELECT DISTINCT s.tag FROM synonyms s
            WHERE s.phrase % $1 AND similarity(s.phrase, $1) >= $2""",
            word, retriever.FUZZY_FLOOR)
        if used_in / max(total, 1) > GENERIC_SHARE or len({r["tag"] for r in rows} | {tag}) >= 2:
            risky.append(word)
    return sorted(risky)


# A complaint names a condition, a therapy, a herb or a part of the body. When a
# phrase is pointed at a *property* term instead, it is usually a false friend.
PROPERTY_CATEGORIES = {"quality", "taste"}


async def add_synonym(conn: asyncpg.Connection, pair: str, force: bool = False) -> tuple[str, str]:
    """Teach the dictionary one phrase. Live immediately: no deploy, no re-embed."""
    phrase, _, tag = (p.strip().lower() for p in pair.partition("="))
    if not phrase or not tag:
        raise SystemExit(f"--add-synonym wants \"phrase=tag\", got {pair!r}")
    term = await conn.fetchrow(
        "SELECT tag, english, category FROM vocabulary WHERE tag = $1", tag)
    if term is None:
        raise SystemExit(f"{tag!r} is not a vocabulary term; a synonym must point at a real one")

    # Say out loud what is being pointed at. A tag's meaning in *this* corpus is
    # not always its meaning in classical Sanskrit, and a bridge built on the
    # wrong sense is invisible afterwards.
    sample = await conn.fetchval("""
        SELECT left(english_text, 120) FROM chunks
        WHERE $1 = ANY(mentions_flat) ORDER BY length(english_text) LIMIT 1""", tag)
    print(f"  {tag!r} is a {term['category']} meaning \"{term['english']}\"")
    print(f"     e.g. {' '.join((sample or '').split())[:96]}…")

    # The measured near-miss: *vishada* reads like "dejection" and in this corpus
    # is a `quality` glossed "non-slimy", used of blood texture. Pointing
    # "anxiety" at it would have answered from bloodletting passages. A property
    # word is almost never what a complaint means, so it has to be forced.
    if term["category"] in PROPERTY_CATEGORIES and not force:
        print(f"  REFUSED {phrase!r} -> {tag!r}")
        print(f"    {tag!r} is a {term['category']}, not a condition or a therapy. In this corpus")
        print(f"    it means \"{term['english']}\" - check that is really what {phrase!r} means.")
        print(f"    Measured: 'anxiety' -> vishada looked obvious and vishada is a quality")
        print(f"    glossed \"non-slimy\", so the answer would come from bloodletting passages.")
        print(f"    Pass --force if the property really is the subject of the question.")
        raise SystemExit(1)
    held = await conn.fetchval("SELECT count(*) FROM chunks WHERE $1 = ANY(mentions_flat)", tag)
    if not held:
        raise SystemExit(f"{tag!r} is a term but no chunk mentions it; the fix would do nothing")

    hijacked = await fragment_risk(conn, phrase, tag)
    if hijacked and not force:
        print(f"  REFUSED {phrase!r} -> {tag!r}")
        print(f"    Its word(s) {hijacked} can reach the whole phrase by fuzzy match, and are")
        print(f"    either ordinary English or already claimed by another term - so questions")
        print(f"    containing one of them alone would be routed to {tag!r} by accident.")
        print(f"    Measured: 'leech therapy' sent \"smoking therapy in ayurveda\" to jalauka,")
        print(f"    because 'therapy' resembles 'leech therapy' at 0.57 and is in 13% of chunks.")
        print(f"    Add the distinctive word on its own instead, or pass --force if you mean it.")
        raise SystemExit(1)
    await conn.execute("""
        INSERT INTO synonyms (phrase, tag, source) VALUES ($1,$2,'feedback')
        ON CONFLICT (phrase) DO UPDATE SET tag = excluded.tag, source = 'feedback'""",
        phrase, tag)
    print(f"  dictionary: {phrase!r} -> {tag!r} ({held} chunks mention it)")
    # A cached answer was written before this bridge existed, so serving it would
    # hide the fix. The whole point of this loop is that the next question is
    # better, so the cache goes.
    gone = await pipeline.clear_cache(conn)
    if gone:
        print(f"  cleared {gone} cached answer(s), so the fix shows at once")
    return phrase, tag


async def add_gap(conn: asyncpg.Connection, spec: str) -> str:
    """Record that the text does not contain something, and what is near it."""
    parts = [p.strip() for p in spec.split("|")]
    phrase, note = parts[0].lower(), parts[1] if len(parts) > 1 else ""
    related = parts[2] if len(parts) > 2 else None
    if not phrase or not note:
        raise SystemExit('--add-gap wants "phrase|note|related"')
    await conn.execute("""
        INSERT INTO known_gaps (phrase, note, related) VALUES ($1,$2,$3)
        ON CONFLICT (phrase) DO UPDATE SET note = excluded.note, related = excluded.related""",
        phrase, note, related)
    print(f"  known gap: {phrase!r} - {note}")
    gone = await pipeline.clear_cache(conn)
    if gone:
        print(f"  cleared {gone} cached answer(s), so the note shows at once")
    return phrase


async def promote(conn: asyncpg.Connection, question: str, terms: list[str]) -> None:
    """Make this complaint a standing test.

    `must_retrieve` holds the **terms** that must appear in what comes back, not
    chunk ids: a fix is meant to find material about *jalauka*, and pinning exact
    chunk ids would break the moment anything is re-chunked.
    """
    await conn.execute("""
        INSERT INTO golden_questions (question, category, must_retrieve, note)
        VALUES ($1, 'from-feedback', $2, 'added by triage')
        ON CONFLICT (question) DO UPDATE
        SET must_retrieve = excluded.must_retrieve, category = 'from-feedback'""",
        question, terms)
    print(f"  standing test: {question!r} must now reach {terms or '(nothing pinned)'}")


async def ask_again(conn: asyncpg.Connection, question: str, settings) -> dict:
    """Retrieve for this question as the app would, right now."""
    vector = await embed_query(question, settings)
    found = await retriever.retrieve(conn, question, vector, settings)
    mentions = await conn.fetch(
        "SELECT chunk_id, mentions_flat, citation FROM chunks WHERE chunk_id = ANY($1::text[])",
        [p.chunk_id for p in found.passages])
    reached: set[str] = set()
    for row in mentions:
        reached |= set(row["mentions_flat"] or [])
    return {"route": found.route, "terms": found.matched_terms,
            "passages": found.passages, "reached": reached,
            "top_score": found.passages[0].score if found.passages else 0.0}


async def verify(conn: asyncpg.Connection, settings) -> int:
    """Ask every fixed complaint again, and check the fix did what it claimed.

    This is the part that makes triage more than paperwork. A `fixed` row whose
    question still cannot reach its terms is not fixed, and says so here.
    """
    rows = await conn.fetch("""
        SELECT f.feedback_id, f.cause, f.resolution, a.question, a.retrieved,
               g.must_retrieve
        FROM feedback f
        JOIN answers_log a USING (answer_id)
        LEFT JOIN golden_questions g ON g.question = a.question
        WHERE f.status = 'fixed'
        ORDER BY f.feedback_id""")
    if not rows:
        print("nothing marked 'fixed' to verify.")
        return 0

    print(f"re-asking {len(rows)} fixed complaint(s)\n")
    failures = 0
    for r in rows:
        now = await ask_again(conn, r["question"], settings)
        want = list(r["must_retrieve"] or [])
        got = [t for t in want if t in now["reached"]]
        before = set(r["retrieved"])
        changed = len(before - {p.chunk_id for p in now["passages"]})

        print(f"  #{r['feedback_id']} {r['question']!r}")
        print(f"     cause   : {r['cause']}")
        print(f"     route   : {now['route']}"
              f"   terms now matched: {now['terms'] or '(none)'}")
        print(f"     passages: {changed} of {len(before)} replaced, top score "
              f"{now['top_score']:.3f}")

        # The proof depends on the cause. A missing synonym is proved by the terms
        # now being reached; a gap in the text is proved by the note firing, which
        # is what turns a confident invention into an honest "this text does not
        # cover it, but it does describe shirobasti".
        if r["cause"] == "not_in_corpus":
            note = await pipeline.known_gap(conn, r["question"])
            ok = bool(note)
            print(f"     gap note : {'fires' if ok else 'DOES NOT FIRE'}   "
                  f"{'FIXED' if ok else 'STILL BROKEN'}")
            if ok:
                print(f"       -> {' '.join(note.split())[:92]}")
        elif want:
            ok = len(got) == len(want)
            print(f"     must reach {want} -> reached {got or 'NOTHING'}   "
                  f"{'FIXED' if ok else 'STILL BROKEN'}")
        else:
            ok = False
            print("     nothing pinned, so nothing can be checked - use --golden when fixing")
        if not ok:
            failures += 1
        print()

    print(f"{len(rows) - failures} of {len(rows)} verified fixed"
          + (f", {failures} still broken" if failures else ""))
    return 1 if failures else 0


async def main_async(args) -> int:
    settings = get_settings()
    conn = await asyncpg.connect(settings.database_url)
    try:
        if args.find:
            await find_term(conn, args.find.lower())
            return 0
        if args.verify:
            return await verify(conn, settings)
        if args.id is None and (args.add_synonym or args.add_gap):
            # Dictionary upkeep that is not answering a complaint. Same guards.
            for pair in args.add_synonym or []:
                await add_synonym(conn, pair, force=args.force)
            for spec in args.add_gap or []:
                await add_gap(conn, spec)
            return 0
        if args.id is None:
            await waiting(conn, args.status)
            return 0

        row = await replay(conn, args.id, settings)
        if row is None:
            return 1
        if not (args.cause or args.add_synonym or args.add_gap or args.wont_fix):
            return 0

        print("\n  --- applying ---")
        terms: list[str] = []
        for pair in args.add_synonym or []:
            _, tag = await add_synonym(conn, pair, force=args.force)
            if tag not in terms:          # two phrases often point at one term
                terms.append(tag)
        for spec in args.add_gap or []:
            await add_gap(conn, spec)

        status = "wont_fix" if args.wont_fix else ("fixed" if terms or args.add_gap
                                                   else "triaged")
        resolution = args.resolution or args.wont_fix
        await conn.execute("""
            UPDATE feedback SET cause = coalesce($2, cause), status = $3,
                                resolution = coalesce($4, resolution)
            WHERE feedback_id = $1""", args.id, args.cause, status, resolution)
        print(f"  complaint #{args.id}: cause={args.cause or '(unchanged)'} status={status}")

        if args.golden:
            await promote(conn, row["question"], terms)
        if status == "fixed":
            print("\n  now prove it:  python backend/triage.py --verify")
        return 0
    finally:
        await conn.close()


def main() -> int:
    p = argparse.ArgumentParser(description="Read the feedback drawer, and act on it.")
    p.add_argument("--id", type=int, help="replay one complaint")
    p.add_argument("--status", default="new", help="which to list: new|triaged|fixed|wont_fix|all")
    p.add_argument("--cause", choices=sorted(CAUSES), help="which of the seven it was")
    p.add_argument("--resolution", help="what was done, in a sentence")
    p.add_argument("--add-synonym", action="append", metavar="PHRASE=TAG",
                   help="teach the dictionary; repeatable")
    p.add_argument("--add-gap", action="append", metavar="PHRASE|NOTE|RELATED",
                   help="record that the text lacks this; repeatable")
    p.add_argument("--force", action="store_true",
                   help="add a synonym the fragment guard refused")
    p.add_argument("--golden", action="store_true",
                   help="make this question a standing test")
    p.add_argument("--wont-fix", metavar="WHY", help="close it without a change")
    p.add_argument("--find", metavar="WORD",
                   help="search the vocabulary by English meaning, to find the right tag")
    p.add_argument("--verify", action="store_true",
                   help="re-ask every fixed complaint and check it really is")
    return asyncio.run(main_async(p.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())

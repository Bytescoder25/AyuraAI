"""Back up the database, and say what is actually at risk.

    python embedding/backup.py              # write a dump
    python embedding/backup.py --what       # what would be lost, and what would not

Most of this database is **rebuildable**: `ingest.py` recreates the chunks,
passages, links and vocabulary from `data/processed/` in a minute, and the $0.22
of embeddings are cached in `embeddings.npy`. Losing it would cost time, not data.

Six tables are different. `answers_log` and `feedback` are what real people asked
and what they said was wrong; `users`, `chat_sessions`, `chat_messages` and
`favorites` are their accounts, their history and what they saved. **None of it
exists anywhere else and none of it can be rebuilt.** That is what this backup is
really for, and why the summary below counts them separately rather than
reporting one total.

`answer_cache` is deliberately in neither list: it is rebuilt by being used, and
restoring a stale one would serve answers written under an older prompt.

Dumps are written to `data/backups/` with the date in the name, compressed, and
the newest few kept.
"""

import argparse
import asyncio
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "processing"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from ingest import dsn  # noqa: E402

BACKUPS = ROOT / "data" / "backups"
KEEP = 5
# pg_dump is not on PATH in every install; these are where it actually lives.
LIKELY = ["pg_dump",
          "/Library/PostgreSQL/18/bin/pg_dump",
          "/opt/homebrew/bin/pg_dump",
          "/usr/local/bin/pg_dump",
          "/Applications/Postgres.app/Contents/Versions/latest/bin/pg_dump"]
# Everything a person put here. `answers_log` and `feedback` are what readers
# asked and what they said was wrong; the account tables are their sign-ins,
# their history and what they saved. None of it exists anywhere else.
#
# The account tables were missing from this list until 2026-10-16, so the summary
# said two tables were at risk when it was six. They hold only test accounts
# today, which is exactly why the omission was easy not to notice.
IRREPLACEABLE = ("answers_log", "feedback", "users", "chat_sessions",
                 "chat_messages", "favorites")
REBUILDABLE = ("chunks", "passages", "closing_lines", "chunk_links", "vocabulary",
               "synonyms", "golden_questions", "known_gaps")


def find_pg_dump() -> str | None:
    for candidate in LIKELY:
        try:
            if subprocess.run([candidate, "--version"], capture_output=True,
                              timeout=10).returncode == 0:
                return candidate
        except (FileNotFoundError, subprocess.TimeoutExpired):
            continue
    return None


async def what_is_at_risk() -> tuple[dict, dict]:
    import asyncpg
    conn = await asyncpg.connect(dsn(), timeout=20)
    try:
        rebuildable = {t: await conn.fetchval(f"SELECT count(*) FROM {t}") for t in REBUILDABLE}
        irreplaceable = {t: await conn.fetchval(f"SELECT count(*) FROM {t}") for t in IRREPLACEABLE}
    finally:
        await conn.close()
    return rebuildable, irreplaceable


def dump(path: Path) -> None:
    tool = find_pg_dump()
    if not tool:
        raise SystemExit(
            "pg_dump not found. It ships with Postgres; on this machine it lives in\n"
            "/Library/PostgreSQL/18/bin/. Add that to PATH or edit LIKELY in this file.")
    url = dsn()
    BACKUPS.mkdir(parents=True, exist_ok=True)
    # -Fc is compressed and restorable table by table, which matters: usually you
    # want answers_log back, not the whole corpus.
    command = [tool, "--dbname", url, "--format", "custom", "--compress", "6",
               "--no-owner", "--no-privileges", "--file", str(path)]
    print(f"  running {Path(tool).name} ({subprocess.run([tool, '--version'], capture_output=True, text=True).stdout.strip()})")
    result = subprocess.run(command, capture_output=True, text=True, timeout=1800)
    if result.returncode != 0:
        # The URL can carry a password; keep it out of the error.
        raise SystemExit(f"pg_dump failed: {re.sub(r'://[^@]+@', '://***@', result.stderr)[:400]}")


def prune() -> None:
    dumps = sorted(BACKUPS.glob("ayura-*.dump"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in dumps[KEEP:]:
        old.unlink()
        print(f"  removed old backup {old.name}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--what", action="store_true", help="report what is at risk, dump nothing")
    args = parser.parse_args()

    rebuildable, irreplaceable = asyncio.run(what_is_at_risk())
    print("rebuildable from data/processed/ with embedding/ingest.py:")
    for table, rows in rebuildable.items():
        print(f"   {table:18} {rows:>8,}")
    print("\nIRREPLACEABLE — exists nowhere else:")
    for table, rows in irreplaceable.items():
        print(f"   {table:18} {rows:>8,}")
    if args.what:
        return 0

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
    path = BACKUPS / f"ayura-{stamp}.dump"
    print(f"\nbacking up to {path.relative_to(ROOT)}")
    dump(path)
    size = path.stat().st_size
    print(f"  wrote {size / 1e6:.1f} MB")
    prune()
    kept = sorted(BACKUPS.glob("ayura-*.dump"))
    # The printed command has to be one that actually runs. `pg_restore` is no
    # more on PATH than `pg_dump` was, and the moment you need it is the moment
    # you do not want to be hunting for the binary - so print the full path,
    # taken from wherever pg_dump was found.
    found = find_pg_dump()
    restore = (str(Path(found).with_name("pg_restore"))
               if found and found != "pg_dump" else "pg_restore")
    print(f"\n{len(kept)} backup(s) kept. To restore:")
    print(f"  {restore} --dbname \"$DATABASE_URL\" --clean {path.name}")
    print(f"  {restore} --dbname \"$DATABASE_URL\" --data-only \\")
    print(f"      --table answers_log --table feedback --table users \\")
    print(f"      --table chat_sessions --table chat_messages --table favorites \\")
    print(f"      {path.name}   # only the irreplaceable tables")
    print(f"\n  {restore} --list {path.name} | grep 'TABLE DATA'   # check it before trusting it")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

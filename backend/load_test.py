"""How does it hold up under load, and where does it fall over?

    python backend/load_test.py                  # the free endpoints
    python backend/load_test.py --with-answers   # including /chat, which costs money

Measures what a reader actually feels: the median and the slow tail, not the
average, which hides exactly the requests that annoy people.

Deliberately modest by default. `/chat` is an embedding call plus an answer call,
so hammering it is spending money to learn something already known — that it takes
about seven seconds. The default run exercises the parts that should be fast:
search, browsing, and the database behind them.
"""

import argparse
import asyncio
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

BASE = os.environ.get("LOAD_TEST_URL", "http://localhost:8000")
REPORT = ROOT / "data" / "processed" / "reports" / "load_test.json"


async def one(path: str, method: str = "GET", body: dict | None = None) -> tuple[int, float]:
    """One request: its status and how long it took, in milliseconds."""
    def call() -> tuple[int, float]:
        data = json.dumps(body).encode() if body else None
        request = urllib.request.Request(
            f"{BASE}{path}", data=data, method=method,
            headers={"Content-Type": "application/json"} if data else {})
        started = time.perf_counter()
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                response.read()
                status = response.status
        except urllib.error.HTTPError as error:
            status = error.code
        except Exception:  # noqa: BLE001 - a failure is a result, not a crash
            status = 0
        return status, (time.perf_counter() - started) * 1000

    return await asyncio.to_thread(call)


async def run(name: str, path: str, requests: int, concurrency: int,
              method: str = "GET", body: dict | None = None) -> dict:
    limit = asyncio.Semaphore(concurrency)

    async def guarded():
        async with limit:
            return await one(path, method, body)

    started = time.perf_counter()
    results = await asyncio.gather(*(guarded() for _ in range(requests)))
    elapsed = time.perf_counter() - started

    codes = Counter(status for status, _ in results)
    times = sorted(ms for status, ms in results if status == 200)
    if not times:
        return {"name": name, "requests": requests, "concurrency": concurrency,
                "codes": dict(codes), "note": "nothing succeeded"}

    def at(fraction: float) -> float:
        return times[min(int(len(times) * fraction), len(times) - 1)]

    return {
        "name": name, "path": path, "requests": requests, "concurrency": concurrency,
        "codes": dict(codes),
        "per_second": round(requests / elapsed, 1),
        "median_ms": round(statistics.median(times)),
        "p95_ms": round(at(0.95)),
        "p99_ms": round(at(0.99)),
        "slowest_ms": round(times[-1]),
    }


def show(result: dict) -> None:
    codes = result["codes"]
    ok = codes.get(200, 0)
    bad = sum(n for code, n in codes.items() if code != 200)
    print(f"  {result['name']:28} {result.get('per_second', 0):>6}/s   "
          f"median {result.get('median_ms', 0):>5}ms   p95 {result.get('p95_ms', 0):>5}ms   "
          f"p99 {result.get('p99_ms', 0):>5}ms   {ok} ok"
          + (f", {bad} not ok {dict(codes)}" if bad else ""))


async def main_async(args) -> int:
    print(f"load testing {BASE}\n")
    runs = [
        # Reading should be cheap: these are indexed queries and nothing else.
        await run("browse the sthanas", "/api/v1/browse", 200, 20),
        await run("read a chapter", "/api/v1/browse/Sutrasthana/13", 100, 10),
        await run("health", "/health", 200, 20),
        # Search costs one embedding call, so it is bounded by OpenAI, not by us.
        await run("search", "/api/v1/search?q=treatment+for+fever&top=8", 30, 5),
    ]
    if args.with_answers:
        print("  (asking for real answers; this costs money)")
        runs.append(await run("a whole answer", "/api/v1/chat", 10, 3, "POST",
                              {"question": "how is fever treated in the first stage?"}))

    for result in runs:
        show(result)

    print("\nwhat this says:")
    reading = [r for r in runs if r["name"].startswith(("browse", "read", "health"))]
    worst = max((r.get("p95_ms", 0) for r in reading), default=0)
    print(f"  reading the book stays under {worst}ms at the 95th percentile")
    searching = next((r for r in runs if r["name"] == "search"), None)
    if searching:
        print(f"  a search takes about {searching['median_ms']}ms, almost all of it "
              "waiting for the embedding call")
    limited = sum(r["codes"].get(429, 0) for r in runs)
    if limited:
        print(f"  {limited} requests were rate limited — expected, and the point of the limiter")

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps({"base": BASE, "runs": runs}, indent=1) + "\n", encoding="utf-8")
    print(f"\nreport -> {REPORT.relative_to(ROOT)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-answers", action="store_true",
                        help="include /chat, which spends money")
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())

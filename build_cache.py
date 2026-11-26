"""Download and cache raw Yahoo bars for the filter study (read-only for the scanner).

Two files per symbol in data/cache/: 5-minute bars (2 months) and daily bars (6 months).
Re-running skips symbols already cached, so a timeout just resumes.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from top_volume import DATA_DIR, load_universe

CACHE = DATA_DIR / "cache"
UA = {"User-Agent": "Mozilla/5.0 (compatible; filter-research/1.0)"}
URL = ("https://query1.finance.yahoo.com/v8/finance/chart/{s}"
       "?range={r}&interval={i}&includePrePost=false")
URL_PERIOD = ("https://query1.finance.yahoo.com/v8/finance/chart/{s}"
              "?period1={p1}&period2={p2}&interval={i}&includePrePost=false")
# Yahoo refuses 5-minute bars older than ~30 days (HTTP 422), so "1mo" is the
# longest intraday window available; the daily pull is long enough for EMA200.
JOBS = (("5m", "1mo"), ("1d", "2y"))
EXTRA = ["SPY", "QQQ", "^VIX"]


def grab(symbol: str, rng: str, interval: str, retries: int = 5) -> dict:
    if rng == "60d":
        end = int(time.time()) + 86_400
        url = URL_PERIOD.format(s=urllib.parse.quote(symbol), p1=end - 61 * 86_400,
                                p2=end, i=interval)
    else:
        url = URL.format(s=urllib.parse.quote(symbol), r=rng, i=interval)
    for attempt in range(retries):
        try:
            raw = urllib.request.urlopen(
                urllib.request.Request(url, headers=UA), timeout=45).read()
            res = json.loads(raw)["chart"]["result"][0]
            q = res["indicators"]["quote"][0]
            return {"t": res["timestamp"], "o": q["open"], "h": q["high"],
                    "l": q["low"], "c": q["close"], "v": q["volume"]}
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(4.0 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, KeyError, IndexError):
            if attempt == retries - 1:
                raise
            time.sleep(4.0 * (attempt + 1))
    raise RuntimeError("unreachable")


def cache_name(symbol: str, interval: str) -> Path:
    return CACHE / f"{interval}_{symbol.replace('^', '_')}.json"


def fetch_symbol(symbol: str) -> str:
    for interval, rng in JOBS:
        path = cache_name(symbol, interval)
        if path.exists() and path.stat().st_size > 200:
            continue
        try:
            payload = grab(symbol, rng, interval)
        except Exception as exc:
            return f"{symbol}:{interval} {exc.__class__.__name__}"
        path.write_text(json.dumps(payload))
    return ""


def main(argv: list[str] | None = None) -> int:
    CACHE.mkdir(parents=True, exist_ok=True)
    symbols = [e["symbol"] for e in load_universe(None)] + EXTRA
    todo = [s for s in symbols
            if not all(cache_name(s, i).exists() for i, _ in JOBS)]
    print(f"{len(symbols)} symbols, {len(todo)} still to download")

    deadline = time.time() + 240
    done, failed = 0, []
    for sym in todo:
        if time.time() > deadline:
            print("time budget reached, re-run to continue")
            break
        msg = fetch_symbol(sym)
        if msg:
            failed.append(msg)
        done += 1
        if done % 50 == 0:
            print(f"  {done}/{len(todo)} ({time.time():.0f})", flush=True)

    remaining = [s for s in symbols if not all(cache_name(s, i).exists() for i, _ in JOBS)]
    print(f"cached {len(symbols) - len(remaining)}/{len(symbols)}; remaining {len(remaining)}")
    if failed:
        print("failures:", ", ".join(failed[:12]))
    return 0 if not remaining else 2


if __name__ == "__main__":
    sys.exit(main())

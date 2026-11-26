"""Broader 5-minute history for the gap-band fade, pulled from Polygon.

The fade book in `data/entry_cost_trades.csv` covers 21 sessions because the
5-minute cache behind it (`data/cache/5m_*.json`) came from Yahoo, which
refuses intraday bars older than about 30 days. Polygon (now "Massive") serves
two years of 5-minute aggregates on the free Stocks Basic plan, so the sample
can be widened without touching any scanner or settler logic.

One request per symbol covers the whole window and is split into two caches:

    data/pm_5m/{SYM}.json    09:30-15:55 bars  -> rebuild the trade book
    data/pm_hist/{SYM}.json  04:00-09:25 bars  -> pre-market features

A full S&P 500 pull is rate-limit bound, not data bound: at the free plan's
5 requests/minute it costs about two minutes per ten symbols however short the
window is. Re-running therefore skips every symbol whose cache already covers
the requested window, so an interrupted pull resumes where it stopped.

Usage:
    python3 pm_history.py --selftest
    python3 pm_history.py --limit 3            # smoke test
    python3 pm_history.py                     # full universe, 6-month window
    python3 pm_history.py --status            # coverage without fetching
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from premarket_volume import HOSTS, RateLimit, _fetch_from, api_key
from top_volume import load_universe

NY = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "data" / "cache"
HERE = ROOT / "data"
PM5 = HERE / "pm_5m"
PMH = HERE / "pm_hist"

RTH_OPEN = dtime(9, 30)
RTH_END = dtime(15, 55)          # last bar that starts inside the session
PRE_OPEN = dtime(4, 0)
PRE_END = dtime(9, 25)

RPM = 5.0
# Two years is all the free plan holds, so a window can never start earlier.
MAX_DAYS = 730


# --------------------------------------------------------------------------- #
# Window
# --------------------------------------------------------------------------- #
def default_window(days: int = 190) -> tuple[int, int]:
    """`days` calendar days back from the last completed session."""
    end = datetime.now(NY).date()
    while end.weekday() >= 5:                 # step back to a weekday
        end -= timedelta(days=1)
    start = end - timedelta(days=min(days, MAX_DAYS))
    return (int(datetime.combine(start, PRE_OPEN, NY).timestamp() * 1000),
            int(datetime.combine(end + timedelta(days=1), dtime(0, 0),
                                 NY).timestamp() * 1000))


def split_bars(bars: list[dict]) -> tuple[list[dict], list[dict]]:
    """(RTH, pre-market) bars, each sorted by timestamp."""
    rth, pre = [], []
    for b in bars:
        hm = datetime.fromtimestamp(b["t"] / 1000, NY).time()
        if RTH_OPEN <= hm <= RTH_END:
            if hm.minute % 5 == 0 and hm.second == 0:
                rth.append({k: b[k] for k in ("t", "o", "h", "l", "c", "v")})
        elif PRE_OPEN <= hm <= PRE_END:
            pre.append(b)
    rth.sort(key=lambda r: r["t"])
    pre.sort(key=lambda r: r["t"])
    return rth, pre


# --------------------------------------------------------------------------- #
# Cache
# --------------------------------------------------------------------------- #
def cache_path(directory: Path, symbol: str) -> Path:
    return directory / f"{symbol.replace('^', '_').replace('/', '_')}.json"


def covered(path: Path, start_ms: int, end_ms: int) -> bool:
    """True when the cache exists and was pulled for a window containing ours."""
    if not path.exists() or path.stat().st_size < 40:
        return False
    try:
        head = json.loads(path.read_text())
    except json.JSONDecodeError:
        return False
    return head.get("from", 1 << 62) <= start_ms and head.get("to", 0) >= end_ms


def write_cache(path: Path, start_ms: int, end_ms: int, bars: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"from": start_ms, "to": end_ms, "bars": bars}))
    tmp.replace(path)


def universe() -> list[str]:
    extra = [e["symbol"] for e in load_universe(None)]
    have = sorted(p.stem.split("_", 1)[1] for p in CACHE.glob("1d_*.json"))
    seen, out = set(), []
    for s in extra + [h.replace("_", "^", 1) if h.startswith("_") else h
                      for h in have]:
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out


# --------------------------------------------------------------------------- #
# Fetch
# --------------------------------------------------------------------------- #
def fetch(symbols: list[str], start_ms: int, end_ms: int, key: str,
          refresh: bool = False) -> int:
    limiter = RateLimit(RPM)
    PM5.mkdir(parents=True, exist_ok=True)
    PMH.mkdir(parents=True, exist_ok=True)
    todo = [s for s in symbols
            if refresh or not (covered(cache_path(PM5, s), start_ms, end_ms)
                               and covered(cache_path(PMH, s), start_ms, end_ms))]
    span = (datetime.fromtimestamp(start_ms / 1000, NY).date(),
            datetime.fromtimestamp(end_ms / 1000, NY).date())
    print(f"{len(symbols)} symbols, {len(todo)} to fetch, "
          f"window {span[0]}..{span[1]}", flush=True)
    if not todo:
        return 0

    t0 = time.time()
    empty, failed = [], []
    for i, sym in enumerate(todo, 1):
        try:
            bars = _fetch_from(sym, start_ms, end_ms, key, limiter, HOSTS[0])
        except SystemExit as exc:            # auth / host problem: stop early
            print(f"  {sym}: {exc}", flush=True)
            return 2
        except ConnectionError as exc:
            failed.append(sym)
            print(f"  {sym}: {exc}", flush=True)
            continue
        rth, pre = split_bars(bars)
        if not rth:
            empty.append(sym)
            continue
        write_cache(cache_path(PM5, sym), start_ms, end_ms, rth)
        write_cache(cache_path(PMH, sym), start_ms, end_ms, pre)
        if i % 10 == 0 or i == len(todo):
            done = time.time() - t0
            eta = done / i * (len(todo) - i) / 60
            print(f"  {i}/{len(todo)} {sym} rth={len(rth)} pre={len(pre)} "
                  f"elapsed={done / 60:.0f}m eta={eta:.0f}m", flush=True)

    print(f"done: {len(todo) - len(empty) - len(failed)} cached, "
          f"{len(empty)} without RTH bars, {len(failed)} failed", flush=True)
    if empty:
        print(f"  no RTH bars: {', '.join(empty[:15])}"
              f"{' ...' if len(empty) > 15 else ''}", flush=True)
    if failed:
        print(f"  failed: {', '.join(failed[:15])}", flush=True)
    return 0 if not failed else 2


def status(start_ms: int, end_ms: int) -> int:
    syms = universe()
    ok = [s for s in syms if covered(cache_path(PM5, s), start_ms, end_ms)
          and covered(cache_path(PMH, s), start_ms, end_ms)]
    sessions: set[date] = set()
    if ok:
        sessions = {datetime.fromtimestamp(b["t"] / 1000, NY).date()
                    for b in json.loads(cache_path(PM5, ok[0]).read_text())["bars"]}
    print(f"{len(ok)}/{len(syms)} symbols cached for the window")
    if sessions:
        print(f"  reference symbol sessions: {len(sessions)} "
              f"({min(sessions)} .. {max(sessions)})")
    return 0


# --------------------------------------------------------------------------- #
# Self-test
# --------------------------------------------------------------------------- #
def selftest() -> int:
    """Shape checks on split_bars plus a real window on one symbol."""
    def bar(day: date, hm: dtime, v: float = 100.0) -> dict:
        t = int(datetime.combine(day, hm, NY).timestamp() * 1000)
        return {"t": t, "o": 10.0, "h": 10.1, "l": 9.9, "c": 10.05,
                "v": v, "vw": 10.0, "n": 12.0}

    d = date(2026, 10, 5)
    bars = [bar(d, dtime(4, 0), 1), bar(d, dtime(8, 30), 2),
            bar(d, dtime(9, 25), 3), bar(d, dtime(9, 26), 4),
            bar(d, dtime(9, 30), 5), bar(d, dtime(9, 35), 6),
            bar(d, dtime(15, 55), 7), bar(d, dtime(16, 0), 8),
            bar(d, dtime(19, 55), 9)]
    rth, pre = split_bars(bars)
    assert [b["v"] for b in rth] == [5, 6, 7], rth
    assert [b["v"] for b in pre] == [1, 2, 3], pre
    assert all(set(b) == {"t", "o", "h", "l", "c", "v"} for b in rth)
    assert set(pre[0]) == {"t", "o", "h", "l", "c", "v", "vw", "n"}

    s, e = default_window(190)
    assert e > s
    assert (datetime.fromtimestamp(s / 1000, NY).time() == PRE_OPEN)
    assert datetime.fromtimestamp(s / 1000, NY).date() < \
        datetime.fromtimestamp(e / 1000, NY).date()

    key = api_key()
    if not key:
        print("selftest: split logic ok (no key for the live probe)")
        return 0
    one = _fetch_from("AAPL", s, e, key, RateLimit(RPM), HOSTS[0])
    r, p = split_bars(one)
    assert len(r) > 2_000 and len(p) > 200, (len(r), len(p))
    days = {datetime.fromtimestamp(b["t"] / 1000, NY).date() for b in r}
    assert len(days) > 100, len(days)
    assert max(datetime.fromtimestamp(b["t"] / 1000, NY).time()
               for b in r) <= RTH_END
    print(f"selftest: ok — AAPL {len(days)} sessions, "
          f"{len(r)} RTH bars, {len(p)} pre-market bars")
    return 0


# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--days", type=int, default=190,
                    help="calendar days of history (default 190, max 730)")
    ap.add_argument("--start", type=str, default=None,
                    help="override window start, YYYY-MM-DD")
    ap.add_argument("--end", type=str, default=None,
                    help="override window end, YYYY-MM-DD")
    ap.add_argument("--limit", type=int, default=None,
                    help="fetch at most N symbols")
    ap.add_argument("--symbols", type=str, default=None,
                    help="comma-separated subset")
    ap.add_argument("--refresh", action="store_true",
                    help="ignore existing caches")
    ap.add_argument("--status", action="store_true",
                    help="report coverage only")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()

    start_ms, end_ms = default_window(args.days)
    if args.start:
        start_ms = int(datetime.combine(
            date.fromisoformat(args.start), PRE_OPEN, NY).timestamp() * 1000)
    if args.end:
        end_ms = int(datetime.combine(
            date.fromisoformat(args.end) + timedelta(days=1),
            dtime(0, 0), NY).timestamp() * 1000)

    if args.status:
        return status(start_ms, end_ms)

    if args.symbols:
        syms = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    else:
        syms = universe()
    if args.limit:
        syms = syms[:args.limit]

    key = api_key()
    if not key:
        print("POLYGON_API_KEY is not set; see the note in premarket_volume.py")
        return 1
    return fetch(syms, start_ms, end_ms, key, args.refresh)


if __name__ == "__main__":
    sys.exit(main())

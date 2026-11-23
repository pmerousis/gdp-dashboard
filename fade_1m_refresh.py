#!/usr/bin/env python3
"""Refresh the tail of data/pm_1m so late book sessions can be re-priced.

T2b (fade_vwap_1m.py) skipped 13 of 326 trades because the per-symbol 1-minute
cache stops at or before the session being priced. T2c (fade_uncovered_check.py)
established the cause is provenance, not the tape: every cached file was pulled
from a window that ended before those sessions closed, and no symbol has a bar
after the last session in its own file. This re-pulls the missing tail.

WHAT IT TOUCHES

  data/pm_1m/{SYM}.json   extended in place: old RTH bars kept, new bars merged
                          on timestamp, `from` widened only backwards and `to`
                          moved forwards. Existing bars are never dropped, so
                          every earlier study reading this cache sees the same
                          bars it saw before, plus later ones.
  data/backups/pm_1m_pre_refresh_<stamp>/   copy of each file before the write.
  data/fade_1m_refresh.csv    what was pulled, per symbol.
  logs/fade_1m_refresh.log    the same, plus the request plan.

Nothing else is written. fade_book_ext.csv, fade_entry_fills.csv, REVISION.md
and every reported number are untouched; this only changes what data the
already-written scripts can read. Re-running fade_vwap_1m.py afterwards is what
re-prices the 13.

    python3 fade_1m_refresh.py --dry-run   # show the plan, fetch nothing
    python3 fade_1m_refresh.py             # fetch + merge, resumable
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import urllib.parse
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

import fade_common as fc
import fade_1min_study as f1

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE = DATA / "pm_1m"
OUT_CSV = DATA / "fade_1m_refresh.csv"
LOG = ROOT / "logs" / "fade_1m_refresh.log"
NY = ZoneInfo("America/New_York")
RTH = (dtime(9, 30), dtime(15, 59))

_lines: list[str] = []


def say(s: str = "") -> None:
    _lines.append(s)
    print(s, flush=True)


def to_ms(day: date) -> int:
    return int(datetime.combine(day, dtime(0, 0), NY).timestamp() * 1000)


def from_ms(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, NY)


def read_cache(sym: str) -> dict | None:
    p = f1.path_for(sym)
    if not p.exists() or p.stat().st_size < 40:
        return None
    try:
        head = json.loads(p.read_text())
    except json.JSONDecodeError:
        return None
    if head.get("resolution") != "1m":
        return None
    return head


def last_bar_ms(head: dict) -> int | None:
    bars = head.get("bars") or []
    return int(max(b["t"] for b in bars)) if bars else None


WINDOW = (dtime(9, 35), dtime(9, 36), dtime(9, 37), dtime(9, 38), dtime(9, 39))


def window_bars(head: dict | None, day: date) -> int:
    """How many of the five 09:35..09:39 bars the cache holds for one session.

    This is fade_vwap_1m.py's own coverage test, so the plan targets exactly the
    trades it skips and nothing else.
    """
    if not head:
        return 0
    got = {from_ms(int(b["t"])).time() for b in head.get("bars") or []
           if from_ms(int(b["t"])).date() == day}
    return sum(1 for t in WINDOW if t in got)


def plan(book: pd.DataFrame) -> list[dict]:
    """One entry per symbol missing window bars on at least one book session."""
    windows = f1.needed_windows(book)
    out = []
    for sym in sorted(windows):
        start, end = windows[sym]
        head = read_cache(sym)
        kb = book[book.symbol == sym]
        short = [d for d in sorted(set(kb.session)) if window_bars(head, d) < 5]
        if not short:
            continue
        tail = last_bar_ms(head) if head else None
        # Fetch from the cache tail when it is later than the first short
        # session, otherwise from that session's own midnight.
        fetch_from = to_ms(short[0])
        if tail is not None and tail + 60_000 > fetch_from:
            fetch_from = tail + 60_000
        if fetch_from >= end:
            fetch_from = start
        out.append({"symbol": sym, "window_start": start, "window_end": end,
                    "cache_last": from_ms(tail) if tail else None,
                    "last_book_session": short[-1], "short_sessions": short,
                    "fetch_from": from_ms(fetch_from),
                    "had_file": head is not None,
                    "bars_before": len(head.get("bars") or []) if head else 0})
    return out


def merge(sym: str, new_bars: list[dict], backup: Path) -> dict:
    p = f1.path_for(sym)
    old = json.loads(p.read_text()) if p.exists() and p.stat().st_size >= 40 else {
        "from": None, "to": None, "resolution": "1m", "bars": []}
    if p.exists():
        shutil.copy2(p, backup / p.name)
    by_t: dict[int, dict] = {int(b["t"]): b for b in old.get("bars") or []}
    added = 0
    for b in new_bars:
        if int(b["t"]) not in by_t:
            added += 1
        by_t[int(b["t"])] = b
    bars = [by_t[k] for k in sorted(by_t)]
    lo = min([old["from"]] + [b["t"] for b in bars]) if old.get("from") else min(
        b["t"] for b in bars)
    hi = max([old.get("to") or 0] + [b["t"] for b in bars])
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"from": int(lo), "to": int(hi),
                               "resolution": "1m", "bars": bars}))
    tmp.replace(p)
    return {"bars_after": len(bars), "bars_added": added,
            "new_last": from_ms(max(b["t"] for b in bars)),
            "sessions_after": len({from_ms(b["t"]).date() for b in bars})}


def fetch(sym: str, start_ms: int, end_ms: int, key: str, limiter, host: str
          ) -> list[dict]:
    """1-minute aggregates, RTH only, same shape fade_1min_study writes."""
    url = (f"{host}/v2/aggs/ticker/{urllib.parse.quote(sym)}"
           f"/range/1/minute/{start_ms}/{end_ms}"
           f"?adjusted=false&sort=asc&limit=50000"
           f"&apiKey={urllib.parse.quote(key)}")
    from premarket_volume import request_json

    bars: dict[int, dict] = {}
    pages = 0
    while url and pages < 12:
        limiter.wait()
        payload = request_json(url)
        pages += 1
        if payload.get("status") == "ERROR":
            raise RuntimeError(str(payload)[:200])
        for r in payload.get("results") or []:
            bars[int(r["t"])] = {"t": int(r["t"]), "o": float(r["o"]),
                                 "h": float(r["h"]), "l": float(r["l"]),
                                 "c": float(r["c"])}
        url = payload.get("next_url")
        if url and "apiKey=" not in url:
            url = f"{url}&apiKey={urllib.parse.quote(key)}"
    return [b for t, b in sorted(bars.items())
            if RTH[0] <= from_ms(t).time() <= RTH[1]]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rpm", type=float, default=5.0)
    args = ap.parse_args()

    import pm_history
    from premarket_volume import api_key

    book = fc.read_book()
    todo = plan(book)
    say(f"fade_1m_refresh  book {len(book)} trades / {book.session.nunique()} "
        f"sessions / {book.symbol.nunique()} symbols")
    say(f"cache {CACHE}  files {len(list(CACHE.glob('*.json')))}")
    say(f"symbols whose cache stops before their last book session: {len(todo)}")
    say(f"{'symbol':7s} {'cache_last':>20s} {'short sessions':<34s} "
        f"{'fetch_from':>17s} {'bars_before':>11s}")
    for r in todo:
        cl = (r["cache_last"].strftime("%Y-%m-%d %H:%M") if r["cache_last"]
              else "no file")
        ss = ",".join(str(d) for d in r["short_sessions"])
        say(f"{r['symbol']:7s} {cl:>20s} {ss:<34s} "
            f"{r['fetch_from'].strftime('%Y-%m-%d %H:%M'):>17s} "
            f"{r['bars_before']:>11d}")
    sess = sorted({r["last_book_session"] for r in todo})
    say(f"target sessions: {', '.join(str(s) for s in sess)}")
    if args.dry_run or not todo:
        LOG.parent.mkdir(exist_ok=True)
        LOG.write_text("\n".join(_lines) + "\n")
        say("dry run: nothing fetched")
        return 0

    key = api_key()
    if not key:
        sys.exit("no Polygon key in the environment")
    stamp = datetime.now(NY).strftime("%Y%m%d_%H%M%S")
    backup = DATA / "backups" / f"pm_1m_pre_refresh_{stamp}"
    backup.mkdir(parents=True, exist_ok=True)
    limiter = pm_history.RateLimit(args.rpm)
    rows = []
    for i, r in enumerate(todo, 1):
        sym = r["symbol"]
        t0 = time.time()
        try:
            bars = fetch(sym, int(r["fetch_from"].timestamp() * 1000),
                         int(r["window_end"]), key, limiter, pm_history.HOSTS[0])
        except (RuntimeError, SystemExit, ConnectionError) as exc:
            say(f"{i:2d}/{len(todo)} {sym}: FAILED {exc}")
            rows.append({"symbol": sym, "status": "failed", "error": str(exc)[:120]})
            continue
        if not bars:
            say(f"{i:2d}/{len(todo)} {sym}: no bars in window "
                f"{r['fetch_from']:%Y-%m-%d}..{from_ms(int(r['window_end'])):%Y-%m-%d}")
            rows.append({"symbol": sym, "status": "empty"})
            continue
        got = {from_ms(b["t"]).date() for b in bars}
        need = r["last_book_session"]
        m = merge(sym, bars, backup)
        have = window_bars(read_cache(sym), need)
        say(f"{i:2d}/{len(todo)} {sym}: +{m['bars_added']} bars, "
            f"last {m['new_last']:%Y-%m-%d %H:%M}, sessions {m['sessions_after']}, "
            f"{need} window bars {have}/5  ({time.time() - t0:.0f}s)")
        rows.append({"symbol": sym, "status": "ok",
                     "cache_last_before": r["cache_last"], "had_file": r["had_file"],
                     "last_book_session": need, "bars_before": r["bars_before"],
                     "bars_added": m["bars_added"], "bars_after": m["bars_after"],
                     "new_last": m["new_last"], "session_covered": have == 5,
                     "window_bars": have, "sessions_returned": len(got)})
    pd.DataFrame(rows).to_csv(OUT_CSV, index=False)
    say(f"-> {OUT_CSV.relative_to(ROOT)}")
    say(f"backup of replaced files -> {backup.relative_to(ROOT)}")
    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text("\n".join(_lines) + "\n")
    say(f"-> {LOG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

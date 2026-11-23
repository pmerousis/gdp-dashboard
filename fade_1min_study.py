#!/usr/bin/env python3
"""Re-run the sequencing and stop ladder on 1-minute bars, not 5-minute ones.

Inside a 5-minute bar the order of the high and the low is unknown, so both the
MAE/MFE sequence and any stop that fires intrabar were assumptions. This pulls
1-minute RTH bars for exactly the symbol-days the fade book trades, rebuilds the
sequence at 1-minute resolution, and re-prices the 1.0x and 1.5x opening-range
stops with the same fills and costs as the 5-minute study.

    python3 fade_1min_study.py --fetch     # resumable, ~5.5 requests/minute
    python3 fade_1min_study.py             # rebuild + report from the cache
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from fade_common import (COST_PCT, NOTIONAL, clustered, load_1m, mfe_mae,
                         read_book, session, stop_exit)

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE = DATA / "pm_1m"
NY = ZoneInfo("America/New_York")
RNG = np.random.default_rng(61)
EARLY = dtime(10, 0)


def path_for(sym: str) -> Path:
    return CACHE / f"{sym.replace('^', '_')}.json"


def needed_windows(b: pd.DataFrame) -> dict[str, tuple[int, int]]:
    out = {}
    for sym, g in b.groupby("symbol"):
        lo = min(g.session) - timedelta(days=1)
        hi = max(g.session) + timedelta(days=2)
        out[sym] = (int(datetime.combine(lo, dtime(0, 0), NY).timestamp() * 1000),
                    int(datetime.combine(hi, dtime(0, 0), NY).timestamp() * 1000))
    return out


def covered(sym: str, start: int, end: int) -> bool:
    p = path_for(sym)
    if not p.exists() or p.stat().st_size < 40:
        return False
    try:
        head = json.loads(p.read_text())
    except json.JSONDecodeError:
        return False
    return (head.get("from", 1 << 62) <= start and head.get("to", 0) >= end
            and head.get("resolution") == "1m")


def fetch_1m(symbol: str, start_ms: int, end_ms: int, key: str,
             limiter, host: str) -> list[dict]:
    """1-minute RTH bars. pm_history._fetch_from is hardcoded to 5-minute."""
    import urllib.parse
    from premarket_volume import request_json

    url = (f"{host}/v2/aggs/ticker/{urllib.parse.quote(symbol)}"
           f"/range/1/minute/{start_ms}/{end_ms}"
           f"?adjusted=false&sort=asc&limit=50000"
           f"&apiKey={urllib.parse.quote(key)}")
    out, pages = [], 0
    while url and pages < 10:
        limiter.wait()
        payload = request_json(url)
        pages += 1
        for r in payload.get("results") or []:
            out.append({"t": int(r["t"]), "o": float(r["o"]),
                        "h": float(r["h"]), "l": float(r["l"]),
                        "c": float(r["c"])})
        url = payload.get("next_url")
        if url and "apiKey=" not in url:
            url = f"{url}&apiKey={urllib.parse.quote(key)}"
    return out


def fetch(limit: int | None = None) -> int:
    import pm_history
    from premarket_volume import api_key

    key = api_key()
    if not key:
        sys.exit("no Polygon key in the environment")
    CACHE.mkdir(parents=True, exist_ok=True)
    b = read_book()
    windows = needed_windows(b)
    todo = [s for s, (a, z) in windows.items() if not covered(s, a, z)]
    print(f"{len(windows)} symbols needed, {len(todo)} to fetch", flush=True)
    limiter = pm_history.RateLimit(5.0)
    done = 0
    for sym in todo:
        start, end = windows[sym]
        try:
            bars = fetch_1m(sym, start, end, key, limiter, pm_history.HOSTS[0])
        except (SystemExit, ConnectionError) as exc:
            print(f"  {sym}: {exc}", flush=True)
            continue
        rth = [x for x in bars
               if dtime(9, 30) <= datetime.fromtimestamp(x["t"] / 1000, NY).time()
               <= dtime(15, 59)]
        tmp = path_for(sym).with_suffix(".tmp")
        tmp.write_text(json.dumps({"from": start, "to": end,
                                   "resolution": "1m", "bars": rth}))
        tmp.replace(path_for(sym))
        done += 1
        if done % 10 == 0:
            print(f"  {done}/{len(todo)} {sym} bars={len(rth)}", flush=True)
        if limit and done >= limit:
            print(f"stopping after {done}", flush=True)
            break
    print(f"done: {done} fetched, {len(todo) - done} left", flush=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()
    if args.fetch:
        return fetch(args.limit)

    b = read_book()
    rows, missing = [], 0
    cache: dict[str, pd.DataFrame] = {}
    for r in b.itertuples():
        if r.symbol not in cache:
            if not path_for(r.symbol).exists():
                missing += 1
                continue
            cache[r.symbol] = load_1m(r.symbol)
        day = session(cache[r.symbol], r.session, start=dtime(9, 35))
        if day.empty:
            missing += 1
            continue
        sign = 1.0 if r.side == "LONG" else -1.0
        entry = float(r.price)
        ex = mfe_mae(day, entry, sign)
        i_f, i_a = ex["i_mfe"], ex["i_mae"]
        row = {"symbol": r.symbol, "session": r.session, "side": r.side,
               "mfe": ex["mfe"], "mae": ex["mae"],
               "t_mfe": ex["t_mfe"], "t_mae": ex["t_mae"],
               "mae_first": i_a < i_f, "book_pnl": float(r.pnl),
               "range_pct": float(r.open_range_pct)}
        for k in (1.0, 1.5):
            sp = k * row["range_pct"]
            row[f"{k}x_close"], row[f"{k}x_close_why"] = stop_exit(
                day, entry, sign, sp, None, float(day.c.iloc[-1]))
            row[f"{k}x_10:00"], row[f"{k}x_10:00_why"] = stop_exit(
                day, entry, sign, sp, EARLY, float(day.c.iloc[-1]))
        row["nostop_close"], _ = stop_exit(day, entry, sign, None, None,
                                           float(day.c.iloc[-1]))
        row["nostop_10:00"], _ = stop_exit(day, entry, sign, None, EARLY,
                                           float(day.c.iloc[-1]))
        rows.append(row)

    d = pd.DataFrame(rows)
    out = []
    def say(line=""):
        out.append(line)
        print(line, flush=True)

    say(f"1-minute sequencing on {len(d)} of {len(b)} trades "
        f"({missing} without 1-minute bars)")
    gap = (d.nostop_close + COST_PCT - d.book_pnl).abs()
    say(f"sanity: no-stop close + cost vs book pnl max {gap.max():.2f}pp, "
        f"exact {int((gap < 0.05).sum())}/{len(d)}")

    say()
    say("--- sequence at 1-minute resolution (5-min result in brackets) ---")
    say(f"  MAE before MFE: {100 * d.mae_first.mean():.1f}%  [54.5%]")
    mins_m = d.t_mae.dt.hour * 60 + d.t_mae.dt.minute
    mins_f = d.t_mfe.dt.hour * 60 + d.t_mfe.dt.minute
    say(f"  median MAE {int(mins_m.median()) // 60:02d}:{int(mins_m.median()) % 60:02d}"
        f"  [10:07]   median MFE {int(mins_f.median()) // 60:02d}:"
        f"{int(mins_f.median()) % 60:02d}  [10:20]")
    for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 5), (5, 100)):
        s = d[(d.mae.abs() >= lo) & (d.mae.abs() < hi)]
        if len(s) < 5:
            continue
        say(f"  MAE {lo}-{hi}%: n={len(s):3d}, MAE first {100 * s.mae_first.mean():3.0f}%, "
            f"closed green {100 * (s.book_pnl > 0).mean():3.0f}%, "
            f"mean close {s.book_pnl.mean():+.2f}%")

    say()
    say(f"{'rule':26s} {'net%':>7s} {'95% CI (net)':>20s} {'win%':>6s} "
        f"{'total net $':>12s} {'stops':>6s}")
    for label, col, why, five in (
        ("no stop, close", "nostop_close", None, "+0.21"),
        ("no stop, 10:00", "nostop_10:00", None, "+0.19"),
        ("1.0x range, close", "1.0x_close", "1.0x_close_why", "+0.19"),
        ("1.0x range, 10:00", "1.0x_10:00", "1.0x_10:00_why", "+0.19"),
        ("1.5x range, close", "1.5x_close", "1.5x_close_why", "+0.19"),
        ("1.5x range, 10:00", "1.5x_10:00", "1.5x_10:00_why", "+0.18"),
    ):
        v = d[col]
        p, lo, hi = clustered(v, d.session, RNG)
        stopped = int((d[why] == "stop").sum()) if why else 0
        say(f"{label:26s} {p:7.2f} {f'[{lo:+.2f}, {hi:+.2f}]':>20s} "
            f"{100 * (v > 0).mean():6.1f} {v.sum() / 100 * NOTIONAL:12,.0f} "
            f"{stopped:6d}   (5-min {five}%)")

    say()
    say("--- did the 1-minute bars change any stop decision? ---")
    for k in (1.0, 1.5):
        s = d[d[f"{k}x_close_why"] == "stop"]
        say(f"  {k}x: fires on {len(s)} ({100 * len(s) / len(d):.0f}%), mean "
            f"{s[f'{k}x_close'].mean():+.2f}% vs {s.nostop_close.mean():+.2f}% held; "
            f"{int((s.book_pnl > 0).sum())} would have closed green")
        delta = s[f"{k}x_close"] - s["nostop_close"]
        say(f"      net effect {delta.sum():+.1f}pp "
            f"({delta.sum() / 100 * NOTIONAL:+,.0f} $)")

    say()
    say("--- how much did 5-minute bars overstate the extremes? ---")
    say(f"  1-minute MFE mean {d.mfe.mean():+.2f}% median {d.mfe.median():+.2f}%")
    say(f"  1-minute MAE mean {d.mae.mean():+.2f}% median {d.mae.median():+.2f}%")
    say("  (5-minute study: MFE mean +2.32%, MAE mean -2.22%; "
        "extremes cannot exceed the true ones, so differences here are the "
        "entry-bar convention, not resolution)")

    (DATA / "fade_1min_study.txt").write_text("\n".join(out) + "\n")
    print(f"\n-> {DATA / 'fade_1min_study.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""What would each book have said about NVDA on a given session?

Pulls one name's 1-minute Polygon bars for a single session (a handful of
requests, so it is cheap next to a full-universe pull), rebuilds that session's
daily and opening bars, and evaluates every rule the books use -- from data
available at the moment the rule decides:

    fade   |gap| >= 3% and the 09:30-09:35 bar points against the gap, plus the
           cross-sectional rvol ranking that decides membership of the book
    burst  close-to-close >= +4%, volume above the prior session, and a young
           TI65 (avg(close,7)/avg(close,65) >= 1.05 now, < 1.05 25 sessions ago)
           -> long at the next open, hold 5 sessions, 5% stop

The rvol ranking cannot be evaluated for one name: the fade's top-20 cut is a
cross-section of the whole universe that day, so this prints the name's own rvol
and how it compares with the fades that were actually traded, and says plainly
that membership is undetermined without the full pull.

    python3 nvda_play.py                       # NVDA, last completed session
    python3 nvda_play.py --symbol AMD --date 2026-11-12
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
EXT = ROOT / "data" / "cache_ext"
NY = ZoneInfo("America/New_York")
MIN_GAP = 3.0
TI, TI_WINDOW, YOUNG_LAG = 1.05, 65, 25
BURST_R1 = 4.0


def daily_history(symbol: str) -> pd.DataFrame:
    """The 1d cache fade_book_ext writes: columnar {t,o,h,l,c,v}, t in seconds."""
    path = EXT / f"1d_{symbol}.json"
    if not path.exists():
        sys.exit(f"no daily cache for {symbol}: run fade_book_ext.py --build first")
    df = pd.DataFrame(json.loads(path.read_text()))
    df["date"] = pd.to_datetime(df["t"], unit="s", utc=True) \
        .dt.tz_convert(NY).dt.date
    return df.sort_values("date").reset_index(drop=True)


def session_bars(symbol: str, day: date) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(5-minute RTH bars, 1-minute pre-market bars) for one session."""
    import pm_history
    from premarket_volume import api_key

    key = api_key()
    if not key:
        sys.exit("no Polygon key in the environment")
    start = int(datetime.combine(day, dtime(4, 0), NY).timestamp() * 1000)
    end = int(datetime.combine(day + timedelta(days=1), dtime(0, 0), NY)
              .timestamp() * 1000)
    bars = pm_history._fetch_from(symbol, start, end, key,
                                  pm_history.RateLimit(pm_history.RPM),
                                  pm_history.HOSTS[0])
    rth, pre = pm_history.split_bars(bars)
    def frame(rows):
        if not rows:
            return pd.DataFrame(columns=["t", "o", "h", "l", "c", "v"])
        f = pd.DataFrame(rows)
        f["t"] = pd.to_datetime(f["t"], unit="ms", utc=True).dt.tz_convert(NY)
        return f
    return frame(rth), frame(pre)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="NVDA")
    ap.add_argument("--date", default=None, help="YYYY-MM-DD (default: the "
                    "session after the daily cache's last bar)")
    args = ap.parse_args()
    sym = args.symbol.upper()

    daily = daily_history(sym)
    day = date.fromisoformat(args.date) if args.date else None
    rth, pre = session_bars(sym, day or daily.date.iloc[-1] + timedelta(days=1))
    if rth.empty:
        sys.exit(f"no RTH bars for {sym} on {day}; Polygon may not have "
                 "published that session yet")

    # That session's own daily bar, assembled from its 1-minute RTH bars.
    today = {"date": rth.t.iloc[0].date(), "o": rth.o.iloc[0], "h": rth.h.max(),
             "l": rth.l.min(), "c": rth.c.iloc[-1], "v": rth.v.sum()}
    hist = daily[daily.date < today["date"]].reset_index(drop=True)
    if hist.empty:
        sys.exit("no session before the requested date in the daily cache")
    prev = hist.iloc[-1]
    closes = np.append(hist.c.to_numpy(float), today["c"])

    gap = (today["o"] / prev.c - 1) * 100
    opn = rth.iloc[0]                      # the 09:30-09:35 bar
    bar_pct = (opn.c / opn.o - 1) * 100
    side = "LONG" if opn.c > opn.o else "SHORT"
    aligned = (gap > 0) == (side == "LONG")
    rvol = float(rth.iloc[0].v / hist.v.tail(14).mean())

    r1 = (today["c"] / prev.c - 1) * 100
    ti = closes[-7:].mean() / closes[-TI_WINDOW:].mean()
    ti_lag = closes[-7 - YOUNG_LAG:-YOUNG_LAG].mean() \
        / closes[-TI_WINDOW - YOUNG_LAG:-YOUNG_LAG].mean()

    out = []
    def say(line=""):
        out.append(line)
        print(line)

    say(f"{sym}  {today['date']}   "
        f"prev close {prev.c:.2f} ({prev.date})  open {today['o']:.2f}  "
        f"close {today['c']:.2f}  high {today['h']:.2f}  low {today['l']:.2f}")
    say(f"volume {today['v'] / 1e6:.1f}M vs prior {prev.v / 1e6:.1f}M "
        f"| pre-market bars {len(pre)}"
        + (f", {pre.v.sum() / 1e6:.2f}M shares" if len(pre) else ""))
    say()
    say("--- fade book (gap-band fade) ---")
    say(f"gap {gap:+.2f}%   opening bar {opn.t.strftime('%H:%M')}-"
        f"{(opn.t + pd.Timedelta(minutes=5)).strftime('%H:%M')} "
        f"{opn.o:.2f}->{opn.c:.2f} ({bar_pct:+.2f}%) = {side}")
    say(f"|gap| >= {MIN_GAP:.0f}%        : {'yes' if abs(gap) >= MIN_GAP else 'no'}")
    say(f"bar against the gap : {'yes' if not aligned else 'no (gap-aligned)'}")
    say(f"rvol (opening bar / 14d mean volume) : {rvol:.2f}x")
    verdict_fade = "would be a " + side + " fade candidate" \
        if abs(gap) >= MIN_GAP and not aligned else "no fade signal"
    say(f"=> {verdict_fade}; top-20 rvol membership undetermined "
        "without the full-universe pull")
    say()
    say("--- burst book (young TI65 + 4% breakout) ---")
    say(f"close-to-close {r1:+.2f}%  (>= +{BURST_R1:.0f}%: "
        f"{'yes' if r1 >= BURST_R1 else 'no'})")
    say(f"volume above prior session: {'yes' if today['v'] > prev.v else 'no'}")
    say(f"TI65 {ti:.3f} (>= {TI}: {'yes' if ti >= TI else 'no'})   "
        f"TI65 25 sessions ago {ti_lag:.3f} (< {TI}: "
        f"{'yes' if ti_lag < TI else 'no'})")
    fired = (r1 >= BURST_R1) and (today["v"] > prev.v) and ti >= TI \
        and ti_lag < TI
    say(f"=> {'LONG at the next open, hold 5 sessions, 5% stop' if fired else 'no burst signal'}")
    say()
    say("--- ORB book ---")
    say("no generator in the repo; cannot be evaluated")

    (ROOT / "data" / f"{sym.lower()}_play_{today['date']}.txt").write_text(
        "\n".join(out) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

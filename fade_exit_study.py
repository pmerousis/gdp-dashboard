#!/usr/bin/env python3
"""Is exiting at the close justified? Exit-time ladder and MFE/MAE on the fade book.

For every trade in data/fade_book_ext.csv the entry is the 09:35 close (the price
the book already used) and the side is the book's side. Each candidate exit is the
close of the last completed 5-minute bar before that clock time, so an exit named
10:00 is the 09:55 bar's close and 16:00 is the 15:55 bar's close -- no look-ahead
inside the exit bar.

MFE/MAE are measured from the entry bar onward to the close, signed in the trade's
favour: MFE is the furthest the trade ever ran for us, MAE the furthest against.
The time of the MFE says whether the gap-fill happens early and decays.

Costs are the same 18 bps round trip at every horizon, so the ladder isolates exit
timing, not cost. Intervals resample sessions.

    python3 fade_exit_study.py
"""
from __future__ import annotations

import sys
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import (COST_PCT, DATA, NOTIONAL, clock_exit, clustered,
                         load_5m, mfe_mae, read_book, session)

ROOT = Path(__file__).resolve().parent
EXITS = [("10:00", dtime(10, 0)), ("11:00", dtime(11, 0)),
         ("12:00", dtime(12, 0)), ("14:00", dtime(14, 0)),
         ("close", dtime(16, 0))]
RNG = np.random.default_rng(31)


def main() -> int:
    book = read_book()

    keep = []
    cache: dict[str, pd.DataFrame] = {}
    for i, r in enumerate(book.itertuples(), 1):
        if r.symbol not in cache:
            cache[r.symbol] = load_5m(r.symbol)
        day = session(cache[r.symbol], r.session, start=dtime(9, 30))
        if day.empty:
            continue
        sign = 1.0 if r.side == "LONG" else -1.0
        entry = float(r.price)
        row = {"symbol": r.symbol, "session": r.session, "side": r.side,
               "entry": entry, "book_pnl": float(r.pnl)}
        for label, hm in EXITS:
            row[label] = clock_exit(day, entry, sign, hm)
        # The entry bar stays excluded (this study's historical convention); the
        # short-side sign is the corrected one, shared with the other studies.
        ex = mfe_mae(day, entry, sign, skip_first=True)
        row["mfe"], row["mae"] = ex["mfe"], ex["mae"]
        row["mfe_time"] = ex["t_mfe"]
        keep.append(row)

    d = pd.DataFrame(keep)
    print(f"priced {len(d)} of {len(book)} book trades "
          f"({len(book) - len(d)} without 09:30 bars)")

    # Does our reconstruction reproduce the book's own close exit?
    gap = (d["close"] - d.book_pnl).abs()
    print(f"close exit vs book pnl: max {gap.max():.2f}pp, "
          f"median {gap.median():.3f}pp, exact(<0.01) {int((gap < 0.01).sum())}/{len(d)}")
    if gap.median() > 0.05:
        print("WARNING: reconstruction disagrees with the book; not reporting")

    out = []
    def say(line=""):
        out.append(line)
        print(line, flush=True)

    say()
    say(f"{'exit':>6s} {'trades':>7s} {'gross%':>7s} {'net%':>7s} "
        f"{'95% CI (net)':>20s} {'win%':>6s} {'med%':>7s} {'total net $':>12s}")
    for label, _ in EXITS:
        s = d.dropna(subset=[label])
        v = s[label] - COST_PCT
        p, lo, hi = clustered(v, s.session, RNG)
        say(f"{label:>6s} {len(s):7d} {s[label].mean():7.2f} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} "
            f"{100 * (v > 0).mean():6.1f} {v.median():7.2f} "
            f"{v.sum() / 100 * NOTIONAL:12,.0f}")

    say()
    say("fraction of the close-to-close move captured at each exit "
        "(gross, per trade):")
    base = d["close"].mean()
    for label, _ in EXITS:
        say(f"  {label:>6s} {d[label].mean():+.2f}%  = "
            f"{100 * d[label].mean() / base:5.1f}% of the close exit")

    say()
    say("paired, each exit minus holding to the close (net, session-clustered):")
    for label, _ in EXITS[:-1]:
        s = d.dropna(subset=[label])
        diff = (s[label] - s["close"])
        p, lo, hi = clustered(diff, s.session, RNG)
        say(f"  {label:>6s} {p:+.2f}pp  95% CI [{lo:+.2f}, {hi:+.2f}]")

    say()
    say("MFE / MAE (gross %, favourable positive):")
    say(f"  MFE  median {d.mfe.median():+.2f}  mean {d.mfe.mean():+.2f}  "
        f"p90 {d.mfe.quantile(.9):+.2f}  max {d.mfe.max():+.2f}")
    say(f"  MAE  median {d.mae.median():+.2f}  mean {d.mae.mean():+.2f}  "
        f"worst {d.mae.min():+.2f}")
    say(f"  realised (close) {d['close'].median():+.2f} median, "
        f"{d['close'].mean():+.2f} mean")
    give = d.mfe - d["close"]
    say(f"  give-back from MFE to the close: median {give.median():+.2f}pp, "
        f"mean {give.mean():+.2f}pp")

    say()
    say("when does the MFE happen?")
    clock = d.mfe_time.dt.time
    for cut in (dtime(10, 0), dtime(10, 30), dtime(11, 0), dtime(12, 0),
                dtime(14, 0)):
        share = 100 * (clock < cut).mean()
        say(f"  before {cut.strftime('%H:%M')}: {share:5.1f}% of trades")
    mins = d.mfe_time.dt.hour * 60 + d.mfe_time.dt.minute
    med = int(mins.median())
    say(f"  median MFE clock {med // 60:02d}:{med % 60:02d}")
    early = d[clock < dtime(11, 0)]
    late = d[clock >= dtime(11, 0)]
    say(f"  trades whose best price came before 11:00: n={len(early)}, "
        f"mean MFE {early.mfe.mean():+.2f}%, mean close {early['close'].mean():+.2f}%, "
        f"mean 11:00 exit {early['11:00'].mean():+.2f}%")
    say(f"  after 11:00: n={len(late)}, mean MFE {late.mfe.mean():+.2f}%, "
        f"mean close {late['close'].mean():+.2f}%, "
        f"mean 11:00 exit {late['11:00'].mean():+.2f}%")

    say()
    say("by side, close exit (net%):")
    for side, g in d.groupby("side"):
        v = g["close"] - COST_PCT
        p, lo, hi = clustered(v, g.session, RNG)
        say(f"  {side:5s} n={len(g):3d}  {p:+.2f}%  [{lo:+.2f}, {hi:+.2f}]  "
            f"MFE {g.mfe.mean():+.2f}  MAE {g.mae.mean():+.2f}")

    (DATA / "fade_exit_study.txt").write_text("\n".join(out) + "\n")
    print(f"\n-> {DATA / 'fade_exit_study.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

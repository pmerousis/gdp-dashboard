#!/usr/bin/env python3
"""Do profit targets beat holding the fade to the close?

Fixed limits at +1%, +1.5% and +2% (the median MFE was 1.92%), each also tried
with a 10:00 time stop, plus a trailing exit one opening range behind the best
price. Entry is the book's 09:35 close, side is the book's side, bars are the
5-minute cache, cost is 18 bps round trip and intervals resample sessions.

A limit is assumed to fill when the bar's favourable extreme reaches the level;
if the bar opens beyond it, the fill is the open (better price). A trailing stop
arms once the trade is in profit and fills at its level, or at the bar's open
when the bar gaps through it.

    python3 fade_target_study.py
"""
from __future__ import annotations

import sys
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import (COST_PCT, DATA, NOTIONAL, clustered, load_5m,
                         mfe_mae, read_book, session, target_exit)

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
RNG = np.random.default_rng(53)
EARLY = dtime(10, 0)


def main() -> int:
    book = read_book()

    cache: dict[str, pd.DataFrame] = {}
    rows = []
    for r in book.itertuples():
        if r.symbol not in cache:
            cache[r.symbol] = load_5m(r.symbol)
        day = session(cache[r.symbol], r.session, start=dtime(9, 35))
        if day.empty:
            continue
        sign = 1.0 if r.side == "LONG" else -1.0
        entry, close_px = float(r.price), float(day.c.iloc[-1])
        row = {"symbol": r.symbol, "session": r.session, "side": r.side,
               "entry": entry,
               "mfe": mfe_mae(day, entry, sign)["mfe"],
               "book_pnl": float(r.pnl), "range_pct": float(r.open_range_pct)}
        for t in (1.0, 1.5, 2.0):
            for clock, tag in ((None, "close"), (EARLY, "10:00")):
                pnl, why, hold = target_exit(day, entry, sign, t, None, clock,
                                             close_px)
                row[f"t{t}_{tag}"] = pnl
                row[f"t{t}_{tag}_why"] = why
                row[f"t{t}_{tag}_hold"] = hold
        for clock, tag in ((None, "close"), (EARLY, "10:00")):
            pnl, why, hold = target_exit(day, entry, sign, None,
                                         row["range_pct"], clock, close_px)
            row[f"trail_{tag}"] = pnl
            row[f"trail_{tag}_why"] = why
            row[f"trail_{tag}_hold"] = hold
            pnl, _, hold = target_exit(day, entry, sign, None, None, clock,
                                       close_px)
            row[f"base_{tag}"] = pnl
            row[f"base_{tag}_hold"] = hold
        rows.append(row)

    d = pd.DataFrame(rows)
    out = []
    def say(line=""):
        out.append(line)
        print(line, flush=True)

    say(f"trades: {len(d)}")
    gap = (d.base_close + COST_PCT - d.book_pnl).abs()
    say(f"sanity: no-target close + cost vs book pnl max {gap.max():.2f}pp, "
        f"exact {int((gap < 0.05).sum())}/{len(d)}")

    say()
    say(f"{'rule':26s} {'net%':>7s} {'95% CI (net)':>20s} {'win%':>6s} "
        f"{'med%':>6s} {'total net $':>12s} {'hold min':>9s} {'target hit':>11s}")
    variants = [("hold to close", "base_close", None),
                ("hold to 10:00", "base_10:00", None),
                ("target +1.0%, close", "t1.0_close", "t1.0_close_why"),
                ("target +1.0%, 10:00", "t1.0_10:00", "t1.0_10:00_why"),
                ("target +1.5%, close", "t1.5_close", "t1.5_close_why"),
                ("target +1.5%, 10:00", "t1.5_10:00", "t1.5_10:00_why"),
                ("target +2.0%, close", "t2.0_close", "t2.0_close_why"),
                ("target +2.0%, 10:00", "t2.0_10:00", "t2.0_10:00_why"),
                ("trail 1.0x range, close", "trail_close", "trail_close_why"),
                ("trail 1.0x range, 10:00", "trail_10:00", "trail_10:00_why")]
    for label, col, why in variants:
        v = d[col]
        p, lo, hi = clustered(v, d.session, RNG)
        hold = d[col.replace("base", "base") + "_hold"].mean() \
            if f"{col}_hold" in d else float("nan")
        hit = f"{100 * (d[why] == 'target').mean():.0f}%" if why else "-"
        say(f"{label:26s} {p:7.2f} {f'[{lo:+.2f}, {hi:+.2f}]':>20s} "
            f"{100 * (v > 0).mean():6.1f} {v.median():6.2f} "
            f"{v.sum() / 100 * NOTIONAL:12,.0f} {hold:9.0f} {hit:>11s}")

    say()
    say("paired against holding to the close (net, session-clustered):")
    for label, col, _ in variants[2:]:
        diff = d[col] - d["base_close"]
        p, lo, hi = clustered(diff, d.session, RNG)
        say(f"  {label:26s} {p:+.2f}pp  [{lo:+.2f}, {hi:+.2f}]")

    say()
    say("how much of the available move the targets keep:")
    for t in (1.0, 1.5, 2.0):
        s = d[d[f"t{t}_close_why"] == "target"]
        say(f"  +{t:.1f}% target: hit by {len(s)} of {len(d)} "
            f"({100 * len(s) / len(d):.0f}%), mean exit "
            f"{d[f't{t}_close'].mean():+.2f}% net; missed trades averaged "
            f"{d.loc[d[f't{t}_close_why'] != 'target', f't{t}_close'].mean():+.2f}%")
    say(f"  mean MFE available: {d.mfe.mean():+.2f}%  "
        f"median {d.mfe.median():+.2f}%")

    say()
    say("targets that fill before 10:00:")
    for t in (1.0, 1.5, 2.0):
        both = d[f"t{t}_10:00_why"] == "target"
        allready = d[f"t{t}_close_why"] == "target"
        say(f"  +{t:.1f}%: {100 * both.mean():.0f}% of all trades fill by 10:00, "
            f"out of {100 * allready.mean():.0f}% that ever fill")

    say()
    say("by side, +1.5% target with 10:00 clock (net):")
    for side, g in d.groupby("side"):
        p, lo, hi = clustered(g["t1.5_10:00"], g.session, RNG)
        p0, lo0, hi0 = clustered(g["base_close"], g.session, RNG)
        say(f"  {side:5s} target {p:+.2f}% [{lo:+.2f}, {hi:+.2f}]   "
            f"hold {p0:+.2f}% [{lo0:+.2f}, {hi0:+.2f}]")

    (DATA / "fade_target_study.txt").write_text("\n".join(out) + "\n")
    print(f"\n-> {DATA / 'fade_target_study.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

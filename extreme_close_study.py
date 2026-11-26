#!/usr/bin/env python3
"""Isolate variant C's selection: filter on where the opening bar closed.

entry_study.py found that a stop through the far side of the opening range traded
only 264 of 312 names and that the 48 it skipped averaged -3.45% (6% winners).
That selection was worth +0.53pp per book trade, but paying for it with a worse
fill cost 0.67pp. This asks whether the selection can be had for free.

The natural candidate, and the one the stop entry was implicitly using: where the
opening bar closed inside its own range, measured in the direction of the fade.
With e = 0 the bar closed exactly at the extreme the fade is betting against
(the low for a short, the high for a long); e = 1 is the other end. A stop at that
extreme fills instantly when e is small, which is why the two are entangled.

Everything is priced with the book's own 09:35 entry, 18 bps round trip, close
exit and session-clustered intervals, so a variant's difference from the full book
is pure selection. Reported both ways round:

  skip e <= X     the filter as asked: drop trades that closed at the extreme
  keep e <= X     the complement: keep only those, which is what C effectively
                  refused to pay for

    python3 extreme_close_study.py
"""
from __future__ import annotations

import json
import sys
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import (COST_PCT, DATA, NOTIONAL, NY, clustered, load_5m,
                         read_book, session, stop_exit)

ROOT = Path(__file__).resolve().parent
PM5 = DATA / "pm_5m"
RNG = np.random.default_rng(83)
OPEN_BAR = dtime(9, 30)
CUTS = (0.0, 0.05, 0.10, 0.20, 0.30, 0.50)


def open_bar(symbol: str, day):
    """The 09:30-09:35 bar (only data/pm_5m carries it)."""
    d = json.loads((PM5 / f"{symbol.replace('^', '_')}.json").read_text())
    rows = d["bars"] if isinstance(d, dict) and "bars" in d else d
    df = pd.DataFrame(rows)
    unit = "s" if float(df["t"].max()) < 1e11 else "ms"
    df["t"] = pd.to_datetime(df["t"], unit=unit, utc=True).dt.tz_convert(NY)
    b = df[(df.t.dt.date == day) & (df.t.dt.time == OPEN_BAR)]
    return b.iloc[0] if len(b) else None


def main() -> int:
    book = read_book()
    out: list[str] = []

    def say(line: str = "") -> None:
        out.append(line)
        print(line, flush=True)

    rows, dropped = [], 0
    for r in book.itertuples():
        ob = open_bar(r.symbol, r.session)
        if ob is None:
            dropped += 1
            continue
        d5 = session(load_5m(r.symbol), r.session, start=dtime(9, 35))
        if d5.empty:
            dropped += 1
            continue
        sign = 1.0 if r.side == "LONG" else -1.0
        entry = float(r.price)
        close_px = float(d5.c.iloc[-1])
        hi, lo = float(ob.h), float(ob.l)
        rng = hi - lo
        # e: fractional distance from the extreme the fade is betting against.
        # short -> closed at the low is e=0; long -> closed at the high is e=0.
        e = ((entry - lo) / rng) if sign < 0 else ((hi - entry) / rng)
        pnl, _ = stop_exit(d5, entry, sign, None, None, close_px)
        rows.append({"symbol": r.symbol, "session": r.session, "side": r.side,
                     "sign": sign, "entry": entry, "ob_h": hi, "ob_l": lo,
                     "e": e, "bar_pct": float(r.bar_pct),
                     "fade_move": sign * float(r.bar_pct) * -1,  # move against the fade
                     "range_pct": float(r.open_range_pct),
                     "gap_pct": float(r.gap_pct), "pnl": pnl,
                     "book_pnl": float(r.pnl), "close_px": close_px})

    d = pd.DataFrame(rows)
    say(f"book: {len(book)} trades, {book.session.nunique()} sessions ({dropped} dropped)")
    gap = (d.pnl + COST_PCT - d.book_pnl).abs()
    say(f"sanity: 09:35 entry + cost vs book pnl max {gap.max():.2f}pp, "
        f"exact {int((gap < 0.05).sum())}/{len(d)}")

    base, blo, bhi = clustered(d.pnl, d.session, RNG)
    say(f"full book: {base:+.2f}% net  [{blo:+.2f}, {bhi:+.2f}]  "
        f"win {100 * (d.pnl > 0).mean():.1f}%  n={len(d)}")

    say()
    say("--- where the opening bar closed, in the fade direction ---")
    say(f"  e = distance from the fade-side extreme as a fraction of the bar's range")
    say(f"  overall: median {d.e.median():.2f}, quartiles {d.e.quantile(.25):.2f} / "
        f"{d.e.quantile(.75):.2f}   at the extreme (e=0): {int((d.e <= 0).sum())} trades")
    say(f"  closed in the top/bottom 10% of its range: {int((d.e <= 0.10).sum())} "
        f"({100 * (d.e <= 0.10).mean():.0f}%)   top/bottom 20%: "
        f"{int((d.e <= 0.20).sum())} ({100 * (d.e <= 0.20).mean():.0f}%)")
    for side, g in d.groupby("side"):
        say(f"  {side:5s} n={len(g):3d}  median e {g.e.median():.2f}, "
            f"e<=0.10: {100 * (g.e <= 0.10).mean():.0f}%, "
            f"mean net {g.pnl.mean():+.2f}%")
    say(f"  the trades variant C skipped (never came back to the range edge) were "
        f"expected to sit high on e -- see the overlap block below")

    say()
    say("--- FILTER AS ASKED: skip trades that closed at the fade-side extreme ---")
    say(f"{'rule':26s} {'kept':>5s} {'skipped':>8s} {'net%':>7s} {'95% CI (net)':>20s} "
        f"{'win%':>6s} {'skipped mean':>13s}")
    for x in CUTS:
        keep = d[d.e > x]
        skip = d[d.e <= x]
        if len(keep) < 10:
            continue
        p, lo, hi = clustered(keep.pnl, keep.session, RNG)
        say(f"{f'skip e <= {x:.2f}':26s} {len(keep):5d} {len(skip):8d} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} {100 * (keep.pnl > 0).mean():6.1f} "
            f"{skip.pnl.mean() if len(skip) else float('nan'):+13.2f}")
    say(f"{'  (full book)':26s} {len(d):5d} {0:8d} {base:7.2f} "
        f"{f'[{blo:+.2f}, {bhi:+.2f}]':>20s} {100 * (d.pnl > 0).mean():6.1f}")

    say()
    say("--- COMPLEMENT: keep only the extreme-closers, which is what C refused ---")
    say(f"{'rule':26s} {'kept':>5s} {'skipped':>8s} {'net%':>7s} {'95% CI (net)':>20s} "
        f"{'win%':>6s} {'skipped mean':>13s}")
    for x in (0.0, 0.05, 0.10, 0.20, 0.30):
        keep = d[d.e <= x]
        skip = d[d.e > x]
        if len(keep) < 10:
            continue
        p, lo, hi = clustered(keep.pnl, keep.session, RNG)
        say(f"{f'keep e <= {x:.2f}':26s} {len(keep):5d} {len(skip):8d} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} {100 * (keep.pnl > 0).mean():6.1f} "
            f"{skip.pnl.mean():+13.2f}")

    say()
    say("--- simpler proxies ---")
    say("  (a) large opening-bar move AGAINST the fade, absolute size")
    say(f"{'rule':26s} {'kept':>5s} {'net%':>7s} {'95% CI (net)':>20s} {'win%':>6s} "
        f"{'skipped mean':>13s}")
    for x in (2.0, 3.0, 4.0, 5.0):
        keep = d[d.fade_move.abs() < x]
        skip = d[d.fade_move.abs() >= x]
        if len(keep) < 10 or len(skip) < 3:
            continue
        p, lo, hi = clustered(keep.pnl, keep.session, RNG)
        say(f"{f'skip |move| >= {x:.0f}%':26s} {len(keep):5d} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} {100 * (keep.pnl > 0).mean():6.1f} "
            f"{skip.pnl.mean():+13.2f}")
    say("  (b) wide opening range as a share of the daily range already used")
    for x in (0.5, 0.75, 1.0):
        keep = d[d.range_pct < x * d.range_pct.median()]
        skip = d[d.range_pct >= x * d.range_pct.median()]
        if len(keep) < 10:
            continue
        p, lo, hi = clustered(keep.pnl, keep.session, RNG)
        say(f"{f'skip range >= {x:.2f}x median':26s} {len(keep):5d} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} {100 * (keep.pnl > 0).mean():6.1f} "
            f"{skip.pnl.mean():+13.2f}")

    say()
    say("--- overlap with variant C's skipped set ---")
    try:
        c = pd.read_csv(DATA / "entry_study_trades.csv")[["symbol", "session", "c_filled"]]
        c["session"] = pd.to_datetime(c.session).dt.date
        d2 = d.merge(c, on=["symbol", "session"], how="left")
        got = d2[d2.c_filled == True]
        miss = d2[d2.c_filled == False]
        say(f"  C traded {len(got)}, skipped {len(miss)}")
        say(f"  e on C's skipped trades:   median {miss.e.median():.2f} "
            f"(quartiles {miss.e.quantile(.25):.2f} / {miss.e.quantile(.75):.2f})")
        say(f"  e on C's traded trades:    median {got.e.median():.2f} "
            f"(quartiles {got.e.quantile(.25):.2f} / {got.e.quantile(.75):.2f})")
        say(f"  of the {len(miss)} C skipped, {int((miss.e > 0.10).sum())} have e > 0.10 "
            f"({100 * (miss.e > 0.10).mean():.0f}%)")
        say(f"  of the {int((d.e <= 0.10).sum())} with e <= 0.10, "
            f"{int((d2[d2.e <= 0.10].c_filled == False).sum())} were skipped by C")
        say("  does e explain C's skipped trades? mean net% by e bucket")
        say(f"    {'e bucket':12s} {'C traded':>18s} {'C skipped':>18s}")
        for lo_, hi_ in ((0.0, 0.10), (0.10, 0.20), (0.20, 0.30), (0.30, 1.01)):
            gc = got[(got.e > lo_) & (got.e <= hi_)]
            gm = miss[(miss.e > lo_) & (miss.e <= hi_)]
            a = f"{gm.pnl.mean():+.2f}% (n={len(gm):3d})" if len(gm) else "-"
            b = f"{gc.pnl.mean():+.2f}% (n={len(gc):3d})" if len(gc) else "-"
            say(f"    {f'{lo_:.2f}-{hi_:.2f}':12s} {b:>18s} {a:>18s}")
    except FileNotFoundError:
        say("  (run entry_study.py first for the overlap)")

    say()
    say("--- verdict inputs ---")
    for x in (0.05, 0.10, 0.20):
        keep = d[d.e <= x]
        skip = d[d.e > x]
        pk, lk, hk = clustered(keep.pnl, keep.session, RNG)
        ps, ls, hs = clustered(skip.pnl, skip.session, RNG)
        say(f"  e <= {x:.2f}: n={len(keep):3d} {pk:+.2f}% [{lk:+.2f}, {hk:+.2f}]   "
            f"rest n={len(skip):3d} {ps:+.2f}% [{ls:+.2f}, {hs:+.2f}]")
    say(f"  full book {base:+.2f}% [{blo:+.2f}, {bhi:+.2f}]")

    (DATA / "extreme_close_study.txt").write_text("\n".join(out) + "\n")
    d.to_csv(DATA / "extreme_close_study_trades.csv", index=False)
    print(f"\n-> {DATA / 'extreme_close_study.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Test the fade's natural exit: the prior close, i.e. the gap filled.

Every target priced so far (fade_target_study.py) was an arbitrary round number --
1.0, 1.5, 2.0% -- and all of them lost to holding. The thesis of a gap fade is
mean reversion of the gap, so the exit that actually matches the thesis is the
prior close (full gap fill) or the halfway point (50% fill). This prices both
against holding and against the fixed ladder, on the same 312 trades and the same
cost conventions, then reports the distribution of how much of the gap each trade
really fills by the close -- the raw statement of the thesis, independent of any
exit rule.

Prior close comes from the daily cache (the last session strictly before the
trade day), never from the trade day itself, and the gap is reconstructed from
the 09:35 bar's open as a check against the book's own gap_pct.

    python3 gapfill_study.py
"""
from __future__ import annotations

import json
import sys
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import (COST_PCT, DATA, NOTIONAL, clustered, load_5m,
                         read_book, session, stop_exit, target_exit)

ROOT = Path(__file__).resolve().parent
DAILY = DATA / "cache_ext"
RNG = np.random.default_rng(73)
EARLY = dtime(10, 0)


def load_daily(symbol: str) -> pd.DataFrame:
    d = json.loads((DAILY / f"1d_{symbol.replace('^', '_')}.json").read_text())
    df = pd.DataFrame(d if isinstance(d, list) else {k: d[k] for k in ("t", "o", "h", "l", "c", "v")})
    unit = "s" if float(df["t"].max()) < 1e11 else "ms"
    df["t"] = pd.to_datetime(df["t"], unit=unit, utc=True).dt.tz_convert("America/New_York")
    df = df.sort_values("t").reset_index(drop=True)
    df["day"] = df.t.dt.date
    return df


def prior_close(daily: pd.DataFrame, day) -> float | None:
    hist = daily[daily.day < day]
    return float(hist.c.iloc[-1]) if len(hist) else None


def main() -> int:
    book = read_book()
    daily_cache: dict[str, pd.DataFrame] = {}
    bar_cache: dict[str, pd.DataFrame] = {}

    rows = []
    dropped = 0
    for r in book.itertuples():
        if r.symbol not in daily_cache:
            try:
                daily_cache[r.symbol] = load_daily(r.symbol)
            except FileNotFoundError:
                daily_cache[r.symbol] = pd.DataFrame()
        pc = prior_close(daily_cache[r.symbol], r.session) if len(daily_cache[r.symbol]) else None
        if pc is None:
            dropped += 1
            continue
        if r.symbol not in bar_cache:
            bar_cache[r.symbol] = load_5m(r.symbol)
        d5 = session(bar_cache[r.symbol], r.session, start=dtime(9, 35))
        if d5.empty:
            dropped += 1
            continue

        sign = 1.0 if r.side == "LONG" else -1.0
        entry = float(r.price)
        close_px = float(d5.c.iloc[-1])
        # The book's gap_pct is measured at the 09:30 open; the 5m cache starts at
        # 09:35, so the open is recovered from the gap itself, and the first bar's
        # move (open -> 09:35 entry) is checked against the book's bar_pct.
        day_open = pc * (1 + float(r.gap_pct) / 100)
        bar_from_gap = (entry / day_open - 1) * 100
        # Remaining gap at the 09:35 entry, and the profit if it fully fills.
        gap_room = sign * (pc - entry) / entry * 100  # > 0 when prior close is still ahead
        frac = (entry - close_px) / (entry - pc) if abs(entry - pc) > 1e-9 else np.nan
        # Share of the gap already given back by the time we enter.
        retr = ((day_open - entry) / (day_open - pc)
                if abs(day_open - pc) > 1e-9 else np.nan)

        row = {"symbol": r.symbol, "session": r.session, "side": r.side, "entry": entry,
               "prior_close": pc, "gap_pct": float(r.gap_pct),
               "bar_from_gap": bar_from_gap, "bar_pct_book": float(r.bar_pct),
               "retraced": retr, "gap_room_pct": gap_room,
               "abs_gap_pct": abs(float(r.gap_pct)), "abs_room_pct": abs(gap_room),
               "over_filled": gap_room <= 0,
               "filled_by_close": frac, "close_px": close_px, "book_pnl": float(r.pnl)}
        for tag, mult in (("gap100", 1.0), ("gap50", 0.5)):
            tgt = gap_room * mult
            if gap_room <= 0:
                # The prior close is already through: the fade is complete before
                # the entry, so the rule would open and close at once for a cost.
                pnl, why = -COST_PCT, "already"
            else:
                pnl, why, _ = target_exit(d5, entry, sign, tgt, None, None, close_px)
            row[f"{tag}_pct"] = tgt
            row[f"{tag}_close"], row[f"{tag}_why"] = pnl, why
        for t in (1.0, 1.5, 2.0):
            pnl, why, held = target_exit(d5, entry, sign, t, None, None, close_px)
            row[f"t{t}_close"], row[f"t{t}_why"] = pnl, why
        for tstop, tag in ((None, "close"), (EARLY, "10:00")):
            pnl, _ = stop_exit(d5, entry, sign, None, tstop, close_px)
            row[f"hold_{tag}"] = pnl
        rows.append(row)

    d = pd.DataFrame(rows)
    out: list[str] = []

    def say(line: str = "") -> None:
        out.append(line)
        print(line, flush=True)

    say(f"book: {len(book)} trades, {book.symbol.nunique()} symbols, "
        f"{book.session.min()}..{book.session.max()}, {book.session.nunique()} sessions")
    say(f"priced: {len(d)} trades ({dropped} dropped: no prior session or no bars)")
    gap = (d.hold_close + COST_PCT - d.book_pnl).abs()
    say(f"sanity: no-stop close + cost vs book pnl max {gap.max():.2f}pp, "
        f"exact {int((gap < 0.05).sum())}/{len(d)}")
    # The gap is quoted at the 09:30 open, so the test is the first bar's move:
    # open (implied by the gap) -> 09:35 entry must reproduce the book's bar_pct.
    err = (d.bar_from_gap - d.bar_pct_book).abs()
    say(f"sanity: first-bar move from implied open to 09:35 entry vs book bar_pct -- "
        f"median {err.median():.3f}pp, p95 {err.quantile(.95):.3f}pp, "
        f"within 0.10pp on {int((err < 0.10).sum())}/{len(d)}")

    say()
    say("--- gap geometry ---")
    say(f"  |gap| (open vs prior close): median {d.gap_pct.abs().median():.2f}%, "
        f"quartiles {d.gap_pct.abs().quantile(.25):.2f} / {d.gap_pct.abs().quantile(.75):.2f}%, "
        f"max {d.gap_pct.abs().max():.2f}%")
    say(f"  gap remaining at the 09:35 entry (full-fill distance): median "
        f"{d.gap_room_pct.median():.2f}% of entry, quartiles "
        f"{d.gap_room_pct.quantile(.25):.2f} / {d.gap_room_pct.quantile(.75):.2f}%")
    say(f"  share of the gap already given back before 09:35 (09:30 open -> entry): "
        f"median {100 * d.retraced.median():.0f}%, quartiles "
        f"{100 * d.retraced.quantile(.25):.0f} / {100 * d.retraced.quantile(.75):.0f}%")
    say(f"  trades already through the prior close at 09:35: {int(d.over_filled.sum())} "
        f"({100 * d.over_filled.mean():.0f}%) -- the fade is complete before we enter")

    say()
    say("--- how much of the gap actually fills by the close ---")
    f = d.filled_by_close.dropna()
    say(f"  n={len(f)}   median {100 * f.median():.0f}%   "
        f"quartiles {100 * f.quantile(.25):.0f} / {100 * f.quantile(.75):.0f}%   "
        f"mean {100 * f.mean():.0f}%")
    for lo, hi, name in ((-1e9, 0, "never traded through entry"),
                         (0, 0.5, "0-50% filled"),
                         (0.5, 1.0, "50-100% filled"),
                         (1.0, 1e9, "overshot past the prior close")):
        s = d[(d.filled_by_close > lo) & (d.filled_by_close <= hi)] if lo > -1e8 else d[d.filled_by_close <= 0]
        if len(s):
            say(f"  {name:28s} n={len(s):3d} ({100 * len(s) / len(d):3.0f}%)   "
                f"mean close {s.book_pnl.mean():+.2f}%")
    say(f"  fully filled (>=100%): {int((d.filled_by_close >= 1).sum())} trades "
        f"({100 * (d.filled_by_close >= 1).mean():.0f}%)")
    say("  by side:")
    for side, g in d.groupby("side"):
        ff = g.filled_by_close.dropna()
        say(f"    {side:5s} n={len(g):3d}  median {100 * ff.median():.0f}%  "
            f"mean {100 * ff.mean():.0f}%  fully filled {100 * (ff >= 1).mean():.0f}%  "
            f"never through entry {100 * (ff <= 0).mean():.0f}%")
    say("  by gap size (09:30 open vs prior close):")
    for lo, hi in ((0, 4), (4, 8), (8, 100)):
        s = d[(d.abs_gap_pct > lo) & (d.abs_gap_pct <= hi)]
        if len(s) < 5:
            continue
        ff = s.filled_by_close.dropna()
        say(f"    |gap| {lo}-{hi}%: n={len(s):3d}  median {100 * ff.median():.0f}%  "
            f"mean {100 * ff.mean():.0f}%  fully filled {100 * (ff >= 1).mean():.0f}%  "
            f"never through entry {100 * (ff <= 0).mean():.0f}%  "
            f"mean close {s.book_pnl.mean():+.2f}%")
    say("  by distance still open at entry:")
    for lo, hi in ((0, 2), (2, 4), (4, 8), (8, 100)):
        s = d[(d.abs_room_pct > lo) & (d.abs_room_pct <= hi)]
        if len(s) < 5:
            continue
        ff = s.filled_by_close.dropna()
        say(f"    {lo}-{hi}%: n={len(s):3d}  median {100 * ff.median():.0f}%  "
            f"mean {100 * ff.mean():.0f}%  fully filled {100 * (ff >= 1).mean():.0f}%  "
            f"mean close {s.book_pnl.mean():+.2f}%  over-filled {int(s.over_filled.sum())}")

    say()
    say("--- exits (net of 18 bps) ---")
    say(f"{'rule':26s} {'trades':>7s} {'hit':>6s} {'net%':>7s} {'95% CI (net)':>20s} "
        f"{'win%':>6s} {'med%':>6s} {'total net $':>12s}")
    variants = [("hold to close", "hold_close", None),
                ("hold to 10:00", "hold_10:00", None),
                ("gap 100% (prior close)", "gap100_close", "gap100_why"),
                ("gap 50%", "gap50_close", "gap50_why"),
                ("fixed +1.0%", "t1.0_close", "t1.0_why"),
                ("fixed +1.5%", "t1.5_close", "t1.5_why"),
                ("fixed +2.0%", "t2.0_close", "t2.0_why")]
    for label, col, why in variants:
        v = d[col]
        p, lo, hi = clustered(v, d.session, RNG)
        hit = 100 * (d[why] == "target").mean() if why else float("nan")
        hit_s = f"{hit:6.1f}" if why else f"{'-':>6s}"
        say(f"{label:26s} {len(d):7d} {hit_s} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} {100 * (v > 0).mean():6.1f} "
            f"{v.median():6.2f} {v.sum() / 100 * NOTIONAL:12,.0f}")

    say()
    say("--- paired against holding to the close (net, session-clustered) ---")
    for label, col in (("gap 100% (prior close)", "gap100_close"),
                       ("gap 50%", "gap50_close"),
                       ("fixed +1.0%", "t1.0_close"),
                       ("fixed +1.5%", "t1.5_close"),
                       ("fixed +2.0%", "t2.0_close"),
                       ("hold to 10:00", "hold_10:00")):
        delta = d[col] - d.hold_close
        p, lo, hi = clustered(delta, d.session, RNG)
        star = "  *" if (lo > 0 or hi < 0) else ""
        say(f"  {label:26s} {p:+.2f}pp  [{lo:+.2f}, {hi:+.2f}]{star}")

    say()
    say("--- by side ---")
    for side, g in d.groupby("side"):
        bits = [f"n={len(g):3d}"]
        for label, col in (("hold", "hold_close"), ("gap100", "gap100_close"),
                           ("gap50", "gap50_close"), ("+2.0%", "t2.0_close")):
            p, lo, hi = clustered(g[col], g.session, RNG)
            bits.append(f"{label} {p:+.2f}% [{lo:+.2f}, {hi:+.2f}]")
        for label, col in (("gap100", "gap100_close"), ("gap50", "gap50_close")):
            p, lo, hi = clustered(g[col] - g.hold_close, g.session, RNG)
            bits.append(f"{label}-hold {p:+.2f}pp [{lo:+.2f}, {hi:+.2f}]")
        say("  " + g.side.iloc[0] + ": " + "   ".join(bits))

    say()
    say("--- by distance to prior close at entry (net%, close exit) ---")
    say(f"{'room':>10s} {'n':>4s} {'gap100 hit':>11s} {'gap100 net':>11s} "
        f"{'gap50 hit':>10s} {'gap50 net':>10s} {'hold net':>9s}")
    for lo, hi in ((0, 2), (2, 4), (4, 8), (8, 100)):
        s = d[(d.abs_room_pct > lo) & (d.abs_room_pct <= hi)]
        if len(s) < 5:
            continue
        h100 = 100 * (s.gap100_why == "target").mean()
        h50 = 100 * (s.gap50_why == "target").mean()
        say(f"{f'{lo}-{hi}%':>10s} {len(s):4d} {h100:10.0f}% {s.gap100_close.mean():+11.2f} "
            f"{h50:9.0f}% {s.gap50_close.mean():+10.2f} {s.hold_close.mean():+9.2f}")

    say()
    say("--- verdict inputs ---")
    held = clustered(d.hold_close, d.session, RNG)[0]
    for label, col in (("gap 100%", "gap100_close"), ("gap 50%", "gap50_close")):
        p, lo, hi = clustered(d[col], d.session, RNG)
        say(f"  {label:10s} {p:+.2f}% [{lo:+.2f}, {hi:+.2f}] vs hold {held:+.2f}%   "
            f"hit {100 * (d[col.replace('_close', '_why')] == 'target').mean():.0f}%")
    say(f"  the thesis, measured: {100 * d.filled_by_close.median():.0f}% of the gap "
        f"fills at the median trade, {100 * (d.filled_by_close >= 1).mean():.0f}% of "
        f"trades fill it completely, {100 * (d.filled_by_close <= 0).mean():.0f}% "
        f"never trade through the entry at all")

    (DATA / "gapfill_study.txt").write_text("\n".join(out) + "\n")
    d.to_csv(DATA / "gapfill_study_trades.csv", index=False)
    print(f"\n-> {DATA / 'gapfill_study.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

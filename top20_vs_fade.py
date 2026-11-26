#!/usr/bin/env python3
"""Does the gap filter earn its keep? All 20 picks vs the gap-opposed subset.

Same population, same entry, same exit -- only the filter differs. Every session
the top-20 book is ranked on the 09:30 bar's volume against the name's own 14-day
average, doji picks are dropped, and the two books are:

    all 20   every pick, enter at the 09:35 close, side from the opening bar
    fade     only |gap| >= 3% pointing against that bar, same entry and exit

The secondary row prices the raw opening-range entry ("bias": arm only the stop
matching the bar's colour, no touch = no trade) so the two entry styles are not
confused.

Means are per trade, net of the 18 bps round trip used everywhere else (8 bps
slip + 1 bp commission per side). Intervals resample whole sessions, not trades,
because the picks of one morning share that morning's tape; the difference is a
paired cluster bootstrap over the sessions both books share.

    python3 top20_vs_fade.py                 # reuse data/top20_candidates_full.csv
    python3 top20_vs_fade.py --rebuild       # rebuild the pool from cache_ext
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import fade_book_ext
from entry_cost import build_candidates

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
POOL = DATA / "top20_candidates_full.csv"
NOTIONAL = 10_000.0
COST_PCT = 0.18
RNG = np.random.default_rng(7)
DRAWS = 4000


def pool(rebuild: bool) -> pd.DataFrame:
    if POOL.exists() and not rebuild:
        d = pd.read_csv(POOL)
    else:
        fade_book_ext.redirect()
        d = build_candidates()
        d.to_csv(POOL, index=False)
    d = d[d.body_frac >= 0.25].copy()
    d["session"] = pd.to_datetime(d.session).dt.date
    return d.reset_index(drop=True)


def clustered_ci(df: pd.DataFrame, value: str, draws: int = DRAWS) -> tuple:
    """Mean and a 95% interval from resampling sessions, not trades."""
    groups = [g[value].to_numpy(float) for _, g in df.groupby("session")]
    point = float(np.concatenate(groups).mean())
    out = np.empty(draws)
    for i in range(draws):
        pick = RNG.integers(0, len(groups), len(groups))
        out[i] = np.concatenate([groups[j] for j in pick]).mean()
    return point, *np.percentile(out, [2.5, 97.5])


def paired_diff(a: pd.DataFrame, b: pd.DataFrame, col: str,
                draws: int = DRAWS) -> tuple:
    """fade minus all-20, resampling the sessions both books share."""
    ga = {s: g[col].to_numpy(float) for s, g in a.groupby("session")}
    gb = {s: g[col].to_numpy(float) for s, g in b.groupby("session")}
    common = sorted(set(ga) & set(gb))
    point = np.concatenate([ga[s] for s in common]).mean() \
        - np.concatenate([gb[s] for s in common]).mean()
    out = np.empty(draws)
    for i in range(draws):
        pick = RNG.integers(0, len(common), len(common))
        xa = np.concatenate([ga[common[j]] for j in pick])
        xb = np.concatenate([gb[common[j]] for j in pick])
        out[i] = xa.mean() - xb.mean()
    lo, hi = np.percentile(out, [2.5, 97.5])
    return float(point), float(lo), float(hi), float((out < 0).mean())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild", action="store_true")
    args = ap.parse_args()

    d = pool(args.rebuild)
    d["net"] = d["close_pct"] - COST_PCT
    all20 = d
    fade = d[(d.gap_pct.abs() >= 3) & ~d.gap_aligned].copy()
    bias = d[d.triggered].copy()
    bias["net"] = bias["stop_pct"] - COST_PCT

    out = []
    def say(line=""):
        out.append(line)
        print(line, flush=True)

    say(f"pool: {len(d)} picks, {d.session.nunique()} sessions, "
        f"{d.session.min()}..{d.session.max()}")

    # The fade subset must be the fade book, trade for trade.
    book = pd.read_csv(DATA / "fade_book_ext.csv")
    book["session"] = pd.to_datetime(book.session).dt.date
    m = book.merge(fade, on=["symbol", "session", "side"], how="left",
                   suffixes=("_book", "_pool"))
    worst = float((m.pnl - m.close_pct).abs().max())
    say(f"fade subset vs fade book: {len(book)} book trades, "
        f"{len(fade)} subset, {int(m.close_pct.isna().sum())} missing, "
        f"max |pnl - close_pct| = {worst:.1e}")
    if len(m) != len(fade) or worst > 1e-9:
        print("ABORT: the subset is not the fade book")
        return 2

    say()
    say(f"{'book':34s} {'trades':>7s} {'sess':>5s} {'gross%':>7s} "
        f"{'net%':>7s} {'95% CI (net, session-clustered)':>34s} {'win%':>6s}")
    for label, frame, col in (
        ("all 20 picks, close entry", all20, "net"),
        ("all 20 picks, bias stop entry", bias, "net"),
        ("gap-opposed fade subset", fade, "net"),
    ):
        p, lo, hi = clustered_ci(frame, col)
        win = 100 * (frame[col] > 0).mean()
        say(f"{label:34s} {len(frame):7d} {frame.session.nunique():5d} "
            f"{frame[col].mean() + COST_PCT:7.2f} {p:7.2f} "
            f"{f'{lo:+.2f} .. {hi:+.2f}':>34s} {win:6.1f}")

    point, lo, hi, pneg = paired_diff(fade, all20, "net")
    say()
    say(f"fade minus all-20 (paired by session, net): {point:+.2f}% per trade, "
        f"95% CI [{lo:+.2f}, {hi:+.2f}], share of draws below zero {100 * pneg:.0f}%")
    point_b, lo_b, hi_b, _ = paired_diff(fade, bias, "net")
    say(f"fade minus bias-entry book:               {point_b:+.2f}% per trade, "
        f"95% CI [{lo_b:+.2f}, {hi_b:+.2f}]")

    say()
    say("per-session means (net, all-20 / fade), first 12 and last 12:")
    per = pd.concat([
        all20.groupby("session").net.agg(["mean", "size"]).add_prefix("all_"),
        fade.groupby("session").net.agg(["mean", "size"]).add_prefix("fade_"),
    ], axis=1)
    say(per.head(12).round(2).to_string())
    say(per.tail(12).round(2).to_string())
    say()
    both = per.dropna(subset=["fade_mean", "all_mean"])
    say(f"sessions where the fade beat the all-20 mean: "
        f"{int((both.fade_mean > both.all_mean).sum())} of {len(both)}")

    (DATA / "top20_vs_fade.txt").write_text("\n".join(out) + "\n")
    print(f"\n-> {DATA / 'top20_vs_fade.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

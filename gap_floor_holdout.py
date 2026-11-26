#!/usr/bin/env python3
"""Does the 5% gap floor hold up on data the band was not found in?

The 3-5% band was identified by looking at all 106 fade sessions, so no half of
this sample is truly out of sample. What can be done is to split it, report both
halves separately, and say which half is contaminated by the discovery:

  earlier half  sessions 1-53  -- built before any of the band work, but the band
                                   was still fitted on the full sample that
                                   includes it
  later half    sessions 54-106

and then, because a single chronological cut has one answer, run many random
50/50 splits of the sessions and count how often raising the floor helps on both
sides. Same population, entry, exit and 18 bps cost as the floor scan; intervals
resample sessions within each half.

    python3 gap_floor_holdout.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
POOL = DATA / "top20_candidates_full.csv"
COST_PCT = 0.18
NOTIONAL = 10_000.0
DRAWS = 4000
SPLITS = 500
RNG = np.random.default_rng(23)


def clustered(d: pd.DataFrame, col: str = "net") -> tuple:
    groups = [g[col].to_numpy(float) for _, g in d.groupby("session")]
    point = float(np.concatenate(groups).mean())
    out = np.empty(DRAWS)
    for i in range(DRAWS):
        pick = RNG.integers(0, len(groups), len(groups))
        out[i] = np.concatenate([groups[j] for j in pick]).mean()
    return point, *np.percentile(out, [2.5, 97.5])


def paired(a: pd.DataFrame, b: pd.DataFrame, col: str = "net") -> tuple:
    ga = {s: g[col].to_numpy(float) for s, g in a.groupby("session")}
    gb = {s: g[col].to_numpy(float) for s, g in b.groupby("session")}
    common = sorted(set(ga) & set(gb))
    point = np.concatenate([ga[s] for s in common]).mean() \
        - np.concatenate([gb[s] for s in common]).mean()
    out = np.empty(DRAWS)
    for i in range(DRAWS):
        pick = RNG.integers(0, len(common), len(common))
        out[i] = np.concatenate([ga[common[j]] for j in pick]).mean() \
            - np.concatenate([gb[common[j]] for j in pick]).mean()
    lo, hi = np.percentile(out, [2.5, 97.5])
    return float(point), float(lo), float(hi), len(common)


def main() -> int:
    d = pd.read_csv(POOL)
    d["session"] = pd.to_datetime(d.session).dt.date
    d = d[d.body_frac >= 0.25].copy()
    d["agap"] = d.gap_pct.abs()
    fade = d[~d.gap_aligned].copy()
    fade["net"] = fade["close_pct"] - COST_PCT
    sessions = sorted(fade.session.unique())

    out = []
    def say(line=""):
        out.append(line)
        print(line, flush=True)

    say(f"{len(fade)} gap-opposed picks over {len(sessions)} sessions "
        f"({sessions[0]}..{sessions[-1]}), net of {COST_PCT}%")

    mid = len(sessions) // 2
    halves = [("earlier half", sessions[:mid]), ("later half", sessions[mid:])]

    say()
    say(f"{'half':14s} {'book':>6s} {'trades':>7s} {'sess':>5s} {'net%':>7s} "
        f"{'95% CI':>20s} {'win%':>6s} {'total net $':>12s}")
    for name, ss in halves:
        sub = fade[fade.session.isin(ss)]
        for floor in (3.0, 5.0):
            s = sub[sub.agap >= floor]
            p, lo, hi = clustered(s)
            say(f"{name:14s} {floor:5.0f}% {len(s):7d} {s.session.nunique():5d} "
                f"{p:7.2f} {f'[{lo:+.2f}, {hi:+.2f}]':>20s} "
                f"{100 * (s.net > 0).mean():6.1f} "
                f"{s.net.sum() / 100 * NOTIONAL:12,.0f}")

    say()
    say("paired 5% minus 3% within each half:")
    for name, ss in halves:
        sub = fade[fade.session.isin(ss)]
        p, lo, hi, n = paired(sub[sub.agap >= 5], sub[sub.agap >= 3])
        say(f"  {name:14s} {p:+.2f}%/trade  95% CI [{lo:+.2f}, {hi:+.2f}]  "
            f"on {n} shared sessions")

    say()
    say("full sample, for reference:")
    p, lo, hi, n = paired(fade[fade.agap >= 5], fade[fade.agap >= 3])
    say(f"  both halves    {p:+.2f}%/trade  95% CI [{lo:+.2f}, {hi:+.2f}]  "
        f"on {n} shared sessions")

    say()
    say(f"{SPLITS} random 50/50 session splits:")
    diffsA, diffsB, both_pos, both_neg = [], [], 0, 0
    for _ in range(SPLITS):
        perm = RNG.permutation(len(sessions))
        a, b = {sessions[i] for i in perm[:mid]}, {sessions[i] for i in perm[mid:]}
        for ss, store in ((a, diffsA), (b, diffsB)):
            sub = fade[fade.session.isin(ss)]
            hi5 = sub[sub.agap >= 5].net
            lo3 = sub[sub.agap >= 3].net
            store.append(float(hi5.mean() - lo3.mean()) if len(hi5) else np.nan)
        if diffsA[-1] > 0 and diffsB[-1] > 0:
            both_pos += 1
        if diffsA[-1] < 0 and diffsB[-1] < 0:
            both_neg += 1
    da, db = np.array(diffsA), np.array(diffsB)
    say(f"  mean improvement per half: {np.nanmean(da):+.2f}% / {np.nanmean(db):+.2f}%")
    say(f"  halves where 5% beat 3%: {np.nanmean(da > 0) * 100:.0f}% and "
        f"{np.nanmean(db > 0) * 100:.0f}%")
    say(f"  splits where it won on both sides: {both_pos}/{SPLITS} "
        f"({100 * both_pos / SPLITS:.0f}%); lost on both: {both_neg}/{SPLITS}")
    say(f"  median improvement: {np.nanmedian(da):+.2f}% / {np.nanmedian(db):+.2f}%")

    (DATA / "gap_floor_holdout.txt").write_text("\n".join(out) + "\n")
    print(f"\n-> {DATA / 'gap_floor_holdout.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

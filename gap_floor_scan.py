#!/usr/bin/env python3
"""Does a higher gap floor beat the 3% fade? 3 / 5 / 8 / 12% over 106 sessions.

Population, entry and exit are held fixed at the fade book's: the top-20 picks of
the day, only those whose morning bar points against a gap of at least the floor,
entered at the 09:35 close, exited at the official close. Costs are the same
18 bps round trip, so every number is net.

Intervals resample sessions, not trades, and every floor is also compared against
the 3% baseline as a paired cluster bootstrap on the sessions both books share.

    python3 gap_floor_scan.py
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
FLOORS = (3.0, 5.0, 8.0, 12.0)
RNG = np.random.default_rng(11)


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

    out = []
    def say(line=""):
        out.append(line)
        print(line, flush=True)

    say(f"gap-opposed picks in the pool: {len(fade)} over "
        f"{fade.session.nunique()} sessions "
        f"({fade.session.min()}..{fade.session.max()}), net of {COST_PCT}%")

    say()
    say(f"{'floor':>6s} {'trades':>7s} {'sess':>5s} {'gross%':>7s} {'net%':>7s} "
        f"{'95% CI (net)':>20s} {'win%':>6s} {'med%':>6s} {'total net $':>12s}")
    books = {}
    for f in FLOORS:
        s = fade[fade.agap >= f].copy()
        books[f] = s
        p, lo, hi = clustered(s)
        say(f"{f:6.0f} {len(s):7d} {s.session.nunique():5d} "
            f"{s.net.mean() + COST_PCT:7.2f} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} "
            f"{100 * (s.net > 0).mean():6.1f} {s.net.median():6.2f} "
            f"{s.net.sum() / 100 * NOTIONAL:12,.0f}")

    say()
    say("versus the 3% fade (paired, sessions in both):")
    for f in FLOORS[1:]:
        p, lo, hi, n = paired(books[f], books[3.0])
        say(f"  {f:4.0f}% minus 3%: {p:+.2f}%/trade  95% CI [{lo:+.2f}, {hi:+.2f}]  "
            f"on {n} shared sessions")

    say()
    say("where the edge sits -- disjoint gap bands (net%):")
    bands = [(3, 5), (5, 8), (8, 12), (12, 1e9)]
    for lo_g, hi_g in bands:
        s = fade[(fade.agap >= lo_g) & (fade.agap < hi_g)]
        if s.empty:
            continue
        p, lo_, hi_ = clustered(s)
        label = f"{lo_g}-{hi_g}%" if hi_g < 1e9 else f">={lo_g}%"
        say(f"  {label:>8s}  n={len(s):3d}  net {p:+.2f}%  "
            f"CI [{lo_:+.2f}, {hi_:+.2f}]  win {100 * (s.net > 0).mean():3.0f}%  "
            f"total net ${s.net.sum() / 100 * NOTIONAL:,.0f}")

    say()
    say("side split (net%):")
    for label, s in (("all gaps >=3%", books[3.0]), (">=8%", books[8.0]),
                     (">=12%", books[12.0])):
        parts = [f"{side} n={len(g)} {g.net.mean():+.2f}%"
                 for side, g in s.groupby("side")]
        say(f"  {label:14s} " + "   ".join(parts))

    say()
    say("monthly net% per trade (3% vs 8% vs 12%):")
    def monthly(s):
        s = s.copy()
        s["month"] = pd.to_datetime(s.session).dt.to_period("M").astype(str)
        return s.groupby("month").net.agg(["mean", "size"])
    tbl = pd.concat({f"{f:.0f}%": monthly(books[f]) for f in (3.0, 8.0, 12.0)},
                    axis=1).round(2)
    say(tbl.to_string())

    say()
    say("concentration of the filtered edge:")
    for f in (5.0, 8.0, 12.0):
        s = books[f].sort_values("net", ascending=False)
        tot = s.net.sum()
        top10 = s.net.head(10).sum()
        say(f"  >={f:2.0f}%: {len(s)} trades, total net {tot:+.1f}pp "
            f"(${tot / 100 * NOTIONAL:,.0f}); top 10 trades {top10:+.1f}pp "
            f"= {100 * top10 / tot:.0f}% of it; "
            f"drop them and the mean turns {s.net.iloc[10:].mean():+.2f}%")
        worst = s.groupby("session").net.sum().min()
        say(f"          worst session {worst:+.1f}pp "
            f"(${worst / 100 * NOTIONAL:,.0f})")

    (DATA / "gap_floor_scan.txt").write_text("\n".join(out) + "\n")
    print(f"\n-> {DATA / 'gap_floor_scan.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Do the books move together, or does one pay when another loses?

Reads the one panel both deliverables already agree on (`data/daily_panel.csv`),
builds each book's daily net P&L and asks three separate questions:

  1. common-session correlation of daily P&L, in dollars (exposure-weighted)
     and per trade (edge co-movement, stripped of trade count);
  2. the conditional question as asked: on days book A is down, what does
     book B do -- mean, and share of those days B is up;
  3. same-symbol, same-session directional overlap, which is where a fade and
     a continuation book would be structurally opposed even if the daily
     totals were uncorrelated.

Nothing here re-settles a trade or touches an engine: it only regroups rows the
panel already wrote. Pure read-only analysis, new file, no flags on old scripts.

    python3 strategy_correlation.py
"""
from __future__ import annotations

import math
from itertools import combinations
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
STRATS = ("fade", "orb", "top20", "burst")
LABEL = {"fade": "GAP-BAND FADE", "orb": "OPENING-RANGE BIAS",
         "top20": "TOP-20 DOJI", "burst": "MOMENTUM BURST"}


def pearson(x: pd.Series, y: pd.Series) -> tuple[float, int]:
    j = pd.concat([x, y], axis=1, join="inner").dropna()
    n = len(j)
    if n < 3 or j.iloc[:, 0].std() == 0 or j.iloc[:, 1].std() == 0:
        return float("nan"), n
    return float(j.iloc[:, 0].corr(j.iloc[:, 1])), n


def spearman(x: pd.Series, y: pd.Series) -> tuple[float, int]:
    j = pd.concat([x, y], axis=1, join="inner").dropna()
    n = len(j)
    if n < 3:
        return float("nan"), n
    return float(j.iloc[:, 0].corr(j.iloc[:, 1], method="spearman")), n


def p_value(r: float, n: int) -> float:
    """Two-sided p for a Pearson r, t approximation, no SciPy dependency."""
    if not math.isfinite(r) or n < 3 or abs(r) >= 1:
        return float("nan")
    t = r * math.sqrt((n - 2) / (1 - r * r))
    # Student-t survival via the regularized incomplete beta.
    df = n - 2
    x = df / (df + t * t)
    return _betainc(df / 2.0, 0.5, x)


def _betainc(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta I_x(a,b), continued fraction (Lentz)."""
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lbeta = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
    front = math.exp(lbeta + a * math.log(x) + b * math.log1p(-x))
    if x < (a + 1) / (a + b + 2):
        return front * _cf(a, b, x) / a
    return 1.0 - front * _cf(b, a, 1.0 - x) / b


def _cf(a: float, b: float, x: float) -> float:
    tiny = 1e-30
    c, d = 1.0, 1.0 - (a + b) * x / (a + 1)
    d = 1.0 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((a + m2 - 1) * (a + m2)),
                   -(a + m) * (a + b + m) * x / ((a + m2) * (a + m2 + 1))):
            d = 1.0 + aa * d
            d = 1.0 / (d if abs(d) > tiny else tiny)
            c = 1.0 + aa / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1.0) < 1e-12:
            break
    return h


def star(p: float) -> str:
    if not math.isfinite(p):
        return ""
    return "***" if p < 0.01 else "**" if p < 0.05 else "*" if p < 0.10 else ""


def main() -> int:
    d = pd.read_csv(DATA / "daily_panel.csv")
    d["session"] = pd.to_datetime(d.session)
    d["usd"] = d.net / 100 * 10_000.0

    # Daily book P&L in dollars, and mean net % per trade that day.
    usd = d.pivot_table(index="session", columns="strategy", values="usd", aggfunc="sum")
    cnt = d.pivot_table(index="session", columns="strategy", values="usd", aggfunc="size")
    per = usd / cnt
    usd = usd.reindex(columns=list(STRATS))
    per = per.reindex(columns=list(STRATS))
    cnt = cnt.reindex(columns=list(STRATS))

    print("DAILY BOOK COVERAGE (panel rows, net of 18 bps)")
    print(f"{'book':20s} {'sessions':>8s} {'trades':>7s} {'first':>11s} {'last':>11s} "
          f"{'net $':>10s} {'avg/day':>9s} {'sd/day':>9s}")
    for s in STRATS:
        x = usd[s].dropna()
        print(f"{LABEL[s]:20s} {len(x):8d} {int(cnt[s].sum()):7d} "
              f"{str(x.index.min().date()):>11s} {str(x.index.max().date()):>11s} "
              f"{x.sum():10,.0f} {x.mean():9,.0f} {x.std():9,.0f}")
    print()

    # ------------------------------------------------------------------ #
    # 1. Pairwise correlation on common sessions
    # ------------------------------------------------------------------ #
    print("1. COMMON-SESSION CORRELATION  (Pearson r / Spearman rho)")
    print("   dollars  = exposure-weighted daily P&L as booked")
    print("   per trade = that day's mean net % per trade, so trade count is removed")
    print(f"   {'pair':28s} {'n':>4s} {'r$':>7s} {'p':>6s} {'rho':>7s} "
          f"{'r/trade':>8s} {'p':>6s}")
    corr_rows = []
    for a, b in combinations(STRATS, 2):
        r, n = pearson(usd[a], usd[b])
        rho, _ = spearman(usd[a], usd[b])
        rp, _ = pearson(per[a], per[b])
        corr_rows.append({"a": a, "b": b, "n": n, "r_usd": r,
                          "p_usd": p_value(r, n), "rho": rho,
                          "r_per": rp, "p_per": p_value(rp, n)})
        print(f"   {LABEL[a].split()[0]:>10s} x {LABEL[b].split()[0]:<12s} {n:4d} "
              f"{r:7.2f}{star(p_value(r, n)):3s} {p_value(r, n):6.3f} {rho:7.2f} "
              f"{rp:8.2f}{star(p_value(rp, n)):3s} {p_value(rp, n):6.3f}")
    print("   * p<0.10  ** p<0.05  *** p<0.01")
    print()

    # ------------------------------------------------------------------ #
    # 2. The question as asked: when A is down, what does B do?
    # ------------------------------------------------------------------ #
    print("2. WHEN ONE BOOK LOSES, WHAT DOES THE OTHER DO?")
    print("   conditioned on days book A's net P&L is negative, over common sessions")
    print(f"   {'A down -> B':34s} {'days':>5s} {'B mean $':>9s} {'B up%':>6s} "
          f"{'uncond B up%':>13s} {'lift':>6s}")
    for a, b in combinations(STRATS, 2):
        for x, y in ((a, b), (b, a)):
            j = pd.concat([usd[x], usd[y]], axis=1, join="inner").dropna()
            if j.empty:
                continue
            dn = j[j.iloc[:, 0] < 0]
            if dn.empty:
                continue
            up = 100 * (dn.iloc[:, 1] > 0).mean()
            base = 100 * (j.iloc[:, 1] > 0).mean()
            print(f"   {LABEL[x].split()[0]:>10s} -> {LABEL[y].split()[0]:<16s} "
                  f"{len(dn):5d} {dn.iloc[:, 1].mean():9,.0f} {up:6.1f} {base:13.1f} "
                  f"{up - base:+6.1f}")
    print()

    # ------------------------------------------------------------------ #
    # 3. Structural overlap: same symbol, same session, same or opposite side
    # ------------------------------------------------------------------ #
    print("3. SAME SYMBOL, SAME SESSION: ARE THE BOOKS ON OPPOSITE SIDES?")
    print("   share of shared symbol-sessions where the two books take opposite sides")
    print(f"   {'pair':30s} {'shared':>7s} {'opposite%':>10s} {'edge corr':>10s}")
    key = ["session", "symbol"]
    for a, b in combinations(STRATS, 2):
        ga = d[d.strategy == a][key + ["side", "net"]].drop_duplicates(key)
        gb = d[d.strategy == b][key + ["side", "net"]].drop_duplicates(key)
        m = ga.merge(gb, on=key, suffixes=("_a", "_b"))
        if m.empty:
            continue
        opp = 100 * (m.side_a != m.side_b).mean()
        c = float(m.net_a.corr(m.net_b)) if len(m) > 2 else float("nan")
        print(f"   {LABEL[a].split()[0]:>10s} x {LABEL[b].split()[0]:<10s} "
              f"{len(m):7d} {opp:10.1f} {c:10.2f}")
    print()

    # ------------------------------------------------------------------ #
    # 4. Diversification arithmetic: does combining them cut risk?
    # ------------------------------------------------------------------ #
    print("4. PORTFOLIO EFFECT (equal dollar weight per book, common sessions only)")
    nov = usd.dropna(how="any")
    if len(nov) > 2:
        print(f"   sessions where all four books traded: {len(nov)}")
        print(f"   {'book':20s} {'sd/day':>9s} {'share of standalone sd':>24s}")
        tot = nov.sum(axis=1)
        for s in STRATS:
            print(f"   {LABEL[s]:20s} {nov[s].std():9,.0f} "
                  f"{nov[s].std() / nov[s].std():24.2f}")
        print(f"   sum of standalone sds: {nov.std().sum():,.0f}")
        print(f"   sd of the equal-weight sum: {tot.std():,.0f}   "
              f"diversification ratio {nov.std().sum() / tot.std():.2f}x")
        print(f"   mean daily sum: {tot.mean():+,.0f}   "
              f"days up {100 * (tot > 0).mean():.0f}%   "
              f"worst {tot.min():+,.0f}   best {tot.max():+,.0f}")
        print(f"   correlation of each book with the sum: "
              + "  ".join(f"{s} {nov[s].corr(tot):+.2f}" for s in STRATS))
    print()

    # ------------------------------------------------------------------ #
    # 5. Where the money actually comes from when the day is red
    # ------------------------------------------------------------------ #
    print("5. RED DAYS: is the loss broad or does one book carry it?")
    tot = usd.sum(axis=1, min_count=1)
    red = usd[tot < 0]
    print(f"   red sessions in the panel: {len(red)}")
    print(f"   {'book':20s} {'days present':>13s} {'also red%':>10s} {'mean $ on red days':>19s}")
    for s in STRATS:
        x = red[s].dropna()
        if x.empty:
            continue
        print(f"   {LABEL[s]:20s} {len(x):13d} {100 * (x < 0).mean():10.0f} "
              f"{x.mean():19,.0f}")
    print()
    print("   Sessions where at least one book was up while another was down:")
    both = usd[(usd < 0).any(axis=1) & (usd > 0).any(axis=1)]
    print(f"   {len(both)} of {int(usd.notna().any(axis=1).sum())} "
          f"({100 * len(both) / max(int(usd.notna().any(axis=1).sum()), 1):.0f}%)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

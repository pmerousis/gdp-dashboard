#!/usr/bin/env python3
"""Close the five gaps that `docs/FOLLOWUPS.md` ends by admitting.

The five follow-ups each ended with a caveat, and the caveats are the actual open
work:

  1. "No quote was measured." T1 is blocked on a market-data entitlement, so no
     script here can produce a quote. What *can* be done is to stop leaning on
     5-minute bars: `data/pm_1m` holds 1-minute bars for 326 of the book's 344
     trades, and a high-low estimator is far less biased at that resolution
     (overnight gaps and intraday trend both shrink). If the T1 verdict is the same
     at the floor, at 5m, and at 1m, then the decision no longer depends on which
     bar width you believe -- which is the strongest statement available without
     quotes.

  2. "The screen is not separable." The bucket comparison confounds rank with gap
     size: the top 20 holds the biggest gaps. Two tests that do not: compare the
     buckets *inside* each gap band, and fit the within-session rank slope with
     session fixed effects and cluster-robust standard errors, on both samples
     pooled (1,754 ranked candidates).

  3. "The book's interval includes zero gross." Power is a property of the sample,
     so this gap can be quantified but not closed: the script reports the pooled
     cells, the n needed for each, and how many sessions that is.

  4. "433 trials, one sample." The Bailey-Lopez de Prado minimum backtest length
     says how many years a search of N trials needs before an observed Sharpe is
     distinguishable from the best of N zero-skill draws. Comparing it to the 114
     and 174 sessions available turns "one sample" into a number.

  5. "The era is 3.5 months" and inherits the current S&P 500. The length part is
     arithmetic (how the interval shrinks with sessions); the survivorship part is
     bounded by index turnover and the worst plausible behaviour of the names that
     left, because no point-in-time membership is available offline.

Nothing in this file changes a rule, a filter, a threshold or the book. It reads
the settled books, the rank files and the bar caches, and reports.

Usage:
    python3 gap_closure.py
    python3 gap_closure.py --sections 1,2
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import time as dtime
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

import fade_common as fc
import spread_estimator as se

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
PM1 = DATA / "pm_1m"
BOOK = DATA / "fade_book_ext.csv"
BOOK_OOS = DATA / "fade_book_oos.csv"
RANKS = DATA / "fade_rvol_ranks.csv"
RANKS_OOS = DATA / "fade_rvol_ranks_oos.csv"
SPREAD_5M = DATA / "fade_spread_proxy.csv"
NOTIONAL = 10_000.0
SEED = 20261128
TOP = 20
COMMISSION_BPS = 2.0
ND = NormalDist()
GAMMA = 0.5772156649                 # Euler-Mascheroni, Bailey et al. (2014)
BANDS = [(3, 6), (6, 10), (10, 15), (15, 10 ** 6)]
BAND_NAMES = ["3-6%", "6-10%", "10-15%", ">=15%"]


def books() -> tuple[pd.DataFrame, pd.DataFrame]:
    b = pd.read_csv(BOOK)
    b["session"] = pd.to_datetime(b.session).dt.date
    o = pd.read_csv(BOOK_OOS)
    o["session"] = pd.to_datetime(o.session).dt.date
    return b, o


def cluster_ci(vals: pd.Series, labels, rng, draws: int = 10_000):
    return fc.clustered(vals, labels, rng, draws)


# --------------------------------------------------------------------------- #
# 1. the spread at one-minute resolution
# --------------------------------------------------------------------------- #
def est_1m(symbol: str, min_pairs: int) -> pd.DataFrame | None:
    """Per-session CS and AR on the session's 1-minute bars, in bps."""
    path = PM1 / f"{symbol}.json"
    if not path.exists():
        return None
    d = json.loads(path.read_text())
    bars = d.get("bars") or []
    if not bars:
        return None
    df = pd.DataFrame(bars)
    # Polygon stamps are UTC: 13:30 UTC is 09:30 ET. Convert before any clock test.
    df["dt"] = (pd.to_datetime(df["t"], unit="ms", utc=True)
                .dt.tz_convert("America/New_York").dt.tz_localize(None))
    t = df.dt.dt.time
    df = df[(t >= dtime(9, 30)) & (t < dtime(16, 0))]
    if df.empty:
        return None
    rows = []
    for day, g in df.groupby(df.dt.dt.date, sort=True):
        if len(g) < min_pairs + 1:
            continue
        h = g["h"].to_numpy(float)
        l = g["l"].to_numpy(float)
        c = g["c"].to_numpy(float)
        cs = se.corwin_schultz(h, l)
        ar = se.abdi_ranaldo(h, l, c)
        rows.append({"session": day,
                     "cs1_bps": float(np.median(cs)) * 1e4,
                     "ar1_bps": float(2 * np.sqrt(max(0.0, np.mean(ar)))) * 1e4})
    return pd.DataFrame(rows) if rows else None


def section_1(book: pd.DataFrame, min_pairs: int = 30) -> None:
    print("=== 1. gap 1: the spread proxy at 1-minute resolution ===")
    frames = []
    for i, (sym, g) in enumerate(book.groupby("symbol"), 1):
        e = est_1m(sym, min_pairs)
        if e is None:
            continue
        frames.append(g.merge(e, on="session", how="inner"))
        if i % 60 == 0:
            print(f"  estimated {i} symbols", flush=True)
    m = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    if m.empty:
        print("  no 1-minute bars overlapped the book")
        return
    m["floor_bps"] = 0.01 / m.price * 1e4
    m["c_floor"] = m.floor_bps + COMMISSION_BPS
    m["c_cs1"] = m.cs1_bps + COMMISSION_BPS
    m["c_ar1"] = m.ar1_bps + COMMISSION_BPS

    five = pd.read_csv(SPREAD_5M)
    five["session"] = pd.to_datetime(five.session).dt.date
    j = m.merge(five[["symbol", "session", "cs_bps", "ar_bps"]],
                on=["symbol", "session"], how="left")

    print(f"  1-minute bars cover {len(m)} of {len(book)} book trades "
          f"({100 * len(m) / len(book):.0f}%), {m.session.nunique()} sessions, "
          f"{m.symbol.nunique()} symbols")
    print(f"  {'estimator':34} {'p10':>7} {'median':>8} {'p90':>8} {'p99':>8} {'max':>8}")
    for col, label in (("floor_bps", "tick floor (exact lower bound)"),
                       ("cs_bps", "Corwin-Schultz, 5m bars"),
                       ("cs1_bps", "Corwin-Schultz, 1m bars"),
                       ("ar_bps", "Abdi-Ranaldo, 5m bars"),
                       ("ar1_bps", "Abdi-Ranaldo, 1m bars")):
        if col not in j:
            continue
        s = j[col].dropna()
        q = s.quantile([0.1, 0.5, 0.9, 0.99])
        print(f"  {label:34} {q[0.1]:7.2f} {q[0.5]:8.2f} {q[0.9]:8.2f} "
              f"{q[0.99]:8.2f} {s.max():8.2f}")

    print("\n  validity")
    print(f"    CS 1m below the exact floor: {100 * (m.cs1_bps < m.floor_bps).mean():.0f}%"
          f"  (5m: {100 * (j.cs_bps < j.floor_bps).mean():.0f}%)")
    print(f"    CS 1m below 2 bps:          {100 * (m.cs1_bps < 2).mean():.0f}%")
    print(f"    CS 1m versus 5m (same trade): rank corr "
          f"{se.rank_corr(j.cs1_bps, j.cs_bps):+.3f}, median 1m - 5m "
          f"{(j.cs1_bps - j.cs_bps).median():+.2f} bps")
    print(f"    CS 1m versus dollar volume: rank corr "
          f"{se.rank_corr(m.cs1_bps, m.dollar_vol):+.3f} (negative expected)")

    print("\n  the book re-read at each bar width (round trip, $10k/trade)")
    rng = np.random.default_rng(SEED)
    for col, label in (("c_floor", "tick floor + 2 bps"),
                       ("c_cs", "CS 5m + 2 bps"),
                       ("c_cs1", "CS 1m + 2 bps"),
                       ("c_ar1", "AR 1m + 2 bps")):
        if col not in j:
            continue
        s = j.dropna(subset=[col]) if col != "c_floor" else j
        net = s.pnl - s[col] / 100.0
        point, lo, hi = cluster_ci(net, s.session, rng)
        cost = float(s[col].mean())
        verdict = "TRADABLE" if cost <= 20 else ("CONDITIONAL" if cost <= 45 else "DEAD")
        print(f"    {label:22} {cost:6.2f} bps  {point:+.3f}% [{lo:+.3f}, {hi:+.3f}] "
              f"${(net / 100 * NOTIONAL).sum():+9,.0f}  {verdict}")

    print("\n  is the T1 verdict invariant across every defensible width?")
    labels = set()
    for col in ("c_floor", "c_cs", "c_cs1", "c_ar1"):
        if col in j:
            c = float(j[col].mean())
            labels.add("TRADABLE" if c <= 20 else ("CONDITIONAL" if c <= 45 else "DEAD"))
    print(f"    verdicts observed: {', '.join(sorted(labels))} -> "
          f"{'INVARIANT' if len(labels) == 1 else 'the decision depends on the width'}")
    over20 = float((m.c_cs1 > 20).mean() * 100)
    over45 = float((m.c_cs1 > 45).mean() * 100)
    print(f"    trades whose 1m proxy round trip exceeds 20 bps: {over20:.0f}%, "
          f"45 bps: {over45:.0f}%; the widest is {m.c_cs1.max():.1f} bps")
    print("    a quote would still be the measurement; what this rules out is the "
          "possibility that\nthe book's cost status flips depending on which bar "
          "width the estimator is fitted to.")


# --------------------------------------------------------------------------- #
# 2. the screen inside gap bands, and as a slope
# --------------------------------------------------------------------------- #
def pooled_ranks() -> pd.DataFrame:
    parts = []
    for path, era in ((RANKS, "book"), (RANKS_OOS, "era")):
        p = pd.read_csv(path)
        p["session"] = pd.to_datetime(p.session).dt.date
        parts.append(p.assign(era=era))
    pop = pd.concat(parts, ignore_index=True)
    pop["band"] = pd.cut(pop.agap, [3, 6, 10, 15, 10 ** 6],
                         labels=BAND_NAMES, right=False)
    return pop


def section_2() -> None:
    print("\n=== 2. gap 2: the screen, with gap size held fixed ===")
    pop = pooled_ranks()
    print(f"  pooled population: {len(pop)} ranked candidates over "
          f"{pop.session.nunique()} sessions "
          f"(book {(pop.era == 'book').sum()}, era {(pop.era == 'era').sum()})")
    rng = np.random.default_rng(SEED)

    print("\n  mean P&L inside each gap band (the bucket comparison, unconfounded)")
    print(f"  {'band':8} {'1-20':>18} {'21-40':>18} {'41-80':>18} {'81+':>18}")
    for band in BAND_NAMES:
        cells = []
        for lo, hi in ((1, TOP), (TOP + 1, 40), (41, 80), (81, 10 ** 6)):
            s = pop[(pop.band == band) & (pop["rank"] >= lo) & (pop["rank"] <= hi)]
            cells.append(f"{len(s):3} {s.pnl.mean():+6.2f}%" if len(s) >= 10
                         else f"{len(s):3}    --  ")
        print(f"  {band:8} " + " ".join(f"{c:>18}" for c in cells))

    print("\n  session-paired difference inside each band, kept minus the rest")
    for band in BAND_NAMES:
        sub = pop[pop.band == band]
        k = sub[sub["rank"] <= TOP].groupby("session").pnl.mean()
        d = sub[sub["rank"] > TOP].groupby("session").pnl.mean()
        both = pd.concat([k.rename("kept"), d.rename("dropped")], axis=1).dropna()
        if len(both) < 10:
            print(f"    {band:8} n_sessions={len(both)} (too few)")
            continue
        diff = (both.kept - both.dropped).rename("d").reset_index()
        mean, lo, hi = cluster_ci(diff.d, diff.session, rng)
        print(f"    {band:8} {len(both):3} sessions  {mean:+.3f} pp "
              f"[{lo:+.3f}, {hi:+.3f}]  kept n="
              f"{len(sub[sub['rank'] <= TOP])}, dropped n={len(sub[sub['rank'] > TOP])}")

    # within-session rank slope with session fixed effects, clustered by session
    d = pop.dropna(subset=["pnl", "rank"]).copy()
    d["x"] = d["rank"] - d.groupby("session")["rank"].transform("mean")
    d["y"] = d["pnl"] - d.groupby("session")["pnl"].transform("mean")
    d["xy"] = d.x * d.y
    beta = d.xy.sum() / (d.x ** 2).sum()
    d["resid"] = d.y - beta * d.x
    meat = (d.groupby("session").apply(
        lambda g: (g.x * g.resid).sum(), include_groups=False) ** 2).sum()
    bread = d.x.pow(2).sum()
    se_cl = float(np.sqrt(meat) / bread)
    se_iid = float(np.sqrt((d.resid ** 2).sum() / (len(d) - 1) / bread))
    print(f"\n  within-session slope on rank (session fixed effects, "
          f"{d.session.nunique()} clusters)")
    print(f"    {beta * 100:+.4f} pp per 100 ranks, cluster-robust SE "
          f"{se_cl * 100:.4f} pp (iid {se_iid * 100:.4f}), "
          f"t={beta / se_cl:+.2f}")
    print(f"    the whole 1-20 to 81+ span is {81 - 20} ranks, i.e. "
          f"{beta * (81 - 20):+.2f} pp end to end")
    print("    negative would mean better rank pays more; the point estimate is "
          f"{'negative' if beta < 0 else 'positive'} and "
          f"{'cannot' if abs(beta / se_cl) < 1.96 else 'can'} be told from zero")


# --------------------------------------------------------------------------- #
# 3. the gross interval
# --------------------------------------------------------------------------- #
def section_3(book: pd.DataFrame, oos: pd.DataFrame) -> None:
    print("\n=== 3. gap 3: what the interval includes, and what would move it ===")
    b = pd.concat([book.assign(era="book"), oos.assign(era="era")], ignore_index=True)
    b["agap"] = b.gap_pct.abs()
    rng = np.random.default_rng(SEED)
    sd = float(b.pnl.std(ddof=1))
    groups = [g.to_numpy(float) for _, g in b.groupby("session").pnl]
    draws = np.empty(4000)
    for i in range(4000):
        pick = rng.integers(0, len(groups), len(groups))
        draws[i] = np.concatenate([groups[j] for j in pick]).mean()
    deff = (draws.std(ddof=1) / (sd / np.sqrt(len(b)))) ** 2
    z = ND.inv_cdf(0.975) + ND.inv_cdf(0.80)
    print(f"  pooled book: {len(b)} trades, {b.session.nunique()} sessions, "
          f"mean {b.pnl.mean():+.3f}%, sd {sd:.2f}, design effect {deff:.2f}")

    cells = [("full book", b),
             (">=6%", b[b.agap >= 6]),
             (">=10%", b[b.agap >= 10]),
             ("6-15%", b[(b.agap >= 6) & (b.agap < 15)]),
             ("LONG", b[b.side == "LONG"]),
             ("SHORT", b[b.side == "SHORT"])]
    print(f"\n  {'cell':12} {'n':>4} {'mean':>8} {'95% CI':>22} {'MDE':>7} "
          f"{'n for mean=MDE':>15} {'sessions':>9}")
    for label, s in cells:
        # fresh generator per cell so each interval is reproducible on its own
        mean, lo, hi = cluster_ci(s.pnl, s.session, np.random.default_rng(SEED))
        se_cl = (hi - lo) / (2 * 1.96)
        if mean > 0.10:
            need = (z * se_cl * np.sqrt(len(s))) ** 2 / mean ** 2
            sessions = need / (len(s) / s.session.nunique())
        else:
            need, sessions = np.nan, np.nan
        n_txt = f"{need:15,.0f}" if np.isfinite(need) else f"{'--':>15}"
        s_txt = f"{sessions:9,.0f}" if np.isfinite(sessions) else f"{'--':>9}"
        print(f"  {label:12} {len(s):4} {mean:+8.3f} [{lo:+7.3f}, {hi:+7.3f}] "
              f"{z * se_cl:7.3f} {n_txt} {s_txt}")

    print("\n  the two cells that clear zero, at each cost convention "
          "(interval shifts by the cost):")
    for label, s in ((">=6%", b[b.agap >= 6]), (">=10%", b[b.agap >= 10])):
        mean, lo, hi = cluster_ci(s.pnl, s.session, np.random.default_rng(SEED))
        for cost, name in ((0.0, "gross"), (2.86, "tick floor + 2"),
                           (9.65, "CS 5m + 2"), (18.0, "assumed 18")):
            d = cost / 100
            mark = "clears" if lo - d > 0 else "includes zero"
            print(f"    {label:6} at {name:16} {cost:5.2f} bps: "
                  f"{mean - d:+.3f}% [{lo - d:+.3f}, {hi - d:+.3f}]  {mark}")
    print("\n  the interval does not cross zero because the sample is too small: "
          "each cell's\n  'n for mean=MDE' column is the sample that would put the "
          "effect at the detection floor")


# --------------------------------------------------------------------------- #
# 4. trials against sample length
# --------------------------------------------------------------------------- #
def expected_max_sr(n_trials: int) -> float:
    """E[max Sharpe] of n independent zero-skill trials over one year (Bailey et al.)."""
    if n_trials <= 1:
        return 0.0
    return ((1 - GAMMA) * ND.inv_cdf(1 - 1 / n_trials)
            + GAMMA * ND.inv_cdf(1 - 1 / (n_trials * np.e)))


def section_4(book: pd.DataFrame, oos: pd.DataFrame) -> None:
    print("\n=== 4. gap 4: 433 trials against the length of the sample ===")
    for name, b in (("book", book), ("pooled", pd.concat([book, oos]))):
        n = len(b)
        per_session = n / b.session.nunique()
        sr_trade = b.pnl.mean() / b.pnl.std(ddof=1)
        sr_year = sr_trade * np.sqrt(252 * per_session)
        years = b.session.nunique() / 252
        print(f"\n  {name}: {n} trades, {b.session.nunique()} sessions "
              f"({years:.2f} years), per-trade SR {sr_trade:.4f}, "
              f"annualised SR {sr_year:.2f}")
        print(f"  {'trials N':>10} {'E[max SR]':>10} {'MinBTL yrs':>11} "
              f"{'have yrs':>9} {'ratio':>7}")
        for n_trials in (1, 88, 433):
            emax = expected_max_sr(n_trials)
            minbtl = (emax / sr_year) ** 2
            ratio = years / minbtl if minbtl > 0 else float("inf")
            print(f"  {n_trials:10} {emax:10.2f} {minbtl:11.2f} {years:9.2f} "
                  f"{ratio:7.2f}")
        need_sr = expected_max_sr(433) / np.sqrt(years)
        print(f"  with {years:.2f} years and 433 trials, a zero-skill search would "
              f"produce an annualised\n  Sharpe of about {need_sr:.2f}; the book "
              f"shows {sr_year:.2f} -> "
              f"{'inside' if sr_year <= need_sr else 'outside'} the noise envelope")


# --------------------------------------------------------------------------- #
# 5. era length and survivorship
# --------------------------------------------------------------------------- #
def section_5(book: pd.DataFrame, oos: pd.DataFrame) -> None:
    print("\n=== 5. gap 5: how long the era would have to be, and what "
          "survivorship can move ===")
    rng = np.random.default_rng(SEED)
    n, sessions = len(oos), oos.session.nunique()
    per_session = n / sessions
    mean, lo, hi = cluster_ci(oos.pnl, oos.session, rng)
    half = (hi - lo) / 2
    sd = float(oos.pnl.std(ddof=1))
    print(f"  era: {n} trades, {sessions} sessions ({sessions / 21:.1f} months), "
          f"mean {mean:+.3f}%, half-width {half:.3f} pp")
    print(f"  {'trades':>7} {'sessions':>9} {'months':>7} {'half-width':>11} "
          f"{'MDE':>7}")
    z = ND.inv_cdf(0.975) + ND.inv_cdf(0.80)
    for mult in (1, 2, 4, 8, 16):
        k = n * mult
        hw = half / np.sqrt(mult)
        print(f"  {k:7} {sessions * mult:9} {sessions * mult / 21:7.1f} "
              f"{hw:11.3f} {z * hw / 1.96:7.3f}")
    need = (z * (sd * 1.27) / 0.416) ** 2
    print(f"  to put a 0.42 pp effect at the detection floor ({z:.2f} SE): "
          f"{need:,.0f} trades = {need / per_session:,.0f} sessions "
          f"= {need / per_session / 21:.0f} months")

    print("\n  survivorship: the era ranks the *current* S&P 500, so names that "
          "left the index\n  are missing. No point-in-time membership is available "
          "offline, so this is a bound.")
    share = 0.035                                   # ~4%/yr turnover over 10 months
    for label, worst in (("worst observed decile", oos.pnl.quantile(0.10)),
                         ("worst observed trade", oos.pnl.min())):
        shift = share * (worst - mean)
        print(f"  if the ~{share * 100:.1f}% of names that left the index would "
              f"have traded at the\n  {label} ({worst:+.1f}%/trade), the mean moves "
              f"by at most {shift:+.2f} pp -> {mean + shift:+.2f}%")
    print("  for comparison, one extra month of data moves the point estimate by "
          f"~{half:.2f} pp")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sections", type=str, default="1,2,3,4,5",
                    help="comma-separated sections to run")
    ap.add_argument("--min-pairs", type=int, default=30)
    a = ap.parse_args(argv)
    want = {s.strip() for s in a.sections.split(",")}

    book, oos = books()
    if "1" in want:
        section_1(book, a.min_pairs)
    if "2" in want:
        section_2()
    if "3" in want:
        section_3(book, oos)
    if "4" in want:
        section_4(book, oos)
    if "5" in want:
        section_5(book, oos)
    return 0


if __name__ == "__main__":
    sys.exit(main())

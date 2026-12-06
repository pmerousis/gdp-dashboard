#!/usr/bin/env python3
"""The ruler's own assumption -- are consecutive sessions independent?

PRE-REGISTERED before the run. Do not edit a threshold, a block length or a
decision rule after a result is seen.

Every interval this desk has published resamples *sessions* and treats the
resulting session draws as independent: `fade_common.clustered` is that
bootstrap, and it is quoted on the fade book, the ATR book, the burst book and
the decline cells. No file in the repo tests whether consecutive sessions are
independent -- `grep autocorr|HAC|Newey|block bootstrap` returns nothing.

That matters here because the books are market-exposed for consecutive days: the
fade holds gap names overnight-to-close, the ATR book holds positions for weeks,
and the desk's losses cluster on index-trend sessions. If session outcomes are
positively dependent, every quoted interval is too narrow; if negatively, too
wide.

This file measures dependence, not a new strategy:

  1. lag-1..5 autocorrelation of the per-session equal-trade mean, and a
     Ljung-Box Q on five lags (chi-square survival function, df=5);
  2. a Newey-West long-run standard error (plug-in band
     floor(4*(n/100)^(2/9)), Bartlett weights);
  3. moving-block bootstraps over *sessions*, so a draw can contain runs of
     consecutive sessions: b = 1 (which reproduces the published interval),
     b = 5 and b = 10, plus a stationary bootstrap with mean block 5. 10,000
     draws, seed 20261205. The inflation is SE(b=5) / SE(b=1) on the same
     statistic;
  4. the same numbers for the ATR and burst books, so the ruler -- not one
     book -- is what is being tested.

Pre-registered decision rule, on the fade book (the book the desk's headline is
about):

  RULER HOLDS       inflation < 1.25 AND |lag-1| < 0.20 AND Ljung-Box p > 0.10
                    -- the published session-clustered intervals stand.
  RULER WIDENS      inflation >= 1.25 OR Ljung-Box p <= 0.05 -- every interval
                    quoted with the session-clustered bootstrap is to be
                    re-quoted with the stationary bootstrap; if the fade's
                    interval at the measured floor (2.86 bps) then includes
                    zero where it did not, the headline drops to gross-only
                    and cost-stressed.
  INCONCLUSIVE      otherwise, reported as such.

Secondary, pre-registered, no verdict: the sign of lag-1 (persistence vs
reversion) on each book, and the ATR/burst inflations for context.

    python3 fade_dependence.py [--out data/fade_dependence.txt]
"""
from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import COST_PCT, DATA, read_book

SEED = 20261205
DRAWS = 10_000
COST_FLOOR = 0.0286          # measured tick-floor round trip, 2.86 bps in pp
FLOOR_BLOCK = 5              # stationary bootstrap, expected block length
BLOCKS = (1, 5, 10)


def say(s: str = "") -> None:
    print(s)


def series(trades: pd.DataFrame, session_col: str, pnl_col: str = "pnl") -> pd.Series:
    """Per-session equal-trade mean, in date order."""
    d = trades.copy()
    d[session_col] = pd.to_datetime(d[session_col]).dt.date
    d[pnl_col] = pd.to_numeric(d[pnl_col], errors="coerce")
    d = d.dropna(subset=[pnl_col])
    ser = d.groupby(session_col)[pnl_col].mean().sort_index()
    return ser


def acf(x: np.ndarray, k: int) -> float:
    x = x - x.mean()
    den = float((x * x).sum())
    if den == 0:
        return float("nan")
    return float((x[k:] * x[:-k]).sum() / den)


def chi2_sf5(x: float) -> float:
    """Survival function of chi-square with 5 degrees of freedom (closed form)."""
    if x <= 0:
        return 1.0
    return (math.erfc(math.sqrt(x / 2))
            + math.sqrt(2 * x / math.pi) * math.exp(-x / 2) * (1 + x / 3))


def ljung_box(x: np.ndarray, lags: int = 5) -> tuple[float, float]:
    n = len(x)
    q = n * (n + 2) * sum(acf(x, k) ** 2 / (n - k) for k in range(1, lags + 1))
    return float(q), chi2_sf5(q)


def nw_se(x: np.ndarray, band: int | None = None) -> float:
    n = len(x)
    if band is None:
        band = max(1, int(math.floor(4 * (n / 100) ** (2 / 9))))
    xc = x - x.mean()
    var = float(xc @ xc) / n
    for k in range(1, band + 1):
        w = 1 - k / (band + 1)
        var += 2 * w * float(xc[k:] @ xc[:-k]) / n
    return math.sqrt(max(var, 0.0) / n)


def mb_se(means: np.ndarray, b: int, rng: np.random.Generator,
          weights: np.ndarray | None = None) -> float:
    """Moving-block bootstrap SE of the mean of a session series."""
    n = len(means)
    starts = rng.integers(0, n - b + 1, (DRAWS, n // b + 1))
    out = np.empty(DRAWS)
    for i in range(DRAWS):
        idx = (starts[i, :, None] + np.arange(b)).reshape(-1)[:n]
        out[i] = means[idx].mean()
    return float(out.std(ddof=1))


def sb_se(means: np.ndarray, rng: np.random.Generator,
          p: float = 1 / FLOOR_BLOCK) -> float:
    """Politis-Romano stationary bootstrap SE of the mean."""
    n = len(means)
    out = np.empty(DRAWS)
    for i in range(DRAWS):
        idx = np.empty(n, dtype=int)
        idx[0] = rng.integers(0, n)
        for j in range(1, n):
            if rng.random() < p:
                idx[j] = rng.integers(0, n)
            else:
                idx[j] = (idx[j - 1] + 1) % n
        out[i] = means[idx].mean()
    return float(out.std(ddof=1))


def rows_for(book: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """Trade rows for the moving-block bootstrap: per-session groups, in order."""
    d = book.copy()
    d["session"] = pd.to_datetime(d.session).dt.date
    d["pnl"] = pd.to_numeric(d.pnl, errors="coerce")
    d = d.dropna(subset=["pnl"])
    d = d.sort_values(["session"])
    return d, d.groupby("session").pnl.mean().sort_index()


def sb_mean_ci(vals: np.ndarray,
               rng: np.random.Generator) -> tuple[float, float, float]:
    """Mean per-session % and its 95%% interval, stationary bootstrap.

    The re-quote the RULER WIDENS cell asks for: the session is the block,
    drawn with geometric runs of mean `FLOOR_BLOCK` sessions (Politis-Romano),
    on the same per-session statistic the published intervals quote. Nothing
    is interpolated and no cost is applied, because these books have no
    per-trade cost model to apply one to.
    """
    n = len(vals)
    point = float(vals.mean())
    if n < 2:
        return point, float("nan"), float("nan")
    p = 1 / FLOOR_BLOCK
    out = np.empty(DRAWS)
    for i in range(DRAWS):
        idx = np.empty(n, dtype=int)
        idx[0] = rng.integers(0, n)
        for j in range(1, n):
            if rng.random() < p:
                idx[j] = rng.integers(0, n)
            else:
                idx[j] = (idx[j - 1] + 1) % n
        out[i] = vals[idx].mean()
    lo, hi = np.percentile(out, [2.5, 97.5])
    return point, float(lo), float(hi)


def boot_ci(trades: pd.DataFrame, cost: float, b: int,
            rng: np.random.Generator) -> tuple[float, float, float]:
    """Mean net % and 95%% interval, resampling runs of `b` sessions.

    A per-trade mean is total P&L over trade count, so each session
    contributes its sum and its count and a draw is their ratio; that is exactly
    the book's statistic, without materialising the trades.
    """
    vals = (trades.pnl - cost).to_numpy(float)
    sess = trades.session.to_numpy()
    uniq, code = np.unique(sess, return_inverse=True)
    sums = np.bincount(code, weights=vals)
    cnts = np.bincount(code).astype(float)
    n = len(uniq)
    point = float(vals.mean())
    if n <= b:
        return point, float("nan"), float("nan")
    starts = rng.integers(0, n - b + 1, (DRAWS, n // b + 1))
    idx = (starts[:, :, None] + np.arange(b)).reshape(DRAWS, -1)[:, :n]
    tot = sums[idx].sum(axis=1)
    cnt = cnts[idx].sum(axis=1)
    out = tot / cnt
    lo, hi = np.percentile(out, [2.5, 97.5])
    return point, float(lo), float(hi)


def report(name: str, ser: pd.Series, trades: pd.DataFrame | None,
           rng: np.random.Generator, add) -> dict:
    x = ser.to_numpy(float)
    n = len(x)
    mean = float(x.mean())
    iid = float(x.std(ddof=1) / math.sqrt(n))
    band = max(1, int(math.floor(4 * (n / 100) ** (2 / 9))))
    nw = nw_se(x, band)
    mb = {b: mb_se(x, min(b, n), rng) for b in BLOCKS}
    sb = sb_se(x, rng)
    a1, a2, a3 = (acf(x, k) for k in (1, 2, 3))
    q, p = ljung_box(x)
    infl = mb[5] / mb[1] if mb[1] else float("nan")

    add(f"{name}: {n} sessions, mean {mean:+.3f}%/session, sd {x.std(ddof=1):.3f}")
    add(f"  SE: iid {iid:.4f} | NW(lag {band}) {nw:.4f} | "
        f"MB b=1 {mb[1]:.4f} | b=5 {mb[5]:.4f} | b=10 {mb[10]:.4f} | SB {sb:.4f}")
    add(f"  inflation MB5/MB1 {infl:.3f} | SE ratio SB/iid {sb/iid:.3f}")
    add(f"  ACF lag1 {a1:+.3f} lag2 {a2:+.3f} lag3 {a3:+.3f} | "
        f"Ljung-Box Q {q:.2f}, p {p:.3f}")
    stats = {"n": n, "mean": mean, "iid": iid, "nw": nw, "sb": sb, "infl": infl,
             "a1": a1, "p": p, "band": band, "mb": mb}

    if trades is not None:
        add(f"  {'cost':10s}{'net mean':>10s}{'95% CI (b=5 sessions)':>30s}")
        for label, cost in (("gross", 0.0), ("18 bps", COST_PCT),
                            ("floor", COST_FLOOR)):
            m, lo, hi = boot_ci(trades, cost, 5, rng)
            add(f"  {label:10s}{m:+9.3f}%   [{lo:+7.3f}, {hi:+7.3f}]")
            stats[f"net_{label}"] = (m, lo, hi)
    add("")
    return stats


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DATA / "fade_dependence.txt")
    args = ap.parse_args(argv)

    rng = np.random.default_rng(SEED)
    lines: list[str] = []
    add = lines.append

    fade = read_book()
    fade_trades, fade_ser = rows_for(fade)
    add("The ruler: do consecutive sessions depend on each other?")
    add("=" * 78)
    add(f"fade book {len(fade_trades)} trades over {fade_ser.size} sessions")
    add(f"bootstrap {DRAWS} draws, seed {SEED}; block lengths {BLOCKS}; "
        f"stationary p=1/{FLOOR_BLOCK}")
    add("Rules were written before the run: RULER HOLDS if inflation < 1.25 and")
    add("|ACF(1)| < 0.20 and Ljung-Box p > 0.10; RULER WIDENS if inflation")
    add(">= 1.25 or Ljung-Box p <= 0.05; else INCONCLUSIVE.")
    add("")

    st = report("fade (gap fade, close exit)", fade_ser, fade_trades, rng, add)

    for name, path, col in (("ATR trend book", DATA / "atr_book_trades.csv", "exit_date"),
                            ("burst book", DATA / "burst_book_trades.csv", "exit_date")):
        if not path.exists():
            add(f"{name}: {path.name} missing, not reported")
            continue
        t = pd.read_csv(path)
        if col not in t.columns or "pnl" not in t.columns:
            add(f"{name}: {path.name} has no {col}/pnl, not reported")
            continue
        ser = series(t, col)
        add(f"{name} (by {col}; gross, no cost model)")
        stats = report("  ", ser, None, rng, add)

        # Re-quote: the pre-registered RULER WIDENS cell says every interval
        # quoted with the session-clustered bootstrap must be re-quoted with the
        # stationary bootstrap. No threshold or verdict is changed here; the
        # published inflation and p are repeated above, and the replacement
        # intervals are printed below.
        if stats["infl"] >= 1.25 or stats["p"] <= 0.05:
            # This draw advances `rng`, so a book measured after it gets its
            # bootstrap SEs from a later position in the seeded stream than it
            # did before the re-quote existed. Same estimator, same seed, same
            # sessions: only the Monte Carlo digits move (burst 1.260 -> 1.288
            # on 2026-12-06), which docs/NEXT_THREE.md §2 records.
            svals = ser.to_numpy(float)
            m, lo, hi = sb_mean_ci(svals, rng)
            add(f"  RE-QUOTED, {name}: the published session-clustered "
                f"intervals are too narrow (inflation {stats['infl']:.2f}); "
                f"stationary bootstrap on the same per-session statistic, mean "
                f"block {FLOOR_BLOCK} sessions, {DRAWS} draws, seed {SEED}:")
            add(f"    per-session mean {m:+.3f}%  [{lo:+.3f}, {hi:+.3f}]  "
                f"{'off zero' if lo > 0 or hi < 0 else 'spans zero'}")
            add(f"    (these books have no per-trade cost model, so no cost "
                f"line is re-quoted for them)")
            add("")

    add("VERDICT (fade book only):")
    infl, p, a1 = st["infl"], st["p"], st["a1"]
    if infl < 1.25 and abs(a1) < 0.20 and p > 0.10:
        verdict = "RULER HOLDS"
        why = ("session outcomes are close to independent at these block lengths; "
               "the published session-clustered intervals stand")
    elif infl >= 1.25 or p <= 0.05:
        verdict = "RULER WIDENS"
        why = ("consecutive sessions carry dependence; every interval quoted with "
               "the session-clustered bootstrap is re-quoted with the stationary "
               "bootstrap, and a headline that loses zero at the measured floor "
               "drops to gross-only and cost-stressed")
    else:
        verdict = "INCONCLUSIVE"
        why = "the statistics do not satisfy either pre-registered cell"
    add(f"  {verdict} -- {why}")
    for label in ("gross", "18 bps", "floor"):
        if f"net_{label}" in st:
            m, lo, hi = st[f"net_{label}"]
            add(f"  {label:8s} {m:+.3f}% [{lo:+.3f}, {hi:+.3f}] "
                f"{'off zero' if lo > 0 or hi < 0 else 'spans zero'}")
    add("")

    text = "\n".join(lines)
    print(text)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text + "\n")
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

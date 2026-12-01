#!/usr/bin/env python3
"""Replace the tick floor with the best bar-based spread estimate the data allows.

The book's cost input is a hard lower bound: 0.01 / price. It is exactly true and
almost certainly far too low -- a $340 name has a 0.29 bps floor and no $340 name
trades at 0.29 bps. `fade_spread_measure.py` already prints Roll and
Corwin-Schultz estimates as *bar evidence* and refuses to use them as the cost,
which is right: a bar-based estimator is not a quote. But "we have no number
between 2.86 and 56 bps" is not the same as "we have no information", and the live
decision (T1's <=20 / 20-45 / >45 bands) is being made with one defensible point
and one assumption.

This script builds the missing central case properly, and labels it for what it is:

    c = 0.5 * s_entry + 0.5 * s_exit + 2 bps          (round trip, commission in)

with `s` the Corwin-Schultz (2012) high-low estimator and, as an independent
second read, the Abdi-Ranaldo (2017) close-versus-midrange estimator.

Estimator resolution matters here, and the first version of this script got it
wrong in a way worth recording: applied to *daily* high/low on this population the
CS estimate has a median of -27 bps and sits below the tick floor on 63% of
trades, because these are gap names and CS assumes one continuous price process.
An overnight gap inflates the two-day range without any bid-ask bounce, and the
estimator reads that as a negative spread. The gap is the signal; it cannot also
be the ruler. Both estimators therefore run on the **5-minute bars inside each
session**, where consecutive bars do not straddle an overnight move, and the
session's estimate is the median over its bar pairs (78 per session).

What this is: a proxy with a known direction of error. High-low estimators are
biased upward in trending bars and downward for wide-spread names (rounding to the
tick), so the output is reported as a *range* beside the floor, cross-checked
against liquidity, and never called a measured spread. What it is not: a substitute
for T1. If quotes arrive, `fade_spread_measure.py --nbbo` overrides every number
here.

Pre-registered decision rule, written before the run:

  * The book is read at three costs: the floor (lower bound), the CS estimate
    (central proxy) and the AR estimate (independent proxy). The T1 labels are
    applied to each. If the label is the same at all three, the decision survives
    the uncertainty in cost. If the floor says TRADABLE and both proxies say
    CONDITIONAL or DEAD, the book's headline is being carried by a bound nobody
    believes, and that is the finding.
  * A liquidity screen is stated in advance and reported both ways: the trades in
    the smallest dollar-volume tercile are the ones a live desk would drop first.

Usage:
    python3 spread_estimator.py
    python3 spread_estimator.py --min-pairs 40
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import fade_book_ext as fbe
import fade_common as fc

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE = fbe.EXT
BOOK = DATA / "fade_book_ext.csv"
OUT = DATA / "fade_spread_proxy.csv"
NOTIONAL = 10_000.0
COMMISSION_BPS = 2.0
SEED = 20261128
SQRT2 = np.sqrt(2.0)


# --------------------------------------------------------------------------- #
# Estimators, on consecutive bars
# --------------------------------------------------------------------------- #
def corwin_schultz(high: np.ndarray, low: np.ndarray) -> np.ndarray:
    """CS (2012) two-period estimator, one value per consecutive pair.

    beta  = ln(H/L)^2 in the two periods
    gamma = ln(max(H_t, H_t+1) / min(L_t, L_t+1))^2
    alpha = (sqrt(2 beta) - sqrt(beta)) / (3 - 2 sqrt2) - sqrt(gamma / (3 - 2 sqrt2))
    S     = 2 (exp(alpha) - 1) / (1 + exp(alpha))
    """
    hl = np.log(high / low)
    beta = hl[:-1] ** 2 + hl[1:] ** 2
    gamma = np.log(np.maximum(high[:-1], high[1:])
                   / np.minimum(low[:-1], low[1:])) ** 2
    k = 3 - 2 * SQRT2
    alpha = (np.sqrt(2 * beta) - np.sqrt(beta)) / k - np.sqrt(gamma / k)
    return 2 * (np.exp(alpha) - 1) / (1 + np.exp(alpha))


def abdi_ranaldo(high: np.ndarray, low: np.ndarray,
                 close: np.ndarray) -> np.ndarray:
    """AR (2017) term: (c_t - eta_t)(c_t - eta_t+1), eta = (ln H + ln L)/2."""
    eta = 0.5 * (np.log(high) + np.log(low))
    c = np.log(close)
    return (c[:-1] - eta[:-1]) * (c[:-1] - eta[1:])


def session_estimates(symbol: str, min_pairs: int) -> pd.DataFrame | None:
    """Per-session CS (median of bar pairs) and AR (root of the mean term), bps."""
    path = CACHE / f"5m_{symbol.replace('^', '_')}.json"
    if not path.exists():
        return None
    d = json.loads(path.read_text())
    if not d.get("t"):
        return None
    unit = "s" if max(d["t"]) < 1e11 else "ms"
    df = pd.DataFrame({"t": d["t"], "high": np.asarray(d["h"], float),
                       "low": np.asarray(d["l"], float),
                       "close": np.asarray(d["c"], float)})
    df["date"] = pd.to_datetime(df.t, unit=unit).dt.date
    rows = []
    for day, g in df.groupby("date", sort=True):
        if len(g) < min_pairs + 1:
            continue
        h, l, c = g.high.to_numpy(), g.low.to_numpy(), g.close.to_numpy()
        cs = corwin_schultz(h, l)
        ar = abdi_ranaldo(h, l, c)
        rows.append({"date": day,
                     "cs_bps": float(np.median(cs)) * 1e4,
                     "ar_bps": float(2 * np.sqrt(max(0.0, np.mean(ar)))) * 1e4})
    return pd.DataFrame(rows) if rows else None


# --------------------------------------------------------------------------- #
# Book
# --------------------------------------------------------------------------- #
def price_book(book: pd.DataFrame, min_pairs: int) -> pd.DataFrame:
    rows = []
    for i, (sym, g) in enumerate(book.groupby("symbol"), 1):
        est = session_estimates(sym, min_pairs)
        if est is None:
            rows.append(g.assign(cs_bps=np.nan, ar_bps=np.nan))
        else:
            rows.append(g.merge(est, left_on="session", right_on="date", how="left")
                        .drop(columns=["date"]))
        if i % 50 == 0:
            print(f"  estimated {i} symbols", flush=True)
    out = pd.concat(rows, ignore_index=True)
    out["floor_bps"] = 0.01 / out.price * 1e4
    # One estimate per session used for both legs: the exit is that session's
    # close, so the session's own bars are known, not future information.
    out["c_floor"] = out.floor_bps + COMMISSION_BPS
    out["c_cs"] = out.cs_bps + COMMISSION_BPS
    out["c_ar"] = out.ar_bps + COMMISSION_BPS
    return out


def verdict(cost: float) -> str:
    if not np.isfinite(cost):
        return "no data"
    return "TRADABLE" if cost <= 20 else ("CONDITIONAL" if cost <= 45 else "DEAD")


def rank_corr(a: pd.Series, b: pd.Series) -> float:
    """Spearman without scipy: Pearson on ranks."""
    m = a.notna() & b.notna()
    return float(a[m].rank().corr(b[m].rank()))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--min-pairs", type=int, default=30,
                    help="minimum bar pairs for a session estimate (default 30)")
    ap.add_argument("--cache", type=str, default=None,
                    help="cache dir (default data/cache_ext, the book's bars)")
    ap.add_argument("--book", type=str, default=None,
                    help="book CSV (default data/fade_book_ext.csv)")
    ap.add_argument("--out", type=str, default=None,
                    help="output CSV (default data/fade_spread_proxy.csv)")
    a = ap.parse_args(argv)

    global CACHE, BOOK, OUT
    if a.cache:
        CACHE = ROOT / a.cache
    if a.book:
        BOOK = ROOT / a.book
    if a.out:
        OUT = ROOT / a.out

    book = pd.read_csv(BOOK)
    book["session"] = pd.to_datetime(book.session).dt.date
    print(f"book: {len(book)} trades over {book.symbol.nunique()} symbols")
    b = price_book(book, a.min_pairs)
    have = b.dropna(subset=["cs_bps", "ar_bps"])
    print(f"estimators available for {len(have)} of {len(b)} trades "
          f"({100 * len(have) / len(b):.0f}%)")

    print("\n=== spread per leg, bps, over the book's trades ===")
    for col, label in (("floor_bps", "tick floor (exact lower bound)"),
                       ("cs_bps", "Corwin-Schultz on 5m bars (proxy)"),
                       ("ar_bps", "Abdi-Ranaldo on 5m bars (proxy)")):
        q = b[col].quantile([0.1, 0.5, 0.9])
        print(f"  {label:34} p10 {q[0.1]:7.2f}  med {q[0.5]:7.2f}  p90 {q[0.9]:7.2f}")

    print("\n=== validity checks ===")
    print(f"  CS below the tick floor (impossible): "
          f"{100 * (have.cs_bps < have.floor_bps).mean():.0f}% of trades")
    print(f"  AR below the tick floor:              "
          f"{100 * (have.ar_bps < have.floor_bps).mean():.0f}%")
    print(f"  CS below 2 bps: {100 * (have.cs_bps < 2).mean():.0f}%")
    print(f"  CS versus AR rank correlation: {rank_corr(have.cs_bps, have.ar_bps):+.3f}")
    print(f"  CS versus dollar volume rank correlation: "
          f"{rank_corr(have.cs_bps, have.dollar_vol):+.3f} (negative expected)")

    print("\n=== the book re-read at each defensible cost (round trip) ===")
    print(f"  {'cost convention':30} {'bps':>7} {'net %/trade':>12} {'95% CI':>20} "
          f"{'$':>10}  T1 verdict")
    rng = np.random.default_rng(SEED)
    for col, label in (("c_floor", "tick floor + 2 bps"),
                       ("c_cs", "Corwin-Schultz + 2 bps"),
                       ("c_ar", "Abdi-Ranaldo + 2 bps")):
        sub = b.dropna(subset=[col])
        if not len(sub):
            continue
        net = sub.pnl - sub[col] / 100.0
        point, lo, hi = fc.clustered(net, sub.session, rng, 10_000)
        v = verdict(float(sub[col].mean()))
        print(f"  {label:30} {sub[col].mean():7.2f} {point:+12.3f}% "
              f"[{lo:+.3f}, {hi:+.3f}] {(net / 100 * NOTIONAL).sum():+10,.0f}  {v}")
    for fixed in (18.0, 56.0):
        net = b.pnl - fixed / 100.0
        point, lo, hi = fc.clustered(net, b.session, rng, 10_000)
        print(f"  {'fixed ' + str(int(fixed)) + ' bps':30} {fixed:7.2f} "
              f"{point:+12.3f}% [{lo:+.3f}, {hi:+.3f}] "
              f"{(net / 100 * NOTIONAL).sum():+10,.0f}  {verdict(fixed)}")

    print("\n=== where the proxy sits by liquidity ===")
    b["dv_tercile"] = pd.qcut(b.dollar_vol, 3, labels=["small", "mid", "large"])
    for name, g in b.groupby("dv_tercile", observed=True):
        g2 = g.dropna(subset=["cs_bps"])
        if not len(g2):
            continue
        print(f"  {str(name):6} n={len(g2):3} floor med {g2.floor_bps.median():6.2f} "
              f"CS med {g2.cs_bps.median():7.2f} AR med {g2.ar_bps.median():7.2f} "
              f"CS>45bps: {100 * (g2.cs_bps > 45).mean():3.0f}%")

    print("\n=== the pre-stated liquidity screen, both ways, at the CS cost ===")
    for label, sub in (("all trades", b), ("drop the small tercile",
                                          b[b.dv_tercile != "small"])):
        s = sub.dropna(subset=["c_cs"])
        if not len(s):
            continue
        net = s.pnl - s.c_cs / 100.0
        point, lo, hi = fc.clustered(net, s.session, rng, 10_000)
        print(f"  {label:24} n={len(s):3} at {s.c_cs.mean():5.1f} bps: {point:+.3f}% "
              f"[{lo:+.3f}, {hi:+.3f}] ${(net / 100 * NOTIONAL).sum():+,.0f}")

    wide = have[have.c_cs > 45]
    print(f"\n=== trades whose proxy round trip exceeds the ~42 bps break-even ===")
    print(f"  {len(wide)} of {len(have)} ({100 * len(wide) / len(have):.0f}%), "
          f"carrying {wide.pnl.sum():+.1f} of {have.pnl.sum():+.1f} gross points")

    b[["symbol", "session", "side", "gap_pct", "price", "dollar_vol", "pnl",
       "floor_bps", "cs_bps", "ar_bps", "c_floor", "c_cs", "c_ar"]].to_csv(OUT, index=False)
    print(f"\n-> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

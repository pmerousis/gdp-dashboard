#!/usr/bin/env python3
"""How much round-trip cost does each trade survive, and where does the book die?

The book quotes three cost numbers -- a tick-floor lower bound (2.86 bps), an
unmeasured 18 bps assumption, and a paper median of 56 bps -- and one decision
number, the ~45 bps break-even. All four are book-level averages. A desk that is
about to trade 20 names a session needs the per-trade version, because a name that
survives 60 bps and a name that dies at 10 are different instructions on the same
morning, and the average hides exactly that.

This script computes, for every trade in `data/fade_book_ext.csv`, the round-trip
cost at which it breaks even (`c* = gross P&L in bps`), then reports:

  1. the book's cost-survival curve -- mean net, session-clustered 95% interval,
     share of trades still positive and dollars, from 0 to 80 bps;
  2. the exact crossing points: the cost that zeroes the mean, and the cost that
     pushes the interval's lower bound to zero;
  3. per-trade `c*` quartiles, and the share of trades that survive 20 / 45 / 56 bps;
  4. the same curve for the pre-registered cells (>=6% region, >=10%, 6-15%, each
     side) so a cell's survival can be compared with the book's;
  5. what a liquidity-first subset would keep -- the trades are split by 14-day
     dollar volume, stated as a liquidity screen in advance, never by P&L.

Nothing here changes a study or re-fits a rule: the P&L, the trade set and the
sessions are read from the settled book, and cost is subtracted from the gross
return, which is what the round-trip convention (`0.5 s_entry + 0.5 s_exit +
commission`) does to a trade that is already net of nothing.

Read the output as a map of where the cost question has to be answered, not as a
measurement: no cost curve here can tell you a spread. `fade_spread_measure.py`
`--nbbo` is still the only measurement, and it needs quotes.

Usage:
    python3 cost_survival.py
    python3 cost_survival.py --costs 0,5,10,20,45,56,80
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import fade_common as fc

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
BOOK = DATA / "fade_book_ext.csv"
CURVE_OUT = DATA / "fade_cost_curve.csv"
TRADE_OUT = DATA / "fade_cost_survival.csv"
NOTIONAL = 10_000.0
SEED = 20261128
DEFAULT_COSTS = [0, 2, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 56, 60, 70, 80]


def load() -> pd.DataFrame:
    b = pd.read_csv(BOOK)
    b["session"] = pd.to_datetime(b.session).dt.date
    b["gross_bps"] = b.pnl * 100          # per-trade break-even cost
    b["agap"] = b.gap_pct.abs()
    return b


def curve(b: pd.DataFrame, costs: list[float], draws: int = 4000) -> pd.DataFrame:
    """Mean net, clustered interval, survival share and dollars at each cost."""
    rng = np.random.default_rng(SEED)
    groups = [g.to_numpy(float) for _, g in b.groupby("session").pnl]
    sessions = b.groupby("session").size()
    rows = []
    for c in costs:
        net = b.pnl - c / 100
        point, lo, hi = fc.clustered(net, b.session, rng, draws)
        rows.append({
            "cost_bps": c,
            "mean_net_pct": point,
            "lo95": lo, "hi95": hi,
            "share_positive": float((b.gross_bps > c).mean() * 100),
            "dollar_per_trade": point / 100 * NOTIONAL,
            "total_dollars": float((net / 100 * NOTIONAL).sum()),
            "sessions_positive": int((net.groupby(b.session).mean() > 0).sum()),
            "sessions": len(sessions),
        })
    return pd.DataFrame(rows)


def crossings(b: pd.DataFrame, draws: int = 10_000) -> tuple[float, float]:
    """(cost that zeroes the mean, cost that zeroes the interval's lower bound)."""
    mean_bps = float(b.pnl.mean() * 100)
    rng = np.random.default_rng(SEED)
    groups = [g.to_numpy(float) for _, g in b.groupby("session").pnl]
    out = np.empty(draws)
    for i in range(draws):
        pick = rng.integers(0, len(groups), len(groups))
        out[i] = np.concatenate([groups[j] for j in pick]).mean()
    lower = float(np.percentile(out, 2.5) * 100)
    return mean_bps, lower


def cell(b: pd.DataFrame, label: str, mask=None) -> str:
    sub = b if mask is None else b[mask]
    if len(sub) < 5:
        return f"  {label:22} n={len(sub)}  (too thin)"
    mean, lower = crossings(sub)
    p_ = sub.pnl.mean()
    return (f"  {label:22} n={len(sub):4} sess={sub.session.nunique():3} "
            f"gross {p_:+.3f}%  mean-zero at {mean:5.1f} bps  "
            f"interval-zero at {lower:5.1f} bps  "
            f"survives 20bps: {(sub.gross_bps > 20).mean() * 100:4.0f}%  "
            f"45bps: {(sub.gross_bps > 45).mean() * 100:4.0f}%")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--costs", type=str, default=None,
                    help="comma-separated bps grid (default 0..80)")
    ap.add_argument("--book", type=str, default=None,
                    help="book CSV (default data/fade_book_ext.csv)")
    ap.add_argument("--tag", type=str, default="",
                    help="suffix for the two output files, e.g. oos")
    a = ap.parse_args(argv)
    costs = ([float(x) for x in a.costs.split(",")] if a.costs else DEFAULT_COSTS)

    global BOOK, CURVE_OUT, TRADE_OUT
    if a.book:
        BOOK = ROOT / a.book
    if a.tag:
        CURVE_OUT = DATA / f"fade_cost_curve_{a.tag}.csv"
        TRADE_OUT = DATA / f"fade_cost_survival_{a.tag}.csv"

    b = load()
    print(f"book: {len(b)} trades, {b.session.nunique()} sessions, "
          f"{b.symbol.nunique()} symbols; gross {b.pnl.mean():+.3f}%/trade")
    q = b.gross_bps.quantile([0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0])
    print("\n=== per-trade break-even cost (c* = gross P&L in bps) ===")
    print("  " + "  ".join(f"p{int(k * 100) if k else 0}={v:+.0f}" for k, v in q.items())
          + f"  mean={b.gross_bps.mean():+.1f}")
    for cut in (20, 45, 56):
        print(f"  trades that survive {cut:2} bps: {int((b.gross_bps > cut).sum()):3} "
              f"of {len(b)} ({(b.gross_bps > cut).mean() * 100:.0f}%), "
              f"carrying {b.loc[b.gross_bps > cut, 'pnl'].sum() / b.pnl.sum() * 100:.0f}% "
              f"of the gross points")

    print("\n=== the book's cost-survival curve ===")
    print(f"  {'cost':>5} {'mean net':>9} {'95% CI':>18} {'trades+':>8} "
          f"{'$/trade':>9} {'total $':>10} {'sessions+':>10}")
    tab = curve(b, costs)
    for r in tab.itertuples():
        print(f"  {r.cost_bps:5.0f} {r.mean_net_pct:+9.3f}% "
              f"[{r.lo95:+.3f}, {r.hi95:+.3f}] {r.share_positive:7.1f}% "
              f"{r.dollar_per_trade:+9,.0f} {r.total_dollars:+10,.0f} "
              f"{r.sessions_positive:5}/{r.sessions}")

    mean_zero, lower_zero = crossings(b)
    print(f"\n  the mean net P&L reaches zero at {mean_zero:.1f} bps round trip")
    print(f"  the clustered 95% interval's lower bound reaches zero at "
          f"{lower_zero:.1f} bps")
    print(f"  (REVISION.md T1: <=20 bps TRADABLE, 20-45 CONDITIONAL, >45 DEAD)")

    print("\n=== the same crossing, by pre-registered cell ===")
    print(cell(b, "full book"))
    print(cell(b, ">=6%", b.agap >= 6))
    print(cell(b, ">=10%", b.agap >= 10))
    print(cell(b, "6-15%", (b.agap >= 6) & (b.agap < 15)))
    print(cell(b, ">=15%", b.agap >= 15))
    print(cell(b, "LONG", b.side == "LONG"))
    print(cell(b, "SHORT", b.side == "SHORT"))

    dv = b.dollar_vol.rank(pct=True)
    print("\n=== a liquidity-first split (stated before the numbers, not a result) ===")
    print(cell(b, "dollar volume top 1/3", dv >= 2 / 3))
    print(cell(b, "dollar volume mid 1/3", (dv >= 1 / 3) & (dv < 2 / 3)))
    print(cell(b, "dollar volume bottom 1/3", dv < 1 / 3))
    print("  the bottom third is where the widest quoted spreads live; a liquidity "
          "screen keeps the names, not the P&L, and must be judged on cost alone")

    print("\n=== the trade-level file ===")
    keep = b[["symbol", "session", "side", "gap_pct", "rvol", "dollar_vol",
              "price", "pnl", "gross_bps"]].copy()
    for cut in (20, 45, 56):
        keep[f"survives_{cut}"] = keep.gross_bps > cut
    keep.sort_values("gross_bps", ascending=False).to_csv(TRADE_OUT, index=False)
    tab.to_csv(CURVE_OUT, index=False)
    print(f"  -> {TRADE_OUT.relative_to(ROOT)} ({len(keep)} rows)")
    print(f"  -> {CURVE_OUT.relative_to(ROOT)} ({len(tab)} cost points)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

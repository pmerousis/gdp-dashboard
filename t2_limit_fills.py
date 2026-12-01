#!/usr/bin/env python3
"""T2 said the next measurement is the limit-fill rate. This is it.

T2's verdict was CONDITIONAL: a real 5-minute VWAP fill costs +10.6 bps against the
recorded 09:35 close, so entries must be *limit* orders at or better than that close.
That branch has a price, and this script measures it.

The ask is simple: if the desk posts a limit at the price the book assumes it got,
how often does it fill, how long does it wait, and does the fill select the wrong
trades? A passive limit fills when price comes back to the entry — which is exactly
the population where the fade is going against you — so the filled subset can look
worse than the unfilled one even when the fill rate is high.

No new data and no new rule: the bars are `data/pm_5m`, the trades and the exit are
the settled book's, and the only quantity invented here is the limit price, which T2
already fixed ("at or better than the 09:35 close").

Pre-registered reading, written before the run:

  * If the per-signal expectancy of the passive policy (filled trades at the limit,
    zero for unfilled signals) is at least as good as the book's, the CONDITIONAL
    branch is implementable and the runbook change is enough.
  * If it is materially worse, passive entry destroys the edge it was meant to save,
    and T2's CONDITIONAL branch has no executable form at this sample size.

Usage:
    python3 t2_limit_fills.py
    python3 t2_limit_fills.py --session-only
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

import fade_common as fc

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
PM5 = DATA / "pm_5m"
OUT = DATA / "fade_limit_fills.csv"
SEED = 20261123

_BARS: dict[str, pd.DataFrame | None] = {}


def bars(symbol: str) -> pd.DataFrame | None:
    if symbol in _BARS:
        return _BARS[symbol]
    path = PM5 / f"{symbol}.json"
    df = None
    if path.exists():
        d = json.loads(path.read_text())
        rows = d.get("bars") or []
        if rows:
            df = pd.DataFrame(rows).rename(
                columns={"o": "open", "h": "high", "l": "low", "c": "close"})
            df["ts"] = (pd.to_datetime(df["t"], unit="ms", utc=True)
                        .dt.tz_convert("America/New_York").dt.tz_localize(None))
            df["session"] = df.ts.dt.date
            df["hm"] = df.ts.dt.time
            df = df.sort_values("ts").reset_index(drop=True)
    _BARS[symbol] = df
    return df


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--session-only", action="store_true",
                    help="only accept fills before the close")
    a = ap.parse_args(argv)

    book = pd.read_csv(DATA / "fade_book_ext.csv")
    book["session"] = pd.to_datetime(book.session).dt.date
    rows = []
    for t in book.itertuples():
        df = bars(t.symbol)
        if df is None:
            continue
        s = df[df.session == t.session]
        after = s[s.hm > dtime(9, 35)].sort_values("ts")
        if after.empty:
            continue
        price = float(t.price)
        sign = 1.0 if t.side == "LONG" else -1.0
        fill = np.nan
        minute = np.nan
        if t.side == "LONG":
            hit = after[after.low <= price]
            if len(hit):
                first = hit.iloc[0]
                fill = float(min(price, first["open"]))
                minute = float(hit.index[0] - after.index[0]) * 5 + 5
        else:
            hit = after[after.high >= price]
            if len(hit):
                first = hit.iloc[0]
                fill = float(max(price, first["open"]))
                minute = float(hit.index[0] - after.index[0]) * 5 + 5
        close = price * (1 + float(t.pnl) / 100 * sign)   # the book's exit price
        pnl_book = float(t.pnl)
        pnl_fill = sign * (close / fill - 1) * 100 if np.isfinite(fill) else np.nan
        rows.append({"symbol": t.symbol, "session": t.session, "side": t.side,
                     "gap": abs(float(t.gap_pct)), "price": price, "fill": fill,
                     "minute_to_fill": minute, "pnl_book": pnl_book,
                     "pnl_limit": pnl_fill, "filled": bool(np.isfinite(fill))})
    d = pd.DataFrame(rows)
    d.to_csv(OUT, index=False)
    rng = np.random.default_rng(SEED)

    print(f"book: {len(d)} trades, {d.session.nunique()} sessions")
    print(f"\n=== the limit at the recorded entry price ===")
    print(f"  fill rate: {d.filled.mean() * 100:.1f}% "
          f"({int(d.filled.sum())} of {len(d)})")
    ft = d.loc[d.filled, "minute_to_fill"]
    print(f"  time to fill when it fills: median {ft.median():.0f} min, "
          f"p25 {ft.quantile(.25):.0f}, p75 {ft.quantile(.75):.0f}; "
          f"{100 * (ft <= 30).mean():.0f}% inside 30 minutes")

    print(f"\n=== does the fill pick the right trades? ===")
    for label, sub in (("filled", d[d.filled]), ("not filled", d[~d.filled])):
        m, lo, hi = fc.clustered(sub.pnl_book, sub.session, rng, 10_000)
        print(f"  {label:11} n={len(sub):3} book P&L {m:+.3f}% "
              f"[{lo:+.3f}, {hi:+.3f}]  win {100 * (sub.pnl_book > 0).mean():.0f}%")
    diff = d.groupby("session").apply(
        lambda g: g.loc[g.filled, "pnl_book"].mean() - g.loc[~g.filled, "pnl_book"].mean()
        if g.filled.any() and (~g.filled).any() else np.nan,
        include_groups=False).dropna().rename("d").reset_index()
    if len(diff) > 5:
        m, lo, hi = fc.clustered(diff.d, diff.session, rng, 10_000)
        print(f"  filled minus not filled, paired by session: {m:+.3f} pp "
              f"[{lo:+.3f}, {hi:+.3f}] over {len(diff)} sessions")

    print(f"\n=== the passive policy, per signal (unfilled = 0) ===")
    per_signal = d.pnl_limit.fillna(0.0)
    m, lo, hi = fc.clustered(per_signal, d.session, rng, 10_000)
    mb, lb, hb = fc.clustered(d.pnl_book, d.session, rng, 10_000)
    print(f"  passive limit:  {m:+.3f}% [{lo:+.3f}, {hi:+.3f}] per signal")
    print(f"  book (market):  {mb:+.3f}% [{lb:+.3f}, {hb:+.3f}] per trade")
    print(f"  difference:     {m - mb:+.3f} pp")

    print(f"\n=== by gap band (the widest gaps pay the most drag) ===")
    d["band"] = pd.cut(d.gap, [3, 6, 10, 15, 100],
                       labels=["3-6%", "6-10%", "10-15%", ">=15%"])
    for band, g in d.groupby("band", observed=True):
        if len(g) < 10:
            continue
        ml, ll, hl = fc.clustered(g.pnl_limit.fillna(0.0), g.session, rng, 10_000)
        print(f"  {str(band):6} n={len(g):3} fill {100 * g.filled.mean():4.0f}%  "
              f"passive {ml:+.3f}% [{ll:+.3f}, {hl:+.3f}]  "
              f"book {g.pnl_book.mean():+.3f}%")

    print("\n=== verdict against the stated reading ===")
    if m >= mb:
        print("  passive entry is at least as good as the market fill: T2's CONDITIONAL")
        print("  branch is implementable, and the runbook change is sufficient.")
    else:
        print(f"  passive entry gives up {mb - m:.3f} pp per signal against the market")
        print("  fill. At this sample the CONDITIONAL branch has no executable form:")
        print("  the limit fills the trades that keep going against it.")
    print(f"\n-> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

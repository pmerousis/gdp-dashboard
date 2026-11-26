#!/usr/bin/env python3
"""November ORB bias on the Polygon cache: the ORB engine's own code, redirected.

`data/orb_entry_study.csv` ends on 2026-11-02 because it was built from the
21-session Yahoo cache. The rest of the desk moved to the wider Polygon pull in
`data/cache_ext`, and `fade_book_ext.redirect()` already teaches
`filter_research`/`gap_band_scan` to read it. This script does the same
redirection and then calls `orb_entry_study`'s ranking (`symbol_panel` top-20 by
RVOL) and settlement (`simulate`) unchanged, keeping the November sessions.

Nothing published is touched: the ORB book stays as it is and this writes
`data/orb_nov_ext.csv`. Because the cache and therefore the top-20 ranking
differ from the Yahoo vintage, the two are not comparable trade by trade; the
overlap session (2 November) is printed side by side so the vintage effect is
visible instead of hidden.

    python3 orb_nov_ext.py
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

import fade_book_ext                       # imports filter_research
fade_book_ext.redirect()                   # filter_research.CACHE -> data/cache_ext

import orb_entry_study as oe               # ranking + settlement, unchanged
from filter_research import INDEX_SYMBOLS, symbol_panel
from top_volume import load_universe

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "orb_nov_ext.csv"
BOOK = ROOT / "data" / "orb_entry_study.csv"
MONTH = (date(2026, 11, 1), date(2026, 11, 30))
TOP = 20
COST_PCT = 0.18
NOTIONAL = 10_000.0


def main() -> int:
    symbols = [e["symbol"] for e in load_universe(None)] + sorted(INDEX_SYMBOLS)
    panels = {}
    for sym in symbols:
        p = symbol_panel(sym)
        if p is not None and not p.empty:
            panels[sym] = p
    stocks = {k: v for k, v in panels.items() if k not in INDEX_SYMBOLS}
    everything = pd.concat(stocks.values(), ignore_index=True)
    everything["session"] = pd.to_datetime(everything["session"]).dt.date

    # Same ranking as the engine: top 20 by RVOL per session, across the record,
    # then cut to the month so the ranking itself is unaffected by the cut.
    picks = (everything.sort_values("rvol", ascending=False)
             .groupby("session").head(TOP).reset_index(drop=True))
    picks = picks[picks.session.map(lambda d: MONTH[0] <= d <= MONTH[1])]

    rows = []
    for rec in picks.itertuples():
        bars = oe.session_bars(rec.symbol, rec.session)
        if not bars:
            continue
        sim = oe.simulate(bars, rec.exit)
        v = sim["bias"]
        rows.append({"symbol": rec.symbol, "session": rec.session,
                     "rvol": rec.rvol, "bar_pct": rec.bar_pct, "exit": rec.exit,
                     "bias_side": v[0] if v else None,
                     "bias_pnl": v[2] if v else None})
    df = pd.DataFrame(rows).sort_values(["session", "symbol"]).reset_index(drop=True)

    d = df.dropna(subset=["bias_pnl"]).copy()
    d["net_pct"] = d.bias_pnl - COST_PCT
    d["net_usd"] = d.net_pct / 100 * NOTIONAL
    print(f"cache: {len(panels)} symbols, {picks.session.nunique()} November sessions, "
          f"{len(picks)} top-20 picks, {len(d)} filled bias stops")

    per = d.groupby("session").agg(picks=("symbol", "size"),
                                  net_usd=("net_usd", "sum"),
                                  avg_pct=("net_pct", "mean")).round(2)
    print(per.to_string())
    print(f"\nNovember ORB bias (Polygon cache): {len(d)} trades, "
          f"{d.net_pct.mean():+.2f}% net/trade, ${d.net_usd.sum():+,.0f}, "
          f"win {100 * (d.net_pct > 0).mean():.1f}%")

    # Vintage check on the one session both books cover.
    day = date(2026, 11, 2)
    old = pd.read_csv(BOOK)
    old["session"] = pd.to_datetime(old.session).dt.date
    old = old[old.session == day].dropna(subset=["bias_pnl"])
    new = d[d.session == day]
    print(f"\nvintage overlap {day}: old book {len(old)} trades "
          f"{old.bias_pnl.mean():+.2f}% gross  |  Polygon {len(new)} trades "
          f"{new.bias_pnl.mean():+.2f}% gross  (different ranking, not a discrepancy)")

    checks = int((df.bias_side.notna() == False).sum())
    print(f"picks with no bias fill (no touch / no colour): {checks}")
    df.to_csv(OUT, index=False)
    print(f"-> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

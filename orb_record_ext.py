#!/usr/bin/env python3
"""The whole ORB record on the Polygon cache, so one book has one feed.

`data/orb_entry_study.csv` is the published ORB book and stops on 2026-11-02
because it was built on the 21-session Yahoo cache. `orb_nov_ext.py` already
runs the same ranking and settlement on `data/cache_ext` for November only.
This script runs exactly that code over every session the cache holds, so the
fade, top-20 and burst records are no longer the only ones on the wide cache.

The rule is unchanged and comes from the engine's own code: top 20 by RVOL per
session, buy stop at the opening bar's high for a green opening bar and sell
stop at its low for a red one, first touch fills, no touch means no trade,
exit at the official close. `simulate()` and `symbol_panel()` are called as
they are; only the cache redirection and the date cut are new.

Nothing is overwritten: the Yahoo book stays as it is, and this writes
`data/orb_record_ext.csv` with the same columns, so `daily_panel.py` and
`november_review.py` can read one file for both the record and the month.
The two feeds are not comparable trade by trade because the cache — and
therefore the top-20 ranking — differs; the printout shows the overlap
sessions side by side instead of hiding the vintage effect.

    python3 orb_record_ext.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

import fade_book_ext                       # imports filter_research
fade_book_ext.redirect()                   # filter_research.CACHE -> data/cache_ext

import orb_entry_study as oe               # ranking + settlement, unchanged
from filter_research import INDEX_SYMBOLS, bars_5m, load, symbol_panel
from top_volume import load_universe

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data" / "orb_record_ext.csv"
YAHOO = ROOT / "data" / "orb_entry_study.csv"
NOV = ROOT / "data" / "orb_nov_ext.csv"
TOP = 20
COST_PCT = 0.18
NOTIONAL = 10_000.0

_BARS: dict[str, pd.DataFrame | None] = {}


def session_bars(symbol: str, session) -> list[dict] | None:
    """`orb_entry_study.session_bars` with the payload read once per symbol."""
    if symbol not in _BARS:
        payload = load(symbol, "5m")
        _BARS[symbol] = bars_5m(payload) if payload else None
    df = _BARS[symbol]
    if df is None:
        return None
    day = df[df["date"] == session].sort_values("ts")
    if day.empty:
        return None
    return day.to_dict("records")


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

    # Same ranking as the engine: top 20 by RVOL per session, no date cut.
    picks = (everything.sort_values("rvol", ascending=False)
             .groupby("session").head(TOP).reset_index(drop=True))

    rows = []
    for rec in picks.itertuples():
        bars = session_bars(rec.symbol, rec.session)
        if not bars:
            continue
        v = oe.simulate(bars, rec.exit)["bias"]
        rows.append({"symbol": rec.symbol, "session": rec.session,
                     "rvol": rec.rvol, "bar_pct": rec.bar_pct, "exit": rec.exit,
                     "bias_side": v[0] if v else None,
                     "bias_pnl": v[2] if v else None})
    df = pd.DataFrame(rows).sort_values(["session", "symbol"]).reset_index(drop=True)
    df.to_csv(OUT, index=False)

    d = df.dropna(subset=["bias_pnl"]).copy()
    d["net_pct"] = d.bias_pnl - COST_PCT
    d["net_usd"] = d.net_pct / 100 * NOTIONAL
    print(f"cache: {len(panels)} symbols, {picks.session.nunique()} sessions "
          f"({picks.session.min()} .. {picks.session.max()}), {len(picks)} top-20 picks, "
          f"{len(d)} filled bias stops")
    print(f"record: {len(d)} trades, {d.net_pct.mean():+.2f}% net/trade, "
          f"${d.net_usd.sum():+,.0f}, win {100 * (d.net_pct > 0).mean():.1f}%")

    nov = d[d.session.map(lambda x: x.year == 2026 and x.month == 11)]
    print(f"November slice: {len(nov)} trades, {nov.net_pct.mean():+.2f}% net/trade, "
          f"${nov.net_usd.sum():+,.0f}")

    # The November rows must be the ones already published by orb_nov_ext.py:
    # that script ranks over the whole record and only then cuts to the month,
    # so the picks are the same and the slice has to match row for row.
    if NOV.exists():
        n = pd.read_csv(NOV)
        n["session"] = pd.to_datetime(n.session).dt.date
        n = n.dropna(subset=["bias_pnl"])
        mine = nov[["session", "symbol", "bias_side", "bias_pnl"]]
        theirs = n[["session", "symbol", "bias_side", "bias_pnl"]]
        pair = mine.merge(theirs, on=["session", "symbol"], how="outer",
                          suffixes=("_rec", "_nov"), indicator=True)
        matched = int((pair._merge == "both").sum())
        side_diff = int(((pair.bias_side_rec != pair.bias_side_nov)
                         & (pair._merge == "both")).sum())
        pnl_diff = float((pair.bias_pnl_rec - pair.bias_pnl_nov).abs().max())
        same = (matched == len(mine) == len(theirs) == len(pair)
                and side_diff == 0 and pnl_diff < 1e-9)
        print(f"November matches data/orb_nov_ext.csv row for row: {same} "
              f"({len(mine)} vs {len(theirs)} rows, {matched} matched, "
              f"{side_diff} side differences, max pnl difference {pnl_diff:.1e})")

    # Vintage effect: sessions the Yahoo book also covers.
    if YAHOO.exists():
        y = pd.read_csv(YAHOO)
        y["session"] = pd.to_datetime(y.session).dt.date
        y = y.dropna(subset=["bias_pnl"])
        both = sorted(set(y.session) & set(d.session))
        if both:
            print(f"\nvintage overlap on {len(both)} sessions "
                  f"({both[0]} .. {both[-1]}): Yahoo {len(y[y.session.isin(both)])} trades "
                  f"{y[y.session.isin(both)].bias_pnl.mean():+.2f}% gross  |  "
                  f"Polygon {len(d[d.session.isin(both)])} trades "
                  f"{d[d.session.isin(both)].bias_pnl.mean():+.2f}% gross "
                  f"(different ranking, not a discrepancy)")

    print(f"picks with no bias fill (no touch / no colour): "
          f"{int(df.bias_side.isna().sum())}")
    print(f"-> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

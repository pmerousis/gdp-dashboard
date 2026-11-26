"""Rebuild the gap-band fade book on a longer Polygon window.

`data/entry_cost_trades.csv` is limited to 21 sessions because the 5-minute
cache behind it came from Yahoo, which refuses intraday bars older than about
30 days. `pm_history.py` pulls the same bars from Polygon over a much wider
window; this script turns that pull into the exact inputs the existing pipeline
reads, then re-runs it unchanged:

    data/cache_ext/5m_{SYM}.json   Polygon 09:30-15:55 bars
    data/cache_ext/1d_{SYM}.json   Yahoo daily history up to the window start,
                                   plus Polygon daily bars inside the window

Daily volume for the window comes from the Polygon bars themselves (their
sum), not from Yahoo's daily file. `filter_research.symbol_panel` divides the
09:30 bar's volume by a 14-day mean of daily volume to get RVOL, and Polygon
aggregates exclude sale-condition prints, so mixing the two feeds would scale
RVOL per symbol by ~0.5-0.75 and change which names make the top 20.

The original cache is never modified: `filter_research.CACHE` and
`gap_band_scan.CACHE` are redirected to `data/cache_ext` for the run. No
scanner, settler or filter code is edited.

Usage:
    python3 fade_book_ext.py --build          # write data/cache_ext
    python3 fade_book_ext.py                  # full book -> data/fade_book_ext.csv
    python3 fade_book_ext.py --window 2026-10-05:2026-11-02 --out data/fade_book_check.csv
    python3 fade_book_ext.py --selftest
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

import filter_research
import gap_band_scan
from filter_research import CACHE as YAHOO_CACHE
from top_volume import load_universe

NY = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parent
PM5 = ROOT / "data" / "pm_5m"
EXT = ROOT / "data" / "cache_ext"
MIN_GAP = 3.0
FADE_COL = "pnl_close_pct"     # hold to the close, no stop (the baseline fade)


# --------------------------------------------------------------------------- #
# cache_ext: Polygon bars in the format the pipeline already reads
# --------------------------------------------------------------------------- #
def read_pm(symbol: str) -> dict | None:
    path = PM5 / f"{symbol.replace('^', '_')}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text())


def daily_rows(bars: list[dict]) -> list[dict]:
    """One daily bar per session, aggregated from the RTH 5-minute bars.

    The timestamp is the 09:30 bar's, matching Yahoo's daily convention so
    `bars_1d` maps it to the right session date.
    """
    by_day: dict[date, list[dict]] = {}
    for b in bars:
        day = datetime.fromtimestamp(b["t"] / 1000, NY).date()
        by_day.setdefault(day, []).append(b)
    rows = []
    for day in sorted(by_day):
        day_bars = sorted(by_day[day], key=lambda r: r["t"])
        rows.append({
            # Polygon timestamps are milliseconds; the cache format the
            # pipeline reads (and Yahoo's) is seconds.
            "t": day_bars[0]["t"] // 1000,
            "o": day_bars[0]["o"],
            "h": max(b["h"] for b in day_bars),
            "l": min(b["l"] for b in day_bars),
            "c": day_bars[-1]["c"],
            "v": sum(b["v"] for b in day_bars),
        })
    return rows


def flat(bars: list[dict], keys: tuple[str, ...]) -> dict:
    out = {k: [b[k] for b in bars] for k in keys}
    out["t"] = [t // 1000 for t in out["t"]]     # ms -> s for the readers
    return out


def build_cache_ext(refresh: bool = False) -> tuple[int, int]:
    """Write 5m (Polygon) and 1d (Yahoo history + Polygon window) caches."""
    EXT.mkdir(parents=True, exist_ok=True)
    symbols = [p.stem.split("_", 1)[1] for p in sorted(YAHOO_CACHE.glob("1d_*.json"))]
    written = copied = 0
    for name in symbols:
        symbol = name.replace("_", "^", 1) if name.startswith("_") else name
        pm = read_pm(symbol)
        target_5m = EXT / f"5m_{name}.json"
        target_1d = EXT / f"1d_{name}.json"
        if pm is None or not pm["bars"]:
            # No Polygon bars (an index ticker): keep the Yahoo cache as it is.
            if not target_1d.exists():
                target_1d.write_text((YAHOO_CACHE / f"1d_{name}.json").read_text())
                copied += 1
            continue
        if target_5m.exists() and target_1d.exists() and not refresh:
            continue

        bars = pm["bars"]
        target_5m.write_text(json.dumps(flat(bars, ("t", "o", "h", "l", "c", "v"))))

        new_days = daily_rows(bars)
        start = datetime.fromtimestamp(pm["from"] / 1000, NY).date()
        old = json.loads((YAHOO_CACHE / f"1d_{name}.json").read_text())
        if "v" not in old:                      # defensive: no volume, no rvol
            old["v"] = [0] * len(old["t"])
        keep = [i for i, t in enumerate(old["t"])
                if datetime.fromtimestamp(t, NY).date() < start]
        merged = {
            "t": [old["t"][i] for i in keep] + [r["t"] for r in new_days],
            "o": [old["o"][i] for i in keep] + [r["o"] for r in new_days],
            "h": [old["h"][i] for i in keep] + [r["h"] for r in new_days],
            "l": [old["l"][i] for i in keep] + [r["l"] for r in new_days],
            "c": [old["c"][i] for i in keep] + [r["c"] for r in new_days],
            "v": [old["v"][i] for i in keep] + [r["v"] for r in new_days],
        }
        target_1d.write_text(json.dumps(merged))
        written += 1
    print(f"cache_ext: {written} symbols written, {copied} index files copied "
          f"({len(symbols)} daily caches seen)")
    return written, copied


def redirect() -> None:
    """Point the pipeline's cache readers at cache_ext for this process."""
    filter_research.CACHE = EXT
    gap_band_scan.CACHE = EXT


# --------------------------------------------------------------------------- #
# Book
# --------------------------------------------------------------------------- #
def build_candidates() -> pd.DataFrame:
    from entry_cost import build_candidates as _candidates
    redirect()
    return _candidates()


def population(cands: pd.DataFrame) -> pd.DataFrame:
    """The fade: |gap| >= 3%, opposite to the opening bar's direction."""
    opp = cands[((cands.gap_pct > 0) & (cands.side == "SHORT")) |
                ((cands.gap_pct < 0) & (cands.side == "LONG"))]
    return opp[opp.gap_pct.abs() >= MIN_GAP].copy()


def settle_book(trades: pd.DataFrame) -> pd.DataFrame:
    """Baseline fade P&L: 09:35 entry, hold to the close, no stop."""
    from index_kill_check import run
    redirect()
    out = run(trades, None, False)
    return out


def build(window: str | None = None, out: str | None = None) -> int:
    redirect()
    cands = build_candidates()
    if window:
        lo, hi = (date.fromisoformat(d) for d in window.split(":"))
        cands = cands[cands.session.map(lambda d: lo <= d <= hi)]
    trades = population(cands)
    if trades.empty:
        print("no fade trades in the requested window")
        return 2
    book = settle_book(trades)
    merged = book.merge(
        trades[["symbol", "session", "gap_pct", "rvol", "open_range_pct",
                "bar_pct", "price", "dollar_vol"]],
        on=["symbol", "session"], how="left")
    merged = merged.sort_values(["session", "symbol"]).reset_index(drop=True)
    path = Path(out or "data/fade_book_ext.csv")
    path.parent.mkdir(parents=True, exist_ok=True)
    merged.to_csv(path, index=False)

    sessions = merged.session.nunique()
    print(f"\ncandidates {len(cands)} -> fade trades {len(trades)} "
          f"over {sessions} sessions, {merged.symbol.nunique()} symbols")
    print(f"baseline P&L: {merged.pnl.mean():+.3f}%/trade "
          f"(total {merged.pnl.sum():+.1f}%), win {100 * (merged.pnl > 0).mean():.1f}%")
    print(f"by side: " + ", ".join(
        f"{s} n={len(g)} {g.pnl.mean():+.2f}%" for s, g in merged.groupby("side")))
    print(f"-> {path}")
    return 0


# --------------------------------------------------------------------------- #
# Self-test
# --------------------------------------------------------------------------- #
def selftest() -> int:
    d = date(2026, 10, 5)
    def bar(hm: dtime, o: float, h: float, l: float, c: float, v: float) -> dict:
        return {"t": int(datetime.combine(d, hm, NY).timestamp() * 1000),
                "o": o, "h": h, "l": l, "c": c, "v": v}

    bars = [bar(dtime(9, 30), 10, 11, 9, 10.5, 100),
            bar(dtime(9, 35), 10.5, 12, 10, 11.5, 200),
            bar(dtime(15, 55), 11.5, 11.8, 11, 11.6, 300)]
    rows = daily_rows(bars)
    assert len(rows) == 1, rows
    r = rows[0]
    assert (r["o"], r["h"], r["l"], r["c"], r["v"]) == (10, 12, 9, 11.6, 600), r
    assert datetime.fromtimestamp(r["t"], NY).time() == dtime(9, 30)

    f = flat(bars, ("t", "o", "h", "l", "c", "v"))
    assert set(f) == {"t", "o", "h", "l", "c", "v"} and len(f["t"]) == 3

    cands = pd.DataFrame({
        "symbol": list("ABCD"), "session": [d] * 4,
        "side": ["SHORT", "LONG", "SHORT", "LONG"],
        "gap_pct": [4.0, -4.0, -4.0, 4.0]})
    pop = population(cands)
    assert list(pop.symbol) == ["A", "B"], list(pop.symbol)

    have = [p.stem for p in PM5.glob("*.json")] if PM5.exists() else []
    if not have:
        print("selftest: logic ok (no pm_5m cache yet)")
        return 0
    stem = have[0]
    # File stems replace '^' with '_' (so ^VIX is stored as _VIX.json).
    sym = "^" + stem[1:] if stem.startswith("_") else stem
    pm = read_pm(sym)
    days = {datetime.fromtimestamp(b["t"] / 1000, NY).date() for b in pm["bars"]}
    assert len(days) > 60, len(days)
    grouped = daily_rows(pm["bars"])
    assert len(grouped) == len(days)
    assert all(r["h"] >= max(r["o"], r["c"]) and r["l"] <= min(r["o"], r["c"])
               for r in grouped)
    print(f"selftest: ok — {sym} {len(days)} sessions aggregated, "
          f"population filter and flat cache format verified")
    return 0


# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--build", action="store_true",
                    help="write data/cache_ext from data/pm_5m")
    ap.add_argument("--refresh", action="store_true",
                    help="rebuild cache_ext files that already exist")
    ap.add_argument("--window", type=str, default=None,
                    help="restrict sessions, YYYY-MM-DD:YYYY-MM-DD")
    ap.add_argument("--out", type=str, default=None, help="output CSV")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()
    if args.build:
        build_cache_ext(args.refresh)
        return 0
    if not EXT.exists() or not any(EXT.glob("5m_*.json")):
        print("data/cache_ext is empty; run: python3 fade_book_ext.py --build")
        return 1
    return build(args.window, args.out)


if __name__ == "__main__":
    sys.exit(main())

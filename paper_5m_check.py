#!/usr/bin/env python3
"""Audit the 5-minute cache and the fade book against the nine-name daily fault.

This is a check, not a study. It changes no data, book, rule or ledger.

Background (found 2026-12-20, `paper_data_check.py`): data/cache_ext and
data/cache_fwd daily closes differ from data/cache by near-constant factors
over multi-day segments in 2026-05-04..2026-09-03 for nine names:
APH, CRWD, CVNA, DD, FDX, HON, KLAC, MNST, SPGI. The 5-minute files used to
build the fade book may carry the same prices.

Decision rule, written before the first run (2026-12-20):

  A. 5-minute feed. For each of the nine names, on every date of its fault
     window, the last 5-minute regular-hours bar close must equal the
     data/cache_ext daily close within 0.1%, and each date must have at least
     70 bars. All nine must pass; otherwise FAIL.

  B. Fade-book rows for the nine names are classified against the fault:
       boundary  = the first fault date (2026-05-04) or the first trading date
                   after the window (the reversion day);
       interior  = a session inside the window after the first fault date.
     Expected rows:
       boundary: FDX 2026-05-04, CRWD 2026-07-02
       interior: CRWD 2026-05-27, CRWD 2026-06-04
       any other row on the nine names inside or on a boundary -> FAIL.
     Boundary rows have a wrong overnight return in percentage terms (the
     price jumped or fell back on that day). Interior rows sit inside a
     constant-factor segment, so their percentage gap and P&L are unchanged.
     The check prints gross % and $10k dollars of the boundary rows; it does
     not edit the book.

  C. Forward book (`data/fade_book_fwd.csv`): zero rows for the nine names is
     expected (window starts 2026-11-25, after every fault window). Any row is
     outside the expected state -> FAIL.

Exit codes: 0 no FAIL, 1 at least one FAIL, 2 missing input.

Usage:
    python3 paper_5m_check.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
WINDOWS = {
    "APH": ("2026-05-04", "2026-09-02"),
    "CRWD": ("2026-05-04", "2026-07-01"),
    "CVNA": ("2026-05-04", "2026-05-07"),
    "DD": ("2026-05-04", "2026-06-23"),
    "FDX": ("2026-05-04", "2026-05-29"),
    "HON": ("2026-05-04", "2026-06-26"),
    "KLAC": ("2026-05-04", "2026-06-11"),
    "MNST": ("2026-05-04", "2026-08-10"),
    "SPGI": ("2026-05-04", "2026-06-30"),
}
EXPECTED_BOUNDARY = {("FDX", "2026-05-04"), ("CRWD", "2026-07-02")}
EXPECTED_INTERIOR = {("CRWD", "2026-05-27"), ("CRWD", "2026-06-04")}


def _daily_ext(sym: str) -> pd.Series:
    j = json.loads((DATA / "cache_ext" / f"1d_{sym}.json").read_text(encoding="utf-8"))
    return pd.Series(j["c"], index=pd.to_datetime(j["t"], unit="s").normalize())


def _bars_5m(sym: str) -> tuple[pd.Series, pd.Series]:
    j = json.loads((DATA / "cache_ext" / f"5m_{sym}.json").read_text(encoding="utf-8"))
    t = pd.to_datetime(j["t"], unit="s", utc=True).tz_convert("America/New_York")
    day = t.normalize().tz_localize(None)
    c = pd.Series(j["c"], index=day)
    last = c.groupby(level=0).last()
    count = c.groupby(level=0).size()
    return last, count


def main() -> int:
    for p in (DATA / "fade_book_ext.csv", DATA / "fade_book_fwd.csv"):
        if not p.exists():
            print(f"missing input: {p}")
            return 2
    for sym in WINDOWS:
        for kind in ("1d", "5m"):
            if not (DATA / "cache_ext" / f"{kind}_{sym}.json").exists():
                print(f"missing input: {DATA / 'cache_ext' / f'{kind}_{sym}.json'}")
                return 2

    fails: list[str] = []
    print("5-minute cache and fade-book fault audit (2026-12-20)")
    print("=" * 78)

    print("\nA. 5-minute last-bar close vs data/cache_ext daily close, fault dates")
    for sym, (lo, hi) in WINDOWS.items():
        last, count = _bars_5m(sym)
        de = _daily_ext(sym)
        idx = last.loc[lo:hi].index.intersection(de.index)
        ratio = (last.reindex(idx) / de.reindex(idx)).dropna()
        maxdev = float((ratio - 1.0).abs().max()) if len(ratio) else float("nan")
        min_bars = int(count.reindex(idx).min()) if len(idx) else 0
        ok = len(idx) > 0 and maxdev <= 0.001 and min_bars >= 70
        print(f"  {sym:5} dates {len(idx):3d}  max |close ratio - 1| {maxdev:.5f}  "
              f"min bars/day {min_bars:2d}  {'PASS' if ok else 'FAIL'}")
        if not ok:
            fails.append(f"{sym}: 5m feed does not match ext daily or is incomplete")

    book = pd.read_csv(DATA / "fade_book_ext.csv")
    book["session"] = pd.to_datetime(book["session"]).dt.strftime("%Y-%m-%d")
    interesting = []
    for sym, (lo, hi) in WINDOWS.items():
        de = _daily_ext(sym)
        after = de.index[de.index > pd.Timestamp(hi)]
        rev = after[0].strftime("%Y-%m-%d") if len(after) else None
        sub = book[book["symbol"] == sym]
        for r in sub.itertuples(index=False):
            s = r.session
            if s < lo or s > hi:
                if s == rev:
                    interesting.append((sym, s, "boundary_reversion", r.side, float(r.gap_pct), float(r.pnl)))
                continue
            cls = "boundary_onset" if s == lo else "interior"
            interesting.append((sym, s, cls, r.side, float(r.gap_pct), float(r.pnl)))
    boundary = {(x[0], x[1]) for x in interesting if x[2].startswith("boundary")}
    interior = {(x[0], x[1]) for x in interesting if x[2] == "interior"}

    print("\nB. fade-book rows for the nine names inside or on a fault boundary")
    for sym, s, cls, side, gap, pnl in interesting:
        print(f"  {sym:5} {s}  {cls:19} {side:5} gap {gap:+8.2f}%  pnl {pnl:+7.3f}%  "
              f"(${pnl * 100:+,.0f} on $10k)")
    print(f"  boundary rows: {sorted(boundary)}")
    print(f"  interior rows: {sorted(interior)}")
    if boundary != EXPECTED_BOUNDARY:
        fails.append(f"boundary rows {sorted(boundary)} != expected {sorted(EXPECTED_BOUNDARY)}")
    if interior != EXPECTED_INTERIOR:
        fails.append(f"interior rows {sorted(interior)} != expected {sorted(EXPECTED_INTERIOR)}")
    if not (boundary == EXPECTED_BOUNDARY and interior == EXPECTED_INTERIOR):
        pass
    else:
        b_pnl = sum(x[5] for x in interesting if (x[0], x[1]) in boundary)
        print(f"  -> expected four rows: PASS; boundary-day books sum {b_pnl:+.3f}% "
              f"(${b_pnl * 100:+,.0f} on $10k); interior percentage returns unchanged")
        print("  -> book is NOT edited; the boundary rows are a disclosure")

    fwd = pd.read_csv(DATA / "fade_book_fwd.csv")
    fwd_hits = fwd[fwd["symbol"].isin(list(WINDOWS))] if "symbol" in fwd else pd.DataFrame()
    print(f"\nC. forward book rows for the nine names: {len(fwd_hits)} (expected 0)")
    if len(fwd_hits) != 0:
        fails.append(f"forward book has {len(fwd_hits)} rows on the nine names")
    else:
        print("  -> forward window (from 2026-11-25) is after every fault window: PASS")

    print("\n" + "=" * 78)
    if fails:
        print(f"VERDICT: FAIL - {len(fails)} problem(s)")
        for x in fails:
            print(f"  - {x}")
        return 1
    print("VERDICT: PASS - 5-minute feed carries the same nine-name fault; book touches "
          "4 rows (2 boundary, 2 interior); forward book touches none")
    return 0


if __name__ == "__main__":
    sys.exit(main())

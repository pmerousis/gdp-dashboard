#!/usr/bin/env python3
"""Exposure of every stored CSV to the nine-name daily price-segment fault.

Scope. paper_5m_check.py audited the fade book (4 rows, 2 boundary) and the
forward book (0 rows). This audit sweeps all stored data/*.csv files with a
symbol and a session/entry_date/date column for rows on the nine fault names
(APH, CRWD, CVNA, DD, FDX, HON, KLAC, MNST, SPGI) inside their fault windows,
classifies them and sums their stored P&L column where one exists. It changes
no data, book, rule or ledger.

Fault windows (from paper_data_check.py): first fault date 2026-05-04 and last
fault date per name; the reversion day is the first trading session after the
last fault date (from data/cache_ext SPY sessions).
  class boundary = the first fault date or the reversion day (the overnight
                   return on that row spans the segment step);
  class interior = a session inside the window after the first fault date
                   (constant-factor segment, percentage returns unchanged).

Decision rule, written before the first run (2026-12-21):
  - This is an audit, not a pass/fail test. For every matching file it prints
    the boundary and interior row counts and the sum of the first available
    P&L column (pnl, gross, net, bias_pnl, book_pnl, net_floor, pnl_book), and
    writes every matched row to data/fault_exposure_audit.csv.
  - A file with no symbol/date columns is skipped and not counted as a failure.
  - Exit 0 when the sweep completes over all files; exit 2 if a required input
    (data/fade_book_ext.csv, data/cache_ext/5m_SPY.json) is missing.
  - No threshold, verdict or book edit follows from the numbers.

Outputs: data/fault_exposure_audit.txt, data/fault_exposure_audit.csv; copy in
logs/fault_exposure_audit_1221.log.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT_TXT = DATA / "fault_exposure_audit.txt"
OUT_CSV = DATA / "fault_exposure_audit.csv"
LOG = ROOT / "logs" / "fault_exposure_audit_1221.log"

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
PAYOFF_COLS = ("pnl", "gross", "net", "bias_pnl", "book_pnl", "net_floor", "pnl_book")
_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def sessions() -> list[pd.Timestamp]:
    p = DATA / "cache_ext" / "5m_SPY.json"
    j = json.loads(p.read_text(encoding="utf-8"))
    t = j["t"] if isinstance(j, dict) else [b["t"] for b in j]
    t = [x / 1000 if x > 1e11 else x for x in t]
    return sorted({pd.Timestamp(x, unit="s", tz="UTC").tz_convert("America/New_York").normalize()
                   .tz_localize(None) for x in t})


def main() -> int:
    for p in (DATA / "fade_book_ext.csv", DATA / "cache_ext" / "5m_SPY.json"):
        if not p.exists():
            print(f"missing input: {p}")
            return 2
    cal = sessions()
    rev = {}
    for sym, (first, last) in WINDOWS.items():
        after = [d for d in cal if d > pd.Timestamp(last)]
        rev[sym] = after[0].strftime("%Y-%m-%d") if after else last

    rows = []
    file_rows = []
    for f in sorted(DATA.glob("*.csv")):
        try:
            head = pd.read_csv(f, nrows=5)
        except Exception:
            continue
        cols = set(head.columns)
        if "symbol" not in cols:
            continue
        datecol = next((c for c in ("session", "entry_date", "date") if c in cols), None)
        if datecol is None:
            continue
        df = pd.read_csv(f)
        if "symbol" not in df or datecol not in df:
            continue
        df["_d"] = pd.to_datetime(df[datecol], errors="coerce")
        pcol = next((c for c in PAYOFF_COLS if c in cols), None)
        matched = []
        for sym, (first, last) in WINDOWS.items():
            sub = df[df["symbol"].astype(str) == sym]
            if sub.empty:
                continue
            lo, hi = pd.Timestamp(first), pd.Timestamp(rev[sym])
            hit = sub[(sub["_d"] >= lo) & (sub["_d"] <= hi)]
            if hit.empty:
                continue
            for _, r in hit.iterrows():
                d = r["_d"]
                cls = "boundary" if (d == lo or d == hi) else "interior"
                val = float(r[pcol]) if pcol and pd.notna(r.get(pcol)) else float("nan")
                matched.append((sym, d.strftime("%Y-%m-%d"), cls, val))
                rows.append({"file": f.name, "date_col": datecol, "session": d.strftime("%Y-%m-%d"),
                             "symbol": sym, "class": cls, "side": r.get("side", ""),
                             "payoff_col": pcol or "", "payoff": val})
        if not matched:
            continue
        b = [m for m in matched if m[2] == "boundary"]
        i = [m for m in matched if m[2] == "interior"]
        bsum = sum(m[3] for m in b if pd.notna(m[3]))
        isum = sum(m[3] for m in i if pd.notna(m[3]))
        file_rows.append((f.name, len(b), len(i), bsum, isum, pcol or "-",
                          sorted({m[0] for m in matched})))

    say("Nine-name price-segment fault: exposure of every stored CSV (2026-12-21)")
    say("windows (first..last) and reversion day:")
    for sym, (first, last) in WINDOWS.items():
        say(f"  {sym:5} {first} .. {last}  reversion {rev[sym]}")
    say(f"\nfiles with matched rows: {len(file_rows)}; matched rows: {len(rows)}")
    say("\nfile                                      boundary interior  boundary sum  interior sum  payoff col  symbols")
    for name, nb, ni, bs, is_, pc, syms in sorted(file_rows, key=lambda x: (-x[1] - x[2], x[0])):
        say(f"{name:42} {nb:4d} {ni:12d} {bs:+14.3f} {is_:+13.3f}  {pc:10} {','.join(syms)}")

    out = pd.DataFrame(rows)
    out.to_csv(OUT_CSV, index=False)
    # distinct (session, symbol, class) across the record
    uniq = out[["session", "symbol", "class"]].drop_duplicates()
    say(f"\ndistinct (session, symbol, class) rows across all files: {len(uniq)} "
        f"(boundary {int((uniq['class'] == 'boundary').sum())}, interior "
        f"{int((uniq['class'] == 'interior').sum())})")
    key = out[out["file"] == "fade_book_ext.csv"].sort_values(["session", "symbol"])
    say("\nprimary fade book rows on the nine names (boundary rows have corrupt overnight returns):")
    for _, r in key.iterrows():
        say(f"  {r['session']} {r['symbol']:5} {r['side']:5} {r['class']:8} pnl {r['payoff']:+.3f}%")
    say("\nAUDIT COMPLETE - no data, book, rule, threshold or ledger changed. "
        "Interior rows sit in constant-factor segments so their percentage gaps and P&L "
        "are valid; boundary rows are the disclosed overnight-return exceptions.")

    OUT_TXT.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    LOG.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    print(f"\nwrote {OUT_TXT.relative_to(ROOT)}, {OUT_CSV.relative_to(ROOT)} and "
          f"{LOG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

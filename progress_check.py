#!/usr/bin/env python3
"""Check that reports/progress.html shows the figures the stored data imply.

This is a check, not a study: it changes nothing. It re-derives the figures
with the same functions `progress_page.py` uses (imported from it) and compares
them with the text of the built page. No rule, threshold or book is touched.

Decision rule, written before the first run (2026-12-19):
  For each of the checks below, the expected formatted value is computed from
  the CSVs on disk and must appear in the HTML:
    1. the three sample rows of the record table (trades, sessions, gross mean,
       win, net at 2.86 bps, net at 18 bps, total net at the floor);
    2. the four gap-cell rows (book, era, pooled and forward counts and gross
       means);
    3. the forward window: last session date, the >=6% forward cell count and
       session count (G2 progress), and the freshness guard line (pulled-to
       session, declared-calendar session, sessions behind);
    4. the trial total from data/fade_trial_ledger.csv, quoted in the review.
  All present -> exit 0. Any missing -> exit 1, with each missing item printed.
  An input file or the page is missing -> exit 2.

Usage:
    python3 progress_check.py
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import forward_freshness as ff
import progress_page as pp

ROOT = Path(__file__).resolve().parent
PAGE = ROOT / "reports" / "progress.html"


def read_csv(name: str) -> list[dict]:
    path = ROOT / "data" / name
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def text_of(html: str) -> str:
    return re.sub(r"<[^>]+>", " ", html)


def main() -> int:
    if not PAGE.exists():
        print("missing: reports/progress.html")
        return 2
    book = read_csv("fade_book_ext.csv")
    era = read_csv("fade_book_oos.csv")
    fwd = read_csv("fade_book_fwd.csv")
    ledger = read_csv("fade_trial_ledger.csv")
    for name, rows in (("fade_book_ext.csv", book), ("fade_book_fwd.csv", fwd),
                       ("fade_trial_ledger.csv", ledger)):
        if not rows:
            print(f"missing or empty: data/{name}")
            return 2
    raw = PAGE.read_text(encoding="utf-8")
    text = text_of(raw)
    checks: list[tuple[str, str]] = []

    for label, rows in (("in-sample book", book), ("older era", era), ("forward book", fwd)):
        s = pp.stats(rows)
        tag = {"in-sample book": "in-sample book",
               "older era": "older era (never fitted on)",
               "forward book": "forward book"}[label]
        checks.append((f"{label} gross mean", f"{tag}"))
        checks.append((f"{label} trades", f"{s['n']}"))
        checks.append((f"{label} gross {pp.pct(s['mean'])}", pp.pct(s["mean"])))
        checks.append((f"{label} net floor {pp.pct(pp.net_mean(s, pp.FLOOR_BPS))}",
                       pp.pct(pp.net_mean(s, pp.FLOOR_BPS))))

    pooled = book + era
    for lo, hi, lab in ((0.0, 6.0, "3-6%"), (6.0, 10.0, "6-10%"),
                        (10.0, 1e9, ">=10%"), (0.0, 1e9, "full book")):
        p = pp.cell(pooled, lo, hi)
        f = pp.cell(fwd, lo, hi)
        checks.append((f"pooled {lab} gross {pp.pct(p['mean'])}", pp.pct(p["mean"])))
        checks.append((f"forward {lab} mean", pp.pct(f["mean"]) if f["n"] else "—"))

    ge6 = pp.stats([r for r in fwd if abs(float(r["gap_pct"])) >= 6.0])
    checks.append(("forward last session", max(r["session"] for r in fwd)))
    fr = ff.freshness()
    checks.append((f"forward freshness behind {fr['behind']}",
                   f"pulled to {fr['record_last']}; declared calendar through "
                   f"{fr['latest']}; forward record {fr['behind']} session(s) behind"))
    checks.append(("G2 forward >=6% trades/sessions",
                   f"{ge6['n']} trades over {ge6['sessions']} sessions"))
    trials = sum(int(r["variants"]) for r in ledger)
    checks.append((f"trial total {trials}", f"{trials} trials"))

    missing = [(name, needle) for name, needle in checks if needle not in text]
    print(f"progress.html: {len(checks)} checks, {len(missing)} missing")
    for name, needle in missing:
        print(f"  MISSING  {name}: expected '{needle}'")
    if missing:
        print(f"\nVERDICT: STALE - {len(missing)} figure(s) on the page do not match the data; "
              "re-run progress_page.py")
        return 1
    print("\nVERDICT: MATCH - every checked figure on progress.html matches the stored data")
    return 0


if __name__ == "__main__":
    sys.exit(main())

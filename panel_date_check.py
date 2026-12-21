#!/usr/bin/env python3
"""Keep the daily panel's date visible: it is the in-sample snapshot.

Decision (written 2026-12-21): data/daily_panel.csv (and daily_panel.html/.txt)
is built by daily_panel.py from the in-sample per-trade files only:
fade_book_ext.csv, orb_record_ext.csv, nov_top20_candidates.csv and
burst_book_trades.csv, all of which end 2026-11-24. The forward pipeline
rebuilds only the fade forward book and the >=6% log; there is no forward ORB,
doji or burst book. Refreshing the panel to forward sessions would mix a
forward fade book with stale in-sample rows for the other strategies, so the
panel stays a fixed in-sample snapshot through 2026-11-24. Forward data to
2026-12-18 is in data/fade_book_fwd.csv, data/ge6_forward_log.csv and
reports/progress.html. This check keeps that choice visible.

Decision rule, written before the first run (2026-12-21):
  - SNAPSHOT, exit 0: the last session in daily_panel.csv equals the last
    session in data/fade_book_ext.csv, and no in-sample source book
    (fade_book_ext, orb_record_ext, burst_book_trades, nov_top20_candidates)
    holds a session after that date.
  - STALE, exit 1: an in-sample source book holds a later session than the
    panel, or the panel's last session differs from the fade book's; re-run
    daily_panel.py (and do not mix in forward sessions).
  - Missing input -> exit 2.
  The check prints the forward book's last session for visibility; forward
  sessions are not expected in the panel and are not a failure.

Outputs: data/panel_date_check.txt; copy in logs/panel_date_check_1221.log.

Usage:
    python3 panel_date_check.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
PANEL = DATA / "daily_panel.csv"
FADE = DATA / "fade_book_ext.csv"
FWD = DATA / "fade_book_fwd.csv"
ORB = DATA / "orb_record_ext.csv"
BURST = DATA / "burst_book_trades.csv"
TOP20 = DATA / "nov_top20_candidates.csv"
OUT = DATA / "panel_date_check.txt"
LOG = ROOT / "logs" / "panel_date_check_1221.log"


def last_session(path: Path, col: str = "session") -> str | None:
    if not path.exists():
        return None
    with path.open(newline="", encoding="utf-8") as fh:
        vals = [r[col] for r in csv.DictReader(fh) if r.get(col)]
    return max(vals) if vals else None


def main() -> int:
    for p in (PANEL, FADE, ORB, BURST, TOP20):
        if not p.exists():
            print(f"missing input: {p.relative_to(ROOT)}")
            return 2
    panel_last = last_session(PANEL)
    fade_last = last_session(FADE)
    orb_last = last_session(ORB)
    burst_last = last_session(BURST, "entry_date")
    top20_last = last_session(TOP20)
    fwd_last = last_session(FWD) if FWD.exists() else None

    lines = [
        "Daily panel date check (in-sample snapshot rule, 2026-12-21)",
        f"daily_panel.csv last session: {panel_last}",
        f"in-sample sources: fade_book_ext {fade_last}, orb_record_ext {orb_last}, "
        f"burst_book_trades {burst_last}, nov_top20_candidates {top20_last}",
        f"forward fade book last session: {fwd_last} (not expected in the panel; see "
        "reports/progress.html)",
    ]
    stale = []
    if panel_last != fade_last:
        stale.append(f"panel last {panel_last} != fade book last {fade_last}")
    for name, val in (("orb_record_ext", orb_last), ("burst_book_trades", burst_last),
                      ("nov_top20_candidates", top20_last)):
        if val and panel_last and val > panel_last:
            stale.append(f"{name} holds {val} after panel last {panel_last}")
    if stale:
        lines.append("")
        lines.append("VERDICT: STALE - " + "; ".join(stale)
                     + ". Re-run daily_panel.py (in-sample rows only).")
        rc = 1
    else:
        lines.append("")
        lines.append(f"VERDICT: SNAPSHOT - daily_panel.csv matches the in-sample books through "
                     f"{panel_last}; forward data to {fwd_last} is shown on progress.html.")
        rc = 0
    text = "\n".join(lines) + "\n"
    print(text, end="")
    OUT.write_text(text, encoding="utf-8")
    LOG.write_text(text, encoding="utf-8")
    return rc


if __name__ == "__main__":
    sys.exit(main())

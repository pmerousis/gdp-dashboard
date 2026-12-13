#!/usr/bin/env python3
"""Check that the forward logs were rebuilt after the last pull.

This is a check, not a study: it changes nothing, reads four files and prints
what it finds. No rule, threshold or book is touched.

Decision rule, written before the first run (2026-12-13):

  rebuild freshness
    `desk_followups.py` writes both `data/ge6_forward_log.csv` and
    `data/fade_book_fwd.csv` from the same pull (see its `write(...)` calls), so
    a ge6 log older than the forward book means the script was not re-run after
    the last pull and the gate is being read off stale rows.
      ge6 mtime >= forward-book mtime  -> REBUILT, exit 0
      ge6 mtime <  forward-book mtime  -> STALE, exit 1
      an input file is missing         -> exit 2

  coverage (printed, no verdict)
    The last session in the book, the forward book, the ge6 log and the panel,
    and the gate G2 progress (needs >= 40 trades over >= 20 sessions). The ge6
    log holds one row per >= 6% forward trade, so a session with no such trade
    adds no row: its last date can lag the forward book without the log being
    stale, and the mtime rule above is what decides.

Usage:
    python3 fwd_log_check.py

Exit codes: 0 rebuilt, 1 stale, 2 a file is missing.
"""

from __future__ import annotations

import csv
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BOOK = ROOT / "data" / "fade_book_ext.csv"
FWD = ROOT / "data" / "fade_book_fwd.csv"
GE6 = ROOT / "data" / "ge6_forward_log.csv"
PANEL = ROOT / "data" / "daily_panel.csv"

G2_TRADES = 40
G2_SESSIONS = 20


def read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def last_session(rows: list[dict], key: str = "session") -> str:
    days = [r[key] for r in rows if r.get(key)]
    return max(days) if days else "-"


def mtime(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)


def main() -> int:
    missing = [p.name for p in (BOOK, FWD, GE6, PANEL) if not p.exists()]
    if missing:
        print(f"missing: {', '.join(missing)}")
        return 2
    book, fwd, ge6, panel = (read(p) for p in (BOOK, FWD, GE6, PANEL))

    print("file                             rows  sessions  last session  mtime (UTC)")
    for name, rows, path in (("data/fade_book_ext.csv", book, BOOK),
                             ("data/fade_book_fwd.csv", fwd, FWD),
                             ("data/ge6_forward_log.csv", ge6, GE6),
                             ("data/daily_panel.csv", panel, PANEL)):
        sessions = len({r.get("session", "") for r in rows if r.get("session")})
        print(f"{name:32} {len(rows):5} {sessions:9}  {last_session(rows):12}  "
              f"{mtime(path):%Y-%m-%dT%H:%M}")

    ge6_sessions = len({r["session"] for r in ge6 if r.get("session")})
    print(f"\nG2 progress: {len(ge6)} trades over {ge6_sessions} sessions "
          f"of {G2_TRADES}/{G2_SESSIONS} needed (at the floor cost, per PREREG_GE6 §3).")
    if last_session(ge6) < last_session(fwd):
        print(f"note: the ge6 log ends {last_session(ge6)}, the forward book ends "
              f"{last_session(fwd)}. A session with no >=6% trade adds no row, so "
              f"this alone is not staleness.")

    if mtime(GE6) >= mtime(FWD):
        print("\nVERDICT: REBUILT - the ge6 log is not older than the forward book.")
        return 0
    print(f"\nVERDICT: STALE - the ge6 log is "
          f"{(mtime(FWD) - mtime(GE6)).total_seconds() / 3600:.1f} h older than the "
          f"forward book. Re-run desk_followups.py on the current pull.")
    return 1


if __name__ == "__main__":
    sys.exit(main())

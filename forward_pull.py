#!/usr/bin/env python3
"""Pull the sessions after the book ends, so T4's forward log can grow.

`docs/REVISION.md` T4 logs every session from 2026-11-19 onward; the book itself
covers that date to 2026-11-24, so the log can only grow with a fresh pull. This
script fetches the next sessions into their own cache (`data/pm_fwd/5m`), converts
them to the format the unchanged pipeline reads (`data/cache_fwd`), and builds the
forward book (`data/fade_book_fwd.csv`) with `fade_book_ext.build` — the same code
that produces the book and the era, so the forward trades are comparable to both.

It does not touch the book, the era cache or any rule. The pull is resumable: a
symbol already covered for the window is skipped, so an interrupted run costs only
the symbols it had not reached.

Usage:
    python3 forward_pull.py --fetch --start 2026-11-25 --end 2026-11-29
    python3 forward_pull.py --build
    python3 forward_pull.py --run
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import fade_oos_pull as fop

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
FWD5 = DATA / "pm_fwd" / "5m"
CACHE_FWD = DATA / "cache_fwd"
BOOK_FWD = DATA / "fade_book_fwd.csv"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--fetch", action="store_true", help="pull the window")
    ap.add_argument("--build", action="store_true", help="write data/cache_fwd")
    ap.add_argument("--run", action="store_true", help="build data/fade_book_fwd.csv")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--start", default="2026-11-25")
    ap.add_argument("--end", default="2026-11-29", help="exclusive")
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--rpm", type=float, default=5.0)
    a = ap.parse_args(argv)

    # redirect the era pull's directories to the forward ones
    fop.OOS5 = FWD5
    fop.CACHE_OOS = CACHE_FWD
    fop.OOS_BOOK = BOOK_FWD

    if a.status:
        have = len(list(FWD5.glob("*.json"))) if FWD5.exists() else 0
        built = len(list(CACHE_FWD.glob("5m_*.json"))) if CACHE_FWD.exists() else 0
        print(f"pm_fwd/5m: {have} symbols, cache_fwd: {built}, "
              f"book: {'yes' if BOOK_FWD.exists() else 'no'}")
        return 0
    if a.fetch:
        return fop.fetch(a.start, a.end, a.rpm, a.limit)
    if a.build:
        return fop.build()
    if a.run:
        return fop.run()
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())

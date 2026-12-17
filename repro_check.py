#!/usr/bin/env python3
"""One command that checks the 344-trade fade book reproduces from the code.

It rebuilds `data/fade_book_ext.csv` from the working tree — the same
`fade_book_ext.py` code and the `data/cache_ext` already on disk, no network — into
a temporary file and compares it byte for byte with the committed book.

The universe is pinned to the bundled snapshot `data/sp500_symbols.csv`. Without
that pin, `entry_cost.build_candidates` calls `load_universe(None)`, which fetches
the S&P 500 list live from Wikipedia: that list changed since the book was built
(2026-12-13: live has OKTA, RKT, SN; the snapshot has AES, KVUE, TECH), one 2026-11-23
pick moved and a 345th trade (GS) appeared. With the snapshot the rebuild is the
committed book, md5 2a78c24339dcf52e3653b13451e69a7e.

Decision rule, written before the first run (2026-12-13):

  md5 of the rebuilt file == md5 of data/fade_book_ext.csv  -> REPRODUCES, exit 0
  the two files differ                                      -> DIFFERS, exit 1
  the rebuild fails or writes nothing                       -> exit 2

On DIFFERS it prints the row count of each file and the rows present in only one of
them (keyed on session, symbol), so the difference is readable. It does not edit
the committed book: which of the two is the authority is a decision for the desk,
because every quoted figure uses the committed file's md5.

The rebuild takes about 5 minutes. The temporary file goes to the system temp
directory and is removed at the end.

Usage:
    python3 repro_check.py

Exit codes: 0 reproduces, 1 differs, 2 the rebuild failed.
"""

from __future__ import annotations

import csv
import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BOOK = ROOT / "data" / "fade_book_ext.csv"


def md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def keys(path: Path) -> tuple[set[tuple[str, str]], int]:
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    return {(r["session"], r["symbol"]) for r in rows}, len(rows)


def main() -> int:
    # Pin the universe to the bundled snapshot, then rebuild through the same build().
    runner = (
        "import sys, pandas as pd, entry_cost, top_volume, fade_book_ext as fb\n"
        "snap = pd.read_csv(top_volume.FALLBACK_LIST).fillna(\"\").to_dict(\"records\")\n"
        "entry_cost.load_universe = lambda path=None: snap\n"
        "sys.exit(fb.build(None, sys.argv[1]))\n")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "book_repro.csv"
        res = subprocess.run(
            [sys.executable, "-c", runner, str(out)],
            cwd=ROOT, capture_output=True, text=True)
        tail = (res.stdout + res.stderr).strip().splitlines()
        if res.returncode != 0 or not out.exists():
            print("VERDICT: the rebuild failed (exit %d)" % res.returncode)
            print("\n".join(tail[-8:]))
            return 2
        print(tail[-1] if tail else "(no output)")

        old_md5, new_md5 = md5(BOOK), md5(out)
        old_keys, old_n = keys(BOOK)
        new_keys, new_n = keys(out)
        print(f"committed data/fade_book_ext.csv : {old_n} trades, md5 {old_md5}")
        print(f"rebuilt from the working tree    : {new_n} trades, md5 {new_md5}")

        if old_md5 == new_md5:
            print("\nVERDICT: REPRODUCES - the committed book is byte-identical to the rebuild.")
            return 0

        only_old = sorted(old_keys - new_keys)
        only_new = sorted(new_keys - old_keys)
        print(f"\nonly in the committed book: {only_old or 'none'}")
        print(f"only in the rebuild:        {only_new or 'none'}")
        if not only_old and not only_new:
            print("same trades, but some field values differ (see a diff of the two files)")
        print("\nVERDICT: DIFFERS - the committed book is not what this code and cache build.")
        return 1


if __name__ == "__main__":
    sys.exit(main())

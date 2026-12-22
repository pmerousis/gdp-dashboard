#!/usr/bin/env python3
"""Check that the era book reproduces from data/cache_oos and the pinned universe.

This is a check, not a study: it changes nothing. It rebuilds
`data/fade_book_oos.csv` from `data/cache_oos` with the same `fade_book_ext.build`
code and the same pinned universe (`data/sp500_symbols.csv`) that
`fade_oos_pull.py --run` now uses, into a temporary file, and compares it byte
for byte with the committed era book. It mirrors `repro_check.py` (book) and
`forward_repro_check.py` (forward book).

The universe pin matters: before 2026-12-22 `fade_oos_pull.py --run` called
`entry_cost.build_candidates`, which fetches the S&P 500 list live from
Wikipedia. The live list changed on 2026-12-13 (OKTA, RKT, SN replaced AES,
KVUE, TECH), so a rebuild compared with the committed book must use the
snapshot.

Decision rule, written before the first run (2026-12-22):
  md5 of the rebuilt file == md5 of data/fade_book_oos.csv  -> REPRODUCES, exit 0
  the two files differ                                      -> DIFFERS, exit 1
  rebuild fails or writes nothing                           -> exit 2
On DIFFERS it prints the row count of each file and the rows present in only
one of them (keyed on session, symbol). It does not edit the committed book.

The rebuild takes about 2.5 minutes.

Usage:
    python3 era_repro_check.py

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
BOOK = ROOT / "data" / "fade_book_oos.csv"
CACHE = ROOT / "data" / "cache_oos"


def md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def main() -> int:
    if not CACHE.exists() or not any(CACHE.glob("5m_*.json")):
        print("missing: data/cache_oos (era cache)")
        return 2
    if not BOOK.exists():
        print("missing: data/fade_book_oos.csv")
        return 2
    runner = (
        "import sys, pandas as pd, entry_cost, top_volume, fade_book_ext as fb\n"
        "snap = pd.read_csv(top_volume.FALLBACK_LIST).fillna(\"\").to_dict(\"records\")\n"
        "from pathlib import Path\n"
        "entry_cost.load_universe = lambda path=None: snap\n"
        f"fb.EXT = Path({str(CACHE)!r})\n"
        "sys.exit(fb.build(None, sys.argv[1]))\n")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "era_repro.csv"
        res = subprocess.run([sys.executable, "-c", runner, str(out)],
                             cwd=ROOT, capture_output=True, text=True)
        tail = (res.stdout + res.stderr).strip().splitlines()
        if res.returncode != 0 or not out.exists():
            print("VERDICT: the rebuild failed (exit %d)" % res.returncode)
            print("\n".join(tail[-8:]))
            return 2
        old_md5, new_md5 = md5(BOOK), md5(out)
        old_rows, new_rows = read(BOOK), read(out)
        print(f"committed data/fade_book_oos.csv : {len(old_rows)} trades, md5 {old_md5}")
        print(f"rebuilt from data/cache_oos      : {len(new_rows)} trades, md5 {new_md5}")
        if old_md5 == new_md5:
            print("\nVERDICT: REPRODUCES - era book is byte-identical to the "
                  "pinned-universe rebuild.")
            return 0
        old_k = {(r["session"], r["symbol"]) for r in old_rows}
        new_k = {(r["session"], r["symbol"]) for r in new_rows}
        print(f"only in committed: {sorted(old_k - new_k) or 'none'}")
        print(f"only in rebuild:   {sorted(new_k - old_k) or 'none'}")
        print("\nVERDICT: DIFFERS")
        return 1


if __name__ == "__main__":
    sys.exit(main())

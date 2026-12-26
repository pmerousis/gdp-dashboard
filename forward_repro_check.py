#!/usr/bin/env python3
"""Check that the forward book and the >=6% forward log reproduce from the cache.

This is a check, not a study: it changes nothing. It rebuilds
`data/fade_book_fwd.csv` from `data/cache_fwd` with the same `fade_book_ext.build`
code and the same pinned universe (`data/sp500_symbols.csv`) that
`forward_cache.py --run` uses, into a temporary file, and compares it byte for
byte with the committed file. It then checks that `data/ge6_forward_log.csv`
holds exactly the >=6% rows of the forward book.

The universe pin matters for the same reason as `repro_check.py`: without it
`entry_cost.build_candidates` fetches the S&P 500 list live from Wikipedia.

Correction (2026-12-26): the rebuild now applies the same early-close filter as
forward_cache.py --run (owner decision 1: no forward rows on declared early
closes from 2026-12-24 onward). The rule below is unchanged.

Decision rule, written before the first run (2026-12-19):
  md5 of the rebuilt book == md5 of data/fade_book_fwd.csv  -> book REPRODUCES
  the two files differ                                      -> book DIFFERS
  ge6 log keys == forward-book >=6% keys, and gross/net agree to 0.001 pp
                                                            -> log MATCHES
  otherwise                                                 -> log DIFFERS
  both hold   -> exit 0
  either fails -> exit 1 (each row present in only one file is printed)
  rebuild fails or writes nothing -> exit 2

Usage:
    python3 forward_repro_check.py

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
BOOK = ROOT / "data" / "fade_book_fwd.csv"
GE6 = ROOT / "data" / "ge6_forward_log.csv"
CACHE = ROOT / "data" / "cache_fwd"


def md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def check_log() -> tuple[bool, str]:
    if not GE6.exists():
        return False, "missing data/ge6_forward_log.csv"
    book = read(BOOK)
    log = read(GE6)
    want = {(r["session"], r["symbol"]): r for r in book
            if abs(float(r["gap_pct"])) >= 6.0 and r["session"] > "2026-11-24"}
    have = {(r["session"], r["symbol"]): r for r in log}
    only_log = sorted(set(have) - set(want))
    only_book = sorted(set(want) - set(have))
    value_bad = []
    for key in sorted(set(have) & set(want)):
        g_b, n_b = float(want[key]["pnl"]), float(want[key]["pnl"]) - 2.86 / 100.0
        if abs(float(have[key]["gross"]) - g_b) > 1e-3 or abs(float(have[key]["net"]) - n_b) > 1e-3:
            value_bad.append(key)
    ok = not only_log and not only_book and not value_bad
    msg = (f"ge6 log: {len(log)} rows, forward book >=6%: {len(want)} rows; "
           f"only in log: {only_log or 'none'}; only in book: {only_book or 'none'}; "
           f"value mismatches: {value_bad or 'none'}")
    return ok, msg


def main() -> int:
    if not CACHE.exists() or not any(CACHE.glob("5m_*.json")):
        print("missing: data/cache_fwd (run forward_cache.py --build first)")
        return 2
    if not BOOK.exists():
        print("missing: data/fade_book_fwd.csv")
        return 2
    runner = (
        "import sys, pandas as pd, entry_cost, top_volume, fade_book_ext as fb\n"
        "snap = pd.read_csv(top_volume.FALLBACK_LIST).fillna(\"\").to_dict(\"records\")\n"
        "from pathlib import Path\n"
        "entry_cost.load_universe = lambda path=None: snap\n"
        f"fb.EXT = Path({str(CACHE)!r})\n"
        "rc = fb.build(None, sys.argv[1])\n"
        "if rc != 0: sys.exit(rc)\n"
        "import forward_cache\n"
        "forward_cache.filter_early_close_entries(Path(sys.argv[1]))\n"
        "sys.exit(0)\n")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "fwd_repro.csv"
        res = subprocess.run([sys.executable, "-c", runner, str(out)],
                             cwd=ROOT, capture_output=True, text=True)
        tail = (res.stdout + res.stderr).strip().splitlines()
        if res.returncode != 0 or not out.exists():
            print("VERDICT: the rebuild failed (exit %d)" % res.returncode)
            print("\n".join(tail[-8:]))
            return 2
        old_md5, new_md5 = md5(BOOK), md5(out)
        old_rows, new_rows = read(BOOK), read(out)
        print(f"committed data/fade_book_fwd.csv : {len(old_rows)} trades, md5 {old_md5}")
        print(f"rebuilt from data/cache_fwd      : {len(new_rows)} trades, md5 {new_md5}")
        book_ok = old_md5 == new_md5
        if not book_ok:
            old_k = {(r["session"], r["symbol"]) for r in old_rows}
            new_k = {(r["session"], r["symbol"]) for r in new_rows}
            print(f"only in committed: {sorted(old_k - new_k) or 'none'}")
            print(f"only in rebuild:   {sorted(new_k - old_k) or 'none'}")
        log_ok, log_msg = check_log()
        print(log_msg)
        if book_ok and log_ok:
            print("\nVERDICT: REPRODUCES - forward book is byte-identical and the "
                  ">=6% log matches it.")
            return 0
        if not book_ok:
            print("\nbook: DIFFERS")
        if not log_ok:
            print("\nlog: DIFFERS")
        print("\nVERDICT: DIFFERS")
        return 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Check that a second-era block book reproduces from its cache and pinned universe.

`docs/SECOND_ERA_PLAN.md` §4.5 fixes this guard: rebuild a raw block book from
its block cache with the same `fade_book_ext.build` code and the pinned
universe (`data/sp500_symbols.csv`), into a temporary file, and compare it by
md5 with the committed block book. It mirrors `era_repro_check.py` (first era),
`repro_check.py` (book) and `forward_repro_check.py` (forward book). This is a
check, not a study: it changes nothing.

Decision rule, written before the first run (2026-12-23):
  md5 of the rebuilt file == md5 of the committed block book -> REPRODUCES, exit 0
  the two files differ                                     -> DIFFERS, exit 1
  rebuild fails or writes nothing, or an input is missing  -> exit 2
On DIFFERS it prints the row count of each file and the rows present in only
one of them (keyed on session, symbol). It does not edit the committed book.

Selfcheck (written 2026-12-23): the same check on the first era
(`data/cache_oos`, `data/fade_book_oos.csv`) must reproduce the committed era
book byte for byte: 148 trades, md5 `1f5198605c071a1a0f34e62bc96045f1`,
REPRODUCES (exit 0, about 2.5 minutes). It writes only its log.

Outputs (block run only): data/era2_repro_check_{tag}.txt and a copy in
logs/era2_repro_check_{tag}_{YYYYMMDD}.log. The selfcheck writes only its log.

Usage:
    python3 era2_repro_check.py --block a
    python3 era2_repro_check.py --selfcheck
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
ERA_BOOK = DATA / "fade_book_oos.csv"
ERA_CACHE = DATA / "cache_oos"
ERA_MD5 = "1f5198605c071a1a0f34e62bc96045f1"

_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def check(cache: Path, book: Path, expected_md5: str | None, label: str) -> int:
    global _lines
    _lines = []
    if not cache.exists() or not any(cache.glob("5m_*.json")):
        print(f"missing input: {cache} (block cache)")
        return 2
    if not book.exists():
        print(f"missing input: {book}")
        return 2
    runner = (
        "import sys, pandas as pd, entry_cost, top_volume, fade_book_ext as fb\n"
        "snap = pd.read_csv(top_volume.FALLBACK_LIST).fillna(\"\").to_dict(\"records\")\n"
        "from pathlib import Path\n"
        "entry_cost.load_universe = lambda path=None: snap\n"
        f"fb.EXT = Path({str(cache)!r})\n"
        "sys.exit(fb.build(None, sys.argv[1]))\n")
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "block_repro.csv"
        res = subprocess.run([sys.executable, "-c", runner, str(out)],
                             cwd=ROOT, capture_output=True, text=True)
        tail = (res.stdout + res.stderr).strip().splitlines()
        if res.returncode != 0 or not out.exists():
            say(f"VERDICT: the rebuild failed (exit {res.returncode}) [{label}]")
            say("\n".join(tail[-8:]))
            return 2
        old_md5, new_md5 = md5(book), md5(out)
        old_rows, new_rows = read(book), read(out)
        say(f"Reproduction check, {label} (pre-registered 2026-12-23)")
        say(f"committed {book.relative_to(ROOT) if book.is_relative_to(ROOT) else book}: "
            f"{len(old_rows)} trades, md5 {old_md5}")
        say(f"rebuilt from {cache.relative_to(ROOT) if cache.is_relative_to(ROOT) else cache}: "
            f"{len(new_rows)} trades, md5 {new_md5}")
        if old_md5 == new_md5:
            say("\nVERDICT: REPRODUCES - the block book is byte-identical to the "
                "pinned-universe rebuild.")
            rc = 0
        else:
            old_k = {(r["session"], r["symbol"]) for r in old_rows}
            new_k = {(r["session"], r["symbol"]) for r in new_rows}
            say(f"only in committed: {sorted(old_k - new_k) or 'none'}")
            say(f"only in rebuild:   {sorted(new_k - old_k) or 'none'}")
            say("\nVERDICT: DIFFERS")
            rc = 1
        if expected_md5 is not None and old_md5 != expected_md5:
            say(f"EXPECTED-MD5 DIFF: committed md5 {old_md5} != expected {expected_md5}")
            rc = 1
        return rc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--block", choices=["a", "b"], default="a")
    ap.add_argument("--cache", default=None)
    ap.add_argument("--book", default=None)
    ap.add_argument("--tag", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--log", default=None)
    ap.add_argument("--selfcheck", action="store_true",
                    help="reproduce the committed first-era book from data/cache_oos")
    a = ap.parse_args(argv)

    if a.selfcheck:
        label = "selfcheck on the first era (data/cache_oos)"
        rc = check(ERA_CACHE, ERA_BOOK, ERA_MD5, label)
        log = ROOT / "logs" / f"era2_repro_check_selfcheck_{datetime.now(timezone.utc):%Y%m%d}.log"
        log.parent.mkdir(exist_ok=True)
        log.write_text("\n".join(_lines) + "\n", encoding="utf-8")
        return rc

    tag = a.tag or a.block
    cache = Path(a.cache) if a.cache else DATA / "cache_era2" / a.block
    book = Path(a.book) if a.book else DATA / f"fade_book_era2_{a.block}.csv"
    rc = check(cache, book, None, f"block {tag}")
    if rc == 2:
        return rc                      # missing input: write no output or log
    text = "\n".join(_lines) + "\n"
    out = Path(a.out) if a.out else DATA / f"era2_repro_check_{tag}.txt"
    out.write_text(text, encoding="utf-8")
    log = Path(a.log) if a.log else (
        ROOT / "logs" / f"era2_repro_check_{tag}_{datetime.now(timezone.utc):%Y%m%d}.log")
    log.parent.mkdir(exist_ok=True)
    log.write_text(text, encoding="utf-8")
    return rc


if __name__ == "__main__":
    sys.exit(main())

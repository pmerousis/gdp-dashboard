#!/usr/bin/env python3
"""Check md5 hashes of the record's frozen files against a committed manifest.

Several documents quote md5 values and say old books were not edited. Existing
checks catch many changes, but not all of them: a single manifest check makes
an accidental edit of a frozen file visible. This check changes no rule, book,
threshold or ledger. The forward book and >=6% log are rebuilt each session
and are checked by forward_repro_check.py and fwd_log_check.py instead.

Decision rule, written before the first run (2026-12-23):
  Manifest `data/frozen_manifest.csv` (file,md5,bytes,note) lists the frozen
  files: data/fade_book_ext.csv, data/fade_book_oos.csv,
  data/fade_book_oos_clean.csv, data/sp500_symbols.csv and
  data/fade_trial_ledger.csv. For each manifest row:
    - file missing on disk -> MISMATCH;
    - md5 of the file as stored differs from the manifest -> MISMATCH;
    - all match -> MATCH, exit 0. Any mismatch -> exit 1, each printed.
  Missing manifest or an unreadable row -> exit 2. Every file on disk that
  matches the manifest is reported with its md5 and size.
  The manifest is refreshed only by a labelled commit (`--write` writes the
  current hashes; run it only when an owner decision or a documented rebuild
  legitimately changes a listed file, and commit the manifest with that
  change).

Outputs: data/frozen_manifest.txt; copy in logs/frozen_manifest_1223.log.

Usage:
    python3 frozen_manifest.py            # check
    python3 frozen_manifest.py --write    # write a new manifest from disk
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
MANIFEST = DATA / "frozen_manifest.csv"
OUT = DATA / "frozen_manifest.txt"
LOG = ROOT / "logs" / "frozen_manifest_1223.log"
FROZEN = [
    ("data/fade_book_ext.csv", "in-sample book, never edited by hand"),
    ("data/fade_book_oos.csv", "first era book, raw"),
    ("data/fade_book_oos_clean.csv", "first era book, clean adjusted"),
    ("data/sp500_symbols.csv", "pinned rebuild universe"),
    ("data/fade_trial_ledger.csv", "trial ledger; owner edits only"),
]


def md5_of(path: Path) -> tuple[str, int]:
    h = hashlib.md5()
    size = 0
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def write_manifest() -> int:
    rows = []
    for rel, note in FROZEN:
        path = ROOT / rel
        if not path.exists():
            print(f"missing: {rel}")
            return 2
        digest, size = md5_of(path)
        rows.append({"file": rel, "md5": digest, "bytes": size, "note": note})
    with MANIFEST.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=["file", "md5", "bytes", "note"])
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {MANIFEST.relative_to(ROOT)} ({len(rows)} files)")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--write", action="store_true",
                    help="write a new manifest from the files on disk")
    a = ap.parse_args(argv)
    if a.write:
        return write_manifest()
    if not MANIFEST.exists():
        print(f"missing: {MANIFEST.relative_to(ROOT)}")
        return 2
    try:
        with MANIFEST.open(newline="", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
    except OSError as exc:
        print(f"cannot read manifest: {exc}")
        return 2
    if not rows:
        print("manifest is empty")
        return 2
    lines: list[str] = ["Frozen record manifest check (rule written 2026-12-23)",
                        f"manifest: {MANIFEST.relative_to(ROOT)}, "
                        f"{len(rows)} files"]
    mismatches = 0
    for r in rows:
        rel = r["file"]
        path = ROOT / rel
        if not path.exists():
            lines.append(f"  MISSING   {rel} (manifest md5 {r['md5']})")
            mismatches += 1
            continue
        digest, size = md5_of(path)
        if digest != r["md5"]:
            lines.append(f"  MISMATCH  {rel}: manifest {r['md5']} "
                         f"({r['bytes']} bytes), disk {digest} ({size} bytes)")
            mismatches += 1
        else:
            lines.append(f"  ok        {rel}: md5 {digest} ({size} bytes)")
    lines.append("")
    if mismatches:
        lines.append(f"VERDICT: MISMATCH - {mismatches} frozen file(s) do not "
                     "match the manifest; do not proceed until explained")
        rc = 1
    else:
        lines.append(f"VERDICT: MATCH - all {len(rows)} frozen files match the "
                     "manifest; no rule, book or ledger changed")
        rc = 0
    text = "\n".join(lines) + "\n"
    print(text, end="")
    OUT.write_text(text, encoding="utf-8")
    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text(text, encoding="utf-8")
    return rc


if __name__ == "__main__":
    sys.exit(main())

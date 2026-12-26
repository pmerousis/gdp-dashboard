#!/usr/bin/env python3
"""Build the forward cache and forward book with a complete daily baseline.

`fade_oos_pull.build` makes the daily volume baseline inside the window from the
pulled bars plus `data/cache`, which ends 2026-11-02. A forward pull that starts
later leaves a hole in the 14-day mean daily volume, so RVOL (the top-20 ranking
variable) is scaled wrongly. This script takes the daily history from
`data/cache_ext` (the book's own feed, through 2026-11-24) and appends the daily
rows of the new 5-minute bars; 5m comes only from the new pull.

Sources:
    data/pm_fwd/5m/{SYM}.json       Polygon RTH bars, window 2026-11-25 .. 2026-12-17
                                     (written by forward_pull.py --fetch)
    data/cache_ext/1d_*.json        daily history through 2026-11-24 (same feed)
    data/cache_ext/5m_*.json        used when a symbol has no forward bars

Outputs:
    data/cache_fwd/                 the pipeline cache the forward run reads
    data/fade_book_fwd.csv          with --run, through fade_book_ext.build

The universe for --run is pinned to data/sp500_symbols.csv, as in the book's
reproducibility check. No rule, threshold or old file is changed.

Owner decision 1 (2026-12-26): no trades on declared 1 pm early closes, from
2026-12-24 onward. --run drops any forward row on a declared early close on or
after 2026-12-24 (early_close_check.ENFORCED_FROM) before the book is kept.
The disclosed 2026-11-27 rows are not edited. early_close_check.py stays the
guard.

Usage:
    python3 forward_pull.py --fetch --start 2026-11-25 --end 2026-12-18
    python3 forward_cache.py --build
    python3 forward_cache.py --run

Exit codes:
    0 ok
    1 nothing to build or the build failed
    2 missing input (no forward pull, or the book has no candidates)
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
NY = ZoneInfo("America/New_York")
PULL = DATA / "pm_fwd" / "5m"
BASE = DATA / "cache_ext"
OUT = DATA / "cache_fwd"
BOOK = DATA / "fade_book_fwd.csv"


def build() -> int:
    import fade_book_ext as fbe

    names = [p.stem.split("_", 1)[1] for p in sorted(BASE.glob("1d_*.json"))]
    if not names:
        print("data/cache_ext has no 1d files", file=sys.stderr)
        return 2
    if not PULL.exists() or not any(PULL.glob("*.json")):
        print("data/pm_fwd/5m is empty; run the fetch first", file=sys.stderr)
        return 2
    OUT.mkdir(parents=True, exist_ok=True)
    written = copied = 0
    for name in names:
        symbol = "_" + name[1:] if name.startswith("_") else name
        src = PULL / f"{symbol.replace('^', '_').replace('/', '_')}.json"
        target_5m = OUT / f"5m_{name}.json"
        target_1d = OUT / f"1d_{name}.json"
        base_1d = BASE / f"1d_{name}.json"
        if not src.exists():
            # No forward pull for this ticker (an index or a name without bars):
            # keep an empty 5m and the book-feed daily file so nothing ranks it.
            if not target_1d.exists():
                target_1d.write_text(base_1d.read_text())
                copied += 1
            continue
        bars = json.loads(src.read_text())["bars"]
        if not bars:
            continue
        payload = {k: [b[k] for b in bars] for k in ("t", "o", "h", "l", "c", "v")}
        payload["t"] = [t // 1000 for t in payload["t"]]
        target_5m.write_text(json.dumps(payload))

        new_days = fbe.daily_rows(bars)
        first = datetime.fromtimestamp(bars[0]["t"] / 1000, NY).date()
        old = json.loads(base_1d.read_text())
        keep = [i for i, t in enumerate(old["t"])
                if datetime.fromtimestamp(t, NY).date() < first]
        merged = {k: [old[k][i] for i in keep] + [r[k] for r in new_days]
                  for k in ("t", "o", "h", "l", "c", "v")}
        target_1d.write_text(json.dumps(merged))
        written += 1
    print(f"cache_fwd: {written} symbols written, {copied} without forward bars "
          f"({written + copied} seen)")
    return 0 if written else 1


def filter_early_close_entries(path: Path) -> int:
    """Drop forward rows on declared early closes from 2026-12-24 onward.

    Owner decision 1 (2026-12-26). Returns the number of rows removed. The
    declared early-close calendar is early_close_check.EARLY_CLOSES.
    """
    import csv
    import early_close_check as ecc

    dates = {d for d in ecc.EARLY_CLOSES if d >= ecc.ENFORCED_FROM}
    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        header = reader.fieldnames
        rows = list(reader)
    keep = [r for r in rows if r["session"] not in dates]
    if len(keep) == len(rows):
        return 0
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=header, lineterminator="\n")
        w.writeheader()
        w.writerows(keep)
    return len(rows) - len(keep)


def run() -> int:
    import pandas as pd
    import entry_cost
    import fade_book_ext as fbe
    import top_volume as tv

    if not OUT.exists() or not any(OUT.glob("5m_*.json")):
        print("data/cache_fwd is empty; run --build", file=sys.stderr)
        return 2
    snap = pd.read_csv(tv.FALLBACK_LIST).fillna("").to_dict("records")
    entry_cost.load_universe = lambda path=None: snap
    fbe.EXT = OUT
    rc = fbe.build(None, str(BOOK))
    if rc != 0:
        return rc
    dropped = filter_early_close_entries(BOOK)
    if dropped:
        print(f"owner decision 1 (2026-12-26): removed {dropped} forward row(s) on a "
              "declared early close from 2026-12-24 onward")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--build", action="store_true", help="write data/cache_fwd")
    ap.add_argument("--run", action="store_true", help="write data/fade_book_fwd.csv")
    a = ap.parse_args(argv)
    if a.build:
        return build()
    if a.run:
        return run()
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())

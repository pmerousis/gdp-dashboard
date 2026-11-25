#!/usr/bin/env python3
"""Fetch the November bars Polygon forgot to include, without clobbering the cache.

`pm_history.fetch` writes one file per symbol containing only the requested
window, so asking it for 6-10 November would replace each symbol's six-month
cache with four days. This script therefore points pm_history at a scratch
directory (`data/pm_new/`), fetches there, and then merges the new bars into
`data/pm_5m` and `data/pm_hist` by timestamp union, widening each file's
`from`/`to` metadata so `covered()` keeps working.

    python3 nov_pull.py --status        # what dates the cache actually has
    python3 nov_pull.py                 # fetch 6-10 Nov, then merge
    python3 nov_pull.py --merge         # merge an existing scratch pull only
    python3 nov_pull.py --start 2026-11-12 --end 2026-11-19 \
        --scratch data/pm_new18         # fetch 12-18 Nov into a separate scratch

The window is [START, END): END is exclusive. A different window needs its own
`--scratch` directory, otherwise `covered()` sees the old window as satisfied.

The window starts on 6 November because 174 symbols stopped at 6 November on
the original pull; re-fetching from there fills their 9 and 10 November too.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
PM5, PMH = DATA / "pm_5m", DATA / "pm_hist"
NEW5, NEWH = DATA / "pm_new" / "5m", DATA / "pm_new" / "hist"
NY = ZoneInfo("America/New_York")
# END is exclusive: 2026-11-12 covers the full 11 November session.
START, END = "2026-11-11", "2026-11-12"


def ms(day: str, hm: dtime = dtime(0, 0)) -> int:
    return int(datetime.combine(date.fromisoformat(day), hm, NY).timestamp() * 1000)


def fetch(rpm: float, start: str = START, end: str = END,
          new5: Path = NEW5, newh: Path = NEWH) -> int:
    import pm_history as ph
    import premarket_volume as pv

    ph.PM5, ph.PMH, ph.RPM = new5, newh, rpm
    new5.mkdir(parents=True, exist_ok=True)
    newh.mkdir(parents=True, exist_ok=True)
    key = pv.api_key()
    if not key:
        print("POLYGON_API_KEY is not set")
        return 1
    syms = ph.universe()
    print(f"fetching {len(syms)} symbols {start}..{end} at {rpm:.0f} rpm "
          f"into {new5.relative_to(ROOT)}", flush=True)
    # refresh=False so a restarted pull resumes: fetch() skips every symbol whose
    # scratch cache already covers the window.
    return ph.fetch(syms, ms(start, dtime(4, 0)), ms(end), key, refresh=False)


def merge_dir(new_dir: Path, old_dir: Path, label: str) -> dict[str, int]:
    stats = {"files": 0, "new_bars": 0, "lost": 0}
    if not new_dir.exists():
        print(f"{label}: no scratch directory")
        return stats
    for src in sorted(new_dir.glob("*.json")):
        new = json.loads(src.read_text())
        if not new.get("bars"):
            continue
        dst = old_dir / src.name
        old = json.loads(dst.read_text()) if dst.exists() else \
            {"from": new["from"], "to": new["to"], "bars": []}
        merged = {b["t"]: b for b in old.get("bars", [])}
        before = len(merged)
        added = 0
        for b in new["bars"]:
            if b["t"] not in merged:
                added += 1
            merged[b["t"]] = b
        bars = [merged[t] for t in sorted(merged)]
        if len(bars) < before:                      # never lose a bar
            stats["lost"] += 1
            continue
        out = {"from": min(old.get("from", new["from"]), new["from"]),
               "to": max(old.get("to", new["to"]), new["to"]), "bars": bars}
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(".tmp")
        tmp.write_text(json.dumps(out))
        tmp.replace(dst)
        stats["files"] += 1
        stats["new_bars"] += added
    print(f"{label}: merged {stats['files']} files, {stats['new_bars']} new bars, "
          f"{stats['lost']} refused (would have lost bars)")
    return stats


def coverage(directory: Path, label: str) -> list[tuple[str, int]]:
    per: dict[str, int] = {}
    for p in directory.glob("*.json"):
        try:
            bars = json.loads(p.read_text()).get("bars", [])
        except json.JSONDecodeError:
            continue
        if bars:
            d = datetime.fromtimestamp(bars[-1]["t"] / 1000, NY).date().isoformat()
            per[d] = per.get(d, 0) + 1
    last = sorted(per.items())[-4:]
    print(f"{label}: symbols by last bar date -> "
          + ", ".join(f"{d}:{n}" for d, n in last))
    return last


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--merge", action="store_true")
    ap.add_argument("--rpm", type=float, default=240.0)
    ap.add_argument("--start", default=START, help="first date, inclusive")
    ap.add_argument("--end", default=END, help="end date, exclusive")
    ap.add_argument("--scratch", type=str, default=str(NEW5.parent),
                    help="scratch root for the raw pull (default data/pm_new)")
    a = ap.parse_args(argv)
    if a.status:
        coverage(PM5, "pm_5m")
        coverage(PMH, "pm_hist")
        return 0
    scratch = Path(a.scratch).resolve()
    new5, newh = scratch / "5m", scratch / "hist"
    code = 0
    if not a.merge:
        code = fetch(a.rpm, a.start, a.end, new5, newh)
        if code not in (0, 2):          # 2 = some symbols failed; still merge
            return code
    merge_dir(new5, PM5, "pm_5m")
    merge_dir(newh, PMH, "pm_hist")
    coverage(PM5, "pm_5m")
    return 0 if code == 0 else 2


if __name__ == "__main__":
    sys.exit(main())

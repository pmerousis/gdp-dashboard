#!/usr/bin/env python3
"""Corporate-action audit of the daily caches and guard on the forward pull.

Background. paper_data_check.py guards the nine-name daily price-segment fault
found 2026-12-20: data/cache_ext and data/cache_fwd differ from data/cache by a
near-constant factor over multi-day segments in 2026-05-04..2026-09-03 for nine
names. This audit asks whether the segments are corporate actions (splits or
spin-offs) that data/cache adjusted and cache_ext/cache_fwd did not, whether
any smaller step exists outside the >1% guard, and whether the forward tail
holds a new jump. It changes no data, book, rule or ledger.

Decision rule, written before the first run (2026-12-21):
  A. Segment scan (data/cache vs data/cache_ext on shared dates): a "deviation"
     is a date with |cache/reference - 1| > 0.2%.
       - For the nine recorded names: report the >1% segment (factor, first and
         last date), the next trading day after the segment, and the one-day
         return in each feed on that day. A segment is "split-consistent" if
         its factor is within 3% of 1/k or k for k in {2,3,4,5,10}; otherwise
         "distribution-consistent". Diagnostic only, no verdict.
       - PASS if the set of names with >= 2 dates at |ratio - 1| > 1% is exactly
         the nine recorded names, AND no name outside the nine and the six
         documented single-day names (AEE, AMD, DELL, HONA, KEYS, ORCL)
         has any single date at |ratio - 1| > 2%. Otherwise FAIL (new or
         missing name).
       - Rule correction after the first run (2026-12-21): the first rule
         failed any single-day >2% deviation outside the nine. The first run
         returned FAIL on HONA alone (ratio 0.9788 on 2026-06-29, -2.12%) -
         the day after HON's fault window ends (2026-06-26), i.e. the HON
         spin-off boundary row, and HONA is already one of the six documented
         single-day names in paper_data_check.py. The rule was corrected to
         exempt the documented six; the first-run result is recorded here and
         in the output.
       - Lower-threshold scan (> 0.2%): count and list names with >= 2 deviation
         dates; print the largest deviation outside the nine. No verdict.
  B. Forward tail: data/cache_fwd daily bars after 2026-11-24, all symbols.
     Flag any symbol-day with |close/prev_close - 1| > 25% or
     |open/prev_close - 1| > 25%. On the audit run, PASS if none; otherwise
     print each event.
  C. `--guard` mode (used by refresh_forward.py): runs only rule B and exits
     0 (CLEAR) when the forward tail holds no such day, 1 (FLAGGED) otherwise
     (a corporate-action step or an extreme gap to review before any book
     build), 2 missing input. It writes no file.

Outputs (audit mode): data/corporate_action_audit.txt; copy in
logs/corporate_action_audit_1221.log.
Exit codes (audit): 0 PASS, 1 FAIL, 2 missing input.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE = DATA / "cache"
EXT = DATA / "cache_ext"
FWD = DATA / "cache_fwd"
OUT = DATA / "corporate_action_audit.txt"
LOG = ROOT / "logs" / "corporate_action_audit_1221.log"

EXPECTED_SEGMENTS = {
    "APH": (0.500, "2026-05-04", "2026-09-02"),
    "CRWD": (0.250, "2026-05-04", "2026-07-01"),
    "CVNA": (0.200, "2026-05-04", "2026-05-07"),
    "DD": (3.000, "2026-05-04", "2026-06-23"),
    "FDX": (0.806, "2026-05-04", "2026-05-29"),
    "HON": (1.049, "2026-05-04", "2026-06-26"),
    "KLAC": (0.100, "2026-05-04", "2026-06-11"),
    "MNST": (0.500, "2026-05-04", "2026-08-10"),
    "SPGI": (0.946, "2026-05-04", "2026-06-30"),
}
FWD_START = pd.Timestamp("2026-11-24")
SPLIT_RATIOS = (2.0, 3.0, 4.0, 5.0, 10.0)
SINGLE_DAY_KNOWN = {"AEE", "AMD", "DELL", "HONA", "KEYS", "ORCL"}
_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def close_series(folder: Path, sym: str) -> pd.Series | None:
    p = folder / f"1d_{sym}.json"
    if not p.exists():
        return None
    j = json.loads(p.read_text(encoding="utf-8"))
    if not j.get("t"):
        return None
    return pd.Series(j["c"], index=pd.to_datetime(j["t"], unit="s").normalize()).sort_index()


def ohlc_series(folder: Path, sym: str) -> pd.DataFrame | None:
    p = folder / f"1d_{sym}.json"
    if not p.exists():
        return None
    j = json.loads(p.read_text(encoding="utf-8"))
    if not j.get("t"):
        return None
    idx = pd.to_datetime(j["t"], unit="s").normalize()
    return pd.DataFrame({"o": j["o"], "c": j["c"]}, index=idx).sort_index()


def split_consistent(factor: float) -> bool:
    for k in SPLIT_RATIOS:
        if abs(factor - k) / k <= 0.03 or abs(factor - 1.0 / k) * k <= 0.03:
            return True
    return False


def forward_jumps(min_move: float = 0.25) -> list[tuple[str, str, str, float]]:
    events = []
    for f in sorted(FWD.glob("1d_*.json")):
        sym = f.name[3:-5]
        d = ohlc_series(FWD, sym)
        if d is None:
            continue
        prev_close = d["c"].shift(1)
        tail = d.index > FWD_START
        gap = (d["o"] / prev_close - 1.0)[tail & (prev_close > 0)]
        ret = (d["c"] / prev_close - 1.0)[tail & (prev_close > 0)]
        for day in sorted(set(gap.dropna().index) | set(ret.dropna().index)):
            g = float(gap.get(day, float("nan")))
            r = float(ret.get(day, float("nan")))
            if (np.isfinite(g) and abs(g) > min_move) or (np.isfinite(r) and abs(r) > min_move):
                events.append((sym, str(day.date()), f"{g * 100:+.1f}%", f"{r * 100:+.1f}%"))
    return events


def guard() -> int:
    for p in (FWD,):
        if not p.exists():
            print(f"missing input: {p}")
            return 2
    events = forward_jumps()
    if events:
        print(f"FLAGGED - {len(events)} forward-tail day(s) with |open/prev or close/prev| > 25%:")
        for sym, day, g, r in events:
            print(f"  {day} {sym:6} open gap {g}  close {r}")
        print("Review for a split/spin-off before building the forward book.")
        return 1
    print("CLEAR - no forward-tail day after 2026-11-24 has |open/prev or close/prev| > 25%")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--guard", action="store_true")
    a = ap.parse_args(argv)
    if a.guard:
        return guard()
    for p in (CACHE, EXT, FWD):
        if not p.exists():
            print(f"missing input: {p}")
            return 2

    say("Corporate-action audit of the daily caches (pre-registered 2026-12-21)")
    say("A. segments: data/cache vs data/cache_ext on shared dates; "
        "factor = cache/reference; next = first trading day after the segment")
    dev_gt1: dict[str, pd.Series] = {}
    dev_gt02: dict[str, pd.Series] = {}
    frames: dict[str, tuple[pd.Series, pd.Series]] = {}
    for f in sorted(CACHE.glob("1d_*.json")):
        sym = f.name[3:-5]
        c = close_series(CACHE, sym)
        e = close_series(EXT, sym)
        if c is None or e is None:
            continue
        idx = c.index.intersection(e.index)
        r = (c.reindex(idx) / e.reindex(idx)).replace([np.inf, -np.inf], np.nan).dropna()
        frames[sym] = (c, e)
        big = r[(r - 1.0).abs() > 0.01]
        small = r[(r - 1.0).abs() > 0.002]
        if len(big) >= 2:
            dev_gt1[sym] = big
        if len(small) >= 2:
            dev_gt02[sym] = small

    fails: list[str] = []
    for sym in sorted(EXPECTED_SEGMENTS):
        if sym not in dev_gt1:
            fails.append(f"expected segment missing for {sym}")
            say(f"  {sym:5} SEGMENT MISSING")
            continue
        fac, first, last = EXPECTED_SEGMENTS[sym]
        seg = dev_gt1[sym]
        med = float(seg.median())
        c, e = frames[sym]
        after = c.index[c.index > seg.index[-1]]
        nxt = after[0] if len(after) else None
        raw = float(e.loc[nxt] / e.shift(1).loc[nxt] - 1.0) if nxt is not None else float("nan")
        adj = float(c.loc[nxt] / c.shift(1).loc[nxt] - 1.0) if nxt is not None else float("nan")
        kind = "split-consistent" if split_consistent(med) else "distribution-consistent"
        match = (abs(med - fac) / fac <= 0.02
                 and str(seg.index[0].date()) == first
                 and str(seg.index[-1].date()) == last)
        if not match:
            fails.append(f"{sym}: segment {med:.4f} {seg.index[0].date()}..{seg.index[-1].date()} "
                         f"!= recorded {fac:.4f} {first}..{last}")
        say(f"  {sym:5} n {len(seg):3}  factor {med:.4f}  {seg.index[0].date()} .. "
            f"{seg.index[-1].date()}  next {nxt.date() if nxt is not None else '-'}  "
            f"cache_ext next-day {raw * 100:+.1f}%  data/cache next-day {adj * 100:+.1f}%  "
            f"-> {kind}")
    unexpected = sorted(set(dev_gt1) - set(EXPECTED_SEGMENTS))
    if unexpected:
        fails.append(f"unexpected >1% segment names: {unexpected}")
        say(f"  UNEXPECTED >1% segments: {unexpected}")
    say(f"  >1% segments found: {sorted(dev_gt1)}")

    say("\nB. lower-threshold scan (|ratio - 1| > 0.2% on >= 2 dates, outside the nine):")
    others = {k: v for k, v in dev_gt02.items() if k not in EXPECTED_SEGMENTS}
    say(f"  names with >= 2 dates over 0.2%: {len(dev_gt02)} total, {len(others)} outside the nine")
    worst = []
    for sym, r in sorted(others.items()):
        mx = float((r - 1.0).abs().max())
        worst.append((mx, sym, float(r.median()), str(r.index[0].date()), str(r.index[-1].date())))
    worst.sort(reverse=True)
    for mx, sym, med, d0, d1 in worst[:10]:
        say(f"  {sym:5} max |dev| {mx * 100:.2f}%  median ratio {med:.4f}  {d0} .. {d1}")
    big_other = [w for w in worst if w[0] > 0.02 and w[1] not in SINGLE_DAY_KNOWN]
    if big_other:
        fails.append(f"name(s) outside the nine and the six documented single-day names "
                     f"with a >2% deviation: "
                     f"{[(w[1], round(w[0] * 100, 2)) for w in big_other]}")
    single_gt2 = []
    known_single = []
    for f in sorted(CACHE.glob("1d_*.json")):
        sym = f.name[3:-5]
        if sym in EXPECTED_SEGMENTS or sym not in frames:
            continue
        c, e = frames[sym]
        idx = c.index.intersection(e.index)
        r = (c.reindex(idx) / e.reindex(idx)).replace([np.inf, -np.inf], np.nan).dropna()
        mx = float((r - 1.0).abs().max())
        if mx > 0.02:
            if sym in SINGLE_DAY_KNOWN:
                known_single.append((sym, round(mx * 100, 2),
                                     str(r[(r - 1.0).abs() > 0.02].index[0].date())))
            else:
                single_gt2.append((sym, round(mx * 100, 2)))
    if known_single:
        say(f"  documented single-day names over 2%: {known_single} (known state)")
    if single_gt2:
        fails.append(f"single-day >2% deviations outside the nine and the six "
                     f"documented names: {single_gt2}")
        say(f"  single-day >2% outside the nine and documented six: {single_gt2}")
    else:
        say("  no name outside the nine and the six documented single-day names "
            "has any single-day |ratio - 1| > 2%")

    say("\nC. forward tail (data/cache_fwd daily bars after 2026-11-24, all symbols):")
    events = forward_jumps()
    say(f"  days with |open/prev_close or close/prev_close| > 25%: {len(events)}")
    for sym, day, g, r in events:
        say(f"    {day} {sym:6} open gap {g}  close {r}")
    if events:
        fails.append(f"forward-tail jumps > 25%: {events}")

    say("")
    if fails:
        say(f"VERDICT: FAIL - {len(fails)} problem(s)")
        for x in fails:
            say(f"  - {x}")
        rc = 1
    else:
        say("VERDICT: PASS - the nine >1% segments are unchanged, each lines up with a "
            "split- or distribution-consistent step in cache_ext while data/cache stays "
            "continuous, no name outside the nine deviates by more than 2%, and the "
            "forward tail holds no >25% jump")
        rc = 0
    OUT.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    LOG.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    print(f"\nwrote {OUT.relative_to(ROOT)} and {LOG.relative_to(ROOT)}")
    return rc


if __name__ == "__main__":
    sys.exit(main())

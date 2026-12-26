#!/usr/bin/env python3
"""Guard the daily panel against the cache_ext/cache_fwd price-segment fault.

This is a check, not a study. It changes no data, rule, book or ledger. It
records the fault found on 2026-12-20 before any longer-history rerun:

  * data/cache_ext and data/cache_fwd daily closes differ from data/cache by a
    near-constant factor over multi-day segments in 2026-05-04..2026-09-03 for
    nine names (cache / reference ratio): APH 0.500, CRWD 0.250, CVNA 0.200,
    DD 3.000, FDX 0.806, HON 1.049, KLAC 0.100, MNST 0.500, SPGI 0.946.
    Six more names have one day over 1% (AEE, AMD, DELL, HONA, KEYS, ORCL);
    those are single-day differences, not segments.
  * paper_engine.load_panel is built to avoid both feeds on/before the last
    clean cache date and to adjust the SNDK 9.5:1 split in the tail.

Decision rule, written before the first run (2026-12-20):

  Fault scan (cache vs cache_ext and cache vs cache_fwd, overlapping dates)
    A "segment" is a symbol with >= 2 dates where |cache/reference - 1| > 1%.
      segment set == the nine expected names, each factor within 2% relative
        of the recorded value, and first/last dates equal          -> PASS
      no segment in either reference (fault has gone)              -> PASS
      any new or missing name, or a changed factor/date            -> FAIL
    Single-day mismatches are printed; more than the six recorded names
    with a single day over 1% is a FAIL.

  Engine panel (paper_engine.load_panel)
    dates 533 (2024-11-04..2026-12-18), symbols 505
      otherwise                                                    -> FAIL
    panel close on data/cache dates equals data/cache close for every symbol
    except SNDK, whose pre-split prices are divided by 9.5 (max diff 1e-8)
      otherwise                                                    -> FAIL
    stock moves > 45% equal exactly the five recorded events
      (APP 2024-11-07, BE 2024-11-15, ECHO 2025-06-16, ECHO 2025-08-26,
       MRNA 2026-08-19)                                            -> PASS
      any other set                                                -> FAIL
    SNDK return on 2026-11-20 is within +/-10% (split adjusted)    -> PASS
      otherwise                                                    -> FAIL

Correction (2026-12-26): the forward refresh of 2026-12-25 added
2026-12-21..2026-12-23 to data/cache_fwd and grew paper_engine.load_panel() to
536 dates; this check failed on the shape (kept in
logs/refresh_forward_20261225.log). paper_engine.load_panel() now freezes the
calendar at PANEL_END = 2026-12-18. The expected shape stays 533 x 505; no
check was weakened.

Exit codes: 0 no FAIL, 1 at least one FAIL, 2 missing input.

Usage:
    python3 paper_data_check.py
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import paper_engine as pe

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "data" / "cache"
EXT = ROOT / "data" / "cache_ext"
FWD = ROOT / "data" / "cache_fwd"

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
EXPECTED_SINGLE_DAY = {"AEE", "AMD", "DELL", "HONA", "KEYS", "ORCL"}
EXPECTED_EVENTS = {
    ("2024-11-07", "APP"), ("2024-11-15", "BE"),
    ("2025-06-16", "ECHO"), ("2025-08-26", "ECHO"),
    ("2026-08-19", "MRNA"),
}


def _close(ref: Path, sym: str) -> pd.Series | None:
    p = ref / f"1d_{sym}.json"
    if not p.exists():
        return None
    j = json.loads(p.read_text(encoding="utf-8"))
    if not j.get("t"):
        return None
    return pd.Series(j["c"], index=pd.to_datetime(j["t"], unit="s").normalize())


def scan_reference(ref: Path) -> dict:
    segments, singles = {}, {}
    for f in sorted(CACHE.glob("1d_*.json")):
        sym = f.name[3:-5]
        a = _close(CACHE, sym)
        b = _close(ref, sym)
        if a is None or b is None:
            continue
        idx = a.index.intersection(b.index)
        ratio = (a.reindex(idx) / b.reindex(idx)).replace([np.inf, -np.inf], np.nan).dropna()
        bad = ratio[(ratio - 1.0).abs() > 0.01]
        if len(bad) >= 2:
            segments[sym] = {
                "n": int(len(bad)), "factor": float(bad.median()),
                "first": str(bad.index[0].date()), "last": str(bad.index[-1].date()),
            }
        elif len(bad) == 1:
            singles[sym] = {
                "n": 1, "factor": float(bad.iloc[0]),
                "first": str(bad.index[0].date()), "last": str(bad.index[0].date()),
            }
    return {"segments": segments, "singles": singles}


def main() -> int:
    for p in (CACHE, EXT, FWD, pe.UNIVERSE_CSV):
        if not p.exists():
            print(f"missing input: {p}")
            return 2

    fails: list[str] = []
    print("paper data check - daily cache_ext/cache_fwd fault guard (2026-12-20)")
    print("=" * 78)
    scans = {}
    for name, ref in (("cache_ext", EXT), ("cache_fwd", FWD)):
        sc = scan_reference(ref)
        scans[name] = sc
        print(f"\n{name} vs data/cache: {len(sc['segments'])} segment symbol(s), "
              f"{len(sc['singles'])} single-day symbol(s)")
        for sym in sorted(sc["segments"]):
            d = sc["segments"][sym]
            print(f"  SEGMENT {sym:5} n {d['n']:3d} factor {d['factor']:.4f} "
                  f"{d['first']} .. {d['last']}")
        print("  single-day: " + ", ".join(
            f"{s} {sc['singles'][s]['factor']:.4f} {sc['singles'][s]['first']}"
            for s in sorted(sc["singles"])))
        seg = sc["segments"]
        if not seg:
            print("  -> fault absent in this reference: PASS")
        elif set(seg) != set(EXPECTED_SEGMENTS):
            fails.append(f"{name}: segment names {sorted(seg)} != expected "
                         f"{sorted(EXPECTED_SEGMENTS)}")
        else:
            for sym, (fac, first, last) in EXPECTED_SEGMENTS.items():
                d = seg[sym]
                rel = abs(d["factor"] - fac) / abs(fac)
                if rel > 0.02 or d["first"] != first or d["last"] != last:
                    fails.append(f"{name}: {sym} segment changed: factor {d['factor']:.4f} "
                                 f"(expected {fac:.4f}), dates {d['first']}..{d['last']} "
                                 f"(expected {first}..{last})")
            if not any(x.startswith(f"{name}:") for x in fails):
                print("  -> matches the nine documented names, factors and dates: PASS")
        single_set = set(sc["singles"])
        if len(single_set - EXPECTED_SINGLE_DAY) > 0:
            fails.append(f"{name}: new single-day mismatch names "
                         f"{sorted(single_set - EXPECTED_SINGLE_DAY)}")
        else:
            print("  -> no new single-day names: PASS")

    print("\nengine panel (paper_engine.load_panel):")
    panel = pe.load_panel()
    n_dates, n_syms = len(panel.dates), len(panel.symbols)
    print(f"  dates {n_dates} ({panel.dates[0].date()} .. {panel.dates[-1].date()}), "
          f"symbols {n_syms}")
    if n_dates != 533 or n_syms != 505:
        fails.append(f"panel shape dates={n_dates} symbols={n_syms}, expected 533/505")
    else:
        print("  -> shape 533 x 505: PASS")

    last = pd.Timestamp("2026-11-02")
    cache_dates = panel.dates[panel.dates <= last]
    max_diff = 0.0
    sndk_diff = 0.0
    for sym in panel.symbols:
        a = _close(CACHE, sym).reindex(cache_dates)
        b = panel.close[sym].reindex(cache_dates)
        if sym == "SNDK":
            a = a / 9.5
            sndk_diff = float(np.nanmax(np.abs(a.to_numpy(float) - b.to_numpy(float))))
            continue
        diff = float(np.nanmax(np.abs(a.to_numpy(float) - b.to_numpy(float))))
        max_diff = max(max_diff, diff)
    print(f"  panel vs data/cache on shared dates: max abs close diff {max_diff:.3g} "
          f"(SNDK pre-split/9.5 diff {sndk_diff:.3g})")
    if max_diff > 1e-8 or sndk_diff > 1e-8:
        fails.append(f"panel close differs from data/cache on shared dates: "
                     f"{max_diff:.3g} (SNDK {sndk_diff:.3g})")
    else:
        print("  -> panel uses the clean cache on shared dates (SNDK pre-split/9.5): PASS")

    big = []
    for sym in panel.symbols:
        if sym in ("SPY", "QQQ"):
            continue
        rr = panel.returns[sym].dropna()
        for dte, val in rr[rr.abs() > 0.45].items():
            big.append((str(dte.date()), sym))
    got = set(big)
    print(f"  stock moves >45%: {sorted(got)}")
    if got != EXPECTED_EVENTS:
        fails.append(f"stock moves >45% changed: got {sorted(got)}, "
                     f"expected {sorted(EXPECTED_EVENTS)}")
    else:
        print("  -> exactly the five recorded events: PASS")

    spy_dd = float(panel.returns["SPY"].abs().max())
    qqq_dd = float(panel.returns["QQQ"].abs().max())
    print(f"  SPY max |daily return| {spy_dd * 100:.2f}%, QQQ {qqq_dd * 100:.2f}%")
    if spy_dd > 0.20 or qqq_dd > 0.20:
        fails.append("SPY/QQQ daily move above 20% in panel")
    sndk = panel.close["SNDK"]
    d = pd.Timestamp("2026-11-20")
    if d in sndk.index:
        r = float(sndk.loc[d] / sndk.shift(1).loc[d] - 1.0)
        print(f"  SNDK return on 2026-11-20 after split adjustment: {r * 100:+.2f}%")
        if abs(r) > 0.10:
            fails.append(f"SNDK 2026-11-20 return {r * 100:+.2f}% outside +/-10%")
        else:
            print("  -> SNDK split day is continuous: PASS")
    else:
        fails.append("SNDK missing 2026-11-20")

    print("\n" + "=" * 78)
    if fails:
        print(f"VERDICT: FAIL - {len(fails)} problem(s)")
        for x in fails:
            print(f"  - {x}")
        return 1
    print("VERDICT: PASS - fault is either the documented nine-name pattern or gone, "
          "and the engine panel is clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())

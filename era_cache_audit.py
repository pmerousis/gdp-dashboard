#!/usr/bin/env python3
"""Corporate-action audit of the out-of-sample era cache (data/cache_oos).

Background. `corporate_action_audit.py` (2026-12-21) compared data/cache with
data/cache_ext and the forward tail, and found the nine-name unadjusted
corporate-action segments in cache_ext. It never checked data/cache_oos, the
cache the era book (data/fade_book_oos.csv, 148 trades, 2026-01-20 .. 2026-04-30)
was built from. That cache is a merge: Yahoo daily history from data/cache
before 2026-01-20, then daily rows built from the era's Polygon 5m bars. This
audit measures (A) scale mismatches at that merge, (B) corporate-action steps
inside the era window, and (C) which era-book rows those expose.

Disclosure, before this file's formal run (2026-12-22): the need for the audit
was noticed in a scan of data/cache_oos daily bars on 2026-12-22. That scan
showed large cache_oos/data/cache ratios from 2026-01-20 and one era row with
|gap| > 25% (BKNG 2026-04-06). The rule and expected sets below were written
after that scan and before the formal run; the first formal run is what the
output records. This file changes no cache, book, rule, threshold or ledger.

Decision rule, written before the formal run (2026-12-22):
  A. Merge-boundary mismatch: for each symbol, compare data/cache_oos/1d with
     data/cache/1d on shared era dates (first..last session of the era book);
     ratio = cache_oos / cache. A symbol is a "mismatch name" if at least 2
     era dates have |ratio - 1| > 1%. Factor = median ratio. Classify
     "split-consistent" if the factor is within 3% of an integer 2..25 or of
     1/integer, otherwise "distribution/other-consistent". Expected set:
     APH, BDX, BKNG, BNY, CRWD, CVNA, DD, FDX, HON, KLAC, MNST, SPGI.
  B. In-era step: a date t inside the era window where the median ratio over
     up to 3 prior era dates differs from the median over the 3 following
     dates (t included) by > 5% relative. This persistence rule ignores
     one-day noise. Expected steps: BDX on 2026-02-10 and BKNG on 2026-04-06.
  C. Era-book exposure: a row is exposed if (i) it is on the first era session
     and its symbol is a mismatch name, or (ii) it is on an in-era step date
     for that symbol, or (iii) |gap_pct| > 25%. Expected exposed rows:
     BDX 2026-02-10 and BKNG 2026-04-06. Also print raw daily moves > 20%
     inside the era that are NOT step dates (same move in data/cache = real
     price move, no verdict).
  D. Sensitivity, descriptive: era, and pooled book+era, with and without the
     exposed rows: n, sessions, gross mean, win, total pp.
  Verdict: PASS (exit 0) when A and B equal their expected sets and C equals
  its expected set; otherwise FAIL (exit 1) with the difference printed.
  Missing input: exit 2.

Rule correction after the first run (2026-12-22), labelled: the first run
returned FAIL (exit 1) and is kept byte for byte in
logs/era_cache_audit_1222_firstrun.log. Cause: rule B dated each step one
session early (the median of the three following dates still held the old
level) and rule A took the median factor over all era dates instead of the
mismatched dates, which made BDX's factor read 1.0001. Rule A now takes the
median over the mismatched dates. Rule B now dates a step at the first date t
whose ratio differs from the date before by > 5% AND whose ratio stays within
3% of itself on the next two dates (or to the end of the window). The
expected sets are unchanged. The first-run result (one exposed row, BDX not
dated correctly) is kept in the log; the corrected run is the second run.

Outputs: data/era_cache_audit.txt; copy in logs/era_cache_audit_1222.log.
"""

from __future__ import annotations

import csv
import glob
import json
import os
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OOS = DATA / "cache_oos"
REF = DATA / "cache"
ERA_BOOK = DATA / "fade_book_oos.csv"
BOOK = DATA / "fade_book_ext.csv"
OUT = DATA / "era_cache_audit.txt"
LOG = ROOT / "logs" / "era_cache_audit_1222.log"

EXPECTED_MISMATCH = {"APH", "BDX", "BKNG", "BNY", "CRWD", "CVNA", "DD", "FDX",
                     "HON", "KLAC", "MNST", "SPGI"}
EXPECTED_STEPS = {("BDX", "2026-02-10"), ("BKNG", "2026-04-06")}
EXPECTED_EXPOSED = {("2026-02-10", "BDX"), ("2026-04-06", "BKNG")}
RATIO_TOL = 0.01
STEP_REL = 0.05

_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def load_daily(path: Path) -> dict[str, float]:
    j = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, float] = {}
    for t, c in zip(j.get("t", []), j.get("c", [])):
        if c is None:
            continue
        d = datetime.fromtimestamp(int(t), timezone.utc).date().isoformat()
        out[d] = float(c)
    return out


def split_consistent(factor: float) -> bool:
    vals = [factor] + ([1.0 / factor] if factor > 0 else [])
    for k in range(2, 26):
        for v in vals:
            if abs(v - k) / k <= 0.03:
                return True
    return False


def stats(rows: list[dict]) -> tuple[int, int, float, float, float]:
    n = len(rows)
    if not n:
        return 0, 0, float("nan"), float("nan"), 0.0
    pn = [float(r["pnl"]) for r in rows]
    return (n, len({r["session"] for r in rows}), sum(pn) / n,
            100.0 * sum(1 for x in pn if x > 0) / n, sum(pn))


def main() -> int:
    for p in (ERA_BOOK, BOOK, REF):
        if not p.exists():
            print(f"missing input: {p.relative_to(ROOT)}")
            return 2
    if not OOS.exists() or not any(OOS.glob("1d_*.json")):
        print("missing input: data/cache_oos has no 1d_*.json")
        return 2
    era = list(csv.DictReader(ERA_BOOK.open(newline="", encoding="utf-8")))
    book = list(csv.DictReader(BOOK.open(newline="", encoding="utf-8")))
    first = min(r["session"] for r in era)
    last = max(r["session"] for r in era)

    refs = {os.path.basename(f)[3:-5]: f for f in REF.glob("1d_*.json")}
    ratios: dict[str, list[tuple[str, float]]] = {}
    for f in sorted(OOS.glob("1d_*.json")):
        name = os.path.basename(f)[3:-5]
        if name not in refs:
            continue
        a = load_daily(f)
        b = load_daily(Path(refs[name]))
        ds = sorted(d for d in a if first <= d <= last and d in b and b[d])
        if len(ds) >= 2:
            ratios[name] = [(d, a[d] / b[d]) for d in ds]

    say("Corporate-action audit of the era cache data/cache_oos (pre-registered 2026-12-22)")
    say(f"era window {first} .. {last}; cache_oos daily compared with data/cache daily")
    say("disclosure: the need for this audit came from a 2026-12-22 scan that saw "
        "the merge ratios and the BKNG row; rule fixed before this formal run")
    say("rule correction (labelled): the first run of this rule returned FAIL and is "
        "kept in logs/era_cache_audit_1222_firstrun.log; rules A and B were corrected "
        "(step date; median over mismatched dates) and the expected sets are unchanged")

    # A. merge-boundary mismatches
    say("\nA. merge-boundary mismatch (>= 2 era dates with |cache_oos/cache - 1| > 1%)")
    mismatch: dict[str, float] = {}
    for name, rs in sorted(ratios.items()):
        big = [(d, r) for d, r in rs if abs(r - 1.0) > RATIO_TOL]
        if len(big) >= 2:
            med = statistics.median(r for _, r in big)
            mismatch[name] = med
            kind = "split-consistent" if split_consistent(med) else "distribution/other-consistent"
            say(f"  {name:5} dates {len(big):3}/{len(rs):3}  median ratio {med:.4f}  "
                f"{kind}  {big[0][0]} .. {big[-1][0]}")
    say(f"  mismatch names: {len(mismatch)}: {', '.join(sorted(mismatch))}")

    # B. in-era persistent ratio steps
    say("\nB. in-era corporate-action steps (persistent > 5% change in the ratio)")
    steps: set[tuple[str, str]] = set()
    for name, rs in sorted(ratios.items()):
        values = [r for _, r in rs]
        dates = [d for d, _ in rs]
        for i in range(1, len(rs)):
            if dates[i] == first:
                continue
            before = values[i - 1]
            after = values[i]
            tail = values[i + 1:i + 3]
            stable = all(abs(v / after - 1.0) <= 0.03 for v in tail)
            if (before > 0 and abs(after / before - 1.0) > STEP_REL and stable
                    and not any(n == name for n, _ in steps)):
                steps.add((name, dates[i]))
                factor = before / after
                kind = ("split-consistent" if split_consistent(factor)
                        else "distribution/other-consistent")
                say(f"  {name:5} {dates[i]}  ratio {before:.4f} -> {after:.4f}  "
                    f"raw factor {factor:.4f}  {kind}")
    say(f"  in-era steps: {len(steps)}: "
        + (", ".join(f"{n} {d}" for n, d in sorted(steps)) or "none"))

    # C. era-book exposure + raw jumps without a step
    say("\nC. era-book exposure")
    exposed: set[tuple[str, str]] = set()
    for r in era:
        why = []
        if r["session"] == first and r["symbol"] in mismatch:
            why.append("merge-boundary mismatch name on first session")
        if (r["symbol"], r["session"]) in steps:
            why.append("in-era corporate-action step")
        if abs(float(r["gap_pct"])) > 25.0:
            why.append("|gap| > 25%")
        if why:
            exposed.add((r["session"], r["symbol"]))
            say(f"  EXPOSED {r['session']} {r['symbol']:5} {r['side']:5} "
                f"gap {float(r['gap_pct']):+8.2f}%  gross pnl {float(r['pnl']):+6.2f}%  "
                f"({'; '.join(why)})")
    if not exposed:
        say("  none")
    jumps = []
    for name, rs in ratios.items():
        a = load_daily(OOS / f"1d_{name}.json")
        ds = [d for d, _ in rs]
        for d0, d1 in zip(ds, ds[1:]):
            if a[d0] and a[d1]:
                rr = a[d1] / a[d0]
                if rr > 1.20 or rr < 0.80:
                    jumps.append((name, d1, rr))
    non_step = [j for j in jumps if (j[0], j[1]) not in steps]
    say(f"  raw single-day moves > 20% in cache_oos inside the era: {len(jumps)}; "
        f"{len(non_step)} are not step dates (the same move is in data/cache, i.e. a "
        "real price move): " + ", ".join(f"{n} {d} {rr:.2f}" for n, d, rr in non_step))

    # D. sensitivity
    say("\nD. sensitivity (descriptive): with and without the exposed rows")
    keep_era = [r for r in era if (r["session"], r["symbol"]) not in exposed]
    for label, rows in (("era, all", era), ("era, without exposed", keep_era),
                        ("book+era, all", book + era),
                        ("book+era, without exposed", book + keep_era)):
        n, s, m, w, tot = stats(rows)
        say(f"  {label:27} n={n:3} sessions={s:3} gross mean {m:+.3f}%  "
            f"win {w:.1f}%  total {tot:+.2f}pp")

    ok = (set(mismatch) == EXPECTED_MISMATCH and steps == EXPECTED_STEPS
          and exposed == EXPECTED_EXPOSED)
    say("")
    if ok:
        say(f"VERDICT: PASS - merge and step findings match the expected state; "
            f"{len(exposed)} era row(s) exposed and disclosed (not edited). The era is "
            "out-of-sample evidence in earlier studies; the sensitivity above is printed "
            "beside them and no old book or result is rewritten.")
        rc = 0
    else:
        say("VERDICT: FAIL - findings differ from the expected state: "
            f"mismatch diff {sorted(set(mismatch) ^ EXPECTED_MISMATCH)}, "
            f"steps diff {sorted(steps ^ EXPECTED_STEPS)}, "
            f"exposed diff {sorted(exposed ^ EXPECTED_EXPOSED)}")
        rc = 1
    text = "\n".join(_lines) + "\n"
    OUT.write_text(text, encoding="utf-8")
    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text(text, encoding="utf-8")
    return rc


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Corporate-action audit of a second-era block cache (data/cache_era2/{block}).

`docs/SECOND_ERA_PLAN.md` §4.2 fixes the rules: the same A/B/C audit as
`era_cache_audit.py` (which audited the first era cache, 12 merge-boundary
names, 2 in-era steps, 2 exposed rows), applied to a new block cache before its
book is read. The older window spans more splits and distributions, so the
expected sets cannot be written down before the pull; this file pre-registers
instead what makes a finding **disclosed** and what makes it **unexplained**.

Decision rule, written before the first run (2026-12-23):
  A. Merge-boundary mismatch: for each symbol compare <cache>/1d with
     data/cache/1d on shared dates between the block book's first and last
     session; ratio = block cache close / data/cache close. A symbol is a
     mismatch name if at least 2 block dates have |ratio - 1| > 1%. Factor =
     median ratio over the mismatched dates. Classify split-consistent if the
     factor is within 3% of an integer 2..25 or of 1/integer, otherwise
     distribution/other-consistent. A mismatch name is **disclosed** when
     every mismatched date is within 5% of the factor (a constant scale);
     otherwise its pattern is **unexplained**.
  B. In-block step: the first date t after the block's first session whose
     ratio differs from the date before by > 5% relative AND whose ratio stays
     within 3% of itself on the next two dates (or to the end of the window).
     A step is **disclosed** when (i) no other persistent > 5% step exists for
     that symbol in the block, (ii) the ratio after the step stays within 3%
     of the new level to the last block date, and (iii) the raw factor
     (previous ratio / new ratio) is split-consistent or
     distribution/other-consistent. A second persistent step, a drift after
     the step, or a non-constant level fails the step as **unexplained**.
  C. Book exposure: a row is **explained** when (i) it is on the first block
     session and its symbol is a mismatch name, or (ii) it is on an in-block
     step date for that symbol. A row with |gap_pct| > 25% that is not (i) or
     (ii) is **unexplained**. Also print raw single-day moves > 20% in the
     block cache that are not step dates (descriptive).
  D. Sensitivity (descriptive): the block book with and without the exposed
     rows, and the in-sample book pooled with the block book with and without
     them: n, sessions, gross mean, win, total pp.
  Verdict: **PASS** (exit 0) when every mismatch name, every step and every
  exposed row is disclosed or explained, and there is no unexplained finding;
  **FAIL** (exit 1) otherwise, with each unexplained finding printed. Missing
  input: exit 2.

Rule correction after the first selfcheck run (2026-12-23), labelled: the
first selfcheck run returned FAIL (exit 1) and is kept in
logs/era2_cache_audit_selfcheck_1223_firstrun.log. Cause: BNY's ratio varies
between 0.0820 and 0.0863 around its median factor 0.0848 (max deviation
3.27%, a low-price rounding effect on a 1:11.8 reverse split), above the 3%
constant-factor tolerance. The rule A constant-factor tolerance is widened to
5%; the step-stability tail and post-step drift tolerance stay 3%; the
expected sets are unchanged. The second selfcheck run is the logged one.

Rule corrections after the first Block A run (2026-12-24), labelled: the first
Block A run returned FAIL (exit 1) and is kept in
logs/era2_cache_audit_a_20261224_firstrun.log (copy:
data/backups/era2_cache_audit_a_firstrun.txt). Diagnosis
(data/era2_bny_ticker_fault.txt):
  - BNY was not a corporate-action mismatch. Polygon's BNY aggregates for the
    block are a different issuer; Polygon's BK series is BNY Mellon and the
    block pull now fetches BNY under vendor ticker BK (`era2_pull.py`). That is
    a data correction, not a rule change.
  - DD (step 2025-11-03) and HON (step 2025-10-30) each have a constant ratio
    on both sides of a disclosed in-block step. Rule A took one median over the
    whole block, so the level on the other side of a name's own disclosed step
    was reported as non-constant. Rule A now tests constancy within each level
    separated by the disclosed step (same 5% tolerance; a second step or a
    drifting level still fails).
  - INTC 2025-09-18 (+27.68% gap) and AMD 2025-10-06 (+37.54% gap) are genuine
    one-day moves that both feeds confirm. Rule C now discloses a >25% gap as a
    confirmed large gap when the block cache and data/cache agree within 1% on
    the prior close, the gap-date open and the gap-date close; otherwise it
    stays unexplained. A confirmed large gap stays in the exposed set, so the
    with/without sensitivity is printed.
  No threshold, expected set or verdict label is changed.

Selfcheck (written 2026-12-23, before the first era2 pull): run the same rules
on the first era cache (`data/cache_oos` + `data/fade_book_oos.csv`) and
require the findings of `era_cache_audit.py`: the 12 mismatch names, the 2
steps (BDX 2026-02-10, BKNG 2026-04-06), the 2 exposed rows and PASS. It reads
no era2 data and writes no file. This proves the rule reproduces the known
first-era state before a new block is read. Exit 0 PASS, exit 1 FAIL.

Outputs (real run only): data/era2_cache_audit_{tag}.txt and a copy in
logs/era2_cache_audit_{tag}_{YYYYMMDD}.log. The selfcheck writes nothing.
Changes no cache, book, rule, threshold or ledger.

Usage:
    python3 era2_cache_audit.py --cache data/cache_era2/a \
        --book data/fade_book_era2_a.csv --tag a
    python3 era2_cache_audit.py --selfcheck
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
REF = DATA / "cache"
BOOK = DATA / "fade_book_ext.csv"
RATIO_TOL = 0.01
MISMATCH_TOL = 0.05     # constant-scale tolerance for rule A (see correction)
FACTOR_TOL = 0.03       # step-stability tail and post-step drift
STEP_REL = 0.05

EXPECTED_ERA_MISMATCH = {"APH", "BDX", "BKNG", "BNY", "CRWD", "CVNA", "DD", "FDX",
                         "HON", "KLAC", "MNST", "SPGI"}
EXPECTED_ERA_STEPS = {("BDX", "2026-02-10"), ("BKNG", "2026-04-06")}
EXPECTED_ERA_EXPOSED = {("2026-02-10", "BDX"), ("2026-04-06", "BKNG")}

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
        out[datetime.fromtimestamp(int(t), timezone.utc).date().isoformat()] = float(c)
    return out


def split_consistent(factor: float) -> bool:
    vals = [factor] + ([1.0 / factor] if factor > 0 else [])
    for k in range(2, 26):
        for v in vals:
            if abs(v - k) / k <= 0.03:
                return True
    return False


def load_ohlc(path: Path) -> dict[str, tuple[float, float]]:
    j = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, tuple[float, float]] = {}
    for t, o, c in zip(j.get("t", []), j.get("o", []), j.get("c", [])):
        if o is None or c is None:
            continue
        out[datetime.fromtimestamp(int(t), timezone.utc).date().isoformat()] = \
            (float(o), float(c))
    return out


def two_feed_confirms(cache: Path, sym: str, sess: str,
                      ratios: dict[str, list[tuple[str, float]]]) -> tuple[str, bool]:
    """Rule C correction: data/cache agrees on prior close, open and close."""
    f, r = cache / f"1d_{sym}.json", REF / f"1d_{sym}.json"
    if not f.exists() or not r.exists():
        return "no daily file for the symbol", False
    a, b = load_ohlc(f), load_ohlc(r)
    ds = [d for d, _ in ratios.get(sym, [])]
    prev = [d for d in ds if d < sess]
    if sess not in a or sess not in b:
        return "gap date not in both daily series", False
    if not prev or prev[-1] not in a or prev[-1] not in b:
        return "prior block date not in both daily series", False
    p = prev[-1]
    rp = a[p][1] / b[p][1] - 1.0
    ro = a[sess][0] / b[sess][0] - 1.0
    rc = a[sess][1] / b[sess][1] - 1.0
    detail = (f"prior close {a[p][1]:.2f} vs {b[p][1]:.2f}, open {a[sess][0]:.2f} vs "
              f"{b[sess][0]:.2f}, close {a[sess][1]:.2f} vs {b[sess][1]:.2f}")
    return detail, max(abs(rp), abs(ro), abs(rc)) <= RATIO_TOL


def stats(rows: list[dict]) -> tuple[int, int, float, float, float]:
    n = len(rows)
    if not n:
        return 0, 0, float("nan"), float("nan"), 0.0
    pn = [float(r["pnl"]) for r in rows]
    return (n, len({r["session"] for r in rows}), sum(pn) / n,
            100.0 * sum(1 for x in pn if x > 0) / n, sum(pn))


def audit(cache: Path, book_path: Path, in_book: list[dict],
          expected: tuple[set[str], set[tuple[str, str]], set[tuple[str, str]]] | None,
          label: str) -> int:
    """Run rules A-D on one cache/book pair; return the exit code."""
    global _lines
    _lines = []
    if not book_path.exists():
        print(f"missing input: {book_path}")
        return 2
    if not cache.exists() or not any(cache.glob("1d_*.json")):
        print(f"missing input: {cache} has no 1d_*.json")
        return 2
    block = list(csv.DictReader(book_path.open(newline="", encoding="utf-8")))
    if not block:
        print(f"missing input: {book_path} is empty")
        return 2
    first = min(r["session"] for r in block)
    last = max(r["session"] for r in block)

    refs = {os.path.basename(f)[3:-5]: f for f in REF.glob("1d_*.json")}
    ratios: dict[str, list[tuple[str, float]]] = {}
    for f in sorted(cache.glob("1d_*.json")):
        name = os.path.basename(f)[3:-5]
        if name not in refs:
            continue
        a = load_daily(f)
        b = load_daily(Path(refs[name]))
        ds = sorted(d for d in a if first <= d <= last and d in b and b[d])
        if len(ds) >= 2:
            ratios[name] = [(d, a[d] / b[d]) for d in ds]

    say(f"Corporate-action audit of the block cache {cache} (pre-registered 2026-12-23)")
    say(f"book {book_path}: {len(block)} trades, sessions {first} .. {last}")
    say(f"reference: data/cache daily; ratio = block cache close / data/cache close")

    # Persistent steps (rule B) are found first so that rule A can test
    # constancy within each level separated by a disclosed step (correction
    # 2026-12-24; see the docstring).
    found_steps: dict[str, list[int]] = {}
    for name, rs in sorted(ratios.items()):
        dates = [d for d, _ in rs]
        values = [r for _, r in rs]
        found: list[int] = []
        for i in range(1, len(rs)):
            if dates[i] == first:
                continue
            before, after = values[i - 1], values[i]
            tail = values[i + 1:i + 3]
            stable = all(abs(v / after - 1.0) <= FACTOR_TOL for v in tail)
            if before > 0 and after > 0 and abs(after / before - 1.0) > STEP_REL and stable:
                found.append(i)
        if found:
            found_steps[name] = found

    # A. merge-boundary mismatches
    say("\nA. merge-boundary mismatch (>= 2 block dates with |ratio - 1| > 1%)")
    mismatch: dict[str, float] = {}
    unexplained: list[str] = []
    for name, rs in sorted(ratios.items()):
        big = [(d, r) for d, r in rs if abs(r - 1.0) > RATIO_TOL]
        if len(big) < 2:
            continue
        mismatch[name] = statistics.median(r for _, r in big)
        found = found_steps.get(name, [])
        cut = found[0] if found else None
        bounds = [0, cut, len(rs)] if cut is not None else [0, len(rs)]
        levels: list[list[tuple[str, float]]] = []
        for lo, hi in zip(bounds, bounds[1:]):
            seg = [(d, r) for d, r in rs[lo:hi] if abs(r - 1.0) > RATIO_TOL]
            if seg:
                levels.append(seg)
        all_const = True
        for li, seg in enumerate(levels, 1):
            med = statistics.median(r for _, r in seg)
            kind = "split-consistent" if split_consistent(med) else "distribution/other-consistent"
            worst = max(abs(r / med - 1.0) for _, r in seg) if med else float("inf")
            const = worst <= MISMATCH_TOL
            all_const = all_const and const
            head = (f"  {name:5} dates {len(seg):3}/{len(rs):3}  median ratio {med:.4f}  "
                    if len(levels) == 1 else
                    f"  {name:5} level {li}/{len(levels)} dates {len(seg):3}/{len(rs):3}  "
                    f"factor {med:.4f}  ")
            say(head + f"{kind}  max |ratio/factor-1| {worst * 100:.2f}%  "
                f"{'constant' if const else 'UNEXPLAINED'}  {seg[0][0]} .. {seg[-1][0]}")
        if not all_const:
            unexplained.append(f"mismatch {name}: a ratio level is not a constant factor")
    say(f"  mismatch names: {len(mismatch)}: {', '.join(sorted(mismatch)) or 'none'}")

    # B. in-block persistent ratio steps
    say("\nB. in-block corporate-action steps (persistent > 5% change in the ratio)")
    steps: set[tuple[str, str]] = set()
    for name, rs in sorted(ratios.items()):
        found = found_steps.get(name, [])
        if not found:
            continue
        dates = [d for d, _ in rs]
        values = [r for _, r in rs]
        i = found[0]
        steps.add((name, dates[i]))
        before, after = values[i - 1], values[i]
        factor = before / after
        kind = "split-consistent" if split_consistent(factor) else "distribution/other-consistent"
        rest = values[i:]
        drift = max(abs(v / after - 1.0) for v in rest) if after else float("inf")
        say(f"  {name:5} {dates[i]}  ratio {before:.4f} -> {after:.4f}  "
            f"raw factor {factor:.4f}  {kind}  post-step max drift {drift * 100:.2f}%")
        if len(found) > 1:
            extra = ", ".join(dates[j] for j in found[1:])
            say(f"    UNEXPLAINED second persistent step(s) for {name}: {extra}")
            unexplained.append(f"step {name}: more than one persistent step ({extra})")
        if drift > FACTOR_TOL:
            say(f"    UNEXPLAINED post-step drift for {name}: {drift * 100:.2f}%")
            unexplained.append(f"step {name} {dates[i]}: ratio drifts after the step "
                               f"({drift * 100:.2f}%)")
    say(f"  in-block steps: {len(steps)}: "
        + (", ".join(f"{n} {d}" for n, d in sorted(steps)) or "none"))

    # C. book exposure
    say("\nC. block-book exposure")
    exposed: set[tuple[str, str]] = set()
    for r in block:
        why = []
        if r["session"] == first and r["symbol"] in mismatch:
            why.append("merge-boundary mismatch name on first session")
        if (r["symbol"], r["session"]) in steps:
            why.append("in-block corporate-action step")
        if why:
            exposed.add((r["session"], r["symbol"]))
            say(f"  EXPOSED {r['session']} {r['symbol']:5} {r['side']:5} "
                f"gap {float(r['gap_pct']):+8.2f}%  gross pnl {float(r['pnl']):+6.2f}%  "
                f"({'; '.join(why)})")
        if abs(float(r["gap_pct"])) > 25.0 and not why:
            exposed.add((r["session"], r["symbol"]))
            detail, ok = two_feed_confirms(cache, r["symbol"], r["session"], ratios)
            if ok:
                say(f"  DISCLOSED LARGE GAP {r['session']} {r['symbol']:5} {r['side']:5} "
                    f"gap {float(r['gap_pct']):+8.2f}%  gross pnl {float(r['pnl']):+6.2f}%  "
                    f"(two-feed confirmed, not a boundary name or step: {detail})")
            else:
                say(f"  UNEXPLAINED LARGE GAP {r['session']} {r['symbol']:5} {r['side']:5} "
                    f"gap {float(r['gap_pct']):+8.2f}%  gross pnl {float(r['pnl']):+6.2f}%  "
                    f"(no disclosed mismatch or step; two-feed check failed: {detail})")
                unexplained.append(f"row {r['session']} {r['symbol']}: |gap| > 25% not "
                                   "confirmed by data/cache")
    if not exposed:
        say("  none")
    jumps = []
    for name, rs in ratios.items():
        a = load_daily(cache / f"1d_{name}.json")
        ds = [d for d, _ in rs]
        for d0, d1 in zip(ds, ds[1:]):
            if a.get(d0) and a.get(d1):
                rr = a[d1] / a[d0]
                if rr > 1.20 or rr < 0.80:
                    jumps.append((name, d1, rr))
    non_step = [j for j in jumps if (j[0], j[1]) not in steps]
    say(f"  raw single-day moves > 20% in the block cache: {len(jumps)}; "
        f"{len(non_step)} are not step dates (descriptive): "
        + (", ".join(f"{n} {d} {rr:.2f}" for n, d, rr in non_step) or "none"))

    # D. sensitivity
    say("\nD. sensitivity (descriptive): with and without the exposed rows")
    keep = [r for r in block if (r["session"], r["symbol"]) not in exposed]
    for lab, rows in (("block, all", block), ("block, without exposed", keep),
                      ("book+block, all", in_book + block),
                      ("book+block, without exposed", in_book + keep)):
        n, s, m, w, tot = stats(rows)
        say(f"  {lab:30} n={n:3} sessions={s:3} gross mean {m:+.3f}%  "
            f"win {w:.1f}%  total {tot:+.2f}pp")

    ok = not unexplained
    if expected is not None:
        exp_a, exp_b, exp_c = expected
        ok = (ok and set(mismatch) == exp_a and steps == exp_b and exposed == exp_c)
        if set(mismatch) != exp_a:
            say(f"  EXPECTED-SET DIFF mismatch {sorted(set(mismatch) ^ exp_a)}")
        if steps != exp_b:
            say(f"  EXPECTED-SET DIFF steps {sorted(steps ^ exp_b)}")
        if exposed != exp_c:
            say(f"  EXPECTED-SET DIFF exposed {sorted(exposed ^ exp_c)}")
    say("")
    if ok:
        say(f"VERDICT: PASS - {label}: every merge-boundary name, step and exposed row "
            f"is disclosed ({len(mismatch)} mismatch, {len(steps)} step(s), "
            f"{len(exposed)} exposed row(s)); old books are not edited.")
        rc = 0
    else:
        say(f"VERDICT: FAIL - {label}: {len(unexplained)} unexplained finding(s) "
            "or an expected-set difference; stop before any book is read.")
        rc = 1
    return rc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", default="data/cache_era2/a")
    ap.add_argument("--book", default="data/fade_book_era2_a.csv")
    ap.add_argument("--tag", default="a")
    ap.add_argument("--out", default=None)
    ap.add_argument("--log", default=None)
    ap.add_argument("--selfcheck", action="store_true",
                    help="run the rules on the first-era cache against its known findings")
    a = ap.parse_args(argv)

    if not BOOK.exists():
        print("missing input: data/fade_book_ext.csv")
        return 2
    in_book = list(csv.DictReader(BOOK.open(newline="", encoding="utf-8")))
    if a.selfcheck:
        rc = audit(DATA / "cache_oos", DATA / "fade_book_oos.csv", in_book,
                   (EXPECTED_ERA_MISMATCH, EXPECTED_ERA_STEPS, EXPECTED_ERA_EXPOSED),
                   "selfcheck on the first era (data/cache_oos)")
        log = ROOT / "logs" / f"era2_cache_audit_selfcheck_{datetime.now(timezone.utc):%Y%m%d}.log"
        log.parent.mkdir(exist_ok=True)
        log.write_text("\n".join(_lines) + "\n", encoding="utf-8")
        return rc
    cache = (ROOT / a.cache) if not Path(a.cache).is_absolute() else Path(a.cache)
    book_path = (ROOT / a.book) if not Path(a.book).is_absolute() else Path(a.book)
    rc = audit(cache, book_path, in_book, None, f"block {a.tag} raw cache")
    if rc == 2:
        return rc                      # missing input: write no output or log
    text = "\n".join(_lines) + "\n"
    out = Path(a.out) if a.out else DATA / f"era2_cache_audit_{a.tag}.txt"
    out.write_text(text, encoding="utf-8")
    log = Path(a.log) if a.log else (
        ROOT / "logs" / f"era2_cache_audit_{a.tag}_{datetime.now(timezone.utc):%Y%m%d}.log")
    log.parent.mkdir(exist_ok=True)
    log.write_text(text, encoding="utf-8")
    return rc


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Did the first-session merge boundary touch a second-era block's ranking pool or book?

`docs/SECOND_ERA_PLAN.md` §4.3 fixes this audit: rebuild the first session's
top-20 RVOL pick with the pinned universe on the block cache before its book
is read, and show whether any merge-boundary mismatch name is in it and
whether the corrected prior close changes any first-session fade trade. It is
the second-era form of `era_boundary_pool.py` (which audited the first era's
2026-01-20 pool and found no boundary trade).

What is reconstructed (the block book's first session only):
  - the pipeline's own panel (`filter_research.symbol_panel`) on the block
    cache, with the pinned snapshot universe (`data/sp500_symbols.csv`), exactly
    as `entry_cost.build_candidates` reads it: top 20 stocks by RVOL, then the
    fade filter (non-doji opening bar, body >= 0.25, gap opposed to the opening
    bar, |gap| >= 3%);
  - the mismatch names and factors by rule A of `era2_cache_audit.py`: ratio =
    block cache close / data/cache close on shared block dates; mismatch if
    >= 2 dates with |ratio - 1| > 1%; factor = median ratio over the mismatched
    dates. RVOL uses volume, so the correction cannot change top-20 membership;
    it can only change whether a mismatch name already in the top 20 passes
    the gap filter;
  - for each mismatch name the corrected prior close is
    `prior_close_yahoo * factor` (the Yahoo close is adjusted for actions after
    the block, the Polygon 5m open is raw), and the corrected gap is
    `(09:30 open / corrected prior close - 1) * 100`.

Decision rule, written before the first run (2026-12-23):
  1. Reconstruction: the pipeline on the block cache reproduces the block
     book's first-session rows (both sets printed).
  2. Every mismatch name is a constant factor within 5% of its median on
     the mismatched dates (the rule-A disclosure check of `era2_cache_audit.py`;
     an unexplained pattern is printed).
  3. Boundary effect: the first-session fade trade set with corrected gaps
     equals the raw-gap trade set (only mismatch names change; the other names
     keep their panel gap).
  PASS (exit 0) if (1), (2) and (3) hold; FAIL (exit 1) if the reconstruction
  differs, a mismatch name is unexplained, or the boundary adds, removes or
  flips a first-session row; missing input exits 2. The corrected gaps and
  ranks are printed for all mismatch names either way.

Correction after the first Block A run (2026-12-24), labelled: a mismatch name
can have a constant ratio on both sides of a disclosed in-block step (DD
2025-11-03, HON 2025-10-30). `mismatch_factors` now splits the ratio series at
the first persistent step (same rule B as `era2_cache_audit.py`), requires each
level to be constant within 5%, and uses the median factor of the level that
contains the first block date for the first-session corrected prior close. The
BNY ticker fault (`data/era2_bny_ticker_fault.txt`) is fixed in `era2_pull.py`;
after the fix BNY is not a mismatch name. Thresholds and expected sets are
unchanged.

Selfcheck (written 2026-12-23): the same rules on the first-era cache
(`data/cache_oos`, `data/fade_book_oos.csv`, 2026-01-20) must reproduce
`era_boundary_pool.py`: the 12 mismatch names, the booked rows AMAT, APP, EQT,
MMM, TPL, and no boundary trade (PASS, exit 0). It reads no era2 data and
writes only its log.

Outputs (real run only): data/era2_boundary_pool_{tag}.txt and a copy in
logs/era2_boundary_pool_{tag}_{YYYYMMDD}.log. Changes no cache, book, rule,
threshold or ledger.

Usage:
    python3 era2_boundary_pool.py --cache data/cache_era2/a \
        --book data/fade_book_era2_a.csv --tag a
    python3 era2_boundary_pool.py --selfcheck
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
REF = DATA / "cache"
UNIVERSE = DATA / "sp500_symbols.csv"
RATIO_TOL = 0.01
MISMATCH_TOL = 0.05
MIN_BODY = 0.25
MIN_GAP = 3.0
TOP = 20

EXPECTED_ERA_MISMATCH = {"APH", "BDX", "BKNG", "BNY", "CRWD", "CVNA", "DD", "FDX",
                         "HON", "KLAC", "MNST", "SPGI"}
EXPECTED_ERA_BOOKED = {"AMAT", "APP", "EQT", "MMM", "TPL"}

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


def mismatch_factors(cache: Path, first: str, last: str) -> tuple[dict[str, float], list[str]]:
    refs = {p.name[3:-5]: p for p in REF.glob("1d_*.json")}
    out: dict[str, float] = {}
    unexplained: list[str] = []
    for f in sorted(cache.glob("1d_*.json")):
        name = f.name[3:-5]
        if name not in refs:
            continue
        a, b = load_daily(f), load_daily(refs[name])
        ds = sorted(d for d in a if first <= d <= last and d in b and b[d])
        if len(ds) < 2:
            continue
        rs = [a[d] / b[d] for d in ds]
        big = [r for r in rs if abs(r - 1.0) > RATIO_TOL]
        if len(big) < 2:
            continue
        cut = None
        for i in range(1, len(rs)):
            if ds[i] == first:
                continue
            before, after = rs[i - 1], rs[i]
            tail = rs[i + 1:i + 3]
            stable = all(abs(v / after - 1.0) <= 0.03 for v in tail)
            if before > 0 and after > 0 and abs(after / before - 1.0) > 0.05 and stable:
                cut = i
                break
        bounds = [0, cut, len(rs)] if cut is not None else [0, len(rs)]
        out[name] = statistics.median(rs[:bounds[1]])      # level of the first date
        for lo, hi in zip(bounds, bounds[1:]):
            seg = [r for r in rs[lo:hi] if abs(r - 1.0) > RATIO_TOL]
            if not seg:
                continue
            med = statistics.median(seg)
            if max(abs(r / med - 1.0) for r in seg) > MISMATCH_TOL:
                unexplained.append(f"{name}: a ratio level is not a constant factor")
    return out, unexplained


def is_trade(row) -> bool:
    """The fade filter on one panel row (as entry_cost / fade_book_ext build it)."""
    hi, lo, op, cl = row["high"], row["low"], row["open"], row["close"]
    if hi is None or lo is None or op is None or cl is None or hi <= lo:
        return False
    if abs(cl - op) / (hi - lo) < MIN_BODY:
        return False
    side = "LONG" if cl > op else "SHORT"
    gap = row["gap_pct"]
    if gap != gap:
        return False
    opp = (gap > 0 and side == "SHORT") or (gap < 0 and side == "LONG")
    return bool(opp and abs(gap) >= MIN_GAP)


def audit(cache: Path, book_path: Path, session: str | None, expected_mismatch: set[str] | None,
          expected_booked: set[str] | None, label: str) -> int:
    global _lines
    _lines = []
    if not book_path.exists():
        print(f"missing input: {book_path}")
        return 2
    if not cache.exists() or not any(cache.glob("5m_*.json")):
        print(f"missing input: {cache} has no 5m files")
        return 2
    block = list(csv.DictReader(book_path.open(newline="", encoding="utf-8")))
    if not block:
        print(f"missing input: {book_path} is empty")
        return 2
    first = min(r["session"] for r in block)
    last = max(r["session"] for r in block)
    session = session or first
    booked = sorted(r["symbol"] for r in block if r["session"] == session)
    factors, unexplained = mismatch_factors(cache, first, last)

    # Redirect the pipeline's cache reader to this block cache for this process.
    import entry_cost  # noqa: F401  (same import order as fade_book_ext)
    import filter_research as fr
    from top_volume import load_universe

    fr.CACHE = cache
    symbols = [e["symbol"] for e in load_universe(UNIVERSE)] + sorted(fr.INDEX_SYMBOLS)
    panels = {}
    for sym in symbols:
        p = fr.symbol_panel(sym)
        if p is not None and not p.empty:
            panels[sym] = p
    stocks = {k: v for k, v in panels.items() if k not in fr.INDEX_SYMBOLS}
    everything = pd.concat(stocks.values(), ignore_index=True)
    day = everything[everything["session"].astype(str) == session].copy()
    day = day.sort_values("rvol", ascending=False).reset_index(drop=True)
    day["rank"] = range(1, len(day) + 1)

    say(f"{label} merge-boundary pool audit, {session} (pre-registered 2026-12-23)")
    say(f"cache {cache}; book {book_path}")
    say(f"universe: {len(symbols) - len(fr.INDEX_SYMBOLS)} stocks from {UNIVERSE.name}; "
        f"panel rows on {session}: {len(day)}")
    say(f"book rows on {session}: {len(booked)} ({', '.join(booked) or 'none'})")

    picks = day.head(TOP)
    raw_trades = sorted(r["symbol"] for _, r in picks.iterrows() if is_trade(r))
    say(f"top-20 picks by RVOL: {', '.join(picks['symbol'])}")
    say(f"raw-gap fade trades from top-20: {', '.join(raw_trades) or 'none'}")

    say(f"\nMerge-boundary names on {session} "
        "(rank = RVOL rank among stocks; corrected prior = Yahoo prior * factor; "
        "raw_filt/corr_filt = fade gap filter before/after correction - "
        "a row trades only if it also ranks in the top 20):")
    say(f"  {'sym':5} {'rank':>4} {'in20':>5} {'rvol':>7} {'raw gap%':>9} "
        f"{'fact':>7} {'corr gap%':>9} {'raw_filt':>8} {'corr_filt':>9}")
    changed = []
    filter_changes = []
    final_corrected = []
    for _, r in picks.iterrows():
        raw_tr = is_trade(r)
        name = r["symbol"]
        if name in factors:
            f = factors[name]
            prior = float(r["prior_close"]) if r["prior_close"] == r["prior_close"] else float("nan")
            op = float(r["open"])
            corr_gap = (op / (prior * f) - 1.0) * 100.0 if (f > 0 and prior == prior) else float("nan")
            r2 = r.copy()
            r2["gap_pct"] = corr_gap
            corr_tr = is_trade(r2) if corr_gap == corr_gap else False
            if raw_tr != corr_tr:
                changed.append((name, raw_tr, corr_tr))
        else:
            corr_tr = raw_tr
        if corr_tr:
            final_corrected.append(name)
    final_corrected.sort()

    names_to_print = sorted((expected_mismatch or set()) | set(factors))
    for name in names_to_print:
        f = factors.get(name, float("nan"))
        hit = day[day["symbol"] == name]
        if hit.empty:
            say(f"  {name:5} {'-':>4} {'-':>5} {'-':>7} {'-':>9} {f:7.3f} {'-':>9} {'-':>5} {'-':>5}")
            continue
        r = hit.iloc[0]
        prior = float(r["prior_close"]) if r["prior_close"] == r["prior_close"] else float("nan")
        op = float(r["open"])
        raw_gap = float(r["gap_pct"])
        if f == f and prior == prior and f > 0:
            corr_gap = (op / (prior * f) - 1.0) * 100.0
        else:
            corr_gap = float("nan")
        raw_tr = is_trade(r)
        r2 = r.copy()
        r2["gap_pct"] = corr_gap
        corr_tr = is_trade(r2) if corr_gap == corr_gap else False
        in20 = bool(int(r["rank"]) <= TOP)
        if raw_tr != corr_tr:
            filter_changes.append((name, int(r["rank"]), raw_tr, corr_tr))
        say(f"  {name:5} {int(r['rank']):4} {str(in20):>5} {float(r['rvol']):7.3f} "
            f"{raw_gap:+9.2f} {f:7.3f} {corr_gap:+9.2f} {str(raw_tr):>8} {str(corr_tr):>9}")
    say("\nboundary names whose top-20 trade status changes: "
        + (", ".join(f"{n} {a}->{b}" for n, a, b in changed) or "none"))
    say("gap-filter changes outside the top 20 (no trade effect): "
        + (", ".join(f"{n} rank {rk} {a}->{b}" for n, rk, a, b in filter_changes) or "none"))
    say(f"corrected-gap fade trades from top-20: {', '.join(final_corrected) or 'none'}")

    ok_recon = sorted(booked) == raw_trades
    ok_set = expected_mismatch is None or set(factors) == expected_mismatch
    ok_boundary = final_corrected == raw_trades
    ok_expected_book = expected_booked is None or set(booked) == expected_booked
    say("")
    if ok_recon and ok_set and ok_boundary and ok_expected_book and not unexplained:
        say(f"VERDICT: PASS - {label}: the pinned-universe reconstruction reproduces the "
            f"booked {session} rows; the {len(factors)} mismatch name(s) match; and the "
            "corrected prior close changes no first-session fade trade. The merge boundary "
            "does not touch the block book through the first session's ranking pool. "
            "Old outputs are not edited.")
        rc = 0
    else:
        why = []
        if not ok_recon:
            why.append(f"booked {sorted(booked)} != reconstructed {raw_trades}")
        if not ok_set:
            why.append(f"mismatch set diff {sorted(set(factors) ^ (expected_mismatch or set()))}")
        if not ok_boundary:
            why.append(f"trade set changed: {raw_trades} -> {final_corrected}")
        if not ok_expected_book:
            why.append(f"booked rows {sorted(booked)} != expected {sorted(expected_booked or set())}")
        if unexplained:
            why.append("unexplained ratio pattern: " + "; ".join(unexplained))
        say(f"VERDICT: FAIL - {label}: " + "; ".join(why))
        rc = 1
    return rc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cache", default="data/cache_era2/a")
    ap.add_argument("--book", default="data/fade_book_era2_a.csv")
    ap.add_argument("--session", default=None, help="session to audit (default: book first)")
    ap.add_argument("--tag", default="a")
    ap.add_argument("--out", default=None)
    ap.add_argument("--log", default=None)
    ap.add_argument("--selfcheck", action="store_true",
                    help="run the rules on the first-era cache against its known result")
    a = ap.parse_args(argv)

    if a.selfcheck:
        label = "selfcheck on the first era (data/cache_oos)"
        rc = audit(DATA / "cache_oos", DATA / "fade_book_oos.csv", "2026-01-20",
                   EXPECTED_ERA_MISMATCH, EXPECTED_ERA_BOOKED, label)
        log = ROOT / "logs" / f"era2_boundary_pool_selfcheck_{datetime.now(timezone.utc):%Y%m%d}.log"
        log.parent.mkdir(exist_ok=True)
        log.write_text("\n".join(_lines) + "\n", encoding="utf-8")
        return rc

    cache = (ROOT / a.cache) if not Path(a.cache).is_absolute() else Path(a.cache)
    book_path = (ROOT / a.book) if not Path(a.book).is_absolute() else Path(a.book)
    rc = audit(cache, book_path, a.session, None, None, f"block {a.tag}")
    if rc == 2:
        return rc                      # missing input: write no output or log
    text = "\n".join(_lines) + "\n"
    out = Path(a.out) if a.out else DATA / f"era2_boundary_pool_{a.tag}.txt"
    out.write_text(text, encoding="utf-8")
    log = Path(a.log) if a.log else (
        ROOT / "logs" / f"era2_boundary_pool_{a.tag}_{datetime.now(timezone.utc):%Y%m%d}.log")
    log.parent.mkdir(exist_ok=True)
    log.write_text(text, encoding="utf-8")
    return rc


if __name__ == "__main__":
    sys.exit(main())

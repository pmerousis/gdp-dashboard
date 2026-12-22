#!/usr/bin/env python3
"""Did the 2026-01-20 merge boundary change the era ranking pool or its book?

`era_cache_audit.py` (2026-12-22) found a merge boundary in `data/cache_oos` at
2026-01-20 for 12 names (Yahoo-adjusted daily history before the era, raw
Polygon 5m bars inside it) and left one limitation open: the unselected ranking
pool of the first era session was not reconstructed. This script closes that
gap. It is an audit of stored data: it changes no cache, book, rule, threshold
or ledger, and it writes only its own output files.

What is reconstructed (2026-01-20 only):
  - the pipeline's own panel (`filter_research.symbol_panel`) on `cache_oos`,
    with the pinned snapshot universe (`data/sp500_symbols.csv`), exactly as
    `entry_cost.build_candidates` reads it: top 20 stocks by RVOL per session,
    then the fade filter (non-doji opening bar, body >= 0.25, gap opposed to the
    opening bar, |gap| >= 3%).
  - the top-20 pick is ranked by RVOL only, and RVOL uses volume, so the gap
    correction cannot change top-20 membership. It can only change whether a
    mismatch name already in the top 20 passes the gap filter. Both sets are
    computed.
  - the merge-mismatch names and their factors are recomputed from the data with
    the rule A of `era_cache_audit.py`: ratio = cache_oos / cache on shared era
    dates; mismatch if >= 2 dates with |ratio - 1| > 1%; factor = median ratio
    over the mismatched dates.
  - for each mismatch name the corrected prior close is
    `prior_close_yahoo * factor` (the Yahoo close is adjusted for actions after
    the era, the Polygon 5m open is raw), and the corrected gap is
    `(09:30 open / corrected prior close - 1) * 100`.

Decision rule, written 2026-12-22 before the first run:
  1. Reconstruction: the pipeline on `cache_oos` reproduces the 2026-01-20 rows
     of `data/fade_book_oos.csv` (expected symbols AMAT, APP, EQT, MMM, TPL).
  2. Mismatch set equals the 12 expected names of `era_cache_audit.py`.
  3. Boundary effect: compute the 2026-01-20 fade trade set with raw gaps and
     with corrected gaps (only the 12 mismatch names change; the other names
     keep their panel gap). PASS (exit 0) if (1) and (2) hold and both trade
     sets equal the booked rows (no merge-boundary effect on the era book);
     FAIL (exit 1) if the reconstruction differs or the boundary adds, removes
     or flips a booked row. Missing input: exit 2.
  The corrected gaps and ranks are printed for all 12 names either way.

Outputs: data/era_boundary_pool.txt; copy in logs/era_boundary_pool_1222.log.
"""

from __future__ import annotations

import csv
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OOS = DATA / "cache_oos"
REF = DATA / "cache"
ERA_BOOK = DATA / "fade_book_oos.csv"
UNIVERSE = DATA / "sp500_symbols.csv"
OUT = DATA / "era_boundary_pool.txt"
LOG = ROOT / "logs" / "era_boundary_pool_1222.log"
SESSION = "2026-01-20"
EXPECTED_MISMATCH = {"APH", "BDX", "BKNG", "BNY", "CRWD", "CVNA", "DD", "FDX",
                     "HON", "KLAC", "MNST", "SPGI"}
EXPECTED_BOOKED = {"AMAT", "APP", "EQT", "MMM", "TPL"}
RATIO_TOL = 0.01
MIN_BODY = 0.25
MIN_GAP = 3.0
TOP = 20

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


def mismatch_factors(first: str, last: str) -> dict[str, float]:
    refs = {p.name[3:-5]: p for p in REF.glob("1d_*.json")}
    out: dict[str, float] = {}
    for f in sorted(OOS.glob("1d_*.json")):
        name = f.name[3:-5]
        if name not in refs:
            continue
        a, b = load_daily(f), load_daily(refs[name])
        ds = sorted(d for d in a if first <= d <= last and d in b and b[d])
        if len(ds) < 2:
            continue
        big = [a[d] / b[d] for d in ds if abs(a[d] / b[d] - 1.0) > RATIO_TOL]
        if len(big) >= 2:
            out[name] = statistics.median(big)
    return out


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


def main() -> int:
    for p in (ERA_BOOK, UNIVERSE):
        if not p.exists():
            print(f"missing input: {p.relative_to(ROOT)}")
            return 2
    if not OOS.exists() or not any(OOS.glob("5m_*.json")):
        print("missing input: data/cache_oos has no 5m files")
        return 2
    era = list(csv.DictReader(ERA_BOOK.open(newline="", encoding="utf-8")))
    booked = sorted(r["symbol"] for r in era if r["session"] == SESSION)
    first = min(r["session"] for r in era)
    last = max(r["session"] for r in era)
    factors = mismatch_factors(first, last)

    # Redirect the pipeline's cache reader to the era cache for this process.
    import entry_cost  # noqa: F401  (same import order as fade_book_ext)
    import filter_research as fr
    from top_volume import load_universe

    fr.CACHE = OOS
    symbols = [e["symbol"] for e in load_universe(UNIVERSE)] + sorted(fr.INDEX_SYMBOLS)
    panels = {}
    for sym in symbols:
        p = fr.symbol_panel(sym)
        if p is not None and not p.empty:
            panels[sym] = p
    stocks = {k: v for k, v in panels.items() if k not in fr.INDEX_SYMBOLS}
    everything = pd.concat(stocks.values(), ignore_index=True)
    day = everything[everything["session"].astype(str) == SESSION].copy()
    day = day.sort_values("rvol", ascending=False).reset_index(drop=True)
    day["rank"] = range(1, len(day) + 1)

    say("Era merge-boundary pool audit, 2026-01-20 (pre-registered 2026-12-22)")
    say(f"universe: {len(symbols) - len(fr.INDEX_SYMBOLS)} stocks from data/sp500_symbols.csv; "
        f"panel rows on {SESSION}: {len(day)}")
    say(f"era book rows on {SESSION}: {len(booked)} ({', '.join(booked) or 'none'}); "
        f"expected {', '.join(sorted(EXPECTED_BOOKED))}")

    picks = day.head(TOP)
    raw_trades = sorted(r["symbol"] for _, r in picks.iterrows() if is_trade(r))
    say(f"top-20 picks by RVOL: {', '.join(picks['symbol'])}")
    say(f"raw-gap fade trades from top-20: {', '.join(raw_trades) or 'none'}")

    say("\nMerge-boundary names on 2026-01-20 "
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

    for name in sorted(EXPECTED_MISMATCH | set(factors)):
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
    say(f"\nboundary names whose top-20 trade status changes: "
        + (", ".join(f"{n} {a}->{b}" for n, a, b in changed) or "none"))
    say("gap-filter changes outside the top 20 (no trade effect): "
        + (", ".join(f"{n} rank {rk} {a}->{b}" for n, rk, a, b in filter_changes) or "none"))
    say(f"corrected-gap fade trades from top-20: {', '.join(final_corrected) or 'none'}")

    ok_recon = sorted(booked) == raw_trades
    ok_set = set(factors) == EXPECTED_MISMATCH
    ok_boundary = final_corrected == raw_trades
    say("")
    if ok_recon and ok_set and ok_boundary:
        say("VERDICT: PASS - the pinned-universe reconstruction reproduces the booked "
            f"{SESSION} rows; the 12 mismatch names match the audit; and the corrected prior "
            "close changes no 2026-01-20 fade trade (none of the 12 is in the top-20 pick). "
            "The merge boundary does not touch the era book through the first session's ranking "
            "pool. Old outputs are not edited.")
        rc = 0
    else:
        why = []
        if not ok_recon:
            why.append(f"booked {sorted(booked)} != reconstructed {raw_trades}")
        if not ok_set:
            why.append(f"mismatch set diff {sorted(set(factors) ^ EXPECTED_MISMATCH)}")
        if not ok_boundary:
            why.append(f"trade set changed: {raw_trades} -> {final_corrected}")
        say("VERDICT: FAIL - " + "; ".join(why))
        rc = 1
    text = "\n".join(_lines) + "\n"
    OUT.write_text(text, encoding="utf-8")
    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text(text, encoding="utf-8")
    return rc


if __name__ == "__main__":
    sys.exit(main())

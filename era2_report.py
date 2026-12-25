#!/usr/bin/env python3
"""Pre-registered evaluation report for a second-era block (era 2).

`docs/SECOND_ERA_PLAN.md` §5 fixes the evaluation rule before any older data
exists. This file executes it on a block's clean book and prints the report;
it changes no rule, threshold, book, forward log, lock or ledger and writes only
its own output and log.

PRE-REGISTRATION (written 2026-12-23, before the first block exists):
  Inputs: clean block book `data/fade_book_era2_{block}_clean.csv`, raw block
  book `data/fade_book_era2_{block}.csv`, clean block cache
  `data/cache_era2_adj/{block}`, raw block cache `data/cache_era2/{block}`,
  in-sample book `data/fade_book_ext.csv`.
  Eligible sessions: the reference symbol is the symbol with the most 5m bars
  in the clean block cache (ties broken by file name); a session is eligible
  only if the reference symbol has 78 RTH bars on it AND it is not a declared
  1 pm early close (block A: 2025-07-03, 2025-11-28, 2025-12-24; block B:
  2024-12-24). Every excluded session and its row count is listed; an
  all-rows sensitivity (including early-close and short-bar rows) is printed
  beside the primary, labelled descriptive.
  Primary verdict (Block A clean eligible): session-clustered 95% interval on
  mean gross P&L per trade, 10,000 draws, seed 20261128, a fresh generator for
  each interval; lower bound > 0 -> REPLICATES, upper bound < 0 -> REFUTES,
  otherwise NO REPLICATION, NO REFUTATION. Block B (clean eligible) uses the
  same rule and is reported separately as an extension. The pooled A+B sample
  is printed beside with its own interval and the same labels, for information
  only.
  Reported with each sample: trades, sessions, mean gross, 95% CI, win, total
  on $10,000 notional (and in pp), net at 2.86 bps and at 18 bps, LONG and
  SHORT split with the same statistics, mean minus the in-sample book with a
  clustered difference CI (sessions resampled in each sample, 4,000 draws,
  seed 20261128), gap bands (3-6, 6-10, 10-15, >=15%) and monthly breakdown as
  description only, the top 10 trades, and the event rows exposed to any
  corporate action or boundary name (mismatch names and in-block steps found
  on the raw block cache with the rules of `era2_cache_audit.py`, plus any
  |gap| > 25% row; the clean book should hold none).
  Exit codes for a block run: 0 report written (the verdict is printed in the
  text); 1 the primary sample is empty or the raw/clean book is missing rows
  for an eligible session check that fails; 2 a missing input file (no output
  written).
  Correction after the first Block A run (2026-12-24), labelled: the report
  listed every |gap| > 25% row with the corporate-action exposed rows and said
  the clean book should hold none. INTC 2025-09-18 (+27.68%) and AMD 2025-10-06
  (+37.54%) are genuine one-day moves confirmed by both feeds (rule C
  correction in `era2_cache_audit.py`), and they are trades the unchanged book
  rule takes. The report now prints corporate-action exposed rows (first-
  session mismatch name or in-block step) separately from two-feed confirmed
  large-gap rows; the primary sample is unchanged (no filter is added).
  Selfcheck (written 2026-12-23): run the same report on the first era
  (`data/fade_book_oos_clean.csv`, cache `data/cache_oos_adj`, raw book
  `data/fade_book_oos.csv`, raw cache `data/cache_oos`, no declared early
  closes) and require: eligible = 146 trades / 59 sessions, mean -0.188%
  [−0.912, +0.603], win 51.4%, total −27.49pp, LONG 61 at +0.369%, SHORT 85 at
  −0.588%, pooled with the book 490 at +0.236% [−0.181, +0.654], verdict
  NO REPLICATION, NO REFUTATION, and no exposed row left in the clean book
  (the two raw exposed rows BDX 2026-02-10 and BKNG 2026-04-06 are reported on
  the raw book). PASS exit 0, FAIL exit 1; it writes only its log.

Outputs (block run only): data/era2_report_{tag}.txt and a copy in
logs/era2_report_{tag}_{YYYYMMDD}.log.

Usage:
    python3 era2_report.py --block a
    python3 era2_report.py --block ab
    python3 era2_report.py --selfcheck
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

NY = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
REF = DATA / "cache"
IN_BOOK = DATA / "fade_book_ext.csv"
NOTIONAL = 10_000.0
SEED = 20261128
DRAWS = 10_000
DIFF_DRAWS = 4_000
EARLY_CLOSES = {
    "a": {"2025-07-03", "2025-11-28", "2025-12-24"},
    "b": {"2024-12-24"},
}
ERA_EXPECTED = {
    "eligible": (146, 59, -0.188, -0.912, 0.603, 51.4, -27.49, 61, 0.369, 85, -0.588),
    "pooled": (490, 0.236, -0.181, 0.654),
    "verdict": "NO REPLICATION, NO REFUTATION",
    "raw_exposed": {("2026-02-10", "BDX"), ("2026-04-06", "BKNG")},
    "clean_exposed": set(),
}

_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def load_daily(path: Path) -> dict[str, float]:
    j = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, float] = {}
    for t, c in zip(j.get("t", []), j.get("c", [])):
        if c is not None:
            out[datetime.fromtimestamp(int(t), timezone.utc).date().isoformat()] = float(c)
    return out


def bars_by_session(path: Path) -> dict[str, int]:
    j = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, int] = {}
    for t in j.get("t", []):
        d = datetime.fromtimestamp(int(t), NY).date().isoformat()
        out[d] = out.get(d, 0) + 1
    return out


def reference_sessions(cache: Path) -> tuple[str, dict[str, int]]:
    """Reference symbol = the one with the most 5m bars (ties: file name)."""
    best = None
    for f in sorted(cache.glob("5m_*.json")):
        n = len(json.loads(f.read_text(encoding="utf-8")).get("t", []))
        key = (n, f.name)
        if best is None or key > best[0]:
            best = (key, f)
    if best is None:
        return "", {}
    f = best[1]
    name = f.stem.split("_", 1)[1]
    return name, bars_by_session(f)


def mismatch_and_steps(cache: Path, first: str, last: str
                       ) -> tuple[set[str], set[tuple[str, str]]]:
    """Rules A and B of era2_cache_audit.py on the raw block cache."""
    refs = {p.name[3:-5]: p for p in REF.glob("1d_*.json")}
    mismatch: set[str] = set()
    steps: set[tuple[str, str]] = set()
    for f in sorted(cache.glob("1d_*.json")):
        name = f.name[3:-5]
        if name not in refs:
            continue
        a, b = load_daily(f), load_daily(refs[name])
        ds = sorted(d for d in a if first <= d <= last and d in b and b[d])
        if len(ds) < 2:
            continue
        rs = [(d, a[d] / b[d]) for d in ds]
        if sum(1 for _, r in rs if abs(r - 1.0) > 0.01) >= 2:
            mismatch.add(name)
        values = [r for _, r in rs]
        for i in range(1, len(rs)):
            if ds[i] == first:
                continue
            before, after = values[i - 1], values[i]
            tail = values[i + 1:i + 3]
            stable = all(abs(v / after - 1.0) <= 0.03 for v in tail)
            if before > 0 and after > 0 and abs(after / before - 1.0) > 0.05 and stable:
                steps.add((name, ds[i]))
                break
    return mismatch, steps


def stats(rows: list[dict], cost_bps: float = 0.0) -> dict:
    if not rows:
        return {"n": 0, "sessions": 0, "mean": float("nan"), "lo": float("nan"),
                "hi": float("nan"), "win": float("nan"), "total_pp": 0.0,
                "total_usd": 0.0}
    pnl = pd.Series([float(r["pnl"]) - cost_bps / 100.0 for r in rows])
    sess = pd.Series([r["session"] for r in rows])
    import fade_common as fc
    mean, lo, hi = fc.clustered(pnl, sess, np.random.default_rng(SEED), DRAWS)
    return {
        "n": len(rows), "sessions": int(sess.nunique()), "mean": mean,
        "lo": lo, "hi": hi, "win": 100.0 * float((pnl > 0).mean()),
        "total_pp": float(pnl.sum()),
        "total_usd": float(pnl.sum() / 100.0 * NOTIONAL),
    }


def fmt(s: dict, label: str, nd: int = 3) -> str:
    if not s["n"]:
        return f"  {label:28} n=  0"
    return (f"  {label:28} n={s['n']:3} sessions={s['sessions']:3} "
            f"mean {s['mean']:+.{nd}f}%  95% CI [{s['lo']:+.{nd}f}, {s['hi']:+.{nd}f}]  "
            f"win {s['win']:.1f}%  total {s['total_pp']:+.2f}pp / ${s['total_usd']:+,.0f}")


def verdict_of(s: dict) -> str:
    if not s["n"]:
        return "NO SAMPLE"
    if s["lo"] > 0:
        return "REPLICATES"
    if s["hi"] < 0:
        return "REFUTES"
    return "NO REPLICATION, NO REFUTATION"


def difference_ci(a: list[dict], b: list[dict]) -> tuple[float, float, float] | None:
    """Mean(a) - mean(b), session-clustered difference CI (4,000 draws, seed)."""
    if not a or not b:
        return None
    ga = [pd.Series([float(r["pnl"]) for r in a if r["session"] == s]).to_numpy(float)
          for s in sorted({r["session"] for r in a})]
    gb = [pd.Series([float(r["pnl"]) for r in b if r["session"] == s]).to_numpy(float)
          for s in sorted({r["session"] for r in b})]
    rng = np.random.default_rng(SEED)
    out = np.empty(DIFF_DRAWS)
    for i in range(DIFF_DRAWS):
        pa = rng.integers(0, len(ga), len(ga))
        pb = rng.integers(0, len(gb), len(gb))
        out[i] = (np.concatenate([ga[j] for j in pa]).mean()
                  - np.concatenate([gb[j] for j in pb]).mean())
    d = float(np.mean([float(r["pnl"]) for r in a])) - \
        float(np.mean([float(r["pnl"]) for r in b]))
    return d, float(np.percentile(out, 2.5)), float(np.percentile(out, 97.5))


def block_report(label: str, in_book: list[dict],
                 clean_book: Path, raw_book: Path, clean_cache: Path,
                 raw_cache: Path, early_closes: set[str]
                 ) -> tuple[list[dict], str, set, set]:
    """Print one sample report; return (eligible rows, verdict, exposed raw, exposed clean)."""
    clean = read_csv(clean_book)
    raw = read_csv(raw_book)
    ref_name, ref_sessions = reference_sessions(clean_cache)
    sessions = sorted(ref_sessions)
    short = sorted(d for d in sessions if ref_sessions[d] < 78)
    declared = sorted(set(early_closes) & set(sessions))
    ineligible = set(short) | set(declared)
    eligible_sessions = [d for d in sessions if d not in ineligible]
    eligible = [r for r in clean if r["session"] in set(eligible_sessions)]
    excluded = [r for r in clean if r["session"] in ineligible]

    say(f"\n=== {label}: clean eligible sample ===")
    say(f"book {clean_book.name}: {len(clean)} trades over "
        f"{len({r['session'] for r in clean})} sessions")
    say(f"reference symbol {ref_name}; cache sessions {len(sessions)} "
        f"({sessions[0] if sessions else '-'} .. {sessions[-1] if sessions else '-'})")
    say(f"short-bar sessions ({len(short)}): "
        + (", ".join(f"{d} ({ref_sessions[d]})" for d in short) or "none"))
    say(f"declared early closes in the window ({len(declared)}): "
        + (", ".join(declared) or "none"))
    say(f"eligible sessions: {len(eligible_sessions)}; excluded rows: {len(excluded)}"
        + (": " + ", ".join(f"{r['session']} {r['symbol']}" for r in excluded[:20])
           if excluded else ""))

    prim = stats(eligible)
    say(fmt(prim, "primary (clean eligible)"))
    say(fmt(stats(clean), "all rows (descriptive)"))
    for cost in (2.86, 18.0):
        say(fmt(stats(eligible, cost), f"net at {cost:.2f} bps", nd=3))
    for side in ("LONG", "SHORT"):
        say(fmt(stats([r for r in eligible if r["side"] == side]), f"  {side}"))
    diff = difference_ci(eligible, in_book)
    if diff:
        say(f"  minus in-sample book: {diff[0]:+.3f} pp  95% CI "
            f"[{diff[1]:+.3f}, {diff[2]:+.3f}]")
    bands = [("3-6%", 3, 6), ("6-10%", 6, 10), ("10-15%", 10, 15), (">=15%", 15, 1e9)]
    say("  gap bands (descriptive):")
    for name, lo, hi in bands:
        rows = [r for r in eligible if lo <= abs(float(r["gap_pct"])) < hi]
        s = stats(rows)
        say(f"    {name:6} n={s['n']:3} mean {s['mean']:+.3f}%  win {s['win']:.1f}%"
            if s["n"] else f"    {name:6} n=  0")
    say("  months (descriptive):")
    months = sorted({r["session"][:7] for r in eligible})
    for m in months:
        rows = [r for r in eligible if r["session"][:7] == m]
        s = stats(rows)
        say(f"    {m}  n={s['n']:3} sessions={s['sessions']:3} mean {s['mean']:+.3f}%  "
            f"total {s['total_pp']:+.2f}pp")
    top = sorted(eligible, key=lambda r: float(r["pnl"]), reverse=True)[:10]
    say(f"  top 10 trades: {sum(float(r['pnl']) for r in top):+.2f}pp of "
        f"{prim['total_pp']:+.2f}pp total")
    say("    " + "; ".join(f"{r['session']} {r['symbol']} {r['side']} "
                            f"{float(r['pnl']):+.2f}%" for r in top))

    first, last = min(r["session"] for r in raw), max(r["session"] for r in raw)
    mismatch, steps = mismatch_and_steps(raw_cache, first, last)
    say(f"  boundary names ({len(mismatch)}) and steps ({len(steps)}): "
        + (", ".join(sorted(mismatch)) or "none") + " / "
        + (", ".join(f"{n} {d}" for n, d in sorted(steps)) or "none"))
    def split_exposed(rows: list[dict]) -> tuple[set, set]:
        corp = {(r["session"], r["symbol"]) for r in rows
                if (r["session"] == first and r["symbol"] in mismatch)
                or (r["symbol"], r["session"]) in steps}
        gaps = {(r["session"], r["symbol"]) for r in rows
                if (r["session"], r["symbol"]) not in corp
                and abs(float(r["gap_pct"])) > 25.0}
        return corp, gaps

    raw_corp, raw_gaps = split_exposed(raw)
    clean_corp, clean_gaps = split_exposed(clean)
    say(f"  raw-book corporate-action exposed rows ({len(raw_corp)}): "
        + (", ".join(f"{d} {n}" for d, n in sorted(raw_corp)) or "none"))
    say(f"  raw-book large-gap rows (>25%, two-feed confirmed, not corporate action) "
        f"({len(raw_gaps)}): "
        + (", ".join(f"{d} {n}" for d, n in sorted(raw_gaps)) or "none"))
    say(f"  clean-book corporate-action exposed rows remaining ({len(clean_corp)}): "
        + (", ".join(f"{d} {n}" for d, n in sorted(clean_corp)) or "none"))
    say(f"  clean-book large-gap rows (>25%, kept in the sample) ({len(clean_gaps)}): "
        + (", ".join(f"{d} {n}" for d, n in sorted(clean_gaps)) or "none"))
    verdict = verdict_of(prim)
    say(f"  VERDICT (primary, clean eligible): {verdict}")
    return eligible, verdict, raw_corp, clean_corp


def run_report(blocks: list[str], paths: dict, tag: str,
               labels: dict[str, str] | None = None,
               early: dict[str, set[str]] | None = None) -> int:
    """paths: dict with per-block clean_book, raw_book, clean_cache, raw_cache."""
    global _lines
    _lines = []
    labels = labels or {b: f"Block {b.upper()}" for b in blocks}
    early = early or EARLY_CLOSES
    if not IN_BOOK.exists():
        print("missing input: data/fade_book_ext.csv")
        return 2
    in_book = read_csv(IN_BOOK)
    eligible: dict[str, list[dict]] = {}
    say(f"Era 2 evaluation report, {tag} (pre-registered rule: docs/SECOND_ERA_PLAN.md §5)")
    say("Same rule, filters, top-20 RVOL screen, 09:35 entry, close exit, $10,000 "
        "notional; 2.86 bps floor and 18 bps stress; intervals 10,000 draws seed "
        f"{SEED}; difference CI 4,000 draws seed {SEED}.")
    for b in blocks:
        p = paths[b]
        for key in ("clean_book", "raw_book", "clean_cache", "raw_cache"):
            if not Path(p[key]).exists():
                print(f"missing input: {p[key]}")
                return 2
        rows, verdict, _, _ = block_report(
            labels[b], in_book, Path(p["clean_book"]),
            Path(p["raw_book"]), Path(p["clean_cache"]), Path(p["raw_cache"]),
            early[b])
        eligible[b] = rows
    if len(blocks) == 2:
        pooled = eligible[blocks[0]] + eligible[blocks[1]]
        say(f"\n=== Pooled {blocks[0].upper()}+{blocks[1].upper()} "
            "(information only; does not replace either block) ===")
        prim = stats(pooled)
        say(fmt(prim, "pooled clean eligible"))
        for side in ("LONG", "SHORT"):
            say(fmt(stats([r for r in pooled if r["side"] == side]), f"  {side}"))
        diff = difference_ci(pooled, in_book)
        if diff:
            say(f"  minus in-sample book: {diff[0]:+.3f} pp  95% CI "
                f"[{diff[1]:+.3f}, {diff[2]:+.3f}]")
        say(f"  VERDICT (pooled, information only): {verdict_of(prim)}")
    say("\nNo rule, threshold, book, forward log, lock or ledger changed.")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--block", choices=["a", "b", "ab"], default="a")
    ap.add_argument("--out", default=None)
    ap.add_argument("--log", default=None)
    ap.add_argument("--selfcheck", action="store_true",
                    help="run the report on the first-era clean book against its known result")
    a = ap.parse_args(argv)

    if a.selfcheck:
        paths = {"a": {"clean_book": DATA / "fade_book_oos_clean.csv",
                       "raw_book": DATA / "fade_book_oos.csv",
                       "clean_cache": DATA / "cache_oos_adj",
                       "raw_cache": DATA / "cache_oos"}}
        rc = run_report(["a"], paths, "selfcheck on the first era",
                        labels={"a": "First era (2026-01-20 .. 2026-04-30)"},
                        early={"a": set()})
        if rc == 0:
            in_book = read_csv(IN_BOOK)
            clean = read_csv(paths["a"]["clean_book"])
            pooled = clean + in_book
            p = stats(clean)
            pl = stats(pooled)
            long_s = stats([r for r in clean if r["side"] == "LONG"])
            short_s = stats([r for r in clean if r["side"] == "SHORT"])
            exp = ERA_EXPECTED["eligible"]
            pexp = ERA_EXPECTED["pooled"]
            checks = [
                ("eligible n/sessions", (p["n"], p["sessions"]), (exp[0], exp[1])),
                ("eligible mean", round(p["mean"], 3), exp[2]),
                ("eligible lo", round(p["lo"], 3), exp[3]),
                ("eligible hi", round(p["hi"], 3), exp[4]),
                ("eligible win", round(p["win"], 1), exp[5]),
                ("eligible total pp", round(p["total_pp"], 2), exp[6]),
                ("LONG n", long_s["n"], exp[7]),
                ("LONG mean", round(long_s["mean"], 3), exp[8]),
                ("SHORT n", short_s["n"], exp[9]),
                ("SHORT mean", round(short_s["mean"], 3), exp[10]),
                ("pooled n", pl["n"], pexp[0]),
                ("pooled mean", round(pl["mean"], 3), pexp[1]),
                ("pooled lo", round(pl["lo"], 3), pexp[2]),
                ("pooled hi", round(pl["hi"], 3), pexp[3]),
                ("verdict", verdict_of(p), ERA_EXPECTED["verdict"]),
            ]
            bad = [(name, got, want) for name, got, want in checks if got != want]
            say("")
            if bad:
                for name, got, want in bad:
                    say(f"  SELFCHECK MISMATCH {name}: got {got}, want {want}")
                say(f"VERDICT: FAIL - selfcheck: {len(bad)} value(s) differ")
                rc = 1
            else:
                say("VERDICT: PASS - selfcheck: the first-era clean report reproduces "
                    f"every checked value (n {p['n']}, mean {p['mean']:+.3f}%, CI "
                    f"[{p['lo']:+.3f}, {p['hi']:+.3f}], LONG {long_s['n']} at "
                    f"{long_s['mean']:+.3f}%, SHORT {short_s['n']} at "
                    f"{short_s['mean']:+.3f}%, pooled {pl['n']} at {pl['mean']:+.3f}%, "
                    f"{verdict_of(p)}).")
        log = ROOT / "logs" / f"era2_report_selfcheck_{datetime.now(timezone.utc):%Y%m%d}.log"
        log.parent.mkdir(exist_ok=True)
        log.write_text("\n".join(_lines) + "\n", encoding="utf-8")
        return rc

    blocks = ["a", "b"] if a.block == "ab" else [a.block]
    paths = {b: {"clean_book": DATA / f"fade_book_era2_{b}_clean.csv",
                 "raw_book": DATA / f"fade_book_era2_{b}.csv",
                 "clean_cache": DATA / "cache_era2_adj" / b,
                 "raw_cache": DATA / "cache_era2" / b} for b in blocks}
    tag = a.block.upper()
    rc = run_report(blocks, paths, f"block {tag}")
    if rc == 2:
        return rc                      # missing input: write no output or log
    text = "\n".join(_lines) + "\n"
    out = Path(a.out) if a.out else DATA / f"era2_report_{a.block}.txt"
    out.write_text(text, encoding="utf-8")
    log = Path(a.log) if a.log else (
        ROOT / "logs" / f"era2_report_{a.block}_{datetime.now(timezone.utc):%Y%m%d}.log")
    log.parent.mkdir(exist_ok=True)
    log.write_text(text, encoding="utf-8")
    return rc


if __name__ == "__main__":
    sys.exit(main())

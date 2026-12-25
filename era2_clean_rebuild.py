#!/usr/bin/env python3
"""Clean, split-adjusted rebuild of a second-era block cache and book (new files only).

`docs/SECOND_ERA_PLAN.md` §4.4 fixes this step: after a block cache passes
`era2_cache_audit.py` and `era2_boundary_pool.py`, write a new adjusted copy
of the block cache and a new block book built on it with the pinned universe.
It does not edit the raw block cache, its raw book, `data/cache`, the first-era
cache/books, any rule, threshold or ledger.

PRE-REGISTRATION (written 2026-12-23, before the first block run):
  1. Mismatch names: rule A of `era2_cache_audit.py` (ratio = block cache close
     / data/cache close on shared dates between the raw block book's first and
     last session; a name is a mismatch if >= 2 dates have |ratio - 1| > 1%).
     Each mismatch name must be a constant factor (every mismatched date within
     5% of its median factor); otherwise the pattern is unexplained and the
     check fails. No expected set is written before the pull.
  2. Adjustment: for each mismatch name, on every block date t at or after
     that symbol's first 5m bar date, factor_t = data/cache close(t) / block
     cache close(t). Multiply o, h, l, c by factor_t on the 1d row for t and on
     every 5m bar dated t (New York date); volume is unchanged. A non-mismatch
     symbol's files are copied byte for byte.
  3. Clean-cache check over every symbol with data/cache history: adjusted
     names max |adjusted close / data/cache close - 1| <= 1%; copied names
     stay below rule A's threshold (no copied name with >= 2 block dates over
     1%); no symbol has a persistent > 5% ratio step inside the block window;
     single-day copied-name differences are printed.
  4. Clean book: rebuild with `fade_book_ext.build` on the adjusted cache with
     the pinned universe `data/sp500_symbols.csv` into the clean book path.
  5. Report (descriptive): row differences against the raw block book keyed
     on (session, symbol) - only in old, only in new, shared rows with a
     gap_pct change > 0.01 pp or a side / pnl / rvol change; summaries for the
     raw block, the clean block, the in-sample book, and both pooled samples
     (gross mean, session-clustered 95% interval, 10,000 draws, seed 20261128,
     win, total pp, LONG / SHORT).
  6. PASS (exit 0) if (1) holds with no unexplained mismatch, (3) holds, no
     ratio date is missing, and (4) builds at least one trade; otherwise FAIL
     (exit 1) with the reason. Missing input -> exit 2. In a selfcheck run the
     verdict also requires the expected mismatch set and the expected clean
     book md5 below.

Correction after the first Block A audit run (2026-12-24), labelled: a mismatch
name splits into levels at a disclosed in-block step (rule B of
`era2_cache_audit.py`); step (1) now requires each level to be a constant
factor within 5% instead of one factor over the whole block (DD 2025-11-03 and
HON 2025-10-30 each have two constant levels). Step (2) was already per-date
and is unchanged. The BNY ticker fault (`data/era2_bny_ticker_fault.txt`) is
fixed in the pull, so BNY is not a mismatch name after the fix. Thresholds,
paths and the selfcheck md5 are unchanged.

Selfcheck (written 2026-12-23, before the first block run): run the same
steps on the first era (`data/cache_oos`, `data/fade_book_oos.csv`) into a
temporary adjusted cache and book, and require the committed first-era clean
result: mismatch names equal the 12 expected names, 146 trades, md5
`7193dbb3c34d62d6d30d1045245e4096`, PASS (exit 0). It writes only its log. This
proves the code reproduces the reviewed first-era clean rebuild before any
new block is cleaned.

Paths (per block; see `docs/SECOND_ERA_PLAN.md` §3):
    raw cache     data/cache_era2/{block}
    raw book      data/fade_book_era2_{block}.csv
    clean cache   data/cache_era2_adj/{block}
    clean book    data/fade_book_era2_{block}_clean.csv
    output        data/era2_clean_rebuild_{block}.txt
    log           logs/era2_clean_rebuild_{block}_{YYYYMMDD}.log

Usage:
    python3 era2_clean_rebuild.py --block a
    python3 era2_clean_rebuild.py --selfcheck
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import statistics
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
REF = DATA / "cache"
BOOK = DATA / "fade_book_ext.csv"
UNIVERSE_NOTE = "data/sp500_symbols.csv"
RATIO_TOL = 0.01
MISMATCH_TOL = 0.05
STEP_REL = 0.05
FIELDS = ("t", "o", "h", "l", "c", "v")
ERA_MISMATCH = {"APH", "BDX", "BKNG", "BNY", "CRWD", "CVNA", "DD", "FDX",
                "HON", "KLAC", "MNST", "SPGI"}
ERA_CLEAN_MD5 = "7193dbb3c34d62d6d30d1045245e4096"

_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def bar_date(ts: int | float) -> str:
    return datetime.fromtimestamp(float(ts), NY).date().isoformat()


def load_daily(path: Path) -> dict[str, float]:
    j = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, float] = {}
    for t, c in zip(j.get("t", []), j.get("c", [])):
        if c is not None:
            out[bar_date(t)] = float(c)
    return out


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def scaled_bars(raw: dict, fac: dict[str, float], strict: bool,
                missing: list[str], tag: str) -> dict:
    """Copy raw bars, scaling OHLC by fac[date]; strict records missing dates."""
    out = {k: list(raw[k]) for k in FIELDS}
    for i, t in enumerate(raw["t"]):
        d = bar_date(t)
        f = fac.get(d)
        if f is None:
            if strict:
                missing.append(f"{tag} {d}")
            continue
        for k in ("o", "h", "l", "c"):
            if out[k][i] is not None:
                out[k][i] = float(out[k][i]) * f
    return out


def summary(rows: list[dict], label: str) -> None:
    import numpy as np
    import pandas as pd
    import fade_common as fc

    if not rows:
        say(f"  {label:26} n=  0")
        return
    pnl = np.array([float(r["pnl"]) for r in rows])
    sess = [r["session"] for r in rows]
    mean, lo, hi = fc.clustered(pd.Series(pnl), pd.Series(sess),
                               np.random.default_rng(20261128), 10_000)
    win = 100.0 * float((pnl > 0).mean())
    say(f"  {label:26} n={len(rows):3} sessions={len(set(sess)):3} "
        f"mean {mean:+.3f}%  95% CI [{lo:+.3f}, {hi:+.3f}]  win {win:.1f}%  "
        f"total {pnl.sum():+.2f}pp")


def rebuild(cache: Path, raw_book: Path, in_book: list[dict], adj: Path,
            clean_book: Path, expected_mismatch: set[str] | None,
            expected_md5: str | None, label: str) -> tuple[int, list[str]]:
    global _lines
    _lines = []
    for p in (cache, REF):
        if not p.exists():
            print(f"missing input: {p if p == cache else p.relative_to(ROOT)}")
            return 2, _lines
    if not raw_book.exists():
        print(f"missing input: {raw_book}")
        return 2, _lines
    block = read_csv(raw_book)
    if not block:
        print(f"missing input: {raw_book} is empty")
        return 2, _lines
    first = min(r["session"] for r in block)
    last = max(r["session"] for r in block)
    refs = {p.name[3:-5]: p for p in REF.glob("1d_*.json")}
    missing_dates: list[str] = []

    # 1. mismatch names (era2_cache_audit rule A) + constant-factor disclosure
    mismatch: set[str] = set()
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
        if len(big) >= 2:
            mismatch.add(name)
            cut = None
            for i in range(1, len(rs)):
                if ds[i] == first:
                    continue
                before, after = rs[i - 1], rs[i]
                tail = rs[i + 1:i + 3]
                stable = all(abs(v / after - 1.0) <= 0.03 for v in tail)
                if before > 0 and after > 0 and abs(after / before - 1.0) > STEP_REL and stable:
                    cut = i
                    break
            bounds = [0, cut, len(rs)] if cut is not None else [0, len(rs)]
            for lo, hi in zip(bounds, bounds[1:]):
                seg = [r for r in rs[lo:hi] if abs(r - 1.0) > RATIO_TOL]
                if not seg:
                    continue
                med = statistics.median(seg)
                worst = max(abs(r / med - 1.0) for r in seg) if med else float("inf")
                if worst > MISMATCH_TOL:
                    unexplained.append(f"{name}: a ratio level is not a constant factor "
                                       f"(max deviation {worst * 100:.2f}%)")
    mismatch_ok = expected_mismatch is None or mismatch == expected_mismatch

    # 2. per-date factors, then write the adjusted cache
    factors: dict[str, dict[str, float]] = {}
    for name in sorted(mismatch):
        ref = load_daily(REF / f"1d_{name}.json")
        five = cache / f"5m_{name}.json"
        boundary = "9999-99-99"
        if five.exists():
            boundary = min(bar_date(t) for t in
                           json.loads(five.read_text(encoding="utf-8"))["t"])
        raw = json.loads((cache / f"1d_{name}.json").read_text(encoding="utf-8"))
        fac: dict[str, float] = {}
        for t, c in zip(raw["t"], raw["c"]):
            d = bar_date(t)
            if d < boundary or d < first or d > last or c is None:
                continue
            if d not in ref or not ref[d]:
                missing_dates.append(f"{name} {d} (1d)")
                continue
            fac[d] = ref[d] / float(c)
        factors[name] = fac

    adj.mkdir(parents=True, exist_ok=True)
    for old in adj.glob("*.json"):          # this run's own derived cache
        old.unlink()
    for src in sorted(cache.glob("*.json")):
        name = src.name.split("_", 1)[1][:-5]
        dst = adj / src.name
        if name not in mismatch:
            shutil.copyfile(src, dst)
            continue
        raw = json.loads(src.read_text(encoding="utf-8"))
        is_5m = src.name.startswith("5m_")
        out = scaled_bars(raw, factors[name], is_5m, missing_dates,
                          f"{name} (5m)")
        dst.write_text(json.dumps(out), encoding="utf-8")

    # 3. clean-cache check over every symbol with data/cache daily history
    max_adj = max_copy = 0.0
    copy_worst = ("none", "-", 0.0)
    copy_over: list[str] = []
    steps: list[tuple[str, str]] = []
    compared = 0
    for f in sorted(cache.glob("1d_*.json")):
        name = f.name[3:-5]
        if name not in refs:
            continue
        adjd = load_daily(adj / f.name)
        ref = load_daily(refs[name])
        ds = sorted(d for d in adjd if first <= d <= last and d in ref and ref[d])
        if not ds:
            continue
        compared += 1
        ratios = [adjd[d] / ref[d] for d in ds]
        devs = [abs(r - 1.0) for r in ratios]
        if name in mismatch:
            max_adj = max(max_adj, max(devs))
        else:
            if max(devs) > max_copy:
                top = max(range(len(ds)), key=lambda i: devs[i])
                max_copy, copy_worst = devs[top], (name, ds[top], devs[top])
            if sum(1 for v in devs if v > RATIO_TOL) >= 2:
                copy_over.append(name)
        for i in range(1, len(ratios)):
            before, after = ratios[i - 1], ratios[i]
            stable = all(abs(v / after - 1.0) <= 0.03
                         for v in ratios[i + 1:i + 3])
            if before > 0 and abs(after / before - 1.0) > STEP_REL and stable:
                steps.append((name, ds[i]))
                break
    cache_ok = max_adj <= RATIO_TOL and not copy_over and not steps

    say(f"Clean adjusted rebuild, {label} (pre-registered 2026-12-23)")
    say(f"window {first} .. {last}; raw book {len(block)} trades")
    say(f"mismatch names ({len(mismatch)}): {', '.join(sorted(mismatch)) or 'none'}")
    say(f"adjusted files: {len(list(adj.glob('*.json')))}; missing ratio dates: "
        f"{len(missing_dates)}"
        + (f" ({', '.join(missing_dates[:5])})" if missing_dates else ""))
    say(f"clean-cache check ({compared} symbols compared with data/cache):")
    say(f"  adjusted names: max |adjusted/cache - 1| = {max_adj:.5f}")
    say(f"  copied names:   max |adjusted/cache - 1| = {copy_worst[2] * 100:.3f}% "
        f"on {copy_worst[0]} {copy_worst[1]}; names with >= 2 block dates > 1%: "
        f"{len(copy_over)}")
    say(f"  persistent >5% ratio steps inside the window: {len(steps)}"
        + (f" ({steps})" if steps else ""))

    # 4. clean book on the adjusted cache with the pinned universe
    import pandas as pd
    import entry_cost
    import fade_book_ext as fbe
    import top_volume as tv

    snap = pd.read_csv(tv.FALLBACK_LIST).fillna("").to_dict("records")
    entry_cost.load_universe = lambda path=None: snap
    fbe.EXT = adj
    rc = fbe.build(None, str(clean_book))
    if rc != 0 or not clean_book.exists():
        say(f"\nVERDICT: FAIL - clean book build returned {rc}")
        return 1, _lines
    clean = read_csv(clean_book)
    say(f"\nclean book: {len(clean)} trades over {len({r['session'] for r in clean})} "
        f"sessions, {len({r['symbol'] for r in clean})} symbols, "
        f"md5 {md5(clean_book)}")

    # 5. differences vs raw block book
    old_k = {(r["session"], r["symbol"]): r for r in block}
    new_k = {(r["session"], r["symbol"]): r for r in clean}
    only_old = sorted(set(old_k) - set(new_k))
    only_new = sorted(set(new_k) - set(old_k))
    gap_changed, field_changed = [], []
    for k in sorted(set(old_k) & set(new_k)):
        a, b = old_k[k], new_k[k]
        if abs(float(a["gap_pct"]) - float(b["gap_pct"])) > 0.01:
            gap_changed.append((k, float(a["gap_pct"]), float(b["gap_pct"])))
        if (a["side"] != b["side"] or abs(float(a["pnl"]) - float(b["pnl"])) > 0.01
                or abs(float(a["rvol"]) - float(b["rvol"])) > 1e-6):
            field_changed.append((k, a["side"], b["side"],
                                  float(a["pnl"]), float(b["pnl"])))
    say("\ndifferences vs raw block book (keyed on session, symbol):")
    say(f"  only in raw book ({len(only_old)}): "
        + (", ".join(f"{s} {n}" for s, n in only_old) or "none"))
    say(f"  only in clean book ({len(only_new)}): "
        + (", ".join(f"{s} {n}" for s, n in only_new) or "none"))
    say(f"  shared rows with gap change > 0.01 pp ({len(gap_changed)}):")
    for (s, n), a, b in gap_changed:
        say(f"    {s} {n:5} gap {a:+8.2f}% -> {b:+8.2f}%")
    say(f"  shared rows with side / pnl / rvol change ({len(field_changed)}):")
    for (s, n), sa, sb, pa, pb in field_changed:
        say(f"    {s} {n:5} side {sa}->{sb}  pnl {pa:+.2f}% -> {pb:+.2f}%")

    # 6. summaries (descriptive)
    say("\nsummaries (gross, session-clustered 95% CI, 10,000 draws, seed 20261128):")
    summary(block, "raw block")
    summary(clean, "clean block")
    summary(in_book, "in-sample book")
    summary(in_book + block, "raw pooled book+block")
    summary(in_book + clean, "clean pooled book+block")
    for side in ("LONG", "SHORT"):
        summary([r for r in clean if r["side"] == side], f"  clean block {side}")

    md5_ok = expected_md5 is None or (clean_book.exists() and md5(clean_book) == expected_md5)
    ok = (mismatch_ok and cache_ok and not missing_dates and len(clean) > 0
          and not unexplained and md5_ok)
    say("")
    if ok:
        say(f"VERDICT: PASS - {label}: {len(mismatch)} mismatch name(s) are constant "
            f"factors; adjusted names match data/cache (max deviation {max_adj:.5f}); "
            f"no copied name has >= 2 block dates over 1% (max single-day copied "
            f"difference {copy_worst[2] * 100:.2f}% on {copy_worst[0]} "
            f"{copy_worst[1]}); {len(steps)} persistent >5% ratio steps; the clean "
            f"book builds ({len(clean)} trades). The raw cache and raw book are "
            "unchanged; the clean cache and book are new files. Differences above "
            "are descriptive and no verdict on replication is given here.")
        rc_out = 0
    else:
        why = []
        if not mismatch_ok:
            why.append(f"mismatch set diff "
                       f"{sorted(mismatch ^ (expected_mismatch or set()))}")
        if unexplained:
            why.extend(unexplained)
        if max_adj > RATIO_TOL:
            why.append(f"adjusted names max dev {max_adj:.5f}")
        if copy_over:
            why.append(f"copied mismatch names {copy_over}")
        if steps:
            why.append(f"persistent steps {steps}")
        if missing_dates:
            why.append(f"{len(missing_dates)} missing ratio date(s)")
        if not clean:
            why.append("clean book empty")
        if not md5_ok:
            why.append(f"clean book md5 {md5(clean_book) if clean_book.exists() else 'missing'} "
                       f"!= expected {expected_md5}")
        say("VERDICT: FAIL - " + "; ".join(why))
        rc_out = 1
    return rc_out, _lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--block", choices=["a", "b"], default="a")
    ap.add_argument("--cache", default=None)
    ap.add_argument("--book", default=None)
    ap.add_argument("--adj", default=None)
    ap.add_argument("--clean-book", default=None)
    ap.add_argument("--tag", default=None)
    ap.add_argument("--out", default=None)
    ap.add_argument("--log", default=None)
    ap.add_argument("--selfcheck", action="store_true",
                    help="run the rules on the first-era cache against its known result")
    a = ap.parse_args(argv)

    if not BOOK.exists():
        print("missing input: data/fade_book_ext.csv")
        return 2
    in_book = read_csv(BOOK)

    if a.selfcheck:
        label = "selfcheck on the first era (data/cache_oos)"
        with tempfile.TemporaryDirectory() as tmp:
            tmpdir = Path(tmp)
            rc, lines = rebuild(DATA / "cache_oos", DATA / "fade_book_oos.csv", in_book,
                                tmpdir / "adj", tmpdir / "clean.csv",
                                ERA_MISMATCH, ERA_CLEAN_MD5, label)
        log = ROOT / "logs" / f"era2_clean_rebuild_selfcheck_{datetime.now(timezone.utc):%Y%m%d}.log"
        log.parent.mkdir(exist_ok=True)
        log.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return rc

    tag = a.tag or a.block
    cache = Path(a.cache) if a.cache else DATA / "cache_era2" / a.block
    raw_book = Path(a.book) if a.book else DATA / f"fade_book_era2_{a.block}.csv"
    adj = Path(a.adj) if a.adj else DATA / "cache_era2_adj" / a.block
    clean_book = Path(a.clean_book) if a.clean_book else \
        DATA / f"fade_book_era2_{a.block}_clean.csv"
    rc, lines = rebuild(cache, raw_book, in_book, adj, clean_book, None, None,
                        f"block {tag}")
    if rc == 2:
        return rc                      # missing input: write no output or log
    text = "\n".join(lines) + "\n"
    out = Path(a.out) if a.out else DATA / f"era2_clean_rebuild_{tag}.txt"
    out.write_text(text, encoding="utf-8")
    log = Path(a.log) if a.log else (
        ROOT / "logs" / f"era2_clean_rebuild_{tag}_{datetime.now(timezone.utc):%Y%m%d}.log")
    log.parent.mkdir(exist_ok=True)
    log.write_text(text, encoding="utf-8")
    return rc


if __name__ == "__main__":
    sys.exit(main())

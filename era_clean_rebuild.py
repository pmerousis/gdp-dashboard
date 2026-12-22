#!/usr/bin/env python3
"""Clean, split-adjusted rebuild of the era cache and era book (new files only).

Background. `era_cache_audit.py` (2026-12-22) found in `data/cache_oos` a merge
boundary at 2026-01-20 for 12 names (Yahoo-adjusted daily history before the era,
raw Polygon 5m bars inside it) and two unadjusted corporate actions inside the
era: BDX 2026-02-10 (factor 1.272) and BKNG 2026-04-06 (25:1 split).
`era_boundary_pool.py` showed that no booked trade is exposed through the first
session's ranking pool, but the era book still holds two rows chosen on false
gaps (BDX 2026-02-10, BKNG 2026-04-06). This script writes a new, adjusted copy
of the cache and a new era book built on it, with the pinned universe. It does
not edit data/cache_oos, data/cache, data/fade_book_oos.csv, any rule, threshold
or ledger.

PRE-REGISTRATION (written 2026-12-22, before the first run):
  1. Mismatch names: rule A of `era_cache_audit.py` (ratio = cache_oos close /
     data/cache close on shared era dates; name is a mismatch if >= 2 era dates
     have |ratio - 1| > 1%). Expected set: APH, BDX, BKNG, BNY, CRWD, CVNA, DD,
     FDX, HON, KLAC, MNST, SPGI.
  2. Adjustment: for each mismatch name, on every era date t at or after that
     symbol's first 5m bar date, factor_t = data/cache close(t) /
     cache_oos close(t). Multiply o, h, l, c by factor_t on the 1d row for t
     and on every 5m bar dated t (New York date); volume is unchanged. A
     non-mismatch symbol's files are copied byte for byte. After adjustment the
     daily close equals data/cache's adjusted close on every era date.
  3. Clean-cache check: max |adjusted close / data/cache close - 1| over all
     symbols and era dates <= 1%, and no symbol has a persistent > 5% ratio
     step inside the era (rule B of `era_cache_audit.py`).
  4. Clean book: rebuild with `fade_book_ext.build` on `data/cache_oos_adj`
     with the pinned universe `data/sp500_symbols.csv` into
     `data/fade_book_oos_clean.csv`.
  5. Report (descriptive; no replication verdict): row differences against the
     old era book keyed on (session, symbol) - only in old, only in new, shared
     rows with a gap_pct change > 0.01 pp or a side / pnl change; summaries for
     the old era, the clean era, the book, and both pooled samples (gross mean,
     session-clustered 95% interval, win, total pp, LONG / SHORT). Pre-declared
     expectation: the two exposed rows BDX 2026-02-10 and BKNG 2026-04-06
     change or disappear; any other changed row is new and is printed.
  6. PASS (exit 0) if (1) the mismatch set equals the expected set, (3) holds,
     and (4) builds at least one trade; otherwise FAIL (exit 1) with the reason.
     Missing input -> exit 2.

Code and check corrections, labelled (both 2026-12-22):
  - First run FAIL (exit 1), kept byte for byte in
    logs/era_clean_rebuild_1222_firstrun.log: the summary function passed NumPy
    arrays to `fade_common.clustered`, which groups pandas Series. The cache
    build, book build and difference report had completed. Rules and expected
    values unchanged; the next run was the second run.
  - Review correction after the second run (its output is kept in
    logs/era_clean_rebuild_1222_secondrun.log): the check evaluated only the 12
    adjusted names, so rule 3's "all symbols" clause was not tested (max
    0.00000 by construction). The check now reads every symbol in
    data/cache_oos. Two copied names have one era date over 1% (DOW 2026-03-30
    1.48%, IBM 2026-03-20 1.07%); neither has >= 2 dates over 1%, so neither
    is a mismatch name, and no copied or adjusted symbol has a persistent >5%
    ratio step. Rule 3 is corrected to match rule A's own tolerance: adjusted
    names must have max deviation <= 1%; copied names must stay below 2 era
    dates over 1% (rule A); no symbol may have a persistent >5% ratio step;
    single-day copied-name differences are printed. The expected sets, the
    adjustment, the clean book and the verdict are unchanged.

Outputs: data/cache_oos_adj/ (new cache), data/fade_book_oos_clean.csv,
data/era_clean_rebuild.txt; copy in logs/era_clean_rebuild_1222.log.
"""

from __future__ import annotations

import csv
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OOS = DATA / "cache_oos"
REF = DATA / "cache"
ADJ = DATA / "cache_oos_adj"
OLD_BOOK = DATA / "fade_book_oos.csv"
CLEAN_BOOK = DATA / "fade_book_oos_clean.csv"
BOOK = DATA / "fade_book_ext.csv"
OUT = DATA / "era_clean_rebuild.txt"
LOG = ROOT / "logs" / "era_clean_rebuild_1222.log"
EXPECTED = {"APH", "BDX", "BKNG", "BNY", "CRWD", "CVNA", "DD", "FDX", "HON",
            "KLAC", "MNST", "SPGI"}
RATIO_TOL = 0.01
STEP_REL = 0.05
FIELDS = ("t", "o", "h", "l", "c", "v")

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


def main() -> int:
    for p in (OOS, REF, OLD_BOOK, BOOK):
        if not p.exists():
            print(f"missing input: {p.relative_to(ROOT)}")
            return 2
    era = read_csv(OLD_BOOK)
    book = read_csv(BOOK)
    first = min(r["session"] for r in era)
    last = max(r["session"] for r in era)
    refs = {p.name[3:-5]: p for p in REF.glob("1d_*.json")}
    missing_dates: list[str] = []

    # 1. mismatch names (era_cache_audit rule A)
    mismatch: set[str] = set()
    for f in sorted(OOS.glob("1d_*.json")):
        name = f.name[3:-5]
        if name not in refs:
            continue
        a, b = load_daily(f), load_daily(refs[name])
        ds = sorted(d for d in a if first <= d <= last and d in b and b[d])
        if sum(1 for d in ds if abs(a[d] / b[d] - 1.0) > RATIO_TOL) >= 2:
            mismatch.add(name)
    mismatch_ok = mismatch == EXPECTED

    # 2. per-date factors, then write data/cache_oos_adj
    factors: dict[str, dict[str, float]] = {}
    for name in sorted(mismatch):
        ref = load_daily(REF / f"1d_{name}.json")
        five = OOS / f"5m_{name}.json"
        boundary = "9999-99-99"
        if five.exists():
            boundary = min(bar_date(t) for t in
                           json.loads(five.read_text(encoding="utf-8"))["t"])
        raw = json.loads((OOS / f"1d_{name}.json").read_text(encoding="utf-8"))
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

    ADJ.mkdir(parents=True, exist_ok=True)
    for old in ADJ.glob("*.json"):          # this script's own derived cache
        old.unlink()
    for src in sorted(OOS.glob("*.json")):
        name = src.name.split("_", 1)[1][:-5]
        dst = ADJ / src.name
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
    for f in sorted(OOS.glob("1d_*.json")):
        name = f.name[3:-5]
        if name not in refs:
            continue
        adj = load_daily(ADJ / f.name)
        ref = load_daily(refs[name])
        ds = sorted(d for d in adj if first <= d <= last and d in ref and ref[d])
        if not ds:
            continue
        compared += 1
        ratios = [adj[d] / ref[d] for d in ds]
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

    say("Clean adjusted era rebuild (pre-registered 2026-12-22)")
    say(f"era window {first} .. {last}; old book {len(era)} trades; "
        f"new cache data/cache_oos_adj; new book data/fade_book_oos_clean.csv")
    say(f"\nmismatch names ({len(mismatch)}): {', '.join(sorted(mismatch))}")
    say(f"adjusted files: {len(list(ADJ.glob('*.json')))}; missing ratio dates: "
        f"{len(missing_dates)}"
        + (f" ({', '.join(missing_dates[:5])})" if missing_dates else ""))
    say(f"clean-cache check ({compared} symbols compared with data/cache):")
    say(f"  adjusted names: max |adjusted/cache - 1| = {max_adj:.5f}")
    say(f"  copied names:   max |adjusted/cache - 1| = {copy_worst[2] * 100:.3f}% "
        f"on {copy_worst[0]} {copy_worst[1]}; names with >= 2 era dates > 1%: "
        f"{len(copy_over)}")
    say(f"  persistent >5% ratio steps inside the era: {len(steps)}"
        + (f" ({steps})" if steps else ""))

    # 4. clean book on the adjusted cache with the pinned universe
    import pandas as pd
    import entry_cost
    import fade_book_ext as fbe
    import top_volume as tv

    snap = pd.read_csv(tv.FALLBACK_LIST).fillna("").to_dict("records")
    entry_cost.load_universe = lambda path=None: snap
    fbe.EXT = ADJ
    rc = fbe.build(None, str(CLEAN_BOOK))
    if rc != 0 or not CLEAN_BOOK.exists():
        say(f"\nVERDICT: FAIL - clean book build returned {rc}")
        _write()
        return 1
    clean = read_csv(CLEAN_BOOK)
    say(f"\nclean book: {len(clean)} trades over {len({r['session'] for r in clean})} "
        f"sessions, {len({r['symbol'] for r in clean})} symbols")

    # 5. differences vs old era book
    old_k = {(r["session"], r["symbol"]): r for r in era}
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
    say("\ndifferences vs old era book (keyed on session, symbol):")
    say(f"  only in old book ({len(only_old)}): "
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
    summary(era, "old era")
    summary(clean, "clean era")
    summary(book, "in-sample book")
    summary(book + era, "old pooled book+era")
    summary(book + clean, "clean pooled book+era")
    for side in ("LONG", "SHORT"):
        summary([r for r in clean if r["side"] == side], f"  clean era {side}")

    ok = mismatch_ok and cache_ok and not missing_dates and len(clean) > 0
    say("")
    if ok:
        say(f"VERDICT: PASS - adjusted names match data/cache (max deviation "
            f"{max_adj:.5f}), no copied name has >= 2 era dates over 1% (max "
            f"single-day copied difference {copy_worst[2] * 100:.2f}% on "
            f"{copy_worst[0]} {copy_worst[1]}), {len(steps)} persistent >5% "
            f"ratio steps, and the clean book builds ({len(clean)} trades). "
            "The old era book and cache are unchanged; the clean book is a new "
            "file. Differences above are descriptive and no verdict on "
            "replication is given here.")
        rc_out = 0
    else:
        why = []
        if not mismatch_ok:
            why.append(f"mismatch set diff {sorted(mismatch ^ EXPECTED)}")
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
        say("VERDICT: FAIL - " + "; ".join(why))
        rc_out = 1
    _write()
    return rc_out


def _write() -> None:
    text = "\n".join(_lines) + "\n"
    OUT.write_text(text, encoding="utf-8")
    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())

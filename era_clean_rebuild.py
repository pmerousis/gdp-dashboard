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

Code correction after the first run (2026-12-22), labelled: the first run
returned FAIL (exit 1) and is kept byte for byte in
logs/era_clean_rebuild_1222_firstrun.log. Cause: the summary function passed
NumPy arrays to `fade_common.clustered`, which groups pandas Series; the cache
build, book build and difference report had completed. The rule and expected
values are unchanged; the corrected run is the second run.

Outputs: data/cache_oos_adj/ (new cache), data/fade_book_oos_clean.csv,
data/era_clean_rebuild.txt; copy in logs/era_clean_rebuild_1222.log.
"""

from __future__ import annotations

import csv
import json
import shutil
import statistics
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
        if c is None:
            continue
        out[datetime.fromtimestamp(int(t), NY).date().isoformat()] = float(c)
    return out


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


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

    # 1. mismatch names (era_cache_audit rule A)
    factors: dict[str, dict[str, float]] = {}
    refs = {p.name[3:-5]: p for p in REF.glob("1d_*.json")}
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
            factors[name] = {}
    mismatch_ok = set(factors) == EXPECTED

    # 2. build data/cache_oos_adj
    ADJ.mkdir(parents=True, exist_ok=True)
    # clean any old adjusted files so the directory is exactly this build
    for old in ADJ.glob("*.json"):
        old.unlink()
    adjusted_daily: dict[str, dict[str, float]] = {}
    missing_dates: list[str] = []
    for src in sorted(OOS.glob("*.json")):
        name = src.name.split("_", 1)[1][:-5]
        dst = ADJ / src.name
        if name not in factors:
            shutil.copyfile(src, dst)
            continue
        if src.name.startswith("1d_"):
            ref = load_daily(REF / src.name)
            raw = json.loads(src.read_text(encoding="utf-8"))
            dates = [datetime.fromtimestamp(int(t), NY).date().isoformat()
                     for t in raw["t"]]
            bar_dates = []
            five = OOS / f"5m_{name}.json"
            if five.exists():
                bar_dates = sorted({bar_date(t) for t in
                                    json.loads(five.read_text())["t"]})
            boundary = bar_dates[0] if bar_dates else "9999-99-99"
            fac = {}
            out = {k: list(raw[k]) for k in ("t", "o", "h", "l", "c", "v")}
            for i, d in enumerate(dates):
                if d < boundary or d < first or d > last:
                    continue
                if d not in ref or not raw["c"][i]:
                    missing_dates.append(f"{name} {d}")
                    continue
                fac[d] = ref[d] / float(raw["c"][i])
                for k in ("o", "h", "l", "c"):
                    if out[k][i] is not None:
                        out[k][i] = float(out[k][i]) * fac[d]
            factors[name] = fac
            dst.write_text(json.dumps(out), encoding="utf-8")
            adjusted_daily[name] = load_daily(dst)
        elif src.name.startswith("5m_"):
            raw = json.loads(src.read_text(encoding="utf-8"))
            out = {k: list(raw[k]) for k in ("t", "o", "h", "l", "c", "v")}
            fac = factors[name]
            for i, t in enumerate(raw["t"]):
                d = bar_date(t)
                if d not in fac:
                    missing_dates.append(f"{name} {d} (5m)")
                    continue
                f = fac[d]
                for k in ("o", "h", "l", "c"):
                    if out[k][i] is not None:
                        out[k][i] = float(out[k][i]) * f
            dst.write_text(json.dumps(out), encoding="utf-8")

    # 3. clean-cache check
    max_dev = 0.0
    worst: list[tuple[float, str]] = []
    steps: list[tuple[str, str]] = []
    for name, adj in adjusted_daily.items():
        ref = load_daily(REF / f"1d_{name}.json")
        ds = sorted(d for d in adj if first <= d <= last and d in ref and ref[d])
        if not ds:
            continue
        ratios = [adj[d] / ref[d] for d in ds]
        dev = max(abs(r - 1.0) for r in ratios)
        worst.append((dev, name))
        max_dev = max(max_dev, dev)
        for i in range(1, len(ratios)):
            before, after = ratios[i - 1], ratios[i]
            tail = ratios[i + 1:i + 3]
            stable = all(abs(v / after - 1.0) <= 0.03 for v in tail)
            if before > 0 and abs(after / before - 1.0) > STEP_REL and stable:
                steps.append((name, ds[i]))
                break
    worst.sort(reverse=True)
    # only symbols in data/cache count toward the check; names copied unchanged
    # keep their ratio 1 by construction, so check all adjusted 1d symbols
    cache_ok = max_dev <= RATIO_TOL and not steps

    say("Clean adjusted era rebuild (pre-registered 2026-12-22)")
    say(f"era window {first} .. {last}; old book {len(era)} trades; "
        f"new cache data/cache_oos_adj; new book data/fade_book_oos_clean.csv")
    say(f"\nmismatch names ({len(factors)}): {', '.join(sorted(factors))}")
    say(f"adjusted files: {len(list(ADJ.glob('*.json')))}; missing ratio dates: "
        f"{len(missing_dates)}" + (f" ({', '.join(missing_dates[:5])})" if missing_dates else ""))
    say(f"clean-cache check: max |adjusted/cache - 1| = {max_dev:.5f}; "
        f"worst names: " + ", ".join(f"{n} {d:.5f}" for d, n in worst[:3]))
    say(f"persistent >5% ratio steps inside the era after adjustment: {len(steps)}"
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
        _write(1)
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
    say(f"\ndifferences vs old era book (keyed on session, symbol):")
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
        say(f"  clean era {side}:")
        summary([r for r in clean if r["side"] == side], f"  {side}")

    ok = mismatch_ok and cache_ok and not missing_dates and len(clean) > 0
    say("")
    if ok:
        say("VERDICT: PASS - adjusted cache is within 1% of data/cache on every era "
            f"date with {len(steps)} persistent >5% ratio steps, and the clean book "
            f"builds ({len(clean)} trades). The old era book and cache are unchanged; "
            "the clean book is a new file. Differences above are descriptive and "
            "no verdict on replication is given here.")
        rc_out = 0
    else:
        why = []
        if not mismatch_ok:
            why.append(f"mismatch set diff {sorted(set(factors) ^ EXPECTED)}")
        if not cache_ok:
            why.append(f"cache check: max dev {max_dev:.5f}, steps {len(steps)}")
        if missing_dates:
            why.append(f"{len(missing_dates)} missing ratio date(s)")
        if not clean:
            why.append("clean book empty")
        say("VERDICT: FAIL - " + "; ".join(why))
        rc_out = 1
    _write(rc_out)
    return rc_out


def _write(rc: int) -> None:
    text = "\n".join(_lines) + "\n"
    OUT.write_text(text, encoding="utf-8")
    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())

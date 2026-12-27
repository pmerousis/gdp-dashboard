#!/usr/bin/env python3
"""Clean rebuild for the nine-name daily price-segment fault (new files only).

Follow-up item 6 of the 2026-12-22 ranked list. `paper_data_check.py` found
that data/cache_ext daily closes differ from data/cache by a near-constant
factor on nine names over multi-day segments in 2026-05-04..2026-09-03
(APH, CRWD, CVNA, DD, FDX, HON, KLAC, MNST, SPGI), and the 5-minute feed
carries the same prices. This script builds a corrected copy of the cache in
a NEW directory and rebuilds the ATR book, the ORB book and the daily panel
beside the old ones, so any secondary-book conclusion that depends on the
fault becomes visible.

Pre-registered rule, written 2026-12-27 before the first run:
  - Fault set and windows: paper_data_check.EXPECTED_SEGMENTS (nine names,
    first..last date). Reference: data/cache daily close.
  - Factor per date d: factor(d) = data/cache close(d) / cache_ext close(d).
    Require |factor(d) / median_factor - 1| <= 1% on every fault date;
    otherwise FAIL (the fault is not the documented constant segment).
  - New cache data/cache_ext_adj: copy of data/cache_ext; for the nine names
    only, every 5-minute bar and every daily row whose New York date is in
    [first, last] has o, h, l, c multiplied by factor(date); volume is not
    changed. All other files, dates and names are copied unchanged. The old
    cache_ext is never edited.
  - Verification: on every fault date and for each of the nine names, the
    adjusted daily close and the adjusted last 5-minute bar close must equal
    the data/cache close within 1e-6 relative; otherwise FAIL.
  - Rebuilds (new output names; old books stay untouched):
      ATR book:  atr_book.main() defaults, EXT = adjusted cache
                 -> data/atr_book_trades_clean.csv, data/atr_book_clean.txt
      ORB book:  orb_record_ext.main() on the adjusted cache, with the
                 universe pinned to the frozen data/sp500_symbols.csv (see
                 the correction note below)
                 -> data/orb_record_ext_clean.csv
      Daily panel: daily_panel.py on a staging directory holding the old fade,
                 top-20 and burst inputs, the clean ORB book and the cache
                 calendar -> data/daily_panel_clean.{csv,txt,html}
  - PASS when: every factor is constant (rule above), the adjusted cache
    matches data/cache on every fault date (rule above), all three clean
    outputs build, and every old input file is byte-identical before and
    after. Otherwise FAIL, exit 1.
  - Old-versus-clean differences are printed for information only. No book
    conclusion, rule, threshold, forward log, lock or ledger is changed, and
    every old book and cache stays as it is.

First run (2026-12-27): FAIL on a comparison helper only (the ATR book has
more than one trade on some (entry_date, symbol) keys and the shared-trade
lookup returned several rows); kept in logs/fault_clean_rebuild_1227_firstrun.log.
The rule is unchanged; the comparison now groups by (entry_date, symbol).

Labelled correction (2026-12-27, after the first full run kept in
logs/fault_clean_rebuild_1227_run2_universe.log): orb_record_ext.main()
reads the live Wikipedia S&P 500 list at run time. That list now has 503
names and no longer holds AES, MOS and TECH, which are in the old ORB book
(built 2026-11-25: 502 symbols, 2860 picks) and in the frozen
 data/sp500_symbols.csv. The rebuild therefore changed 21 picks and 6 filled
stops on non-fault names, and the daily panel with them, with nothing to do
with the nine-name fault. The ORB rebuild now passes the frozen file to
load_universe(path), so the comparison isolates the fault. The rule and the
ATR and cache numbers are not changed by this correction.

Second labelled correction (2026-12-27, after the run kept in
logs/fault_clean_rebuild_1227_run3_frozen_universe.log): the frozen file is a
2026-11-01 snapshot (503 names) and holds KVUE; the old ORB run of 2026-11-25
panelled 502 symbols and had no KVUE row (its live list of that day did not
hold KVUE), so KVUE was the one extra panel and swapped one pick on
2026-09-11 (PM -1.087% gross) for KVUE (+0.393%). KVUE is not a fault name.
The ORB rebuild now omits KVUE from the frozen list so the universe matches
the old run (502 panelled symbols); the rule, the ATR numbers and the
adjusted cache are not changed.

Outputs: data/fault_clean_rebuild.txt; copy in logs/fault_clean_rebuild_1227.log;
per-step stdout in logs/fault_clean_rebuild_{atr,orb,panel}_1227.log.
Exit codes: 0 PASS, 1 FAIL, 2 missing input.

Usage:
    python3 fault_clean_rebuild.py
"""

from __future__ import annotations

import contextlib
import csv
import hashlib
import json
import shutil
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from paper_data_check import EXPECTED_SEGMENTS

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
EXT = DATA / "cache_ext"
CLEAN = DATA / "cache_ext_adj"
CACHE_1D = DATA / "cache"
OUT = DATA / "fault_clean_rebuild.txt"
LOG = ROOT / "logs" / "fault_clean_rebuild_1227.log"
NY = ZoneInfo("America/New_York")

OLD_FILES = [
    DATA / "atr_book_trades.csv",
    DATA / "orb_record_ext.csv",
    DATA / "daily_panel.csv",
    DATA / "fade_book_ext.csv",
]
_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def md5_of(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def ny_date(t_seconds: float) -> str:
    return datetime.fromtimestamp(float(t_seconds), NY).date().isoformat()


def daily_closes(folder: Path, sym: str) -> dict[str, float]:
    j = json.loads((folder / f"1d_{sym}.json").read_text(encoding="utf-8"))
    return {ny_date(t): float(c) for t, c in zip(j["t"], j["c"])}


def sessions_spy() -> list[str]:
    j = json.loads((EXT / "5m_SPY.json").read_text(encoding="utf-8"))
    return sorted({ny_date(t) for t in j["t"]})


def adjust_cache() -> tuple[dict[str, dict[str, float]], list[str]]:
    """Write the adjusted cache; return per-name factors and any FAIL reasons."""
    fails: list[str] = []
    factors: dict[str, dict[str, float]] = {}
    say("1. adjusted cache data/cache_ext_adj (copy of cache_ext, nine names rescaled)")
    if CLEAN.exists():
        shutil.rmtree(CLEAN)
    shutil.copytree(EXT, CLEAN)
    for sym, (fac_expected, first, last) in EXPECTED_SEGMENTS.items():
        ref = daily_closes(CACHE_1D, sym)
        ext = daily_closes(EXT, sym)
        dates = sorted(d for d in ext if first <= d <= last)
        if not dates:
            fails.append(f"{sym}: no fault dates in cache_ext")
            continue
        raw = {d: ref[d] / ext[d] for d in dates if d in ref and ext[d] != 0}
        med = sorted(raw.values())[len(raw) // 2]
        worst = max(abs(v / med - 1.0) for v in raw.values())
        say(f"  {sym:5} {len(dates):3d} dates {first}..{last}  factor {med:.6f} "
            f"(recorded {fac_expected:.3f})  max |factor/median-1| {worst * 100:.3f}%")
        if worst > 0.01:
            fails.append(f"{sym}: factor not constant (worst {worst * 100:.3f}%)")
        if abs(med - fac_expected) / fac_expected > 0.02:
            fails.append(f"{sym}: factor {med:.6f} does not match recorded {fac_expected}")
        factors[sym] = raw
        fmap = {d: raw.get(d, med) for d in dates}

        # 5-minute bars
        p5 = EXT / f"5m_{sym}.json"
        j5 = json.loads(p5.read_text(encoding="utf-8"))
        for i, t in enumerate(j5["t"]):
            d = ny_date(t)
            f = fmap.get(d)
            if f is not None:
                for k in ("o", "h", "l", "c"):
                    j5[k][i] = j5[k][i] * f
        (CLEAN / f"5m_{sym}.json").write_text(json.dumps(j5), encoding="utf-8")

        # daily rows
        p1 = EXT / f"1d_{sym}.json"
        j1 = json.loads(p1.read_text(encoding="utf-8"))
        for i, t in enumerate(j1["t"]):
            d = ny_date(t)
            f = fmap.get(d)
            if f is not None:
                for k in ("o", "h", "l", "c"):
                    j1[k][i] = j1[k][i] * f
        (CLEAN / f"1d_{sym}.json").write_text(json.dumps(j1), encoding="utf-8")
    return factors, fails


def verify_cache() -> tuple[list[str], float]:
    """Adjusted daily and last 5m close vs data/cache close on every fault date."""
    fails: list[str] = []
    maxdev = 0.0
    for sym, (_, first, last) in EXPECTED_SEGMENTS.items():
        ref = daily_closes(CACHE_1D, sym)
        adj1 = daily_closes(CLEAN, sym)
        j5 = json.loads((CLEAN / f"5m_{sym}.json").read_text(encoding="utf-8"))
        last5: dict[str, float] = {}
        for t, c in zip(j5["t"], j5["c"]):
            last5[ny_date(t)] = float(c)
        for d in sorted(x for x in adj1 if first <= x <= last and x in ref):
            dev1 = abs(adj1[d] / ref[d] - 1.0)
            maxdev = max(maxdev, dev1)
            if dev1 > 1e-6:
                fails.append(f"{sym} {d}: adjusted 1d close differs {dev1:.2e}")
            dev5 = abs(last5.get(d, float("nan")) / ref[d] - 1.0)
            maxdev = max(maxdev, dev5)
            if not (dev5 <= 1e-6):
                fails.append(f"{sym} {d}: adjusted 5m last close differs {dev5:.2e}")
    return fails, maxdev


def exposure(df: pd.DataFrame, datecol: str, payoff: str, rev: dict[str, str]) -> list[tuple]:
    out = []
    d = pd.to_datetime(df[datecol]).dt.strftime("%Y-%m-%d")
    for sym, (_, first, last) in EXPECTED_SEGMENTS.items():
        sub = df[df["symbol"].astype(str) == sym]
        lo, hi = first, rev[sym]
        hit = sub[(d[sub.index] >= lo) & (d[sub.index] <= hi)]
        for i, r in hit.iterrows():
            cls = "boundary" if d[i] in (lo, hi) else "interior"
            val = float(r[payoff]) if pd.notna(r.get(payoff)) else float("nan")
            out.append((sym, d[i], cls, val))
    return out


def run_step(name: str, fn) -> tuple[int, str]:
    log = ROOT / "logs" / f"fault_clean_rebuild_{name}_1227.log"
    buf = []
    with log.open("w", encoding="utf-8") as fh, contextlib.redirect_stdout(fh):
        rc = fn()
    text = log.read_text(encoding="utf-8")
    tail = [ln for ln in text.splitlines() if ln.strip()][-2:]
    return rc, " | ".join(tail)


def main() -> int:
    for p in [EXT / f"1d_{s}.json" for s in EXPECTED_SEGMENTS] + \
             [EXT / f"5m_{s}.json" for s in EXPECTED_SEGMENTS] + \
             [CACHE_1D / f"1d_{s}.json" for s in EXPECTED_SEGMENTS] + \
             [EXT / "5m_SPY.json", DATA / "nov_top20_candidates.csv",
              DATA / "burst_book_trades.csv"] + OLD_FILES:
        if not p.exists():
            print(f"missing input: {p.relative_to(ROOT)}")
            return 2
    before = {str(p): md5_of(p) for p in OLD_FILES}
    cal = sessions_spy()
    rev: dict[str, str] = {}
    for sym, (_, _, last) in EXPECTED_SEGMENTS.items():
        after = [d for d in cal if d > last]
        rev[sym] = after[0] if after else last

    say("Clean rebuild for the nine-name daily price-segment fault (rule 2026-12-27)")
    say(f"fault names: {len(EXPECTED_SEGMENTS)}; windows from paper_data_check.EXPECTED_SEGMENTS")
    say("reversion days: " + ", ".join(f"{s} {rev[s]}" for s in EXPECTED_SEGMENTS))
    factors, fails = adjust_cache()
    vfails, maxdev = verify_cache()
    fails += vfails
    say(f"\n2. verification: max relative deviation of adjusted close vs data/cache "
        f"on fault dates = {maxdev:.2e} (PASS limit 1e-6); "
        f"{'OK' if not vfails else str(len(vfails)) + ' problem(s)'}")

    # ---- 3. ATR book
    say("\n3. ATR book rebuild on the adjusted cache")
    clean_atr = DATA / "atr_book_trades_clean.csv"
    clean_atr_report = DATA / "atr_book_clean.txt"
    for p in (clean_atr, clean_atr_report):
        if p.exists():
            p.unlink()

    def atr_run() -> int:
        import atr_book
        atr_book.EXT = CLEAN
        atr_book.TRADES = clean_atr
        atr_book.REPORT = clean_atr_report
        return atr_book.main([])

    rc_atr, atr_tail = run_step("atr", atr_run)
    say(f"  rc {rc_atr}; {atr_tail}")
    if rc_atr != 0 or not clean_atr.exists():
        fails.append(f"ATR rebuild failed (rc {rc_atr})")

    # ---- 4. ORB book
    say("\n4. ORB book rebuild on the adjusted cache")
    clean_orb = DATA / "orb_record_ext_clean.csv"
    if clean_orb.exists():
        clean_orb.unlink()

    def orb_run() -> int:
        import filter_research
        import orb_record_ext
        from top_volume import load_universe
        frozen = DATA / "sp500_symbols.csv"
        uni = [e for e in load_universe(frozen) if e["symbol"] != "KVUE"]
        orb_record_ext.load_universe = lambda _: uni
        print(f"ORB universe: frozen {frozen.relative_to(ROOT)} minus KVUE "
              f"({len(uni)} names; old run panelled 502 symbols)")
        orb_record_ext.OUT = clean_orb
        filter_research.CACHE = CLEAN
        orb_record_ext._BARS.clear()
        return orb_record_ext.main()

    rc_orb, orb_tail = run_step("orb", orb_run)
    say(f"  rc {rc_orb}; {orb_tail}")
    if rc_orb != 0 or not clean_orb.exists():
        fails.append(f"ORB rebuild failed (rc {rc_orb})")

    # ---- 5. daily panel on the clean ORB book
    say("\n5. Daily panel rebuild (clean ORB book; fade, top-20, burst inputs unchanged)")
    clean_panel = {ext: DATA / f"daily_panel_clean.{ext}" for ext in ("csv", "txt", "html")}
    for p in clean_panel.values():
        if p.exists():
            p.unlink()

    def panel_run() -> int:
        import daily_panel as dp
        with tempfile.TemporaryDirectory() as td:
            stage = Path(td)
            shutil.copy(DATA / "fade_book_ext.csv", stage / "fade_book_ext.csv")
            shutil.copy(clean_orb, stage / "orb_record_ext.csv")
            shutil.copy(DATA / "nov_top20_candidates.csv", stage / "nov_top20_candidates.csv")
            shutil.copy(DATA / "burst_book_trades.csv", stage / "burst_book_trades.csv")
            (stage / "cache_ext").mkdir()
            shutil.copy(EXT / "5m_AAPL.json", stage / "cache_ext" / "5m_AAPL.json")
            dp.DATA = stage
            rc = dp.main()
            if rc == 0:
                for ext, target in clean_panel.items():
                    shutil.copy(stage / f"daily_panel.{ext}", target)
            return rc

    rc_panel, panel_tail = run_step("panel", panel_run)
    say(f"  rc {rc_panel}; {panel_tail}")
    if rc_panel != 0 or not clean_panel["csv"].exists():
        fails.append(f"daily panel rebuild failed (rc {rc_panel})")

    # ---- 6. old vs clean, information only
    if clean_atr.exists() and clean_orb.exists() and clean_panel["csv"].exists():
        old_atr, new_atr = pd.read_csv(DATA / "atr_book_trades.csv"), pd.read_csv(clean_atr)
        old_orb, new_orb = pd.read_csv(DATA / "orb_record_ext.csv"), pd.read_csv(clean_orb)
        old_pan, new_pan = pd.read_csv(DATA / "daily_panel.csv"), pd.read_csv(clean_panel["csv"])

        say("\n6. old vs clean (information only; no book conclusion is changed)")
        say(f"  ATR book: old {len(old_atr)} trades, mean {old_atr.pnl.mean():+.3f}%, "
            f"total {old_atr.pnl.sum():+.1f}pp, md5 {before[str(DATA / 'atr_book_trades.csv')][:8]}  |  "
            f"clean {len(new_atr)} trades, mean {new_atr.pnl.mean():+.3f}%, "
            f"total {new_atr.pnl.sum():+.1f}pp, md5 {md5_of(clean_atr)[:8]}")
        eo = exposure(old_atr, "entry_date", "pnl", rev)
        en = exposure(new_atr, "entry_date", "pnl", rev)
        bo = [x for x in eo if x[2] == "boundary"]; bn = [x for x in en if x[2] == "boundary"]
        io = [x for x in eo if x[2] == "interior"]; inn = [x for x in en if x[2] == "interior"]
        say(f"    nine-name rows: old boundary {len(bo)} (sum {sum(x[3] for x in bo):+.2f}pp), "
            f"interior {len(io)} (sum {sum(x[3] for x in io):+.2f}pp)  |  "
            f"clean boundary {len(bn)} (sum {sum(x[3] for x in bn):+.2f}pp), "
            f"interior {len(inn)} (sum {sum(x[3] for x in inn):+.2f}pp)")
        ko = set(zip(old_atr.entry_date, old_atr.symbol))
        kn = set(zip(new_atr.entry_date, new_atr.symbol))
        say(f"    trade keys: only old {len(ko - kn)}, only clean {len(kn - ko)}, "
            f"shared {len(ko & kn)}")
        if ko - kn:
            say("    only old (first 12): " + ", ".join(f"{s} {d}" for d, s in sorted(ko - kn)[:12]))
        if kn - ko:
            say("    only clean (first 12): " + ", ".join(f"{s} {d}" for d, s in sorted(kn - ko)[:12]))
        g_old = old_atr.groupby(["entry_date", "symbol"], as_index=False).agg(
            count=("pnl", "size"), sum=("pnl", "sum"))
        g_new = new_atr.groupby(["entry_date", "symbol"], as_index=False).agg(
            count=("pnl", "size"), sum=("pnl", "sum"))
        mg = g_old.merge(g_new, on=["entry_date", "symbol"], suffixes=("_o", "_n"), how="inner")
        mg = mg[(mg["count_o"] != mg["count_n"])
                | ((mg["sum_o"] - mg["sum_n"]).abs() > 1e-9)].sort_values(["entry_date", "symbol"])
        changed = list(mg.itertuples(index=False))
        say(f"    shared (entry_date, symbol) groups with changed count or pnl sum: {len(changed)}"
            + ((" (" + ", ".join(f"{r.symbol} {r.entry_date} {r.sum_o:+.2f}->{r.sum_n:+.2f}"
                                 for r in changed[:8]) + ")") if changed else ""))
        atr_moved = (len(old_atr) != len(new_atr)) or bool(changed)
        say(f"    ATR conclusion affected by the fault: {'YES' if atr_moved else 'NO'}")

        so = old_orb.dropna(subset=["bias_pnl"]); sn = new_orb.dropna(subset=["bias_pnl"])
        say(f"  ORB book: old {len(so)} filled trades, mean {so.bias_pnl.mean():+.3f}% gross, "
            f"net {so.bias_pnl.mean() - 0.18:+.3f}%, md5 {before[str(DATA / 'orb_record_ext.csv')][:8]}  |  "
            f"clean {len(sn)} filled trades, mean {sn.bias_pnl.mean():+.3f}% gross, "
            f"net {sn.bias_pnl.mean() - 0.18:+.3f}%, md5 {md5_of(clean_orb)[:8]}")
        eo2 = exposure(so, "session", "bias_pnl", rev)
        en2 = exposure(sn, "session", "bias_pnl", rev)
        say(f"    nine-name filled rows: old boundary {sum(1 for x in eo2 if x[2] == 'boundary')}, "
            f"interior {sum(1 for x in eo2 if x[2] == 'interior')}  |  "
            f"clean boundary {sum(1 for x in en2 if x[2] == 'boundary')}, "
            f"interior {sum(1 for x in en2 if x[2] == 'interior')}")
        mo = old_orb.merge(new_orb, on=["symbol", "session"], how="outer",
                           suffixes=("_o", "_c"), indicator=True)
        both = mo[mo._merge == "both"]
        pnl_moved = both[(both.bias_side_o.fillna("") != both.bias_side_c.fillna(""))
                         | ((both.bias_pnl_o.fillna(-9e9) - both.bias_pnl_c.fillna(-9e9)).abs() > 1e-9)]
        exit_moved = both[(both.exit_o - both.exit_c).abs() > 1e-9]
        say(f"    ORB rows: old only {int((mo._merge == 'left_only').sum())}, "
            f"clean only {int((mo._merge == 'right_only').sum())}, "
            f"shared {len(both)}; shared rows with changed side or bias_pnl: {len(pnl_moved)}; "
            f"shared rows with changed exit price only: {len(exit_moved)}")
        say(f"    ORB book identical after the fix (file md5): "
            f"{'YES' if md5_of(clean_orb) == before[str(DATA / 'orb_record_ext.csv')] else 'NO'}")

        say(f"  Daily panel: old {len(old_pan)} rows, md5 {before[str(DATA / 'daily_panel.csv')][:8]}  |  "
            f"clean {len(new_pan)} rows, md5 {md5_of(clean_panel['csv'])[:8]}")
        for s in ("fade", "orb", "top20", "burst"):
            go, gn = old_pan[old_pan.strategy == s], new_pan[new_pan.strategy == s]
            say(f"    {s:5} old {len(go):4d} rows net ${go.usd.sum():+,.0f}  |  "
                f"clean {len(gn):4d} rows net ${gn.usd.sum():+,.0f}")
        eo3 = exposure(old_pan, "session", "net", rev)
        en3 = exposure(new_pan, "session", "net", rev)
        say(f"    nine-name panel rows: old boundary {sum(1 for x in eo3 if x[2] == 'boundary')}, "
            f"interior {sum(1 for x in eo3 if x[2] == 'interior')}  |  "
            f"clean boundary {sum(1 for x in en3 if x[2] == 'boundary')}, "
            f"interior {sum(1 for x in en3 if x[2] == 'interior')}")
        say(f"    Daily panel identical after the fix: "
            f"{'YES' if md5_of(clean_panel['csv']) == before[str(DATA / 'daily_panel.csv')] else 'NO'}")
        say("    (fade/top-20/burst inputs are the old books; the fade book's two boundary "
            "rows stay disclosed and are not part of this rebuild)")

    # ---- 7. old files untouched
    after = {str(p): md5_of(p) for p in OLD_FILES}
    changed_old = [Path(k).name for k in before if before[k] != after[k]]
    say(f"\n7. old files unchanged: {'YES' if not changed_old else 'NO - ' + ', '.join(changed_old)}")
    if changed_old:
        fails.append(f"old files changed: {changed_old}")
    say("   new files: data/cache_ext_adj/, data/atr_book_trades_clean.csv, "
        "data/atr_book_clean.txt, data/orb_record_ext_clean.csv, "
        "data/daily_panel_clean.csv/.txt/.html")

    say("")
    if fails:
        say(f"VERDICT: FAIL - {len(fails)} problem(s)")
        for x in fails:
            say(f"  - {x}")
        rc = 1
    else:
        say("VERDICT: PASS - the adjusted cache matches data/cache on every fault date "
            "(nine names, constant factors), all three clean outputs build, and every "
            "old file is unchanged. Old-vs-clean differences are printed above for "
            "information only; no rule, book conclusion or ledger changed.")
        rc = 0
    text = "\n".join(_lines) + "\n"
    OUT.write_text(text, encoding="utf-8")
    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text(text, encoding="utf-8")
    print(f"\nwrote {OUT.relative_to(ROOT)} and {LOG.relative_to(ROOT)}")
    return rc


if __name__ == "__main__":
    sys.exit(main())

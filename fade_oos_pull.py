#!/usr/bin/env python3
"""A second, independent sample of the fade, taken from before the book's window.

Every figure this desk quotes comes from 2026-05-04..2026-11-24. Until November
existed as a forward session there was no data the rule had never been fitted on,
so "does it still work" could only be answered by waiting. Polygon serves two
years of 5-minute aggregates, and the book starts in May 2026, so the seven
months before it are an untouched era that no study in this repo has ever read:
Dec 2024 through April 2026 is data *older* than the book, never used to pick a
threshold, a cut, an exit or a filter.

The era is not chosen freely. The free plan returns about 13,000 bars per page
whatever `limit` asks for, one request per symbol per page, at 5 requests/minute.
A window wider than roughly 70 sessions costs a second page for every one of the
~506 symbols, which doubles a 100-minute pull. `--start` is therefore set to the
widest window that still fits one page, and that is a data-availability fact, not
a choice made after seeing a result.

Conventions are the book's, not new ones:

    data/pm_oos/5m/{SYM}.json     raw Polygon RTH pull for the era, resumable
    data/cache_oos/5m_{SYM}.json  the flat columnar cache the pipeline reads
    data/cache_oos/1d_{SYM}.json  Yahoo daily before the era start, plus daily
                                  bars summed from the era's own 5-minute bars

The universe for --run is pinned to `data/sp500_symbols.csv`, as in
`forward_cache.py` and the reproduction checks. `era_repro_check.py` checks
that the pinned rebuild is byte-identical to the committed era book.

The last point is the same 0.5-0.75x volume-scale trap `fade_book_ext.py`
documents: `filter_research.symbol_panel` divides the 09:30 bar's volume by a
14-day mean of *daily* volume, so daily volume inside the window must come from
the same feed as the bar or RVOL is scaled per symbol and the top-20 changes.

Nothing is edited. `fade_book_ext.build` is called with its cache directory
pointed at `data/cache_oos`, exactly as it points at `data/cache_ext`.

Usage:
    python3 fade_oos_pull.py --status                # coverage without fetching
    python3 fade_oos_pull.py --limit 3               # smoke test
    python3 fade_oos_pull.py                         # full era pull (~100 min)
    python3 fade_oos_pull.py --build                 # cache_oos from the pull
    python3 fade_oos_pull.py --run                   # the fade book on the era
    python3 fade_oos_pull.py --report                # era versus in-sample book
    python3 fade_oos_pull.py --guard                 # audit cache_oos + daily cache

Guard rule, written 2026-12-22 before the first run: `--guard` runs
`era_cache_audit.py` and `corporate_action_audit.py --guard` from the repo root
and prints each exit code. Exit 0 only if both exit 0; exit 1 if either fails;
exit 2 if a script is missing. Run it after every era pull or `--build`, and
treat a nonzero exit as a stop: the era cache must hold only the documented
merge-boundary names, in-era corporate-action steps and exposed rows.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OOS5 = DATA / "pm_oos" / "5m"
CACHE_OOS = DATA / "cache_oos"
YAHOO = DATA / "cache"
BOOK = DATA / "fade_book_ext.csv"
OOS_BOOK = DATA / "fade_book_oos.csv"

# The widest window that fits one page per symbol (~13k bars for ~70 sessions).
START, END = "2026-01-20", "2026-05-01"      # END is exclusive
RPM = 5.0
RTH_OPEN, RTH_END = dtime(9, 30), dtime(15, 55)
NOTIONAL = 10_000.0


# --------------------------------------------------------------------------- #
# Window helpers
# --------------------------------------------------------------------------- #
def start_ms(day: str) -> int:
    return int(datetime.combine(date.fromisoformat(day), RTH_OPEN, NY)
               .timestamp() * 1000)


def end_ms(day: str) -> int:
    """END is exclusive, so the last session's 15:55 bar is still included."""
    return int(datetime.combine(date.fromisoformat(day), dtime(0, 0), NY)
               .timestamp() * 1000)


def rth_only(bars: list[dict]) -> list[dict]:
    """Keep 09:30-15:55 bars on 5-minute boundaries, drop vw/n to save space."""
    out = []
    for b in bars:
        hm = datetime.fromtimestamp(b["t"] / 1000, NY).time()
        if RTH_OPEN <= hm <= RTH_END and hm.minute % 5 == 0 and hm.second == 0:
            out.append({"t": b["t"], "o": b["o"], "h": b["h"],
                        "l": b["l"], "c": b["c"], "v": b["v"]})
    out.sort(key=lambda r: r["t"])
    return out


def path_for(symbol: str) -> Path:
    return OOS5 / f"{symbol.replace('^', '_').replace('/', '_')}.json"


def covered(path: Path, lo: int, hi: int) -> bool:
    if not path.exists() or path.stat().st_size < 40:
        return False
    try:
        head = json.loads(path.read_text())
    except json.JSONDecodeError:
        return False
    return head.get("from", 1 << 62) <= lo and head.get("to", 0) >= hi


def write(path: Path, lo: int, hi: int, bars: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"from": lo, "to": hi, "bars": bars}))
    tmp.replace(path)


# --------------------------------------------------------------------------- #
# 1. Pull
# --------------------------------------------------------------------------- #
def fetch(start: str, end: str, rpm: float, limit: int | None) -> int:
    import premarket_volume as pv
    import pm_history as ph

    key = pv.api_key()
    if not key:
        print("POLYGON_API_KEY is not set")
        return 1
    lo, hi = start_ms(start), end_ms(end)
    syms = ph.universe()
    todo = [s for s in syms if not covered(path_for(s), lo, hi)]
    if limit:
        todo = todo[:limit]
    print(f"{len(syms)} symbols in the universe, {len(todo)} to fetch, "
          f"window {start}..{end} at {rpm:.0f}/min", flush=True)
    if not todo:
        return 0

    limiter = pv.RateLimit(rpm)
    t0 = time.time()
    empty, failed = [], []
    for i, sym in enumerate(todo, 1):
        try:
            bars = pv._fetch_from(sym, lo, hi, key, limiter, pv.HOSTS[0])
        except SystemExit as exc:                 # auth or host refusal
            print(f"  {sym}: {exc}", flush=True)
            return 2
        except ConnectionError as exc:
            failed.append(sym)
            print(f"  {sym}: {exc}", flush=True)
            continue
        rth = rth_only(bars)
        if not rth:
            empty.append(sym)
            continue
        write(path_for(sym), lo, hi, rth)
        if i % 5 == 0 or i == len(todo):
            done = time.time() - t0
            eta = done / i * (len(todo) - i) / 60
            print(f"  {i}/{len(todo)} {sym} bars={len(rth)} "
                  f"elapsed={done / 60:.0f}m eta={eta:.0f}m", flush=True)

    print(f"done: {len(todo) - len(empty) - len(failed)} cached, "
          f"{len(empty)} without RTH bars, {len(failed)} failed", flush=True)
    if empty:
        print(f"  no RTH bars: {', '.join(empty[:20])}", flush=True)
    if failed:
        print(f"  failed: {', '.join(failed[:20])}", flush=True)
    return 0 if not failed else 3


# --------------------------------------------------------------------------- #
# 2. cache_oos in the format the pipeline already reads
# --------------------------------------------------------------------------- #
def build() -> int:
    import fade_book_ext as fbe

    CACHE_OOS.mkdir(parents=True, exist_ok=True)
    names = [p.stem.split("_", 1)[1] for p in sorted(YAHOO.glob("1d_*.json"))]
    written = copied = 0
    for name in names:
        symbol = "^" + name[1:] if name.startswith("_") else name
        src = path_for(symbol)
        if not src.exists():
            # An index ticker with no Polygon 5m pull keeps the Yahoo daily file.
            dst = CACHE_OOS / f"1d_{name}.json"
            if not dst.exists():
                dst.write_text((YAHOO / f"1d_{name}.json").read_text())
                copied += 1
            continue
        bars = json.loads(src.read_text())["bars"]
        if not bars:
            continue
        dst5 = CACHE_OOS / f"5m_{name}.json"
        payload = {k: [b[k] for b in bars]
                   for k in ("t", "o", "h", "l", "c", "v")}
        payload["t"] = [t // 1000 for t in payload["t"]]   # ms -> s for the readers
        dst5.write_text(json.dumps(payload))

        # Daily volume inside the era must come from the era's own bars.
        daily = fbe.daily_rows(bars)
        first = datetime.fromtimestamp(bars[0]["t"] / 1000, NY).date()
        old = json.loads((YAHOO / f"1d_{name}.json").read_text())
        if "v" not in old:
            old["v"] = [0] * len(old["t"])
        keep = [i for i, t in enumerate(old["t"])
                if datetime.fromtimestamp(t, NY).date() < first]
        merged = {k: [old[k][i] for i in keep] + [r[k] for r in daily]
                  for k in ("t", "o", "h", "l", "c", "v")}
        (CACHE_OOS / f"1d_{name}.json").write_text(json.dumps(merged))
        written += 1
    print(f"cache_oos: {written} symbols written, {copied} index files copied")
    return 0 if written else 1


# --------------------------------------------------------------------------- #
# 3. The book, on the era, through the unchanged pipeline
# --------------------------------------------------------------------------- #
def run() -> int:
    import pandas as pd
    import entry_cost
    import fade_book_ext as fbe
    import top_volume as tv

    if not CACHE_OOS.exists() or not any(CACHE_OOS.glob("5m_*.json")):
        print("data/cache_oos is empty; run: python3 fade_oos_pull.py --build")
        return 1
    snap = pd.read_csv(tv.FALLBACK_LIST).fillna("").to_dict("records")
    entry_cost.load_universe = lambda path=None: snap
    fbe.EXT = CACHE_OOS
    return fbe.build(None, str(OOS_BOOK))


# --------------------------------------------------------------------------- #
# 4. Era versus in-sample, on the same statistics
# --------------------------------------------------------------------------- #
def _summary(book, label: str, draws: int = 10_000, seed: int = 20261128) -> dict:
    import numpy as np
    import pandas as pd
    import fade_common as fc

    b = book.copy()
    b["session"] = pd.to_datetime(b.session).dt.date
    rng = np.random.default_rng(seed)
    mean, lo, hi = fc.clustered(b.pnl, b.session, rng, draws)
    groups = b.groupby("session").size()
    win = float((b.pnl > 0).mean() * 100)
    dollars = float((b.pnl / 100 * NOTIONAL).sum())
    return {"label": label, "n": len(b), "sessions": len(groups),
            "mean": mean, "lo": lo, "hi": hi, "win": win,
            "dollars": dollars, "per_session": len(b) / len(groups),
            "worst": float(b.pnl.min()), "best": float(b.pnl.max()),
            "trades_s": groups.to_dict()}


def _block(b: dict) -> str:
    return (f"  {b['label']:22} n={b['n']:3} sessions={b['sessions']:3} "
            f"mean={b['mean']:+.3f}% 95% CI [{b['lo']:+.3f}, {b['hi']:+.3f}] "
            f"win={b['win']:.1f}% ${b['dollars']:+,.0f} "
            f"({b['per_session']:.2f}/session)")


def report(drop_first: int = 0) -> int:
    """Era result beside the in-sample book, same statistic, same seed."""
    import numpy as np
    import pandas as pd
    import fade_common as fc

    if not OOS_BOOK.exists():
        print(f"{OOS_BOOK} does not exist; run --run first")
        return 1
    ins = fc.read_book()
    oos = pd.read_csv(OOS_BOOK)
    oos["session"] = pd.to_datetime(oos.session).dt.date
    if drop_first:
        # The era's first ~14 sessions get their 14-day volume baseline partly
        # from Yahoo daily bars, which scale differently from Polygon's 5m sums.
        keep = sorted(oos.session.unique())[drop_first:]
        before = len(oos)
        oos = oos[oos.session.isin(keep)].reset_index(drop=True)
        print(f"dropping the first {drop_first} sessions: {before} -> {len(oos)} trades")

    print("=== the fade, both samples, identical rule and settlement ===")
    a, b = _summary(ins, "in-sample book"), _summary(oos, "out-of-sample era")
    print(_block(a))
    print(_block(b))

    rng = np.random.default_rng(20261128)
    d = b["mean"] - a["mean"]
    # Cluster bootstrap of the difference: resample each sample's sessions.
    ga = [g.to_numpy(float) for _, g in ins.groupby("session")["pnl"]]
    gb = [g.to_numpy(float) for _, g in oos.groupby("session")["pnl"]]
    out = np.empty(4000)
    for i in range(4000):
        pa = rng.integers(0, len(ga), len(ga))
        pb = rng.integers(0, len(gb), len(gb))
        out[i] = (np.concatenate([gb[j] for j in pb]).mean()
                  - np.concatenate([ga[j] for j in pa]).mean())
    print(f"\n  era minus book: {d:+.3f}%  95% CI "
          f"[{np.percentile(out, 2.5):+.3f}, {np.percentile(out, 97.5):+.3f}]")

    print("\n=== era composition ===")
    for col, label in (("side", "side"), ("gap_pct", "gap band")):
        if col == "gap_pct":
            band = pd.cut(oos.gap_pct.abs(), [3, 6, 10, 15, 100],
                          labels=["3-6%", "6-10%", "10-15%", ">=15%"])
            for name, g in oos.groupby(band, observed=True):
                print(f"  gap {str(name):7} n={len(g):3} {g.pnl.mean():+.3f}%  "
                      f"win {(g.pnl > 0).mean() * 100:.0f}%")
        else:
            for name, g in oos.groupby(label):
                print(f"  {str(name):7} n={len(g):3} {g.pnl.mean():+.3f}%  "
                      f"win {(g.pnl > 0).mean() * 100:.0f}%")

    print("\n=== era concentration and months ===")
    oos["ym"] = pd.to_datetime(oos.session).dt.to_period("M").astype(str)
    for ym, g in oos.groupby("ym"):
        print(f"  {ym}  n={len(g):3} sessions={g.session.nunique():3} "
              f"{g.pnl.mean():+.3f}%  total {g.pnl.sum():+.1f}%")
    top = oos.pnl.nlargest(10).sum()
    print(f"  top 10 trades = {top:.1f} of {oos.pnl.sum():.1f} points "
          f"({100 * top / oos.pnl.sum():.0f}% of the total)"
          if oos.pnl.sum() else "  top 10 trades: no total")
    print(f"  best {oos.pnl.max():+.2f}%  worst {oos.pnl.min():+.2f}%")

    print("\n=== era at the two cost conventions ===")
    for cost_bps in (2.86, 18.0):
        net = oos.pnl - cost_bps / 100.0                 # pnl is in percent
        rng2 = np.random.default_rng(20261128)
        m, lo, hi = fc.clustered(net, oos.session, rng2, 10_000)
        dollars = (net / 100 * NOTIONAL).sum()
        print(f"  {cost_bps:5.2f} bps: {m:+.3f}% [{lo:+.3f}, {hi:+.3f}]  "
              f"${dollars:+,.0f}")

    print("\n=== era by rvol rank inside the top 20 ===")
    if "rvol" in oos:
        q = pd.qcut(oos.rvol, 4, labels=["q1 low", "q2", "q3", "q4 high"])
        for name, g in oos.groupby(q, observed=True):
            print(f"  {str(name):8} n={len(g):3} {g.pnl.mean():+.3f}%  "
                  f"win {(g.pnl > 0).mean() * 100:.0f}%")
    return 0


# --------------------------------------------------------------------------- #
# 5. Coverage
# --------------------------------------------------------------------------- #
def status(start: str = START, end: str = END) -> int:
    import pm_history as ph

    lo, hi = start_ms(start), end_ms(end)
    syms = ph.universe()
    ok = [s for s in syms if covered(path_for(s), lo, hi)]
    sessions: set[date] = set()
    if ok:
        bars = json.loads(path_for(ok[0]).read_text())["bars"]
        sessions = {datetime.fromtimestamp(b["t"] / 1000, NY).date() for b in bars}
    print(f"{len(ok)}/{len(syms)} symbols cached for {start}..{end}")
    if sessions:
        print(f"  reference symbol: {len(sessions)} sessions "
              f"({min(sessions)} .. {max(sessions)})")
    print(f"  cache_oos: {len(list(CACHE_OOS.glob('5m_*.json'))) if CACHE_OOS.exists() else 0} 5m files")
    return 0


def guard() -> int:
    """Run the two cache audits after an era pull or build (rule in the docstring)."""
    checks = [("era_cache_audit", ["era_cache_audit.py"]),
              ("corporate_action_guard", ["corporate_action_audit.py", "--guard"])]
    missing = [cmd[0] for _, cmd in checks if not (ROOT / cmd[0]).exists()]
    if missing:
        print(f"missing script(s): {', '.join(missing)}")
        return 2
    first = 0
    for label, cmd in checks:
        res = subprocess.run([sys.executable, *cmd], cwd=ROOT)
        print(f"guard {label}: rc={res.returncode}", flush=True)
        if res.returncode != 0 and first == 0:
            first = res.returncode
    return first


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--start", default=START)
    ap.add_argument("--end", default=END, help="exclusive")
    ap.add_argument("--rpm", type=float, default=RPM)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--drop-first", type=int, default=0,
                    help="with --report: skip the era's first N sessions")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--guard", action="store_true",
                    help="run era_cache_audit.py and corporate_action_audit.py --guard")
    a = ap.parse_args(argv)
    if a.guard:
        return guard()
    if a.status:
        return status(a.start, a.end)
    if a.build:
        return build()
    if a.run:
        return run()
    if a.report:
        return report(a.drop_first)
    return fetch(a.start, a.end, a.rpm, a.limit)


if __name__ == "__main__":
    sys.exit(main())

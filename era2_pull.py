#!/usr/bin/env python3
"""Pull, build and run an older 5-minute block before the first era (era 2).

`docs/SECOND_ERA_PLAN.md` (written 2026-12-22) fixes two blocks older than the
first era (2026-01-20 .. 2026-04-30), each with its own raw pull, cache, audits
and book:

    block a   2025-07-01 .. 2026-01-20 (end exclusive)   ~139 sessions
    block b   2025-03-03 .. 2025-07-01 (end exclusive)   ~83 sessions

Block B's start is the first date the plan served on 2026-12-23
(`gap_inputs_probe.py` run 12: 2025-03-03 HTTP 200; 2024-12-16 HTTP 403). The
pull day re-probes that date before Block B. `--start/--end` override a block
window; no date is borrowed from another feed.

This file is pre-registered, written before any older data exists. It changes
no rule, threshold, book, forward log, lock or ledger, and it does not edit
`fade_oos_pull.py`: it redirects that module's directories for this process
and reuses its pull, cache-build and book-build code unchanged. The universe
is pinned to `data/sp500_symbols.csv` for the fetch and for `--run`, as in the
era and forward rebuilds.

Paths (per block, so the two samples stay separate; labelled path detail of
`docs/SECOND_ERA_PLAN.md` §3, which named single `data/cache_era2` and
`data/fade_book_era2.csv` paths):

    data/pm_era2/{block}/5m/{SYM}.json     raw RTH Polygon pull, resumable
    data/cache_era2/{block}/5m_{SYM}.json  flat columnar cache
    data/cache_era2/{block}/1d_{SYM}.json  Yahoo daily before the block's first
                                           5m bar plus daily rows summed from the
                                           block's own 5m bars (RVOL baseline)
    data/fade_book_era2_{block}.csv        raw-block book (unchanged pipeline)

The raw pull and both caches are rebuildable raw feeds and are gitignored; the
book, audit outputs and logs are committed.

Decision rule for `--shape`, written before the first run (2026-12-23):
  Read the block's raw pull. Report: symbol count with bars, sessions and
  bars per session from the reference symbol (the symbol with the most bars),
  universe symbols with no bars, and every session with fewer than 78 RTH
  bars (declared 1 pm early closes and full closures are expected to appear
  there; an ordinary session is reported as a gap). Exit 0 when the report is
  written and at least one symbol has bars; exit 2 when the raw pull is
  missing or empty. The report is `data/era2_pull_shape_{block}.txt` and a
  copy in `logs/era2_pull_shape_{block}_{YYYYMMDD}.log`.

Smoke test (2026-12-23): `--fetch --block a --limit 3` fetched ABT, MMM and
one more symbol for 2025-07-01..2026-01-20; each returned 139 sessions (78 RTH
bars on ordinary sessions; the three declared early closes 2025-07-03,
2025-11-28 and 2025-12-24 carry 48, 47 and 44 bars). Log:
`logs/era2_pull_smoke_1223.log`.

Data correction after the first Block A audit (2026-12-24), labelled:
Polygon's aggregates under ticker BNY for 2025-03..2026-02 are a different
issuer (price ~$10, volume ~30-100k/day, no bars 2026-02-09..2026-05-29);
Polygon's BK series is Bank of New York Mellon and matches the reference daily
BNY series in `data/cache` to the cent (2025-07-01 close 90.65, volume
4,343,324 vs 4,343,100; 2026-05-01 close 133.78). BNY Mellon's Polygon history
moved from BK to BNY by 2026-06-01 (Polygon BNY 2026-06-01 close 142.59 equals
`data/cache` 142.59), so the forward window (2026-11-25 onward) uses BNY
directly. Blocks a and b end before the switch and fetch the symbol BNY under
the vendor ticker BK, stored in the BNY path (`BLOCK_TICKER_ALIAS`). Evidence:
`data/era2_bny_ticker_fault.txt`; the first Block A audit run (wrong issuer,
FAIL) is kept in `logs/era2_cache_audit_a_20261224_firstrun.log`. The first-era
BNY cache held the same wrong issuer for 14 sessions (2026-01-20..2026-02-06)
and produced 0 trades in the era raw and clean books; old files are not edited.

Key preflight, before any request on `--fetch`: a missing key, or a value
containing a URL separator or whitespace (or longer than 80 characters), stops
with exit 3 and fetches nothing. The key value is never printed.

Exit codes:
    0  action done (fetch with no failed symbols; build/run/shape/status ok)
    1  fetch permission/auth refusal, or build/run failed
    2  missing input, or auth/host refusal during fetch
    3  fetch or preflight with a missing or link-shaped key; or some symbols
       failed after retries (the pull stays resumable)
  argparse bad argument exits 2.

Usage:
    python3 era2_pull.py --preflight --block a
    python3 era2_pull.py --status --block a
    python3 era2_pull.py --fetch --block a --limit 3      # smoke test, ~1 min
    python3 era2_pull.py --fetch --block a                # full block, 3.5-5 h
    python3 era2_pull.py --shape --block a
    python3 era2_pull.py --build --block a
    python3 era2_pull.py --run --block a
    python3 era2_pull.py --guard --block a
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import fade_oos_pull as fop

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
UNIVERSE = DATA / "sp500_symbols.csv"
BLOCKS = {
    "a": ("2025-07-01", "2026-01-20"),
    "b": ("2025-03-03", "2025-07-01"),
}
# Vendor ticker used in place of the pinned symbol for block pulls (see the
# data correction in the docstring): Polygon's BNY aggregates are a different
# issuer before BNY Mellon's 2026 ticker switch; BK carries the same company.
BLOCK_TICKER_ALIAS = {
    ("a", "BNY"): "BK",
    ("b", "BNY"): "BK",
}


def raw_dir(block: str) -> Path:
    return DATA / "pm_era2" / block / "5m"


def cache_dir(block: str) -> Path:
    return DATA / "cache_era2" / block


def book_path(block: str) -> Path:
    return DATA / f"fade_book_era2_{block}.csv"


def use_block(block: str) -> None:
    """Point the reused fade_oos_pull code at this block's directories."""
    fop.OOS5 = raw_dir(block)
    fop.CACHE_OOS = cache_dir(block)
    fop.OOS_BOOK = book_path(block)


def key_shape_problem(key: str | None) -> str | None:
    if not key:
        return "POLYGON_API_KEY is not set"
    if "://" in key or "/" in key or len(key) > 80 or any(c.isspace() for c in key):
        return (f"the saved secret does not look like an API key ({len(key)} chars; "
                "contains a URL separator or whitespace, or is too long). "
                "Save the bare key in Settings -> Project settings -> Secrets as "
                "POLYGON_API_KEY")
    return None


def saved_key() -> str | None:
    v = os.environ.get("POLYGON_API_KEY") or os.environ.get("MASSIVE_API_KEY")
    return v.strip() if v else None


def universe() -> list[str]:
    """Pinned snapshot stocks plus any index ticker with a Yahoo daily file."""
    from top_volume import load_universe

    stocks = [e["symbol"] for e in load_universe(UNIVERSE)]
    names = [p.stem.split("_", 1)[1] for p in sorted(fop.YAHOO.glob("1d_*.json"))]
    index_syms = ["^" + n[1:] for n in names if n.startswith("_")]
    seen, out = set(), []
    for s in stocks + index_syms:
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out


def window(block: str, start: str | None, end: str | None) -> tuple[str, str]:
    lo, hi = BLOCKS[block]
    return (start or lo), (end or hi)


def status(block: str, start: str, end: str) -> int:
    lo, hi = fop.start_ms(start), fop.end_ms(end)
    syms = universe()
    ok = [s for s in syms if fop.covered(fop.path_for(s), lo, hi)]
    sessions = set()
    if ok:
        bars = json.loads(fop.path_for(ok[0]).read_text())["bars"]
        sessions = {datetime.fromtimestamp(b["t"] / 1000, fop.NY).date() for b in bars}
    print(f"block {block.upper()} window {start}..{end} (end exclusive)")
    print(f"  raw: {len(ok)}/{len(syms)} symbols cached "
          f"({len(list(raw_dir(block).glob('*.json'))) if raw_dir(block).exists() else 0} "
          "raw files on disk)")
    if sessions:
        print(f"  reference symbol: {len(sessions)} sessions "
              f"({min(sessions)} .. {max(sessions)})")
    cdir = cache_dir(block)
    print(f"  cache: {len(list(cdir.glob('5m_*.json'))) if cdir.exists() else 0} 5m files, "
          f"{len(list(cdir.glob('1d_*.json'))) if cdir.exists() else 0} 1d files")
    print(f"  book: {'yes' if book_path(block).exists() else 'no'}")
    return 0


def fetch(block: str, start: str, end: str, rpm: float, limit: int | None) -> int:
    import premarket_volume as pv

    key = saved_key()
    problem = key_shape_problem(key)
    if problem:
        print(f"fetch NOT started - {problem}")
        return 3
    lo, hi = fop.start_ms(start), fop.end_ms(end)
    syms = universe()
    todo = [s for s in syms if not fop.covered(fop.path_for(s), lo, hi)]
    if limit:
        todo = todo[:limit]
    print(f"block {block.upper()} window {start}..{end} (end exclusive): "
          f"{len(syms)} symbols in the pinned universe, {len(todo)} to fetch, "
          f"{rpm:.0f}/min", flush=True)
    if not todo:
        return 0
    limiter = pv.RateLimit(rpm)
    t0 = time.time()
    empty, failed = [], []
    for i, sym in enumerate(todo, 1):
        vendor = BLOCK_TICKER_ALIAS.get((block, sym), sym)
        if vendor != sym:
            print(f"  {sym}: fetched under vendor ticker {vendor} "
                  "(Polygon BNY carries a different issuer before the 2026 switch)",
                  flush=True)
        try:
            bars = pv._fetch_from(vendor, lo, hi, key, limiter, pv.HOSTS[0])
        except SystemExit as exc:                 # auth or host refusal
            print(f"  {sym}: {exc}", flush=True)
            return 2
        except ConnectionError as exc:
            failed.append(sym)
            print(f"  {sym}: {exc}", flush=True)
            continue
        rth = fop.rth_only(bars)
        if not rth:
            empty.append(sym)
            continue
        fop.write(fop.path_for(sym), lo, hi, rth)
        if i % 5 == 0 or i == len(todo):
            done = time.time() - t0
            eta = done / i * (len(todo) - i) / 60
            print(f"  {i}/{len(todo)} {sym} bars={len(rth)} "
                  f"elapsed={done / 60:.0f}m eta={eta:.0f}m", flush=True)
    print(f"done: {len(todo) - len(empty) - len(failed)} cached, "
          f"{len(empty)} without RTH bars, {len(failed)} failed", flush=True)
    if empty:
        print(f"  no RTH bars: {', '.join(empty[:20])}"
              f"{' ...' if len(empty) > 20 else ''}", flush=True)
    if failed:
        print(f"  failed: {', '.join(failed[:20])}"
              f"{' ...' if len(failed) > 20 else ''}", flush=True)
    return 0 if not failed else 3


def shape(block: str, start: str, end: str) -> int:
    rdir = raw_dir(block)
    if not rdir.exists() or not any(rdir.glob("*.json")):
        print(f"missing input: {rdir.relative_to(ROOT)} has no raw pull yet")
        return 2
    syms = universe()
    wanted = {s.replace("^", "_").replace("/", "_") for s in syms}
    files = sorted(rdir.glob("*.json"))
    with_bars: dict[str, list[dict]] = {}
    no_bars = []
    for f in files:
        try:
            bars = json.loads(f.read_text()).get("bars") or []
        except (json.JSONDecodeError, OSError):
            bars = []
        if bars:
            with_bars[f.stem] = bars
        else:
            no_bars.append(f.stem)
    absent = sorted(w for w in wanted if w not in {f.stem for f in files})
    if not with_bars:
        print("no raw file holds bars")
        return 2
    ref = max(with_bars, key=lambda k: len(with_bars[k]))
    per_session: dict[str, int] = {}
    for b in with_bars[ref]:
        d = datetime.fromtimestamp(b["t"] / 1000, fop.NY).date().isoformat()
        per_session[d] = per_session.get(d, 0) + 1
    counts = sorted(per_session.values())
    short = sorted((d, n) for d, n in per_session.items() if n < 78)
    lines = [
        f"Era 2 pull shape, block {block.upper()} (rule written 2026-12-23)",
        f"window {start}..{end} (end exclusive); raw dir {rdir.relative_to(ROOT)}",
        f"universe: {len(syms)} pinned symbols ({UNIVERSE.name})",
        f"raw files: {len(files)}; with bars: {len(with_bars)}; "
        f"without bars: {len(no_bars)}; universe symbols absent: {len(absent)}",
        f"  no bars: {', '.join(no_bars[:30]) or 'none'}"
        f"{' ...' if len(no_bars) > 30 else ''}",
        f"  absent: {', '.join(absent[:30]) or 'none'}"
        f"{' ...' if len(absent) > 30 else ''}",
        f"reference symbol: {ref}; sessions: {len(per_session)} "
        f"({min(per_session)} .. {max(per_session)})",
        f"bars per session: min {counts[0]}, median {counts[len(counts) // 2]}, "
        f"max {counts[-1]}",
        f"sessions with fewer than 78 RTH bars: {len(short)}"
        + (": " + ", ".join(f"{d} ({n})" for d, n in short) if short else ""),
    ]
    text = "\n".join(lines) + "\n"
    out = DATA / f"era2_pull_shape_{block}.txt"
    out.write_text(text, encoding="utf-8")
    log = ROOT / "logs" / f"era2_pull_shape_{block}_{datetime.now(timezone.utc):%Y%m%d}.log"
    log.parent.mkdir(exist_ok=True)
    log.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


def guard(block: str) -> int:
    """Run the block's cache audit and the daily-cache guard (rule in plan §4)."""
    checks = [
        ("era2_cache_audit", ["era2_cache_audit.py",
                              "--cache", str(cache_dir(block).relative_to(ROOT)),
                              "--book", str(book_path(block).relative_to(ROOT)),
                              "--tag", block]),
        ("corporate_action_guard", ["corporate_action_audit.py", "--guard"]),
    ]
    missing = [cmd[0] for _, cmd in checks if not (ROOT / cmd[0]).exists()
               or not (ROOT / cmd[0]).is_file()]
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
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--block", choices=sorted(BLOCKS), default="a")
    ap.add_argument("--start", default=None, help="override block start (YYYY-MM-DD)")
    ap.add_argument("--end", default=None, help="override block end, exclusive")
    ap.add_argument("--rpm", type=float, default=5.0)
    ap.add_argument("--limit", type=int, default=None, help="fetch at most N symbols")
    ap.add_argument("--preflight", action="store_true", help="check the key shape only")
    ap.add_argument("--status", action="store_true", help="coverage without fetching")
    ap.add_argument("--fetch", action="store_true", help="pull the block window")
    ap.add_argument("--shape", action="store_true", help="pull-shape report")
    ap.add_argument("--build", action="store_true", help="write the block cache")
    ap.add_argument("--run", action="store_true", help="build the raw block book")
    ap.add_argument("--guard", action="store_true",
                    help="run era2_cache_audit.py and corporate_action_audit.py --guard")
    a = ap.parse_args(argv)
    start, end = window(a.block, a.start, a.end)
    use_block(a.block)

    if a.preflight:
        problem = key_shape_problem(saved_key())
        if problem:
            print(f"preflight: {problem}")
            return 3
        print("preflight: key shape ok (bare key; value not printed)")
        return 0
    if a.status:
        return status(a.block, start, end)
    if a.shape:
        return shape(a.block, start, end)
    if a.fetch:
        return fetch(a.block, start, end, a.rpm, a.limit)
    if a.build:
        rdir = raw_dir(a.block)
        if not rdir.exists() or not any(rdir.glob("*.json")):
            print(f"missing input: {rdir.relative_to(ROOT)} has no raw pull yet")
            return 1
        return fop.build()
    if a.run:
        cdir = cache_dir(a.block)
        if not cdir.exists() or not any(cdir.glob("5m_*.json")):
            print(f"missing input: {cdir.relative_to(ROOT)} has no 5m cache; run --build")
            return 1
        return fop.run()
    if a.guard:
        return guard(a.block)
    ap.print_help()
    return 64


if __name__ == "__main__":
    sys.exit(main())

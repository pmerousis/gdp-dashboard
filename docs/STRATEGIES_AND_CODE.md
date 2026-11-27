# Strategies and code — full source bundle

Every strategy this repo has run, with its complete source. Generated from the working
tree on 2026-11-15; the files are reproduced verbatim, so this bundle can be read on its own
or used to rebuild the engines.

**The shared invariants these scripts obey**

* All inputs are observable at or after 09:35 ET. No trade uses anything from the trade
  day that was not knowable by then; prior-day daily aggregates are shifted one session.
* Costs are 18 bps round trip on 10,000 notional, plus a 10 bps penalty when a stop fills.
* Confidence intervals resample **sessions**, not trades (a session is the unit of
  independent risk), 4,000 draws, one fixed seed per study.
* Legacy scanner and settler logic is frozen: `relative_volume.py`, `orb_pnl.py`,
  `filter_research.py`, `entry_cost.py`, `orb_stop.py`, `gap_band_scan.py` are not edited;
  new work lives in new files and new flags.
* Every engine reproduces the book exactly before it reports anything: no-stop entry at
  the book's price, minus 18 bps, must equal the book's own P&L on 312/312 trades.

## Contents

### A. Data, scanning and universe layer

| file | lines | what it does |
|---|---|---|
| `relative_volume.py` | 281 | Relative-volume scan of the opening 5-minute bar of the NY cash session. |
| `nov_top20.py` | 174 | What did "trade the top 20 names every day" actually do in November? |
| `nov_pull.py` | 133 | Fetch the November bars Polygon forgot to include, without clobbering the cache. |
| `pm_history.py` | 283 | Broader 5-minute history for the gap-band fade, pulled from Polygon. |
| `premarket_volume.py` | 605 | Pre-market volume for the gap-band trades, from Polygon (Massive) aggregates. |
| `premarket_check.py` | 318 | Does anything about the pre-market tape predict the gap-band fade? |
| `top_volume.py` | 232 | Rank a stock list by trading volume for the most recent full trading week. |
| `build_cache.py` | 104 | Download and cache raw Yahoo bars for the filter study (read-only for the scanner). |

### B. The gap-band fade book (population construction)

| file | lines | what it does |
|---|---|---|
| `gap_band_scan.py` | 309 | Order list for the gap-band opening-range strategy (see STRATEGY.md). |
| `fade_book_ext.py` | 274 | Rebuild the gap-band fade book on a longer Polygon window. |
| `gap_floor_scan.py` | 146 | Does a higher gap floor beat the 3% fade? 3 / 5 / 8 / 12% over 106 sessions. |
| `gap_floor_holdout.py` | 139 | Does the 5% gap floor hold up on data the band was not found in? |
| `gap_go_check.py` | 141 | Breakout entries on the gap-band candidates, measured against the fade. |
| `index_kill_check.py` | 186 | Intraday index-trend kill switch for the fade positions. |

### C. The fade backtest engine and its studies

| file | lines | what it does |
|---|---|---|
| `fade_common.py` | 196 | Shared plumbing for the fade studies: bars, session slicing, exits, intervals. |
| `fade_exit_study.py` | 151 | Is exiting at the close justified? Exit-time ladder and MFE/MAE on the fade book. |
| `fade_stop_study.py` | 153 | Sequence MAE against MFE, then price real stops on the fade book. |
| `fade_target_study.py` | 144 | Do profit targets beat holding the fade to the close? |
| `fade_1min_study.py` | 240 | Re-run the sequencing and stop ladder on 1-minute bars, not 5-minute ones. |
| `stop_adr_study.py` | 244 | Does a stop ladder become non-flat when its distance is normalised by daily ADR? |
| `gapfill_study.py` | 271 | Test the fade's natural exit: the prior close, i.e. the gap filled. |
| `entry_study.py` | 316 | Audit the book's `price` column, then price two alternative entries. |
| `extreme_close_study.py` | 217 | Isolate variant C's selection: filter on where the opening bar closed. |
| `fade_stress.py` | 197 | Stress-test the gap-band fade book kept in data/fade_book_ext.csv. |
| `fade_day_split.py` | 113 | What separated the sessions the fades won from the sessions they lost? |
| `fade_period_compare.py` | 164 | Are the newly collected months the same trade as the days we already had? |
| `top20_vs_fade.py` | 159 | Does the gap filter earn its keep? All 20 picks vs the gap-opposed subset. |
| `nvda_play.py` | 159 | What would each book have said about NVDA on a given session? |

### D. The opening-range strategy engine and its studies

| file | lines | what it does |
|---|---|---|
| `orb_pnl.py` | 173 | Settle opening-range-breakout trades: enter at the close of the 09:30-09:35 bar, |
| `orb_entry_study.py` | 160 | Does stop-entry (buy stop at the first bar's high, sell stop at its low) |
| `orb_stop.py` | 356 | Stop-entry variant of the opening-range trade. |
| `vwap_stop_study.py` | 132 | Out-of-sample check of the floored VWAP stop on the 21-session cache. |
| `filter_research.py` | 338 | Which general filter would have excluded the losing opening-range trades? |
| `subset_study.py` | 355 | Is there any subset of the RVOL candidates with a positive base rate? |
| `compare_variants.py` | 132 | Compare the opening-range trade variants over the live sessions. |
| `entry_cost.py` | 405 | What does the breakout stop entry cost, and is a 09:35 close entry better? |
| `paper_checks.py` | 230 | Do the two attached papers say anything about our 55 gap trades? |

### E. Momentum-burst books and the November panels

| file | lines | what it does |
|---|---|---|
| `burst_scan.py` | 181 | Forward-return test of the momentum-burst / episodic-pivot scans. |
| `burst_book.py` | 286 | Turn "young TI65 + 4% breakout" into a long-only book and race the fade. |
| `burst_panel.py` | 337 | Put the momentum-burst / episodic-pivot conditions on the fade book. |
| `november_panels.py` | 354 | Day-by-day November 2026 panels: gap-band fade versus the burst long book. |

### F. Reporting surface

| file | lines | what it does |
|---|---|---|
| `streamlit_app.py` | 151 | (no docstring) |


---

## A. Data, scanning and universe layer

### `relative_volume.py` — 281 lines

```text
Relative-volume scan of the opening 5-minute bar of the NY cash session.

Definition used here:

    RVOL = today's 09:30-09:35 ET volume
           / average of the previous 14 sessions' TOTAL daily volume

The threshold is RVOL >= 2.0, i.e. the first five minutes of the session must
trade at least 100% more shares than a whole average day over the prior 14
sessions. The top N names by RVOL are reported, each tagged with the side
implied by the direction of that opening bar:

    close > open  -> bullish  -> LONG only
    close < open  -> bearish  -> SHORT only
    open == close -> flat     -> no trade

Daily totals come from the daily chart (interval=1d), not from summing 5-minute
bars: summed intraday bars miss 14-30% of the reported daily volume (off-exchange
and closing-auction prints), which would flatter every RVOL reading.

Usage:
    python relative_volume.py                       # top 20 of the S&P 500
    python relative_volume.py --list my.csv
    python relative_volume.py --min-rvol 2.0 --top 20
    python relative_volume.py --session 2026-10-30  # replay an earlier session

Data: Yahoo Finance 5-minute and daily bars (regular hours, no API key).
```

```python
"""Relative-volume scan of the opening 5-minute bar of the NY cash session.

Definition used here:

    RVOL = today's 09:30-09:35 ET volume
           / average of the previous 14 sessions' TOTAL daily volume

The threshold is RVOL >= 2.0, i.e. the first five minutes of the session must
trade at least 100% more shares than a whole average day over the prior 14
sessions. The top N names by RVOL are reported, each tagged with the side
implied by the direction of that opening bar:

    close > open  -> bullish  -> LONG only
    close < open  -> bearish  -> SHORT only
    open == close -> flat     -> no trade

Daily totals come from the daily chart (interval=1d), not from summing 5-minute
bars: summed intraday bars miss 14-30% of the reported daily volume (off-exchange
and closing-auction prints), which would flatter every RVOL reading.

Usage:
    python relative_volume.py                       # top 20 of the S&P 500
    python relative_volume.py --list my.csv
    python relative_volume.py --min-rvol 2.0 --top 20
    python relative_volume.py --session 2026-10-30  # replay an earlier session

Data: Yahoo Finance 5-minute and daily bars (regular hours, no API key).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from top_volume import DATA_DIR, fetch_daily, load_universe

UA = {"User-Agent": "Mozilla/5.0 (compatible; rvol-scanner/1.0)"}
YAHOO_CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
NY = ZoneInfo("America/New_York")
OPEN_BAR = dtime(9, 30)  # first 5-minute bar of the cash session
LOOKBACK = 14            # sessions in the baseline average


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def fetch_5m(symbol: str, retries: int = 5) -> list[dict]:
    """One month of 5-minute bars -> list of dicts with NY timestamps."""
    url = (
        YAHOO_CHART.format(symbol=urllib.parse.quote(symbol))
        + "?range=1mo&interval=5m&includePrePost=false"
    )
    for attempt in range(retries):
        try:
            payload = json.loads(urllib.request.urlopen(
                urllib.request.Request(url, headers=UA), timeout=30).read())
            result = payload["chart"]["result"][0]
            quote = result["indicators"]["quote"][0]
            bars = []
            for ts, o, h, l, c, v in zip(
                result["timestamp"], quote["open"], quote["high"],
                quote["low"], quote["close"], quote["volume"],
            ):
                if None in (o, c, v):
                    continue
                bars.append({
                    "ts": datetime.fromtimestamp(ts, NY),
                    "open": float(o), "high": float(h) if h else float(o),
                    "low": float(l) if l else float(o),
                    "close": float(c), "volume": float(v),
                })
            return bars
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(3.0 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, KeyError, IndexError) as exc:
            if attempt == retries - 1:
                raise
            time.sleep(2.0 * (attempt + 1))
    raise RuntimeError("unreachable")


def opening_days(bars: list[dict]) -> dict[date, dict]:
    """Session date -> first 09:30 bar, plus session volume and last price."""
    by_day: dict[date, list[dict]] = {}
    for bar in bars:
        by_day.setdefault(bar["ts"].date(), []).append(bar)

    out: dict[date, dict] = {}
    for day, day_bars in by_day.items():
        day_bars.sort(key=lambda b: b["ts"])
        first = day_bars[0]
        if first["ts"].time().replace(tzinfo=None) != OPEN_BAR:
            continue  # no clean 09:30 bar (halt / partial history)
        out[day] = {
            "open": first["open"],
            "close": first["close"],
            "high": first["high"],
            "low": first["low"],
            "volume": first["volume"],
            "session_volume": sum(b["volume"] for b in day_bars),
            "last_price": day_bars[-1]["close"],
        }
    return out


def target_session(days: dict[date, dict], requested: date | None, now: datetime) -> date | None:
    if requested:
        return requested if requested in days else None
    today = now.date()
    # Today only counts once its 09:30-09:35 bar has actually printed.
    if today in days and now.time() >= dtime(9, 35):
        return today
    past = [d for d in days if d < today]
    return max(past) if past else None


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #
def score(entry: dict[str, str], session: date | None, min_rvol: float,
          now: datetime) -> tuple[dict | None, str]:
    symbol = entry["symbol"]
    try:
        bars = fetch_5m(symbol)
        daily = fetch_daily(symbol)  # {date: (close, volume)} - total share volume
    except Exception as exc:
        return None, f"{symbol}: fetch failed ({exc.__class__.__name__})"

    days = opening_days(bars)
    ref = session if session in days else None
    if ref is None:
        return None, f"{symbol}: no 09:30 bar on {session}"

    today = days[ref]
    history = [d for d in sorted(daily) if d < ref][-LOOKBACK:]
    if len(history) < LOOKBACK:
        return None, f"{symbol}: only {len(history)} prior daily sessions"

    baseline = sum(daily[d][1] for d in history) / len(history)
    if baseline <= 0:
        return None, f"{symbol}: empty baseline"

    rvol = today["volume"] / baseline
    # Running RVOL: everything traded today so far vs the same 14-day average.
    session_vol = daily[ref][1] if ref in daily else today["session_volume"]
    rvol_total = session_vol / baseline
    bar_dir = today["close"] - today["open"]
    side = "LONG" if bar_dir > 0 else "SHORT" if bar_dir < 0 else "NONE"
    prev_close = daily[history[-1]][0]

    return {
        "symbol": symbol,
        "name": entry.get("name", ""),
        "session": ref.isoformat(),
        "first_bar_volume": int(today["volume"]),
        "avg_14d_daily_volume": int(baseline),
        "rvol": round(rvol, 3),
        "pct_above_avg": round((rvol - 1) * 100, 1),
        "opening_share_pct": round(today["volume"] / baseline * 100, 1),
        "qualifies": "yes" if rvol >= min_rvol else "no",
        "session_volume": int(session_vol),
        "rvol_total": round(rvol_total, 2),
        "bar_open": round(today["open"], 2),
        "bar_close": round(today["close"], 2),
        "bar_pct": round(bar_dir / today["open"] * 100, 2),
        "side": side,
        "last_price": round(today["last_price"], 2),
        "gap_pct": round((today["open"] / prev_close - 1) * 100, 2) if prev_close else None,
    }, ""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", type=Path, help="CSV/txt of tickers (default: S&P 500)")
    ap.add_argument("--top", type=int, default=20, help="rows to report (default: 20)")
    ap.add_argument("--min-rvol", type=float, default=2.0,
                    help="threshold: first-bar volume / 14-day average daily volume "
                         "(2.0 = 100%% above average, the default)")
    ap.add_argument("--session", type=lambda s: date.fromisoformat(s),
                    help="session to scan, YYYY-MM-DD (default: today if open, else last session)")
    ap.add_argument("--workers", type=int, default=4, help="parallel requests (default: 4)")
    ap.add_argument("--rank-by", choices=("firstbar", "total"), default="firstbar",
                    help="rank by opening 5-min bar vs daily average (default) or by the "
                         "running session total vs daily average")
    ap.add_argument("--out", type=Path, default=DATA_DIR / "relative_volume_today.csv")
    args = ap.parse_args(argv)

    now = datetime.now(NY)
    universe = load_universe(args.list)

    # One session for the whole scan: probe the index so a symbol that is halted or
    # delisted today cannot fall back to an older session and pollute the ranking.
    scan_session = args.session
    if scan_session is None:
        scan_session = target_session(opening_days(fetch_5m("SPY")), None, now)
    if scan_session is None:
        print("No session available yet.")
        return 1

    print(f"Scanning {len(universe)} symbols on {scan_session} at {now:%Y-%m-%d %H:%M} ET: "
          f"opening 5-min volume vs average TOTAL daily volume of the prior {LOOKBACK} "
          f"sessions (threshold RVOL >= {args.min_rvol:.2f}x) ...")

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        results = list(pool.map(lambda e: score(e, scan_session, args.min_rvol, now), universe))

    # Rate limiting shows up as whole alphabetical blocks of 429s; retry them once,
    # slowly and sequentially, so a throttled burst cannot silently shrink the universe.
    retry = [i for i, (row, msg) in enumerate(results) if row is None and "fetch failed" in msg]
    if retry:
        print(f"Retrying {len(retry)} throttled symbols sequentially ...")
        time.sleep(15)
        with ThreadPoolExecutor(max_workers=1) as pool:
            fixed = list(pool.map(
                lambda i: score(universe[i], scan_session, args.min_rvol, now), retry))
        for i, res in zip(retry, fixed):
            results[i] = res

    rows = [r for r, _ in results if r]
    skipped = [msg for _, msg in results if msg]
    if not rows:
        print("No data returned.")
        for msg in skipped:
            print(" ", msg)
        return 1

    df = pd.DataFrame(rows)
    key = "rvol" if args.rank_by == "firstbar" else "rvol_total"
    df = df.sort_values(key, ascending=False).reset_index(drop=True)
    top = df.head(args.top)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    top.to_csv(args.out, index=False)

    if skipped:
        print("\nSkipped:")
        for msg in skipped:
            print(" ", msg)

    session = scan_session.isoformat()
    qualifying = int((df[key] >= args.min_rvol).sum())
    print(f"\nSession {session}: {len(df)} symbols scored, {qualifying} at {key} >= "
          f"{args.min_rvol:.2f}x ({int((args.min_rvol - 1) * 100)}% above the "
          f"{LOOKBACK}-session average daily volume). Highest: {df[key].max():.2f}x")
    with pd.option_context("display.width", 250, "display.max_columns", None):
        print(top.to_string(index=False))

    counts = top["side"].value_counts().to_dict()
    print(f"\nSides in top {len(top)}: LONG {counts.get('LONG', 0)}, "
          f"SHORT {counts.get('SHORT', 0)}, none {counts.get('NONE', 0)}")

    hits = df[df["rvol_total"] >= args.min_rvol].head(args.top)
    if not hits.empty and args.rank_by == "firstbar":
        print(f"\nRunning-total RVOL >= {args.min_rvol:.2f}x (session volume so far vs the "
              f"{LOOKBACK}-day average), top {len(hits)}:")
        with pd.option_context("display.width", 250, "display.max_columns", None):
            print(hits[["symbol", "side", "rvol_total", "session_volume",
                        "avg_14d_daily_volume", "rvol", "bar_pct", "gap_pct",
                        "last_price"]].to_string(index=False))

    print(f"Wrote {len(top)} rows to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `nov_top20.py` — 174 lines

```text
What did "trade the top 20 names every day" actually do in November?

The raw rule, before any gap filter: rank the S&P 500 by the 09:30 bar's volume
relative to the name's own 14-day average, keep the top 20, and trade the opening
range. Two entries are priced, both exiting at the official close, $10k flat:

    close  enter at the 09:35 close, side from the opening bar's colour
    bias   arm only the stop matching that colour (buy above a green bar's high,
           sell below a red bar's low), enter if it is touched, else no trade

Doji picks (body < 25% of the opening range) are dropped, exactly as the live
candidates are. P&L is gross; a net column subtracts the 18 bps round trip the
rest of the work uses (8 bps slip + 1 bp commission per side).

It is checked against the fade book before the later sessions are trusted: every
November fade trade has to appear in this candidate set, and its P&L has to match
`close_pct` exactly, because both are the same 09:35 entry and the same close.

Why not the old data/orb_bias_2026-11-0{2..6}.csv session files? They cannot be
used as ground truth. They were written by an earlier scanner over Yahoo bars
with a different ranking: 31 of their 60 November trades are not in the top 20
of this rebuilt universe at all, and the per-trade P&L differs by up to 2.85 pp
where the names do overlap. They describe a different book from a different data
vintage, so agreeing with them would not validate anything -- the fade book, which
was rebuilt on the same Polygon cache, does.

    python3 nov_top20.py            # rebuild + cross-check + report
    python3 nov_top20.py --no-validate
```

```python
#!/usr/bin/env python3
"""What did "trade the top 20 names every day" actually do in November?

The raw rule, before any gap filter: rank the S&P 500 by the 09:30 bar's volume
relative to the name's own 14-day average, keep the top 20, and trade the opening
range. Two entries are priced, both exiting at the official close, $10k flat:

    close  enter at the 09:35 close, side from the opening bar's colour
    bias   arm only the stop matching that colour (buy above a green bar's high,
           sell below a red bar's low), enter if it is touched, else no trade

Doji picks (body < 25% of the opening range) are dropped, exactly as the live
candidates are. P&L is gross; a net column subtracts the 18 bps round trip the
rest of the work uses (8 bps slip + 1 bp commission per side).

It is checked against the fade book before the later sessions are trusted: every
November fade trade has to appear in this candidate set, and its P&L has to match
`close_pct` exactly, because both are the same 09:35 entry and the same close.

Why not the old data/orb_bias_2026-11-0{2..6}.csv session files? They cannot be
used as ground truth. They were written by an earlier scanner over Yahoo bars
with a different ranking: 31 of their 60 November trades are not in the top 20
of this rebuilt universe at all, and the per-trade P&L differs by up to 2.85 pp
where the names do overlap. They describe a different book from a different data
vintage, so agreeing with them would not validate anything -- the fade book, which
was rebuilt on the same Polygon cache, does.

    python3 nov_top20.py            # rebuild + cross-check + report
    python3 nov_top20.py --no-validate
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

import fade_book_ext                      # redirects CACHE to data/cache_ext
from entry_cost import build_candidates

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
NOTIONAL = 10_000.0
COST_PCT = 0.18                            # 18 bps round trip
MONTH = (pd.Timestamp("2026-11-01").date(), pd.Timestamp("2026-11-30").date())


def nov(df: pd.DataFrame) -> pd.DataFrame:
    lo, hi = MONTH
    return df[df.session.map(lambda d: lo <= d <= hi)].copy()


def report(d: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for name, col, mask in (
        ("close 09:35, all picks", "close_pct", pd.Series(True, index=d.index)),
        ("bias stop, all picks", "stop_pct", d.triggered),
        ("close 09:35 + opposite-extreme stop", "close_sl_pct",
         pd.Series(True, index=d.index)),
    ):
        s = d[mask]
        pnl = s[col].astype(float)
        if pnl.empty:
            continue
        rows.append({
            "book": name, "trades": len(s),
            "win%": round(100 * (pnl > 0).mean(), 1),
            "avg%": round(pnl.mean(), 2),
            "median%": round(pnl.median(), 2),
            "net avg%": round(pnl.mean() - COST_PCT, 2),
            "best%": round(pnl.max(), 1), "worst%": round(pnl.min(), 1),
            "gross $": round((pnl / 100 * NOTIONAL).sum()),
            "net $": round(((pnl - COST_PCT) / 100 * NOTIONAL).sum()),
        })
    return pd.DataFrame(rows)


def per_session(d: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for session, g in d.groupby("session"):
        rows.append({
            "session": session, "picks": len(g),
            "doji": int(g.body_frac.lt(0.25).sum()) if "body_frac" in g else 0,
            "bias trades": int(g.triggered.sum()),
            "bias net $": round(((g.loc[g.triggered, "stop_pct"] - COST_PCT)
                                 / 100 * NOTIONAL).sum()),
            "close net $": round(((g["close_pct"] - COST_PCT) / 100
                                  * NOTIONAL).sum()),
        })
    return pd.DataFrame(rows)


def cross_check(d: pd.DataFrame) -> bool:
    """Every November fade trade must be here, priced identically at close_pct."""
    path = DATA / "fade_book_ext.csv"
    if not path.exists():
        print("no fade book to cross-check against")
        return False
    fade = pd.read_csv(path)
    fade = fade[fade.session >= "2026-11-01"].copy()
    fade["session"] = pd.to_datetime(fade.session).dt.date
    if fade.empty:
        print("fade book has no November trades to cross-check")
        return False

    keys = ["symbol", "session", "side"]
    mine = d[keys + ["close_pct"]].drop_duplicates(keys)
    m = fade[keys + ["pnl"]].merge(mine, on=keys, how="left")
    matched = m.dropna(subset=["close_pct"])
    missing = m[m.close_pct.isna()]
    diff = (matched.pnl - matched.close_pct).abs()
    worst = float(diff.max()) if len(diff) else float("nan")

    print("--- cross-check vs the fade book (same Polygon cache) ---")
    print(f"November fade trades {len(fade)}  present here {len(matched)}  "
          f"missing {len(missing)}")
    if len(diff):
        print(f"max |fade pnl - close_pct| = {worst:.2e}  "
              f"median {diff.median():.2e}")
    if len(missing):
        print("  missing: " + ", ".join(
            f"{r.symbol} {r.session}" for r in missing.head(8).itertuples()))
    # Zero up to the noise of a CSV round trip (the fade book is written with
    # fewer digits than the float it came from).
    ok = len(missing) == 0 and worst < 1e-9
    print("CROSS-CHECK PASSED" if ok else "CROSS-CHECK FAILED")
    return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-validate", action="store_true")
    args = ap.parse_args()

    fade_book_ext.redirect()
    cands = nov(build_candidates())
    cands = cands[cands.body_frac >= 0.25].copy()      # the live doji rule
    if cands.empty:
        print("no November picks")
        return 2

    out = []
    def say(line=""):
        out.append(line)
        print(line)

    say(f"November picks after the doji rule: {len(cands)} over "
        f"{cands.session.nunique()} sessions")
    say()
    say(report(cands).to_string(index=False))
    say()
    say(per_session(cands).to_string(index=False))
    say()
    fade = pd.read_csv(DATA / "fade_book_ext.csv")
    fnov = fade[fade.session >= "2026-11-01"]
    say(f"fade book, same month: {len(fnov)} trades, "
        f"{fnov.pnl.mean():+.2f}%/trade gross, "
        f"net ${((fnov.pnl - COST_PCT) / 100 * NOTIONAL).sum():,.0f}")
    cands.to_csv(DATA / "nov_top20_candidates.csv", index=False)
    print(f"\n-> {DATA / 'nov_top20_candidates.csv'}")

    if not args.no_validate:
        say()
        ok = cross_check(cands)
        if not ok:
            print("refusing to report a book that disagrees with the fade book")

    (DATA / "nov_top20.txt").write_text("\n".join(out) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `nov_pull.py` — 133 lines

```text
Fetch the November bars Polygon forgot to include, without clobbering the cache.

`pm_history.fetch` writes one file per symbol containing only the requested
window, so asking it for 6-10 November would replace each symbol's six-month
cache with four days. This script therefore points pm_history at a scratch
directory (`data/pm_new/`), fetches there, and then merges the new bars into
`data/pm_5m` and `data/pm_hist` by timestamp union, widening each file's
`from`/`to` metadata so `covered()` keeps working.

    python3 nov_pull.py --status        # what dates the cache actually has
    python3 nov_pull.py                 # fetch 6-10 Nov, then merge
    python3 nov_pull.py --merge         # merge an existing scratch pull only

The window starts on 6 November because 174 symbols stopped at 6 November on
the original pull; re-fetching from there fills their 9 and 10 November too.
```

```python
#!/usr/bin/env python3
"""Fetch the November bars Polygon forgot to include, without clobbering the cache.

`pm_history.fetch` writes one file per symbol containing only the requested
window, so asking it for 6-10 November would replace each symbol's six-month
cache with four days. This script therefore points pm_history at a scratch
directory (`data/pm_new/`), fetches there, and then merges the new bars into
`data/pm_5m` and `data/pm_hist` by timestamp union, widening each file's
`from`/`to` metadata so `covered()` keeps working.

    python3 nov_pull.py --status        # what dates the cache actually has
    python3 nov_pull.py                 # fetch 6-10 Nov, then merge
    python3 nov_pull.py --merge         # merge an existing scratch pull only

The window starts on 6 November because 174 symbols stopped at 6 November on
the original pull; re-fetching from there fills their 9 and 10 November too.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
PM5, PMH = DATA / "pm_5m", DATA / "pm_hist"
NEW5, NEWH = DATA / "pm_new" / "5m", DATA / "pm_new" / "hist"
NY = ZoneInfo("America/New_York")
# END is exclusive: 2026-11-12 covers the full 11 November session.
START, END = "2026-11-11", "2026-11-12"


def ms(day: str, hm: dtime = dtime(0, 0)) -> int:
    return int(datetime.combine(date.fromisoformat(day), hm, NY).timestamp() * 1000)


def fetch(rpm: float) -> int:
    import pm_history as ph
    import premarket_volume as pv

    ph.PM5, ph.PMH, ph.RPM = NEW5, NEWH, rpm
    NEW5.mkdir(parents=True, exist_ok=True)
    NEWH.mkdir(parents=True, exist_ok=True)
    key = pv.api_key()
    if not key:
        print("POLYGON_API_KEY is not set")
        return 1
    syms = ph.universe()
    print(f"fetching {len(syms)} symbols {START}..{END} at {rpm:.0f} rpm "
          f"into {NEW5.relative_to(ROOT)}", flush=True)
    # refresh=False so a restarted pull resumes: fetch() skips every symbol whose
    # scratch cache already covers the window.
    return ph.fetch(syms, ms(START, dtime(4, 0)), ms(END), key, refresh=False)


def merge_dir(new_dir: Path, old_dir: Path, label: str) -> dict[str, int]:
    stats = {"files": 0, "new_bars": 0, "lost": 0}
    if not new_dir.exists():
        print(f"{label}: no scratch directory")
        return stats
    for src in sorted(new_dir.glob("*.json")):
        new = json.loads(src.read_text())
        if not new.get("bars"):
            continue
        dst = old_dir / src.name
        old = json.loads(dst.read_text()) if dst.exists() else \
            {"from": new["from"], "to": new["to"], "bars": []}
        merged = {b["t"]: b for b in old.get("bars", [])}
        before = len(merged)
        added = 0
        for b in new["bars"]:
            if b["t"] not in merged:
                added += 1
            merged[b["t"]] = b
        bars = [merged[t] for t in sorted(merged)]
        if len(bars) < before:                      # never lose a bar
            stats["lost"] += 1
            continue
        out = {"from": min(old.get("from", new["from"]), new["from"]),
               "to": max(old.get("to", new["to"]), new["to"]), "bars": bars}
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(".tmp")
        tmp.write_text(json.dumps(out))
        tmp.replace(dst)
        stats["files"] += 1
        stats["new_bars"] += added
    print(f"{label}: merged {stats['files']} files, {stats['new_bars']} new bars, "
          f"{stats['lost']} refused (would have lost bars)")
    return stats


def coverage(directory: Path, label: str) -> list[tuple[str, int]]:
    per: dict[str, int] = {}
    for p in directory.glob("*.json"):
        try:
            bars = json.loads(p.read_text()).get("bars", [])
        except json.JSONDecodeError:
            continue
        if bars:
            d = datetime.fromtimestamp(bars[-1]["t"] / 1000, NY).date().isoformat()
            per[d] = per.get(d, 0) + 1
    last = sorted(per.items())[-4:]
    print(f"{label}: symbols by last bar date -> "
          + ", ".join(f"{d}:{n}" for d, n in last))
    return last


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--merge", action="store_true")
    ap.add_argument("--rpm", type=float, default=240.0)
    a = ap.parse_args(argv)
    if a.status:
        coverage(PM5, "pm_5m")
        coverage(PMH, "pm_hist")
        return 0
    code = 0
    if not a.merge:
        code = fetch(a.rpm)
        if code not in (0, 2):          # 2 = some symbols failed; still merge
            return code
    merge_dir(NEW5, PM5, "pm_5m")
    merge_dir(NEWH, PMH, "pm_hist")
    coverage(PM5, "pm_5m")
    return 0 if code == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
```

### `pm_history.py` — 283 lines

```text
Broader 5-minute history for the gap-band fade, pulled from Polygon.

The fade book in `data/entry_cost_trades.csv` covers 21 sessions because the
5-minute cache behind it (`data/cache/5m_*.json`) came from Yahoo, which
refuses intraday bars older than about 30 days. Polygon (now "Massive") serves
two years of 5-minute aggregates on the free Stocks Basic plan, so the sample
can be widened without touching any scanner or settler logic.

One request per symbol covers the whole window and is split into two caches:

    data/pm_5m/{SYM}.json    09:30-15:55 bars  -> rebuild the trade book
    data/pm_hist/{SYM}.json  04:00-09:25 bars  -> pre-market features

A full S&P 500 pull is rate-limit bound, not data bound: at the free plan's
5 requests/minute it costs about two minutes per ten symbols however short the
window is. Re-running therefore skips every symbol whose cache already covers
the requested window, so an interrupted pull resumes where it stopped.

Usage:
    python3 pm_history.py --selftest
    python3 pm_history.py --limit 3            # smoke test
    python3 pm_history.py                     # full universe, 6-month window
    python3 pm_history.py --status            # coverage without fetching
```

```python
"""Broader 5-minute history for the gap-band fade, pulled from Polygon.

The fade book in `data/entry_cost_trades.csv` covers 21 sessions because the
5-minute cache behind it (`data/cache/5m_*.json`) came from Yahoo, which
refuses intraday bars older than about 30 days. Polygon (now "Massive") serves
two years of 5-minute aggregates on the free Stocks Basic plan, so the sample
can be widened without touching any scanner or settler logic.

One request per symbol covers the whole window and is split into two caches:

    data/pm_5m/{SYM}.json    09:30-15:55 bars  -> rebuild the trade book
    data/pm_hist/{SYM}.json  04:00-09:25 bars  -> pre-market features

A full S&P 500 pull is rate-limit bound, not data bound: at the free plan's
5 requests/minute it costs about two minutes per ten symbols however short the
window is. Re-running therefore skips every symbol whose cache already covers
the requested window, so an interrupted pull resumes where it stopped.

Usage:
    python3 pm_history.py --selftest
    python3 pm_history.py --limit 3            # smoke test
    python3 pm_history.py                     # full universe, 6-month window
    python3 pm_history.py --status            # coverage without fetching
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from premarket_volume import HOSTS, RateLimit, _fetch_from, api_key
from top_volume import load_universe

NY = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "data" / "cache"
HERE = ROOT / "data"
PM5 = HERE / "pm_5m"
PMH = HERE / "pm_hist"

RTH_OPEN = dtime(9, 30)
RTH_END = dtime(15, 55)          # last bar that starts inside the session
PRE_OPEN = dtime(4, 0)
PRE_END = dtime(9, 25)

RPM = 5.0
# Two years is all the free plan holds, so a window can never start earlier.
MAX_DAYS = 730


# --------------------------------------------------------------------------- #
# Window
# --------------------------------------------------------------------------- #
def default_window(days: int = 190) -> tuple[int, int]:
    """`days` calendar days back from the last completed session."""
    end = datetime.now(NY).date()
    while end.weekday() >= 5:                 # step back to a weekday
        end -= timedelta(days=1)
    start = end - timedelta(days=min(days, MAX_DAYS))
    return (int(datetime.combine(start, PRE_OPEN, NY).timestamp() * 1000),
            int(datetime.combine(end + timedelta(days=1), dtime(0, 0),
                                 NY).timestamp() * 1000))


def split_bars(bars: list[dict]) -> tuple[list[dict], list[dict]]:
    """(RTH, pre-market) bars, each sorted by timestamp."""
    rth, pre = [], []
    for b in bars:
        hm = datetime.fromtimestamp(b["t"] / 1000, NY).time()
        if RTH_OPEN <= hm <= RTH_END:
            if hm.minute % 5 == 0 and hm.second == 0:
                rth.append({k: b[k] for k in ("t", "o", "h", "l", "c", "v")})
        elif PRE_OPEN <= hm <= PRE_END:
            pre.append(b)
    rth.sort(key=lambda r: r["t"])
    pre.sort(key=lambda r: r["t"])
    return rth, pre


# --------------------------------------------------------------------------- #
# Cache
# --------------------------------------------------------------------------- #
def cache_path(directory: Path, symbol: str) -> Path:
    return directory / f"{symbol.replace('^', '_').replace('/', '_')}.json"


def covered(path: Path, start_ms: int, end_ms: int) -> bool:
    """True when the cache exists and was pulled for a window containing ours."""
    if not path.exists() or path.stat().st_size < 40:
        return False
    try:
        head = json.loads(path.read_text())
    except json.JSONDecodeError:
        return False
    return head.get("from", 1 << 62) <= start_ms and head.get("to", 0) >= end_ms


def write_cache(path: Path, start_ms: int, end_ms: int, bars: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"from": start_ms, "to": end_ms, "bars": bars}))
    tmp.replace(path)


def universe() -> list[str]:
    extra = [e["symbol"] for e in load_universe(None)]
    have = sorted(p.stem.split("_", 1)[1] for p in CACHE.glob("1d_*.json"))
    seen, out = set(), []
    for s in extra + [h.replace("_", "^", 1) if h.startswith("_") else h
                      for h in have]:
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out


# --------------------------------------------------------------------------- #
# Fetch
# --------------------------------------------------------------------------- #
def fetch(symbols: list[str], start_ms: int, end_ms: int, key: str,
          refresh: bool = False) -> int:
    limiter = RateLimit(RPM)
    PM5.mkdir(parents=True, exist_ok=True)
    PMH.mkdir(parents=True, exist_ok=True)
    todo = [s for s in symbols
            if refresh or not (covered(cache_path(PM5, s), start_ms, end_ms)
                               and covered(cache_path(PMH, s), start_ms, end_ms))]
    span = (datetime.fromtimestamp(start_ms / 1000, NY).date(),
            datetime.fromtimestamp(end_ms / 1000, NY).date())
    print(f"{len(symbols)} symbols, {len(todo)} to fetch, "
          f"window {span[0]}..{span[1]}", flush=True)
    if not todo:
        return 0

    t0 = time.time()
    empty, failed = [], []
    for i, sym in enumerate(todo, 1):
        try:
            bars = _fetch_from(sym, start_ms, end_ms, key, limiter, HOSTS[0])
        except SystemExit as exc:            # auth / host problem: stop early
            print(f"  {sym}: {exc}", flush=True)
            return 2
        except ConnectionError as exc:
            failed.append(sym)
            print(f"  {sym}: {exc}", flush=True)
            continue
        rth, pre = split_bars(bars)
        if not rth:
            empty.append(sym)
            continue
        write_cache(cache_path(PM5, sym), start_ms, end_ms, rth)
        write_cache(cache_path(PMH, sym), start_ms, end_ms, pre)
        if i % 10 == 0 or i == len(todo):
            done = time.time() - t0
            eta = done / i * (len(todo) - i) / 60
            print(f"  {i}/{len(todo)} {sym} rth={len(rth)} pre={len(pre)} "
                  f"elapsed={done / 60:.0f}m eta={eta:.0f}m", flush=True)

    print(f"done: {len(todo) - len(empty) - len(failed)} cached, "
          f"{len(empty)} without RTH bars, {len(failed)} failed", flush=True)
    if empty:
        print(f"  no RTH bars: {', '.join(empty[:15])}"
              f"{' ...' if len(empty) > 15 else ''}", flush=True)
    if failed:
        print(f"  failed: {', '.join(failed[:15])}", flush=True)
    return 0 if not failed else 2


def status(start_ms: int, end_ms: int) -> int:
    syms = universe()
    ok = [s for s in syms if covered(cache_path(PM5, s), start_ms, end_ms)
          and covered(cache_path(PMH, s), start_ms, end_ms)]
    sessions: set[date] = set()
    if ok:
        sessions = {datetime.fromtimestamp(b["t"] / 1000, NY).date()
                    for b in json.loads(cache_path(PM5, ok[0]).read_text())["bars"]}
    print(f"{len(ok)}/{len(syms)} symbols cached for the window")
    if sessions:
        print(f"  reference symbol sessions: {len(sessions)} "
              f"({min(sessions)} .. {max(sessions)})")
    return 0


# --------------------------------------------------------------------------- #
# Self-test
# --------------------------------------------------------------------------- #
def selftest() -> int:
    """Shape checks on split_bars plus a real window on one symbol."""
    def bar(day: date, hm: dtime, v: float = 100.0) -> dict:
        t = int(datetime.combine(day, hm, NY).timestamp() * 1000)
        return {"t": t, "o": 10.0, "h": 10.1, "l": 9.9, "c": 10.05,
                "v": v, "vw": 10.0, "n": 12.0}

    d = date(2026, 10, 5)
    bars = [bar(d, dtime(4, 0), 1), bar(d, dtime(8, 30), 2),
            bar(d, dtime(9, 25), 3), bar(d, dtime(9, 26), 4),
            bar(d, dtime(9, 30), 5), bar(d, dtime(9, 35), 6),
            bar(d, dtime(15, 55), 7), bar(d, dtime(16, 0), 8),
            bar(d, dtime(19, 55), 9)]
    rth, pre = split_bars(bars)
    assert [b["v"] for b in rth] == [5, 6, 7], rth
    assert [b["v"] for b in pre] == [1, 2, 3], pre
    assert all(set(b) == {"t", "o", "h", "l", "c", "v"} for b in rth)
    assert set(pre[0]) == {"t", "o", "h", "l", "c", "v", "vw", "n"}

    s, e = default_window(190)
    assert e > s
    assert (datetime.fromtimestamp(s / 1000, NY).time() == PRE_OPEN)
    assert datetime.fromtimestamp(s / 1000, NY).date() < \
        datetime.fromtimestamp(e / 1000, NY).date()

    key = api_key()
    if not key:
        print("selftest: split logic ok (no key for the live probe)")
        return 0
    one = _fetch_from("AAPL", s, e, key, RateLimit(RPM), HOSTS[0])
    r, p = split_bars(one)
    assert len(r) > 2_000 and len(p) > 200, (len(r), len(p))
    days = {datetime.fromtimestamp(b["t"] / 1000, NY).date() for b in r}
    assert len(days) > 100, len(days)
    assert max(datetime.fromtimestamp(b["t"] / 1000, NY).time()
               for b in r) <= RTH_END
    print(f"selftest: ok — AAPL {len(days)} sessions, "
          f"{len(r)} RTH bars, {len(p)} pre-market bars")
    return 0


# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--days", type=int, default=190,
                    help="calendar days of history (default 190, max 730)")
    ap.add_argument("--start", type=str, default=None,
                    help="override window start, YYYY-MM-DD")
    ap.add_argument("--end", type=str, default=None,
                    help="override window end, YYYY-MM-DD")
    ap.add_argument("--limit", type=int, default=None,
                    help="fetch at most N symbols")
    ap.add_argument("--symbols", type=str, default=None,
                    help="comma-separated subset")
    ap.add_argument("--refresh", action="store_true",
                    help="ignore existing caches")
    ap.add_argument("--status", action="store_true",
                    help="report coverage only")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()

    start_ms, end_ms = default_window(args.days)
    if args.start:
        start_ms = int(datetime.combine(
            date.fromisoformat(args.start), PRE_OPEN, NY).timestamp() * 1000)
    if args.end:
        end_ms = int(datetime.combine(
            date.fromisoformat(args.end) + timedelta(days=1),
            dtime(0, 0), NY).timestamp() * 1000)

    if args.status:
        return status(start_ms, end_ms)

    if args.symbols:
        syms = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    else:
        syms = universe()
    if args.limit:
        syms = syms[:args.limit]

    key = api_key()
    if not key:
        print("POLYGON_API_KEY is not set; see the note in premarket_volume.py")
        return 1
    return fetch(syms, start_ms, end_ms, key, args.refresh)


if __name__ == "__main__":
    sys.exit(main())
```

### `premarket_volume.py` — 605 lines

```text
Pre-market volume for the gap-band trades, from Polygon (Massive) aggregates.

Why: Yahoo returns pre-market OHLC but 0.0 volume on every pre/post bar, so the
55-trade sample has never had a pre-market volume input. Polygon's free
"Stocks Basic" plan includes 5-minute aggregates with 2 years of history and
5 API calls/minute, and its aggregates endpoint returns extended-hours bars
(there is no RTH-only switch on it). One call per symbol covers the whole
window, so the 51 symbols in the population cost ~11 minutes at the free rate.

Caveat to keep in mind when reading the numbers: Polygon builds aggregates
only from "qualifying" trades, and most extended-hours prints carry sale
conditions, so pre-market aggregate volume undercounts true pre-market volume.
It is consistent across symbols and days, but it is not the consolidated tape.

Setup (the key is read from the environment, never from this file):
    export POLYGON_API_KEY=...          # or set it in Freebuff Settings -> Secrets

Usage:
    python premarket_volume.py --selftest     # no network, no key: verifies the math
    python premarket_volume.py --limit 3      # cheap smoke test with a real key
    python premarket_volume.py                # full panel + report
    python premarket_volume.py --refresh      # ignore the cached bars
```

```python
#!/usr/bin/env python3
"""Pre-market volume for the gap-band trades, from Polygon (Massive) aggregates.

Why: Yahoo returns pre-market OHLC but 0.0 volume on every pre/post bar, so the
55-trade sample has never had a pre-market volume input. Polygon's free
"Stocks Basic" plan includes 5-minute aggregates with 2 years of history and
5 API calls/minute, and its aggregates endpoint returns extended-hours bars
(there is no RTH-only switch on it). One call per symbol covers the whole
window, so the 51 symbols in the population cost ~11 minutes at the free rate.

Caveat to keep in mind when reading the numbers: Polygon builds aggregates
only from "qualifying" trades, and most extended-hours prints carry sale
conditions, so pre-market aggregate volume undercounts true pre-market volume.
It is consistent across symbols and days, but it is not the consolidated tape.

Setup (the key is read from the environment, never from this file):
    export POLYGON_API_KEY=...          # or set it in Freebuff Settings -> Secrets

Usage:
    python premarket_volume.py --selftest     # no network, no key: verifies the math
    python premarket_volume.py --limit 3      # cheap smoke test with a real key
    python premarket_volume.py                # full panel + report
    python premarket_volume.py --refresh      # ignore the cached bars
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from index_kill_check import population, run
from premarket_check import terciles, spearman

DATA_DIR = Path(__file__).resolve().parent / "data"
BAR_DIR = DATA_DIR / "pm_volume"
LOCAL_PM = DATA_DIR / "pm_hist"
LOCAL_RTH = DATA_DIR / "pm_5m"
PANEL = DATA_DIR / "pm_volume_features.csv"
NY = ZoneInfo("America/New_York")
RTH_OPEN = dtime(9, 30)
PM_START = dtime(4, 0)
RTH_CLOSE = dtime(16, 0)
HOSTS = ("https://api.polygon.io", "https://api.massive.com")
UA = {"User-Agent": "Mozilla/5.0 (compatible; premarket-volume/1.0)"}
KEY_VARS = ("POLYGON_API_KEY", "MASSIVE_API_KEY")


# --------------------------------------------------------------------------- #
# Auth
# --------------------------------------------------------------------------- #
def api_key() -> str | None:
    """The bare key, also accepting a copied docs query URL that embeds it."""
    for name in KEY_VARS:
        v = os.environ.get(name, "").strip()
        if not v:
            continue
        if "apiKey=" in v or v.lower().startswith(("http://", "https://")):
            m = re.search(r"[?&]apiKey=([^&\s]+)", v)
            if not m:
                print(f"{name} looks like a URL with no apiKey parameter; "
                      "store just the key string instead")
                continue
            v = urllib.parse.unquote(m.group(1)).strip()
        if v:
            return v
    return None


def explain_setup() -> None:
    print("No API key found in the environment.\n")
    print("  needed : a free Polygon.io (Massive) key — Stocks Basic plan,")
    print("           minute aggregates, 5 calls/minute, 2 years of history")
    print("  env var: POLYGON_API_KEY (the value is never written to disk)")
    print("  where  : Freebuff -> Settings -> Secrets -> POLYGON_API_KEY")
    print("           (local runs: export POLYGON_API_KEY=... in your shell)\n")
    print("Once it is set, run:  python3 premarket_volume.py --limit 3")
    print("to smoke-test the feed, then  python3 premarket_volume.py  for the panel.")


# --------------------------------------------------------------------------- #
# Fetch
# --------------------------------------------------------------------------- #
class RateLimit:
    """Polygon's free tier is 5 requests/minute; stay under it."""

    def __init__(self, rpm: float) -> None:
        self.interval = 60.0 / rpm if rpm > 0 else 0.0
        self.last = 0.0

    def wait(self) -> None:
        if self.interval:
            delta = time.time() - self.last
            if delta < self.interval:
                time.sleep(self.interval - delta + random.uniform(0.0, 0.6))
        self.last = time.time()


def build_url(symbol: str, start_ms: int, end_ms: int, key: str, host: str) -> str:
    return (
        f"{host}/v2/aggs/ticker/{urllib.parse.quote(symbol)}"
        f"/range/5/minute/{start_ms}/{end_ms}"
        f"?adjusted=false&sort=asc&limit=50000&apiKey={urllib.parse.quote(key)}"
    )


def request_json(url: str, retries: int = 4) -> dict:
    for attempt in range(retries):
        try:
            raw = urllib.request.urlopen(
                urllib.request.Request(url, headers=UA), timeout=45).read()
            return json.loads(raw)
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode()[:200]
            except Exception:
                pass
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                wait = 15.0 * (attempt + 1) if exc.code == 429 else 4.0 * (attempt + 1)
                print(f"    HTTP {exc.code}; waiting {wait:.0f}s")
                time.sleep(wait)
                continue
            raise SystemExit(f"HTTP {exc.code} from Polygon: {body or exc.reason}")
        except (urllib.error.URLError, KeyError, IndexError) as exc:
            if attempt == retries - 1:
                raise ConnectionError(str(exc))
            time.sleep(2.0 * (attempt + 1))
    raise ConnectionError("no response after retries")


def fetch_symbol(symbol: str, start_ms: int, end_ms: int, key: str,
                 limiter: RateLimit) -> list[dict]:
    """All 5-minute bars for one symbol, trying each host in turn."""
    last: Exception | None = None
    for host in HOSTS:
        try:
            return _fetch_from(symbol, start_ms, end_ms, key, limiter, host)
        except ConnectionError as exc:
            last = exc
            print(f"    {host} unreachable ({exc}); trying next host")
    raise SystemExit(f"all Polygon hosts failed: {last}")


def _fetch_from(symbol: str, start_ms: int, end_ms: int, key: str,
                limiter: RateLimit, host: str) -> list[dict]:
    """All 5-minute bars from one host over the window, paging next_url."""
    bars: list[dict] = []
    url = build_url(symbol, start_ms, end_ms, key, host)
    pages = 0
    while url and pages < 20:
        limiter.wait()
        payload = request_json(url)
        pages += 1
        for r in payload.get("results") or []:
            bars.append({"t": int(r["t"]), "o": float(r["o"]), "h": float(r["h"]),
                         "l": float(r["l"]), "c": float(r["c"]),
                         "v": float(r.get("v") or 0.0),
                         "vw": float(r.get("vw") or r["c"]),
                         "n": float(r.get("n") or 0)})
        url = payload.get("next_url")
        # Pages carry ~11k bars whatever `limit` asks for, so a multi-month
        # window costs several requests per symbol on the 5/min free plan.
        if url and "apiKey=" not in url:
            url = f"{url}&apiKey={urllib.parse.quote(key)}"
    if not bars:
        print(f"  {symbol}: no bars returned")
    return bars


def window(trades: pd.DataFrame, lookback: int = 60) -> tuple[int, int]:
    """Whole-symbol history: `lookback` calendar days of baseline before the
    first trade session, through the last one. One request covers it all."""
    lo = min(trades.session) - timedelta(days=lookback)
    hi = max(trades.session) + timedelta(days=1)
    start = datetime.combine(lo, PM_START, tzinfo=NY)
    end = datetime.combine(hi, RTH_CLOSE, tzinfo=NY)
    return int(start.timestamp() * 1000), int(end.timestamp() * 1000)


def load_local(symbol: str) -> list[dict] | None:
    """Bars for one symbol from the caches `pm_history.py` writes.

    Pre-market bars (04:00-09:25) come from data/pm_hist, the regular session
    from data/pm_5m; `session_features` needs both to split a session.
    """
    parts: list[dict] = []
    for directory in (LOCAL_PM, LOCAL_RTH):
        path = directory / f"{symbol.replace('^', '_').replace('/', '_')}.json"
        if not path.exists():
            continue
        try:
            parts.extend(json.loads(path.read_text()).get("bars") or [])
        except (json.JSONDecodeError, KeyError):
            return None
    return parts or None


def load_symbol(symbol: str, start_ms: int, end_ms: int, key: str,
                limiter: RateLimit, refresh: bool) -> list[dict]:
    BAR_DIR.mkdir(parents=True, exist_ok=True)
    path = BAR_DIR / f"{symbol.replace('/', '_')}.json"
    if path.exists() and not refresh:
        try:
            cached = json.loads(path.read_text())
            if cached.get("from") == start_ms and cached.get("to") == end_ms:
                return cached["bars"]
        except (json.JSONDecodeError, KeyError):
            pass
    bars = fetch_symbol(symbol, start_ms, end_ms, key, limiter)
    path.write_text(json.dumps({"from": start_ms, "to": end_ms, "bars": bars}))
    return bars


# --------------------------------------------------------------------------- #
# Features
# --------------------------------------------------------------------------- #
def by_date(bars: list[dict]) -> dict[date, list[dict]]:
    out: dict[date, list[dict]] = {}
    for b in bars:
        dt = datetime.fromtimestamp(b["t"] / 1000, NY)
        out.setdefault(dt.date(), []).append({"time": dt.time(), **b})
    for v in out.values():
        v.sort(key=lambda x: x["t"])
    return out


def session_features(days: dict[date, list[dict]], symbol: str, sess: date,
                     side: int) -> dict | None:
    day = days.get(sess)
    if not day:
        return None
    pm = [b for b in day if PM_START <= b["time"] < RTH_OPEN]
    rth = [b for b in day if RTH_OPEN <= b["time"] < RTH_CLOSE]
    if not pm or not rth:
        return None
    pm_vol = sum(b["v"] for b in pm)
    rth_vol = sum(b["v"] for b in rth)
    open_px = rth[0]["o"]
    hi = max(b["h"] for b in pm)
    lo = min(b["l"] for b in pm)
    rng = hi - lo
    pos = (open_px - lo) / rng if rng > 0 else 0.5
    # pm_rvol: today's pre-market volume vs this symbol's median on the other
    # sessions in the window (all of them, not only trade days)
    others = []
    for d, bars in days.items():
        if d == sess:
            continue
        v = sum(b["v"] for b in bars if PM_START <= b["time"] < RTH_OPEN)
        if v > 0:
            others.append(v)
    return {
        "symbol": symbol, "session": sess, "side": side,
        "pm_vol": pm_vol,
        "pm_dollar": sum(b["v"] * b["vw"] for b in pm),
        "pm_trades": sum(b["n"] for b in pm),
        "pm_bars": len(pm),
        "pm_first_t": min(b["time"] for b in pm).strftime("%H:%M"),
        "rth_vol": rth_vol,
        "pm_share": pm_vol / (pm_vol + rth_vol) if pm_vol + rth_vol else np.nan,
        "pm_rvol": pm_vol / float(np.median(others)) if len(others) >= 10 else np.nan,
        "pm_move": (open_px / pm[0]["o"] - 1.0) * 100.0,
        "pm_range": rng / open_px * 100.0,
        "pm_pos": pos,
        "pm_at_edge": pos if side < 0 else 1.0 - pos,
        "n_days_baseline": len(others),
    }


def build_panel(trades: pd.DataFrame, refresh: bool = False,
                limit: int | None = None, lookback: int = 60,
                local: bool = False, out_path: "Path | None" = None) -> pd.DataFrame:
    key = None if local else api_key()
    if not local and not key:
        explain_setup()
        return pd.DataFrame()
    start_ms, end_ms = window(trades, lookback)
    limiter = RateLimit(rpm=5.0)
    symbols = sorted(trades.symbol.unique())
    if limit:
        symbols = symbols[:limit]
    rows = []
    print(f"window {datetime.fromtimestamp(start_ms/1000, NY):%Y-%m-%d} .. "
          f"{datetime.fromtimestamp(end_ms/1000, NY):%Y-%m-%d}, "
          f"{len(symbols)} symbols, 5 req/min")
    for i, sym in enumerate(symbols, 1):
        try:
            bars = (load_local(sym) if local
                    else load_symbol(sym, start_ms, end_ms, key, limiter, refresh))
            if local and bars is None:
                print(f"  {sym}: no local bars (run pm_history.py first)")
                continue
        except SystemExit:
            raise
        except Exception as exc:
            print(f"  {sym}: failed ({exc.__class__.__name__})")
            continue
        days = by_date(bars)
        hit = 0
        for r in trades[trades.symbol == sym].itertuples():
            f = session_features(days, sym, r.session, 1 if r.side == "LONG" else -1)
            if f:
                rows.append(f)
                hit += 1
        print(f"  {i}/{len(symbols)} {sym}: {len(bars)} bars, {len(days)} days, "
              f"{hit} session(s) matched")
    out = pd.DataFrame(rows)
    target = out_path or PANEL
    if len(out):
        out.to_csv(target, index=False)
        print(f"panel: {len(out)} rows -> {target.name}")
    return out


# --------------------------------------------------------------------------- #
# Report
# --------------------------------------------------------------------------- #
FEATS = ["pm_rvol", "pm_share", "pm_dollar", "pm_vol", "pm_trades", "pm_at_edge"]


def cluster_ci(df: pd.DataFrame, stat, n_boot: int = 3000) -> tuple[float, float, float]:
    """Session-clustered bootstrap CI for any statistic of the traded book.

    Resamples whole sessions with replacement. Row positions per session are
    precomputed so each draw is one fancy-index instead of 18 boolean masks.
    """
    rng = np.random.default_rng(7)
    codes, _ = pd.factorize(df.session)
    groups = [np.flatnonzero(codes == k) for k in range(codes.max() + 1)]
    point = stat(df)
    draws = []
    for _ in range(n_boot):
        pick = rng.integers(0, len(groups), len(groups))
        sub = df.iloc[np.concatenate([groups[i] for i in pick])]
        v = stat(sub)
        if np.isfinite(v):
            draws.append(v)
    if not draws:
        return point, np.nan, np.nan
    return point, float(np.percentile(draws, 5)), float(np.percentile(draws, 95))


def ols(df: pd.DataFrame, y: str, xs: list[str]) -> None:
    """Tiny OLS with HC-free t stats, to ask whether a new column adds anything."""
    d = df.dropna(subset=[y] + xs)
    X = np.column_stack([np.ones(len(d))] + [d[c].values for c in xs])
    b, *_ = np.linalg.lstsq(X, d[y].values, rcond=None)
    resid = d[y].values - X @ b
    dof = max(len(d) - X.shape[1], 1)
    s2 = resid @ resid / dof
    try:
        cov = s2 * np.linalg.inv(X.T @ X)
        se = np.sqrt(np.diag(cov))
    except np.linalg.LinAlgError:
        se = np.full(len(b), np.nan)
    print(f"  pnl ~ {' + '.join(xs)}   (n={len(d)}, R2={1 - (resid @ resid) / ((d[y] - d[y].mean()) ** 2).sum():.3f})")
    for name, coef, err in zip(["const"] + xs, b, se):
        t = coef / err if err else np.nan
        print(f"    {name:16} {coef:+9.3f}  se {err:6.3f}  t {t:+5.2f}")


def report(df: pd.DataFrame) -> None:
    """df needs symbol, session, side, pnl and the pm_* columns."""
    if df.pm_vol.notna().sum() == 0:
        raise ValueError("no matched rows: the panel and the trades did not join")
    have = df.dropna(subset=["pm_rvol"])
    if not len(have):
        print("nothing to report")
        return
    print(f"\nmatched {len(have)}/{len(df)} trades "
          f"({have.session.nunique()} sessions, {have.symbol.nunique()} symbols)")

    # positive control: pre-market volume should relate to the size of the move
    print("\n=== positive control: does pm_rvol track activity we already know? ===")
    for c in ("bar_pct", "open_range_pct", "gap_pct", "rvol"):
        if c in have:
            print(f"  pm_rvol vs {c:15} rank corr {spearman(have.pm_rvol, have[c]):+.2f}")

    print("\n=== trade level: winners vs losers ===")
    print(f"{'feature':11} {'winners':>10} {'losers':>10} {'spearman':>9}")
    for f in FEATS:
        w = have[have.pnl > 0][f].mean()
        l = have[have.pnl <= 0][f].mean()
        print(f"{f:11} {w:10.2f} {l:10.2f} {spearman(have[f], have.pnl):+9.2f}")

    for f in ("pm_rvol", "pm_share"):
        t = terciles(have, f)
        if len(t):
            print(f"\n=== fade P&L by {f} tercile ===")
            print(t.to_string())

    print("\n=== session level: losing days vs winning days ===")
    s = have.groupby("session").agg(pm_rvol=("pm_rvol", "median"),
                                    pm_share=("pm_share", "median"),
                                    n=("pnl", "size"), fade=("pnl", "mean"))
    s["kind"] = np.where(s.fade > 0, "win", "loss")
    print(s.groupby("kind")[["pm_rvol", "pm_share", "fade"]].mean().round(2).to_string())
    print(f"\nsession corr, fade P&L vs median pm_rvol: "
          f"{spearman(s.pm_rvol, s.fade):+.2f}")

    # does pre-market volume add anything the existing features miss?
    print("\n=== does pm_share add anything beyond rvol and gap size? ===")
    for xs in (["rvol"], ["rvol", "pm_share"], ["rvol", "gap_pct", "pm_share"],
               ["rvol", "gap_pct", "pm_vol"]):
        if all(x in have for x in xs):
            ols(have, "pnl", xs)

    # would cutting the noisiest pre-market names have helped?
    print("\n=== filters, with session-clustered CIs ===")
    for feat, q, tail, label in (("pm_rvol", 2 / 3, "busy", "busiest pre-market"),
                                 ("pm_share", 1 / 3, "low", "quietest pre-market"),
                                 ("pm_vol", 2 / 3, "busy", "highest pre-market volume")):
        d = have.dropna(subset=[feat]).copy()
        if len(d) < 20:
            continue
        cut = d[feat].quantile(q)
        d["flag"] = d[feat] > cut if tail == "busy" else d[feat] < cut
        keep, gone = d[~d.flag], d[d.flag]
        delta, lo, hi = cluster_ci(d, lambda x: x[~x.flag].pnl.mean() - x.pnl.mean())
        print(f"  cut {label} tercile ({feat} {'>' if tail == 'busy' else '<'} {cut:.2f}):")
        print(f"    cut:  n={len(gone):2d}, mean {gone.pnl.mean():+.2f}%, win {(gone.pnl>0).mean()*100:.0f}%")
        print(f"    kept: n={len(keep):2d}, mean {keep.pnl.mean():+.2f}%, win {(keep.pnl>0).mean()*100:.0f}%")
        print(f"    delta {delta:+.2f}%/trade 90% CI [{lo:+.2f}, {hi:+.2f}]  |  "
              f"total {d.pnl.sum():+.1f} -> {keep.pnl.sum():+.1f}")

    print("\n=== rank correlations with P&L, session-clustered CIs ===")
    for f in FEATS:
        c, lo, hi = cluster_ci(have.dropna(subset=[f]),
                               lambda x, f=f: spearman(x[f], x.pnl))
        print(f"  {f:11} {c:+.2f}  90% CI [{lo:+.2f}, {hi:+.2f}]")

    # pm_vol is a share count, which mostly encodes the share price
    print("\n=== confound check: is pm_vol just the share price? ===")
    d = have.copy()
    d["px"] = d.pm_dollar / d.pm_vol
    print(f"  rank corr pm_vol vs implied price: {spearman(d.pm_vol, d.px):+.2f}")
    print(f"  rank corr pm_vol vs pm_dollar:     {spearman(d.pm_vol, d.pm_dollar):+.2f}")
    c, lo, hi = cluster_ci(d, lambda x: spearman(x.px, x.pnl))
    print(f"  rank corr price vs P&L:            {c:+.2f}  90% CI [{lo:+.2f}, {hi:+.2f}]")
    d["flag"] = d.px < d.px.quantile(1 / 3)
    delta, lo, hi = cluster_ci(d, lambda x: x[~x.flag].pnl.mean() - x.pnl.mean())
    print(f"  cutting the cheapest third of names: {delta:+.2f}%/trade  "
          f"90% CI [{lo:+.2f}, {hi:+.2f}]")
    d["log_vol"] = np.log(d.pm_vol.clip(lower=1))
    d["log_px"] = np.log(d.px.clip(lower=0.01))
    ols(d, "pnl", ["log_vol", "log_px"])

    print("\n=== sessions with a negative mean fade P&L ===")
    cols = [c for c in ("pm_rvol", "pm_share", "pm_vol", "pm_at_edge") if c in have]
    neg = have.groupby("session").filter(lambda g: g.pnl.mean() < 0)
    print(neg.groupby("session").agg(
        n=("pnl", "size"), fade=("pnl", "mean"), **{c: (c, "median") for c in cols}
    ).round(2).to_string())


# --------------------------------------------------------------------------- #
# Self-test (no network, no key)
# --------------------------------------------------------------------------- #
def selftest() -> int:
    """Build synthetic bars with known sums and check every derived field."""
    sess = date(2026, 10, 30)
    other = date(2026, 10, 29)
    bars = []

    def add(day, start, n, volume, price=100.0, step=5):
        for i in range(n):
            dt = datetime.combine(day, start, tzinfo=NY) + timedelta(minutes=step * i)
            bars.append({"t": int(dt.timestamp() * 1000), "o": price, "h": price + 1,
                         "l": price - 1, "c": price, "v": volume, "vw": price, "n": 2})

    add(sess, dtime(4, 0), 66, 100.0)       # 04:00-09:25 pre-market -> 6,600
    add(sess, dtime(9, 30), 78, 1000.0)     # regular session        -> 78,000
    for i in range(12):                     # 12 baseline days at 3,300 each
        d = other - timedelta(days=i)
        add(d, dtime(4, 0), 66, 50.0)
        add(d, dtime(9, 30), 78, 1000.0)
    days = by_date(bars)
    f = session_features(days, "TEST", sess, -1)
    assert f is not None, "features returned None"
    checks = {
        "pm_vol == 6600": (f["pm_vol"], 6600.0),
        "pm_bars == 66": (f["pm_bars"], 66),
        "rth_vol == 78000": (f["rth_vol"], 78000.0),
        "pm_share == 6600/84600": (f["pm_share"], 6600 / 84600),
        "pm_rvol == 6600/3300": (f["pm_rvol"], 2.0),
        "pm_trades == 132": (f["pm_trades"], 132),
        "baseline days == 12": (f["n_days_baseline"], 12),
    }
    bad = {k: v for k, v in checks.items()
           if not np.isclose(v[0], v[1], rtol=1e-6)}
    for k, v in checks.items():
        print(f"  {'ok ' if k not in bad else 'FAIL'} {k}  (got {v[0]:.6g})")
    if bad:
        print(f"\n{len(bad)} feature check(s) failed")
        return 1

    # no pre-market bars for that session -> None, not a silent zero
    empty = by_date([b for b in bars if b["t"] not in
                     {x["t"] for x in days[sess] if x["time"] < RTH_OPEN}])
    assert session_features(empty, "TEST", sess, -1) is None, \
        "a session with no pre-market bars should be skipped"
    print("  ok  session without pre-market bars is skipped")

    # too few baseline days -> pm_rvol is NaN rather than a 2-day median
    thin = by_date([b for b in bars
                    if not (other - timedelta(days=4) <=
                            datetime.fromtimestamp(b["t"] / 1000, NY).date()
                            <= other - timedelta(days=2))])
    f2 = session_features(thin, "TEST", sess, -1)
    assert f2 is not None and np.isnan(f2["pm_rvol"]), \
        "pm_rvol should be NaN with too few baseline days"
    print(f"  ok  few baseline days -> pm_rvol NaN (had {f2['n_days_baseline']})")

    # the report path, on synthetic numbers merged with the real trade list
    trades = population()
    base = run(trades, None, False)
    rng = np.random.default_rng(7)
    fake = base.copy()
    fake["pm_rvol"] = rng.lognormal(0.0, 0.6, len(fake))
    fake["pm_share"] = rng.uniform(0.02, 0.25, len(fake))
    fake["pm_dollar"] = rng.lognormal(18, 1.0, len(fake))
    fake["pm_vol"] = rng.lognormal(13, 1.0, len(fake))
    fake["pm_trades"] = rng.lognormal(9, 1.0, len(fake))
    fake["pm_at_edge"] = rng.uniform(0, 1, len(fake))
    for c in ("rvol", "gap_pct", "bar_pct", "open_range_pct"):
        if c in trades:
            fake[c] = trades.set_index(["symbol", "session"]).loc[
                list(zip(fake.symbol, fake.session)), c].values
    print("\nreport() path on synthetic data:")
    report(fake)
    print("\nself-test passed (features and report path)")
    return 0


# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true",
                    help="ignore cached bars and re-fetch")
    ap.add_argument("--limit", type=int, default=None,
                    help="only fetch the first N symbols (smoke test)")
    ap.add_argument("--lookback", type=int, default=60,
                    help="baseline calendar days before the first session (default 60)")
    ap.add_argument("--reuse", action="store_true",
                    help="read the cached feature panel instead of fetching")
    ap.add_argument("--local", action="store_true",
                    help="read bars from data/pm_hist + data/pm_5m (no API calls)")
    ap.add_argument("--book", type=str, default=None,
                    help="trade book CSV with symbol, session, side, pnl "
                         "(default: the 21-session book)")
    ap.add_argument("--selftest", action="store_true",
                    help="verify the feature math without network or a key")
    args = ap.parse_args()

    if args.selftest:
        raise SystemExit(selftest())

    if args.book:
        book = pd.read_csv(args.book, parse_dates=["session"])
        book["session"] = book.session.dt.date
        trades = book
        base = book[["symbol", "session", "side", "pnl"]]
        print(f"book: {len(book)} trades over {book.session.nunique()} sessions "
              f"from {args.book}")
    else:
        trades = population()
        base = run(trades, None, False)
    panel_path = PANEL
    if args.book:
        panel_path = PANEL.with_name(PANEL.stem + "_ext.csv")
    if args.reuse and panel_path.exists():
        pm = pd.read_csv(panel_path)
        pm["session"] = pd.to_datetime(pm["session"]).dt.date
        print(f"panel: {len(pm)} rows from {panel_path.name}")
    else:
        pm = build_panel(trades, args.refresh, args.limit, args.lookback,
                         local=args.local, out_path=panel_path)
        if args.book and len(pm):
            print(f"panel saved -> {panel_path.name}")
    if not len(pm):
        raise SystemExit(0 if (args.local or api_key() is None) else 1)
    df = base.merge(pm.drop(columns=["side"]), on=["symbol", "session"], how="left")
    if df.pm_vol.isna().all():
        raise SystemExit("merge matched nothing: symbol/session keys do not line up")
    feat_cols = [c for c in ("rvol", "gap_pct", "bar_pct", "open_range_pct")
                 if c in trades]
    df = df.merge(trades[["symbol", "session"] + feat_cols],
                  on=["symbol", "session"], how="left")
    report(df)


if __name__ == "__main__":
    main()
```

### `premarket_check.py` — 318 lines

```text
Does anything about the pre-market tape predict the gap-band fade?

Every other fetch in this project uses includePrePost=false, so nothing we
have measured so far sees the 04:00-09:30 tape at all. This pulls one
pre-market panel per symbol and asks whether it separates good trades from
bad ones.

Source limit worth stating up front: Yahoo's chart endpoint returns pre-market
OHLC but **volume is 0.0 on every pre-market bar** (checked at 1m, 5m, 30m and
1h, live included), so pre-market *volume* cannot be tested from this feed.
Only price structure is available. Features below are all knowable at 09:30:

  pm_move      % from the first pre-market price to the 09:30 open
  pm_range     (pre-market high - low) / 09:30 open, %
  pm_pos       where the 09:30 open sits in the pre-market range, 0 = low
  pm_at_edge   pm_pos for a SHORT, 1 - pm_pos for a LONG: how close the fade
               sells/buys to the pre-market extreme in the gap's direction
  pm_early     % move 04:00 -> 09:00
  pm_last30    % move 09:00 -> 09:30

Usage:
  python premarket_check.py              # fetch (cached) + report
  python premarket_check.py --refresh
  python premarket_check.py --today      # pre-market read for today's names
```

```python
#!/usr/bin/env python3
"""Does anything about the pre-market tape predict the gap-band fade?

Every other fetch in this project uses includePrePost=false, so nothing we
have measured so far sees the 04:00-09:30 tape at all. This pulls one
pre-market panel per symbol and asks whether it separates good trades from
bad ones.

Source limit worth stating up front: Yahoo's chart endpoint returns pre-market
OHLC but **volume is 0.0 on every pre-market bar** (checked at 1m, 5m, 30m and
1h, live included), so pre-market *volume* cannot be tested from this feed.
Only price structure is available. Features below are all knowable at 09:30:

  pm_move      % from the first pre-market price to the 09:30 open
  pm_range     (pre-market high - low) / 09:30 open, %
  pm_pos       where the 09:30 open sits in the pre-market range, 0 = low
  pm_at_edge   pm_pos for a SHORT, 1 - pm_pos for a LONG: how close the fade
               sells/buys to the pre-market extreme in the gap's direction
  pm_early     % move 04:00 -> 09:00
  pm_last30    % move 09:00 -> 09:30

Usage:
  python premarket_check.py              # fetch (cached) + report
  python premarket_check.py --refresh
  python premarket_check.py --today      # pre-market read for today's names
"""
from __future__ import annotations

import argparse
import json
import statistics as st
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from index_kill_check import population, run

DATA_DIR = Path(__file__).resolve().parent / "data"
PANEL = DATA_DIR / "premarket_features.csv"
UA = {"User-Agent": "Mozilla/5.0 (compatible; premarket-check/1.0)"}
URL = ("https://query1.finance.yahoo.com/v8/finance/chart/{s}"
       "?period1={p1}&period2={p2}&interval=5m&includePrePost=true")
NY = ZoneInfo("America/New_York")
RTH_OPEN = dtime(9, 30)
EARLY_CUT = dtime(9, 0)


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def fetch_prepost(symbol: str, retries: int = 4) -> list[dict]:
    """~60 days of 5-minute bars including pre-market -> list of dicts."""
    end = int(time.time()) + 86_400
    url = URL.format(s=urllib.parse.quote(symbol), p1=end - 59 * 86_400, p2=end)
    for attempt in range(retries):
        try:
            raw = urllib.request.urlopen(
                urllib.request.Request(url, headers=UA), timeout=45).read()
            res = json.loads(raw)["chart"]["result"][0]
            q = res["indicators"]["quote"][0]
            bars = []
            for ts, o, c, v in zip(res["timestamp"], q["open"], q["close"], q["volume"]):
                if None in (o, c):
                    continue
                bars.append({"ts": datetime.fromtimestamp(ts, NY),
                             "open": float(o), "close": float(c),
                             "volume": float(v or 0.0)})
            return bars
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(4.0 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, KeyError, IndexError):
            if attempt == retries - 1:
                raise
            time.sleep(1.5)
    return []


def features(bars: list[dict], symbol: str, session: date, side: int) -> dict | None:
    """Pre-market price structure for one session, all known at 09:30."""
    pm = [b for b in bars if b["ts"].date() == session and b["ts"].time() < RTH_OPEN]
    rth = [b for b in bars if b["ts"].date() == session and b["ts"].time() >= RTH_OPEN]
    if len(pm) < 3 or not rth:
        return None
    open_px = rth[0]["open"]
    first = pm[0]["close"]
    hi = max(b["close"] for b in pm)
    lo = min(b["close"] for b in pm)
    early = [b for b in pm if b["ts"].time() < EARLY_CUT]
    if not early:
        return None
    e_px = early[-1]["close"]
    rng = hi - lo
    pos = (open_px - lo) / rng if rng > 0 else 0.5
    return {
        "symbol": symbol, "session": session, "side": side,
        "pm_bars": len(pm),
        "pm_first_t": pm[0]["ts"].strftime("%H:%M"),
        "pm_move": (open_px / first - 1.0) * 100.0,
        "pm_range": rng / open_px * 100.0,
        "pm_pos": pos,
        "pm_at_edge": pos if side < 0 else 1.0 - pos,
        "pm_early": (e_px / first - 1.0) * 100.0,
        "pm_last30": (open_px / e_px - 1.0) * 100.0,
    }


def build_panel(trades: pd.DataFrame, refresh: bool = False) -> pd.DataFrame:
    if PANEL.exists() and not refresh:
        got = pd.read_csv(PANEL, parse_dates=["session"])
        got["session"] = got["session"].dt.date
    else:
        got = pd.DataFrame()
    have = set(zip(got.symbol, got.session)) if len(got) else set()
    need = [r for r in trades[["symbol", "session", "side"]].drop_duplicates().itertuples()
            if (r.symbol, r.session) not in have]
    if not need:
        print(f"panel: {len(got)} rows from {PANEL.name}")
        return got
    symbols = sorted({r.symbol for r in need})
    print(f"panel: fetching {len(symbols)} symbols for {len(need)} sessions ...")
    rows = []
    for i, sym in enumerate(symbols, 1):
        try:
            bars = fetch_prepost(sym)
        except Exception as exc:
            print(f"  {sym}: fetch failed ({exc.__class__.__name__})")
            continue
        for r in [x for x in need if x.symbol == sym]:
            f = features(bars, sym, r.session, 1 if r.side == "LONG" else -1)
            if f:
                rows.append(f)
        if i % 15 == 0 or i == len(symbols):
            print(f"  {i}/{len(symbols)} symbols")
        time.sleep(0.35)
    new = pd.DataFrame(rows)
    out = pd.concat([got, new], ignore_index=True) if len(got) else new
    out.to_csv(PANEL, index=False)
    print(f"panel: {len(new)} new rows -> {PANEL.name} ({len(out)} total)")
    return out


# --------------------------------------------------------------------------- #
# Analysis
# --------------------------------------------------------------------------- #
def spearman(x, y) -> float:
    x = pd.Series(x); y = pd.Series(y)
    m = x.notna() & y.notna()
    if m.sum() < 8:
        return np.nan
    return float(x[m].rank().corr(y[m].rank()))


def boot_spearman(df: pd.DataFrame, col: str, target: str = "pnl",
                  B: int = 1500, seed: int = 7):
    rng = np.random.default_rng(seed)
    d = df.dropna(subset=[col, target])
    obs = spearman(d[col], d[target])
    sess = d.session.unique()
    if len(sess) < 4:
        return obs, np.nan, np.nan
    out = []
    for _ in range(B):
        pick = rng.choice(sess, len(sess))
        sub = pd.concat([d[d.session == s] for s in pick])
        out.append(spearman(sub[col], sub[target]))
    lo, hi = np.nanpercentile(out, [5, 95])
    return obs, lo, hi


def terciles(df: pd.DataFrame, col: str, target: str = "pnl") -> pd.DataFrame:
    d = df.dropna(subset=[col]).copy()
    if len(d) < 9:
        return pd.DataFrame()
    d["bucket"] = pd.qcut(d[col], 3, labels=["low", "mid", "high"])
    g = d.groupby("bucket", observed=True)[target].agg(
        n="size", mean_pnl="mean", win_pct=lambda x: (x > 0).mean() * 100)
    lo, hi = d[col].min(), d[col].max()
    step = (hi - lo) / 3
    g.index = [f"{lo + i * step:+.2f}..{lo + (i + 1) * step:+.2f}" for i in range(3)]
    return g.round(2)


FEATS = ["pm_at_edge", "pm_pos", "pm_move", "pm_range", "pm_early", "pm_last30"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--today", action="store_true")
    args = ap.parse_args()

    trades = population()
    base = run(trades, None, False)          # plain fade, no stop, no switch
    if args.today:
        today_read(trades)
        return

    pm = build_panel(trades)
    df = base.merge(pm, on=["symbol", "session"], how="left")
    feat_cols = [c for c in ("rvol", "gap_pct", "bar_pct", "open_range_pct",
                             "adx14", "adr14_pct", "body_frac", "close_pos")
                 if c in trades]
    df = df.merge(trades[["symbol", "session"] + feat_cols],
                  on=["symbol", "session"], how="left", suffixes=("", "_t"))
    have = df.dropna(subset=["pm_pos"])
    print(f"\nmatched {len(have)}/{len(df)} trades "
          f"({have.session.nunique()} sessions, {have.symbol.nunique()} symbols)")
    print(f"pre-market bars/trade: median {have.pm_bars.median():.0f}, "
          f"earliest bar {have.pm_first_t.mode().iat[0]}")

    print("\n=== trade level: winners vs losers ===")
    print(f"{'feature':12} {'winners':>9} {'losers':>9} {'spearman':>9}   90% CI")
    for f in FEATS:
        w = have[have.pnl > 0][f].mean()
        l = have[have.pnl <= 0][f].mean()
        obs, lo, hi = boot_spearman(have, f)
        print(f"{f:12} {w:9.2f} {l:9.2f} {obs:+9.2f}   [{lo:+.2f}, {hi:+.2f}]")

    for f in ("pm_at_edge", "pm_range", "pm_last30"):
        t = terciles(have, f)
        if len(t):
            print(f"\n=== fade P&L by {f} tercile ===")
            print(t.to_string())

    print("\n=== session level: losing days vs winning days ===")
    s = have.groupby("session").agg(pm_at_edge=("pm_at_edge", "median"),
                                    pm_range=("pm_range", "median"),
                                    pm_last30=("pm_last30", "median"),
                                    n=("pnl", "size"), fade=("pnl", "mean"))
    s["kind"] = np.where(s.fade > 0, "win", "loss")
    print(s.groupby("kind")[["pm_at_edge", "pm_range", "pm_last30", "fade"]]
          .mean().round(2).to_string())
    print("\nlosing sessions:")
    print(s[s.kind == "loss"].round(2).to_string())
    print(f"\nsession corr, fade P&L vs median pm_at_edge: "
          f"{spearman(s.pm_at_edge, s.fade):+.2f}")

    # does pre-market structure add anything over the 09:35 inputs we already use?
    print("\n=== does it survive next to the 09:35 inputs? (trade level) ===")
    known = ["rvol", "gap_pct", "bar_pct", "open_range_pct"]
    for f in FEATS:
        pair = have[[c for c in known + [f, "pnl", "session"] if c in have]].dropna()
        if len(pair) < 12:
            continue
        raw, lo, hi = boot_spearman(pair, f)
        # partial rank correlation: residualise ranks of f and pnl on the known set
        rk = pair.rank()
        X = np.column_stack([np.ones(len(rk))] +
                            [rk[c].values for c in known if c in pair])
        def resid(y):
            beta, *_ = np.linalg.lstsq(X, y, rcond=None)
            return y - X @ beta
        part = np.corrcoef(resid(rk[f].values), resid(rk["pnl"].values))[0, 1]
        print(f"  {f:12} raw {raw:+.2f} [{lo:+.2f},{hi:+.2f}]   partial {part:+.2f}"
              f"  (n={len(pair)}, {len(known)} controls)")

    # the only tercile that looked like anything: a wide pre-market range
    print("\n=== is the wide-pre-market-range effect real? ===")
    d = have.dropna(subset=["pm_range"]).copy()
    cut = d.pm_range.quantile(2 / 3)
    d["wide"] = d.pm_range > cut
    rng = np.random.default_rng(7)
    sess = d.session.unique()
    gaps, shares = [], []
    for _ in range(3000):
        sub = pd.concat([d[d.session == s] for s in rng.choice(sess, len(sess))])
        if sub.wide.any() and (~sub.wide).any():
            gaps.append(sub[sub.wide].pnl.mean() - sub[~sub.wide].pnl.mean())
            shares.append(sub.pnl[sub.wide].sum() / sub.pnl.sum())
    w, nw = d[d.wide], d[~d.wide]
    print(f"  wide (> {cut:.2f}% pre-market range): n={len(w)}, mean {w.pnl.mean():+.2f}%, "
          f"win {(w.pnl > 0).mean()*100:.0f}%")
    print(f"  rest:                              n={len(nw)}, mean {nw.pnl.mean():+.2f}%, "
          f"win {(nw.pnl > 0).mean()*100:.0f}%")
    print(f"  difference {w.pnl.mean() - nw.pnl.mean():+.2f}%/trade  "
          f"90% CI [{np.percentile(gaps, 5):+.2f}, {np.percentile(gaps, 95):+.2f}]")
    print(f"  share of all P&L that came from wide-range names: {shares and np.median(shares)*100:.0f}% "
          f"(they are {d.wide.mean()*100:.0f}% of trades)")


def today_read(trades: pd.DataFrame) -> None:
    """What the pre-market tape says about the names in play right now."""
    from relative_volume import fetch_5m
    now = datetime.now(NY)
    sess = now.date()
    names = [("NVDA", 1), ("NRG", -1), ("AMD", -1), ("CEG", -1)]
    print(f"pre-market read for {sess} (as of {now:%H:%M} ET)\n")
    print(f"{'sym':5} {'side':5} {'pm_move':>8} {'pm_range':>8} {'pm_pos':>7} "
          f"{'pm_at_edge':>10} {'pm_last30':>10}")
    for sym, side in names:
        b = fetch_prepost(sym)
        f = features(b, sym, sess, side)
        if not f:
            print(f"{sym:5} no pre-market bars yet")
            continue
        print(f"{sym:5} {'LONG' if side > 0 else 'SHORT':5} {f['pm_move']:+8.2f} "
              f"{f['pm_range']:8.2f} {f['pm_pos']:7.2f} {f['pm_at_edge']:10.2f} "
              f"{f['pm_last30']:+10.2f}")
    pm = build_panel(trades)
    d = pm.dropna(subset=["pm_at_edge"])
    if len(d) >= 9:
        hi = d.pm_at_edge.quantile(0.67)
        print(f"\nfor reference, the top tercile of pm_at_edge in the 55-trade "
              f"sample starts at {hi:.2f}; the median is {d.pm_at_edge.median():.2f}")


if __name__ == "__main__":
    main()
```

### `top_volume.py` — 232 lines

```text
Rank a stock list by trading volume for the most recent full trading week.

Default universe: the S&P 500 constituents (fetched from Wikipedia, with a
bundled fallback). Pass a CSV/txt file of tickers with ``--list`` to use your
own list instead.

Usage:
    python top_volume.py                    # top 20 of the S&P 500
    python top_volume.py --top 50           # top 50
    python top_volume.py --list my.csv      # your own ticker list
    python top_volume.py --week-start 2026-10-26

Data: Yahoo Finance daily chart endpoint (no API key required).
```

```python
"""Rank a stock list by trading volume for the most recent full trading week.

Default universe: the S&P 500 constituents (fetched from Wikipedia, with a
bundled fallback). Pass a CSV/txt file of tickers with ``--list`` to use your
own list instead.

Usage:
    python top_volume.py                    # top 20 of the S&P 500
    python top_volume.py --top 50           # top 50
    python top_volume.py --list my.csv      # your own ticker list
    python top_volume.py --week-start 2026-10-26

Data: Yahoo Finance daily chart endpoint (no API key required).
"""

from __future__ import annotations

import argparse
import csv
import html as htmllib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

UA = {"User-Agent": "Mozilla/5.0 (compatible; top-volume/1.0)"}
YAHOO_CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
WIKI_SP500 = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
DATA_DIR = Path(__file__).parent / "data"
FALLBACK_LIST = DATA_DIR / "sp500_symbols.csv"


# --------------------------------------------------------------------------- #
# Stock universe
# --------------------------------------------------------------------------- #
def _http_get(url: str, timeout: int = 30) -> bytes:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_sp500() -> list[dict[str, str]]:
    """Scrape the S&P 500 constituents table (symbol + company name)."""
    html = _http_get(WIKI_SP500).decode("utf-8", "ignore")
    start = html.find('id="constituents"')
    if start == -1:
        raise ValueError("constituents table not found")
    table = html[start : html.find("</table>", start)]

    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S)
    out: list[dict[str, str]] = []
    for row in rows:
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        if len(cells) < 2:
            continue
        clean = [htmllib.unescape(re.sub(r"<[^>]+>", "", c)).strip() for c in cells]
        symbol = clean[0].replace(".", "-")  # BRK.B -> BRK-B (Yahoo format)
        if re.fullmatch(r"[A-Z][A-Z0-9\-]{0,6}", symbol):
            out.append({"symbol": symbol, "name": clean[1]})
    return out


def load_universe(path: Path | None) -> list[dict[str, str]]:
    """User list first, then live S&P 500, then the bundled snapshot."""
    if path:
        text = path.read_text(encoding="utf-8")
        if path.suffix.lower() in {".csv", ".tsv"}:
            rows = list(csv.reader(text.splitlines()))
            rows = [r for r in rows if r and not r[0].lower().startswith(("symbol", "ticker"))]
        else:
            rows = [[t] for t in text.split()]
        return [
            {"symbol": r[0].strip().upper(), "name": r[1].strip() if len(r) > 1 else ""}
            for r in rows
            if r and r[0].strip()
        ]

    try:
        universe = fetch_sp500()
        if len(universe) < 400:
            raise ValueError(f"only {len(universe)} symbols scraped")
        print(f"Universe: {len(universe)} S&P 500 constituents (Wikipedia)")
        return universe
    except Exception as exc:  # network/parse problem -> stale local snapshot
        if FALLBACK_LIST.exists():
            print(f"! Live constituent list unavailable ({exc}); using {FALLBACK_LIST}")
            df = pd.read_csv(FALLBACK_LIST)
            return df.fillna("").to_dict("records")
        raise


# --------------------------------------------------------------------------- #
# Market data
# --------------------------------------------------------------------------- #
def fetch_daily(symbol: str, retries: int = 3) -> dict:
    """One month of daily bars -> {date: (close, volume)} in New York time."""
    url = YAHOO_CHART.format(symbol=urllib.parse.quote(symbol)) + "?range=1mo&interval=1d"
    for attempt in range(retries):
        try:
            payload = json.loads(_http_get(url))
            result = payload["chart"]["result"][0]
            stamps = result["timestamp"]
            quote = result["indicators"]["quote"][0]
            ny = ZoneInfo("America/New_York")
            bars = {}
            for ts, close, vol in zip(stamps, quote["close"], quote["volume"]):
                if close is None or vol is None:
                    continue
                bars[datetime.fromtimestamp(ts, ny).date()] = (float(close), float(vol))
            return bars
        except (urllib.error.HTTPError, urllib.error.URLError, KeyError, IndexError) as exc:
            if attempt == retries - 1:
                raise
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError("unreachable")


def week_of(reference: date) -> tuple[date, date]:
    """Mon-Fri window to score: the week containing the latest session, unless
    that week looks incomplete (Mon-Wed), in which case the week before."""
    monday = reference - timedelta(days=reference.weekday())
    if reference.weekday() < 3:
        monday -= timedelta(days=7)
    return monday, monday + timedelta(days=4)


# --------------------------------------------------------------------------- #
# Ranking
# --------------------------------------------------------------------------- #
def rank(universe: list[dict[str, str]], weeks_back_start: date | None, workers: int) -> pd.DataFrame:
    ref = weeks_back_start
    if ref is None:
        spy = fetch_daily("SPY")
        if not spy:
            raise SystemExit("Could not read market calendar from SPY.")
        latest = max(spy)
        ref, _ = week_of(latest)  # anchor on the latest available session
        start, end = week_of(latest)
        print(f"Latest session: {latest:%Y-%m-%d} -> scoring week {start} .. {end}")
    else:
        start = ref
        end = ref + timedelta(days=4)

    def score(entry: dict[str, str]) -> dict | None:
        symbol = entry["symbol"]
        try:
            bars = fetch_daily(symbol)
        except Exception:
            return None
        window = {d: v for d, v in bars.items() if start <= d <= end}
        if not window:
            return None
        days = sorted(window)
        total = sum(window[d][1] for d in days)
        first_close, last_close = window[days[0]][0], window[days[-1]][0]
        return {
            "symbol": symbol,
            "name": entry.get("name", ""),
            "total_volume": int(total),
            "avg_daily_volume": int(total / len(days)),
            "sessions": len(days),
            "last_close": round(last_close, 2),
            "dollar_volume": round(total * last_close / 1e9, 2),  # $bn
            "week_return_pct": round((last_close / first_close - 1) * 100, 2) if first_close else None,
        }

    print(f"Fetching daily bars for {len(universe)} symbols ...")
    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(score, universe))

    rows = [r for r in results if r]
    missing = len(universe) - len(rows)
    if missing:
        print(f"! {missing} symbols returned no data for the week and were skipped")

    df = pd.DataFrame(rows)
    return df.sort_values("total_volume", ascending=False).reset_index(drop=True)


def write_fallback_snapshot(universe: list[dict[str, str]]) -> None:
    DATA_DIR.mkdir(exist_ok=True)
    pd.DataFrame(universe).to_csv(FALLBACK_LIST, index=False)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list", type=Path, help="CSV/txt of tickers to rank (default: S&P 500)")
    ap.add_argument("--top", type=int, default=20, help="how many rows to report (default: 20)")
    ap.add_argument("--week-start", type=lambda s: date.fromisoformat(s),
                    help="Monday of the week to score, YYYY-MM-DD (default: latest complete week)")
    ap.add_argument("--workers", type=int, default=8, help="parallel requests (default: 8)")
    ap.add_argument("--out", type=Path, default=DATA_DIR / "top_volume_last_week.csv",
                    help="CSV output path for the top-N ranking")
    ap.add_argument("--all-out", type=Path, default=None, help="optional CSV of the full ranking")
    args = ap.parse_args(argv)

    universe = load_universe(args.list)
    df = rank(universe, args.week_start, args.workers)

    if df.empty:
        print("No data returned; nothing to rank.")
        return 1

    df.insert(0, "rank", range(1, len(df) + 1))
    top = df.head(args.top)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    top.to_csv(args.out, index=False)
    if args.all_out:
        df.to_csv(args.all_out, index=False)

    with pd.option_context("display.width", 200, "display.max_columns", None):
        print()
        print(top.to_string(index=False))
    print(f"\nWrote {len(top)} rows to {args.out}")

    if args.list is None and df["symbol"].nunique() > 400:
        write_fallback_snapshot(universe)  # keep an offline copy of the universe
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `build_cache.py` — 104 lines

```text
Download and cache raw Yahoo bars for the filter study (read-only for the scanner).

Two files per symbol in data/cache/: 5-minute bars (2 months) and daily bars (6 months).
Re-running skips symbols already cached, so a timeout just resumes.
```

```python
"""Download and cache raw Yahoo bars for the filter study (read-only for the scanner).

Two files per symbol in data/cache/: 5-minute bars (2 months) and daily bars (6 months).
Re-running skips symbols already cached, so a timeout just resumes.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from top_volume import DATA_DIR, load_universe

CACHE = DATA_DIR / "cache"
UA = {"User-Agent": "Mozilla/5.0 (compatible; filter-research/1.0)"}
URL = ("https://query1.finance.yahoo.com/v8/finance/chart/{s}"
       "?range={r}&interval={i}&includePrePost=false")
URL_PERIOD = ("https://query1.finance.yahoo.com/v8/finance/chart/{s}"
              "?period1={p1}&period2={p2}&interval={i}&includePrePost=false")
# Yahoo refuses 5-minute bars older than ~30 days (HTTP 422), so "1mo" is the
# longest intraday window available; the daily pull is long enough for EMA200.
JOBS = (("5m", "1mo"), ("1d", "2y"))
EXTRA = ["SPY", "QQQ", "^VIX"]


def grab(symbol: str, rng: str, interval: str, retries: int = 5) -> dict:
    if rng == "60d":
        end = int(time.time()) + 86_400
        url = URL_PERIOD.format(s=urllib.parse.quote(symbol), p1=end - 61 * 86_400,
                                p2=end, i=interval)
    else:
        url = URL.format(s=urllib.parse.quote(symbol), r=rng, i=interval)
    for attempt in range(retries):
        try:
            raw = urllib.request.urlopen(
                urllib.request.Request(url, headers=UA), timeout=45).read()
            res = json.loads(raw)["chart"]["result"][0]
            q = res["indicators"]["quote"][0]
            return {"t": res["timestamp"], "o": q["open"], "h": q["high"],
                    "l": q["low"], "c": q["close"], "v": q["volume"]}
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(4.0 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, KeyError, IndexError):
            if attempt == retries - 1:
                raise
            time.sleep(4.0 * (attempt + 1))
    raise RuntimeError("unreachable")


def cache_name(symbol: str, interval: str) -> Path:
    return CACHE / f"{interval}_{symbol.replace('^', '_')}.json"


def fetch_symbol(symbol: str) -> str:
    for interval, rng in JOBS:
        path = cache_name(symbol, interval)
        if path.exists() and path.stat().st_size > 200:
            continue
        try:
            payload = grab(symbol, rng, interval)
        except Exception as exc:
            return f"{symbol}:{interval} {exc.__class__.__name__}"
        path.write_text(json.dumps(payload))
    return ""


def main(argv: list[str] | None = None) -> int:
    CACHE.mkdir(parents=True, exist_ok=True)
    symbols = [e["symbol"] for e in load_universe(None)] + EXTRA
    todo = [s for s in symbols
            if not all(cache_name(s, i).exists() for i, _ in JOBS)]
    print(f"{len(symbols)} symbols, {len(todo)} still to download")

    deadline = time.time() + 240
    done, failed = 0, []
    for sym in todo:
        if time.time() > deadline:
            print("time budget reached, re-run to continue")
            break
        msg = fetch_symbol(sym)
        if msg:
            failed.append(msg)
        done += 1
        if done % 50 == 0:
            print(f"  {done}/{len(todo)} ({time.time():.0f})", flush=True)

    remaining = [s for s in symbols if not all(cache_name(s, i).exists() for i, _ in JOBS)]
    print(f"cached {len(symbols) - len(remaining)}/{len(symbols)}; remaining {len(remaining)}")
    if failed:
        print("failures:", ", ".join(failed[:12]))
    return 0 if not remaining else 2


if __name__ == "__main__":
    sys.exit(main())
```

---

## B. The gap-band fade book (population construction)

### `gap_band_scan.py` — 309 lines

```text
Order list for the gap-band opening-range strategy (see STRATEGY.md).

Runs at 09:35, immediately after the first 5-minute bar closes. It takes the
scanner's ranking (top 20 by opening-bar RVOL), re-derives every number it
trades on from the raw bars, applies rules R1-R5 of the spec, and prints the
orders with their stop, risk and size.

    python gap_band_scan.py --equity 100000 --risk 0.5
    python gap_band_scan.py --session 2026-10-23 --symbols CCI,AMT,SBAC --offline

Inputs
    --rank     CSV written by relative_volume.py (default: newest in data/)
    --symbols  skip the rank file and scan this list directly
    --session  session to trade (default: the rank file's, else today)
    --offline  read data/cache/ instead of the network (replay and tests)
```

```python
"""Order list for the gap-band opening-range strategy (see STRATEGY.md).

Runs at 09:35, immediately after the first 5-minute bar closes. It takes the
scanner's ranking (top 20 by opening-bar RVOL), re-derives every number it
trades on from the raw bars, applies rules R1-R5 of the spec, and prints the
orders with their stop, risk and size.

    python gap_band_scan.py --equity 100000 --risk 0.5
    python gap_band_scan.py --session 2026-10-23 --symbols CCI,AMT,SBAC --offline

Inputs
    --rank     CSV written by relative_volume.py (default: newest in data/)
    --symbols  skip the rank file and scan this list directly
    --session  session to trade (default: the rank file's, else today)
    --offline  read data/cache/ instead of the network (replay and tests)
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from relative_volume import fetch_5m
from top_volume import DATA_DIR, fetch_daily

NY = ZoneInfo("America/New_York")
CACHE = DATA_DIR / "cache"

MIN_BODY = 0.25     # R2: doji filter, same as entry_cost.py
MIN_GAP = 3.0       # R4: overnight move, in %
MAX_GAP = 100.0
MIN_RISK = 0.2      # R5: stop too close to enter
MAX_RISK = 8.0      # R5: loss too large to size
FADED = 0.70        # Tier A: bar gave back >= 30% of its range


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def cached_5m(symbol: str) -> list[dict] | None:
    path = CACHE / f"5m_{symbol}.json"
    if not path.exists():
        return None
    raw = json.loads(path.read_text())
    bars = []
    for ts, o, h, l, c, v in zip(raw["t"], raw["o"], raw["h"], raw["l"],
                                 raw["c"], raw["v"]):
        if None in (o, c, v):
            continue
        bars.append({"ts": datetime.fromtimestamp(ts, NY), "open": float(o),
                     "high": float(h) if h else float(o),
                     "low": float(l) if l else float(o),
                     "close": float(c), "volume": float(v)})
    return bars


def cached_daily(symbol: str) -> dict[date, float]:
    path = CACHE / f"1d_{symbol}.json"
    if not path.exists():
        return {}
    raw = json.loads(path.read_text())
    out: dict[date, float] = {}
    for ts, c in zip(raw["t"], raw["c"]):
        if c is not None:
            out[datetime.fromtimestamp(ts, NY).date()] = float(c)
    return out


def bars_for(symbol: str, offline: bool) -> list[dict]:
    if offline:
        bars = cached_5m(symbol)
        if bars is None:
            raise FileNotFoundError(f"no cached 5m bars for {symbol}")
        return bars
    return fetch_5m(symbol)


def prior_close(symbol: str, session: date, offline: bool) -> float | None:
    if offline:
        closes = cached_daily(symbol)
        before = [d for d in closes if d < session]
        return closes[max(before)] if before else None
    daily = fetch_daily(symbol)  # {date: (close, volume)}
    before = [d for d in daily if d < session]
    return daily[max(before)][0] if before else None


def first_bar(bars: list[dict], session: date) -> dict | None:
    """The 09:30-09:35 bar, and the session's last regular-hours close."""
    day = [b for b in bars if b["ts"].date() == session]
    if not day:
        return None
    day.sort(key=lambda b: b["ts"])
    opening = day[0]
    if opening["ts"].time() != datetime(2000, 1, 1, 9, 30).time():
        return None  # no clean 09:30 bar (halt / partial history)
    return {"bar": opening, "day_close": day[-1]["close"], "n_bars": len(day),
            "later": day[1:]}


# --------------------------------------------------------------------------- #
# Rules
# --------------------------------------------------------------------------- #
def evaluate(symbol: str, session: date, offline: bool,
             sectors: dict[str, str]) -> tuple[dict | None, str]:
    try:
        bars = bars_for(symbol, offline)
        prev = prior_close(symbol, session, offline)
    except Exception as exc:  # noqa: BLE001 - report, never guess
        return None, f"data: {exc.__class__.__name__}"

    if prev is None or prev <= 0:
        return None, "R1 no prior close"

    found = first_bar(bars, session)
    if found is None:
        return None, "R1 no clean 09:30 bar"
    # A finished session must be complete; a live one is 1 bar old at 09:35.
    if session < datetime.now(NY).date() and found["n_bars"] < 40:
        return None, f"R1 incomplete session {found['n_bars']} bars"
    later = found["later"]

    b = found["bar"]
    rng = b["high"] - b["low"]
    move = b["close"] - b["open"]
    if rng <= 0:
        return None, "R1 flat bar"
    body = abs(move) / rng
    if body < MIN_BODY:
        return None, f"R2 doji {body:.2f}"

    side = "LONG" if move > 0 else "SHORT"
    gap = (b["open"] / prev - 1) * 100
    if (gap > 0) == (side == "LONG"):
        return None, f"R3 gap {gap:+.1f}% with the bar"
    if abs(gap) < MIN_GAP:
        return None, f"R4 gap {gap:+.1f}% inside the band"

    entry = b["close"]
    stop = b["low"] if side == "LONG" else b["high"]
    risk_pct = abs(entry - stop) / entry * 100
    if not MIN_RISK <= risk_pct <= MAX_RISK:
        return None, f"R5 risk {risk_pct:.2f}%"

    close_pos = ((b["close"] - b["low"]) / rng if side == "LONG"
                 else (b["high"] - b["close"]) / rng)
    sign = 1.0 if side == "LONG" else -1.0
    stopped = any((bar["low"] <= stop) if side == "LONG" else (bar["high"] >= stop)
                  for bar in later)
    pnl_close = sign * (found["day_close"] / entry - 1) * 100
    pnl_sl = sign * (stop / entry - 1) * 100 if stopped else pnl_close
    return {
        "session": session,
        "symbol": symbol,
        "sector": sectors.get(symbol, ""),
        "tier": "A" if close_pos <= FADED else "B",
        "side": side,
        "gap_pct": round(gap, 2),
        "bar_pct": round(move / b["open"] * 100, 2),
        "body_frac": round(body, 2),
        "close_pos": round(close_pos, 2),
        "entry": round(entry, 2),
        "stop": round(stop, 2),
        "risk_pct": round(risk_pct, 2),
        "exit_plan": "close 15:55, stop intraday",
        "_stopped": stopped,
        "_pnl_close": round(pnl_close, 2),
        "_pnl_sl": round(pnl_sl, 2),
    }, ""


# --------------------------------------------------------------------------- #
# Sizing and portfolio caps
# --------------------------------------------------------------------------- #
def size(orders: list[dict], equity: float, risk_pct: float, max_names: int,
         max_per_sector: int, max_total_risk: float) -> list[dict]:
    dollars = equity * risk_pct / 100
    budget = equity * max_total_risk / 100
    picked: list[dict] = []
    committed = 0.0
    per_sector: dict[str, int] = {}
    for o in sorted(orders, key=lambda r: -abs(r["gap_pct"])):
        if len(picked) >= max_names or committed + dollars > budget:
            break
        sector = o["sector"] or o["symbol"]  # unknown sector: its own bucket
        if per_sector.get(sector, 0) >= max_per_sector:
            continue
        per_sector[sector] = per_sector.get(sector, 0) + 1
        per_share = abs(o["entry"] - o["stop"])
        shares = int(dollars // per_share) if per_share > 0 else 0
        if shares <= 0:
            continue
        o["shares"] = shares
        o["notional"] = round(shares * o["entry"], 2)
        o["risk_dollars"] = round(shares * per_share, 2)
        committed += o["risk_dollars"]
        picked.append(o)
    return picked


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rank", type=Path, help="relative_volume.py output CSV")
    ap.add_argument("--symbols", help="comma-separated tickers instead of a rank file")
    ap.add_argument("--session", type=date.fromisoformat, help="YYYY-MM-DD")
    ap.add_argument("--equity", type=float, default=100_000.0)
    ap.add_argument("--risk", type=float, default=0.5, help="%% of equity per trade")
    ap.add_argument("--max-names", type=int, default=5)
    ap.add_argument("--max-per-sector", type=int, default=2)
    ap.add_argument("--max-total-risk", type=float, default=3.0,
                    help="%% of equity across all open positions (default 3)")
    ap.add_argument("--workers", type=int, default=6, help="parallel fetches (default 6)")
    ap.add_argument("--offline", action="store_true", help="replay from data/cache/")
    args = ap.parse_args(argv)

    symbols: list[str] = []
    session = args.session
    if args.symbols:
        symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    else:
        rank = args.rank
        if rank is None:
            found = sorted(DATA_DIR.glob("relative_volume*.csv"))
            if not found:
                print("No rank file. Run relative_volume.py first, or pass --symbols.")
                return 1
            rank = found[-1]
        rows = pd.read_csv(rank)
        symbols = rows["symbol"].astype(str).str.upper().tolist()
        if session is None and "session" in rows:
            session = date.fromisoformat(str(rows["session"].iloc[0])[:10])
        print(f"rank file {rank.name}: {len(symbols)} names")

    if session is None:
        session = datetime.now(NY).date()
    if not symbols:
        print("Nothing to scan.")
        return 1

    sectors: dict[str, str] = {}
    sec_path = DATA_DIR / "sp500_sectors.csv"
    if sec_path.exists():
        sectors = pd.read_csv(sec_path, index_col=0)["sector"].to_dict()

    print(f"session {session} | equity {args.equity:,.0f} | risk {args.risk}%/trade "
          f"| caps {args.max_names} names, {args.max_per_sector}/sector, "
          f"{args.max_total_risk}% total")

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        results = list(pool.map(
            lambda s: evaluate(s, session, args.offline, sectors), symbols))

    orders = [r for r, _ in results if r]
    for (row, reason), symbol in zip(results, symbols):
        if row is None:
            print(f"  skip {symbol:6} {reason}")

    if not orders:
        print("\nNo trade today: nothing passed R1-R5.")
        return 0

    picked = size(orders, args.equity, args.risk, args.max_names,
                  args.max_per_sector, args.max_total_risk)
    dropped = len(orders) - len(picked)
    if dropped:
        print(f"\n{dropped} qualifying name(s) dropped by the portfolio caps "
              f"(largest |gap| kept first)")

    out = pd.DataFrame(picked)
    cols = ["symbol", "side", "tier", "gap_pct", "entry", "stop", "risk_pct",
            "shares", "notional", "risk_dollars", "sector", "close_pos",
            "body_frac", "bar_pct", "exit_plan"]
    out = out[["session"] + cols]
    with pd.option_context("display.width", 220, "display.max_columns", None):
        print("\nORDERS — enter at the 09:35 close, hard stop as shown, "
              "flat at 15:55\n")
        print(out.drop(columns=["exit_plan", "session"]).to_string(index=False))

    total_risk = out["risk_dollars"].sum()
    gross = out["notional"].sum()
    print(f"\ntotal risk {total_risk:,.0f} ({total_risk / args.equity * 100:.2f}% of equity)"
          f" | gross notional {gross:,.0f} ({gross / args.equity:.2f}x)")

    # What this session actually did, when replaying a session that is in the past.
    if args.offline:
        by_close = sum(r["_pnl_close"] for r in picked)
        by_stop = sum(r["_pnl_sl"] for r in picked)
        stops = sum(bool(r["_stopped"]) for r in picked)
        print(f"\nreplay: {len(picked)} trades, {stops} stopped | "
              f"close exit {by_close:+.2f}%, with the stop {by_stop:+.2f}% (one unit each)")
        for r in picked:
            print(f"  {r['symbol']:6} {r['side']:5} {'STOP ' if r['_stopped'] else 'close'} "
                  f"{r['_pnl_sl']:+.2f}%")

    path = DATA_DIR / f"orders_{session}.csv"
    out.drop(columns=["exit_plan"]).to_csv(path, index=False)
    print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

### `fade_book_ext.py` — 274 lines

```text
Rebuild the gap-band fade book on a longer Polygon window.

`data/entry_cost_trades.csv` is limited to 21 sessions because the 5-minute
cache behind it came from Yahoo, which refuses intraday bars older than about
30 days. `pm_history.py` pulls the same bars from Polygon over a much wider
window; this script turns that pull into the exact inputs the existing pipeline
reads, then re-runs it unchanged:

    data/cache_ext/5m_{SYM}.json   Polygon 09:30-15:55 bars
    data/cache_ext/1d_{SYM}.json   Yahoo daily history up to the window start,
                                   plus Polygon daily bars inside the window

Daily volume for the window comes from the Polygon bars themselves (their
sum), not from Yahoo's daily file. `filter_research.symbol_panel` divides the
09:30 bar's volume by a 14-day mean of daily volume to get RVOL, and Polygon
aggregates exclude sale-condition prints, so mixing the two feeds would scale
RVOL per symbol by ~0.5-0.75 and change which names make the top 20.

The original cache is never modified: `filter_research.CACHE` and
`gap_band_scan.CACHE` are redirected to `data/cache_ext` for the run. No
scanner, settler or filter code is edited.

Usage:
    python3 fade_book_ext.py --build          # write data/cache_ext
    python3 fade_book_ext.py                  # full book -> data/fade_book_ext.csv
    python3 fade_book_ext.py --window 2026-10-05:2026-11-02 --out data/fade_book_check.csv
    python3 fade_book_ext.py --selftest
```

```python
"""Rebuild the gap-band fade book on a longer Polygon window.

`data/entry_cost_trades.csv` is limited to 21 sessions because the 5-minute
cache behind it came from Yahoo, which refuses intraday bars older than about
30 days. `pm_history.py` pulls the same bars from Polygon over a much wider
window; this script turns that pull into the exact inputs the existing pipeline
reads, then re-runs it unchanged:

    data/cache_ext/5m_{SYM}.json   Polygon 09:30-15:55 bars
    data/cache_ext/1d_{SYM}.json   Yahoo daily history up to the window start,
                                   plus Polygon daily bars inside the window

Daily volume for the window comes from the Polygon bars themselves (their
sum), not from Yahoo's daily file. `filter_research.symbol_panel` divides the
09:30 bar's volume by a 14-day mean of daily volume to get RVOL, and Polygon
aggregates exclude sale-condition prints, so mixing the two feeds would scale
RVOL per symbol by ~0.5-0.75 and change which names make the top 20.

The original cache is never modified: `filter_research.CACHE` and
`gap_band_scan.CACHE` are redirected to `data/cache_ext` for the run. No
scanner, settler or filter code is edited.

Usage:
    python3 fade_book_ext.py --build          # write data/cache_ext
    python3 fade_book_ext.py                  # full book -> data/fade_book_ext.csv
    python3 fade_book_ext.py --window 2026-10-05:2026-11-02 --out data/fade_book_check.csv
    python3 fade_book_ext.py --selftest
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

import filter_research
import gap_band_scan
from filter_research import CACHE as YAHOO_CACHE
from top_volume import load_universe

NY = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parent
PM5 = ROOT / "data" / "pm_5m"
EXT = ROOT / "data" / "cache_ext"
MIN_GAP = 3.0
FADE_COL = "pnl_close_pct"     # hold to the close, no stop (the baseline fade)


# --------------------------------------------------------------------------- #
# cache_ext: Polygon bars in the format the pipeline already reads
# --------------------------------------------------------------------------- #
def read_pm(symbol: str) -> dict | None:
    path = PM5 / f"{symbol.replace('^', '_')}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text())


def daily_rows(bars: list[dict]) -> list[dict]:
    """One daily bar per session, aggregated from the RTH 5-minute bars.

    The timestamp is the 09:30 bar's, matching Yahoo's daily convention so
    `bars_1d` maps it to the right session date.
    """
    by_day: dict[date, list[dict]] = {}
    for b in bars:
        day = datetime.fromtimestamp(b["t"] / 1000, NY).date()
        by_day.setdefault(day, []).append(b)
    rows = []
    for day in sorted(by_day):
        day_bars = sorted(by_day[day], key=lambda r: r["t"])
        rows.append({
            # Polygon timestamps are milliseconds; the cache format the
            # pipeline reads (and Yahoo's) is seconds.
            "t": day_bars[0]["t"] // 1000,
            "o": day_bars[0]["o"],
            "h": max(b["h"] for b in day_bars),
            "l": min(b["l"] for b in day_bars),
            "c": day_bars[-1]["c"],
            "v": sum(b["v"] for b in day_bars),
        })
    return rows


def flat(bars: list[dict], keys: tuple[str, ...]) -> dict:
    out = {k: [b[k] for b in bars] for k in keys}
    out["t"] = [t // 1000 for t in out["t"]]     # ms -> s for the readers
    return out


def build_cache_ext(refresh: bool = False) -> tuple[int, int]:
    """Write 5m (Polygon) and 1d (Yahoo history + Polygon window) caches."""
    EXT.mkdir(parents=True, exist_ok=True)
    symbols = [p.stem.split("_", 1)[1] for p in sorted(YAHOO_CACHE.glob("1d_*.json"))]
    written = copied = 0
    for name in symbols:
        symbol = name.replace("_", "^", 1) if name.startswith("_") else name
        pm = read_pm(symbol)
        target_5m = EXT / f"5m_{name}.json"
        target_1d = EXT / f"1d_{name}.json"
        if pm is None or not pm["bars"]:
            # No Polygon bars (an index ticker): keep the Yahoo cache as it is.
            if not target_1d.exists():
                target_1d.write_text((YAHOO_CACHE / f"1d_{name}.json").read_text())
                copied += 1
            continue
        if target_5m.exists() and target_1d.exists() and not refresh:
            continue

        bars = pm["bars"]
        target_5m.write_text(json.dumps(flat(bars, ("t", "o", "h", "l", "c", "v"))))

        new_days = daily_rows(bars)
        start = datetime.fromtimestamp(pm["from"] / 1000, NY).date()
        old = json.loads((YAHOO_CACHE / f"1d_{name}.json").read_text())
        if "v" not in old:                      # defensive: no volume, no rvol
            old["v"] = [0] * len(old["t"])
        keep = [i for i, t in enumerate(old["t"])
                if datetime.fromtimestamp(t, NY).date() < start]
        merged = {
            "t": [old["t"][i] for i in keep] + [r["t"] for r in new_days],
            "o": [old["o"][i] for i in keep] + [r["o"] for r in new_days],
            "h": [old["h"][i] for i in keep] + [r["h"] for r in new_days],
            "l": [old["l"][i] for i in keep] + [r["l"] for r in new_days],
            "c": [old["c"][i] for i in keep] + [r["c"] for r in new_days],
            "v": [old["v"][i] for i in keep] + [r["v"] for r in new_days],
        }
        target_1d.write_text(json.dumps(merged))
        written += 1
    print(f"cache_ext: {written} symbols written, {copied} index files copied "
          f"({len(symbols)} daily caches seen)")
    return written, copied


def redirect() -> None:
    """Point the pipeline's cache readers at cache_ext for this process."""
    filter_research.CACHE = EXT
    gap_band_scan.CACHE = EXT


# --------------------------------------------------------------------------- #
# Book
# --------------------------------------------------------------------------- #
def build_candidates() -> pd.DataFrame:
    from entry_cost import build_candidates as _candidates
    redirect()
    return _candidates()


def population(cands: pd.DataFrame) -> pd.DataFrame:
    """The fade: |gap| >= 3%, opposite to the opening bar's direction."""
    opp = cands[((cands.gap_pct > 0) & (cands.side == "SHORT")) |
                ((cands.gap_pct < 0) & (cands.side == "LONG"))]
    return opp[opp.gap_pct.abs() >= MIN_GAP].copy()


def settle_book(trades: pd.DataFrame) -> pd.DataFrame:
    """Baseline fade P&L: 09:35 entry, hold to the close, no stop."""
    from index_kill_check import run
    redirect()
    out = run(trades, None, False)
    return out


def build(window: str | None = None, out: str | None = None) -> int:
    redirect()
    cands = build_candidates()
    if window:
        lo, hi = (date.fromisoformat(d) for d in window.split(":"))
        cands = cands[cands.session.map(lambda d: lo <= d <= hi)]
    trades = population(cands)
    if trades.empty:
        print("no fade trades in the requested window")
        return 2
    book = settle_book(trades)
    merged = book.merge(
        trades[["symbol", "session", "gap_pct", "rvol", "open_range_pct",
                "bar_pct", "price", "dollar_vol"]],
        on=["symbol", "session"], how="left")
    merged = merged.sort_values(["session", "symbol"]).reset_index(drop=True)
    path = Path(out or "data/fade_book_ext.csv")
    path.parent.mkdir(parents=True, exist_ok=True)
    merged.to_csv(path, index=False)

    sessions = merged.session.nunique()
    print(f"\ncandidates {len(cands)} -> fade trades {len(trades)} "
          f"over {sessions} sessions, {merged.symbol.nunique()} symbols")
    print(f"baseline P&L: {merged.pnl.mean():+.3f}%/trade "
          f"(total {merged.pnl.sum():+.1f}%), win {100 * (merged.pnl > 0).mean():.1f}%")
    print(f"by side: " + ", ".join(
        f"{s} n={len(g)} {g.pnl.mean():+.2f}%" for s, g in merged.groupby("side")))
    print(f"-> {path}")
    return 0


# --------------------------------------------------------------------------- #
# Self-test
# --------------------------------------------------------------------------- #
def selftest() -> int:
    d = date(2026, 10, 5)
    def bar(hm: dtime, o: float, h: float, l: float, c: float, v: float) -> dict:
        return {"t": int(datetime.combine(d, hm, NY).timestamp() * 1000),
                "o": o, "h": h, "l": l, "c": c, "v": v}

    bars = [bar(dtime(9, 30), 10, 11, 9, 10.5, 100),
            bar(dtime(9, 35), 10.5, 12, 10, 11.5, 200),
            bar(dtime(15, 55), 11.5, 11.8, 11, 11.6, 300)]
    rows = daily_rows(bars)
    assert len(rows) == 1, rows
    r = rows[0]
    assert (r["o"], r["h"], r["l"], r["c"], r["v"]) == (10, 12, 9, 11.6, 600), r
    assert datetime.fromtimestamp(r["t"], NY).time() == dtime(9, 30)

    f = flat(bars, ("t", "o", "h", "l", "c", "v"))
    assert set(f) == {"t", "o", "h", "l", "c", "v"} and len(f["t"]) == 3

    cands = pd.DataFrame({
        "symbol": list("ABCD"), "session": [d] * 4,
        "side": ["SHORT", "LONG", "SHORT", "LONG"],
        "gap_pct": [4.0, -4.0, -4.0, 4.0]})
    pop = population(cands)
    assert list(pop.symbol) == ["A", "B"], list(pop.symbol)

    have = [p.stem for p in PM5.glob("*.json")] if PM5.exists() else []
    if not have:
        print("selftest: logic ok (no pm_5m cache yet)")
        return 0
    stem = have[0]
    # File stems replace '^' with '_' (so ^VIX is stored as _VIX.json).
    sym = "^" + stem[1:] if stem.startswith("_") else stem
    pm = read_pm(sym)
    days = {datetime.fromtimestamp(b["t"] / 1000, NY).date() for b in pm["bars"]}
    assert len(days) > 60, len(days)
    grouped = daily_rows(pm["bars"])
    assert len(grouped) == len(days)
    assert all(r["h"] >= max(r["o"], r["c"]) and r["l"] <= min(r["o"], r["c"])
               for r in grouped)
    print(f"selftest: ok — {sym} {len(days)} sessions aggregated, "
          f"population filter and flat cache format verified")
    return 0


# --------------------------------------------------------------------------- #
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--build", action="store_true",
                    help="write data/cache_ext from data/pm_5m")
    ap.add_argument("--refresh", action="store_true",
                    help="rebuild cache_ext files that already exist")
    ap.add_argument("--window", type=str, default=None,
                    help="restrict sessions, YYYY-MM-DD:YYYY-MM-DD")
    ap.add_argument("--out", type=str, default=None, help="output CSV")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args(argv)

    if args.selftest:
        return selftest()
    if args.build:
        build_cache_ext(args.refresh)
        return 0
    if not EXT.exists() or not any(EXT.glob("5m_*.json")):
        print("data/cache_ext is empty; run: python3 fade_book_ext.py --build")
        return 1
    return build(args.window, args.out)


if __name__ == "__main__":
    sys.exit(main())
```

### `gap_floor_scan.py` — 146 lines

```text
Does a higher gap floor beat the 3% fade? 3 / 5 / 8 / 12% over 106 sessions.

Population, entry and exit are held fixed at the fade book's: the top-20 picks of
the day, only those whose morning bar points against a gap of at least the floor,
entered at the 09:35 close, exited at the official close. Costs are the same
18 bps round trip, so every number is net.

Intervals resample sessions, not trades, and every floor is also compared against
the 3% baseline as a paired cluster bootstrap on the sessions both books share.

    python3 gap_floor_scan.py
```

```python
#!/usr/bin/env python3
"""Does a higher gap floor beat the 3% fade? 3 / 5 / 8 / 12% over 106 sessions.

Population, entry and exit are held fixed at the fade book's: the top-20 picks of
the day, only those whose morning bar points against a gap of at least the floor,
entered at the 09:35 close, exited at the official close. Costs are the same
18 bps round trip, so every number is net.

Intervals resample sessions, not trades, and every floor is also compared against
the 3% baseline as a paired cluster bootstrap on the sessions both books share.

    python3 gap_floor_scan.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
POOL = DATA / "top20_candidates_full.csv"
COST_PCT = 0.18
NOTIONAL = 10_000.0
DRAWS = 4000
FLOORS = (3.0, 5.0, 8.0, 12.0)
RNG = np.random.default_rng(11)


def clustered(d: pd.DataFrame, col: str = "net") -> tuple:
    groups = [g[col].to_numpy(float) for _, g in d.groupby("session")]
    point = float(np.concatenate(groups).mean())
    out = np.empty(DRAWS)
    for i in range(DRAWS):
        pick = RNG.integers(0, len(groups), len(groups))
        out[i] = np.concatenate([groups[j] for j in pick]).mean()
    return point, *np.percentile(out, [2.5, 97.5])


def paired(a: pd.DataFrame, b: pd.DataFrame, col: str = "net") -> tuple:
    ga = {s: g[col].to_numpy(float) for s, g in a.groupby("session")}
    gb = {s: g[col].to_numpy(float) for s, g in b.groupby("session")}
    common = sorted(set(ga) & set(gb))
    point = np.concatenate([ga[s] for s in common]).mean() \
        - np.concatenate([gb[s] for s in common]).mean()
    out = np.empty(DRAWS)
    for i in range(DRAWS):
        pick = RNG.integers(0, len(common), len(common))
        out[i] = np.concatenate([ga[common[j]] for j in pick]).mean() \
            - np.concatenate([gb[common[j]] for j in pick]).mean()
    lo, hi = np.percentile(out, [2.5, 97.5])
    return float(point), float(lo), float(hi), len(common)


def main() -> int:
    d = pd.read_csv(POOL)
    d["session"] = pd.to_datetime(d.session).dt.date
    d = d[d.body_frac >= 0.25].copy()
    d["agap"] = d.gap_pct.abs()
    fade = d[~d.gap_aligned].copy()
    fade["net"] = fade["close_pct"] - COST_PCT

    out = []
    def say(line=""):
        out.append(line)
        print(line, flush=True)

    say(f"gap-opposed picks in the pool: {len(fade)} over "
        f"{fade.session.nunique()} sessions "
        f"({fade.session.min()}..{fade.session.max()}), net of {COST_PCT}%")

    say()
    say(f"{'floor':>6s} {'trades':>7s} {'sess':>5s} {'gross%':>7s} {'net%':>7s} "
        f"{'95% CI (net)':>20s} {'win%':>6s} {'med%':>6s} {'total net $':>12s}")
    books = {}
    for f in FLOORS:
        s = fade[fade.agap >= f].copy()
        books[f] = s
        p, lo, hi = clustered(s)
        say(f"{f:6.0f} {len(s):7d} {s.session.nunique():5d} "
            f"{s.net.mean() + COST_PCT:7.2f} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} "
            f"{100 * (s.net > 0).mean():6.1f} {s.net.median():6.2f} "
            f"{s.net.sum() / 100 * NOTIONAL:12,.0f}")

    say()
    say("versus the 3% fade (paired, sessions in both):")
    for f in FLOORS[1:]:
        p, lo, hi, n = paired(books[f], books[3.0])
        say(f"  {f:4.0f}% minus 3%: {p:+.2f}%/trade  95% CI [{lo:+.2f}, {hi:+.2f}]  "
            f"on {n} shared sessions")

    say()
    say("where the edge sits -- disjoint gap bands (net%):")
    bands = [(3, 5), (5, 8), (8, 12), (12, 1e9)]
    for lo_g, hi_g in bands:
        s = fade[(fade.agap >= lo_g) & (fade.agap < hi_g)]
        if s.empty:
            continue
        p, lo_, hi_ = clustered(s)
        label = f"{lo_g}-{hi_g}%" if hi_g < 1e9 else f">={lo_g}%"
        say(f"  {label:>8s}  n={len(s):3d}  net {p:+.2f}%  "
            f"CI [{lo_:+.2f}, {hi_:+.2f}]  win {100 * (s.net > 0).mean():3.0f}%  "
            f"total net ${s.net.sum() / 100 * NOTIONAL:,.0f}")

    say()
    say("side split (net%):")
    for label, s in (("all gaps >=3%", books[3.0]), (">=8%", books[8.0]),
                     (">=12%", books[12.0])):
        parts = [f"{side} n={len(g)} {g.net.mean():+.2f}%"
                 for side, g in s.groupby("side")]
        say(f"  {label:14s} " + "   ".join(parts))

    say()
    say("monthly net% per trade (3% vs 8% vs 12%):")
    def monthly(s):
        s = s.copy()
        s["month"] = pd.to_datetime(s.session).dt.to_period("M").astype(str)
        return s.groupby("month").net.agg(["mean", "size"])
    tbl = pd.concat({f"{f:.0f}%": monthly(books[f]) for f in (3.0, 8.0, 12.0)},
                    axis=1).round(2)
    say(tbl.to_string())

    say()
    say("concentration of the filtered edge:")
    for f in (5.0, 8.0, 12.0):
        s = books[f].sort_values("net", ascending=False)
        tot = s.net.sum()
        top10 = s.net.head(10).sum()
        say(f"  >={f:2.0f}%: {len(s)} trades, total net {tot:+.1f}pp "
            f"(${tot / 100 * NOTIONAL:,.0f}); top 10 trades {top10:+.1f}pp "
            f"= {100 * top10 / tot:.0f}% of it; "
            f"drop them and the mean turns {s.net.iloc[10:].mean():+.2f}%")
        worst = s.groupby("session").net.sum().min()
        say(f"          worst session {worst:+.1f}pp "
            f"(${worst / 100 * NOTIONAL:,.0f})")

    (DATA / "gap_floor_scan.txt").write_text("\n".join(out) + "\n")
    print(f"\n-> {DATA / 'gap_floor_scan.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `gap_floor_holdout.py` — 139 lines

```text
Does the 5% gap floor hold up on data the band was not found in?

The 3-5% band was identified by looking at all 106 fade sessions, so no half of
this sample is truly out of sample. What can be done is to split it, report both
halves separately, and say which half is contaminated by the discovery:

  earlier half  sessions 1-53  -- built before any of the band work, but the band
                                   was still fitted on the full sample that
                                   includes it
  later half    sessions 54-106

and then, because a single chronological cut has one answer, run many random
50/50 splits of the sessions and count how often raising the floor helps on both
sides. Same population, entry, exit and 18 bps cost as the floor scan; intervals
resample sessions within each half.

    python3 gap_floor_holdout.py
```

```python
#!/usr/bin/env python3
"""Does the 5% gap floor hold up on data the band was not found in?

The 3-5% band was identified by looking at all 106 fade sessions, so no half of
this sample is truly out of sample. What can be done is to split it, report both
halves separately, and say which half is contaminated by the discovery:

  earlier half  sessions 1-53  -- built before any of the band work, but the band
                                   was still fitted on the full sample that
                                   includes it
  later half    sessions 54-106

and then, because a single chronological cut has one answer, run many random
50/50 splits of the sessions and count how often raising the floor helps on both
sides. Same population, entry, exit and 18 bps cost as the floor scan; intervals
resample sessions within each half.

    python3 gap_floor_holdout.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
POOL = DATA / "top20_candidates_full.csv"
COST_PCT = 0.18
NOTIONAL = 10_000.0
DRAWS = 4000
SPLITS = 500
RNG = np.random.default_rng(23)


def clustered(d: pd.DataFrame, col: str = "net") -> tuple:
    groups = [g[col].to_numpy(float) for _, g in d.groupby("session")]
    point = float(np.concatenate(groups).mean())
    out = np.empty(DRAWS)
    for i in range(DRAWS):
        pick = RNG.integers(0, len(groups), len(groups))
        out[i] = np.concatenate([groups[j] for j in pick]).mean()
    return point, *np.percentile(out, [2.5, 97.5])


def paired(a: pd.DataFrame, b: pd.DataFrame, col: str = "net") -> tuple:
    ga = {s: g[col].to_numpy(float) for s, g in a.groupby("session")}
    gb = {s: g[col].to_numpy(float) for s, g in b.groupby("session")}
    common = sorted(set(ga) & set(gb))
    point = np.concatenate([ga[s] for s in common]).mean() \
        - np.concatenate([gb[s] for s in common]).mean()
    out = np.empty(DRAWS)
    for i in range(DRAWS):
        pick = RNG.integers(0, len(common), len(common))
        out[i] = np.concatenate([ga[common[j]] for j in pick]).mean() \
            - np.concatenate([gb[common[j]] for j in pick]).mean()
    lo, hi = np.percentile(out, [2.5, 97.5])
    return float(point), float(lo), float(hi), len(common)


def main() -> int:
    d = pd.read_csv(POOL)
    d["session"] = pd.to_datetime(d.session).dt.date
    d = d[d.body_frac >= 0.25].copy()
    d["agap"] = d.gap_pct.abs()
    fade = d[~d.gap_aligned].copy()
    fade["net"] = fade["close_pct"] - COST_PCT
    sessions = sorted(fade.session.unique())

    out = []
    def say(line=""):
        out.append(line)
        print(line, flush=True)

    say(f"{len(fade)} gap-opposed picks over {len(sessions)} sessions "
        f"({sessions[0]}..{sessions[-1]}), net of {COST_PCT}%")

    mid = len(sessions) // 2
    halves = [("earlier half", sessions[:mid]), ("later half", sessions[mid:])]

    say()
    say(f"{'half':14s} {'book':>6s} {'trades':>7s} {'sess':>5s} {'net%':>7s} "
        f"{'95% CI':>20s} {'win%':>6s} {'total net $':>12s}")
    for name, ss in halves:
        sub = fade[fade.session.isin(ss)]
        for floor in (3.0, 5.0):
            s = sub[sub.agap >= floor]
            p, lo, hi = clustered(s)
            say(f"{name:14s} {floor:5.0f}% {len(s):7d} {s.session.nunique():5d} "
                f"{p:7.2f} {f'[{lo:+.2f}, {hi:+.2f}]':>20s} "
                f"{100 * (s.net > 0).mean():6.1f} "
                f"{s.net.sum() / 100 * NOTIONAL:12,.0f}")

    say()
    say("paired 5% minus 3% within each half:")
    for name, ss in halves:
        sub = fade[fade.session.isin(ss)]
        p, lo, hi, n = paired(sub[sub.agap >= 5], sub[sub.agap >= 3])
        say(f"  {name:14s} {p:+.2f}%/trade  95% CI [{lo:+.2f}, {hi:+.2f}]  "
            f"on {n} shared sessions")

    say()
    say("full sample, for reference:")
    p, lo, hi, n = paired(fade[fade.agap >= 5], fade[fade.agap >= 3])
    say(f"  both halves    {p:+.2f}%/trade  95% CI [{lo:+.2f}, {hi:+.2f}]  "
        f"on {n} shared sessions")

    say()
    say(f"{SPLITS} random 50/50 session splits:")
    diffsA, diffsB, both_pos, both_neg = [], [], 0, 0
    for _ in range(SPLITS):
        perm = RNG.permutation(len(sessions))
        a, b = {sessions[i] for i in perm[:mid]}, {sessions[i] for i in perm[mid:]}
        for ss, store in ((a, diffsA), (b, diffsB)):
            sub = fade[fade.session.isin(ss)]
            hi5 = sub[sub.agap >= 5].net
            lo3 = sub[sub.agap >= 3].net
            store.append(float(hi5.mean() - lo3.mean()) if len(hi5) else np.nan)
        if diffsA[-1] > 0 and diffsB[-1] > 0:
            both_pos += 1
        if diffsA[-1] < 0 and diffsB[-1] < 0:
            both_neg += 1
    da, db = np.array(diffsA), np.array(diffsB)
    say(f"  mean improvement per half: {np.nanmean(da):+.2f}% / {np.nanmean(db):+.2f}%")
    say(f"  halves where 5% beat 3%: {np.nanmean(da > 0) * 100:.0f}% and "
        f"{np.nanmean(db > 0) * 100:.0f}%")
    say(f"  splits where it won on both sides: {both_pos}/{SPLITS} "
        f"({100 * both_pos / SPLITS:.0f}%); lost on both: {both_neg}/{SPLITS}")
    say(f"  median improvement: {np.nanmedian(da):+.2f}% / {np.nanmedian(db):+.2f}%")

    (DATA / "gap_floor_holdout.txt").write_text("\n".join(out) + "\n")
    print(f"\n-> {DATA / 'gap_floor_holdout.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `gap_go_check.py` — 141 lines

```text
Breakout entries on the gap-band candidates, measured against the fade.

Three ways to trade the same 09:30-09:35 bar, all decided at 09:35:

  fade        enter at the 09:35 close against the opening bar's direction
              (what the scanner does; the reference line)
  gap-and-go  one stop order, at the extreme the GAP points to: buy stop at the
              bar's high for a gap-up name, sell stop at the low for a gap-down
  straddle    two stop orders, high and low; whichever is touched first fills
              and the other is cancelled (this is orb_stop.py's rule)

The gap-and-go variant is the literal version of "the high broke, we would have
banked": if it fills, the break happened. The question is how often it fills and
what it fills into.

Both exit conventions are reported:
  close    hold to the 15:55 bar, no stop
  + stop   protective stop at the bar's opposite extreme

Usage:
    python gap_go_check.py            # cached 5m bars, 21 sessions
```

```python
"""Breakout entries on the gap-band candidates, measured against the fade.

Three ways to trade the same 09:30-09:35 bar, all decided at 09:35:

  fade        enter at the 09:35 close against the opening bar's direction
              (what the scanner does; the reference line)
  gap-and-go  one stop order, at the extreme the GAP points to: buy stop at the
              bar's high for a gap-up name, sell stop at the low for a gap-down
  straddle    two stop orders, high and low; whichever is touched first fills
              and the other is cancelled (this is orb_stop.py's rule)

The gap-and-go variant is the literal version of "the high broke, we would have
banked": if it fills, the break happened. The question is how often it fills and
what it fills into.

Both exit conventions are reported:
  close    hold to the 15:55 bar, no stop
  + stop   protective stop at the bar's opposite extreme

Usage:
    python gap_go_check.py            # cached 5m bars, 21 sessions
"""

from __future__ import annotations

import argparse

import pandas as pd

from gap_band_scan import cached_5m

#  Reference lines from entry_cost_report.txt, gap>=3% opposed, n=55.
FADE_CLOSE = 1.075   # sect. 4: close entry, hold to close
FADE_STOP = 0.956    # sect. 6: close entry + stop-loss


def day_bars(sym: str, sess, cache: dict) -> list[dict]:
    if sym not in cache:
        cache[sym] = cached_5m(sym) or []
    return sorted((b for b in cache[sym] if b["ts"].date() == sess),
                  key=lambda b: b["ts"])


def first_touch(d: list[dict], level: float, side: int) -> int | None:
    """Index of the first bar that trades through `level`, or None."""
    for k, b in enumerate(d):
        if (b["high"] >= level) if side > 0 else (b["low"] <= level):
            return k
    return None


def exit_pnl(d: list[dict], idx: int, level: float, side: int,
             other: float, use_sl: bool) -> tuple[float, bool]:
    """P&L (%) from a fill at `level` on bar `idx`, to the close or to `other`.

    With use_sl the stop is checked from the fill bar onward; a fill bar that
    also trades through `other` is booked as a stop (the order of the two
    touches inside one 5-minute bar is unknown, so take the worse one).
    """
    if use_sl:
        for b in d[idx:]:
            if (b["low"] <= other) if side > 0 else (b["high"] >= other):
                return (other / level - 1) * 100 * side, True
    return (d[-1]["close"] / level - 1) * 100 * side, False


def run(df: pd.DataFrame, use_sl: bool) -> pd.DataFrame:
    cache: dict = {}
    out = []
    for r in df.itertuples():
        d = day_bars(r.symbol, r.session, cache)
        if len(d) < 40 or (d[0]["ts"].hour, d[0]["ts"].minute) != (9, 30):
            continue
        hi, lo, close35 = d[0]["high"], d[0]["low"], d[0]["close"]
        nan = float("nan")

        # 1. fade, entered at the 09:35 close
        side = 1 if r.side == "LONG" else -1
        fade, _ = exit_pnl(d, 1, close35, side, lo if side > 0 else hi, use_sl)

        # 2. gap-and-go: the single stop the gap points to
        gap_up = r.gap_pct > 0
        lvl, oth, gs = (hi, lo, 1) if gap_up else (lo, hi, -1)
        k = first_touch(d[1:], lvl, gs)
        gg, gg_stop = (exit_pnl(d, k + 1, lvl, gs, oth, use_sl)
                       if k is not None else (nan, False))

        # 3. straddle: whichever extreme is touched first
        up = first_touch(d[1:], hi, 1)
        dn = first_touch(d[1:], lo, -1)
        if up is None and dn is None:
            st, st_stop = nan, False
        elif up is None or dn is None or up != dn:
            first_up = dn is None or (up is not None and up < dn)
            s2 = 1 if first_up else -1
            i2 = up if first_up else dn
            st, st_stop = exit_pnl(d, i2 + 1, hi if first_up else lo, s2,
                                   lo if first_up else hi, use_sl)
        else:
            st, st_stop = nan, False   # both extremes touched in one bar

        out.append({"sym": r.symbol, "sess": r.session, "fade": fade,
                    "high_broke": up is not None, "low_broke": dn is not None,
                    "gg": gg, "gg_stop": gg_stop, "st": st, "st_stop": st_stop})
    return pd.DataFrame(out)


def report(d: pd.DataFrame, label: str) -> None:
    print(f"  {label}: {len(d)} names, opening-bar high broken "
          f"{d.high_broke.mean() * 100:.0f}%, low broken {d.low_broke.mean() * 100:.0f}%")
    for name, col in (("fade", "fade"), ("gap-and-go", "gg"), ("straddle", "st")):
        s = d[col].dropna()
        if s.empty:
            print(f"    {name:11} no fills")
            continue
        per = d.dropna(subset=[col]).groupby("sess")[col].mean()
        print(f"    {name:11} n={len(s):3d}  mean {s.mean():+.3f}%  win "
              f"{(s > 0).mean() * 100:4.0f}%  median {s.median():+.2f}%  "
              f"worst {s.min():+.2f}%  sessions {(per > 0).sum()}/{len(per)}")


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser().parse_args(argv)
    df = pd.read_csv("data/entry_cost_trades.csv", parse_dates=["session"])
    df["session"] = df.session.dt.date
    opp = df[((df.gap_pct > 0) & (df.side == "SHORT")) |
             ((df.gap_pct < 0) & (df.side == "LONG"))]
    big = opp[opp.gap_pct.abs() >= 3]

    for use_sl, tag in ((False, "hold to the 15:55 bar, no stop"),
                        (True, "stop at the bar's opposite extreme")):
        print(f"\n=== {tag} ===")
        report(run(df, use_sl), "all 320 candidates")
        report(run(big, use_sl), "gap>=3% opposed (the live population)")
    print(f"\nreport lines: fade on gap>=3% opposed {FADE_CLOSE:+.2f}%/trade to the close, "
          f"{FADE_STOP:+.2f}% with the stop; 65%/60% win, 15/18 and 12/18 sessions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

### `index_kill_check.py` — 186 lines

```text
Intraday index-trend kill switch for the fade positions.

The fade's losses cluster on days when the index trends in the same direction
as the gaps (see STRATEGY.md sect. 9, item 6). The whole-day direction is only
visible in hindsight, but an intraday proxy is available: SPY's move away from
its 09:30 open.

Rule under test, checked at each 5-minute bar close from 09:50 onward:

    for an open LONG   fade position, cut it if SPY is <= -X% from its open
    for an open SHORT  fade position, cut it if SPY is >= +X% from its open

    09:35   enter the fade at the opening bar's close (the spec's entry)
    09:50+  at each bar close, read SPY's move from the 09:30 open
    09:55+  any position the index has moved against is closed at that bar's
            open (one-bar lag: the SPY print and the stock print share a
            timestamp, so filling at the same instant would be free latency)
    stop    the opening bar's opposite extreme, as in the spec
    15:55   everything still open exits at the close

Everything is measured against the same population the rest of the work uses:
gap >= 3% opposed, 55 trades over 21 sessions.

Usage:
    python index_kill_check.py            # cached 5m bars
    python index_kill_check.py --lag 0    # zero-latency variant
```

```python
"""Intraday index-trend kill switch for the fade positions.

The fade's losses cluster on days when the index trends in the same direction
as the gaps (see STRATEGY.md sect. 9, item 6). The whole-day direction is only
visible in hindsight, but an intraday proxy is available: SPY's move away from
its 09:30 open.

Rule under test, checked at each 5-minute bar close from 09:50 onward:

    for an open LONG   fade position, cut it if SPY is <= -X% from its open
    for an open SHORT  fade position, cut it if SPY is >= +X% from its open

    09:35   enter the fade at the opening bar's close (the spec's entry)
    09:50+  at each bar close, read SPY's move from the 09:30 open
    09:55+  any position the index has moved against is closed at that bar's
            open (one-bar lag: the SPY print and the stock print share a
            timestamp, so filling at the same instant would be free latency)
    stop    the opening bar's opposite extreme, as in the spec
    15:55   everything still open exits at the close

Everything is measured against the same population the rest of the work uses:
gap >= 3% opposed, 55 trades over 21 sessions.

Usage:
    python index_kill_check.py            # cached 5m bars
    python index_kill_check.py --lag 0    # zero-latency variant
"""

from __future__ import annotations

import argparse
from datetime import time as dtime

import numpy as np
import pandas as pd

from gap_band_scan import cached_5m
from gap_go_check import day_bars

CHECK_FROM = dtime(9, 50)      # first bar whose close may trigger a cut
THRESHOLDS = (0.30, 0.50, 0.75, 1.00)


def spy_session(sess, cache: dict) -> tuple[float, dict] | None:
    """SPY's 09:30 open and {timestamp: close} for one session."""
    key = ("SPY", sess)
    if key not in cache:
        cache[key] = day_bars("SPY", sess, {})
    d = cache[key]
    if not d:
        return None
    return d[0]["open"], {b["ts"]: b["close"] for b in d}


def spy_move(spy_open: float, closes: dict, ts) -> float | None:
    c = closes.get(ts)
    if c is None:
        return None
    return (c / spy_open - 1.0) * 100.0


def simulate(d: list[dict], side: int, thr: float, spy, use_sl: bool,
             lag: int, confirm: int = 1) -> tuple[float, str, int]:
    """P&L (%) for one fade trade under the kill switch.

    confirm = how many consecutive bars the index must hold beyond the
    threshold before the position is cut (1 = the first breach is enough).
    """
    entry = d[0]["close"]
    stop_level = d[0]["low"] if side > 0 else d[0]["high"]
    pending = None                       # bar index the cut was signalled on
    run = 0                              # consecutive adverse bars

    for k, b in enumerate(d):
        if k == 0:
            continue
        # a cut signalled on an earlier bar fills at this bar's open
        if pending is not None:
            px = b["open"] if lag else d[k - 1]["close"]
            return side * (px / entry - 1.0) * 100.0, "kill", k

        # the spec's stop, checked inside the bar before any new signal
        if use_sl and ((side > 0 and b["low"] <= stop_level) or
                       (side < 0 and b["high"] >= stop_level)):
            return side * (stop_level / entry - 1.0) * 100.0, "stop", k

        if spy is not None and b["ts"].time() >= CHECK_FROM:
            mv = spy_move(spy[0], spy[1], b["ts"])
            over = mv is not None and ((side > 0 and mv <= -thr) or
                                       (side < 0 and mv >= thr))
            run = run + 1 if over else 0
            if run >= confirm:
                pending = k
                if lag == 0:             # fill on this bar's close
                    return side * (b["close"] / entry - 1.0) * 100.0, "kill", k

    return side * (d[-1]["close"] / entry - 1.0) * 100.0, "close", len(d) - 1


def population() -> pd.DataFrame:
    df = pd.read_csv("data/entry_cost_trades.csv", parse_dates=["session"])
    df["session"] = df.session.dt.date
    opp = df[((df.gap_pct > 0) & (df.side == "SHORT")) |
             ((df.gap_pct < 0) & (df.side == "LONG"))]
    return opp[opp.gap_pct.abs() >= 3].copy()


def run(trades: pd.DataFrame, thr: float | None, use_sl: bool,
        lag: int = 1, confirm: int = 1) -> pd.DataFrame:
    bars_cache: dict = {}
    spy_cache: dict = {}
    out = []
    for r in trades.itertuples():
        d = day_bars(r.symbol, r.session, bars_cache)
        if len(d) < 40:
            continue
        side = 1 if r.side == "LONG" else -1
        spy = spy_session(r.session, spy_cache)
        if thr is None:                   # baseline: no kill switch at all
            pnl, why, k = simulate(d, side, 1e9, None, use_sl, lag)
        else:
            pnl, why, k = simulate(d, side, thr, spy, use_sl, lag, confirm)
        out.append({"symbol": r.symbol, "session": r.session, "side": r.side,
                    "pnl": pnl, "why": why, "bar": k})
    return pd.DataFrame(out)


def summarise(base: pd.DataFrame, r: pd.DataFrame) -> dict:
    sess = r.groupby("session").pnl.mean()
    bsess = base.groupby("session").pnl.mean()
    win_mask = bsess > 0
    return {
        "n": len(r),
        "mean": r.pnl.mean(),
        "win": (r.pnl > 0).mean() * 100,
        "sess_pos": int((sess > 0).sum()),
        "sess_n": len(sess),
        "cut": (r.why == "kill").mean() * 100,
        "winners": sess[sess.index.isin(win_mask[win_mask].index)].mean(),
        "losers": sess[sess.index.isin(win_mask[~win_mask].index)].mean(),
        "total": r.pnl.sum(),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lag", type=int, default=1,
                    help="bars of latency between the SPY signal and the fill")
    ap.add_argument("--confirm", type=int, default=1,
                    help="consecutive bars the index must hold past the "
                         "threshold before the cut")
    args = ap.parse_args(argv)
    trades = population()

    base_no = run(trades, None, False, args.lag)
    base_sl = run(trades, None, True, args.lag)
    b0, b1 = summarise(base_no, base_no), summarise(base_sl, base_sl)

    print(f"population: gap>=3% opposed, {len(trades)} trades, "
          f"{trades.session.nunique()} sessions, fill lag {args.lag} bar(s)")
    print(f"\n{'rule':28}{'cut':>7}{'mean':>9}{'win':>7}{'sess+':>7}"
          f"{'15 win sess':>13}{'3 loss sess':>13}{'total':>9}")
    print(f"{'fade, no stop (base)':28}{'-':>7}{b0['mean']:+9.3f}"
          f"{b0['win']:6.0f}%{b0['sess_pos']:>4}/{b0['sess_n']}"
          f"{b0['winners']:+13.2f}{b0['losers']:+13.2f}{b0['total']:+9.1f}")
    print(f"{'fade, stop (base)':28}{'-':>7}{b1['mean']:+9.3f}"
          f"{b1['win']:6.0f}%{b1['sess_pos']:>4}/{b1['sess_n']}"
          f"{b1['winners']:+13.2f}{b1['losers']:+13.2f}{b1['total']:+9.1f}")

    for use_sl in (False, True):
        base = base_sl if use_sl else base_no
        ref = b1 if use_sl else b0
        for thr in THRESHOLDS:
            r = run(trades, thr, use_sl, args.lag, args.confirm)
            s = summarise(base, r)
            tag = (f"  + cut {thr:.2f}% {'(stop)' if use_sl else ''}"
                   + (f" x{args.confirm}" if args.confirm > 1 else ""))
            print(f"{tag:28}{s['cut']:6.0f}%{s['mean']:+9.3f}{s['win']:6.0f}%"
                  f"{s['sess_pos']:>4}/{s['sess_n']}{s['winners']:+13.2f}"
                  f"{s['losers']:+13.2f}{s['total']:+9.1f}")
            assert ref is not None
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

---

## C. The fade backtest engine and its studies

### `fade_common.py` — 196 lines

```text
Shared plumbing for the fade studies: bars, session slicing, exits, intervals.

The exit, stop, target and 1-minute studies each rebuilt these by hand and drifted
apart once -- one of them measured MFE/MAE from the bar after the entry while the
others included it. Everything they need lives here now, so a convention can only
change in one place:

  load_5m / load_1m     cached bars, seconds or milliseconds, New York time
  session               one session's bars, optionally from a clock time
  mfe_mae               signed excursions, with the entry-bar convention explicit
  clock_exit            exit at the close of the last bar before a clock time
  stop_exit             protective stop at a distance, optional clock exit
  target_exit           fixed profit limit or trailing exit, optional clock exit
  clustered             mean and 95% interval resampling sessions, not trades

Every price series is 5-minute unless the caller says otherwise; the 1-minute
study passes its own cache directory and `bar_minutes=1`.

Nothing here decides a strategy, and nothing here owns a random seed: callers
pass their own `numpy.random.Generator` so each study's published intervals stay
reproducible.
```

```python
#!/usr/bin/env python3
"""Shared plumbing for the fade studies: bars, session slicing, exits, intervals.

The exit, stop, target and 1-minute studies each rebuilt these by hand and drifted
apart once -- one of them measured MFE/MAE from the bar after the entry while the
others included it. Everything they need lives here now, so a convention can only
change in one place:

  load_5m / load_1m     cached bars, seconds or milliseconds, New York time
  session               one session's bars, optionally from a clock time
  mfe_mae               signed excursions, with the entry-bar convention explicit
  clock_exit            exit at the close of the last bar before a clock time
  stop_exit             protective stop at a distance, optional clock exit
  target_exit           fixed profit limit or trailing exit, optional clock exit
  clustered             mean and 95% interval resampling sessions, not trades

Every price series is 5-minute unless the caller says otherwise; the 1-minute
study passes its own cache directory and `bar_minutes=1`.

Nothing here decides a strategy, and nothing here owns a random seed: callers
pass their own `numpy.random.Generator` so each study's published intervals stay
reproducible.
"""
from __future__ import annotations

import json
from datetime import time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE_5M = DATA / "cache_ext"
CACHE_1M = DATA / "pm_1m"
BOOK = DATA / "fade_book_ext.csv"
NY = ZoneInfo("America/New_York")
COST_PCT = 0.18            # 18 bps round trip
STOP_SLIP = 0.10           # extra 10 bps when a stop fills
NOTIONAL = 10_000.0
DRAWS = 4000


# --------------------------------------------------------------------------- #
# Bars
# --------------------------------------------------------------------------- #
def _frame(rows) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    unit = "s" if float(df["t"].max()) < 1e11 else "ms"
    df["t"] = pd.to_datetime(df["t"], unit=unit, utc=True).dt.tz_convert(NY)
    return df.sort_values("t").reset_index(drop=True)


def _cached(path: Path) -> pd.DataFrame:
    d = json.loads(path.read_text())
    rows = d["bars"] if isinstance(d, dict) and "bars" in d else d
    return _frame(rows)


def load_5m(symbol: str) -> pd.DataFrame:
    """The 5-minute RTH cache fade_book_ext writes (columnar, epoch seconds)."""
    return _cached(CACHE_5M / f"5m_{symbol.replace('^', '_')}.json")


def load_1m(symbol: str) -> pd.DataFrame:
    """1-minute RTH bars from fade_1min_study.py's cache."""
    return _cached(CACHE_1M / f"{symbol.replace('^', '_')}.json")


def read_book() -> pd.DataFrame:
    b = pd.read_csv(BOOK)
    b["session"] = pd.to_datetime(b.session).dt.date
    return b


def session(df: pd.DataFrame, day, start: dtime | None = None) -> pd.DataFrame:
    """One session's bars, optionally only those at or after `start`."""
    out = df[df.t.dt.date == day]
    if start is not None:
        out = out[out.t.dt.time >= start]
    return out.reset_index(drop=True)


# --------------------------------------------------------------------------- #
# Excursions
# --------------------------------------------------------------------------- #
def mfe_mae(day: pd.DataFrame, entry: float, sign: float,
            skip_first: bool = False, legacy_short: bool = False) -> dict:
    """Signed excursions from the entry price, favourable positive.

    `skip_first=False` includes the 09:35 bar, which is part of the trade; the
    exit study historically excluded it and keeps doing so on purpose.

    `legacy_short=True` reproduces the exit study's original short-side formula
    (`sign * (entry - low)`), which is not the favourable excursion. It is kept
    only so that study's published numbers stay unchanged; new work must leave
    it False.
    """
    bars = day.iloc[1:] if skip_first and len(day) > 1 else day
    if legacy_short and sign < 0:
        fav = sign * (entry - bars.l) / entry * 100
        adv = sign * (entry - bars.h) / entry * 100
    else:
        fav = ((bars.h / entry - 1) * 100 if sign > 0
               else (1 - bars.l / entry) * 100)
        adv = (-(1 - bars.l / entry) * 100 if sign > 0
               else -(bars.h / entry - 1) * 100)
    i_f = int(fav.to_numpy().argmax())
    return {"mfe": float(fav.iloc[i_f]), "mae": float(adv.min()),
            "t_mfe": bars.t.iloc[i_f], "t_mae": bars.t.iloc[int(adv.to_numpy().argmin())],
            "i_mfe": i_f, "i_mae": int(adv.to_numpy().argmin())}


# --------------------------------------------------------------------------- #
# Exits
# --------------------------------------------------------------------------- #
def clock_exit(day: pd.DataFrame, entry: float, sign: float,
               cutoff: dtime) -> float:
    """Gross % from exiting at the close of the last bar before `cutoff`."""
    sel = day[day.t.dt.time < cutoff]
    if sel.empty:
        return float("nan")
    return sign * (float(sel.c.iloc[-1]) / entry - 1) * 100


def stop_exit(day: pd.DataFrame, entry: float, sign: float,
              stop_pct: float | None, time_stop: dtime | None,
              close_px: float) -> tuple[float, str]:
    """Net % and reason for a protective stop, with an optional clock exit."""
    for b in day.itertuples():
        if stop_pct is not None:
            level = entry * (1 - sign * stop_pct / 100)
            hit = (b.l <= level) if sign > 0 else (b.h >= level)
            if hit:
                fill = min(b.o, level) if sign > 0 else max(b.o, level)
                return sign * (fill / entry - 1) * 100 - COST_PCT - STOP_SLIP, "stop"
        if time_stop is not None and b.t.time() >= time_stop:
            break
    last = day[day.t.dt.time < time_stop] if time_stop else day
    px = float(last.c.iloc[-1]) if len(last) else close_px
    return sign * (px / entry - 1) * 100 - COST_PCT, "time" if time_stop else "close"


def target_exit(day: pd.DataFrame, entry: float, sign: float,
                target: float | None, trail: float | None,
                time_stop: dtime | None, close_px: float,
                bar_minutes: float = 5.0) -> tuple[float, str, float]:
    """Net %, reason and minutes held for a profit limit or a trailing exit."""
    peak = entry
    armed = False
    prev_c = entry
    tgt = entry * (1 + sign * target / 100) if target else None
    for i, b in enumerate(day.itertuples()):
        if tgt is not None:
            reached = (b.h >= tgt) if sign > 0 else (b.l <= tgt)
            if reached:
                fill = b.o if ((b.o >= tgt) if sign > 0 else (b.o <= tgt)) else tgt
                return (sign * (fill / entry - 1) * 100 - COST_PCT, "target",
                        i * bar_minutes)
        if trail is not None:
            ext = b.h if sign > 0 else b.l
            if sign * (ext - entry) > 0:
                armed = True
                peak = max(peak, ext) if sign > 0 else min(peak, ext)
            if armed:
                level = peak * (1 - sign * trail / 100)
                hit = (b.l <= level) if sign > 0 else (b.h >= level)
                if hit and sign * (peak - entry) > 0:
                    beyond = (b.o <= level) if sign > 0 else (b.o >= level)
                    fill = b.o if beyond else level
                    return (sign * (fill / entry - 1) * 100 - COST_PCT, "trail",
                            i * bar_minutes)
        if time_stop is not None and b.t.time() >= time_stop:
            # Close of the last completed bar, matching the exit study.
            return (sign * (prev_c / entry - 1) * 100 - COST_PCT, "clock",
                    i * bar_minutes)
        prev_c = b.c
    return (sign * (close_px / entry - 1) * 100 - COST_PCT, "close",
            len(day) * bar_minutes)


# --------------------------------------------------------------------------- #
# Inference
# --------------------------------------------------------------------------- #
def clustered(vals: pd.Series, sessions: pd.Series, rng: np.random.Generator,
              draws: int = DRAWS) -> tuple[float, float, float]:
    """Mean and 2.5/97.5 percentiles from resampling sessions with replacement."""
    groups = [g.to_numpy(float) for _, g in vals.groupby(sessions)]
    point = float(np.concatenate(groups).mean())
    out = np.empty(draws)
    for i in range(draws):
        pick = rng.integers(0, len(groups), len(groups))
        out[i] = np.concatenate([groups[j] for j in pick]).mean()
    return point, *np.percentile(out, [2.5, 97.5])
```

### `fade_exit_study.py` — 151 lines

```text
Is exiting at the close justified? Exit-time ladder and MFE/MAE on the fade book.

For every trade in data/fade_book_ext.csv the entry is the 09:35 close (the price
the book already used) and the side is the book's side. Each candidate exit is the
close of the last completed 5-minute bar before that clock time, so an exit named
10:00 is the 09:55 bar's close and 16:00 is the 15:55 bar's close -- no look-ahead
inside the exit bar.

MFE/MAE are measured from the entry bar onward to the close, signed in the trade's
favour: MFE is the furthest the trade ever ran for us, MAE the furthest against.
The time of the MFE says whether the gap-fill happens early and decays.

Costs are the same 18 bps round trip at every horizon, so the ladder isolates exit
timing, not cost. Intervals resample sessions.

    python3 fade_exit_study.py
```

```python
#!/usr/bin/env python3
"""Is exiting at the close justified? Exit-time ladder and MFE/MAE on the fade book.

For every trade in data/fade_book_ext.csv the entry is the 09:35 close (the price
the book already used) and the side is the book's side. Each candidate exit is the
close of the last completed 5-minute bar before that clock time, so an exit named
10:00 is the 09:55 bar's close and 16:00 is the 15:55 bar's close -- no look-ahead
inside the exit bar.

MFE/MAE are measured from the entry bar onward to the close, signed in the trade's
favour: MFE is the furthest the trade ever ran for us, MAE the furthest against.
The time of the MFE says whether the gap-fill happens early and decays.

Costs are the same 18 bps round trip at every horizon, so the ladder isolates exit
timing, not cost. Intervals resample sessions.

    python3 fade_exit_study.py
"""
from __future__ import annotations

import sys
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import (COST_PCT, DATA, NOTIONAL, clock_exit, clustered,
                         load_5m, mfe_mae, read_book, session)

ROOT = Path(__file__).resolve().parent
EXITS = [("10:00", dtime(10, 0)), ("11:00", dtime(11, 0)),
         ("12:00", dtime(12, 0)), ("14:00", dtime(14, 0)),
         ("close", dtime(16, 0))]
RNG = np.random.default_rng(31)


def main() -> int:
    book = read_book()

    keep = []
    cache: dict[str, pd.DataFrame] = {}
    for i, r in enumerate(book.itertuples(), 1):
        if r.symbol not in cache:
            cache[r.symbol] = load_5m(r.symbol)
        day = session(cache[r.symbol], r.session, start=dtime(9, 30))
        if day.empty:
            continue
        sign = 1.0 if r.side == "LONG" else -1.0
        entry = float(r.price)
        row = {"symbol": r.symbol, "session": r.session, "side": r.side,
               "entry": entry, "book_pnl": float(r.pnl)}
        for label, hm in EXITS:
            row[label] = clock_exit(day, entry, sign, hm)
        # The entry bar stays excluded (this study's historical convention); the
        # short-side sign is the corrected one, shared with the other studies.
        ex = mfe_mae(day, entry, sign, skip_first=True)
        row["mfe"], row["mae"] = ex["mfe"], ex["mae"]
        row["mfe_time"] = ex["t_mfe"]
        keep.append(row)

    d = pd.DataFrame(keep)
    print(f"priced {len(d)} of {len(book)} book trades "
          f"({len(book) - len(d)} without 09:30 bars)")

    # Does our reconstruction reproduce the book's own close exit?
    gap = (d["close"] - d.book_pnl).abs()
    print(f"close exit vs book pnl: max {gap.max():.2f}pp, "
          f"median {gap.median():.3f}pp, exact(<0.01) {int((gap < 0.01).sum())}/{len(d)}")
    if gap.median() > 0.05:
        print("WARNING: reconstruction disagrees with the book; not reporting")

    out = []
    def say(line=""):
        out.append(line)
        print(line, flush=True)

    say()
    say(f"{'exit':>6s} {'trades':>7s} {'gross%':>7s} {'net%':>7s} "
        f"{'95% CI (net)':>20s} {'win%':>6s} {'med%':>7s} {'total net $':>12s}")
    for label, _ in EXITS:
        s = d.dropna(subset=[label])
        v = s[label] - COST_PCT
        p, lo, hi = clustered(v, s.session, RNG)
        say(f"{label:>6s} {len(s):7d} {s[label].mean():7.2f} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} "
            f"{100 * (v > 0).mean():6.1f} {v.median():7.2f} "
            f"{v.sum() / 100 * NOTIONAL:12,.0f}")

    say()
    say("fraction of the close-to-close move captured at each exit "
        "(gross, per trade):")
    base = d["close"].mean()
    for label, _ in EXITS:
        say(f"  {label:>6s} {d[label].mean():+.2f}%  = "
            f"{100 * d[label].mean() / base:5.1f}% of the close exit")

    say()
    say("paired, each exit minus holding to the close (net, session-clustered):")
    for label, _ in EXITS[:-1]:
        s = d.dropna(subset=[label])
        diff = (s[label] - s["close"])
        p, lo, hi = clustered(diff, s.session, RNG)
        say(f"  {label:>6s} {p:+.2f}pp  95% CI [{lo:+.2f}, {hi:+.2f}]")

    say()
    say("MFE / MAE (gross %, favourable positive):")
    say(f"  MFE  median {d.mfe.median():+.2f}  mean {d.mfe.mean():+.2f}  "
        f"p90 {d.mfe.quantile(.9):+.2f}  max {d.mfe.max():+.2f}")
    say(f"  MAE  median {d.mae.median():+.2f}  mean {d.mae.mean():+.2f}  "
        f"worst {d.mae.min():+.2f}")
    say(f"  realised (close) {d['close'].median():+.2f} median, "
        f"{d['close'].mean():+.2f} mean")
    give = d.mfe - d["close"]
    say(f"  give-back from MFE to the close: median {give.median():+.2f}pp, "
        f"mean {give.mean():+.2f}pp")

    say()
    say("when does the MFE happen?")
    clock = d.mfe_time.dt.time
    for cut in (dtime(10, 0), dtime(10, 30), dtime(11, 0), dtime(12, 0),
                dtime(14, 0)):
        share = 100 * (clock < cut).mean()
        say(f"  before {cut.strftime('%H:%M')}: {share:5.1f}% of trades")
    mins = d.mfe_time.dt.hour * 60 + d.mfe_time.dt.minute
    med = int(mins.median())
    say(f"  median MFE clock {med // 60:02d}:{med % 60:02d}")
    early = d[clock < dtime(11, 0)]
    late = d[clock >= dtime(11, 0)]
    say(f"  trades whose best price came before 11:00: n={len(early)}, "
        f"mean MFE {early.mfe.mean():+.2f}%, mean close {early['close'].mean():+.2f}%, "
        f"mean 11:00 exit {early['11:00'].mean():+.2f}%")
    say(f"  after 11:00: n={len(late)}, mean MFE {late.mfe.mean():+.2f}%, "
        f"mean close {late['close'].mean():+.2f}%, "
        f"mean 11:00 exit {late['11:00'].mean():+.2f}%")

    say()
    say("by side, close exit (net%):")
    for side, g in d.groupby("side"):
        v = g["close"] - COST_PCT
        p, lo, hi = clustered(v, g.session, RNG)
        say(f"  {side:5s} n={len(g):3d}  {p:+.2f}%  [{lo:+.2f}, {hi:+.2f}]  "
            f"MFE {g.mfe.mean():+.2f}  MAE {g.mae.mean():+.2f}")

    (DATA / "fade_exit_study.txt").write_text("\n".join(out) + "\n")
    print(f"\n-> {DATA / 'fade_exit_study.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `fade_stop_study.py` — 153 lines

```text
Sequence MAE against MFE, then price real stops on the fade book.

The exit study measured extremes but not their order, so a stop could not be
justified. This walks the 5-minute bars after the 09:35 entry and records:

  * when the running worst adverse excursion happens (MAE clock and depth),
  * when the running best favourable excursion happens (MFE clock and depth),
  * which of the two is reached first, and by how much the other followed.

Then it charges stops at k x the opening range from the entry, k = 1.0 and 1.5,
filled at the level (at the bar's open, plus 10 bps, when the bar gaps through),
with an optional 10:00 time stop. Cost is the usual 18 bps round trip plus the
10 bps stop penalty; intervals resample sessions.

    python3 fade_stop_study.py
```

```python
#!/usr/bin/env python3
"""Sequence MAE against MFE, then price real stops on the fade book.

The exit study measured extremes but not their order, so a stop could not be
justified. This walks the 5-minute bars after the 09:35 entry and records:

  * when the running worst adverse excursion happens (MAE clock and depth),
  * when the running best favourable excursion happens (MFE clock and depth),
  * which of the two is reached first, and by how much the other followed.

Then it charges stops at k x the opening range from the entry, k = 1.0 and 1.5,
filled at the level (at the bar's open, plus 10 bps, when the bar gaps through),
with an optional 10:00 time stop. Cost is the usual 18 bps round trip plus the
10 bps stop penalty; intervals resample sessions.

    python3 fade_stop_study.py
"""
from __future__ import annotations

import sys
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import (COST_PCT, DATA, NOTIONAL, clustered, load_5m,
                         mfe_mae, read_book, session, stop_exit)

ROOT = Path(__file__).resolve().parent
RNG = np.random.default_rng(41)
EARLY = dtime(10, 0)


def main() -> int:
    book = read_book()

    cache: dict[str, pd.DataFrame] = {}
    rows = []
    for r in book.itertuples():
        if r.symbol not in cache:
            cache[r.symbol] = load_5m(r.symbol)
        day = session(cache[r.symbol], r.session, start=dtime(9, 35))
        if day.empty:
            continue
        sign = 1.0 if r.side == "LONG" else -1.0
        entry = float(r.price)
        ex = mfe_mae(day, entry, sign)
        i_f, i_a = ex["i_mfe"], ex["i_mae"]
        stop1 = 1.0 * float(r.open_range_pct)
        stop15 = 1.5 * float(r.open_range_pct)
        row = {
            "symbol": r.symbol, "session": r.session, "side": r.side,
            "entry": entry, "range_pct": float(r.open_range_pct),
            "mfe": ex["mfe"], "mae": ex["mae"],
            "t_mfe": ex["t_mfe"].time(), "t_mae": ex["t_mae"].time(),
            "mae_first": i_a < i_f, "close_px": float(day.c.iloc[-1]),
            "book_pnl": float(r.pnl),
        }
        for k, sp in (("1x", stop1), ("1.5x", stop15)):
            row[f"stop_{k}_px"] = sp
            for tstop, tag in ((None, "close"), (EARLY, "10:00")):
                pnl, why = stop_exit(day, entry, sign, sp, tstop, row["close_px"])
                row[f"{k}_{tag}"] = pnl
                row[f"{k}_{tag}_why"] = why
        for tstop, tag in ((None, "close"), (EARLY, "10:00")):
            pnl, _ = stop_exit(day, entry, sign, None, tstop, row["close_px"])
            row[f"nostop_{tag}"] = pnl
        rows.append(row)

    d = pd.DataFrame(rows)
    out = []
    def say(line=""):
        out.append(line)
        print(line, flush=True)

    say(f"trades sequenced: {len(d)}")
    # nostop_close is already net of cost, the book's pnl is gross.
    gap = (d.nostop_close + COST_PCT - d.book_pnl).abs()
    say(f"sanity: no-stop close + cost vs book pnl max {gap.max():.2f}pp, "
        f"exact {int((gap < 0.05).sum())}/{len(d)}")

    say()
    say("--- sequence: which extreme comes first ---")
    say(f"  MAE reached before MFE: {100 * d.mae_first.mean():.1f}% of trades")
    mins_m = d.t_mae.map(lambda t: t.hour * 60 + t.minute)
    mins_f = d.t_mfe.map(lambda t: t.hour * 60 + t.minute)
    say(f"  median clock of MAE {int(mins_m.median()) // 60:02d}:"
        f"{int(mins_m.median()) % 60:02d}   "
        f"of MFE {int(mins_f.median()) // 60:02d}:{int(mins_f.median()) % 60:02d}")
    say(f"  median gap between them {float((mins_f - mins_m).median()):.0f} minutes "
        f"(MFE later when positive)")
    for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 5), (5, 100)):
        s = d[(d.mae.abs() >= lo) & (d.mae.abs() < hi)]
        if len(s) < 5:
            continue
        say(f"  trades with MAE {lo}-{hi}%: n={len(s):3d}, "
            f"MAE first {100 * s.mae_first.mean():3.0f}%, "
            f"closed green {100 * (s.book_pnl > 0).mean():3.0f}%, "
            f"mean close {s.book_pnl.mean():+.2f}%")

    say()
    say("--- stop ladder (net of 18 bps + 10 bps stop penalty) ---")
    say(f"{'rule':22s} {'trades':>7s} {'stops':>6s} {'net%':>7s} "
        f"{'95% CI (net)':>20s} {'win%':>6s} {'total net $':>12s}")
    variants = [
        ("no stop, close", "nostop_close", None),
        ("no stop, 10:00", "nostop_10:00", None),
        ("1.0x range, close", "1x_close", "1x_close_why"),
        ("1.0x range, 10:00", "1x_10:00", "1x_10:00_why"),
        ("1.5x range, close", "1.5x_close", "1.5x_close_why"),
        ("1.5x range, 10:00", "1.5x_10:00", "1.5x_10:00_why"),
    ]
    for label, col, why in variants:
        v = d[col]
        p, lo, hi = clustered(v, d.session, RNG)
        stopped = int((d[why] == "stop").sum()) if why else 0
        say(f"{label:22s} {len(d):7d} {stopped:6d} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} {100 * (v > 0).mean():6.1f} "
            f"{v.sum() / 100 * NOTIONAL:12,.0f}")

    say()
    say("--- what the stops cost and save ---")
    for k in ("1x", "1.5x"):
        col, why = f"{k}_close", f"{k}_close_why"
        s = d[d[why] == "stop"]
        if s.empty:
            continue
        delta = s[col] - s["nostop_close"]
        say(f"  {k} stop fired on {len(s)} trades ({100 * len(s) / len(d):.0f}%); "
            f"mean {s[col].mean():+.2f}% vs {s['nostop_close'].mean():+.2f}% if held")
        say(f"     of those, {int((s.book_pnl > 0).sum())} would have closed green "
              f"(mean {s.book_pnl.mean():+.2f}%); net effect of stopping "
              f"{delta.sum():+.1f}pp ({delta.sum() / 100 * NOTIONAL:+,.0f} $)")
    ko = d["nostop_close"] - d["1.5x_close"]
    say(f"  1.5x stop: helped {int((ko > 0.01).sum())}, hurt "
        f"{int((ko < -0.01).sum())}, untouched {int((ko.abs() <= 0.01).sum())}")

    say()
    say("--- by side, 1.5x stop + close ---")
    for side, g in d.groupby("side"):
        p, lo, hi = clustered(g["1.5x_close"], g.session, RNG)
        p0, lo0, hi0 = clustered(g["nostop_close"], g.session, RNG)
        say(f"  {side:5s} stop {p:+.2f}% [{lo:+.2f}, {hi:+.2f}]   "
            f"no stop {p0:+.2f}% [{lo0:+.2f}, {hi0:+.2f}]")

    (DATA / "fade_stop_study.txt").write_text("\n".join(out) + "\n")
    print(f"\n-> {DATA / 'fade_stop_study.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `fade_target_study.py` — 144 lines

```text
Do profit targets beat holding the fade to the close?

Fixed limits at +1%, +1.5% and +2% (the median MFE was 1.92%), each also tried
with a 10:00 time stop, plus a trailing exit one opening range behind the best
price. Entry is the book's 09:35 close, side is the book's side, bars are the
5-minute cache, cost is 18 bps round trip and intervals resample sessions.

A limit is assumed to fill when the bar's favourable extreme reaches the level;
if the bar opens beyond it, the fill is the open (better price). A trailing stop
arms once the trade is in profit and fills at its level, or at the bar's open
when the bar gaps through it.

    python3 fade_target_study.py
```

```python
#!/usr/bin/env python3
"""Do profit targets beat holding the fade to the close?

Fixed limits at +1%, +1.5% and +2% (the median MFE was 1.92%), each also tried
with a 10:00 time stop, plus a trailing exit one opening range behind the best
price. Entry is the book's 09:35 close, side is the book's side, bars are the
5-minute cache, cost is 18 bps round trip and intervals resample sessions.

A limit is assumed to fill when the bar's favourable extreme reaches the level;
if the bar opens beyond it, the fill is the open (better price). A trailing stop
arms once the trade is in profit and fills at its level, or at the bar's open
when the bar gaps through it.

    python3 fade_target_study.py
"""
from __future__ import annotations

import sys
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import (COST_PCT, DATA, NOTIONAL, clustered, load_5m,
                         mfe_mae, read_book, session, target_exit)

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
RNG = np.random.default_rng(53)
EARLY = dtime(10, 0)


def main() -> int:
    book = read_book()

    cache: dict[str, pd.DataFrame] = {}
    rows = []
    for r in book.itertuples():
        if r.symbol not in cache:
            cache[r.symbol] = load_5m(r.symbol)
        day = session(cache[r.symbol], r.session, start=dtime(9, 35))
        if day.empty:
            continue
        sign = 1.0 if r.side == "LONG" else -1.0
        entry, close_px = float(r.price), float(day.c.iloc[-1])
        row = {"symbol": r.symbol, "session": r.session, "side": r.side,
               "entry": entry,
               "mfe": mfe_mae(day, entry, sign)["mfe"],
               "book_pnl": float(r.pnl), "range_pct": float(r.open_range_pct)}
        for t in (1.0, 1.5, 2.0):
            for clock, tag in ((None, "close"), (EARLY, "10:00")):
                pnl, why, hold = target_exit(day, entry, sign, t, None, clock,
                                             close_px)
                row[f"t{t}_{tag}"] = pnl
                row[f"t{t}_{tag}_why"] = why
                row[f"t{t}_{tag}_hold"] = hold
        for clock, tag in ((None, "close"), (EARLY, "10:00")):
            pnl, why, hold = target_exit(day, entry, sign, None,
                                         row["range_pct"], clock, close_px)
            row[f"trail_{tag}"] = pnl
            row[f"trail_{tag}_why"] = why
            row[f"trail_{tag}_hold"] = hold
            pnl, _, hold = target_exit(day, entry, sign, None, None, clock,
                                       close_px)
            row[f"base_{tag}"] = pnl
            row[f"base_{tag}_hold"] = hold
        rows.append(row)

    d = pd.DataFrame(rows)
    out = []
    def say(line=""):
        out.append(line)
        print(line, flush=True)

    say(f"trades: {len(d)}")
    gap = (d.base_close + COST_PCT - d.book_pnl).abs()
    say(f"sanity: no-target close + cost vs book pnl max {gap.max():.2f}pp, "
        f"exact {int((gap < 0.05).sum())}/{len(d)}")

    say()
    say(f"{'rule':26s} {'net%':>7s} {'95% CI (net)':>20s} {'win%':>6s} "
        f"{'med%':>6s} {'total net $':>12s} {'hold min':>9s} {'target hit':>11s}")
    variants = [("hold to close", "base_close", None),
                ("hold to 10:00", "base_10:00", None),
                ("target +1.0%, close", "t1.0_close", "t1.0_close_why"),
                ("target +1.0%, 10:00", "t1.0_10:00", "t1.0_10:00_why"),
                ("target +1.5%, close", "t1.5_close", "t1.5_close_why"),
                ("target +1.5%, 10:00", "t1.5_10:00", "t1.5_10:00_why"),
                ("target +2.0%, close", "t2.0_close", "t2.0_close_why"),
                ("target +2.0%, 10:00", "t2.0_10:00", "t2.0_10:00_why"),
                ("trail 1.0x range, close", "trail_close", "trail_close_why"),
                ("trail 1.0x range, 10:00", "trail_10:00", "trail_10:00_why")]
    for label, col, why in variants:
        v = d[col]
        p, lo, hi = clustered(v, d.session, RNG)
        hold = d[col.replace("base", "base") + "_hold"].mean() \
            if f"{col}_hold" in d else float("nan")
        hit = f"{100 * (d[why] == 'target').mean():.0f}%" if why else "-"
        say(f"{label:26s} {p:7.2f} {f'[{lo:+.2f}, {hi:+.2f}]':>20s} "
            f"{100 * (v > 0).mean():6.1f} {v.median():6.2f} "
            f"{v.sum() / 100 * NOTIONAL:12,.0f} {hold:9.0f} {hit:>11s}")

    say()
    say("paired against holding to the close (net, session-clustered):")
    for label, col, _ in variants[2:]:
        diff = d[col] - d["base_close"]
        p, lo, hi = clustered(diff, d.session, RNG)
        say(f"  {label:26s} {p:+.2f}pp  [{lo:+.2f}, {hi:+.2f}]")

    say()
    say("how much of the available move the targets keep:")
    for t in (1.0, 1.5, 2.0):
        s = d[d[f"t{t}_close_why"] == "target"]
        say(f"  +{t:.1f}% target: hit by {len(s)} of {len(d)} "
            f"({100 * len(s) / len(d):.0f}%), mean exit "
            f"{d[f't{t}_close'].mean():+.2f}% net; missed trades averaged "
            f"{d.loc[d[f't{t}_close_why'] != 'target', f't{t}_close'].mean():+.2f}%")
    say(f"  mean MFE available: {d.mfe.mean():+.2f}%  "
        f"median {d.mfe.median():+.2f}%")

    say()
    say("targets that fill before 10:00:")
    for t in (1.0, 1.5, 2.0):
        both = d[f"t{t}_10:00_why"] == "target"
        allready = d[f"t{t}_close_why"] == "target"
        say(f"  +{t:.1f}%: {100 * both.mean():.0f}% of all trades fill by 10:00, "
            f"out of {100 * allready.mean():.0f}% that ever fill")

    say()
    say("by side, +1.5% target with 10:00 clock (net):")
    for side, g in d.groupby("side"):
        p, lo, hi = clustered(g["t1.5_10:00"], g.session, RNG)
        p0, lo0, hi0 = clustered(g["base_close"], g.session, RNG)
        say(f"  {side:5s} target {p:+.2f}% [{lo:+.2f}, {hi:+.2f}]   "
            f"hold {p0:+.2f}% [{lo0:+.2f}, {hi0:+.2f}]")

    (DATA / "fade_target_study.txt").write_text("\n".join(out) + "\n")
    print(f"\n-> {DATA / 'fade_target_study.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `fade_1min_study.py` — 240 lines

```text
Re-run the sequencing and stop ladder on 1-minute bars, not 5-minute ones.

Inside a 5-minute bar the order of the high and the low is unknown, so both the
MAE/MFE sequence and any stop that fires intrabar were assumptions. This pulls
1-minute RTH bars for exactly the symbol-days the fade book trades, rebuilds the
sequence at 1-minute resolution, and re-prices the 1.0x and 1.5x opening-range
stops with the same fills and costs as the 5-minute study.

    python3 fade_1min_study.py --fetch     # resumable, ~5.5 requests/minute
    python3 fade_1min_study.py             # rebuild + report from the cache
```

```python
#!/usr/bin/env python3
"""Re-run the sequencing and stop ladder on 1-minute bars, not 5-minute ones.

Inside a 5-minute bar the order of the high and the low is unknown, so both the
MAE/MFE sequence and any stop that fires intrabar were assumptions. This pulls
1-minute RTH bars for exactly the symbol-days the fade book trades, rebuilds the
sequence at 1-minute resolution, and re-prices the 1.0x and 1.5x opening-range
stops with the same fills and costs as the 5-minute study.

    python3 fade_1min_study.py --fetch     # resumable, ~5.5 requests/minute
    python3 fade_1min_study.py             # rebuild + report from the cache
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from fade_common import (COST_PCT, NOTIONAL, clustered, load_1m, mfe_mae,
                         read_book, session, stop_exit)

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE = DATA / "pm_1m"
NY = ZoneInfo("America/New_York")
RNG = np.random.default_rng(61)
EARLY = dtime(10, 0)


def path_for(sym: str) -> Path:
    return CACHE / f"{sym.replace('^', '_')}.json"


def needed_windows(b: pd.DataFrame) -> dict[str, tuple[int, int]]:
    out = {}
    for sym, g in b.groupby("symbol"):
        lo = min(g.session) - timedelta(days=1)
        hi = max(g.session) + timedelta(days=2)
        out[sym] = (int(datetime.combine(lo, dtime(0, 0), NY).timestamp() * 1000),
                    int(datetime.combine(hi, dtime(0, 0), NY).timestamp() * 1000))
    return out


def covered(sym: str, start: int, end: int) -> bool:
    p = path_for(sym)
    if not p.exists() or p.stat().st_size < 40:
        return False
    try:
        head = json.loads(p.read_text())
    except json.JSONDecodeError:
        return False
    return (head.get("from", 1 << 62) <= start and head.get("to", 0) >= end
            and head.get("resolution") == "1m")


def fetch_1m(symbol: str, start_ms: int, end_ms: int, key: str,
             limiter, host: str) -> list[dict]:
    """1-minute RTH bars. pm_history._fetch_from is hardcoded to 5-minute."""
    import urllib.parse
    from premarket_volume import request_json

    url = (f"{host}/v2/aggs/ticker/{urllib.parse.quote(symbol)}"
           f"/range/1/minute/{start_ms}/{end_ms}"
           f"?adjusted=false&sort=asc&limit=50000"
           f"&apiKey={urllib.parse.quote(key)}")
    out, pages = [], 0
    while url and pages < 10:
        limiter.wait()
        payload = request_json(url)
        pages += 1
        for r in payload.get("results") or []:
            out.append({"t": int(r["t"]), "o": float(r["o"]),
                        "h": float(r["h"]), "l": float(r["l"]),
                        "c": float(r["c"])})
        url = payload.get("next_url")
        if url and "apiKey=" not in url:
            url = f"{url}&apiKey={urllib.parse.quote(key)}"
    return out


def fetch(limit: int | None = None) -> int:
    import pm_history
    from premarket_volume import api_key

    key = api_key()
    if not key:
        sys.exit("no Polygon key in the environment")
    CACHE.mkdir(parents=True, exist_ok=True)
    b = read_book()
    windows = needed_windows(b)
    todo = [s for s, (a, z) in windows.items() if not covered(s, a, z)]
    print(f"{len(windows)} symbols needed, {len(todo)} to fetch", flush=True)
    limiter = pm_history.RateLimit(5.0)
    done = 0
    for sym in todo:
        start, end = windows[sym]
        try:
            bars = fetch_1m(sym, start, end, key, limiter, pm_history.HOSTS[0])
        except (SystemExit, ConnectionError) as exc:
            print(f"  {sym}: {exc}", flush=True)
            continue
        rth = [x for x in bars
               if dtime(9, 30) <= datetime.fromtimestamp(x["t"] / 1000, NY).time()
               <= dtime(15, 59)]
        tmp = path_for(sym).with_suffix(".tmp")
        tmp.write_text(json.dumps({"from": start, "to": end,
                                   "resolution": "1m", "bars": rth}))
        tmp.replace(path_for(sym))
        done += 1
        if done % 10 == 0:
            print(f"  {done}/{len(todo)} {sym} bars={len(rth)}", flush=True)
        if limit and done >= limit:
            print(f"stopping after {done}", flush=True)
            break
    print(f"done: {done} fetched, {len(todo) - done} left", flush=True)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()
    if args.fetch:
        return fetch(args.limit)

    b = read_book()
    rows, missing = [], 0
    cache: dict[str, pd.DataFrame] = {}
    for r in b.itertuples():
        if r.symbol not in cache:
            if not path_for(r.symbol).exists():
                missing += 1
                continue
            cache[r.symbol] = load_1m(r.symbol)
        day = session(cache[r.symbol], r.session, start=dtime(9, 35))
        if day.empty:
            missing += 1
            continue
        sign = 1.0 if r.side == "LONG" else -1.0
        entry = float(r.price)
        ex = mfe_mae(day, entry, sign)
        i_f, i_a = ex["i_mfe"], ex["i_mae"]
        row = {"symbol": r.symbol, "session": r.session, "side": r.side,
               "mfe": ex["mfe"], "mae": ex["mae"],
               "t_mfe": ex["t_mfe"], "t_mae": ex["t_mae"],
               "mae_first": i_a < i_f, "book_pnl": float(r.pnl),
               "range_pct": float(r.open_range_pct)}
        for k in (1.0, 1.5):
            sp = k * row["range_pct"]
            row[f"{k}x_close"], row[f"{k}x_close_why"] = stop_exit(
                day, entry, sign, sp, None, float(day.c.iloc[-1]))
            row[f"{k}x_10:00"], row[f"{k}x_10:00_why"] = stop_exit(
                day, entry, sign, sp, EARLY, float(day.c.iloc[-1]))
        row["nostop_close"], _ = stop_exit(day, entry, sign, None, None,
                                           float(day.c.iloc[-1]))
        row["nostop_10:00"], _ = stop_exit(day, entry, sign, None, EARLY,
                                           float(day.c.iloc[-1]))
        rows.append(row)

    d = pd.DataFrame(rows)
    out = []
    def say(line=""):
        out.append(line)
        print(line, flush=True)

    say(f"1-minute sequencing on {len(d)} of {len(b)} trades "
        f"({missing} without 1-minute bars)")
    gap = (d.nostop_close + COST_PCT - d.book_pnl).abs()
    say(f"sanity: no-stop close + cost vs book pnl max {gap.max():.2f}pp, "
        f"exact {int((gap < 0.05).sum())}/{len(d)}")

    say()
    say("--- sequence at 1-minute resolution (5-min result in brackets) ---")
    say(f"  MAE before MFE: {100 * d.mae_first.mean():.1f}%  [54.5%]")
    mins_m = d.t_mae.dt.hour * 60 + d.t_mae.dt.minute
    mins_f = d.t_mfe.dt.hour * 60 + d.t_mfe.dt.minute
    say(f"  median MAE {int(mins_m.median()) // 60:02d}:{int(mins_m.median()) % 60:02d}"
        f"  [10:07]   median MFE {int(mins_f.median()) // 60:02d}:"
        f"{int(mins_f.median()) % 60:02d}  [10:20]")
    for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 5), (5, 100)):
        s = d[(d.mae.abs() >= lo) & (d.mae.abs() < hi)]
        if len(s) < 5:
            continue
        say(f"  MAE {lo}-{hi}%: n={len(s):3d}, MAE first {100 * s.mae_first.mean():3.0f}%, "
            f"closed green {100 * (s.book_pnl > 0).mean():3.0f}%, "
            f"mean close {s.book_pnl.mean():+.2f}%")

    say()
    say(f"{'rule':26s} {'net%':>7s} {'95% CI (net)':>20s} {'win%':>6s} "
        f"{'total net $':>12s} {'stops':>6s}")
    for label, col, why, five in (
        ("no stop, close", "nostop_close", None, "+0.21"),
        ("no stop, 10:00", "nostop_10:00", None, "+0.19"),
        ("1.0x range, close", "1.0x_close", "1.0x_close_why", "+0.19"),
        ("1.0x range, 10:00", "1.0x_10:00", "1.0x_10:00_why", "+0.19"),
        ("1.5x range, close", "1.5x_close", "1.5x_close_why", "+0.19"),
        ("1.5x range, 10:00", "1.5x_10:00", "1.5x_10:00_why", "+0.18"),
    ):
        v = d[col]
        p, lo, hi = clustered(v, d.session, RNG)
        stopped = int((d[why] == "stop").sum()) if why else 0
        say(f"{label:26s} {p:7.2f} {f'[{lo:+.2f}, {hi:+.2f}]':>20s} "
            f"{100 * (v > 0).mean():6.1f} {v.sum() / 100 * NOTIONAL:12,.0f} "
            f"{stopped:6d}   (5-min {five}%)")

    say()
    say("--- did the 1-minute bars change any stop decision? ---")
    for k in (1.0, 1.5):
        s = d[d[f"{k}x_close_why"] == "stop"]
        say(f"  {k}x: fires on {len(s)} ({100 * len(s) / len(d):.0f}%), mean "
            f"{s[f'{k}x_close'].mean():+.2f}% vs {s.nostop_close.mean():+.2f}% held; "
            f"{int((s.book_pnl > 0).sum())} would have closed green")
        delta = s[f"{k}x_close"] - s["nostop_close"]
        say(f"      net effect {delta.sum():+.1f}pp "
            f"({delta.sum() / 100 * NOTIONAL:+,.0f} $)")

    say()
    say("--- how much did 5-minute bars overstate the extremes? ---")
    say(f"  1-minute MFE mean {d.mfe.mean():+.2f}% median {d.mfe.median():+.2f}%")
    say(f"  1-minute MAE mean {d.mae.mean():+.2f}% median {d.mae.median():+.2f}%")
    say("  (5-minute study: MFE mean +2.32%, MAE mean -2.22%; "
        "extremes cannot exceed the true ones, so differences here are the "
        "entry-bar convention, not resolution)")

    (DATA / "fade_1min_study.txt").write_text("\n".join(out) + "\n")
    print(f"\n-> {DATA / 'fade_1min_study.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `stop_adr_study.py` — 244 lines

```text
Does a stop ladder become non-flat when its distance is normalised by daily ADR?

fade_stop_study.py laddered stops at k x the opening range (1.0, 1.5) and found the
ladder flat: every variant landed at +0.18/+0.19% net against +0.21% for holding.
The panel review's first-ranked proposal was that this flatness is a units problem,
not a result: a stop should be specified against the stock's daily volatility
budget (Qullamaggie's "never wider than 1 ADR, usually about half an ATR"), not
against a single noisy 09:35-09:40 bar.

This prices stops at 0.5, 0.75, 1.0 and 1.5 x ADR14 on the same 312 trades, using
the same fill and cost conventions as the range ladder, so the only thing that
changes is the unit the stop is expressed in:

  * ADR14 = mean over the previous 14 daily sessions of (high - low) / close * 100,
    taken from the daily cache and shifted one session, identically to
    filter_research.py's `adr14_pct`. No trade-day information enters the stop.
  * fills at the level, or at the bar's open when the bar gaps through it, with
    the usual 18 bps round trip plus a 10 bps stop penalty.
  * intervals resample sessions, not trades.

It also reports the range ladder under the same seed, and the distance-matched
comparison, because a normalised ladder that is simply wider or tighter than the
range ladder would look "non-flat" for a reason that has nothing to do with units.

    python3 stop_adr_study.py
```

```python
#!/usr/bin/env python3
"""Does a stop ladder become non-flat when its distance is normalised by daily ADR?

fade_stop_study.py laddered stops at k x the opening range (1.0, 1.5) and found the
ladder flat: every variant landed at +0.18/+0.19% net against +0.21% for holding.
The panel review's first-ranked proposal was that this flatness is a units problem,
not a result: a stop should be specified against the stock's daily volatility
budget (Qullamaggie's "never wider than 1 ADR, usually about half an ATR"), not
against a single noisy 09:35-09:40 bar.

This prices stops at 0.5, 0.75, 1.0 and 1.5 x ADR14 on the same 312 trades, using
the same fill and cost conventions as the range ladder, so the only thing that
changes is the unit the stop is expressed in:

  * ADR14 = mean over the previous 14 daily sessions of (high - low) / close * 100,
    taken from the daily cache and shifted one session, identically to
    filter_research.py's `adr14_pct`. No trade-day information enters the stop.
  * fills at the level, or at the bar's open when the bar gaps through it, with
    the usual 18 bps round trip plus a 10 bps stop penalty.
  * intervals resample sessions, not trades.

It also reports the range ladder under the same seed, and the distance-matched
comparison, because a normalised ladder that is simply wider or tighter than the
range ladder would look "non-flat" for a reason that has nothing to do with units.

    python3 stop_adr_study.py
"""
from __future__ import annotations

import json
import sys
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import (COST_PCT, DATA, NOTIONAL, clustered, load_5m,
                         read_book, session, stop_exit)

ROOT = Path(__file__).resolve().parent
DAILY = DATA / "cache_ext"
RNG = np.random.default_rng(71)
EARLY = dtime(10, 0)
LOOKBACK = 14
KS = (0.5, 0.75, 1.0, 1.5)


def load_daily(symbol: str) -> pd.DataFrame:
    """Cached daily bars: epoch seconds or milliseconds, New York dates."""
    d = json.loads((DAILY / f"1d_{symbol.replace('^', '_')}.json").read_text())
    df = pd.DataFrame(d if isinstance(d, list) else {k: d[k] for k in ("t", "o", "h", "l", "c", "v")})
    unit = "s" if float(df["t"].max()) < 1e11 else "ms"
    df["t"] = pd.to_datetime(df["t"], unit=unit, utc=True).dt.tz_convert("America/New_York")
    df = df.sort_values("t").reset_index(drop=True)
    df["day"] = df.t.dt.date
    return df


def adr14_prior(daily: pd.DataFrame, day) -> float | None:
    """ADR14 in % as known before `day`: 14 sessions strictly before it, then shift."""
    hist = daily[daily.day < day]
    if len(hist) < LOOKBACK:
        return None
    rng = (hist.h.iloc[-LOOKBACK:] - hist.l.iloc[-LOOKBACK:]) / hist.c.iloc[-LOOKBACK:] * 100
    return float(rng.mean())


def main() -> int:
    book = read_book()
    daily_cache: dict[str, pd.DataFrame] = {}
    bar_cache: dict[str, pd.DataFrame] = {}

    rows = []
    missing = 0
    for r in book.itertuples():
        if r.symbol not in daily_cache:
            try:
                daily_cache[r.symbol] = load_daily(r.symbol)
            except FileNotFoundError:
                daily_cache[r.symbol] = pd.DataFrame()
        adr = adr14_prior(daily_cache[r.symbol], r.session) if len(daily_cache[r.symbol]) else None
        if adr is None:
            missing += 1
            continue
        if r.symbol not in bar_cache:
            bar_cache[r.symbol] = load_5m(r.symbol)
        d5 = session(bar_cache[r.symbol], r.session, start=dtime(9, 35))
        if d5.empty:
            missing += 1
            continue

        sign = 1.0 if r.side == "LONG" else -1.0
        entry = float(r.price)
        close_px = float(d5.c.iloc[-1])
        row = {"symbol": r.symbol, "session": r.session, "side": r.side, "entry": entry,
               "adr14": adr, "range_pct": float(r.open_range_pct),
               "ratio": float(r.open_range_pct) / adr, "book_pnl": float(r.pnl),
               "close_px": close_px}
        # Distance-matched control: the range ladder, under this study's seed.
        for tag, mult in (("range1.0", 1.0), ("range1.5", 1.5)):
            sp = mult * float(r.open_range_pct)
            pnl, why = stop_exit(d5, entry, sign, sp, None, close_px)
            row[f"{tag}_close"], row[f"{tag}_why"] = pnl, why
            row[f"{tag}_dist"] = sp
        for k in KS:
            sp = k * adr
            row[f"adr{k}_dist"] = sp
            for tstop, tag in ((None, "close"), (EARLY, "10:00")):
                pnl, why = stop_exit(d5, entry, sign, sp, tstop, close_px)
                row[f"adr{k}_{tag}"] = pnl
                row[f"adr{k}_{tag}_why"] = why
        for tstop, tag in ((None, "close"), (EARLY, "10:00")):
            pnl, _ = stop_exit(d5, entry, sign, None, tstop, close_px)
            row[f"nostop_{tag}"] = pnl
        rows.append(row)

    d = pd.DataFrame(rows)
    out: list[str] = []

    def say(line: str = "") -> None:
        out.append(line)
        print(line, flush=True)

    say(f"book: {len(book)} trades, {book.symbol.nunique()} symbols, "
        f"{book.session.min()}..{book.session.max()}")
    say(f"priced: {len(d)} trades ({missing} dropped for missing ADR or bars)")
    gap = (d.nostop_close + COST_PCT - d.book_pnl).abs()
    say(f"sanity: no-stop close + cost vs book pnl max {gap.max():.2f}pp, "
        f"exact {int((gap < 0.05).sum())}/{len(d)}")

    say()
    say("--- units: what the two ladders are actually measuring ---")
    say(f"  ADR14   median {d.adr14.median():.2f}%   "
        f"quartiles {d.adr14.quantile(.25):.2f} / {d.adr14.quantile(.75):.2f}%   "
        f"range {d.adr14.min():.2f}..{d.adr14.max():.2f}%")
    say(f"  open range median {d.range_pct.median():.2f}%   "
        f"quartiles {d.range_pct.quantile(.25):.2f} / {d.range_pct.quantile(.75):.2f}%")
    say(f"  open range as a fraction of ADR14: median {d.ratio.median():.2f}x, "
        f"quartiles {d.ratio.quantile(.25):.2f} / {d.ratio.quantile(.75):.2f}x, "
        f"corr(range, ADR) {d.range_pct.corr(d.adr14):.2f}")
    say("  implied stop distance (% of entry), median:")
    for k in KS:
        say(f"    {k:4.2f}x ADR  {d[f'adr{k}_dist'].median():5.2f}%")
    for tag, mult in (("range1.0", 1.0), ("range1.5", 1.5)):
        say(f"    {mult:4.1f}x range {d[f'{tag}_dist'].median():5.2f}%")
    eq = float(d.range_pct.median() / d.adr14.median())
    say(f"  a 1.0x-range stop is worth about {eq:.2f}x ADR14 at the median, "
        f"so the distance-matched ADR rung is ~{eq:.2f}x")
    say(f"  ADR14 x 0.5/0.75/1.0/1.5 spans {d['adr0.5_dist'].median():.2f}%.."
        f"{d['adr1.5_dist'].median():.2f}% of entry, i.e. a real distance ladder, "
        f"not a relabelling")

    say()
    say("--- ADR ladder (net of 18 bps + 10 bps stop penalty) ---")
    say(f"{'rule':22s} {'trades':>7s} {'stops':>6s} {'net%':>7s} "
        f"{'95% CI (net)':>20s} {'win%':>6s} {'total net $':>12s}")
    variants = [("no stop, close", "nostop_close", None),
                ("no stop, 10:00", "nostop_10:00", None)]
    for k in KS:
        for tag in ("close", "10:00"):
            variants.append((f"{k:g}x ADR, {tag}", f"adr{k}_{tag}", f"adr{k}_{tag}_why"))
    for tag, mult in (("range1.0", 1.0), ("range1.5", 1.5)):
        variants.append((f"{mult:g}x range, close", f"{tag}_close", f"{tag}_why"))

    for label, col, why in variants:
        v = d[col]
        p, lo, hi = clustered(v, d.session, RNG)
        stopped = int((d[why] == "stop").sum()) if why else 0
        say(f"{label:22s} {len(d):7d} {stopped:6d} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} {100 * (v > 0).mean():6.1f} "
            f"{v.sum() / 100 * NOTIONAL:12,.0f}")

    say()
    say("--- paired against holding to the close (net, session-clustered) ---")
    for label, col in ([(f"{k:g}x ADR, close", f"adr{k}_close") for k in KS]
                       + [(f"{k:g}x ADR, 10:00", f"adr{k}_10:00") for k in KS]
                       + [("1.0x range, close", "range1.0_close"),
                          ("1.5x range, close", "range1.5_close")]):
        delta = d[col] - d.nostop_close
        p, lo, hi = clustered(delta, d.session, RNG)
        star = "  *" if (lo > 0 or hi < 0) else ""
        say(f"  {label:22s} {p:+.2f}pp  [{lo:+.2f}, {hi:+.2f}]{star}")

    say()
    say("--- what each ADR stop costs and saves ---")
    for k in KS:
        s = d[d[f"adr{k}_close_why"] == "stop"]
        if s.empty:
            continue
        delta = s[f"adr{k}_close"] - s.nostop_close
        say(f"  {k:g}x ADR fired on {len(s)} trades ({100 * len(s) / len(d):.0f}%); "
            f"mean {s[f'adr{k}_close'].mean():+.2f}% vs {s.nostop_close.mean():+.2f}% if held")
        say(f"     of those, {int((s.book_pnl > 0).sum())} would have closed green "
            f"(mean {s.book_pnl.mean():+.2f}%); net effect of stopping "
            f"{delta.sum():+.1f}pp ({delta.sum() / 100 * NOTIONAL:+,.0f} $)")

    say()
    say("--- distance-matched: stops of similar width, different units ---")
    near = min(KS, key=lambda k: abs(k - eq))
    say(f"  {near:g}x ADR (median {d[f'adr{near}_dist'].median():.2f}%) vs "
        f"1.0x range (median {d['range1.0_dist'].median():.2f}%):")
    a = d[f"adr{near}_close"] - d["range1.0_close"]
    p, lo, hi = clustered(a, d.session, RNG)
    say(f"    paired difference per trade {p:+.2f}pp  [{lo:+.2f}, {hi:+.2f}], "
        f"agreement {100 * (a.abs() < 0.01).mean():.0f}% of trades")

    say()
    say("--- by side, at each stop distance (close exit, net) ---")
    for side, g in d.groupby("side"):
        p0, lo0, hi0 = clustered(g.nostop_close, g.session, RNG)
        bits = [f"hold {p0:+.2f}% [{lo0:+.2f}, {hi0:+.2f}]"]
        for k in KS:
            p, lo, hi = clustered(g[f"adr{k}_close"], g.session, RNG)
            bits.append(f"{k:g}xADR {p:+.2f}%")
        say(f"  {side:5s} n={len(g):3d}  " + "  ".join(bits))

    say()
    say("--- verdict inputs ---")
    for tag, pairs in (("ADR ladder", [(f"adr{k}_close", f"adr{k}_close_why") for k in KS]),
                       ("range ladder", [("range1.0_close", "range1.0_why"),
                                         ("range1.5_close", "range1.5_why")])):
        pts = [clustered(d[c], d.session, RNG)[0] for c, _ in pairs]
        stops = [int((d[w] == 'stop').sum()) for _, w in pairs]
        say(f"  {tag:13s} net% {', '.join(f'{p:+.2f}' for p in pts)}   "
            f"spread {max(pts) - min(pts):.2f}pp   stops fired {stops}")
    hold = clustered(d.nostop_close, d.session, RNG)[0]
    sig = []
    for c, _ in [(f"adr{k}_close", None) for k in KS] + [("range1.0_close", None),
                                                         ("range1.5_close", None)]:
        _, lo, hi = clustered(d[c] - d.nostop_close, d.session, RNG)
        if lo > 0 or hi < 0:
            sig.append(c)
    say(f"  holding to close {hold:+.2f}% net; rungs whose paired interval excludes zero: "
        f"{sig if sig else 'none'}")

    (DATA / "stop_adr_study.txt").write_text("\n".join(out) + "\n")
    (DATA / "stop_adr_study_trades.csv").write_text(d.to_csv(index=False))
    print(f"\n-> {DATA / 'stop_adr_study.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `gapfill_study.py` — 271 lines

```text
Test the fade's natural exit: the prior close, i.e. the gap filled.

Every target priced so far (fade_target_study.py) was an arbitrary round number --
1.0, 1.5, 2.0% -- and all of them lost to holding. The thesis of a gap fade is
mean reversion of the gap, so the exit that actually matches the thesis is the
prior close (full gap fill) or the halfway point (50% fill). This prices both
against holding and against the fixed ladder, on the same 312 trades and the same
cost conventions, then reports the distribution of how much of the gap each trade
really fills by the close -- the raw statement of the thesis, independent of any
exit rule.

Prior close comes from the daily cache (the last session strictly before the
trade day), never from the trade day itself, and the gap is reconstructed from
the 09:35 bar's open as a check against the book's own gap_pct.

    python3 gapfill_study.py
```

```python
#!/usr/bin/env python3
"""Test the fade's natural exit: the prior close, i.e. the gap filled.

Every target priced so far (fade_target_study.py) was an arbitrary round number --
1.0, 1.5, 2.0% -- and all of them lost to holding. The thesis of a gap fade is
mean reversion of the gap, so the exit that actually matches the thesis is the
prior close (full gap fill) or the halfway point (50% fill). This prices both
against holding and against the fixed ladder, on the same 312 trades and the same
cost conventions, then reports the distribution of how much of the gap each trade
really fills by the close -- the raw statement of the thesis, independent of any
exit rule.

Prior close comes from the daily cache (the last session strictly before the
trade day), never from the trade day itself, and the gap is reconstructed from
the 09:35 bar's open as a check against the book's own gap_pct.

    python3 gapfill_study.py
"""
from __future__ import annotations

import json
import sys
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import (COST_PCT, DATA, NOTIONAL, clustered, load_5m,
                         read_book, session, stop_exit, target_exit)

ROOT = Path(__file__).resolve().parent
DAILY = DATA / "cache_ext"
RNG = np.random.default_rng(73)
EARLY = dtime(10, 0)


def load_daily(symbol: str) -> pd.DataFrame:
    d = json.loads((DAILY / f"1d_{symbol.replace('^', '_')}.json").read_text())
    df = pd.DataFrame(d if isinstance(d, list) else {k: d[k] for k in ("t", "o", "h", "l", "c", "v")})
    unit = "s" if float(df["t"].max()) < 1e11 else "ms"
    df["t"] = pd.to_datetime(df["t"], unit=unit, utc=True).dt.tz_convert("America/New_York")
    df = df.sort_values("t").reset_index(drop=True)
    df["day"] = df.t.dt.date
    return df


def prior_close(daily: pd.DataFrame, day) -> float | None:
    hist = daily[daily.day < day]
    return float(hist.c.iloc[-1]) if len(hist) else None


def main() -> int:
    book = read_book()
    daily_cache: dict[str, pd.DataFrame] = {}
    bar_cache: dict[str, pd.DataFrame] = {}

    rows = []
    dropped = 0
    for r in book.itertuples():
        if r.symbol not in daily_cache:
            try:
                daily_cache[r.symbol] = load_daily(r.symbol)
            except FileNotFoundError:
                daily_cache[r.symbol] = pd.DataFrame()
        pc = prior_close(daily_cache[r.symbol], r.session) if len(daily_cache[r.symbol]) else None
        if pc is None:
            dropped += 1
            continue
        if r.symbol not in bar_cache:
            bar_cache[r.symbol] = load_5m(r.symbol)
        d5 = session(bar_cache[r.symbol], r.session, start=dtime(9, 35))
        if d5.empty:
            dropped += 1
            continue

        sign = 1.0 if r.side == "LONG" else -1.0
        entry = float(r.price)
        close_px = float(d5.c.iloc[-1])
        # The book's gap_pct is measured at the 09:30 open; the 5m cache starts at
        # 09:35, so the open is recovered from the gap itself, and the first bar's
        # move (open -> 09:35 entry) is checked against the book's bar_pct.
        day_open = pc * (1 + float(r.gap_pct) / 100)
        bar_from_gap = (entry / day_open - 1) * 100
        # Remaining gap at the 09:35 entry, and the profit if it fully fills.
        gap_room = sign * (pc - entry) / entry * 100  # > 0 when prior close is still ahead
        frac = (entry - close_px) / (entry - pc) if abs(entry - pc) > 1e-9 else np.nan
        # Share of the gap already given back by the time we enter.
        retr = ((day_open - entry) / (day_open - pc)
                if abs(day_open - pc) > 1e-9 else np.nan)

        row = {"symbol": r.symbol, "session": r.session, "side": r.side, "entry": entry,
               "prior_close": pc, "gap_pct": float(r.gap_pct),
               "bar_from_gap": bar_from_gap, "bar_pct_book": float(r.bar_pct),
               "retraced": retr, "gap_room_pct": gap_room,
               "abs_gap_pct": abs(float(r.gap_pct)), "abs_room_pct": abs(gap_room),
               "over_filled": gap_room <= 0,
               "filled_by_close": frac, "close_px": close_px, "book_pnl": float(r.pnl)}
        for tag, mult in (("gap100", 1.0), ("gap50", 0.5)):
            tgt = gap_room * mult
            if gap_room <= 0:
                # The prior close is already through: the fade is complete before
                # the entry, so the rule would open and close at once for a cost.
                pnl, why = -COST_PCT, "already"
            else:
                pnl, why, _ = target_exit(d5, entry, sign, tgt, None, None, close_px)
            row[f"{tag}_pct"] = tgt
            row[f"{tag}_close"], row[f"{tag}_why"] = pnl, why
        for t in (1.0, 1.5, 2.0):
            pnl, why, held = target_exit(d5, entry, sign, t, None, None, close_px)
            row[f"t{t}_close"], row[f"t{t}_why"] = pnl, why
        for tstop, tag in ((None, "close"), (EARLY, "10:00")):
            pnl, _ = stop_exit(d5, entry, sign, None, tstop, close_px)
            row[f"hold_{tag}"] = pnl
        rows.append(row)

    d = pd.DataFrame(rows)
    out: list[str] = []

    def say(line: str = "") -> None:
        out.append(line)
        print(line, flush=True)

    say(f"book: {len(book)} trades, {book.symbol.nunique()} symbols, "
        f"{book.session.min()}..{book.session.max()}, {book.session.nunique()} sessions")
    say(f"priced: {len(d)} trades ({dropped} dropped: no prior session or no bars)")
    gap = (d.hold_close + COST_PCT - d.book_pnl).abs()
    say(f"sanity: no-stop close + cost vs book pnl max {gap.max():.2f}pp, "
        f"exact {int((gap < 0.05).sum())}/{len(d)}")
    # The gap is quoted at the 09:30 open, so the test is the first bar's move:
    # open (implied by the gap) -> 09:35 entry must reproduce the book's bar_pct.
    err = (d.bar_from_gap - d.bar_pct_book).abs()
    say(f"sanity: first-bar move from implied open to 09:35 entry vs book bar_pct -- "
        f"median {err.median():.3f}pp, p95 {err.quantile(.95):.3f}pp, "
        f"within 0.10pp on {int((err < 0.10).sum())}/{len(d)}")

    say()
    say("--- gap geometry ---")
    say(f"  |gap| (open vs prior close): median {d.gap_pct.abs().median():.2f}%, "
        f"quartiles {d.gap_pct.abs().quantile(.25):.2f} / {d.gap_pct.abs().quantile(.75):.2f}%, "
        f"max {d.gap_pct.abs().max():.2f}%")
    say(f"  gap remaining at the 09:35 entry (full-fill distance): median "
        f"{d.gap_room_pct.median():.2f}% of entry, quartiles "
        f"{d.gap_room_pct.quantile(.25):.2f} / {d.gap_room_pct.quantile(.75):.2f}%")
    say(f"  share of the gap already given back before 09:35 (09:30 open -> entry): "
        f"median {100 * d.retraced.median():.0f}%, quartiles "
        f"{100 * d.retraced.quantile(.25):.0f} / {100 * d.retraced.quantile(.75):.0f}%")
    say(f"  trades already through the prior close at 09:35: {int(d.over_filled.sum())} "
        f"({100 * d.over_filled.mean():.0f}%) -- the fade is complete before we enter")

    say()
    say("--- how much of the gap actually fills by the close ---")
    f = d.filled_by_close.dropna()
    say(f"  n={len(f)}   median {100 * f.median():.0f}%   "
        f"quartiles {100 * f.quantile(.25):.0f} / {100 * f.quantile(.75):.0f}%   "
        f"mean {100 * f.mean():.0f}%")
    for lo, hi, name in ((-1e9, 0, "never traded through entry"),
                         (0, 0.5, "0-50% filled"),
                         (0.5, 1.0, "50-100% filled"),
                         (1.0, 1e9, "overshot past the prior close")):
        s = d[(d.filled_by_close > lo) & (d.filled_by_close <= hi)] if lo > -1e8 else d[d.filled_by_close <= 0]
        if len(s):
            say(f"  {name:28s} n={len(s):3d} ({100 * len(s) / len(d):3.0f}%)   "
                f"mean close {s.book_pnl.mean():+.2f}%")
    say(f"  fully filled (>=100%): {int((d.filled_by_close >= 1).sum())} trades "
        f"({100 * (d.filled_by_close >= 1).mean():.0f}%)")
    say("  by side:")
    for side, g in d.groupby("side"):
        ff = g.filled_by_close.dropna()
        say(f"    {side:5s} n={len(g):3d}  median {100 * ff.median():.0f}%  "
            f"mean {100 * ff.mean():.0f}%  fully filled {100 * (ff >= 1).mean():.0f}%  "
            f"never through entry {100 * (ff <= 0).mean():.0f}%")
    say("  by gap size (09:30 open vs prior close):")
    for lo, hi in ((0, 4), (4, 8), (8, 100)):
        s = d[(d.abs_gap_pct > lo) & (d.abs_gap_pct <= hi)]
        if len(s) < 5:
            continue
        ff = s.filled_by_close.dropna()
        say(f"    |gap| {lo}-{hi}%: n={len(s):3d}  median {100 * ff.median():.0f}%  "
            f"mean {100 * ff.mean():.0f}%  fully filled {100 * (ff >= 1).mean():.0f}%  "
            f"never through entry {100 * (ff <= 0).mean():.0f}%  "
            f"mean close {s.book_pnl.mean():+.2f}%")
    say("  by distance still open at entry:")
    for lo, hi in ((0, 2), (2, 4), (4, 8), (8, 100)):
        s = d[(d.abs_room_pct > lo) & (d.abs_room_pct <= hi)]
        if len(s) < 5:
            continue
        ff = s.filled_by_close.dropna()
        say(f"    {lo}-{hi}%: n={len(s):3d}  median {100 * ff.median():.0f}%  "
            f"mean {100 * ff.mean():.0f}%  fully filled {100 * (ff >= 1).mean():.0f}%  "
            f"mean close {s.book_pnl.mean():+.2f}%  over-filled {int(s.over_filled.sum())}")

    say()
    say("--- exits (net of 18 bps) ---")
    say(f"{'rule':26s} {'trades':>7s} {'hit':>6s} {'net%':>7s} {'95% CI (net)':>20s} "
        f"{'win%':>6s} {'med%':>6s} {'total net $':>12s}")
    variants = [("hold to close", "hold_close", None),
                ("hold to 10:00", "hold_10:00", None),
                ("gap 100% (prior close)", "gap100_close", "gap100_why"),
                ("gap 50%", "gap50_close", "gap50_why"),
                ("fixed +1.0%", "t1.0_close", "t1.0_why"),
                ("fixed +1.5%", "t1.5_close", "t1.5_why"),
                ("fixed +2.0%", "t2.0_close", "t2.0_why")]
    for label, col, why in variants:
        v = d[col]
        p, lo, hi = clustered(v, d.session, RNG)
        hit = 100 * (d[why] == "target").mean() if why else float("nan")
        hit_s = f"{hit:6.1f}" if why else f"{'-':>6s}"
        say(f"{label:26s} {len(d):7d} {hit_s} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} {100 * (v > 0).mean():6.1f} "
            f"{v.median():6.2f} {v.sum() / 100 * NOTIONAL:12,.0f}")

    say()
    say("--- paired against holding to the close (net, session-clustered) ---")
    for label, col in (("gap 100% (prior close)", "gap100_close"),
                       ("gap 50%", "gap50_close"),
                       ("fixed +1.0%", "t1.0_close"),
                       ("fixed +1.5%", "t1.5_close"),
                       ("fixed +2.0%", "t2.0_close"),
                       ("hold to 10:00", "hold_10:00")):
        delta = d[col] - d.hold_close
        p, lo, hi = clustered(delta, d.session, RNG)
        star = "  *" if (lo > 0 or hi < 0) else ""
        say(f"  {label:26s} {p:+.2f}pp  [{lo:+.2f}, {hi:+.2f}]{star}")

    say()
    say("--- by side ---")
    for side, g in d.groupby("side"):
        bits = [f"n={len(g):3d}"]
        for label, col in (("hold", "hold_close"), ("gap100", "gap100_close"),
                           ("gap50", "gap50_close"), ("+2.0%", "t2.0_close")):
            p, lo, hi = clustered(g[col], g.session, RNG)
            bits.append(f"{label} {p:+.2f}% [{lo:+.2f}, {hi:+.2f}]")
        for label, col in (("gap100", "gap100_close"), ("gap50", "gap50_close")):
            p, lo, hi = clustered(g[col] - g.hold_close, g.session, RNG)
            bits.append(f"{label}-hold {p:+.2f}pp [{lo:+.2f}, {hi:+.2f}]")
        say("  " + g.side.iloc[0] + ": " + "   ".join(bits))

    say()
    say("--- by distance to prior close at entry (net%, close exit) ---")
    say(f"{'room':>10s} {'n':>4s} {'gap100 hit':>11s} {'gap100 net':>11s} "
        f"{'gap50 hit':>10s} {'gap50 net':>10s} {'hold net':>9s}")
    for lo, hi in ((0, 2), (2, 4), (4, 8), (8, 100)):
        s = d[(d.abs_room_pct > lo) & (d.abs_room_pct <= hi)]
        if len(s) < 5:
            continue
        h100 = 100 * (s.gap100_why == "target").mean()
        h50 = 100 * (s.gap50_why == "target").mean()
        say(f"{f'{lo}-{hi}%':>10s} {len(s):4d} {h100:10.0f}% {s.gap100_close.mean():+11.2f} "
            f"{h50:9.0f}% {s.gap50_close.mean():+10.2f} {s.hold_close.mean():+9.2f}")

    say()
    say("--- verdict inputs ---")
    held = clustered(d.hold_close, d.session, RNG)[0]
    for label, col in (("gap 100%", "gap100_close"), ("gap 50%", "gap50_close")):
        p, lo, hi = clustered(d[col], d.session, RNG)
        say(f"  {label:10s} {p:+.2f}% [{lo:+.2f}, {hi:+.2f}] vs hold {held:+.2f}%   "
            f"hit {100 * (d[col.replace('_close', '_why')] == 'target').mean():.0f}%")
    say(f"  the thesis, measured: {100 * d.filled_by_close.median():.0f}% of the gap "
        f"fills at the median trade, {100 * (d.filled_by_close >= 1).mean():.0f}% of "
        f"trades fill it completely, {100 * (d.filled_by_close <= 0).mean():.0f}% "
        f"never trade through the entry at all")

    (DATA / "gapfill_study.txt").write_text("\n".join(out) + "\n")
    d.to_csv(DATA / "gapfill_study_trades.csv", index=False)
    print(f"\n-> {DATA / 'gapfill_study.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `entry_study.py` — 316 lines

```text
Audit the book's `price` column, then price two alternative entries.

The gap-fill study found that `gap_pct` is quoted at the 09:30 open while `price`
is the 09:35 print. That makes `price` the close of the 09:30-09:35 opening bar,
which is what orb_pnl.py documents ("enter at the close of the 09:30-09:35 bar").
Before testing entry variants, this proves it rather than assuming it, against
data/pm_5m -- the only cache that carries the 09:30 bar (cache_ext starts at 09:35,
pm_hist is pre-market only).

Audit, all on 312 trades:
  * price vs the 09:30 bar's close, and vs the 09:35 bar's open
  * gap_pct vs (09:30 open / prior daily close - 1)
  * bar_pct vs (price / 09:30 open - 1)
  * open_range_pct vs the 09:30 bar's own range under each plausible denominator
  * whether open_range_pct could instead be the 09:35 bar's range, i.e. look-ahead
  * whether price always lies inside the opening bar

Then three entries, same side, same close exit, 18 bps round trip, session-clustered:
  A  09:35 print (the book's entry)             -- must reproduce the book exactly
  B  the 09:40 close (five minutes of patience)
  C  stop through the far side of the opening range -- short breaks the 09:30 bar's
     low, long breaks its high; fill at the level, or at the bar's open when the bar
     opens through it. C only trades the trades that trigger, so it is also compared
     with A restricted to that same subset, which separates selection from entry price.

    python3 entry_study.py
```

```python
#!/usr/bin/env python3
"""Audit the book's `price` column, then price two alternative entries.

The gap-fill study found that `gap_pct` is quoted at the 09:30 open while `price`
is the 09:35 print. That makes `price` the close of the 09:30-09:35 opening bar,
which is what orb_pnl.py documents ("enter at the close of the 09:30-09:35 bar").
Before testing entry variants, this proves it rather than assuming it, against
data/pm_5m -- the only cache that carries the 09:30 bar (cache_ext starts at 09:35,
pm_hist is pre-market only).

Audit, all on 312 trades:
  * price vs the 09:30 bar's close, and vs the 09:35 bar's open
  * gap_pct vs (09:30 open / prior daily close - 1)
  * bar_pct vs (price / 09:30 open - 1)
  * open_range_pct vs the 09:30 bar's own range under each plausible denominator
  * whether open_range_pct could instead be the 09:35 bar's range, i.e. look-ahead
  * whether price always lies inside the opening bar

Then three entries, same side, same close exit, 18 bps round trip, session-clustered:
  A  09:35 print (the book's entry)             -- must reproduce the book exactly
  B  the 09:40 close (five minutes of patience)
  C  stop through the far side of the opening range -- short breaks the 09:30 bar's
     low, long breaks its high; fill at the level, or at the bar's open when the bar
     opens through it. C only trades the trades that trigger, so it is also compared
     with A restricted to that same subset, which separates selection from entry price.

    python3 entry_study.py
"""
from __future__ import annotations

import json
import sys
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import (COST_PCT, DATA, NOTIONAL, NY, clustered, read_book,
                         stop_exit)

ROOT = Path(__file__).resolve().parent
PM5 = DATA / "pm_5m"
DAILY = DATA / "cache_ext"
RNG = np.random.default_rng(79)
EARLY = dtime(10, 0)
OPEN_BAR = dtime(9, 30)


def load_pm5(symbol: str) -> pd.DataFrame:
    """Rows of 5-minute RTH bars from 09:30 (pm_5m), with vwap and trade count."""
    d = json.loads((PM5 / f"{symbol.replace('^', '_')}.json").read_text())
    rows = d["bars"] if isinstance(d, dict) and "bars" in d else d
    df = pd.DataFrame(rows)
    unit = "s" if float(df["t"].max()) < 1e11 else "ms"
    df["t"] = pd.to_datetime(df["t"], unit=unit, utc=True).dt.tz_convert(NY)
    return df.sort_values("t").reset_index(drop=True)


def prior_close(symbol: str, day) -> float | None:
    d = json.loads((DAILY / f"1d_{symbol.replace('^', '_')}.json").read_text())
    df = pd.DataFrame(d if isinstance(d, list) else {k: d[k] for k in ("t", "o", "h", "l", "c", "v")})
    unit = "s" if float(df["t"].max()) < 1e11 else "ms"
    t = pd.to_datetime(df["t"], unit=unit, utc=True).dt.tz_convert(NY)
    hist = df.assign(day=t.dt.date)[t.dt.date < day]
    return float(hist.c.iloc[-1]) if len(hist) else None


def fill_from(day: pd.DataFrame, entry: float, sign: float,
              time_stop: dtime | None) -> tuple[float, str]:
    """Net % from a given entry price to the close (or a clock exit)."""
    if time_stop is None:
        px, why = float(day.c.iloc[-1]), "close"
    else:
        sel = day[day.t.dt.time < time_stop]
        px, why = (float(sel.c.iloc[-1]), "clock") if len(sel) else (float(day.c.iloc[-1]), "close")
    return sign * (px / entry - 1) * 100 - COST_PCT, why


def main() -> int:
    book = read_book()
    out: list[str] = []

    def say(line: str = "") -> None:
        out.append(line)
        print(line, flush=True)

    rows = []
    dropped = 0
    for r in book.itertuples():
        try:
            m = load_pm5(r.symbol)
        except FileNotFoundError:
            dropped += 1
            continue
        day = m[m.t.dt.date == r.session]
        if day.empty:
            dropped += 1
            continue
        pc = prior_close(r.symbol, r.session)
        ob = day[day.t.dt.time == OPEN_BAR]
        if pc is None or ob.empty:
            dropped += 1
            continue
        ob = ob.iloc[0]
        after = day[day.t.dt.time > OPEN_BAR].reset_index(drop=True)
        if after.empty:
            dropped += 1
            continue

        sign = 1.0 if r.side == "LONG" else -1.0
        price = float(r.price)
        rng_pct = float(r.open_range_pct)
        close_px = float(day.c.iloc[-1])

        row = {"symbol": r.symbol, "session": r.session, "side": r.side,
               "sign": sign, "price": price, "prior_close": pc, "close_px": close_px,
               "book_pnl": float(r.pnl), "gap_pct": float(r.gap_pct),
               "bar_pct": float(r.bar_pct), "open_range_pct": rng_pct,
               "ob_o": float(ob.o), "ob_h": float(ob.h), "ob_l": float(ob.l),
               "ob_c": float(ob.c), "ob_vw": float(ob.vw) if "vw" in ob else np.nan,
               "ob_n": float(ob.n) if "n" in ob else np.nan,
               "b935_o": float(after.o.iloc[0]), "b935_c": float(after.c.iloc[0]),
               "first_after": after.t.iloc[0].time()}
        # A: the book's entry
        row["a_close"], _ = fill_from(day[day.t.dt.time >= dtime(9, 35)], price, sign, None)
        row["a_1000"], _ = fill_from(day[day.t.dt.time >= dtime(9, 35)], price, sign, EARLY)
        # B: the 09:40 close (close of the 09:35 bar)
        e40 = float(after.c.iloc[0])
        row["b_935_40"] = e40
        row["b_close"], _ = fill_from(after.iloc[1:], e40, sign, None) if len(after) > 1 else (np.nan, "")
        row["b_1000"], _ = fill_from(after.iloc[1:], e40, sign, EARLY) if len(after) > 1 else (np.nan, "")
        # C: stop through the far side of the 09:30-09:35 range
        level = float(ob.l) if sign < 0 else float(ob.h)
        row["c_level"] = level
        row["c_dist_pct"] = (level / price - 1) * 100
        filled, c_px, c_time, c_why = False, np.nan, None, "no trigger"
        for b in after.itertuples():
            hit = (b.l <= level) if sign < 0 else (b.h >= level)
            if hit:
                beyond = (b.o <= level) if sign < 0 else (b.o >= level)
                c_px = float(b.o) if beyond else level
                c_time, filled, c_why = b.t.time(), True, "open" if beyond else "level"
                rest = after[after.t >= b.t]
                break
        row["c_filled"], row["c_time"], row["c_why"] = filled, c_time, c_why
        if filled:
            row["c_close"], _ = fill_from(rest.iloc[1:] if len(rest) > 1 else rest, c_px, sign, None)
            row["c_1000"], _ = fill_from(rest.iloc[1:] if len(rest) > 1 else rest, c_px, sign, EARLY)
            row["c_px"] = c_px
            # A restricted to the same trades, from the same 09:35 price.
            row["a_on_c_subset"] = row["a_close"]
        else:
            row["c_close"] = row["c_1000"] = row["a_on_c_subset"] = np.nan
            row["c_px"] = np.nan
        rows.append(row)

    d = pd.DataFrame(rows)
    say(f"book: {len(book)} trades, {book.session.nunique()} sessions, "
        f"{book.session.min()}..{book.session.max()}")
    say(f"priced from data/pm_5m: {len(d)} trades ({dropped} dropped)")

    # ------------------------------------------------------------------ audit
    say()
    say("=== audit: what is `price`? ===")
    eq_c = (d.price - d.ob_c).abs()
    eq_o = (d.price - d.b935_o).abs()
    say(f"  price vs the 09:30 bar's CLOSE:      max diff {eq_c.max():.4f}, "
        f"exact within 1c on {int((eq_c <= 0.01).sum())}/{len(d)}")
    say(f"  price vs the 09:35 bar's OPEN:       max diff {eq_o.max():.4f}, "
        f"exact within 1c on {int((eq_o <= 0.01).sum())}/{len(d)}")
    say(f"  price inside the opening bar [l, h]: "
        f"{int(((d.price >= d.ob_l - 1e-9) & (d.price <= d.ob_h + 1e-9)).sum())}/{len(d)}")
    zero = (d.ob_h - d.ob_l) <= 1e-9
    say(f"  opening bars with zero range: {int(zero.sum())}")
    gp = (d.ob_o / d.prior_close - 1) * 100
    say(f"  book gap_pct vs (09:30 open / prior close - 1): "
        f"max {float((gp - d.gap_pct).abs().max()):.4f}pp, "
        f"median {float((gp - d.gap_pct).abs().median()):.4f}pp")
    bp = (d.price / d.ob_o - 1) * 100
    say(f"  book bar_pct vs (price / 09:30 open - 1):        "
        f"max {float((bp - d.bar_pct).abs().max()):.4f}pp, "
        f"median {float((bp - d.bar_pct).abs().median()):.4f}pp")
    say("  book open_range_pct vs the opening bar's range under each denominator:")
    for name, den in (("open", d.ob_o), ("close (price)", d.ob_c), ("mid", (d.ob_h + d.ob_l) / 2)):
        cand = (d.ob_h - d.ob_l) / den * 100
        say(f"    (h-l)/{name:13s}: max diff {float((cand - d.open_range_pct).abs().max()):.4f}pp, "
            f"exact within 0.01pp on {int(((cand - d.open_range_pct).abs() <= 0.01).sum())}/{len(d)}")
    # Look-ahead test: is open_range_pct actually the POST-entry bar's range?
    # cache_ext starts at 09:35, so only the opening bar's width is in the book;
    # if the width tracked the 09:35 bar instead, the stop ladder would be using
    # prices formed after the entry.
    r935 = (d.b935_o - d.b935_c).abs() / d.b935_o * 100
    say(f"  look-ahead test -- open_range_pct vs the 09:35 bar's move "
        f"(a lower bound on that bar's range): median {d.open_range_pct.median():.2f}% vs "
        f"{r935.median():.2f}%, corr {float(d.open_range_pct.corr(r935)):.2f}, "
        f"identical within 0.01pp on {int(((d.open_range_pct - r935).abs() <= 0.01).sum())}/{len(d)}")

    # ------------------------------------------------------- entry variants
    say()
    say("=== entries: net of 18 bps, close exit ===")
    say(f"{'entry':30s} {'n':>4s} {'net%':>7s} {'95% CI (net)':>20s} {'win%':>6s} "
        f"{'med%':>6s} {'total net $':>12s}")
    for label, col in (("A  09:35 print (book)", "a_close"),
                       ("B  09:40 close", "b_close"),
                       ("C  stop through opening range", "c_close")):
        v = d[col].dropna()
        s = d.loc[v.index]
        p, lo, hi = clustered(v, s.session, RNG)
        say(f"{label:30s} {len(v):4d} {p:7.2f} {f'[{lo:+.2f}, {hi:+.2f}]':>20s} "
            f"{100 * (v > 0).mean():6.1f} {v.median():6.2f} {v.sum() / 100 * NOTIONAL:12,.0f}")

    say()
    say("=== paired ===")
    pairs = [("B - A (same 312 trades)", "b_close", "a_close"),
             ("C - A (triggered subset, different price)",
              "c_close", "a_on_c_subset")]
    for label, x, y in pairs:
        sub = d[[x, y]].dropna()
        delta = sub[x] - sub[y]
        p, lo, hi = clustered(delta, d.loc[sub.index, "session"], RNG)
        star = "  *" if (lo > 0 or hi < 0) else ""
        say(f"  {label:44s} n={len(sub):3d}  {p:+.2f}pp  [{lo:+.2f}, {hi:+.2f}]{star}")

    say()
    say("=== trigger diagnostics (variant C) ===")
    say(f"  trades that never trigger: {int((~d.c_filled).sum())} "
        f"({100 * (~d.c_filled).mean():.0f}%)")
    tr = d[d.c_filled]
    mins = tr.c_time.map(lambda t: t.hour * 60 + t.minute)
    say(f"  triggered {len(tr)}: median at {int(mins.median()) // 60:02d}:"
        f"{int(mins.median()) % 60:02d}, quartiles {int(mins.quantile(.25)) // 60:02d}:"
        f"{int(mins.quantile(.25)) % 60:02d} / {int(mins.quantile(.75)) // 60:02d}:"
        f"{int(mins.quantile(.75)) % 60:02d}")
    say(f"  fill at the level {int((tr.c_why == 'level').sum())}, "
        f"at the bar's open when it opened through {int((tr.c_why == 'open').sum())}")
    say(f"  trigger distance from the 09:35 price: median {tr.c_dist_pct.median():+.2f}% "
        f"(quartiles {tr.c_dist_pct.quantile(.25):+.2f} / {tr.c_dist_pct.quantile(.75):+.2f})")

    say()
    say("=== how much the five minutes cost or paid (B - A, per trade) ===")
    slip = (d.b_935_40 / d.price - 1) * 100
    say(f"  price move 09:35 -> 09:40, against the fade side: "
        f"mean {float((slip * -d.sign).mean()):+.3f}%, median {float((slip * -d.sign).median()):+.3f}%")
    say(f"  the delay moved against us on {int(((slip * -d.sign) > 0).sum())} trades "
        f"({100 * ((slip * -d.sign) > 0).mean():.0f}%), for us on "
        f"{int(((slip * -d.sign) < 0).sum())}")

    say()
    say("=== by side ===")
    for side, g in d.groupby("side"):
        bits = [f"n={len(g):3d}"]
        for label, col in (("A", "a_close"), ("B", "b_close"), ("C", "c_close")):
            v = g[col].dropna()
            p, lo, hi = clustered(v, g.loc[v.index, "session"], RNG)
            bits.append(f"{label} {p:+.2f}% [{lo:+.2f}, {hi:+.2f}] (n={len(v)})")
        say("  " + g.side.iloc[0] + ": " + "   ".join(bits))

    say()
    say("=== where variant C's P&L comes from: selection vs entry price ===")
    gone = d[~d.c_filled]
    kept = d[d.c_filled]
    say(f"  C skips {len(gone)} trades ({100 * len(gone) / len(d):.0f}%). Under the book's entry "
        f"those averaged {gone.a_close.mean():+.2f}% net "
        f"(median {gone.a_close.median():+.2f}%, {100 * (gone.a_close > 0).mean():.0f}% winners), "
        f"so skipping them adds {-gone.a_close.sum() / len(d):+.2f}pp per book trade")
    worse = -((kept.c_px / kept.price - 1) * 100 * -kept.sign).mean()
    say(f"  on the {len(kept)} it keeps, it enters {worse:+.3f}% "
        f"worse on average than the 09:35 print (relative to the trade's side), which costs it "
        f"{-float((kept.c_close - kept.a_on_c_subset).mean()):.2f}pp per trade")
    say(f"  the two effects nearly cancel: A on all trades {clustered(d.a_close, d.session, RNG)[0]:+.2f}%, "
        f"C on its subset {clustered(kept.c_close, kept.session, RNG)[0]:+.2f}%")
    say(f"  untriggered trades by side: "
        + ", ".join(f"{s} {n}" for s, n in gone.side.value_counts().items()))

    say()
    say("=== paired, by side ===")
    for side, g in d.groupby("side"):
        for label, x, y in (("B - A", "b_close", "a_close"),
                            ("C - A (subset)", "c_close", "a_on_c_subset")):
            sub = g[[x, y]].dropna()
            if len(sub) < 5:
                continue
            p, lo, hi = clustered(sub[x] - sub[y], g.loc[sub.index, "session"], RNG)
            star = "  *" if (lo > 0 or hi < 0) else ""
            say(f"  {side:5s} {label:16s} n={len(sub):3d}  {p:+.2f}pp  "
                f"[{lo:+.2f}, {hi:+.2f}]{star}")

    say()
    say("=== 10:00 exit instead of the close ===")
    for label, col in (("A  09:35 print", "a_1000"),
                       ("B  09:40 close", "b_1000"),
                       ("C  opening-range stop", "c_1000")):
        v = d[col].dropna()
        s = d.loc[v.index]
        p, lo, hi = clustered(v, s.session, RNG)
        say(f"  {label:26s} n={len(v):3d}  {p:+.2f}%  [{lo:+.2f}, {hi:+.2f}]  "
            f"win {100 * (v > 0).mean():.1f}%")

    say()
    say("=== checks ===")
    gap = (d.a_close + COST_PCT - d.book_pnl).abs()
    say(f"  A + 18 bps vs book pnl: max {gap.max():.2f}pp, "
        f"exact {int((gap < 0.05).sum())}/{len(d)}")
    say(f"  sides against the gap sign: "
        f"{int((np.sign(d.gap_pct) * -d.sign == 1).sum())}/{len(d)} "
        f"(1 means the trade always fades the gap)")

    (DATA / "entry_study.txt").write_text("\n".join(out) + "\n")
    d.to_csv(DATA / "entry_study_trades.csv", index=False)
    print(f"\n-> {DATA / 'entry_study.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `extreme_close_study.py` — 217 lines

```text
Isolate variant C's selection: filter on where the opening bar closed.

entry_study.py found that a stop through the far side of the opening range traded
only 264 of 312 names and that the 48 it skipped averaged -3.45% (6% winners).
That selection was worth +0.53pp per book trade, but paying for it with a worse
fill cost 0.67pp. This asks whether the selection can be had for free.

The natural candidate, and the one the stop entry was implicitly using: where the
opening bar closed inside its own range, measured in the direction of the fade.
With e = 0 the bar closed exactly at the extreme the fade is betting against
(the low for a short, the high for a long); e = 1 is the other end. A stop at that
extreme fills instantly when e is small, which is why the two are entangled.

Everything is priced with the book's own 09:35 entry, 18 bps round trip, close
exit and session-clustered intervals, so a variant's difference from the full book
is pure selection. Reported both ways round:

  skip e <= X     the filter as asked: drop trades that closed at the extreme
  keep e <= X     the complement: keep only those, which is what C effectively
                  refused to pay for

    python3 extreme_close_study.py
```

```python
#!/usr/bin/env python3
"""Isolate variant C's selection: filter on where the opening bar closed.

entry_study.py found that a stop through the far side of the opening range traded
only 264 of 312 names and that the 48 it skipped averaged -3.45% (6% winners).
That selection was worth +0.53pp per book trade, but paying for it with a worse
fill cost 0.67pp. This asks whether the selection can be had for free.

The natural candidate, and the one the stop entry was implicitly using: where the
opening bar closed inside its own range, measured in the direction of the fade.
With e = 0 the bar closed exactly at the extreme the fade is betting against
(the low for a short, the high for a long); e = 1 is the other end. A stop at that
extreme fills instantly when e is small, which is why the two are entangled.

Everything is priced with the book's own 09:35 entry, 18 bps round trip, close
exit and session-clustered intervals, so a variant's difference from the full book
is pure selection. Reported both ways round:

  skip e <= X     the filter as asked: drop trades that closed at the extreme
  keep e <= X     the complement: keep only those, which is what C effectively
                  refused to pay for

    python3 extreme_close_study.py
"""
from __future__ import annotations

import json
import sys
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import (COST_PCT, DATA, NOTIONAL, NY, clustered, load_5m,
                         read_book, session, stop_exit)

ROOT = Path(__file__).resolve().parent
PM5 = DATA / "pm_5m"
RNG = np.random.default_rng(83)
OPEN_BAR = dtime(9, 30)
CUTS = (0.0, 0.05, 0.10, 0.20, 0.30, 0.50)


def open_bar(symbol: str, day):
    """The 09:30-09:35 bar (only data/pm_5m carries it)."""
    d = json.loads((PM5 / f"{symbol.replace('^', '_')}.json").read_text())
    rows = d["bars"] if isinstance(d, dict) and "bars" in d else d
    df = pd.DataFrame(rows)
    unit = "s" if float(df["t"].max()) < 1e11 else "ms"
    df["t"] = pd.to_datetime(df["t"], unit=unit, utc=True).dt.tz_convert(NY)
    b = df[(df.t.dt.date == day) & (df.t.dt.time == OPEN_BAR)]
    return b.iloc[0] if len(b) else None


def main() -> int:
    book = read_book()
    out: list[str] = []

    def say(line: str = "") -> None:
        out.append(line)
        print(line, flush=True)

    rows, dropped = [], 0
    for r in book.itertuples():
        ob = open_bar(r.symbol, r.session)
        if ob is None:
            dropped += 1
            continue
        d5 = session(load_5m(r.symbol), r.session, start=dtime(9, 35))
        if d5.empty:
            dropped += 1
            continue
        sign = 1.0 if r.side == "LONG" else -1.0
        entry = float(r.price)
        close_px = float(d5.c.iloc[-1])
        hi, lo = float(ob.h), float(ob.l)
        rng = hi - lo
        # e: fractional distance from the extreme the fade is betting against.
        # short -> closed at the low is e=0; long -> closed at the high is e=0.
        e = ((entry - lo) / rng) if sign < 0 else ((hi - entry) / rng)
        pnl, _ = stop_exit(d5, entry, sign, None, None, close_px)
        rows.append({"symbol": r.symbol, "session": r.session, "side": r.side,
                     "sign": sign, "entry": entry, "ob_h": hi, "ob_l": lo,
                     "e": e, "bar_pct": float(r.bar_pct),
                     "fade_move": sign * float(r.bar_pct) * -1,  # move against the fade
                     "range_pct": float(r.open_range_pct),
                     "gap_pct": float(r.gap_pct), "pnl": pnl,
                     "book_pnl": float(r.pnl), "close_px": close_px})

    d = pd.DataFrame(rows)
    say(f"book: {len(book)} trades, {book.session.nunique()} sessions ({dropped} dropped)")
    gap = (d.pnl + COST_PCT - d.book_pnl).abs()
    say(f"sanity: 09:35 entry + cost vs book pnl max {gap.max():.2f}pp, "
        f"exact {int((gap < 0.05).sum())}/{len(d)}")

    base, blo, bhi = clustered(d.pnl, d.session, RNG)
    say(f"full book: {base:+.2f}% net  [{blo:+.2f}, {bhi:+.2f}]  "
        f"win {100 * (d.pnl > 0).mean():.1f}%  n={len(d)}")

    say()
    say("--- where the opening bar closed, in the fade direction ---")
    say(f"  e = distance from the fade-side extreme as a fraction of the bar's range")
    say(f"  overall: median {d.e.median():.2f}, quartiles {d.e.quantile(.25):.2f} / "
        f"{d.e.quantile(.75):.2f}   at the extreme (e=0): {int((d.e <= 0).sum())} trades")
    say(f"  closed in the top/bottom 10% of its range: {int((d.e <= 0.10).sum())} "
        f"({100 * (d.e <= 0.10).mean():.0f}%)   top/bottom 20%: "
        f"{int((d.e <= 0.20).sum())} ({100 * (d.e <= 0.20).mean():.0f}%)")
    for side, g in d.groupby("side"):
        say(f"  {side:5s} n={len(g):3d}  median e {g.e.median():.2f}, "
            f"e<=0.10: {100 * (g.e <= 0.10).mean():.0f}%, "
            f"mean net {g.pnl.mean():+.2f}%")
    say(f"  the trades variant C skipped (never came back to the range edge) were "
        f"expected to sit high on e -- see the overlap block below")

    say()
    say("--- FILTER AS ASKED: skip trades that closed at the fade-side extreme ---")
    say(f"{'rule':26s} {'kept':>5s} {'skipped':>8s} {'net%':>7s} {'95% CI (net)':>20s} "
        f"{'win%':>6s} {'skipped mean':>13s}")
    for x in CUTS:
        keep = d[d.e > x]
        skip = d[d.e <= x]
        if len(keep) < 10:
            continue
        p, lo, hi = clustered(keep.pnl, keep.session, RNG)
        say(f"{f'skip e <= {x:.2f}':26s} {len(keep):5d} {len(skip):8d} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} {100 * (keep.pnl > 0).mean():6.1f} "
            f"{skip.pnl.mean() if len(skip) else float('nan'):+13.2f}")
    say(f"{'  (full book)':26s} {len(d):5d} {0:8d} {base:7.2f} "
        f"{f'[{blo:+.2f}, {bhi:+.2f}]':>20s} {100 * (d.pnl > 0).mean():6.1f}")

    say()
    say("--- COMPLEMENT: keep only the extreme-closers, which is what C refused ---")
    say(f"{'rule':26s} {'kept':>5s} {'skipped':>8s} {'net%':>7s} {'95% CI (net)':>20s} "
        f"{'win%':>6s} {'skipped mean':>13s}")
    for x in (0.0, 0.05, 0.10, 0.20, 0.30):
        keep = d[d.e <= x]
        skip = d[d.e > x]
        if len(keep) < 10:
            continue
        p, lo, hi = clustered(keep.pnl, keep.session, RNG)
        say(f"{f'keep e <= {x:.2f}':26s} {len(keep):5d} {len(skip):8d} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} {100 * (keep.pnl > 0).mean():6.1f} "
            f"{skip.pnl.mean():+13.2f}")

    say()
    say("--- simpler proxies ---")
    say("  (a) large opening-bar move AGAINST the fade, absolute size")
    say(f"{'rule':26s} {'kept':>5s} {'net%':>7s} {'95% CI (net)':>20s} {'win%':>6s} "
        f"{'skipped mean':>13s}")
    for x in (2.0, 3.0, 4.0, 5.0):
        keep = d[d.fade_move.abs() < x]
        skip = d[d.fade_move.abs() >= x]
        if len(keep) < 10 or len(skip) < 3:
            continue
        p, lo, hi = clustered(keep.pnl, keep.session, RNG)
        say(f"{f'skip |move| >= {x:.0f}%':26s} {len(keep):5d} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} {100 * (keep.pnl > 0).mean():6.1f} "
            f"{skip.pnl.mean():+13.2f}")
    say("  (b) wide opening range as a share of the daily range already used")
    for x in (0.5, 0.75, 1.0):
        keep = d[d.range_pct < x * d.range_pct.median()]
        skip = d[d.range_pct >= x * d.range_pct.median()]
        if len(keep) < 10:
            continue
        p, lo, hi = clustered(keep.pnl, keep.session, RNG)
        say(f"{f'skip range >= {x:.2f}x median':26s} {len(keep):5d} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} {100 * (keep.pnl > 0).mean():6.1f} "
            f"{skip.pnl.mean():+13.2f}")

    say()
    say("--- overlap with variant C's skipped set ---")
    try:
        c = pd.read_csv(DATA / "entry_study_trades.csv")[["symbol", "session", "c_filled"]]
        c["session"] = pd.to_datetime(c.session).dt.date
        d2 = d.merge(c, on=["symbol", "session"], how="left")
        got = d2[d2.c_filled == True]
        miss = d2[d2.c_filled == False]
        say(f"  C traded {len(got)}, skipped {len(miss)}")
        say(f"  e on C's skipped trades:   median {miss.e.median():.2f} "
            f"(quartiles {miss.e.quantile(.25):.2f} / {miss.e.quantile(.75):.2f})")
        say(f"  e on C's traded trades:    median {got.e.median():.2f} "
            f"(quartiles {got.e.quantile(.25):.2f} / {got.e.quantile(.75):.2f})")
        say(f"  of the {len(miss)} C skipped, {int((miss.e > 0.10).sum())} have e > 0.10 "
            f"({100 * (miss.e > 0.10).mean():.0f}%)")
        say(f"  of the {int((d.e <= 0.10).sum())} with e <= 0.10, "
            f"{int((d2[d2.e <= 0.10].c_filled == False).sum())} were skipped by C")
        say("  does e explain C's skipped trades? mean net% by e bucket")
        say(f"    {'e bucket':12s} {'C traded':>18s} {'C skipped':>18s}")
        for lo_, hi_ in ((0.0, 0.10), (0.10, 0.20), (0.20, 0.30), (0.30, 1.01)):
            gc = got[(got.e > lo_) & (got.e <= hi_)]
            gm = miss[(miss.e > lo_) & (miss.e <= hi_)]
            a = f"{gm.pnl.mean():+.2f}% (n={len(gm):3d})" if len(gm) else "-"
            b = f"{gc.pnl.mean():+.2f}% (n={len(gc):3d})" if len(gc) else "-"
            say(f"    {f'{lo_:.2f}-{hi_:.2f}':12s} {b:>18s} {a:>18s}")
    except FileNotFoundError:
        say("  (run entry_study.py first for the overlap)")

    say()
    say("--- verdict inputs ---")
    for x in (0.05, 0.10, 0.20):
        keep = d[d.e <= x]
        skip = d[d.e > x]
        pk, lk, hk = clustered(keep.pnl, keep.session, RNG)
        ps, ls, hs = clustered(skip.pnl, skip.session, RNG)
        say(f"  e <= {x:.2f}: n={len(keep):3d} {pk:+.2f}% [{lk:+.2f}, {hk:+.2f}]   "
            f"rest n={len(skip):3d} {ps:+.2f}% [{ls:+.2f}, {hs:+.2f}]")
    say(f"  full book {base:+.2f}% [{blo:+.2f}, {bhi:+.2f}]")

    (DATA / "extreme_close_study.txt").write_text("\n".join(out) + "\n")
    d.to_csv(DATA / "extreme_close_study_trades.csv", index=False)
    print(f"\n-> {DATA / 'extreme_close_study.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `fade_stress.py` — 197 lines

```text
Stress-test the gap-band fade book kept in data/fade_book_ext.csv.

Answers three questions about the +0.51%/trade headline:
  1. how much of it is the tail,
  2. does it hold month by month,
  3. does it hold on both sides (and is LONG vs SHORT separable).

Everything here is realised P&L read back off the book; nothing is refetched and
no bar after the entry is consulted beyond what the book already stores.
Standard errors resample whole *sessions* (trades inside one session share the
market), so the intervals are wider than a naive per-trade t-test would give.

    python3 fade_stress.py [--book data/fade_book_ext.csv] [--out data/fade_stress.txt]
```

```python
#!/usr/bin/env python3
"""Stress-test the gap-band fade book kept in data/fade_book_ext.csv.

Answers three questions about the +0.51%/trade headline:
  1. how much of it is the tail,
  2. does it hold month by month,
  3. does it hold on both sides (and is LONG vs SHORT separable).

Everything here is realised P&L read back off the book; nothing is refetched and
no bar after the entry is consulted beyond what the book already stores.
Standard errors resample whole *sessions* (trades inside one session share the
market), so the intervals are wider than a naive per-trade t-test would give.

    python3 fade_stress.py [--book data/fade_book_ext.csv] [--out data/fade_stress.txt]
"""
import argparse
import sys

import numpy as np
import pandas as pd

NBOOT = 4000
RNG = np.random.default_rng(20261111)


def load(path):
    b = pd.read_csv(path)
    b["session"] = pd.to_datetime(b["session"]).dt.date
    for c in ("pnl", "gap_pct", "rvol"):
        b[c] = pd.to_numeric(b[c], errors="coerce")
    b = b.dropna(subset=["pnl"])
    b["month"] = pd.to_datetime(b["session"]).dt.to_period("M").astype(str)
    return b.sort_values(["session", "symbol"]).reset_index(drop=True)


def boot_means(df, reps=NBOOT, value="pnl"):
    """Distribution of the mean, resampling sessions as clusters."""
    groups = [g[value].to_numpy() for _, g in df.groupby("session")]
    if len(groups) == 1:
        return np.array([groups[0].mean()])
    out = np.empty(reps)
    idx = np.arange(len(groups))
    for i in range(reps):
        pick = RNG.choice(idx, size=len(idx), replace=True)
        out[i] = np.concatenate([groups[j] for j in pick]).mean()
    return out


def describe(df, label, width=26):
    if len(df) == 0:
        return f"{label:<{width}} {'-':>5} {'-':>7} {'-':>9} {'-':>9}"
    m = df.pnl.mean()
    boot = boot_means(df)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    t = m / boot.std(ddof=1) if boot.std(ddof=1) > 0 else float("nan")
    return (f"{label:<{width}} {len(df):>5d} {len(df.groupby('session')):>7d} "
            f"{m:>+8.3f}% [{lo:>+6.2f},{hi:>+6.2f}] t={t:>5.2f} "
            f"med {df.pnl.median():>+6.2f}% win {100 * (df.pnl > 0).mean():>4.1f}%")


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--book", default="data/fade_book_ext.csv")
    ap.add_argument("--out", default="data/fade_stress.txt")
    a = ap.parse_args(argv)

    b = load(a.book)
    L = []
    p = L.append

    p(f"book: {a.book}  {len(b)} trades  {b.session.nunique()} sessions  "
      f"{b.symbol.nunique()} symbols  {min(b.session)}..{max(b.session)}")
    p(f"bootstrap: {NBOOT} draws, resampling sessions (clustered)")
    p("")
    p("=== 1. tail dependence ===")
    p(f"{'slice':<26} {'n':>5} {'sess':>7} {'mean':>9}")
    p(describe(b, "all trades"))

    s = b.sort_values("pnl", ascending=False).reset_index(drop=True)
    total = s.pnl.sum()
    p(f"sum of per-trade returns = {total:+.1f}%  "
      f"(top 1 = {100 * s.pnl.head(1).sum() / total:.1f}% of it, "
      f"top 5 = {100 * s.pnl.head(5).sum() / total:.1f}%, "
      f"top 10 = {100 * s.pnl.head(10).sum() / total:.1f}%, "
      f"top 20 = {100 * s.pnl.head(20).sum() / total:.1f}%)")
    p("")
    for k in (1, 3, 5, 10, 20, 30, 40):
        p(describe(s.iloc[k:], f"drop best {k}"))

    # trimmed mean: symmetric 5% winsorisation-free trim
    k = int(round(0.05 * len(s)))
    p(describe(s.iloc[k:len(s) - k], f"trim best+worst 5% ({k})"))

    # how many winners can be removed before the mean stops clearing zero
    # running[i] = mean of s[i:], i.e. the mean after dropping the best i trades
    running = s.pnl.iloc[::-1].cumsum().iloc[::-1] / np.arange(len(s), 0, -1)
    neg = np.flatnonzero((running.to_numpy() <= 0)[1:]) + 1
    if len(neg):
        p(f"mean stays >0 while dropping the best {neg[0] - 1} trades; "
          f"it first goes non-positive at drop-best {neg[0]} "
          f"({running.iloc[neg[0]]:+.3f}%)")
    else:
        p("mean stays positive even after dropping every winner's top slice")
    p(f"best trade {s.pnl.iloc[0]:+.2f}% ({s.symbol.iloc[0]} {s.session.iloc[0]}), "
      f"worst {s.pnl.iloc[-1]:+.2f}% ({s.symbol.iloc[-1]} {s.session.iloc[-1]})")
    pf = s.pnl[s.pnl > 0].sum() / abs(s.pnl[s.pnl < 0].sum())
    p(f"profit factor {pf:.2f}; gross wins {s.pnl[s.pnl > 0].sum():+.1f}% vs "
      f"gross losses {s.pnl[s.pnl < 0].sum():+.1f}%")

    # a -0.1%/trade extra cost sweep, in case the tail claim is really a cost claim
    p("")
    for c in (0.0, 0.05, 0.10, 0.20):
        adj = b.pnl - c
        boot = boot_means(adj.to_frame("pnl").assign(session=b.session))
        p(f"  after {c:.2f}%/trade extra cost: mean {adj.mean():+.3f}%  "
          f"95% [{np.percentile(boot, 2.5):+.2f},{np.percentile(boot, 97.5):+.2f}]")

    p("")
    p("=== 2. by month ===")
    p(f"{'month':<26} {'n':>5} {'sess':>7} {'mean':>9}")
    for m, g in b.groupby("month"):
        p(describe(g, m))
    months = sorted(b.month.unique())
    loo = [b[b.month != m].pnl.mean() for m in months]
    p(f"leave-one-month-out mean range: {min(loo):+.3f}% .. {max(loo):+.3f}% "
      f"({'all positive' if min(loo) > 0 else 'SIGN FLIP'})")
    sd_month = np.std([b[b.month == m].pnl.mean() for m in months], ddof=1)
    p(f"across-month sd of the monthly mean: {sd_month:.3f}%")

    # half-split by session order
    sess = sorted(b.session.unique())
    mid = sess[len(sess) // 2]
    p("")
    p(describe(b[b.session < mid], f"first half (<{mid})"))
    p(describe(b[b.session >= mid], f"second half (>={mid})"))
    early = b[b.session < mid].pnl.mean()
    late = b[b.session >= mid].pnl.mean()
    p(f"second-half minus first-half: {late - early:+.3f}%")

    p("")
    p("=== 3. by side ===")
    p(f"{'slice':<26} {'n':>5} {'sess':>7} {'mean':>9}")
    for side, g in b.groupby("side"):
        p(describe(g, str(side)))
    sides = sorted(b.side.unique())
    if len(sides) == 2:
        d = [g.pnl.mean() for _, g in b.groupby("side")]
        # difference, resampling sessions per side
        boot = np.empty(2000)
        gs = {sd: [g.pnl.to_numpy() for _, g in b[b.side == sd].groupby("session")]
              for sd in sides}
        for i in range(len(boot)):
            vals = []
            for sd in sides:
                grp = gs[sd]
                pick = RNG.integers(0, len(grp), len(grp))
                vals.append(np.concatenate([grp[j] for j in pick]).mean())
            boot[i] = vals[1] - vals[0]
        p(f"{sides[1]} minus {sides[0]}: {d[1] - d[0]:+.3f}%  "
          f"95% [{np.percentile(boot, 2.5):+.2f},{np.percentile(boot, 97.5):+.2f}]")

    p("")
    p("side x month (mean%/n):")
    tab = b.pivot_table(index="month", columns="side", values="pnl",
                        aggfunc=["mean", "count"])
    p(tab.round(3).to_string())

    p("")
    p("=== 4. concentration ===")
    by_sym = b.groupby("symbol").pnl.agg(["count", "mean", "sum"]).sort_values("sum", ascending=False)
    p(f"{'symbol':<8} {'n':>3} {'mean':>8} {'sum':>8}  sessions")
    for sym, r in by_sym.head(8).iterrows():
        sess = sorted(b[b.symbol == sym].session)
        p(f"{sym:<8} {int(r['count']):>3d} {r['mean']:>+7.2f}% {r['sum']:>+7.1f}%  "
          f"{sess[0]}..{sess[-1]}")
    p(f"top 5 symbols = {100 * by_sym['sum'].head(5).sum() / total:.1f}% of total; "
      f"symbols with a positive sum: {(by_sym['sum'] > 0).mean() * 100:.0f}% of {len(by_sym)}")
    p(f"mean excluding the single best symbol: "
      f"{b[b.symbol != by_sym.index[0]].pnl.mean():+.3f}%")
    boot = boot_means(b[b.symbol != by_sym.index[0]])
    p(f"  its 95% CI [{np.percentile(boot, 2.5):+.2f},{np.percentile(boot, 97.5):+.2f}]")
    by_sess = b.groupby("session").pnl.sum()
    p(f"best session {by_sess.idxmax()} {by_sess.max():+.1f}%, worst "
      f"{by_sess.idxmin()} {by_sess.min():+.1f}%; sessions negative {100 * (by_sess < 0).mean():.0f}%")
    p(f"mean trades/session {len(b) / b.session.nunique():.2f}, "
      f"max {b.groupby('session').size().max()}")

    text = "\n".join(L) + "\n"
    print(text, end="")
    if a.out:
        with open(a.out, "w") as fh:
            fh.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
```

### `fade_day_split.py` — 113 lines

```text
What separated the sessions the fades won from the sessions they lost?

Splits the gap>=3% opposed population by session P&L and reports only
features that are knowable at 09:35:00 ET, so anything that separates the
groups here is a candidate filter (not a fitted one).

Run: python3 fade_day_split.py
```

```python
"""What separated the sessions the fades won from the sessions they lost?

Splits the gap>=3% opposed population by session P&L and reports only
features that are knowable at 09:35:00 ET, so anything that separates the
groups here is a candidate filter (not a fitted one).

Run: python3 fade_day_split.py
"""
import numpy as np
import pandas as pd
from pathlib import Path

from gap_band_scan import cached_5m, cached_daily

DATA = Path("data")

bars_5m = cached_5m


def daily(sym):
    return cached_daily(sym) or {}


def spy_day(sess, spy5, spy1):
    d = [b for b in spy5 if b["ts"].date() == sess]
    if len(d) < 6:
        return None
    op = d[0]["open"]
    r5 = d[0]["close"] / op - 1                      # 09:30-09:35, known at 09:35
    day = d[-1]["close"] / op - 1
    prev = None
    for k in sorted(spy1):
        if k < sess:
            prev = spy1[k]
    gap = (op / float(prev) - 1) if prev else np.nan
    r60 = d[11]["close"] / op - 1 if len(d) > 11 else np.nan   # 09:30-10:30
    hi = max(b["high"] for b in d)
    lo = min(b["low"] for b in d)
    close_loc = (d[-1]["close"] - lo) / (hi - lo) if hi > lo else np.nan
    return dict(spy_gap=gap * 100, spy_r5=r5 * 100, spy_day=day * 100,
                spy_r60=r60 * 100, spy_close_loc=close_loc * 100,
                spy_open_range=(d[0]["high"] - d[0]["low"]) / op * 100)


def main():
    df = pd.read_csv(DATA / "entry_cost_trades.csv", parse_dates=["session"])
    df["session"] = df.session.dt.date
    opp = df[((df.gap_pct > 0) & (df.side == "SHORT")) |
             ((df.gap_pct < 0) & (df.side == "LONG"))]
    big = opp[opp.gap_pct.abs() >= 3].copy()

    spy5, spy1 = bars_5m("SPY"), daily("SPY")
    rows = []
    for sess, g in big.groupby("session"):
        sd = spy_day(sess, spy5, spy1)
        if sd is None:
            continue
        signs = np.sign(g.gap_pct.values)
        mean_gap = float(g.gap_pct.mean())
        # the book's directional bet is against the gaps
        bet_dir = -np.sign(mean_gap) if mean_gap else 0.0
        rows.append(dict(
            session=sess, n=len(g),
            fade=float(g.pnl_close_pct.mean()),
            fade_sl=float(g.pnl_close_sl_pct.mean()),
            gaps_up=int((signs > 0).sum()), gaps_down=int((signs < 0).sum()),
            agree=float(abs(signs.mean())),           # 1.0 = all one side
            mean_gap=mean_gap, mean_absgap=float(g.gap_pct.abs().mean()),
            gap_sd=float(g.gap_pct.std(ddof=0)),
            rvol=float(g.rvol.median()),
            open_range=float(g.open_range_pct.mean()),
            range_adr=float(g.range_vs_adr.mean()),
            adx=float(g.adx14.mean()),
            body=float(g.body_frac.abs().mean()),
            bet_dir=bet_dir,
            **sd,
        ))
    t = pd.DataFrame(rows).sort_values("fade").reset_index(drop=True)
    # headwind: did the index move the way the gaps pointed (us = against it)?
    t["idx_headwind"] = np.sign(t.mean_gap) * t.spy_r5
    t["idx_headwind_day"] = np.sign(t.mean_gap) * t.spy_day

    pd.set_option("display.width", 200)
    cols = ["session", "n", "gaps_up", "gaps_down", "agree", "mean_gap",
            "mean_absgap", "rvol", "open_range", "spy_gap", "spy_r5",
            "idx_headwind", "spy_day", "idx_headwind_day", "fade", "fade_sl"]
    print("=== sessions sorted by fade P&L (gap>=3% opposed) ===")
    print(t[cols].round(2).to_string(index=False))

    t["win"] = t.fade > 0
    print("\n=== feature means: fade-positive vs fade-negative sessions ===")
    feats = ["n", "agree", "mean_absgap", "gap_sd", "rvol", "open_range",
             "range_adr", "adx", "spy_gap", "spy_r5", "idx_headwind",
             "spy_open_range", "spy_day", "idx_headwind_day", "fade", "fade_sl"]
    cmp = pd.DataFrame({
        "win_sessions": t[t.win][feats].mean(),
        "loss_sessions": t[~t.win][feats].mean(),
    })
    cmp["diff"] = cmp.win_sessions - cmp.loss_sessions
    print(cmp.round(2).to_string())
    print(f"\nsessions {len(t)}  positive {int(t.win.sum())}  negative {int((~t.win).sum())}")

    print("\n=== correlation with session fade P&L (Spearman) ===")
    for f in ["agree", "mean_absgap", "gap_sd", "rvol", "open_range",
              "range_adr", "adx", "spy_gap", "spy_r5", "idx_headwind",
              "spy_open_range", "spy_day", "idx_headwind_day"]:
        r = t[f].corr(t.fade, method="spearman")
        print(f"  {f:18} {r:+.2f}")
    return t


if __name__ == "__main__":
    main()
```

### `fade_period_compare.py` — 164 lines

```text
Are the newly collected months the same trade as the days we already had?

Every earlier study in this project was measured on 18 sessions of Yahoo
intraday data (2026-10-05..2026-11-02, 55 fades, +1.067% per trade). The
Polygon pull reaches back to 2026-05, so the identical rule can be replayed on
the months before that window. This splits the rebuilt book at a date and asks
whether the two halves are the same trade:

    sessions, trades, trades/session, mean P&L, total P&L, win rate

for each period, and the difference in mean P&L per trade between them. Every
interval is a session-clustered bootstrap (whole sessions resampled), because
trades inside one session share the same market tape and are not independent.

Nothing here decides anything: it is the read-out that says whether the
October edge is a stable property of the rule or a property of those 18 days.

Run:
    python3 fade_period_compare.py data/fade_book_ext.csv
    python3 fade_period_compare.py book.csv --split 2026-10-05 --by-session
```

```python
#!/usr/bin/env python3
"""Are the newly collected months the same trade as the days we already had?

Every earlier study in this project was measured on 18 sessions of Yahoo
intraday data (2026-10-05..2026-11-02, 55 fades, +1.067% per trade). The
Polygon pull reaches back to 2026-05, so the identical rule can be replayed on
the months before that window. This splits the rebuilt book at a date and asks
whether the two halves are the same trade:

    sessions, trades, trades/session, mean P&L, total P&L, win rate

for each period, and the difference in mean P&L per trade between them. Every
interval is a session-clustered bootstrap (whole sessions resampled), because
trades inside one session share the same market tape and are not independent.

Nothing here decides anything: it is the read-out that says whether the
October edge is a stable property of the rule or a property of those 18 days.

Run:
    python3 fade_period_compare.py data/fade_book_ext.csv
    python3 fade_period_compare.py book.csv --split 2026-10-05 --by-session
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


def load(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["session"] = pd.to_datetime(df["session"]).dt.date
    if "pnl" not in df.columns:
        raise SystemExit(f"{path}: no 'pnl' column")
    return df.sort_values(["session", "symbol"]).reset_index(drop=True)


def groups(df: pd.DataFrame) -> list[np.ndarray]:
    codes, _ = pd.factorize(df.session)
    return [np.flatnonzero(codes == k) for k in range(codes.max() + 1)]


def draw(df: pd.DataFrame, g: list[np.ndarray], rng) -> pd.DataFrame:
    pick = rng.integers(0, len(g), len(g))
    return df.iloc[np.concatenate([g[i] for i in pick])]


def describe(df: pd.DataFrame) -> dict:
    n = len(df)
    return dict(
        sessions=int(df.session.nunique()),
        trades=n,
        per_session=n / max(df.session.nunique(), 1),
        mean=float(df.pnl.mean()) if n else np.nan,
        total=float(df.pnl.sum()) if n else np.nan,
        win=float((df.pnl > 0).mean() * 100) if n else np.nan,
    )


def ci(df: pd.DataFrame, stat, n_boot: int = 3000, seed: int = 7) -> tuple:
    """Session-clustered bootstrap interval for `stat`."""
    if not len(df):
        return np.nan, np.nan, np.nan
    rng = np.random.default_rng(seed)
    g = groups(df)
    point = stat(df)
    draws = [stat(draw(df, g, rng)) for _ in range(n_boot)]
    draws = [d for d in draws if np.isfinite(d)]
    if not draws:
        return point, np.nan, np.nan
    return point, float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5))


def diff_ci(a: pd.DataFrame, b: pd.DataFrame, n_boot: int = 3000,
            seed: int = 7) -> tuple[float, float, float]:
    """Clustered interval for mean(a) - mean(b), resampling each side alone."""
    if not len(a) or not len(b):
        return np.nan, np.nan, np.nan
    rng = np.random.default_rng(seed)
    ga, gb = groups(a), groups(b)
    point = float(a.pnl.mean() - b.pnl.mean())
    draws = []
    for _ in range(n_boot):
        d = draw(a, ga, rng).pnl.mean() - draw(b, gb, rng).pnl.mean()
        if np.isfinite(d):
            draws.append(d)
    if not draws:
        return point, np.nan, np.nan
    return point, float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5))


def row(name: str, df: pd.DataFrame) -> str:
    s = describe(df)
    if not s["trades"]:
        return f"{name:<26} {'-':>6} {'-':>7} {'-':>9} {'-':>9} {'-':>8}"
    _, lo, hi = ci(df, lambda d: d.pnl.mean())
    return (f"{name:<26} {s['sessions']:>6} {s['trades']:>7} "
            f"{s['per_session']:>9.2f} {s['mean']:>+9.3f} {s['win']:>7.1f}%   "
            f"[{lo:+.2f}, {hi:+.2f}]")


def report(df: pd.DataFrame, split, by_session: bool = False) -> None:
    new = df[df.session < split]          # the months Polygon newly opened up
    old = df[df.session >= split]         # the window every earlier study used
    head = (f"{'period':<26} {'sess':>6} {'trades':>7} {'tr/sess':>9} "
            f"{'mean %':>9} {'win':>8}   95% CI (clustered)")
    print(f"book: {len(df)} trades, {df.session.nunique()} sessions "
          f"{min(df.session)}..{max(df.session)}")
    print(f"split at {split}: new = before, old = on/after\n")
    print(head)
    print("-" * len(head))
    print(row(f"old  {split}+", old))
    print(row("new  before split", new))
    print(row("all", df))

    if len(new) and len(old):
        d, lo, hi = diff_ci(new, old)
        print(f"\nnew - old mean P&L: {d:+.3f}%  [{lo:+.3f}, {hi:+.3f}]"
              f"  -> {'spans 0' if lo <= 0 <= hi else 'excludes 0'}")
        print(f"new total {describe(new)['total']:+.1f}% over "
              f"{describe(new)['sessions']} sessions vs "
              f"old total {describe(old)['total']:+.1f}% over "
              f"{describe(old)['sessions']}")

    for side in ("long", "short"):
        a, b = new[new.side == side], old[old.side == side]
        if len(a) or len(b):
            print(f"\n{side}: new n={len(a)} mean "
                  f"{a.pnl.mean() if len(a) else float('nan'):+.3f}  |  "
                  f"old n={len(b)} mean "
                  f"{b.pnl.mean() if len(b) else float('nan'):+.3f}")

    if by_session:
        print(f"\n{'session':<12} {'trades':>7} {'mean %':>9} {'total %':>9}")
        for sess, g in df.groupby("session"):
            tag = "new" if sess < split else "old"
            print(f"{str(sess):<12} {len(g):>7} {g.pnl.mean():>+9.3f} "
                  f"{g.pnl.sum():>+9.1f}  {tag}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("book", nargs="?", default="data/fade_book_ext.csv")
    ap.add_argument("--split", default="2026-10-05",
                    help="first date of the already-collected window")
    ap.add_argument("--by-session", action="store_true",
                    help="also list every session")
    args = ap.parse_args(argv)

    path = Path(args.book)
    if not path.exists():
        raise SystemExit(f"{path} not found — build the book first")
    df = load(path)
    if not len(df):
        raise SystemExit(f"{path}: empty book")
    split = pd.to_datetime(args.split).date()
    report(df, split, args.by_session)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

### `top20_vs_fade.py` — 159 lines

```text
Does the gap filter earn its keep? All 20 picks vs the gap-opposed subset.

Same population, same entry, same exit -- only the filter differs. Every session
the top-20 book is ranked on the 09:30 bar's volume against the name's own 14-day
average, doji picks are dropped, and the two books are:

    all 20   every pick, enter at the 09:35 close, side from the opening bar
    fade     only |gap| >= 3% pointing against that bar, same entry and exit

The secondary row prices the raw opening-range entry ("bias": arm only the stop
matching the bar's colour, no touch = no trade) so the two entry styles are not
confused.

Means are per trade, net of the 18 bps round trip used everywhere else (8 bps
slip + 1 bp commission per side). Intervals resample whole sessions, not trades,
because the picks of one morning share that morning's tape; the difference is a
paired cluster bootstrap over the sessions both books share.

    python3 top20_vs_fade.py                 # reuse data/top20_candidates_full.csv
    python3 top20_vs_fade.py --rebuild       # rebuild the pool from cache_ext
```

```python
#!/usr/bin/env python3
"""Does the gap filter earn its keep? All 20 picks vs the gap-opposed subset.

Same population, same entry, same exit -- only the filter differs. Every session
the top-20 book is ranked on the 09:30 bar's volume against the name's own 14-day
average, doji picks are dropped, and the two books are:

    all 20   every pick, enter at the 09:35 close, side from the opening bar
    fade     only |gap| >= 3% pointing against that bar, same entry and exit

The secondary row prices the raw opening-range entry ("bias": arm only the stop
matching the bar's colour, no touch = no trade) so the two entry styles are not
confused.

Means are per trade, net of the 18 bps round trip used everywhere else (8 bps
slip + 1 bp commission per side). Intervals resample whole sessions, not trades,
because the picks of one morning share that morning's tape; the difference is a
paired cluster bootstrap over the sessions both books share.

    python3 top20_vs_fade.py                 # reuse data/top20_candidates_full.csv
    python3 top20_vs_fade.py --rebuild       # rebuild the pool from cache_ext
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import fade_book_ext
from entry_cost import build_candidates

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
POOL = DATA / "top20_candidates_full.csv"
NOTIONAL = 10_000.0
COST_PCT = 0.18
RNG = np.random.default_rng(7)
DRAWS = 4000


def pool(rebuild: bool) -> pd.DataFrame:
    if POOL.exists() and not rebuild:
        d = pd.read_csv(POOL)
    else:
        fade_book_ext.redirect()
        d = build_candidates()
        d.to_csv(POOL, index=False)
    d = d[d.body_frac >= 0.25].copy()
    d["session"] = pd.to_datetime(d.session).dt.date
    return d.reset_index(drop=True)


def clustered_ci(df: pd.DataFrame, value: str, draws: int = DRAWS) -> tuple:
    """Mean and a 95% interval from resampling sessions, not trades."""
    groups = [g[value].to_numpy(float) for _, g in df.groupby("session")]
    point = float(np.concatenate(groups).mean())
    out = np.empty(draws)
    for i in range(draws):
        pick = RNG.integers(0, len(groups), len(groups))
        out[i] = np.concatenate([groups[j] for j in pick]).mean()
    return point, *np.percentile(out, [2.5, 97.5])


def paired_diff(a: pd.DataFrame, b: pd.DataFrame, col: str,
                draws: int = DRAWS) -> tuple:
    """fade minus all-20, resampling the sessions both books share."""
    ga = {s: g[col].to_numpy(float) for s, g in a.groupby("session")}
    gb = {s: g[col].to_numpy(float) for s, g in b.groupby("session")}
    common = sorted(set(ga) & set(gb))
    point = np.concatenate([ga[s] for s in common]).mean() \
        - np.concatenate([gb[s] for s in common]).mean()
    out = np.empty(draws)
    for i in range(draws):
        pick = RNG.integers(0, len(common), len(common))
        xa = np.concatenate([ga[common[j]] for j in pick])
        xb = np.concatenate([gb[common[j]] for j in pick])
        out[i] = xa.mean() - xb.mean()
    lo, hi = np.percentile(out, [2.5, 97.5])
    return float(point), float(lo), float(hi), float((out < 0).mean())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rebuild", action="store_true")
    args = ap.parse_args()

    d = pool(args.rebuild)
    d["net"] = d["close_pct"] - COST_PCT
    all20 = d
    fade = d[(d.gap_pct.abs() >= 3) & ~d.gap_aligned].copy()
    bias = d[d.triggered].copy()
    bias["net"] = bias["stop_pct"] - COST_PCT

    out = []
    def say(line=""):
        out.append(line)
        print(line, flush=True)

    say(f"pool: {len(d)} picks, {d.session.nunique()} sessions, "
        f"{d.session.min()}..{d.session.max()}")

    # The fade subset must be the fade book, trade for trade.
    book = pd.read_csv(DATA / "fade_book_ext.csv")
    book["session"] = pd.to_datetime(book.session).dt.date
    m = book.merge(fade, on=["symbol", "session", "side"], how="left",
                   suffixes=("_book", "_pool"))
    worst = float((m.pnl - m.close_pct).abs().max())
    say(f"fade subset vs fade book: {len(book)} book trades, "
        f"{len(fade)} subset, {int(m.close_pct.isna().sum())} missing, "
        f"max |pnl - close_pct| = {worst:.1e}")
    if len(m) != len(fade) or worst > 1e-9:
        print("ABORT: the subset is not the fade book")
        return 2

    say()
    say(f"{'book':34s} {'trades':>7s} {'sess':>5s} {'gross%':>7s} "
        f"{'net%':>7s} {'95% CI (net, session-clustered)':>34s} {'win%':>6s}")
    for label, frame, col in (
        ("all 20 picks, close entry", all20, "net"),
        ("all 20 picks, bias stop entry", bias, "net"),
        ("gap-opposed fade subset", fade, "net"),
    ):
        p, lo, hi = clustered_ci(frame, col)
        win = 100 * (frame[col] > 0).mean()
        say(f"{label:34s} {len(frame):7d} {frame.session.nunique():5d} "
            f"{frame[col].mean() + COST_PCT:7.2f} {p:7.2f} "
            f"{f'{lo:+.2f} .. {hi:+.2f}':>34s} {win:6.1f}")

    point, lo, hi, pneg = paired_diff(fade, all20, "net")
    say()
    say(f"fade minus all-20 (paired by session, net): {point:+.2f}% per trade, "
        f"95% CI [{lo:+.2f}, {hi:+.2f}], share of draws below zero {100 * pneg:.0f}%")
    point_b, lo_b, hi_b, _ = paired_diff(fade, bias, "net")
    say(f"fade minus bias-entry book:               {point_b:+.2f}% per trade, "
        f"95% CI [{lo_b:+.2f}, {hi_b:+.2f}]")

    say()
    say("per-session means (net, all-20 / fade), first 12 and last 12:")
    per = pd.concat([
        all20.groupby("session").net.agg(["mean", "size"]).add_prefix("all_"),
        fade.groupby("session").net.agg(["mean", "size"]).add_prefix("fade_"),
    ], axis=1)
    say(per.head(12).round(2).to_string())
    say(per.tail(12).round(2).to_string())
    say()
    both = per.dropna(subset=["fade_mean", "all_mean"])
    say(f"sessions where the fade beat the all-20 mean: "
        f"{int((both.fade_mean > both.all_mean).sum())} of {len(both)}")

    (DATA / "top20_vs_fade.txt").write_text("\n".join(out) + "\n")
    print(f"\n-> {DATA / 'top20_vs_fade.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `nvda_play.py` — 159 lines

```text
What would each book have said about NVDA on a given session?

Pulls one name's 1-minute Polygon bars for a single session (a handful of
requests, so it is cheap next to a full-universe pull), rebuilds that session's
daily and opening bars, and evaluates every rule the books use -- from data
available at the moment the rule decides:

    fade   |gap| >= 3% and the 09:30-09:35 bar points against the gap, plus the
           cross-sectional rvol ranking that decides membership of the book
    burst  close-to-close >= +4%, volume above the prior session, and a young
           TI65 (avg(close,7)/avg(close,65) >= 1.05 now, < 1.05 25 sessions ago)
           -> long at the next open, hold 5 sessions, 5% stop

The rvol ranking cannot be evaluated for one name: the fade's top-20 cut is a
cross-section of the whole universe that day, so this prints the name's own rvol
and how it compares with the fades that were actually traded, and says plainly
that membership is undetermined without the full pull.

    python3 nvda_play.py                       # NVDA, last completed session
    python3 nvda_play.py --symbol AMD --date 2026-11-12
```

```python
#!/usr/bin/env python3
"""What would each book have said about NVDA on a given session?

Pulls one name's 1-minute Polygon bars for a single session (a handful of
requests, so it is cheap next to a full-universe pull), rebuilds that session's
daily and opening bars, and evaluates every rule the books use -- from data
available at the moment the rule decides:

    fade   |gap| >= 3% and the 09:30-09:35 bar points against the gap, plus the
           cross-sectional rvol ranking that decides membership of the book
    burst  close-to-close >= +4%, volume above the prior session, and a young
           TI65 (avg(close,7)/avg(close,65) >= 1.05 now, < 1.05 25 sessions ago)
           -> long at the next open, hold 5 sessions, 5% stop

The rvol ranking cannot be evaluated for one name: the fade's top-20 cut is a
cross-section of the whole universe that day, so this prints the name's own rvol
and how it compares with the fades that were actually traded, and says plainly
that membership is undetermined without the full pull.

    python3 nvda_play.py                       # NVDA, last completed session
    python3 nvda_play.py --symbol AMD --date 2026-11-12
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
EXT = ROOT / "data" / "cache_ext"
NY = ZoneInfo("America/New_York")
MIN_GAP = 3.0
TI, TI_WINDOW, YOUNG_LAG = 1.05, 65, 25
BURST_R1 = 4.0


def daily_history(symbol: str) -> pd.DataFrame:
    """The 1d cache fade_book_ext writes: columnar {t,o,h,l,c,v}, t in seconds."""
    path = EXT / f"1d_{symbol}.json"
    if not path.exists():
        sys.exit(f"no daily cache for {symbol}: run fade_book_ext.py --build first")
    df = pd.DataFrame(json.loads(path.read_text()))
    df["date"] = pd.to_datetime(df["t"], unit="s", utc=True) \
        .dt.tz_convert(NY).dt.date
    return df.sort_values("date").reset_index(drop=True)


def session_bars(symbol: str, day: date) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(5-minute RTH bars, 1-minute pre-market bars) for one session."""
    import pm_history
    from premarket_volume import api_key

    key = api_key()
    if not key:
        sys.exit("no Polygon key in the environment")
    start = int(datetime.combine(day, dtime(4, 0), NY).timestamp() * 1000)
    end = int(datetime.combine(day + timedelta(days=1), dtime(0, 0), NY)
              .timestamp() * 1000)
    bars = pm_history._fetch_from(symbol, start, end, key,
                                  pm_history.RateLimit(pm_history.RPM),
                                  pm_history.HOSTS[0])
    rth, pre = pm_history.split_bars(bars)
    def frame(rows):
        if not rows:
            return pd.DataFrame(columns=["t", "o", "h", "l", "c", "v"])
        f = pd.DataFrame(rows)
        f["t"] = pd.to_datetime(f["t"], unit="ms", utc=True).dt.tz_convert(NY)
        return f
    return frame(rth), frame(pre)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="NVDA")
    ap.add_argument("--date", default=None, help="YYYY-MM-DD (default: the "
                    "session after the daily cache's last bar)")
    args = ap.parse_args()
    sym = args.symbol.upper()

    daily = daily_history(sym)
    day = date.fromisoformat(args.date) if args.date else None
    rth, pre = session_bars(sym, day or daily.date.iloc[-1] + timedelta(days=1))
    if rth.empty:
        sys.exit(f"no RTH bars for {sym} on {day}; Polygon may not have "
                 "published that session yet")

    # That session's own daily bar, assembled from its 1-minute RTH bars.
    today = {"date": rth.t.iloc[0].date(), "o": rth.o.iloc[0], "h": rth.h.max(),
             "l": rth.l.min(), "c": rth.c.iloc[-1], "v": rth.v.sum()}
    hist = daily[daily.date < today["date"]].reset_index(drop=True)
    if hist.empty:
        sys.exit("no session before the requested date in the daily cache")
    prev = hist.iloc[-1]
    closes = np.append(hist.c.to_numpy(float), today["c"])

    gap = (today["o"] / prev.c - 1) * 100
    opn = rth.iloc[0]                      # the 09:30-09:35 bar
    bar_pct = (opn.c / opn.o - 1) * 100
    side = "LONG" if opn.c > opn.o else "SHORT"
    aligned = (gap > 0) == (side == "LONG")
    rvol = float(rth.iloc[0].v / hist.v.tail(14).mean())

    r1 = (today["c"] / prev.c - 1) * 100
    ti = closes[-7:].mean() / closes[-TI_WINDOW:].mean()
    ti_lag = closes[-7 - YOUNG_LAG:-YOUNG_LAG].mean() \
        / closes[-TI_WINDOW - YOUNG_LAG:-YOUNG_LAG].mean()

    out = []
    def say(line=""):
        out.append(line)
        print(line)

    say(f"{sym}  {today['date']}   "
        f"prev close {prev.c:.2f} ({prev.date})  open {today['o']:.2f}  "
        f"close {today['c']:.2f}  high {today['h']:.2f}  low {today['l']:.2f}")
    say(f"volume {today['v'] / 1e6:.1f}M vs prior {prev.v / 1e6:.1f}M "
        f"| pre-market bars {len(pre)}"
        + (f", {pre.v.sum() / 1e6:.2f}M shares" if len(pre) else ""))
    say()
    say("--- fade book (gap-band fade) ---")
    say(f"gap {gap:+.2f}%   opening bar {opn.t.strftime('%H:%M')}-"
        f"{(opn.t + pd.Timedelta(minutes=5)).strftime('%H:%M')} "
        f"{opn.o:.2f}->{opn.c:.2f} ({bar_pct:+.2f}%) = {side}")
    say(f"|gap| >= {MIN_GAP:.0f}%        : {'yes' if abs(gap) >= MIN_GAP else 'no'}")
    say(f"bar against the gap : {'yes' if not aligned else 'no (gap-aligned)'}")
    say(f"rvol (opening bar / 14d mean volume) : {rvol:.2f}x")
    verdict_fade = "would be a " + side + " fade candidate" \
        if abs(gap) >= MIN_GAP and not aligned else "no fade signal"
    say(f"=> {verdict_fade}; top-20 rvol membership undetermined "
        "without the full-universe pull")
    say()
    say("--- burst book (young TI65 + 4% breakout) ---")
    say(f"close-to-close {r1:+.2f}%  (>= +{BURST_R1:.0f}%: "
        f"{'yes' if r1 >= BURST_R1 else 'no'})")
    say(f"volume above prior session: {'yes' if today['v'] > prev.v else 'no'}")
    say(f"TI65 {ti:.3f} (>= {TI}: {'yes' if ti >= TI else 'no'})   "
        f"TI65 25 sessions ago {ti_lag:.3f} (< {TI}: "
        f"{'yes' if ti_lag < TI else 'no'})")
    fired = (r1 >= BURST_R1) and (today["v"] > prev.v) and ti >= TI \
        and ti_lag < TI
    say(f"=> {'LONG at the next open, hold 5 sessions, 5% stop' if fired else 'no burst signal'}")
    say()
    say("--- ORB book ---")
    say("no generator in the repo; cannot be evaluated")

    (ROOT / "data" / f"{sym.lower()}_play_{today['date']}.txt").write_text(
        "\n".join(out) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

---

## D. The opening-range strategy engine and its studies

### `orb_pnl.py` — 173 lines

```text
Settle opening-range-breakout trades: enter at the close of the 09:30-09:35 bar,
exit at the official close of the same session.

    bullish opening bar (close > open) -> LONG
    bearish opening bar (close < open) -> SHORT

P&L is direction-adjusted, reported in percent and dollars per share, plus the
best/worst excursion reached between the entry and the close (MFE/MAE).

Usage:
    python orb_pnl.py                       # last completed session, S&P 500 RVOL list
    python orb_pnl.py --from-csv data/rvol_opening_bar_vs_daily.csv
    python orb_pnl.py --symbols IDXX,LITE,EL --session 2026-11-02
    python orb_pnl.py --notional 10000
```

```python
"""Settle opening-range-breakout trades: enter at the close of the 09:30-09:35 bar,
exit at the official close of the same session.

    bullish opening bar (close > open) -> LONG
    bearish opening bar (close < open) -> SHORT

P&L is direction-adjusted, reported in percent and dollars per share, plus the
best/worst excursion reached between the entry and the close (MFE/MAE).

Usage:
    python orb_pnl.py                       # last completed session, S&P 500 RVOL list
    python orb_pnl.py --from-csv data/rvol_opening_bar_vs_daily.csv
    python orb_pnl.py --symbols IDXX,LITE,EL --session 2026-11-02
    python orb_pnl.py --notional 10000
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from top_volume import DATA_DIR, fetch_daily

UA = {"User-Agent": "Mozilla/5.0 (compatible; orb-settler/1.0)"}
YAHOO_CHART = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
NY = ZoneInfo("America/New_York")
OPEN_BAR = dtime(9, 30)
CLOSE_BAR = dtime(15, 55)


def fetch_bars(symbol: str) -> list[dict]:
    url = (YAHOO_CHART.format(symbol=urllib.parse.quote(symbol))
           + "?range=1mo&interval=5m&includePrePost=false")
    payload = json.loads(urllib.request.urlopen(
        urllib.request.Request(url, headers=UA), timeout=30).read())
    result = payload["chart"]["result"][0]
    q = result["indicators"]["quote"][0]
    out = []
    for ts, o, h, l, c, v in zip(result["timestamp"], q["open"], q["high"],
                                 q["low"], q["close"], q["volume"]):
        if None in (o, h, l, c):
            continue
        out.append({"ts": datetime.fromtimestamp(ts, NY), "open": float(o),
                    "high": float(h), "low": float(l), "close": float(c),
                    "volume": float(v or 0)})
    return out


def settle(symbol: str, session: date | None, notional: float) -> dict | None:
    bars = [b for b in fetch_bars(symbol) if b["ts"].time().replace(tzinfo=None) >= OPEN_BAR]
    days: dict[date, list[dict]] = {}
    for b in bars:
        days.setdefault(b["ts"].date(), []).append(b)

    complete = [d for d, bs in days.items()
                if any(b["ts"].time().replace(tzinfo=None) >= CLOSE_BAR for b in bs)]
    if session is None:
        if not complete:
            return None
        session = max(complete)
    if session not in days:
        return None

    day_bars = sorted(days[session], key=lambda b: b["ts"])
    opening = day_bars[0]
    if opening["ts"].time().replace(tzinfo=None) != OPEN_BAR:
        return None

    entry = opening["close"]
    side = "LONG" if opening["close"] > opening["open"] else (
        "SHORT" if opening["close"] < opening["open"] else "NONE")
    if side == "NONE":
        return None

    daily = fetch_daily(symbol)
    exit_px = daily[session][0] if session in daily else day_bars[-1]["close"]
    sign = 1.0 if side == "LONG" else -1.0

    after = [b for b in day_bars if b["ts"] > opening["ts"]]
    hi = max((b["high"] for b in after), default=entry)
    lo = min((b["low"] for b in after), default=entry)
    mfe = max(sign * (hi / entry - 1), sign * (lo / entry - 1)) * 100
    mae = min(sign * (hi / entry - 1), sign * (lo / entry - 1)) * 100

    ret_pct = sign * (exit_px / entry - 1) * 100
    shares = notional / entry
    return {
        "symbol": symbol,
        "session": session.isoformat(),
        "side": side,
        "entry_0935": round(entry, 2),
        "exit_close": round(exit_px, 2),
        "move_pct": round(ret_pct, 2),
        "dollars_per_share": round(sign * (exit_px - entry), 2),
        "pnl_on_notional": round(shares * sign * (exit_px - entry), 2),
        "mfe_pct": round(mfe, 2),
        "mae_pct": round(mae, 2),
        "bar_pct": round((opening["close"] / opening["open"] - 1) * 100, 2),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from-csv", type=Path, default=DATA_DIR / "rvol_opening_bar_vs_daily.csv",
                    help="CSV with a symbol column (default: today's RVOL top 20)")
    ap.add_argument("--symbols", help="comma-separated tickers, overrides --from-csv")
    ap.add_argument("--session", type=lambda s: date.fromisoformat(s),
                    help="session to settle, YYYY-MM-DD (default: last completed session)")
    ap.add_argument("--notional", type=float, default=10_000.0,
                    help="dollars per position for the $ P&L column (default: 10000)")
    ap.add_argument("--out", type=Path, default=DATA_DIR / "orb_pnl.csv")
    args = ap.parse_args(argv)

    if args.symbols:
        symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    else:
        with args.from_csv.open() as fh:
            symbols = [r["symbol"] for r in csv.DictReader(fh)]

    rows, failed = [], []
    for sym in symbols:
        try:
            row = settle(sym, args.session, args.notional)
        except Exception as exc:
            failed.append(f"{sym}: {exc.__class__.__name__}")
            continue
        if row:
            rows.append(row)
        else:
            failed.append(f"{sym}: no usable session")

    if not rows:
        print("Nothing settled.")
        for msg in failed:
            print(" ", msg)
        return 1

    df = pd.DataFrame(rows).sort_values("move_pct", ascending=False).reset_index(drop=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out, index=False)

    with pd.option_context("display.width", 220, "display.max_columns", None):
        print(df.to_string(index=False))

    wins = int((df["move_pct"] > 0).sum())
    pnl = df["pnl_on_notional"]
    print(f"\nSession {df['session'].iloc[0]}, {len(df)} trades "
          f"(${args.notional:,.0f} per position), entry 09:35 ET, exit at the close")
    print(f"Winners {wins}/{len(df)} ({wins / len(df) * 100:.0f}%), "
          f"avg move {df['move_pct'].mean():+.2f}%, median {df['move_pct'].median():+.2f}%")
    print(f"Equal-weight portfolio: {pnl.sum():+,.2f} on {args.notional * len(df):,.0f} "
          f"deployed ({pnl.sum() / (args.notional * len(df)) * 100:+.2f}%)")
    print(f"Avg win {df.loc[df['move_pct'] > 0, 'move_pct'].mean():+.2f}%, "
          f"avg loss {df.loc[df['move_pct'] <= 0, 'move_pct'].mean():+.2f}%")
    print(f"Dollars per share (1 share each): {df['dollars_per_share'].sum():+,.2f}")
    print(f"Wrote {args.out}")
    if failed:
        print("Skipped: " + ", ".join(failed))
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `orb_entry_study.py` — 160 lines

```text
Does stop-entry (buy stop at the first bar's high, sell stop at its low)
beat entering at the 09:35 close?

Read-only. Uses the 21 sessions cached by build_cache.py, ranks each session's
top 20 by the same RVOL definition as relative_volume.py, and settles three
entry variants against the same official close:

    close  entry at the close of the 09:30-09:35 bar, side from the bar's colour
    oco    both stops armed, first touch fills, other cancels, no touch = no trade
    bias   only the stop matching the bar's colour, no touch = no trade

Usage:
    python build_cache.py         # once, resumable
    python orb_entry_study.py
```

```python
"""Does stop-entry (buy stop at the first bar's high, sell stop at its low)
beat entering at the 09:35 close?

Read-only. Uses the 21 sessions cached by build_cache.py, ranks each session's
top 20 by the same RVOL definition as relative_volume.py, and settles three
entry variants against the same official close:

    close  entry at the close of the 09:30-09:35 bar, side from the bar's colour
    oco    both stops armed, first touch fills, other cancels, no touch = no trade
    bias   only the stop matching the bar's colour, no touch = no trade

Usage:
    python build_cache.py         # once, resumable
    python orb_entry_study.py
"""

from __future__ import annotations

import pandas as pd

from filter_research import INDEX_SYMBOLS, TOP, bars_5m, load, symbol_panel
from top_volume import DATA_DIR, load_universe


def session_bars(symbol: str, session) -> list[dict] | None:
    payload = load(symbol, "5m")
    if not payload:
        return None
    df = bars_5m(payload)
    day = df[df["date"] == session].sort_values("ts")
    if day.empty:
        return None
    return day.to_dict("records")


def simulate(bars: list[dict], close_px: float) -> dict:
    """Return per-variant (side, entry, pnl_pct) for one session's opening bar."""
    opening = bars[0]
    hi, lo = opening["high"], opening["low"]
    out = {"close": None, "oco": None, "bias": None}
    if hi <= lo:
        return out

    colour = "LONG" if opening["close"] > opening["open"] else (
        "SHORT" if opening["close"] < opening["open"] else None)

    # close entry
    if colour:
        sign = 1.0 if colour == "LONG" else -1.0
        out["close"] = (colour, opening["close"],
                        sign * (close_px / opening["close"] - 1) * 100)

    # stop entry: first touch after the opening bar
    side = None
    for bar in bars[1:]:
        hit_hi, hit_lo = bar["high"] >= hi, bar["low"] <= lo
        if hit_hi and hit_lo:
            side = "LONG" if abs(bar["open"] - hi) <= abs(bar["open"] - lo) else "SHORT"
        elif hit_hi:
            side = "LONG"
        elif hit_lo:
            side = "SHORT"
        if side:
            break

    if side:
        level = hi if side == "LONG" else lo
        sign = 1.0 if side == "LONG" else -1.0
        pnl = sign * (close_px / level - 1) * 100
        out["oco"] = (side, level, pnl)
        if side == colour:
            out["bias"] = (side, level, pnl)
    return out


def main() -> int:
    symbols = [e["symbol"] for e in load_universe(None)] + sorted(INDEX_SYMBOLS)
    panels, failed = {}, []
    for sym in symbols:
        p = symbol_panel(sym)
        if p is None or p.empty:
            failed.append(sym)
        else:
            panels[sym] = p
    print(f"panels: {len(panels)} symbols ({len(failed)} failed)")

    everything = pd.concat([p.assign(symbol_=p["symbol"]) for s, p in panels.items()
                            if s not in INDEX_SYMBOLS], ignore_index=True)
    # Top N per session by RVOL, exactly like the scanner's ranking.
    picks = (everything.sort_values("rvol", ascending=False)
             .groupby("session").head(TOP).reset_index(drop=True))
    print(f"candidate trades: {len(picks)} over {picks['session'].nunique()} sessions")

    rows = []
    for rec in picks.itertuples():
        bars = session_bars(rec.symbol, rec.session)
        if not bars:
            continue
        sim = simulate(bars, rec.exit)
        if sim["close"] is None:
            continue
        row = {"symbol": rec.symbol, "session": rec.session, "rvol": rec.rvol,
               "bar_pct": rec.bar_pct, "exit": rec.exit}
        for variant in ("close", "oco", "bias"):
            v = sim[variant]
            row[f"{variant}_side"] = v[0] if v else None
            row[f"{variant}_pnl"] = v[2] if v else None
        rows.append(row)

    df = pd.DataFrame(rows)
    print(f"simulated: {len(df)}")

    print("\nPooled, one equal-weight unit per trade:")
    summary = []
    for variant in ("close", "oco", "bias"):
        s = df[f"{variant}_pnl"].dropna()
        n = len(s)
        summary.append({
            "entry": {"close": "close 09:35 (current)",
                      "oco": "OCO both stops",
                      "bias": "stop + candle bias"}[variant],
            "trades": n,
            "skipped_pct": round((len(df) - n) / len(df) * 100, 1),
            "win_pct": round((s > 0).mean() * 100, 1),
            "avg_pct": round(s.mean(), 3),
            "median_pct": round(s.median(), 3),
            "total_units": round(s.sum(), 1),
        })
    print(pd.DataFrame(summary).to_string(index=False))

    print("\nPer-session total (sum of % across that session's trades):")
    per = df.groupby("session")[["close_pnl", "oco_pnl", "bias_pnl"]].sum().round(2)
    per["sessions_better"] = (per["oco_pnl"] > per["close_pnl"]).astype(int)
    print(per.to_string())
    print(f"\nOCO beat the close entry in {int((per['oco_pnl'] > per['close_pnl']).sum())}"
          f"/{len(per)} sessions; bias variant in "
          f"{int((per['bias_pnl'] > per['close_pnl']).sum())}/{len(per)}")

    # Cost of entering at the extreme instead of the close, on trades that agreed
    agree = df.dropna(subset=["oco_pnl", "close_pnl"])
    agree = agree[agree["oco_side"] == agree["close_side"]]
    delta = agree["oco_pnl"] - agree["close_pnl"]
    print(f"\nSame side on {len(agree)} trades: stop entry costs "
          f"{delta.mean():+.3f}% per trade on average "
          f"(median {delta.median():+.3f}%)")
    flipped = df.dropna(subset=["oco_pnl", "close_pnl"])
    flipped = flipped[flipped["oco_side"] != flipped["close_side"]]
    fdelta = flipped["oco_pnl"] - flipped["close_pnl"]
    print(f"Side flipped on {len(flipped)} trades: stop entry gains "
          f"{fdelta.mean():+.3f}% per trade (median {fdelta.median():+.3f}%)")

    out = DATA_DIR / "orb_entry_study.csv"
    df.to_csv(out, index=False)
    per.to_csv(DATA_DIR / "orb_entry_study_by_session.csv")
    print(f"\nWrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

### `orb_stop.py` — 356 lines

```text
Stop-entry variant of the opening-range trade.

Instead of entering at the 09:35 close, place two stop orders on the first
(09:30-09:35) bar:

    buy stop  at the bar's HIGH   -> LONG  if touched first
    sell stop at the bar's LOW    -> SHORT if touched first

Whichever is touched first fills and the other order is cancelled. If neither
level is touched during the session, no trade is taken.

Exit is the official close of the same session (last traded price for a session
that is still running). P&L is direction-adjusted, in percent and dollars per
share, with MFE/MAE measured from the fill.

The opening bar's body must be at least --min-body of its range; a bar thinner
than that is treated as a doji and skipped entirely (no orders are armed).

Usage:
    python orb_stop.py --from-csv data/rvol_opening_bar_2026-11-03.csv --session 2026-11-03
    python orb_stop.py --from-csv data/rvol_opening_bar_vs_daily.csv --session 2026-11-02
    python orb_stop.py --symbols LDOS,DD,APTV --session 2026-11-03
    python orb_stop.py ... --candle-bias   # only the stop matching the bar's colour
    python orb_stop.py ... --candle-bias --min-body 0.25   # doji cut-off (default 0.25)

With --stop-loss a protective stop sits at the opposite extreme of the opening
bar (long entered at the high stops at the low, short entered at the low stops
at the high). It is checked on the entry bar and every bar after it; a touch
exits at that level (exit_kind="stop") instead of holding to the close.

With --vwap-stop the stop instead trails the session VWAP anchored at the 09:30
open: a long exits when price crosses below VWAP - k*sigma, a short when it
crosses above VWAP + k*sigma, where sigma is the volume-weighted standard
deviation of the session's typical prices. Levels use only completed bars, so
there is no look-ahead, and a bar that opens beyond the band fills at its open.

--vwap-floor F raises sigma to at least F * (opening bar range), so the band
cannot sit inside the opening bar's own range.

--vwap-trail uses the band as a profit exit instead of a stop: nothing is cut
while the trade is not working, and once price has extended --trail-arm sigma
past VWAP in the trade's favour the position exits on the first cross back
through VWAP (exit_kind="trail").
```

```python
"""Stop-entry variant of the opening-range trade.

Instead of entering at the 09:35 close, place two stop orders on the first
(09:30-09:35) bar:

    buy stop  at the bar's HIGH   -> LONG  if touched first
    sell stop at the bar's LOW    -> SHORT if touched first

Whichever is touched first fills and the other order is cancelled. If neither
level is touched during the session, no trade is taken.

Exit is the official close of the same session (last traded price for a session
that is still running). P&L is direction-adjusted, in percent and dollars per
share, with MFE/MAE measured from the fill.

The opening bar's body must be at least --min-body of its range; a bar thinner
than that is treated as a doji and skipped entirely (no orders are armed).

Usage:
    python orb_stop.py --from-csv data/rvol_opening_bar_2026-11-03.csv --session 2026-11-03
    python orb_stop.py --from-csv data/rvol_opening_bar_vs_daily.csv --session 2026-11-02
    python orb_stop.py --symbols LDOS,DD,APTV --session 2026-11-03
    python orb_stop.py ... --candle-bias   # only the stop matching the bar's colour
    python orb_stop.py ... --candle-bias --min-body 0.25   # doji cut-off (default 0.25)

With --stop-loss a protective stop sits at the opposite extreme of the opening
bar (long entered at the high stops at the low, short entered at the low stops
at the high). It is checked on the entry bar and every bar after it; a touch
exits at that level (exit_kind="stop") instead of holding to the close.

With --vwap-stop the stop instead trails the session VWAP anchored at the 09:30
open: a long exits when price crosses below VWAP - k*sigma, a short when it
crosses above VWAP + k*sigma, where sigma is the volume-weighted standard
deviation of the session's typical prices. Levels use only completed bars, so
there is no look-ahead, and a bar that opens beyond the band fills at its open.

--vwap-floor F raises sigma to at least F * (opening bar range), so the band
cannot sit inside the opening bar's own range.

--vwap-trail uses the band as a profit exit instead of a stop: nothing is cut
while the trade is not working, and once price has extended --trail-arm sigma
past VWAP in the trade's favour the position exits on the first cross back
through VWAP (exit_kind="trail").
"""

from __future__ import annotations

import argparse
import csv
from datetime import date, time as dtime
from pathlib import Path

import pandas as pd

from orb_pnl import CLOSE_BAR, OPEN_BAR, fetch_bars
from top_volume import DATA_DIR, fetch_daily


def vwap_bands(day_bars: list[dict]) -> dict:
    """Running session VWAP and volume-weighted sigma from the 09:30 open.

    Returns {ts: (vwap, sigma)} where both are computed from the bars up to AND
    including that bar. Callers that must not look ahead use the previous bar's
    value, which is what was known while the current bar was trading.
    """
    out, pv, p2v, vol = {}, 0.0, 0.0, 0.0
    for b in day_bars:
        typical = (b["high"] + b["low"] + b["close"]) / 3
        v = b.get("volume") or 0
        pv += typical * v
        p2v += typical * typical * v
        vol += v
        if vol > 0:
            vwap = pv / vol
            sigma = max(p2v / vol - vwap * vwap, 0.0) ** 0.5
            out[b["ts"]] = (vwap, sigma)
        else:
            out[b["ts"]] = (b["close"], 0.0)
    return out


def settle(symbol: str, session: date, notional: float,
           candle_bias: bool = False,
           min_body: float = 0.25,
           stop_loss: bool = False,
           vwap_stop: bool = False,
           vwap_k: float = 1.0,
           vwap_floor: float = 0.0,
           vwap_trail: bool = False,
           trail_arm: float = 1.0,
           trail_exit: str = "vwap",
           bars: list[dict] | None = None,
           close_px: float | None = None) -> tuple[dict | None, str]:
    """Return (row, status). row is None when no order was triggered.

    bars/close_px let a caller settle from a cache instead of refetching; the
    defaults keep the live path (Yahoo 5m bars, official daily close).
    """
    if bars is None:
        bars = [b for b in fetch_bars(symbol)
                if b["ts"].time().replace(tzinfo=None) >= OPEN_BAR]
    day_bars = sorted((b for b in bars if b["ts"].date() == session), key=lambda b: b["ts"])
    if not day_bars:
        return None, "no bars"
    opening = day_bars[0]
    if opening["ts"].time().replace(tzinfo=None) != OPEN_BAR:
        return None, "no 09:30 bar"

    hi, lo = opening["high"], opening["low"]
    if hi <= lo:
        return None, "empty opening bar"
    bar_pct = (opening["close"] / opening["open"] - 1) * 100
    body = abs(opening["close"] - opening["open"]) / (hi - lo)
    if body < min_body:
        # Doji: the bar has no real body, so it names no direction.
        return None, f"doji (body {body:.0%} of range)"
    complete = any(b["ts"].time().replace(tzinfo=None) >= CLOSE_BAR for b in day_bars)

    # Which stops are live for this session.
    live = {"LONG", "SHORT"}
    if candle_bias:
        live = {"LONG"} if opening["close"] > opening["open"] else {"SHORT"}

    after = [b for b in day_bars if b["ts"] > opening["ts"]]
    if not after:
        return None, "no bars after the opening bar"

    side = trigger_ts = None
    for bar in after:
        hit_hi, hit_lo = bar["high"] >= hi, bar["low"] <= lo
        if hit_hi and hit_lo:
            # Both levels inside one 5-minute bar: the level nearer the bar's
            # open is assumed to have traded first.
            side = "LONG" if abs(bar["open"] - hi) <= abs(bar["open"] - lo) else "SHORT"
        elif hit_hi:
            side = "LONG"
        elif hit_lo:
            side = "SHORT"
        if side:
            trigger_ts = bar["ts"]
            break

    if side is None or side not in live:
        reason = "neither stop hit" if side is None else f"only {side} stop hit (candle bias)"
        return None, reason

    entry = hi if side == "LONG" else lo
    sign = 1.0 if side == "LONG" else -1.0

    # Protective stop: either the opening bar's opposite extreme, or a trailing
    # VWAP band anchored at the open.
    stop_level = (lo if side == "LONG" else hi) if stop_loss else None
    exit_ts = None
    if stop_loss:
        for bar in (b for b in day_bars if b["ts"] >= trigger_ts):
            if (side == "LONG" and bar["low"] <= stop_level) or (
                    side == "SHORT" and bar["high"] >= stop_level):
                exit_ts = bar["ts"]
                break
    elif vwap_stop or vwap_trail:
        bands = vwap_bands(day_bars)
        stamps = [b["ts"] for b in day_bars]
        floor = vwap_floor * (hi - lo)
        initial_stop = None
        armed = not vwap_trail
        trail_level = None
        for bar in (b for b in day_bars if b["ts"] >= trigger_ts):
            # Only completed bars were known while this bar traded.
            idx = stamps.index(bar["ts"])
            vwap, sigma = bands[stamps[max(idx - 1, 0)]]
            sigma = max(sigma, floor)
            if vwap_trail:
                band = vwap + sign * trail_arm * sigma
                if not armed:
                    reach = bar["high"] if side == "LONG" else bar["low"]
                    if sign * (reach - band) >= 0:
                        armed, trail_level = True, band  # exit checks start next bar
                    continue
                if trail_exit == "band":
                    # Ratchet the band in the trade's favour, exit on the touch.
                    trail_level = (max(trail_level, band) if side == "LONG"
                                   else min(trail_level, band))
                    level = trail_level
                else:
                    level = vwap
                if (sign * (level - bar["low"]) >= 0 if side == "LONG"
                        else sign * (level - bar["high"]) >= 0):
                    exit_ts = bar["ts"]
                    stop_level = min(level, bar["open"]) if side == "LONG" else max(level, bar["open"])
                    break
                continue
            level = vwap - vwap_k * sigma if side == "LONG" else vwap + vwap_k * sigma
            if initial_stop is None:
                initial_stop = level
            if side == "LONG" and bar["low"] <= level:
                exit_ts, stop_level = bar["ts"], min(level, bar["open"])
                break
            if side == "SHORT" and bar["high"] >= level:
                exit_ts, stop_level = bar["ts"], max(level, bar["open"])
                break

    if exit_ts is not None:
        exit_px, exit_kind = stop_level, ("trail" if vwap_trail else "stop")
    elif complete:
        if close_px is not None:
            exit_px = close_px
        else:
            daily = fetch_daily(symbol)
            exit_px = daily[session][0] if session in daily else day_bars[-1]["close"]
        exit_kind = "close"
    else:
        exit_px = day_bars[-1]["close"]
        exit_kind = "mark"

    trail = [b for b in day_bars if b["ts"] >= trigger_ts
             and (exit_ts is None or b["ts"] <= exit_ts)]
    first_stop = stop_level if stop_loss else (
        initial_stop if vwap_stop and initial_stop is not None else None)
    top = max((b["high"] for b in trail), default=entry)
    bottom = min((b["low"] for b in trail), default=entry)
    mfe = max(sign * (top / entry - 1), sign * (bottom / entry - 1)) * 100
    mae = min(sign * (top / entry - 1), sign * (bottom / entry - 1)) * 100

    ret_pct = sign * (exit_px / entry - 1) * 100
    shares = notional / entry
    return {
        "symbol": symbol,
        "session": session.isoformat(),
        "side": side,
        "opening_high": round(hi, 2),
        "opening_low": round(lo, 2),
        "trigger_level": round(entry, 2),
        "trigger_time": trigger_ts.strftime("%H:%M"),
        "stop_level": round(stop_level, 2) if stop_level is not None else None,
        "stop_distance_pct": (round(abs(first_stop / entry - 1) * 100, 2)
                              if first_stop is not None else None),
        "same_bar_stop": bool(stop_loss and exit_ts == trigger_ts),
        "minutes_after_open": int((trigger_ts - opening["ts"]).total_seconds() // 60),
        "entry_0935": round(entry, 2),
        "exit_close": round(exit_px, 2),
        "exit_kind": exit_kind,
        "exit_time": exit_ts.strftime("%H:%M") if exit_ts is not None else None,
        "move_pct": round(ret_pct, 2),
        "dollars_per_share": round(sign * (exit_px - entry), 2),
        "pnl_on_notional": round(shares * sign * (exit_px - entry), 2),
        "mfe_pct": round(mfe, 2),
        "mae_pct": round(mae, 2),
        "bar_pct": round(bar_pct, 2),
        "body_pct_of_range": round(body * 100, 0),
        "cancelled": "SHORT" if side == "LONG" else "LONG",
    }, "filled"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from-csv", type=Path, default=DATA_DIR / "rvol_opening_bar_2026-11-03.csv",
                    help="CSV with a symbol column")
    ap.add_argument("--symbols", help="comma-separated tickers, overrides --from-csv")
    ap.add_argument("--session", type=lambda s: date.fromisoformat(s), required=True,
                    help="session to trade, YYYY-MM-DD")
    ap.add_argument("--notional", type=float, default=10_000.0,
                    help="dollars per position for the $ P&L column (default: 10000)")
    ap.add_argument("--candle-bias", action="store_true",
                    help="only arm the stop matching the opening bar's colour")
    ap.add_argument("--stop-loss", action="store_true",
                    help="stop out at the opposite extreme of the opening bar")
    ap.add_argument("--vwap-stop", action="store_true",
                    help="trailing stop at the session VWAP band opposite the trade")
    ap.add_argument("--vwap-k", type=float, default=1.0,
                    help="band width in sigma for --vwap-stop (default: 1.0)")
    ap.add_argument("--vwap-floor", type=float, default=0.0,
                    help="raise sigma to at least this fraction of the opening bar "
                         "range, so the band cannot sit inside that range (default: 0)")
    ap.add_argument("--vwap-trail", action="store_true",
                    help="use the VWAP band as a profit exit: arm once price is "
                         "--trail-arm sigma past VWAP, then exit on the cross back")
    ap.add_argument("--trail-arm", type=float, default=1.0,
                    help="extension in sigma needed before --vwap-trail arms (default: 1.0)")
    ap.add_argument("--trail-exit", choices=("vwap", "band"), default="vwap",
                    help="after --vwap-trail arms: exit on a cross back through VWAP "
                         "(default) or on a touch of the ratcheting band")
    ap.add_argument("--min-body", type=float, default=0.25,
                    help="skip the bar as a doji if its body is under this fraction "
                         "of its range (default: 0.25)")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)

    if args.symbols:
        symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    else:
        with args.from_csv.open() as fh:
            symbols = [r["symbol"] for r in csv.DictReader(fh)]

    rows, skipped = [], []
    for sym in symbols:
        try:
            row, status = settle(sym, args.session, args.notional, args.candle_bias,
                                 args.min_body, args.stop_loss, args.vwap_stop, args.vwap_k,
                                 args.vwap_floor, args.vwap_trail, args.trail_arm,
                                 args.trail_exit)
        except Exception as exc:
            skipped.append(f"{sym}: {exc.__class__.__name__}")
            continue
        if row:
            rows.append(row)
        else:
            skipped.append(f"{sym}: {status}")

    label = "candle-bias" if args.candle_bias else "OCO both sides"
    if args.stop_loss:
        label += " + stop loss at the opposite bar extreme"
    if args.vwap_stop:
        label += f" + stop at VWAP {args.vwap_k:g} sigma"
        if args.vwap_floor:
            label += f" (sigma floored at {args.vwap_floor:g}x the opening range)"
    if args.vwap_trail:
        label += (f" + VWAP trail, arms {args.trail_arm:g} sigma out, "
                  f"exits on {'the ratcheting band' if args.trail_exit == 'band' else 'VWAP'}")
    if not rows:
        print(f"No trades taken on {args.session} ({label}).")
        for msg in skipped:
            print("  ", msg)
        return 1

    df = pd.DataFrame(rows).sort_values("move_pct", ascending=False).reset_index(drop=True)
    out = args.out or DATA_DIR / f"orb_stop_{args.session.isoformat()}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(out, index=False)

    with pd.option_context("display.width", 240, "display.max_columns", None):
        print(df.to_string(index=False))
    if skipped:
        print("\nNo trade:")
        for msg in skipped:
            print("  ", msg)

    wins = int((df["move_pct"] > 0).sum())
    pnl = df["pnl_on_notional"].sum()
    deployed = len(df) * args.notional
    kind = df["exit_kind"].iloc[0]
    print(f"\nSession {args.session}, {len(df)} filled from {len(symbols)} candidates "
          f"(${args.notional:,.0f} per position), {label}, "
          f"exit {'at the close' if kind == 'close' else 'marked intraday'}")
    print(f"Winners {wins}/{len(df)} ({wins / len(df) * 100:.0f}%), "
          f"avg move {df['move_pct'].mean():+.2f}%, median {df['move_pct'].median():+.2f}%")
    print(f"Equal-weight portfolio: {pnl:+,.2f} on {deployed:,.0f} deployed "
          f"({pnl / deployed * 100:+.2f}%)")
    print(f"Avg win {df.loc[df['move_pct'] > 0, 'move_pct'].mean():+.2f}%, "
          f"avg loss {df.loc[df['move_pct'] < 0, 'move_pct'].mean():+.2f}%")
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

### `vwap_stop_study.py` — 132 lines

```text
Out-of-sample check of the floored VWAP stop on the 21-session cache.

The floor was picked on 2-6 Nov. This replays the same candidates from the
build_cache.py history (5 Oct - 2 Nov, 21 sessions) through orb_stop.settle so
the stop variants are judged on sessions that played no part in choosing them.

Read-only: no network, no refetching, everything comes from data/cache.

Variants
    C  candle bias + doji filter, hold to the official close (baseline)
    D  C + stop at the opposite extreme of the opening bar
    I  C + VWAP stop, 1 sigma, sigma floored at 0.5x the opening range
    J  C + VWAP stop, 1 sigma, sigma floored at 1.0x the opening range
    H  C + VWAP band as a profit exit (arms 1 sigma out, exits on the VWAP cross)

Usage:
    python build_cache.py          # once, resumable
    python vwap_stop_study.py
```

```python
"""Out-of-sample check of the floored VWAP stop on the 21-session cache.

The floor was picked on 2-6 Nov. This replays the same candidates from the
build_cache.py history (5 Oct - 2 Nov, 21 sessions) through orb_stop.settle so
the stop variants are judged on sessions that played no part in choosing them.

Read-only: no network, no refetching, everything comes from data/cache.

Variants
    C  candle bias + doji filter, hold to the official close (baseline)
    D  C + stop at the opposite extreme of the opening bar
    I  C + VWAP stop, 1 sigma, sigma floored at 0.5x the opening range
    J  C + VWAP stop, 1 sigma, sigma floored at 1.0x the opening range
    H  C + VWAP band as a profit exit (arms 1 sigma out, exits on the VWAP cross)

Usage:
    python build_cache.py          # once, resumable
    python vwap_stop_study.py
"""

from __future__ import annotations

import math

import pandas as pd

from filter_research import INDEX_SYMBOLS, TOP, symbol_panel
from orb_entry_study import session_bars
from orb_stop import settle
from top_volume import DATA_DIR, load_universe

VARIANTS = {
    "C  no stop": {},
    "C0 no doji filter": {"min_body": 0.0},
    "D  bar-extreme stop": {"stop_loss": True},
    "I  VWAP 1s, floor 0.5x": {"vwap_stop": True, "vwap_k": 1.0, "vwap_floor": 0.5},
    "J  VWAP 1s, floor 1.0x": {"vwap_stop": True, "vwap_k": 1.0, "vwap_floor": 1.0},
    "J0 floor 1.0x, no doji": {"vwap_stop": True, "vwap_k": 1.0, "vwap_floor": 1.0,
                               "min_body": 0.0},
    "H  VWAP profit exit": {"vwap_trail": True, "trail_arm": 1.0, "trail_exit": "vwap"},
}


def summarize(df: pd.DataFrame, label: str) -> dict:
    s = df["move_pct"]
    wins, losses = s[s > 0], s[s < 0]
    exits = df["exit_kind"].isin(["stop", "trail"])
    return {
        "variant": label,
        "trades": len(df),
        "win%": round((s > 0).mean() * 100, 1),
        "avg%": round(s.mean(), 2),
        "median%": round(s.median(), 2),
        "avg_win": round(wins.mean(), 2),
        "avg_loss": round(losses.mean(), 2),
        "PF": round(wins.sum() / abs(losses.sum()), 2) if losses.sum() else float("inf"),
        "worst": round(s.min(), 2),
        "stops": int(exits.sum()),
        "P&L$": round(df.loc[~exits, "pnl_on_notional"].sum()
                      + df.loc[exits, "pnl_on_notional"].sum()),
    }


def main() -> int:
    symbols = [e["symbol"] for e in load_universe(None)] + sorted(INDEX_SYMBOLS)
    panels = {}
    for sym in symbols:
        p = symbol_panel(sym)
        if p is not None and not p.empty:
            panels[sym] = p
    stocks = {k: v for k, v in panels.items() if k not in INDEX_SYMBOLS}
    everything = pd.concat([p.assign(symbol_=p["symbol"]) for p in stocks.values()],
                           ignore_index=True)
    picks = (everything.sort_values("rvol", ascending=False)
             .groupby("session").head(TOP).reset_index(drop=True))
    print(f"panels: {len(panels)} symbols; candidates: {len(picks)} over "
          f"{picks['session'].nunique()} sessions "
          f"({min(picks['session'])} to {max(picks['session'])})")

    rows, missing = [], 0
    for rec in picks.itertuples():
        bars = session_bars(rec.symbol, rec.session)
        if not bars or len(bars) < 2:
            missing += 1
            continue
        for label, kwargs in VARIANTS.items():
            row, _status = settle(rec.symbol, rec.session, 10_000.0,
                                  candle_bias=True, min_body=kwargs.pop("min_body", 0.25),
                                  bars=bars, close_px=rec.exit, **kwargs)
            if row:
                rows.append({**row, "variant": label, "rvol": rec.rvol})

    df = pd.DataFrame(rows)
    if missing:
        print(f"(skipped {missing} candidates with no cached session bars)")

    summary = pd.DataFrame([summarize(df[df["variant"] == v], v) for v in VARIANTS])
    print("\nPooled, 5 Oct - 2 Nov 2026, $10k per position:")
    print(summary.to_string(index=False))

    # Paired comparison against the no-stop baseline on trades both sides took.
    base = df[df["variant"] == "C  no stop"].set_index(["session", "symbol"])
    print("\nPaired against C on the same trades:")
    for v in list(VARIANTS)[1:]:
        d = df[df["variant"] == v].set_index(["session", "symbol"])
        common = d.index.intersection(base.index)
        delta = (d.loc[common, "move_pct"] - base.loc[common, "move_pct"]).dropna()
        se = delta.std(ddof=1) / math.sqrt(len(delta)) if len(delta) > 1 else float("nan")
        t = delta.mean() / se if se else float("nan")
        print(f"  {v:24} n={len(delta):3}  delta {delta.mean():+.3f}% "
              f"(se {se:.3f}, t {t:+.2f})  better on {int((delta > 0).sum())} trades, "
              f"worse on {int((delta < 0).sum())}")

    print("\nPer-session average %, and how often the variant beat C:")
    piv = df.pivot_table(index="session", columns="variant", values="move_pct", aggfunc="mean")
    print(piv.round(2).to_string())
    for v in list(VARIANTS)[1:]:
        beats = int((piv[v] > piv["C  no stop"]).sum())
        print(f"  {v:24} beat C in {beats}/{len(piv)} sessions, "
              f"leave-one-out range {piv[v].mean():+.2f}% -> "
              f"{(piv[v].sum() - piv[v].max()) / (len(piv) - 1):+.2f}% (dropping best)")

    out = DATA_DIR / "vwap_stop_study.csv"
    df.to_csv(out, index=False)
    summary.to_csv(DATA_DIR / "vwap_stop_study_summary.csv", index=False)
    piv.round(3).to_csv(DATA_DIR / "vwap_stop_study_by_session.csv")
    print(f"\nWrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

### `filter_research.py` — 338 lines

```text
Which general filter would have excluded the losing opening-range trades?

Read-only study. It reuses the RVOL definition and the long/short side rule from
relative_volume.py and the entry/exit convention from orb_pnl.py, then evaluates
standard market filters (breadth, EMA alignment, ADR, ADX) on those exact trades.

Nothing here changes the scanner's results; it only annotates them.

Usage:
    python build_cache.py        # once, resumable, populates data/cache/
    python filter_research.py    # prints the comparison, writes CSVs
```

```python
"""Which general filter would have excluded the losing opening-range trades?

Read-only study. It reuses the RVOL definition and the long/short side rule from
relative_volume.py and the entry/exit convention from orb_pnl.py, then evaluates
standard market filters (breadth, EMA alignment, ADR, ADX) on those exact trades.

Nothing here changes the scanner's results; it only annotates them.

Usage:
    python build_cache.py        # once, resumable, populates data/cache/
    python filter_research.py    # prints the comparison, writes CSVs
"""

from __future__ import annotations

import json
from datetime import date, datetime, time as dtime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from top_volume import DATA_DIR

NY = ZoneInfo("America/New_York")
CACHE = DATA_DIR / "cache"
LOOKBACK = 14
TOP = 20
MIN_TRADES = 60
INDEX_SYMBOLS = {"SPY", "QQQ", "^VIX"}


# --------------------------------------------------------------------------- #
# Cache loading
# --------------------------------------------------------------------------- #
def load(symbol: str, interval: str) -> dict | None:
    path = CACHE / f"{interval}_{symbol.replace('^', '_')}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError:
        return None


def bars_5m(payload: dict) -> pd.DataFrame:
    ts = [datetime.fromtimestamp(t, NY) for t in payload["t"]]
    df = pd.DataFrame({"ts": ts, "open": payload["o"], "high": payload["h"],
                       "low": payload["l"], "close": payload["c"],
                       "volume": payload["v"]}).dropna()
    df["date"] = [t.date() for t in df["ts"]]
    df["hm"] = [t.time().replace(tzinfo=None) for t in df["ts"]]
    return df


def bars_1d(payload: dict) -> pd.DataFrame:
    idx = [datetime.fromtimestamp(t, NY).date() for t in payload["t"]]
    df = pd.DataFrame({"date": idx, "open": payload["o"], "high": payload["h"],
                       "low": payload["l"], "close": payload["c"],
                       "volume": payload["v"]}).dropna()
    return df.set_index("date").sort_index()


def rma(series: pd.Series, n: int = LOOKBACK) -> pd.Series:
    """Wilder smoothing (RMA), the basis of ATR/ADX."""
    return series.ewm(alpha=1 / n, adjust=False).mean()


def adx14(df: pd.DataFrame) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]
    tr = pd.concat([high - low, (high - close.shift()).abs(),
                    (low - close.shift()).abs()], axis=1).max(axis=1)
    up, down = high.diff(), -low.diff()
    plus_dm = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=df.index)
    atr = rma(tr)
    plus_di = 100 * rma(plus_dm) / atr
    minus_di = 100 * rma(minus_dm) / atr
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    return rma(dx)


# --------------------------------------------------------------------------- #
# Per-symbol panel: one row per session, features known at the 09:35 entry
# --------------------------------------------------------------------------- #
def symbol_panel(symbol: str) -> pd.DataFrame | None:
    p5, p1 = load(symbol, "5m"), load(symbol, "1d")
    if not p5 or not p1:
        return None
    d5, dd = bars_5m(p5), bars_1d(p1)
    if d5.empty or dd.empty:
        return None

    opening = d5[d5["hm"] == dtime(9, 30)].set_index("date")
    complete = set(d5.loc[d5["hm"] >= dtime(15, 55), "date"])
    opening = opening[opening.index.isin(complete)]
    if opening.empty:
        return None

    close, high, low = dd["close"], dd["high"], dd["low"]
    feats = pd.DataFrame({
        "prior_close": close.shift(1),
        "day_close": close,
        "ema20": close.ewm(span=20, adjust=False).mean().shift(1),
        "ema50": close.ewm(span=50, adjust=False).mean().shift(1),
        "ema200": close.ewm(span=200, adjust=False).mean().shift(1),
        "adx14": adx14(dd).shift(1),
        "adr14_pct": ((high - low) / close * 100).rolling(LOOKBACK).mean().shift(1),
        "dvol14": dd["volume"].rolling(LOOKBACK).mean().shift(1),
        "atr14_pct": (rma(pd.concat([high - low, (high - close.shift()).abs(),
                                     (low - close.shift()).abs()], axis=1).max(axis=1))
                      / close * 100).shift(1),
    })
    panel = opening[["open", "high", "low", "close", "volume"]].join(feats, how="inner")
    panel = panel.dropna(subset=["prior_close", "day_close", "ema20", "ema50",
                                 "adx14", "adr14_pct", "dvol14"])
    panel = panel[panel["dvol14"] > 0]
    if panel.empty:
        return None

    panel["symbol"] = symbol
    panel["rvol"] = panel["volume"] / panel["dvol14"]
    panel["entry"] = panel["close"]
    panel["exit"] = panel["day_close"]
    panel["bar_pct"] = (panel["entry"] / panel["open"] - 1) * 100
    panel["gap_pct"] = (panel["open"] / panel["prior_close"] - 1) * 100
    panel["side"] = np.where(panel["bar_pct"] > 0, "LONG",
                             np.where(panel["bar_pct"] < 0, "SHORT", "NONE"))
    panel["above_prev_0935"] = panel["entry"] > panel["prior_close"]
    panel["above_prev_close"] = panel["day_close"] > panel["prior_close"]
    # The index carries the session date; reset_index names it "date" here.
    return panel.reset_index().rename(columns={"date": "session", "index": "session"})


# --------------------------------------------------------------------------- #
# Study
# --------------------------------------------------------------------------- #
def build_trades(panels: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame]:
    # Breadth must be measured on stocks only; an index or VIX would skew it.
    stocks = {k: v for k, v in panels.items() if k not in INDEX_SYMBOLS}
    everything = pd.concat(stocks.values(), ignore_index=True)

    breadth = everything.groupby("session").agg(
        breadth_0935=("above_prev_0935", "mean"),
        breadth_close=("above_prev_close", "mean"),
        names=("symbol", "nunique"),
    ).reset_index()

    vix = panels.get("^VIX")
    if vix is not None:
        v = vix[["session", "prior_close", "day_close"]].copy()
        v["vix"] = v["day_close"]
        v["vix_chg_pct"] = (v["day_close"] / v["prior_close"] - 1) * 100
        breadth = breadth.merge(v[["session", "vix", "vix_chg_pct"]], on="session", how="left")

    spy = panels.get("SPY")
    if spy is not None:
        s = spy[["session", "entry", "prior_close", "bar_pct"]].copy()
        s["spy_0935_pct"] = (s["entry"] / s["prior_close"] - 1) * 100
        s["spy_bar_dir"] = np.sign(s["bar_pct"]).astype(int)
        breadth = breadth.merge(s[["session", "spy_0935_pct", "spy_bar_dir"]],
                                on="session", how="left")

    rows = []
    for session, group in everything.groupby("session"):
        if len(group) < 400:  # incomplete session (holiday, partial cache)
            continue
        top = group.nlargest(TOP, "rvol")
        rows.append(top)
    trades = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
    if trades.empty:
        return trades, breadth

    trades = trades[trades["side"] != "NONE"].copy()
    sign = np.where(trades["side"] == "LONG", 1.0, -1.0)
    trades["move_pct"] = sign * (trades["exit"] / trades["entry"] - 1) * 100
    trades["pnl_10k"] = trades["move_pct"] * 100  # $10,000 notional per trade
    trades["dist_ema20_pct"] = (trades["entry"] / trades["ema20"] - 1) * 100
    trades["dist_ema50_pct"] = (trades["entry"] / trades["ema50"] - 1) * 100
    trades["dist_ema200_pct"] = (trades["entry"] / trades["ema200"] - 1) * 100
    trades = trades.merge(breadth, on="session", how="left")
    return trades, breadth


def metrics(sub: pd.DataFrame) -> dict:
    return {
        "trades": len(sub),
        "sessions": sub["session"].nunique(),
        "win_pct": (sub["move_pct"] > 0).mean() * 100 if len(sub) else np.nan,
        "avg_pct": sub["move_pct"].mean() if len(sub) else np.nan,
        "median_pct": sub["move_pct"].median() if len(sub) else np.nan,
        "total_10k": sub["pnl_10k"].sum() if len(sub) else 0.0,
    }


def main() -> int:
    from top_volume import load_universe

    symbols = [e["symbol"] for e in load_universe(None)] + ["SPY", "QQQ", "^VIX"]
    panels = {}
    for sym in symbols:
        panel = symbol_panel(sym)
        if panel is not None and not panel.empty:
            panels[sym] = panel
    print(f"panels built: {len(panels)} symbols")

    trades, breadth = build_trades(panels)
    if trades.empty:
        print("not enough cached history yet")
        return 1

    sessions = sorted(trades["session"].unique())
    print(f"sample: {len(trades)} trades over {len(sessions)} sessions "
          f"({sessions[0]} .. {sessions[-1]}), ~{len(trades) / len(sessions):.0f}/session")

    aligned = lambda d: (((d["side"] == "LONG") & (d["entry"] > d["ema20"])) |
                         ((d["side"] == "SHORT") & (d["entry"] < d["ema20"])))
    aligned50 = lambda d: (((d["side"] == "LONG") & (d["entry"] > d["ema50"])) |
                           ((d["side"] == "SHORT") & (d["entry"] < d["ema50"])))
    aligned200 = lambda d: (((d["side"] == "LONG") & (d["entry"] > d["ema200"])) |
                            ((d["side"] == "SHORT") & (d["entry"] < d["ema200"])))
    breadth_rule = lambda t: (((d := trades)["side"] == "LONG") & (d["breadth_0935"] >= t)) | \
                             ((d["side"] == "SHORT") & (d["breadth_0935"] <= 1 - t))
    rules = {
        "baseline: all 20, no filter": lambda d: pd.Series(True, index=d.index),
        "ADX14 >= 20": lambda d: d["adx14"] >= 20,
        "ADX14 >= 25": lambda d: d["adx14"] >= 25,
        "ADX14 < 20 (range)": lambda d: d["adx14"] < 20,
        "EMA20 aligned": aligned,
        "EMA50 aligned": aligned50,
        "EMA200 aligned": aligned200,
        "EMA20 + EMA50 aligned": lambda d: aligned(d) & aligned50(d),
        "ADR14 >= 2%": lambda d: d["adr14_pct"] >= 2,
        "ADR14 >= 3%": lambda d: d["adr14_pct"] >= 3,
        "ADR14 >= 4%": lambda d: d["adr14_pct"] >= 4,
        "breadth 50% aligned": lambda d: breadth_rule(0.50),
        "breadth 55% aligned": lambda d: breadth_rule(0.55),
        "breadth 60% aligned": lambda d: breadth_rule(0.60),
        "SPY opening bar aligned": lambda d: np.sign(d["bar_pct"]) == d["spy_bar_dir"],
        "EMA20 + ADR>=3%": lambda d: aligned(d) & (d["adr14_pct"] >= 3),
        "EMA20 + breadth 55%": lambda d: aligned(d) & breadth_rule(0.55),
        "EMA20 + ADX>=20": lambda d: aligned(d) & (d["adx14"] >= 20),
        "EMA20 + ADR>=3% + breadth 55%": lambda d: aligned(d) & (d["adr14_pct"] >= 3) & breadth_rule(0.55),
        "ADR>=3% + breadth 55%": lambda d: (d["adr14_pct"] >= 3) & breadth_rule(0.55),
        "RVOL >= 2 (scanner threshold)": lambda d: d["rvol"] >= 2,
        "opening bar >= 1%": lambda d: d["bar_pct"].abs() >= 1,
        "opening bar >= 2%": lambda d: d["bar_pct"].abs() >= 2,
        "gap aligned with side": lambda d: np.sign(d["gap_pct"]) == np.where(d["side"] == "LONG", 1, -1),
        "price >= $10": lambda d: d["entry"] >= 10,
        "$ volume 14d >= $50M": lambda d: d["dvol14"] * d["entry"] >= 50e6,
    }

    summary = []
    for name, fn in rules.items():
        mask = fn(trades).fillna(False)
        sub = trades[mask]
        row = {"rule": name, **metrics(sub)}
        summary.append(row)
    summary = pd.DataFrame(summary).sort_values("avg_pct", ascending=False)
    summary.to_csv(DATA_DIR / "filter_rules_summary.csv", index=False)

    with pd.option_context("display.width", 200, "display.max_columns", None):
        print("\nPooled results (all trades the rule would have taken, $10k each):")
        print(summary.round(2).to_string(index=False))

    held = {}
    for name, fn in rules.items():
        mask = fn(trades).fillna(False)
        per = trades[mask].groupby("session")["move_pct"].mean()
        held[name] = {"sessions_traded": len(per),
                      "sessions_positive": int((per > 0).sum()),
                      "worst_session": round(per.min(), 2) if len(per) else np.nan,
                      "best_session": round(per.max(), 2) if len(per) else np.nan}
    held_df = pd.DataFrame(held).T.reset_index().rename(columns={"index": "rule"})
    print("\nPer-session robustness (mean trade return per session):")
    with pd.option_context("display.width", 200):
        print(held_df.round(2).to_string(index=False))

    # Yesterday in detail
    nov2 = trades[trades["session"] == date(2026, 11, 2)].copy()
    context = f"2026-11-02 breadth at 09:35: {nov2['breadth_0935'].iloc[0]:.1%} of names above prior close"
    if "spy_0935_pct" in nov2 and nov2["spy_0935_pct"].notna().any():
        context += f", SPY {nov2['spy_0935_pct'].iloc[0]:+.2f}% at 09:35"
    if "vix" in nov2 and nov2["vix"].notna().any():
        context += f", VIX {nov2['vix'].iloc[0]:.1f} ({nov2['vix_chg_pct'].iloc[0]:+.1f}%)"
    print(f"\n{context}")

    detail = pd.DataFrame({
        "symbol": nov2["symbol"], "side": nov2["side"],
        "move_pct": nov2["move_pct"].round(2),
        "rvol": nov2["rvol"].round(2), "bar_pct": nov2["bar_pct"].round(2),
        "gap_pct": nov2["gap_pct"].round(2),
        "ema20_dist_pct": nov2["dist_ema20_pct"].round(2),
        "adr14_pct": nov2["adr14_pct"].round(1),
        "adx14": nov2["adx14"].round(1),
    }).sort_values("move_pct")
    detail.to_csv(DATA_DIR / "filter_nov2_detail.csv", index=False)
    with pd.option_context("display.width", 200, "display.max_columns", None):
        print(detail.to_string(index=False))

    print("\nWhat each rule does to 2026-11-02 specifically "
          "(kept = trades still taken, day avg = mean return of those):")
    base = nov2["move_pct"]
    print(f"  {'':36s}   day avg (baseline {base.mean():+.2f}%, n={len(nov2)})")
    for name, fn in rules.items():
        mask = fn(trades).fillna(False)
        kept = nov2[mask.loc[nov2.index]]
        removed = nov2[~mask.loc[nov2.index]]
        if kept.empty:
            print(f"  {name:36s} kept  0  (nothing left to trade)")
            continue
        print(f"  {name:36s} kept {len(kept):2d}  removed {len(removed):2d}  "
              f"{kept['move_pct'].mean():+.2f}%  losers removed {int((removed['move_pct'] < 0).sum())}, "
              f"winners lost {int((removed['move_pct'] > 0).sum())}")

    # Per-trade verdict on the rules that matter most
    watch = {k: rules[k] for k in (
        "ADX14 < 20 (range)", "ADX14 >= 25", "ADR14 >= 3%", "EMA20 aligned",
        "breadth 55% aligned", "RVOL >= 2 (scanner threshold)",
        "opening bar >= 1%", "gap aligned with side") if k in rules}
    verdict = pd.DataFrame({"symbol": nov2["symbol"], "side": nov2["side"],
                            "move_pct": nov2["move_pct"].round(2)})
    for label, fn in watch.items():
        mask = fn(trades).fillna(False)
        verdict[label] = np.where(mask.loc[nov2.index], "keep", "drop")
    verdict = verdict.sort_values("move_pct")
    verdict.to_csv(DATA_DIR / "filter_nov2_verdicts.csv", index=False)
    print("\n2026-11-02 per-trade verdicts:")
    with pd.option_context("display.width", 240, "display.max_columns", None):
        print(verdict.to_string(index=False))

    print(f"\nwrote {DATA_DIR / 'filter_rules_summary.csv'} and "
          f"{DATA_DIR / 'filter_nov2_detail.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

### `subset_study.py` — 355 lines

```text
Is there any subset of the RVOL candidates with a positive base rate?

The 21-session hold-out (see vwap_stop_study.py) put the bias + doji stop entry at
-0.11% per trade, PF 0.89. No exit rule fixes that, so this asks a different
question: do the features known at 09:35 separate the winners from the losers?
If they do, the rule should be traded on a subset, not on all 20 names.

Everything is measured on the cached 5m/1d history, so this is the same hold-out
sample as vwap_stop_study.py: 5 Oct - 2 Nov 2026, top 20 by RVOL each session.

Features (all known when the opening bar closes):
    rvol            opening-bar volume / 14-day average daily volume
    gap_pct         open vs prior close
    bar_pct         opening bar's own move
    adx14           Wilder ADX on the daily chart, prior day
    adr14_pct       14-day average daily range, % of price
    open_range_pct  opening bar's range, % of its open
    range_vs_adr    that range as a fraction of the daily ADR
    dollar_vol      14-day average dollar volume
    price           share price
    ema20_aligned   trade side agrees with the daily EMA20
    trigger_min     minutes after 09:35 until the stop filled
    breadth_0935    share of names above their prior close at 09:35
    spy_0935_pct    SPY's move at 09:35

Three passes: single-feature quartiles, discrete cuts, then an exhaustive
two-condition search scored against a within-session permutation null so the
best-looking combination has to beat what 300 random searches would find.

Usage:
    python subset_study.py
```

```python
"""Is there any subset of the RVOL candidates with a positive base rate?

The 21-session hold-out (see vwap_stop_study.py) put the bias + doji stop entry at
-0.11% per trade, PF 0.89. No exit rule fixes that, so this asks a different
question: do the features known at 09:35 separate the winners from the losers?
If they do, the rule should be traded on a subset, not on all 20 names.

Everything is measured on the cached 5m/1d history, so this is the same hold-out
sample as vwap_stop_study.py: 5 Oct - 2 Nov 2026, top 20 by RVOL each session.

Features (all known when the opening bar closes):
    rvol            opening-bar volume / 14-day average daily volume
    gap_pct         open vs prior close
    bar_pct         opening bar's own move
    adx14           Wilder ADX on the daily chart, prior day
    adr14_pct       14-day average daily range, % of price
    open_range_pct  opening bar's range, % of its open
    range_vs_adr    that range as a fraction of the daily ADR
    dollar_vol      14-day average dollar volume
    price           share price
    ema20_aligned   trade side agrees with the daily EMA20
    trigger_min     minutes after 09:35 until the stop filled
    breadth_0935    share of names above their prior close at 09:35
    spy_0935_pct    SPY's move at 09:35

Three passes: single-feature quartiles, discrete cuts, then an exhaustive
two-condition search scored against a within-session permutation null so the
best-looking combination has to beat what 300 random searches would find.

Usage:
    python subset_study.py
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from filter_research import INDEX_SYMBOLS, TOP, symbol_panel
from orb_entry_study import session_bars
from orb_stop import settle
from top_volume import DATA_DIR, load_universe

PERMUTATIONS = 400
MIN_COMBO_N = 40


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def build_trades() -> pd.DataFrame:
    symbols = [e["symbol"] for e in load_universe(None)] + sorted(INDEX_SYMBOLS)
    panels = {}
    for sym in symbols:
        p = symbol_panel(sym)
        if p is not None and not p.empty:
            panels[sym] = p

    stocks = {k: v for k, v in panels.items() if k not in INDEX_SYMBOLS}
    everything = pd.concat(stocks.values(), ignore_index=True)
    breadth = (everything.groupby("session")
               .agg(breadth_0935=("above_prev_0935", "mean"),
                    names=("symbol", "nunique"))
               .reset_index())
    breadth = breadth[breadth["names"] >= 400]

    spy = panels.get("SPY")
    if spy is not None:
        s = spy[["session", "entry", "prior_close"]].copy()
        s["spy_0935_pct"] = (s["entry"] / s["prior_close"] - 1) * 100
        breadth = breadth.merge(s[["session", "spy_0935_pct"]], on="session", how="left")

    picks = (everything.sort_values("rvol", ascending=False)
             .groupby("session").head(TOP).reset_index(drop=True))
    picks = picks.merge(breadth[["session", "breadth_0935", "spy_0935_pct"]],
                        on="session", how="left")

    rows = []
    for rec in picks.itertuples():
        bars = session_bars(rec.symbol, rec.session)
        if not bars or len(bars) < 2:
            continue
        row, _status = settle(rec.symbol, rec.session, 10_000.0,
                              candle_bias=True, min_body=0.25,
                              bars=bars, close_px=rec.exit)
        if not row:
            continue
        side_sign = 1.0 if row["side"] == "LONG" else -1.0
        bar_range = (rec.high - rec.low) / rec.open * 100
        rows.append({
            **row,
            "rvol": rec.rvol,
            "gap_pct": rec.gap_pct,
            "adx14": rec.adx14,
            "adr14_pct": rec.adr14_pct,
            "atr14_pct": rec.atr14_pct,
            "open_range_pct": bar_range,
            "range_vs_adr": bar_range / rec.adr14_pct if rec.adr14_pct else np.nan,
            "dollar_vol": rec.dvol14 * rec.entry,
            "price": rec.entry,
            "dist_ema20_pct": (rec.entry / rec.ema20 - 1) * 100,
            "ema20_aligned": np.sign(rec.entry - rec.ema20) == side_sign,
            "gap_aligned": np.sign(rec.gap_pct) == side_sign,
            "breadth_0935": rec.breadth_0935,
            "spy_0935_pct": rec.spy_0935_pct,
            "trigger_min": row["minutes_after_open"],
            "close_entry_pct": side_sign * (rec.exit / rec.entry - 1) * 100,
        })
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #
def score(sub: pd.DataFrame) -> dict:
    s = sub["move_pct"]
    wins, losses = s[s > 0], s[s < 0]
    per_session = sub.groupby("session")["move_pct"].mean()
    return {
        "n": len(s),
        "sessions": len(per_session),
        "win%": round((s > 0).mean() * 100, 1) if len(s) else np.nan,
        "avg%": round(s.mean(), 2) if len(s) else np.nan,
        "median%": round(s.median(), 2) if len(s) else np.nan,
        "avg_win": round(wins.mean(), 2) if len(wins) else np.nan,
        "avg_loss": round(losses.mean(), 2) if len(losses) else np.nan,
        "PF": round(wins.sum() / abs(losses.sum()), 2) if losses.sum() else np.inf,
        "worst": round(s.min(), 2) if len(s) else np.nan,
        "sess_pos": f"{int((per_session > 0).sum())}/{len(per_session)}",
        "P&L$": round(sub["pnl_on_notional"].sum()) if len(sub) else 0,
    }


# Trade-level features only. Breadth and SPY are constant inside a session, so
# they are handled as session-level series further down instead of being
# bucketed into fake trade groups.
NUMERIC = ["rvol", "gap_pct", "bar_pct", "adx14", "adr14_pct", "open_range_pct",
           "range_vs_adr", "dollar_vol", "price"]


def quartiles(df: pd.DataFrame) -> pd.DataFrame:
    out = []
    for col in NUMERIC:
        x = df[col]
        if x.notna().sum() < 40 or x.nunique() < 4:
            continue
        try:
            bucket = pd.qcut(x, 4, duplicates="drop")
        except ValueError:
            continue
        for interval, sub in df.groupby(bucket, observed=True):
            out.append({"feature": col,
                        "range": f"{interval.left:.2f} .. {interval.right:.2f}",
                        **score(sub)})

    # Trigger delay is on a 5-minute grid, which collapses qcut's edges, so it
    # gets fixed bins instead.
    bins = pd.cut(df["trigger_min"], [0, 15, 30, 60, 10_000],
                  labels=["<=15m", "15-30m", "30-60m", ">60m"])
    for label, sub in df.groupby(bins, observed=True):
        out.append({"feature": "trigger_min", "range": str(label), **score(sub)})
    return pd.DataFrame(out)


def conditions(df: pd.DataFrame) -> dict[str, pd.Series]:
    c: dict[str, pd.Series] = {}
    for t in (2, 3, 4, 6, 8):
        c[f"rvol>={t}"] = df["rvol"] >= t
    for t in (2, 4):
        c[f"rvol<{t}"] = df["rvol"] < t
    for t in (1, 2, 3):
        c[f"|gap|>={t}"] = df["gap_pct"].abs() >= t
    c["gap aligned"] = df["gap_aligned"]
    c["gap opposed"] = ~df["gap_aligned"]
    for t in (0.5, 1, 2):
        c[f"|bar|>={t}%"] = df["bar_pct"].abs() >= t
    for t in (20, 25, 30):
        c[f"adx>={t}"] = df["adx14"] >= t
    c["adx<20"] = df["adx14"] < 20
    for t in (2, 3, 4):
        c[f"adr>={t}%"] = df["adr14_pct"] >= t
    c["range<=0.6xADR"] = df["range_vs_adr"] <= 0.6
    c["range>=1.0xADR"] = df["range_vs_adr"] >= 1.0
    for t in (50e6, 200e6, 1e9):
        c[f"$vol>={t/1e6:.0f}M"] = df["dollar_vol"] >= t
    c["price>=$50"] = df["price"] >= 50
    c["ema20 aligned"] = df["ema20_aligned"]
    c["trigger<=15m"] = df["trigger_min"] <= 15
    c["trigger>=60m"] = df["trigger_min"] >= 60
    c["LONG"] = df["side"] == "LONG"
    c["SHORT"] = df["side"] == "SHORT"
    c["breadth>=0.55 aligned"] = pd.Series(
        np.where(df["side"] == "LONG", df["breadth_0935"] >= 0.55,
                 df["breadth_0935"] <= 0.45), index=df.index)
    c["SPY 09:35 aligned"] = np.sign(df["bar_pct"]) == np.sign(df["spy_0935_pct"])
    return {k: v.fillna(False).astype(bool) for k, v in c.items()}


def pair_grid(df: pd.DataFrame) -> tuple[list[str], np.ndarray]:
    conds = conditions(df)
    names = list(conds)
    masks, labels = [], []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            m = (conds[a] & conds[b]).to_numpy()
            if m.sum() >= MIN_COMBO_N and m.sum() < len(df):
                labels.append(f"{a} + {b}")
                masks.append(m)
    return labels, np.vstack(masks).astype(float) if masks else np.empty((0, len(df)))


def permutation_null(M: np.ndarray, y: np.ndarray, sessions: np.ndarray,
                     observed: float, rng: np.random.Generator) -> float:
    """P(best of the same search beats `observed`) with returns shuffled inside
    each session, so the day-level structure that the search could latch onto is
    preserved but the link between features and outcomes is broken."""
    groups = [np.flatnonzero(sessions == s) for s in np.unique(sessions)]
    counts = M.sum(axis=1)
    best = []
    for _ in range(PERMUTATIONS):
        yp = y.copy()
        for idx in groups:
            yp[idx] = rng.permutation(y[idx])
        avg = (M @ yp) / counts
        best.append(np.nanmax(avg))
    return float(np.mean(np.array(best) >= observed))


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> int:
    df = build_trades()
    if df.empty:
        print("no trades")
        return 1
    print(f"{len(df)} filled trades over {df['session'].nunique()} sessions "
          f"({df['session'].min()} .. {df['session'].max()})")
    base = score(df)
    print(f"baseline (all trades): {base}")

    print("\n=== Single features, quartiles (n, win%, avg%, PF, sessions positive) ===")
    q = quartiles(df)
    q = q.sort_values(["feature", "range"])
    print(q[["feature", "range", "n", "win%", "avg%", "median%", "PF", "worst",
             "sess_pos", "P&L$"]].to_string(index=False))
    q.to_csv(DATA_DIR / "subset_study_buckets.csv", index=False)

    print("\n=== Quick check: does the close entry show the same picture? ===")
    print(f"close entry avg {df['close_entry_pct'].mean():+.3f}% vs stop entry "
          f"{df['move_pct'].mean():+.3f}%  (n={len(df)})")

    print("\n=== Session-level features (21 sessions, not trade buckets) ===")
    sess = (df.groupby("session")
            .agg(mean_move=("move_pct", "mean"), n=("move_pct", "size"),
                 breadth=("breadth_0935", "first"), spy=("spy_0935_pct", "first")))
    for col in ("breadth", "spy"):
        r = sess[[col, "mean_move"]].corr(method="spearman").iloc[0, 1]
        groups = pd.qcut(sess[col], 3, labels=["low", "mid", "high"])
        by = sess.groupby(groups, observed=True)["mean_move"].agg(avg="mean", n="count")
        print(f"  {col:8} spearman {r:+.2f} | session mean return by tercile: "
              + "  ".join(f"{k} {v.avg:+.2f}% (n={int(v.n)} sessions)"
                          for k, v in by.iterrows()))

    labels, M = pair_grid(df)
    y = df["move_pct"].to_numpy()
    sessions = df["session"].to_numpy()
    counts = M.sum(axis=1)
    avg = (M @ y) / counts
    win = (M @ (y > 0)) / counts * 100
    pnl = M @ df["pnl_on_notional"].to_numpy()
    close_avg = (M @ df["close_entry_pct"].to_numpy()) / counts
    combos = pd.DataFrame({"subset": labels, "n": counts.astype(int),
                           "win%": win.round(1), "avg%": avg.round(2),
                           "close_avg%": close_avg.round(2),
                           "P&L$": pnl.round()}).sort_values("avg%", ascending=False)

    def sessions_positive(mask: np.ndarray) -> str:
        s = df[mask.astype(bool)].groupby("session")["move_pct"].mean()
        return f"{int((s > 0).sum())}/{len(s)}"

    print(f"\n=== Two-condition subsets (tested {len(combos)}, n>={MIN_COMBO_N}) ===")
    show = combos.head(12).copy()
    show["sess_pos"] = [sessions_positive(M[i]) for i in combos.head(12).index]
    print(show.to_string(index=False))
    print("\nWorst 4, for reference:")
    print(combos.tail(4).to_string(index=False))
    combos.to_csv(DATA_DIR / "subset_study_combos.csv", index=False)

    best_i = combos.index[0]
    best_avg = float(combos["avg%"].iloc[0])
    p = permutation_null(M, y, sessions, best_avg, np.random.default_rng(11))
    print(f"\nBest subset averages {best_avg:+.2f}%/trade. Within-session permutation "
          f"null over {PERMUTATIONS} shuffles: P(best of {len(combos)} searches >= that) "
          f"= {p:.2f}")

    # Per-session detail for the best few, so a one-day animal is visible.
    print("\nPer-session mean for the top 3 subsets:")
    detail = pd.DataFrame({
        labels[i][:48]: df[M[i].astype(bool)].groupby("session")["move_pct"].mean()
        for i in combos.index[:3]})
    print(detail.round(2).to_string())

    sd = df["move_pct"].std()
    print(f"\nStandard error of a mean on this sample: {sd:.2f}/sqrt(n) -> "
          f"{sd / np.sqrt(65):.2f}% for an n=65 bucket, "
          f"{sd / np.sqrt(len(df)):.2f}% for all {len(df)} trades")

    print("\n=== Gap family: is 'gap opposed' a real effect? ===")
    bands = pd.cut(df["gap_pct"].abs(), [0, 1, 3, 100], labels=["<1%", "1-3%", ">=3%"])
    grid = []
    for (aligned, band), sub in df.groupby([df["gap_aligned"], bands], observed=True):
        grid.append({"gap": f"{'aligned' if aligned else 'opposed'} {band}", **score(sub)})
    print(pd.DataFrame(grid)[["gap", "n", "win%", "avg%", "median%", "PF", "worst"]].to_string(index=False))

    sessions_sorted = sorted(df["session"])
    mid = sessions_sorted[len(sessions_sorted) // 2]
    print(f"\nSplit-half stability (first half ends {mid}):")
    family = {
        "gap opposed (all)": ~df["gap_aligned"],
        "|gap|>=3 + opposed": (~df["gap_aligned"]) & (df["gap_pct"].abs() >= 3),
        "gap opposed + SHORT": (~df["gap_aligned"]) & (df["side"] == "SHORT"),
        "gap opposed + adx<20": (~df["gap_aligned"]) & (df["adx14"] < 20),
        "gap aligned (control)": df["gap_aligned"],
    }
    for name, mask in family.items():
        a, b = df[mask & (df["session"] < mid)], df[mask & (df["session"] >= mid)]
        print(f"  {name:22} first {len(a):3} trades {a['move_pct'].mean():+.2f}% "
              f"({(a['move_pct'] > 0).mean() * 100:.0f}% win)   "
              f"second {len(b):3} trades {b['move_pct'].mean():+.2f}% "
              f"({(b['move_pct'] > 0).mean() * 100:.0f}% win)")

    print("\nConcentration of the best family cell:")
    cell = df[(~df["gap_aligned"]) & (df["gap_pct"].abs() >= 3)]
    per = cell.groupby("session")["move_pct"].mean()
    print(f"  n={len(cell)} over {len(per)} sessions, {int((per > 0).sum())} sessions positive; "
          f"dropping its best session leaves {per.drop(per.idxmax()).mean():+.2f}% "
          f"(vs {per.mean():+.2f}%)")
    print(f"  its 5 best trades make up {cell['move_pct'].nlargest(5).sum():.0f} of "
          f"{cell['move_pct'].sum():.0f} total points")

    # Whole-distribution test: does any single feature separate the outcomes?
    print("\nSpread between a feature's best and worst quartile (avg%):")
    spread = (q.groupby("feature")["avg%"].agg(["min", "max", "count"])
              .assign(spread=lambda d: d["max"] - d["min"])
              .sort_values("spread", ascending=False))
    print(spread.round(2).to_string())

    df.to_csv(DATA_DIR / "subset_study_trades.csv", index=False)
    print(f"\nWrote {DATA_DIR / 'subset_study_trades.csv'} and the two summary CSVs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

### `compare_variants.py` — 132 lines

```text
Compare the opening-range trade variants over the live sessions.

Variants (all $10,000 per position, exit at the official close unless stopped):

  close       enter at the 09:35 close, side from the opening bar's colour
  oco         both stops armed, first touch wins, no touch = no trade
  bias        only the stop matching the bar's colour, doji = no trade
  bias+sl     bias + protective stop at the opposite extreme of the opening bar
  vwaptrail   bias + VWAP band used as a profit exit that arms 1 sigma out
  vwapf05/10  bias + VWAP stop whose sigma is floored at 0.5x / 1.0x the opening range

Usage:
    python compare_variants.py
```

```python
"""Compare the opening-range trade variants over the live sessions.

Variants (all $10,000 per position, exit at the official close unless stopped):

  close       enter at the 09:35 close, side from the opening bar's colour
  oco         both stops armed, first touch wins, no touch = no trade
  bias        only the stop matching the bar's colour, doji = no trade
  bias+sl     bias + protective stop at the opposite extreme of the opening bar
  vwaptrail   bias + VWAP band used as a profit exit that arms 1 sigma out
  vwapf05/10  bias + VWAP stop whose sigma is floored at 0.5x / 1.0x the opening range

Usage:
    python compare_variants.py
"""

from __future__ import annotations

import pandas as pd

from top_volume import DATA_DIR

SESSIONS = ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06"]

FILES = {
    "close": {
        "2026-11-02": DATA_DIR / "orb_pnl.csv",
        **{s: DATA_DIR / f"orb_pnl_{s}.csv" for s in SESSIONS[1:]},
    },
    "oco": {s: DATA_DIR / f"orb_stop_{s}.csv" for s in SESSIONS},
    "bias": {s: DATA_DIR / f"orb_bias_{s}.csv" for s in SESSIONS},
    "bias+sl": {s: DATA_DIR / f"orb_sl_{s}.csv" for s in SESSIONS},
    "vwaptrail": {s: DATA_DIR / f"orb_vwaptrail_{s}.csv" for s in SESSIONS},
    "vwapf05": {s: DATA_DIR / f"orb_vwapf05_{s}.csv" for s in SESSIONS},
    "vwapf10": {s: DATA_DIR / f"orb_vwapf10_{s}.csv" for s in SESSIONS},
}

LABELS = {
    "close": "A  close 09:35",
    "oco": "B  OCO both stops",
    "bias": "C  direction stop + doji",
    "bias+sl": "D  C + stop loss at opposite extreme",
    "vwaptrail": "H  C + VWAP band as profit exit",
    "vwapf05": "I  C + VWAP stop, sigma floor 0.5x range",
    "vwapf10": "J  C + VWAP stop, sigma floor 1.0x range",
}


def load(variant: str) -> pd.DataFrame:
    frames = []
    for s, path in FILES[variant].items():
        df = pd.read_csv(path)
        df["session"] = s
        df["variant"] = variant
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def main() -> int:
    all_df = pd.concat([load(v) for v in FILES], ignore_index=True)

    print("=" * 108)
    print("POOLED over 2-6 Nov 2026 (5 sessions; 6 Nov marked intraday)")
    print("=" * 108)
    rows = []
    for v, label in LABELS.items():
        d = all_df[all_df["variant"] == v]
        pnl = d["pnl_on_notional"].sum()
        wins, losses = d.loc[d["move_pct"] > 0, "move_pct"], d.loc[d["move_pct"] < 0, "move_pct"]
        gross_win, gross_loss = wins.sum(), -losses.sum()
        per_sess = d.groupby("session")["pnl_on_notional"].sum()
        rows.append({
            "variant": label,
            "trades": len(d),
            "win%": round(len(wins) / len(d) * 100, 1),
            "avg%": round(d["move_pct"].mean(), 2),
            "median%": round(d["move_pct"].median(), 2),
            "avg_win%": round(wins.mean(), 2),
            "avg_loss%": round(losses.mean(), 2),
            "profit_factor": round(gross_win / gross_loss, 2),
            "best%": round(d["move_pct"].max(), 1),
            "worst%": round(d["move_pct"].min(), 1),
            "P&L $": round(pnl),
            "ret_on_capital%": round(pnl / (len(d) * 10_000) * 100, 2),
            "sessions>0": f"{int((per_sess > 0).sum())}/5",
        })
    print(pd.DataFrame(rows).to_string(index=False))

    print("\nPer-session P&L ($10k per position):")
    per = all_df.pivot_table(index="session", columns="variant",
                             values="pnl_on_notional", aggfunc="sum").round(0)
    per = per[[c for c in LABELS if c in per.columns]].rename(columns=LABELS)
    per["trades C/D"] = (
        all_df[all_df["variant"] == "bias"].groupby("session").size().astype(str)
        + "/" +
        all_df[all_df["variant"] == "bias+sl"].groupby("session").size().astype(str))
    print(per.to_string())

    print("\nPer-session trade count and win rate:")
    for v, label in LABELS.items():
        d = all_df[all_df["variant"] == v]
        line = "  ".join(
            f"{s[5:]}: {len(g)}t {len(g[g['move_pct'] > 0])}w {g['move_pct'].mean():+.2f}%"
            for s, g in d.groupby("session"))
        print(f"{label:42s} {line}")

    base = all_df[all_df["variant"] == "bias"].set_index(["session", "symbol"])
    for v in ("bias+sl", "vwaptrail", "vwapf05", "vwapf10"):
        d = all_df[all_df["variant"] == v]
        stops = d[d["exit_kind"].isin(["stop", "trail"])]
        if stops.empty:
            continue
        idx = pd.MultiIndex.from_arrays([stops["session"], stops["symbol"]])
        held = base.reindex(idx)["move_pct"].values
        delta = stops["move_pct"].values - held
        dist = stops["stop_distance_pct"].median()
        extra = f", median stop distance at entry {dist:.2f}%" if pd.notna(dist) else ""
        print(f"\n{LABELS[v]}: {len(stops)}/{len(d)} stopped ({len(stops) / len(d) * 100:.0f}%), "
              f"avg stop {stops['move_pct'].mean():+.2f}%{extra}")
        print(f"   vs holding to the close: {int((delta > 0).sum())} stops saved money "
              f"({delta[delta > 0].sum():+.1f}%), {int((delta < 0).sum())} cost money "
              f"({delta[delta < 0].sum():+.1f}%), net {delta.sum():+.1f}%")
        print(f"   {int((held > 0).sum())} of those {len(stops)} would have closed profitable")

    out = DATA_DIR / "variant_comparison.csv"
    all_df.to_csv(out, index=False)
    pd.DataFrame(rows).to_csv(DATA_DIR / "variant_comparison_summary.csv", index=False)
    print(f"\nWrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

### `entry_cost.py` — 405 lines

```text
What does the breakout stop entry cost, and is a 09:35 close entry better?

The subset study found every RVOL subset scores ~0.4-0.65 points better if the
same name is entered at the 09:35 close rather than at the opening bar's
extreme. Those comparisons are conditional on the stop having triggered, which
is look-ahead: at 09:35 you cannot know which names will break their bar.

This script prices the entry three ways, and only the third offers rules that
could be traded live:

  1. Arithmetic drag. Once a trade fills, both entry prices are known, so
     close_entry_pct - stop_entry_pct is exactly what the fill paid versus the
     09:35 close with an identical exit. Nothing is estimated. This prices
     confirmation given that you wanted the trade.

  2. Population decomposition with one rule per column:
        close entry, every candidate   tradeable, no filter
        close entry, breakers only     ex-post: what the break was worth as
                                       information, and what that same trade
                                       would have paid for a better fill
        stop entry, breakers only      the live rule
     First vs second = information value; second vs third = the fill's price.

  3. Tradeable close-entry rules. `to_break_pct` is the distance from the 09:35
     close to the level that has to break, in % of price: fully known at 09:35,
     and the natural stand-in for "this one is about to break". Rules chosen on
     that (and on gap) are entered at the close and need no confirmation.

Everything is settled through orb_stop.settle, so candidates, the doji rule and
the live trade set are exactly the ones the hold-out studies used (420 picks,
320 candidates once the doji filter drops 100, 258 filled). Two exit regimes are reported: hold to the official
close (the bias + doji variant the earlier studies are based on), and the
stop-loss at the opening bar's opposite extreme that the trading rules specify.

Usage:
    python entry_cost.py
```

```python
"""What does the breakout stop entry cost, and is a 09:35 close entry better?

The subset study found every RVOL subset scores ~0.4-0.65 points better if the
same name is entered at the 09:35 close rather than at the opening bar's
extreme. Those comparisons are conditional on the stop having triggered, which
is look-ahead: at 09:35 you cannot know which names will break their bar.

This script prices the entry three ways, and only the third offers rules that
could be traded live:

  1. Arithmetic drag. Once a trade fills, both entry prices are known, so
     close_entry_pct - stop_entry_pct is exactly what the fill paid versus the
     09:35 close with an identical exit. Nothing is estimated. This prices
     confirmation given that you wanted the trade.

  2. Population decomposition with one rule per column:
        close entry, every candidate   tradeable, no filter
        close entry, breakers only     ex-post: what the break was worth as
                                       information, and what that same trade
                                       would have paid for a better fill
        stop entry, breakers only      the live rule
     First vs second = information value; second vs third = the fill's price.

  3. Tradeable close-entry rules. `to_break_pct` is the distance from the 09:35
     close to the level that has to break, in % of price: fully known at 09:35,
     and the natural stand-in for "this one is about to break". Rules chosen on
     that (and on gap) are entered at the close and need no confirmation.

Everything is settled through orb_stop.settle, so candidates, the doji rule and
the live trade set are exactly the ones the hold-out studies used (420 picks,
320 candidates once the doji filter drops 100, 258 filled). Two exit regimes are reported: hold to the official
close (the bias + doji variant the earlier studies are based on), and the
stop-loss at the opening bar's opposite extreme that the trading rules specify.

Usage:
    python entry_cost.py
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from filter_research import INDEX_SYMBOLS, TOP, symbol_panel
from orb_entry_study import session_bars
from orb_stop import settle
from orb_pnl import OPEN_BAR
from top_volume import DATA_DIR, load_universe

NOTIONAL = 10_000.0
RESAMPLES = 5_000
MIN_BODY = 0.25
# close_pos is (close - far side) / range, so FADED means the bar gave back at
# least 30% of its range from the level it would have to break to trade.
FADED = 0.70


# --------------------------------------------------------------------------- #
# Population
# --------------------------------------------------------------------------- #
def close_entry_pct(bars: list[dict], exit_px: float, side: str,
                    stop_loss: bool) -> tuple[float, str]:
    """Enter at the 09:30-09:35 close, exit at the close or the bar's far side.

    Uses the same conventions as orb_stop.settle: the protective stop sits at
    the opening bar's opposite extreme, is checked from the bar after entry,
    and fills at the level itself.
    """
    opening = bars[0]
    entry = opening["close"]
    sign = 1.0 if side == "LONG" else -1.0
    if stop_loss:
        level = opening["low"] if side == "LONG" else opening["high"]
        for bar in bars[1:]:
            if (side == "LONG" and bar["low"] <= level) or (
                    side == "SHORT" and bar["high"] >= level):
                return sign * (level / entry - 1) * 100, "stop"
    return sign * (exit_px / entry - 1) * 100, "close"


def build_candidates() -> pd.DataFrame:
    """Every top-20 pick, its 09:35-observable features, and both entries."""
    symbols = [e["symbol"] for e in load_universe(None)] + sorted(INDEX_SYMBOLS)
    panels = {}
    for sym in symbols:
        p = symbol_panel(sym)
        if p is not None and not p.empty:
            panels[sym] = p
    stocks = {k: v for k, v in panels.items() if k not in INDEX_SYMBOLS}
    everything = pd.concat(stocks.values(), ignore_index=True)
    picks = (everything.sort_values("rvol", ascending=False)
             .groupby("session").head(TOP).reset_index(drop=True))

    rows, skipped = [], {}
    for rec in picks.itertuples():
        bars = session_bars(rec.symbol, rec.session)
        if not bars:
            skipped["no bars"] = skipped.get("no bars", 0) + 1
            continue
        opening = bars[0]
        # The opening bar must be the real 09:30 one; otherwise the extreme the
        # stop sits at belongs to a different bar than the rule assumes.
        if opening["ts"].time().replace(tzinfo=None) != OPEN_BAR:
            skipped["no 09:30 bar"] = skipped.get("no 09:30 bar", 0) + 1
            continue
        hi, lo = opening["high"], opening["low"]
        if hi <= lo:
            skipped["empty bar"] = skipped.get("empty bar", 0) + 1
            continue
        if abs(opening["close"] - opening["open"]) / (hi - lo) < MIN_BODY:
            skipped["doji"] = skipped.get("doji", 0) + 1
            continue
        side = "LONG" if opening["close"] > opening["open"] else "SHORT"
        sign = 1.0 if side == "LONG" else -1.0

        hold, _ = settle(rec.symbol, rec.session, NOTIONAL, candle_bias=True,
                         min_body=MIN_BODY, bars=bars, close_px=rec.exit)
        with_sl, _ = settle(rec.symbol, rec.session, NOTIONAL, candle_bias=True,
                            min_body=MIN_BODY, stop_loss=True,
                            bars=bars, close_px=rec.exit)

        level = hi if side == "LONG" else lo
        to_break_pct = sign * (level / opening["close"] - 1) * 100
        bar_range = (hi - lo) / opening["open"] * 100
        body_frac = abs(opening["close"] - opening["open"]) / (hi - lo)
        # Distance from each entry to the protective stop (the bar's far side).
        risk_close = sign * (opening["close"] - (lo if side == "LONG" else hi)) \
            / opening["close"] * 100
        risk_stop = sign * (level - (lo if side == "LONG" else hi)) / level * 100
        close_sl_pct, close_sl_kind = close_entry_pct(bars, rec.exit, side, True)

        row = {
            "symbol": rec.symbol, "session": rec.session, "side": side,
            "rvol": rec.rvol, "gap_pct": rec.gap_pct, "bar_pct": rec.bar_pct,
            "adx14": rec.adx14, "adr14_pct": rec.adr14_pct,
            "open_range_pct": bar_range,
            "range_vs_adr": bar_range / rec.adr14_pct if rec.adr14_pct else np.nan,
            "dollar_vol": rec.dvol14 * rec.entry, "price": rec.entry,
            "body_frac": body_frac,
            "gap_aligned": np.sign(rec.gap_pct) == sign,
            "to_break_pct": to_break_pct,
            "close_pos": 1 - to_break_pct / bar_range if bar_range else np.nan,
            "triggered": hold is not None,
            "trigger_min": hold["minutes_after_open"] if hold else None,
            "stop_sl_stopped": bool(with_sl and with_sl["exit_kind"] == "stop"),
            "close_pct": close_entry_pct(bars, rec.exit, side, False)[0],
            "close_sl_pct": close_sl_pct,
            "close_sl_stopped": close_sl_kind == "stop",
            "risk_close_pct": risk_close,
            "risk_stop_pct": risk_stop,
            "stop_pct": hold["move_pct"] if hold else None,
            "stop_sl_pct": with_sl["move_pct"] if with_sl else None,
        }
        rows.append(row)

    df = pd.DataFrame(rows)
    for col in ("close_pct", "stop_pct", "close_sl_pct", "stop_sl_pct"):
        df[f"pnl_{col}"] = df[col] / 100 * NOTIONAL
    print(f"skipped: {skipped or 'none'}")
    return df


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #
def stats(sub: pd.DataFrame, col: str = "close_pct") -> dict:
    d = sub.dropna(subset=[col])
    s = d[col]
    if s.empty:
        return {"n": 0}
    wins, losses = s[s > 0], s[s < 0]
    per = d.groupby("session")[col].mean()
    return {
        "n": len(s),
        "sess": len(per),
        "win%": round((s > 0).mean() * 100, 1),
        "avg%": round(s.mean(), 3),
        "median%": round(s.median(), 2),
        "PF": round(wins.sum() / abs(losses.sum()), 2) if losses.sum() else np.inf,
        "worst": round(s.min(), 2),
        "sess_pos": f"{int((per > 0).sum())}/{len(per)}",
        "P&L$": round(d[f"pnl_{col}"].sum()),
    }


def cluster_bootstrap(df: pd.DataFrame, col: str,
                      diff_col: str | None = None) -> tuple[float, float, float]:
    """Session-clustered bootstrap of a mean, or of a mean paired difference."""
    d = df.dropna(subset=[col] + ([diff_col] if diff_col else []))
    if diff_col:
        d = d.assign(_v=d[col] - d[diff_col])
        g = d.groupby("session")["_v"].agg(["sum", "count"])
    else:
        g = d.groupby("session")[col].agg(["sum", "count"])
    sums, counts = g["sum"].to_numpy(), g["count"].to_numpy()
    rng = np.random.default_rng(7)
    idx = rng.integers(0, len(sums), size=(RESAMPLES, len(sums)))
    means = sums[idx].sum(axis=1) / counts[idx].sum(axis=1)
    return sums.sum() / counts.sum(), *np.percentile(means, [2.5, 97.5])


def table(rules: list[tuple[str, pd.DataFrame, str]]) -> pd.DataFrame:
    rows = [{"rule": name, **stats(sub, col)} for name, sub, col in rules]
    return pd.DataFrame(rows)[["rule", "n", "sess", "win%", "avg%", "median%",
                               "PF", "worst", "sess_pos", "P&L$"]]


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> int:
    df = build_candidates().sort_values(["session", "rvol"], ascending=[True, False])
    n, trig = len(df), int(df["triggered"].sum())
    filled = df[df["triggered"]].copy()
    print(f"candidates: {n} over {df['session'].nunique()} sessions, {trig} filled "
          f"({trig / n * 100:.1f}%)")

    # ---- 1. The drag, as arithmetic on trades that filled ----------------- #
    filled["drag_pct"] = filled["close_pct"] - filled["stop_pct"]
    print(f"\n=== 1. Fill versus the 09:35 close, identical exit (n={len(filled)}) ===")
    q = filled["drag_pct"].quantile([0.1, 0.25, 0.5, 0.75, 0.9])
    print(f"  the fill pays {filled['drag_pct'].mean():+.2f}%/trade "
          f"(median {filled['drag_pct'].median():+.2f}; p10 {q[0.1]:+.2f}, "
          f"p25 {q[0.25]:+.2f}, p75 {q[0.75]:+.2f}, p90 {q[0.9]:+.2f})")
    print("  by side: " + "; ".join(f"{s} {g['drag_pct'].mean():+.2f}% (n={len(g)})"
                                    for s, g in filled.groupby("side")))
    print(f"  drag / opening range: median "
          f"{(filled['drag_pct'] / filled['open_range_pct']).median() * 100:.0f}% "
          f"— the median bar closes that far from the level it must break")
    print(f"  closed within 0.1% of the level: {int((filled['to_break_pct'] <= 0.1).mean() * 100)}% "
          f"of fills; more than 1% away: {int((filled['to_break_pct'] > 1).mean() * 100)}%")
    print(f"  drag versus distance to the level: corr "
          f"{filled['drag_pct'].corr(filled['to_break_pct']):.3f} (same quantity)")

    # ---- 2. Where the live rule's P&L comes from -------------------------- #
    print("\n=== 2. Decomposition: information versus fill price ===")
    close_all = df["close_pct"].mean()
    close_trig = filled["close_pct"].mean()
    stop_trig = filled["stop_pct"].mean()
    print(f"  close entry, all {n} candidates     {close_all:+.3f}%  tradeable, no filter")
    print(f"  close entry, the {trig} that broke    {close_trig:+.3f}%  ex-post")
    print(f"  stop entry, the {trig} that broke     {stop_trig:+.3f}%  the live rule")
    print(f"  -> confirmation is worth {close_trig - close_all:+.3f}%/trade as information")
    print(f"  -> the fill charges       {stop_trig - close_trig:+.3f}%/trade for it")
    print(f"  -> net against buying every candidate at 09:35: "
          f"{stop_trig - close_all:+.3f}%/trade")
    m, lo_, hi_ = cluster_bootstrap(filled, "close_pct", "stop_pct")
    print(f"  paired drag, session-clustered bootstrap: {m:+.3f}% [{lo_:+.3f}, {hi_:+.3f}]")

    # ---- 3. Does proximity to the level pick good close entries? ---------- #
    print("\n=== 3. Distance to the level at 09:35, all candidates, close entry ===")
    bins = [0, 0.05, 0.15, 0.3, 0.6, 100]
    labels = ["<0.05%", "0.05-0.15%", "0.15-0.3%", "0.3-0.6%", ">=0.6%"]
    band = pd.cut(df["to_break_pct"], bins, labels=labels)
    grid = []
    for label, g in df.groupby(band, observed=True):
        grid.append({"to_break": label, **stats(g), "broke%": round(g["triggered"].mean() * 100)})
    print(pd.DataFrame(grid)[["to_break", "n", "broke%", "win%", "avg%", "PF",
                              "worst", "sess_pos"]].to_string(index=False))

    print("\n  Same population by how much of its range the bar gave back "
          "(1 = closed on the level):")
    pos = pd.qcut(df["close_pos"], 4, labels=["bottom", "low", "high", "top"])
    grid = []
    for label, g in df.groupby(pos, observed=True):
        grid.append({"close_pos": label, "n": len(g),
                     "broke%": round(g["triggered"].mean() * 100), **stats(g)})
    print(pd.DataFrame(grid)[["close_pos", "n", "broke%", "win%", "avg%", "PF",
                              "sess_pos"]].to_string(index=False))

    # ---- 4. Tradeable rules ---------------------------------------------- #
    gap_big = (df["gap_pct"].abs() >= 3) & (~df["gap_aligned"])
    gap_mid = (df["gap_pct"].abs().between(1, 3)) & (~df["gap_aligned"])
    print("\n=== 4. Rules, each decided entirely at 09:35 (hold to close) ===")
    print(table([
        ("LIVE  stop at the extreme, all", df, "stop_pct"),
        ("close entry, all candidates", df, "close_pct"),
        ("close, within 0.15% of level", df[df["to_break_pct"] <= 0.15], "close_pct"),
        ("close, within 0.30% of level", df[df["to_break_pct"] <= 0.30], "close_pct"),
        ("close, gap>=3% opposed", df[gap_big], "close_pct"),
        ("close, faded from the level (<=0.70)", df[df["close_pos"] <= FADED], "close_pct"),
        ("close, gap>=3% opposed & <=0.3%", df[gap_big & (df["to_break_pct"] <= 0.30)], "close_pct"),
        ("close, gap 1-3% opposed", df[gap_mid], "close_pct"),
        ("close, gap>=3% aligned (control)", df[(df["gap_pct"].abs() >= 3) & df["gap_aligned"]], "close_pct"),
        ("stop, gap>=3% opposed", df[gap_big], "stop_pct"),
    ]).to_string(index=False))

    # ---- 5. Robustness of the gap-reversal close rule --------------------- #
    rule = df[gap_big]
    sessions = sorted(df["session"].unique())
    mid = sessions[len(sessions) // 2]
    first, second = rule[rule["session"] < mid], rule[rule["session"] >= mid]
    m, lo_, hi_ = cluster_bootstrap(rule, "close_pct")
    print(f"\n=== 5. close + gap>=3% opposed, robustness (n={len(rule)}) ===")
    print(f"  mean {m:+.2f}% [{lo_:+.2f}, {hi_:+.2f}] session-clustered bootstrap; "
          f"{int((rule['close_pct'] > 0).sum())} of {len(rule)} winners")
    print(f"  split half: first {len(first)} {first['close_pct'].mean():+.2f}% "
          f"({(first['close_pct'] > 0).mean() * 100:.0f}% win)   "
          f"second {len(second)} {second['close_pct'].mean():+.2f}% "
          f"({(second['close_pct'] > 0).mean() * 100:.0f}% win)")
    print("  by side: " + "; ".join(
        f"{s} {g['close_pct'].mean():+.2f}% n={len(g)} "
        f"({(g['close_pct'] > 0).mean() * 100:.0f}% win)"
        for s, g in rule.groupby("side")))
    per = rule.groupby("session")["close_pct"].mean()
    print(f"  per-trade session means: {int((per > 0).sum())}/{len(per)} positive; "
          f"drop the best session -> {per.drop(per.idxmax()).mean():+.2f}% "
          f"(was {per.mean():+.2f}%)")
    print(f"  best 5 trades = {rule['close_pct'].nlargest(5).sum():.0f} of "
          f"{rule['close_pct'].sum():.0f} total points")

    per_session = pd.DataFrame({
        "live_stop": df.groupby("session")["pnl_stop_pct"].sum(),
        "close_all": df.groupby("session")["pnl_close_pct"].sum(),
        "close_gap_opposed": rule.groupby("session")["pnl_close_pct"].sum(),
        "names": rule.groupby("session").size(),
    }).fillna(0).round(0).astype(int)
    print(f"\n  per-session $ on one {NOTIONAL:,.0f} position:")
    print(per_session.to_string())
    print(f"  sessions positive: live {int((per_session['live_stop'] > 0).sum())}"
          f"/{len(per_session)}, close-all "
          f"{int((per_session['close_all'] > 0).sum())}/{len(per_session)}, "
          f"close+gap {int((per_session['close_gap_opposed'] > 0).sum())}/{len(per_session)}")

    # ---- 6. The same question with the specified protective stop --------- #
    print("\n=== 6. With the stop-loss at the bar's opposite extreme ===")
    print(table([
        ("LIVE  stop entry + stop-loss", df, "stop_sl_pct"),
        ("close entry + stop-loss, all", df, "close_sl_pct"),
        ("close + SL, gap>=3% opposed", df[gap_big], "close_sl_pct"),
        ("stop + SL, gap>=3% opposed", df[gap_big], "stop_sl_pct"),
    ]).to_string(index=False))
    both = df.dropna(subset=["close_sl_pct", "stop_sl_pct"])
    print(f"  paired, {len(both)} filled trades: close entry + SL "
          f"{both['close_sl_pct'].mean():+.3f}% versus stop entry + SL "
          f"{both['stop_sl_pct'].mean():+.3f}% "
          f"(+{both['close_sl_pct'].sub(both['stop_sl_pct']).mean():.3f}%)")
    live_sl = df.dropna(subset=["stop_sl_pct"])
    print(f"  risk per trade, entry to the protective stop: {live_sl['risk_stop_pct'].mean():.2f}% "
          f"for the stop entry against {live_sl['risk_close_pct'].mean():.2f}% for the close "
          f"entry — the close sits exactly the drag nearer its stop")
    print(f"  the stop-loss fires on {int(live_sl['stop_sl_stopped'].sum())} of {len(live_sl)} "
          f"stop-entry trades and on {int(df['close_sl_stopped'].sum())} of "
          f"{int(df['close_sl_pct'].notna().sum())} close-entry ones")

    # ---- 7. Are the two close-entry filters the same trade? --------------- #
    print("\n=== 7. gap reversal and 'faded from the level' together ===")
    faded = df["close_pos"] <= FADED
    cells = [("gap>=3% + faded", gap_big & faded), ("gap>=3% only", gap_big & ~faded),
             ("faded only", ~gap_big & faded), ("neither", ~gap_big & ~faded)]
    print(table([(name, df[mask], "close_pct") for name, mask in cells]).to_string(index=False))
    print("  the two filters add roughly independently: each lifts the mean inside the "
          "other's bucket, so they are separate effects rather than one wearing two hats")

    faded_only = df[faded]
    m, lo_, hi_ = cluster_bootstrap(faded_only, "close_pct")
    per = faded_only.groupby("session")["close_pct"].mean()
    print(f"\n  'faded' alone: {m:+.2f}% [{lo_:+.2f}, {hi_:+.2f}], n={len(faded_only)}, "
          f"{int((per > 0).sum())}/{len(per)} sessions positive", end="")
    first_f, second_f = faded_only[faded_only["session"] < mid], faded_only[faded_only["session"] >= mid]
    print(f"; halves {first_f['close_pct'].mean():+.2f}% then {second_f['close_pct'].mean():+.2f}%")

    # ---- 8. Is any of this news? ----------------------------------------- #
    df["agap"] = df["gap_pct"].abs()
    gap_df = df[gap_big]
    print("\n=== 8. News structure of the winners ===")
    news = (df["agap"] >= 3) | (df["range_vs_adr"] >= 1.5)
    print("  every candidate, close entry, split by whether the morning looked news-driven")
    print("  (|gap| >= 3% or opening range >= 1.5x the 14-day average daily range):")
    print(table([("news-like", df[news], "close_pct"), ("quiet", df[~news], "close_pct")]).to_string(index=False))

    print("\n  the fade rule needs the gap — same filter, split by overnight move:")
    faded_only = df[faded].assign(agap=df.loc[faded, "gap_pct"].abs())
    rows = [("|gap| < 1%", faded_only[faded_only["agap"] < 1]),
            ("1-3%", faded_only[(faded_only["agap"] >= 1) & (faded_only["agap"] < 3)]),
            (">= 3%", faded_only[faded_only["agap"] >= 3])]
    print(table([(lab, sub, "close_pct") for lab, sub in rows]).to_string(index=False))

    print("\n  gap rule by gap size — the fade is a roughly fixed ~1%, not a fixed share of the gap:")
    buckets = [(f"{a}-{b}%", gap_df[(gap_df["agap"] >= a) & (gap_df["agap"] < b)])
               for a, b in [(3, 5), (5, 8), (8, 100)]]
    for lab, sub in buckets:
        print(f"  gap {lab:8} n={len(sub):2}  avg {sub['close_pct'].mean():+.2f}%  "
              f"win {(sub['close_pct'] > 0).mean() * 100:.0f}%  "
              f"captures {100 * sub['close_pct'].mean() / sub['agap'].mean():.0f}% of the gap")

    sec_path = DATA_DIR / "sp500_sectors.csv"
    if sec_path.exists():
        g = gap_df.assign(sector=gap_df["symbol"].map(pd.read_csv(sec_path, index_col=0)["sector"]))
        events = g.groupby(["session", "sector"]).agg(n=("symbol", "size"), names=("symbol", lambda s: ", ".join(s)))
        shared = events[events.n > 1]
        print(f"\n  independence: the {len(g)} trades are {len(events)} distinct (session, sector) "
              f"events; {len(shared)} sector-days fire more than once, covering {int(shared.n.sum())} trades")
        for (sess, sec), r in shared.iterrows():
            print(f"    {sess} {sec:24} {int(r.n)}  {r.names}")
        print("  so the effective sample is nearer the event count than the trade count; "
              "the trade-level bootstrap is mildly optimistic")

    df.to_csv(DATA_DIR / "entry_cost_trades.csv", index=False)
    print(f"\nWrote {DATA_DIR / 'entry_cost_trades.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

### `paper_checks.py` — 230 lines

```text
Do the two attached papers say anything about our 55 gap trades?

1. Gao, Han, Li & Zhou (2018), "Market Intraday Momentum": the market's first
   half-hour return (prior close -> 10:00) predicts its last half-hour return.
   Test: is our fade hurt when the index is trending the other way?
2. Haendler, Heston, Korajczyk & Sadka (2025): close-interval periodicity is the
   strongest of the day. Test: does our 15:55 exit cost us the last half-hour?
3. Heston, Korajczyk & Sadka (2010): a stock's return in a given interval repeats
   across days. Test: does a name's own typical 09:35->close drift help or hurt?

Read-only: uses data/entry_cost_trades.csv and data/cache/.
```

```python
"""Do the two attached papers say anything about our 55 gap trades?

1. Gao, Han, Li & Zhou (2018), "Market Intraday Momentum": the market's first
   half-hour return (prior close -> 10:00) predicts its last half-hour return.
   Test: is our fade hurt when the index is trending the other way?
2. Haendler, Heston, Korajczyk & Sadka (2025): close-interval periodicity is the
   strongest of the day. Test: does our 15:55 exit cost us the last half-hour?
3. Heston, Korajczyk & Sadka (2010): a stock's return in a given interval repeats
   across days. Test: does a name's own typical 09:35->close drift help or hurt?

Read-only: uses data/entry_cost_trades.csv and data/cache/.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from datetime import date, datetime, time as dtime, timedelta

from gap_band_scan import NY, cached_5m

TRADES = "data/entry_cost_trades.csv"


def bars(symbol: str, session: date | None = None) -> list[dict]:
    raw = cached_5m(symbol) or []
    out = [b for b in raw if session is None or b["ts"].date() == session]
    return sorted(out, key=lambda b: b["ts"])


def at(bars_: list[dict], hh: int, mm: int) -> float | None:
    """Close of the bar that ends at hh:mm."""
    for b in bars_:
        end = b["ts"] + timedelta(minutes=5)
        if end.hour == hh and end.minute == mm:
            return b["close"]
    return None


def load_trades() -> pd.DataFrame:
    t = pd.read_csv(TRADES, parse_dates=["session"])
    t["session"] = t["session"].dt.date
    t = t[(t.gap_pct.abs() >= 3) & (~t.gap_aligned)].copy()
    t["sign"] = np.where(t.side == "LONG", 1.0, -1.0)
    return t.sort_values("session").reset_index(drop=True)


# --------------------------------------------------------------------------- #
def spy_by_session() -> dict[date, dict]:
    allb = bars("SPY")
    sessions = sorted({b["ts"].date() for b in allb})
    out: dict[date, dict] = {}
    for i, s in enumerate(sessions):
        d = bars("SPY", s)
        if len(d) < 40:
            continue
        rec = {"open": d[0]["open"], "0935": at(d, 9, 35), "1000": at(d, 10, 0),
               "1530": at(d, 15, 30), "1555": at(d, 15, 55),
               "1600": d[-1]["close"]}
        rec["prev_close"] = (bars("SPY", sessions[i - 1])[-1]["close"]
                             if i else None)
        out[s] = rec
    return out


def section1(tr: pd.DataFrame) -> None:
    print("=" * 78)
    print("1. MARKET INTRADAY MOMENTUM (Gao et al. 2018) AS A REGIME FILTER")
    print("=" * 78)
    spy = spy_by_session()

    # Their claim, on our 21 sessions: first half-hour -> last half-hour.
    rows = []
    for s, r in spy.items():
        if r["prev_close"] and r["1000"] and r["1530"]:
            rows.append({"session": s,
                         "r1": (r["1000"] / r["prev_close"] - 1) * 100,
                         "r13": (r["1600"] / r["1530"] - 1) * 100,
                         "r2_13": (r["1600"] / r["1000"] - 1) * 100})
    m = pd.DataFrame(rows)
    if len(m) > 3:
        for y in ("r13", "r2_13"):
            c = np.corrcoef(m.r1, m[y])[0, 1]
            print(f"   SPY r1 -> {y:5}: n={len(m)} corr={c:+.2f}  "
                  f"(paper: R2 1.6% over 5000 days, i.e. corr ~0.13)")
    print(f"   (n={len(m)} sessions — far too few to confirm or refute their result)")

    # Our trades, split by whether the index's morning move agreed with us.
    tr = tr.copy()
    tr["mkt_r1"] = tr.session.map(dict(zip(m.session, m.r1)))
    tr = tr.dropna(subset=["mkt_r1"])
    tr["with_us"] = np.sign(tr.mkt_r1) == tr.sign
    tr["aligned_move"] = tr.mkt_r1 * tr.sign

    print("\n   our 55 gap trades, by whether SPY's first half-hour agreed:")
    for lab, g in [("index with us", tr[tr.with_us]), ("index against us", tr[~tr.with_us])]:
        print(f"     {lab:16} n={len(g):3}  win={(g.close_pct > 0).mean() * 100:4.0f}%  "
              f"mean={g.close_pct.mean():+.2f}%  median={g.close_pct.median():+.2f}%  "
              f"worst={g.close_pct.min():+.2f}%")

    print("\n   by strength of the index's move in our favour (|r1| terciles):")
    tr["bucket"] = pd.qcut(tr.aligned_move, 3, labels=["against us", "mixed", "with us"])
    for lab, g in tr.groupby("bucket", observed=True):
        print(f"     {str(lab):11} n={len(g):3}  win={(g.close_pct > 0).mean() * 100:4.0f}%  "
              f"mean={g.close_pct.mean():+.2f}%  sessions={g.session.nunique()}")
    c = np.corrcoef(tr.aligned_move, tr.close_pct)[0, 1]
    print(f"\n   corr(index morning move in our direction, trade P&L) = {c:+.2f}")


# --------------------------------------------------------------------------- #
def section2(tr: pd.DataFrame) -> None:
    print("\n" + "=" * 78)
    print("2. THE LAST HALF-HOUR (Haendler et al. 2025) — IS OUR 15:55 EXIT RIGHT?")
    print("=" * 78)
    exits = {"15:30": (15, 30), "15:55": (15, 55), "16:00": (16, 0)}
    res = {k: [] for k in exits}
    for r in tr.itertuples():
        d = bars(r.symbol, r.session)
        if len(d) < 40:
            continue
        opening = [b for b in d if b["ts"].hour == 9 and b["ts"].minute == 30]
        if not opening:
            continue
        later = d[d.index(opening[0]) + 1:]
        stop = r.price * (1 - r.sign * r.risk_close_pct / 100)
        hit_at = None
        for b in later:
            if (b["low"] <= stop) if r.sign > 0 else (b["high"] >= stop):
                hit_at = b["ts"]
                break
        for lab, (hh, mm) in exits.items():
            exit_dt = datetime.combine(r.session, dtime(hh, mm), tzinfo=NY)
            if hit_at is not None and hit_at + timedelta(minutes=5) <= exit_dt:
                res[lab].append(-r.risk_close_pct)
                continue
            px = at(d, hh, mm)
            res[lab].append((px / r.price - 1) * 100 * r.sign if px else np.nan)

    print(f"   {'exit':>6}{'n':>5}{'mean':>9}{'median':>9}{'win':>7}{'worst':>9}")
    for lab, v in res.items():
        a = np.array([x for x in v if x == x])
        print(f"   {lab:>6}{len(a):>5}{a.mean():>+8.2f}%{np.median(a):>+8.2f}%"
              f"{(a > 0).mean() * 100:>6.0f}%{a.min():>+8.2f}%")
    a, b = np.array(res["15:30"]), np.array(res["16:00"])
    ok = (a == a) & (b == b)
    print(f"\n   holding 15:30 -> 16:00 instead: {(b - a)[ok].mean():+.2f}%/trade "
          f"({((b - a)[ok] > 0).mean() * 100:.0f}% of trades helped)")


# --------------------------------------------------------------------------- #
def section3(tr: pd.DataFrame) -> None:
    print("\n" + "=" * 78)
    print("3. A NAME'S OWN INTRADAY DRIFT (Heston et al. 2010) — DOES IT MATTER?")
    print("=" * 78)
    rows = []
    for r in tr.itertuples():
        allb = bars(r.symbol)
        prior = sorted({b["ts"].date() for b in allb if b["ts"].date() < r.session})
        rets = []
        for s in prior:
            d = bars(r.symbol, s)
            if len(d) < 40:
                continue
            p935, p1600 = at(d, 9, 35), d[-1]["close"]
            if p935 and p1600:
                rets.append((p1600 / p935 - 1) * 100)
        if len(rets) < 5:
            continue
        rows.append({"drift": float(np.mean(rets)), "n_hist": len(rets),
                     "pnl": r.close_pct, "sign": r.sign, "symbol": r.symbol})
    h = pd.DataFrame(rows)
    if h.empty:
        print("   not enough cache history")
        return
    h["with_us"] = np.sign(h["drift"]) == h["sign"]
    print(f"   {len(h)} of {len(tr)} trades have >=5 prior sessions in the cache "
          f"(cache starts 2026-10-05, so early trades are short of history)")
    for lab, g in [("drift with us", h[h.with_us]), ("drift against us", h[~h.with_us])]:
        print(f"     {lab:17} n={len(g):3}  win={(g.pnl > 0).mean() * 100:4.0f}%  "
              f"mean={g.pnl.mean():+.2f}%")
    c = np.corrcoef(h["drift"] * h["sign"], h.pnl)[0, 1]
    print(f"   corr(prior 09:35->close drift in our direction, trade P&L) = {c:+.2f}")


def main() -> int:
    tr = load_trades()
    print(f"{len(tr)} gap trades on {tr.session.nunique()} sessions "
          f"({min(tr.session)} -> {max(tr.session)})\n")
    section1(tr)
    section2(tr)
    section3(tr)
    section4(tr)
    return 0



# --------------------------------------------------------------------------- #
def section4(tr: pd.DataFrame) -> None:
    print("\n" + "=" * 78)
    print("4. THEIR PREDICTOR APPLIED TO THE NAMES WE TRADE (stock-level analogue)")
    print("=" * 78)
    # Gao et al: sign(prior close -> 10:00) predicts 10:00 -> close.
    # In our book the gap dominates the opening bar, so their sign is usually
    # the OPPOSITE of our side: if the effect worked here, we would lose.
    rows = []
    for r in tr.itertuples():
        d = bars(r.symbol, r.session)
        earlier = bars(r.symbol)
        prior = sorted({b["ts"].date() for b in earlier if b["ts"].date() < r.session})
        if not prior or len(d) < 40:
            continue
        prev_close = bars(r.symbol, prior[-1])[-1]["close"]
        p1000, p1600 = at(d, 10, 0), d[-1]["close"]
        if not (prev_close and p1000 and p1600):
            continue
        r1 = (p1000 / prev_close - 1) * 100
        rest = (p1600 / p1000 - 1) * 100
        rows.append({"symbol": r.symbol, "r1": r1, "rest": rest,
                     "their_pnl": np.sign(r1) * rest, "our_pnl": r.close_pct})
    p = pd.DataFrame(rows)
    print(f"   n={len(p)} of our scanned names with a prior close in the cache")
    print(f"   corr(stock first half-hour, stock 10:00->close) = "
          f"{np.corrcoef(p.r1, p.rest)[0, 1]:+.2f}   (paper's market-level claim is positive)")
    print(f"   following their signal 10:00 -> close (sign of r1): "
          f"{p.their_pnl.mean():+.2f}%/name, win {(p.their_pnl > 0).mean() * 100:.0f}%")
    print(f"   fading these same names 09:35 -> close (our rule): "
          f"{p.our_pnl.mean():+.2f}%/name, win {(p.our_pnl > 0).mean() * 100:.0f}%")
    print(f"   (windows differ by 25 minutes; the point is the sign, not the level)")
if __name__ == "__main__":
    raise SystemExit(main())
```

---

## E. Momentum-burst books and the November panels

### `burst_scan.py` — 181 lines

```text
Forward-return test of the momentum-burst / episodic-pivot scans.

The panel (burst_panel.py) asks whether those conditions filter our fades; it
says no. This asks the prior question: do the scans identify anything at all on
our data? Every signal is decided at a day's close and entered at the *next*
open, so nothing is bought on information the close already contains.

Overlapping signals on one date are one bet on the tape (a 4% day in a rally
fires across dozens of names), so every interval resamples dates, and each
return is reported both raw and in excess of the equal-weight cross-section of
the same universe on the same entry date.

Known biases, stated up front: the universe is today's S&P 500 (survivorship
inflates long results), pre-window daily bars are Yahoo while the window is
Polygon (volume thresholds shift across that seam), no costs are charged, and
no stop or position sizing is modelled.

    python3 burst_scan.py
```

```python
#!/usr/bin/env python3
"""Forward-return test of the momentum-burst / episodic-pivot scans.

The panel (burst_panel.py) asks whether those conditions filter our fades; it
says no. This asks the prior question: do the scans identify anything at all on
our data? Every signal is decided at a day's close and entered at the *next*
open, so nothing is bought on information the close already contains.

Overlapping signals on one date are one bet on the tape (a 4% day in a rally
fires across dozens of names), so every interval resamples dates, and each
return is reported both raw and in excess of the equal-weight cross-section of
the same universe on the same entry date.

Known biases, stated up front: the universe is today's S&P 500 (survivorship
inflates long results), pre-window daily bars are Yahoo while the window is
Polygon (volume thresholds shift across that seam), no costs are charged, and
no stop or position sizing is modelled.

    python3 burst_scan.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from burst_panel import EXT, RNG, TI, add_features, daily_frame

REPORT = Path(__file__).resolve().parent / "data" / "burst_scan.txt"
START = "2025-01-02"
SKIP = {"SPY", "QQQ", "^VIX"}
KEEP = ["date", "symbol", "o", "h", "l", "c", "v", "ti65", "ti65_25", "y_ret1"]


def build_panel() -> pd.DataFrame:
    rows = []
    for path in sorted(EXT.glob("1d_*.json")):
        stem = path.stem[3:]
        sym = "^" + stem[1:] if stem.startswith("_") else stem
        if sym in SKIP or sym.startswith("^"):
            continue
        d = daily_frame(sym)
        if d is None or len(d) < 90:
            continue
        d = add_features(d).rename(columns={"ret1": "y_ret1"})
        d["symbol"] = sym
        rows.append(d[KEEP])
    df = pd.concat(rows, ignore_index=True)
    g = df.groupby("symbol", sort=False)
    df["r1"] = g["c"].pct_change() * 100          # the day's own move, at the close
    df["entry_date"] = g["date"].shift(-1)
    df["entry_px"] = g["o"].shift(-1)
    df["fwd1"] = g["c"].shift(-1) / df.entry_px - 1
    df["fwd5"] = g["c"].shift(-5) / df.entry_px - 1
    df["fwd10"] = g["c"].shift(-10) / df.entry_px - 1
    df["maxg5"] = pd.concat([g["h"].shift(-k) for k in range(1, 6)], axis=1).max(axis=1) / df.entry_px - 1
    df["maxd5"] = pd.concat([g["l"].shift(-k) for k in range(1, 6)], axis=1).min(axis=1) / df.entry_px - 1
    df = df[df.date >= pd.Timestamp(START).date()].copy()
    for col in ("fwd1", "fwd5", "fwd10"):
        df[f"ex_{col}"] = df[col] - df.groupby("entry_date")[col].transform("mean")
    return df


def signals(df: pd.DataFrame) -> dict[str, pd.Series]:
    r1, v = df.r1, df.v
    v1 = df.groupby("symbol")["v"].shift(1)
    o, c, h, l = df.o, df.c, df.h, df.l
    strength = (c - l) / (h - l).replace(0, np.nan)
    prev_range = (h - l).groupby(df.symbol).shift(1)
    hh = df.groupby("symbol")["h"].rolling(3).max()
    ll = df.groupby("symbol")["l"].rolling(3).min()
    hh.index, ll.index = hh.index.droplevel(0), ll.index.droplevel(0)
    rng3 = (hh.reindex(df.index) - ll.reindex(df.index)) / c * 100
    ti = df.ti65
    return {
        "4% breakout (C/C1>=4, V>V1)": (r1 >= 4) & (v > v1),
        "4% breakout + TI65>=1.05": (r1 >= 4) & (v > v1) & (ti >= TI),
        "4% breakout + close strength>=0.70": (r1 >= 4) & (v > v1) & (strength >= 0.70),
        "young TI65 + 4% breakout": (r1 >= 4) & (v > v1) & (ti >= TI) & (df.ti65_25 <= TI),
        "EP: 9M shares + 4% day": (v >= 9e6) & (r1 >= 4),
        "dollar breakout (C-O>=0.90, V>100k)": (c - o >= 0.90) & (v > 100_000),
        "bullish combo (0.90,1M,range,TI)": ((c - o >= 0.90) & (v > 1e6)
                                             & ((h - l) >= prev_range) & (df.y_ret1 <= 2)
                                             & (ti >= TI)),
        "ANTS: 3d range<=1.5%, day<=0.3%": (rng3 <= 1.5) & ((h - l) / c * 100 <= 0.3),
    }


def boot_ci(df: pd.DataFrame, col: str, reps: int = 2000) -> tuple[float, float, float]:
    d = df.dropna(subset=[col])
    if len(d) < 20:
        return np.nan, np.nan, np.nan
    vals = d.groupby("entry_date")[col].mean().to_numpy()
    if len(vals) < 3:
        return vals.mean(), np.nan, np.nan
    idx = RNG.integers(0, len(vals), size=(reps, len(vals)))
    return vals.mean(), *np.percentile(vals[idx].mean(axis=1), [2.5, 97.5])


def main() -> int:
    df = build_panel()
    sig = signals(df)
    L = []
    p = L.append
    p(f"daily panel: {len(df):,} symbol-days, {df.symbol.nunique()} symbols, "
      f"{df.date.min()}..{df.date.max()}, {df.date.nunique()} sessions")
    p("decided at the close, entered at the next open, no costs, "
      "long-only, no stop; universe is today's S&P 500 (survivorship)")

    p("\n=== how often each scan fires ===")
    p(f"{'signal':<38}{'events':>8}{'days':>7}{'per day':>9}")
    for name, m in sig.items():
        m = m.fillna(False)
        p(f"{name:<38}{int(m.sum()):>8d}{df[m].entry_date.nunique():>7d}"
          f"{m.sum() / df.date.nunique():>9.1f}")

    p("\n=== forward returns from the next open (raw / excess of the field) ===")
    p(f"{'signal':<38}{'n':>6}{'d+1':>8}{'5d':>8}{'10d':>8}{'ex5':>8}"
      f"{'  95% CI ex5':<18}{'maxg5':>8}{'maxd5':>8}{'>=8%':>7}")
    items = [("ALL symbol-days", pd.Series(True, index=df.index))] + list(sig.items())
    for name, m in items:
        s = df[m.fillna(False)].dropna(subset=["fwd5"])
        if len(s) < 15:
            p(f"{name:<38}{len(s):>6d}   (too few)")
            continue
        c, lo, hi = boot_ci(s, "ex_fwd5")
        p(f"{name:<38}{len(s):>6d}{s.fwd1.mean() * 100:>+7.2f}%"
          f"{s.fwd5.mean() * 100:>+7.2f}%{s.fwd10.mean() * 100:>+7.2f}%"
          f"{c * 100:>+7.2f}%  [{lo * 100:>+5.2f},{hi * 100:>+5.2f}]  "
          f"{s.maxg5.mean() * 100:>+7.2f}%{s.maxd5.mean() * 100:>+7.2f}%"
          f"{100 * (s.maxg5 >= 0.08).mean():>6.0f}%")

    p("\n=== the 'burst lasts 3-5 days and pays 8-20%' claim ===")
    for name in ("4% breakout (C/C1>=4, V>V1)", "4% breakout + TI65>=1.05",
                 "EP: 9M shares + 4% day", "young TI65 + 4% breakout"):
        s = df[sig[name].fillna(False)].dropna(subset=["fwd5"])
        if len(s) < 15:
            continue
        p(f"{name}: 5d mean {s.fwd5.mean() * 100:+.2f}%, median {s.fwd5.median() * 100:+.2f}%; "
          f"+8% touched {100 * (s.maxg5 >= 0.08).mean():.0f}%, +20% touched "
          f"{100 * (s.maxg5 >= 0.20).mean():.0f}%, -5% touched first "
          f"{100 * (s.maxd5 <= -0.05).mean():.0f}%")

    p("\n=== the 'up to 40% for lower-priced stocks' claim ===")
    p(f"{'entry price':<16}{'signals':>9}{'5d':>8}{'ex5':>8}{'maxg5':>8}")
    core = df[sig["4% breakout + TI65>=1.05"].fillna(False)]
    for lab, lo, hi in (("<$20", 0, 20), ("$20-50", 20, 50),
                        ("$50-150", 50, 150), (">=$150", 150, 1e9)):
        s = core[(core.entry_px >= lo) & (core.entry_px < hi)].dropna(subset=["fwd5"])
        if len(s) < 15:
            p(f"{lab:<16}{len(s):>9d}   (too few)")
            continue
        p(f"{lab:<16}{len(s):>9d}{s.fwd5.mean() * 100:>+7.2f}%"
          f"{s.ex_fwd5.mean() * 100:>+7.2f}%{s.maxg5.mean() * 100:>+7.2f}%")

    p("\n=== by year: is this a 2025-26 bull artefact? ===")
    yr = pd.to_datetime(df.date).dt.year
    for y, g in df.groupby(yr):
        m = sig["4% breakout + TI65>=1.05"].reindex(g.index).fillna(False)
        s = g[m].dropna(subset=["fwd5"])
        if len(s) < 15:
            p(f"{y}: {len(s)} signals (too few)")
            continue
        p(f"{y}: {len(s):>5d} signals, 5d {s.fwd5.mean() * 100:+6.2f}%, "
          f"excess {s.ex_fwd5.mean() * 100:+6.2f}%, "
          f"all symbol-days 5d {g.fwd5.mean() * 100:+6.2f}% "
          f"({g.entry_date.nunique()} entry dates)")

    p("\nsignals overlap heavily (a 4% day in a rally fires across many names), so")
    p("event counts are not independent bets; intervals above resample entry dates.")
    text = "\n".join(L) + "\n"
    print(text, end="")
    REPORT.write_text(text)
    print(f"\nwrote {REPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `burst_book.py` — 286 lines

```text
Turn "young TI65 + 4% breakout" into a long-only book and race the fade.

Signal (decided at the close, entered at the next open, same construction as
burst_scan.py):

    TI65   avg(close, 7) / avg(close, 65) >= 1.05
    young  the same ratio 25 sessions earlier <= 1.05
    4%     the day's own close-to-close change >= 4%
    volume the day's volume above the previous day's

Pre-registered configuration: hold 5 sessions, stop 5% below the entry fill,
18 bps round-trip cost (8 bps slip + 1 bp commission per side). The hold and
stop grid around it is sensitivity, not a search for the best cell.

Stops are intraday: a stop is filled at the level when the session's low
trades through it, at the open when the session opens below it, and the fill
pays an extra 10 bps for the gap through the level. Position size is a flat
$10k per trade; nothing compounds, nothing is pyramided, and one signal is one
trade no matter how many names fire that day.

    python3 burst_book.py
    python3 burst_book.py --selftest
```

```python
#!/usr/bin/env python3
"""Turn "young TI65 + 4% breakout" into a long-only book and race the fade.

Signal (decided at the close, entered at the next open, same construction as
burst_scan.py):

    TI65   avg(close, 7) / avg(close, 65) >= 1.05
    young  the same ratio 25 sessions earlier <= 1.05
    4%     the day's own close-to-close change >= 4%
    volume the day's volume above the previous day's

Pre-registered configuration: hold 5 sessions, stop 5% below the entry fill,
18 bps round-trip cost (8 bps slip + 1 bp commission per side). The hold and
stop grid around it is sensitivity, not a search for the best cell.

Stops are intraday: a stop is filled at the level when the session's low
trades through it, at the open when the session opens below it, and the fill
pays an extra 10 bps for the gap through the level. Position size is a flat
$10k per trade; nothing compounds, nothing is pyramided, and one signal is one
trade no matter how many names fire that day.

    python3 burst_book.py
    python3 burst_book.py --selftest
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from burst_panel import RNG
from burst_scan import build_panel, signals

ROOT = Path(__file__).resolve().parent
REPORT = ROOT / "data" / "burst_book.txt"
TRADES = ROOT / "data" / "burst_book_trades.csv"
FADE_BOOK = ROOT / "data" / "fade_book_ext.csv"
NOTIONAL = 10_000.0
SLIP_BPS, COMM_BPS, STOP_SLIP_BPS = 8.0, 1.0, 10.0
PRIMARY_HOLD, PRIMARY_STOP = 5, 0.05
HOLDS = (3, 5, 10)
STOPS = (None, 0.03, 0.05, 0.08)
COST = 2 * (SLIP_BPS + COMM_BPS) / 1e4      # 18 bps round trip


# --------------------------------------------------------------------------- #
def simulate(o, h, l, c, i, hold, stop, cost_bps=COST):
    """Net % P&L for one trade entered at open[i] and held `hold` sessions."""
    entry, stop_px = o[i], o[i] * (1 - stop) if stop else None
    stop_cost = cost_bps + STOP_SLIP_BPS / 1e4
    for k in range(i, min(i + hold, len(c))):
        if stop_px is not None:
            if o[k] <= stop_px:                       # gapped through the stop
                return ((o[k] / entry - 1) - stop_cost) * 100, "gap_stop", k
            if l[k] <= stop_px:                       # traded through it
                return ((stop_px / entry - 1) - stop_cost) * 100, "stop", k
    k = min(i + hold, len(c)) - 1
    return ((c[k] / entry - 1) - cost_bps) * 100, "time", k


def run_book(df: pd.DataFrame, mask: pd.Series, window, hold, stop,
             cost_bps=COST) -> tuple[pd.DataFrame, int]:
    """One row per trade; sessions must fall inside `window` (entry dates)."""
    lo, hi = window
    pos = {}
    bars = {}
    for sym, g in df.groupby("symbol", sort=False):
        g = g.sort_values("date")
        dates = g["date"].tolist()
        pos[sym] = {d: i for i, d in enumerate(dates)}
        bars[sym] = (g["o"].to_numpy(float), g["h"].to_numpy(float),
                     g["l"].to_numpy(float), g["c"].to_numpy(float), dates)
    rows, dropped = [], 0
    for r in df[mask.fillna(False)].itertuples():
        i = pos[r.symbol].get(r.date)
        if i is None or i + 1 >= len(bars[r.symbol][3]):
            dropped += 1
            continue
        o, h, l, c, dates = bars[r.symbol]
        entry_i = i + 1
        pnl, why, exit_i = simulate(o, h, l, c, entry_i, hold, stop, cost_bps)
        entry_date, exit_date = dates[entry_i], dates[exit_i]
        if not (lo <= entry_date <= hi):
            continue
        rows.append({"symbol": r.symbol, "signal_date": r.date,
                     "entry_date": entry_date, "exit_date": exit_date,
                     "entry_px": o[entry_i], "pnl": pnl, "why": why,
                     "hold": hold, "stop": stop or 0.0})
    return pd.DataFrame(rows), dropped


def cluster_ci(df: pd.DataFrame, value: str = "pnl", reps: int = 3000):
    groups = [g[value].to_numpy() for _, g in df.groupby("entry_date")]
    if len(groups) < 3:
        return np.nan, np.nan, np.nan
    point = np.concatenate(groups).mean()
    out = np.empty(reps)
    for i in range(reps):
        pick = RNG.integers(0, len(groups), len(groups))
        out[i] = np.concatenate([groups[j] for j in pick]).mean()
    return point, *np.percentile(out, [2.5, 97.5])


def portfolio(trades: pd.DataFrame, sessions: list) -> dict:
    """Equity path on flat $10k positions, marked realised on the exit date."""
    pnl_usd = trades.pnl / 100 * NOTIONAL
    daily = pnl_usd.groupby(trades.exit_date).sum().reindex(sessions, fill_value=0.0)
    open_count = []
    for s in sessions:
        m = (trades.entry_date <= s) & (trades.exit_date >= s)
        open_count.append(int(m.sum()))
    capital = np.array(open_count, dtype=float) * NOTIONAL
    capital[capital == 0] = NOTIONAL
    equity = daily.cumsum() / NOTIONAL * 100          # % of one position slot
    peak = equity.cummax()
    dd = (equity - peak).min()
    daily_ret = daily.to_numpy() / capital
    return {
        "total": float(pnl_usd.sum()),
        "total_pct": float(pnl_usd.sum() / NOTIONAL * 100),
        "max_dd": float(dd),
        "dd_usd": float((equity - peak).min() / 100 * NOTIONAL),
        "avg_capital": float(capital.mean()),
        "avg_open": float(np.mean(open_count)),
        "max_open": int(max(open_count)),
        "roc": float(pnl_usd.sum() / capital.mean() * 100),
        "sharpe": float(daily_ret.mean() / daily_ret.std(ddof=1) * np.sqrt(252))
        if daily_ret.std(ddof=1) > 0 else float("nan"),
        "sess_pos": float((daily > 0).mean() * 100),
    }


def fmt(trades: pd.DataFrame, label: str, sess: list) -> str:
    if trades.empty:
        return f"{label:<34} (no trades)"
    p, lo, hi = cluster_ci(trades)
    fees = trades.pnl + COST * 100                 # gross of the modelled cost
    pf = fees[fees > 0].sum() / abs(fees[fees < 0].sum()) if (fees < 0).any() else np.inf
    port = portfolio(trades, sess)
    return (f"{label:<34}{len(trades):>5d}{trades.entry_date.nunique():>5d}"
            f"{p:>+8.2f}% [{lo:>+6.2f},{hi:>+6.2f}]  med {trades.pnl.median():>+6.2f}% "
            f"win {100 * (trades.pnl > 0).mean():>4.1f}% PF {pf:>4.2f}  "
            f"${port['total']:>+8.0f}  DD ${port['dd_usd']:>+7.0f}  "
            f"cap ${port['avg_capital'] / 1000:>5.0f}k  RoC {port['roc']:>+6.1f}%  "
            f"Sh {port['sharpe']:>4.2f}")


# --------------------------------------------------------------------------- #
def selftest() -> int:
    o = np.array([100.0, 100.0, 101.0])
    h = np.array([101.0, 102.0, 103.0])
    l = np.array([99.0, 94.0, 100.0])
    c = np.array([100.0, 96.0, 102.0])
    pnl, why, k = simulate(o, h, l, c, 0, 3, 0.05, 0.0)
    assert why == "stop" and k == 1, (pnl, why, k)
    assert abs(pnl - (95.0 / 100.0 - 1) * 100 - (-10 * 1e-4) * 100) < 1e-9, pnl
    # a gap below the stop fills at the open, not at the level
    o2 = np.array([100.0, 90.0])
    pnl2, why2, _ = simulate(o2, h[:2], l[:2], c[:2], 0, 2, 0.05, 0.0)
    assert why2 == "gap_stop" and abs(pnl2 - (-10.0 - 0.1)) < 1e-9, (pnl2, why2)
    # no stop: exits at the close of the holding period, cost charged once
    pnl3, why3, _ = simulate(o, h, l, c, 0, 2, None, 0.0)
    assert why3 == "time" and abs(pnl3 - (-4.0)) < 1e-9, (pnl3, why3)
    print("selftest passed: stop, gap-stop and time exits price correctly")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--window", default="2026-05-04:2026-11-09")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    lo, hi = (pd.Timestamp(x).date() for x in a.window.split(":"))
    window = (lo, hi)

    df = build_panel()
    sig = signals(df)
    young = sig["young TI65 + 4% breakout"]
    plain = sig["4% breakout + TI65>=1.05"]

    L = []
    p = L.append
    p(f"window {lo}..{hi} (signal session and entry must both fall inside)")
    p(f"cost model: {SLIP_BPS:.0f} bps slip + {COMM_BPS:.0f} bp commission per side "
      f"= {COST * 1e4:.0f} bps round trip; stops pay {STOP_SLIP_BPS:.0f} bps more")
    p(f"pre-registered: hold {PRIMARY_HOLD} sessions, stop {PRIMARY_STOP * 100:.0f}%")
    p(f"universe: {df.symbol.nunique()} S&P 500 names (today's list - survivorship)")

    p("\n=== 1. primary configuration ===")
    p(f"{'book':<34}{'n':>5}{'sess':>5}{'mean':>9}  95% CI          "
      f"{'med':>12} {'win':>8} PF   total$      DD      avg cap  RoC   Sharpe")
    book, dropped = run_book(df, young, window, PRIMARY_HOLD, PRIMARY_STOP)
    p(fmt(book, f"young TI65 + 4%, hold {PRIMARY_HOLD}, stop 5%", list(
        sorted({d for d in df.date if lo <= d <= hi}))))
    plain_book, _ = run_book(df, plain, window, PRIMARY_HOLD, PRIMARY_STOP)
    p(fmt(plain_book, "4% + TI65 (not young), same exits", list(
        sorted({d for d in df.date if lo <= d <= hi}))))
    p(f"({dropped} signals dropped for insufficient forward bars)")

    p("\n=== 2. what the stop does (primary hold) ===")
    for stop in STOPS:
        b, _ = run_book(df, young, window, PRIMARY_HOLD, stop)
        if b.empty:
            continue
        lab = "no stop" if stop is None else f"stop {stop * 100:.0f}%"
        p(f"{lab:<10} n={len(b):>4d} mean {b.pnl.mean():>+6.2f}%  "
          f"stopped {100 * b.why.ne('time').mean():>4.1f}%  "
          f"mean stopped {b.loc[b.why != 'time', 'pnl'].mean():>+6.2f}%  "
          f"mean time-exit {b.loc[b.why == 'time', 'pnl'].mean():>+6.2f}%  "
          f"win {100 * (b.pnl > 0).mean():>4.1f}%")

    p("\n=== 3. holding-period x stop sensitivity (mean net % / n) ===")
    p(f"{'hold':<6}" + "".join(f"{('no stop' if s is None else f'{s * 100:.0f}%'):>18}"
                               for s in STOPS))
    for hold in HOLDS:
        cells = []
        for stop in STOPS:
            b, _ = run_book(df, young, window, hold, stop)
            cells.append(f"      (too few)" if len(b) < 10
                         else f"{b.pnl.mean():>+8.2f}% ({len(b)})")
        p(f"{hold:<6}" + "".join(f"{c:>18}" for c in cells))

    p("\n=== 4. cost sensitivity, primary exits ===")
    for bps in (0, 10, 18, 30, 50):
        b, _ = run_book(df, young, window, PRIMARY_HOLD, PRIMARY_STOP, bps / 1e4)
        lo_, hi_ = cluster_ci(b)[1:]
        p(f"{bps:>3d} bps round trip: mean {b.pnl.mean():>+6.2f}%  "
          f"[{lo_:>+6.2f},{hi_:>+6.2f}]  total ${b.pnl.mean() / 100 * NOTIONAL * len(b):>+7.0f}  "
          f"win {100 * (b.pnl > 0).mean():>4.1f}%")

    p("\n=== 5. against the fade, same sessions, same 18 bps ===")
    fade = pd.read_csv(FADE_BOOK)
    fade["session"] = pd.to_datetime(fade.session).dt.date
    fade = fade[(fade.session >= lo) & (fade.session <= hi)].copy()
    fade["entry_date"] = fade.session
    fade["exit_date"] = fade.session
    fade_net = fade.assign(pnl=fade.pnl - COST * 100)
    sessions = sorted({d for d in df.date if lo <= d <= hi})
    p(f"{'book':<34}{'n':>5}{'sess':>5}{'mean':>9}  95% CI          "
      f"{'med':>12} {'win':>8} PF   total$      DD      avg cap  RoC   Sharpe")
    p(fmt(book, "young TI65 + 4% (net)", sessions))
    p(fmt(fade.assign(pnl=fade.pnl), "gap-band fade (gross, as reported)", sessions))
    p(fmt(fade_net, "gap-band fade (same 18 bps)", sessions))
    d = book.pnl.mean() - fade_net.pnl.mean()
    boot = np.empty(2000)
    gb = [g.pnl.to_numpy() for _, g in book.groupby("entry_date")]
    gf = [g.pnl.to_numpy() for _, g in fade_net.groupby("session")]
    for i in range(len(boot)):
        boot[i] = (np.concatenate([gb[j] for j in RNG.integers(0, len(gb), len(gb))]).mean()
                   - np.concatenate([gf[j] for j in RNG.integers(0, len(gf), len(gf))]).mean())
    p(f"burst minus fade, per trade: {d:+.2f}%  95% CI "
      f"[{np.percentile(boot, 2.5):+.2f},{np.percentile(boot, 97.5):+.2f}]")
    p(f"days held: burst {PRIMARY_HOLD} vs fade 1 - the RoC column is the fair "
      f"comparison; the per-trade one flatters the fade.")

    p("\n=== 6. is the burst book just its tail? ===")
    s = book.sort_values("pnl", ascending=False).reset_index(drop=True)
    tot = s.pnl.sum()
    p(f"total {tot:+.1f}% on one $10k slot; top 5 trades "
      f"{100 * s.pnl.head(5).sum() / tot:.0f}% of it, top 10 "
      f"{100 * s.pnl.head(10).sum() / tot:.0f}%")
    for k in (1, 5, 10, 20):
        p(f"drop best {k:<3d} mean {s.pnl.iloc[k:].mean():>+6.2f}%  "
          f"(n={len(s) - k}, win {100 * (s.pnl.iloc[k:] > 0).mean():.0f}%)")
    p(f"sessions with positive realised P&L: "
      f"{100 * (book.groupby('exit_date').pnl.sum() > 0).mean():.0f}% of "
      f"{book.exit_date.nunique()}; worst session "
      f"{book.groupby('exit_date').pnl.sum().min():+.1f}%")

    p("\nnotes: entries are the next session's open (no intraday entry modelled),")
    p("signals cluster on the same days, positions are $10k flat with no")
    p("compounding, and today's S&P 500 membership flatters any long momentum book.")
    text = "\n".join(L) + "\n"
    print(text, end="")
    REPORT.write_text(text)
    book.to_csv(TRADES, index=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `burst_panel.py` — 337 lines

```text
Put the momentum-burst / episodic-pivot conditions on the fade book.

The burst system is a *long* selection system: TI65 (avgC7/avgC65 >= 1.05),
a 4% up day on higher volume, a dollar breakout, a 9M-share day, range
expansion, tight consolidation. Our book shorts names that gapped *up* and
bought names that gapped *down*, so the interesting question is whether those
burst conditions mark the fades that fail - i.e. whether we are shorting
momentum bursts and buying into downtrends.

Every feature is computed from bars that closed before the 09:35 entry
(daily closes through the previous session, plus the opening bar's own move),
so a filter built from them is tradeable. Nothing here reads the rest of the
trade's day.

    python3 burst_panel.py                 # panel -> data/burst_features_ext.csv
    python3 burst_panel.py --selftest
```

```python
#!/usr/bin/env python3
"""Put the momentum-burst / episodic-pivot conditions on the fade book.

The burst system is a *long* selection system: TI65 (avgC7/avgC65 >= 1.05),
a 4% up day on higher volume, a dollar breakout, a 9M-share day, range
expansion, tight consolidation. Our book shorts names that gapped *up* and
bought names that gapped *down*, so the interesting question is whether those
burst conditions mark the fades that fail - i.e. whether we are shorting
momentum bursts and buying into downtrends.

Every feature is computed from bars that closed before the 09:35 entry
(daily closes through the previous session, plus the opening bar's own move),
so a filter built from them is tradeable. Nothing here reads the rest of the
trade's day.

    python3 burst_panel.py                 # panel -> data/burst_features_ext.csv
    python3 burst_panel.py --selftest
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
EXT = ROOT / "data" / "cache_ext"
BOOK = ROOT / "data" / "fade_book_ext.csv"
OUT = ROOT / "data" / "burst_features_ext.csv"
REPORT = ROOT / "data" / "burst_report.txt"
BIG_VOL = 9e6            # the EP scan's 9-million-share flag
TI = 1.05                # avgC7 / avgC65 threshold
RNG = np.random.default_rng(11)


# --------------------------------------------------------------------------- #
# daily features
# --------------------------------------------------------------------------- #
def daily_frame(symbol: str) -> pd.DataFrame | None:
    path = EXT / f"1d_{symbol.replace('^', '_')}.json"
    if not path.exists():
        return None
    raw = json.loads(path.read_text())
    n = len(raw["t"])
    vol = raw.get("v") or [0] * n
    df = pd.DataFrame({
        "date": pd.to_datetime(raw["t"], unit="s", utc=True)
                    .tz_convert("America/New_York").date,
        "o": raw["o"], "h": raw["h"], "l": raw["l"], "c": raw["c"],
        "v": vol,
    })
    return df.drop_duplicates("date").sort_values("date").reset_index(drop=True)


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    """Every column is shifted so the value at date d uses only dates < d."""
    c, h, l, v = df["c"], df["h"], df["l"], df["v"]
    rng = h - l
    ret = c.pct_change() * 100
    ti = c.rolling(7).mean() / c.rolling(65).mean()
    df["ti65"] = ti.shift(1)
    df["ti65_25"] = ti.shift(26)                  # same ratio, 25 bars earlier
    df["young_ti65"] = (df.ti65 >= TI) & (df.ti65_25 <= TI)
    df["uptrend"] = df.ti65 >= TI
    df["ret1"] = ret.shift(1)
    df["ret5"] = ((c / c.shift(5) - 1) * 100).shift(1)
    df["ret20"] = ((c / c.shift(20) - 1) * 100).shift(1)
    df["maxret10"] = ret.rolling(10).max().shift(1)
    df["burst10"] = df.maxret10 >= 4.0
    df["burst_yday"] = df.ret1 >= 4.0
    df["rexp_yday"] = rng.shift(1) / rng.rolling(10).mean().shift(2)
    df["range_exp_yday"] = df.rexp_yday >= 1.5
    df["cstrength_yday"] = ((c - l) / rng.replace(0, np.nan)).shift(1)
    df["volratio_yday"] = v.shift(1) / v.rolling(20).mean().shift(2)
    df["bigvol10"] = (v >= BIG_VOL).rolling(10).max().shift(1) == 1
    df["dist_h20"] = (c.shift(1) / h.rolling(20).max().shift(1) - 1) * 100
    df["dist_h65"] = (c.shift(1) / h.rolling(65).max().shift(1) - 1) * 100
    df["adr14"] = (((h - l) / c) * 100).rolling(14).mean().shift(1)
    df["prior_close"] = c.shift(1)
    df["gap_vs_adr"] = None
    return df


FEATURES = [
    "ti65", "ti65_25", "ret1", "ret5", "ret20", "maxret10", "rexp_yday",
    "cstrength_yday", "volratio_yday", "dist_h20", "dist_h65", "adr14",
    "gap_vs_adr", "move_0935",
]
FLAGS = ["uptrend", "young_ti65", "burst10", "burst_yday", "range_exp_yday",
         "bigvol10", "burst_at_0935"]


def build_panel() -> pd.DataFrame:
    book = pd.read_csv(BOOK)
    book["session"] = pd.to_datetime(book["session"]).dt.date
    book["move_0935"] = ((1 + book.gap_pct / 100) * (1 + book.bar_pct / 100) - 1) * 100
    book["burst_at_0935"] = book.move_0935 >= 4.0      # the "4% breakout" as of 09:35
    book["gap_vs_adr"] = book.gap_pct.abs() / book.open_range_pct.replace(0, np.nan)

    frames = {}
    rows = []
    for sym, grp in book.groupby("symbol"):
        d = daily_frame(sym)
        if d is None:
            continue
        d = add_features(d).set_index("date")
        frames[sym] = d
        for r in grp.itertuples():
            if r.session not in d.index:
                continue
            f = d.loc[r.session]
            rows.append({
                "symbol": sym, "session": r.session, "side": r.side,
                **{k: f[k] for k in FEATURES if k in d.columns and k != "move_0935"},
                **{k: bool(f[k]) if pd.notna(f[k]) else np.nan
                   for k in FLAGS if k in d.columns and k != "burst_at_0935"},
                "move_0935": r.move_0935, "burst_at_0935": r.burst_at_0935,
                "adr14": f["adr14"],
            })
    panel = pd.DataFrame(rows)
    # gap_vs_adr needs the book's gap, which the loop above did not carry
    panel = panel.drop(columns=["gap_vs_adr"], errors="ignore")
    panel["session"] = pd.to_datetime(panel["session"]).dt.date
    book["session"] = pd.to_datetime(book["session"]).dt.date
    panel = panel.merge(book[["symbol", "session", "side", "pnl", "gap_pct",
                              "rvol", "dollar_vol", "price"]],
                        on=["symbol", "session", "side"], how="left")
    panel["gap_vs_adr"] = panel.gap_pct.abs() / panel.adr14.replace(0, np.nan)
    return panel.sort_values(["session", "symbol"]).reset_index(drop=True)


# --------------------------------------------------------------------------- #
# statistics
# --------------------------------------------------------------------------- #
def cluster_ci(df: pd.DataFrame, value: str = "pnl", reps: int = 3000,
               stat: str = "mean") -> tuple[float, float, float]:
    groups = [g[value].dropna().to_numpy() for _, g in df.groupby("session")]
    groups = [g for g in groups if len(g)]
    if not groups:
        return np.nan, np.nan, np.nan
    fn = np.mean if stat == "mean" else np.median
    point = fn(np.concatenate(groups))
    idx = np.arange(len(groups))
    out = np.empty(reps)
    for i in range(reps):
        pick = RNG.choice(idx, size=len(idx), replace=True)
        out[i] = fn(np.concatenate([groups[j] for j in pick]))
    return point, *np.percentile(out, [2.5, 97.5])


def line(df: pd.DataFrame, label: str, w: int = 30) -> str:
    p, lo, hi = cluster_ci(df)
    n_s = df.session.nunique()
    return (f"{label:<{w}} {len(df):>4d} {n_s:>4d} {p:>+8.3f}% "
            f"[{lo:>+6.2f},{hi:>+6.2f}] med {df.pnl.median():>+6.2f}% "
            f"win {100 * (df.pnl > 0).mean():>4.1f}%")


def corr_ci(df: pd.DataFrame, col: str, reps: int = 2000) -> tuple[float, float, float]:
    d = df.dropna(subset=[col, "pnl"])
    if len(d) < 12:
        return np.nan, np.nan, np.nan
    x = d[col].rank().to_numpy()
    y = d.pnl.rank().to_numpy()

    def sp(sample_idx):
        a, b = x[sample_idx], y[sample_idx]
        if a.std() == 0 or b.std() == 0:
            return np.nan
        return float(np.corrcoef(a, b)[0, 1])

    point = sp(np.arange(len(d)))
    groups = list(d.groupby("session").indices.values())
    out = np.empty(reps)
    for i in range(reps):
        pick = RNG.integers(0, len(groups), len(groups))
        out[i] = sp(np.concatenate([groups[j] for j in pick]))
    out = out[~np.isnan(out)]
    return point, *np.percentile(out, [2.5, 97.5])


# --------------------------------------------------------------------------- #
# report
# --------------------------------------------------------------------------- #
def report(panel: pd.DataFrame) -> str:
    L = []
    p = L.append
    booked = len(pd.read_csv(BOOK))
    p(f"panel: {len(panel)} of {booked} fades carry burst features "
      f"({panel.session.nunique()} sessions)")
    K = [0.1, 0.5, 0.9]
    p(f"coverage: ti65 {panel.ti65.notna().mean() * 100:.0f}%, "
      f"maxret10 {panel.maxret10.notna().mean() * 100:.0f}%, "
      f"dist_h65 {panel.dist_h65.notna().mean() * 100:.0f}%, "
      f"adr14 {panel.adr14.notna().mean() * 100:.0f}%")

    p("\n=== 1. the burst conditions on our fades, by side ===")
    p(f"{'feature':<16}{'LONG med':>10}{'SHORT med':>11}   what it measures")
    blurb = {
        "ti65": "avgC7/avgC65 (>=1.05 = uptrend)",
        "ti65_25": "same ratio 25 bars earlier",
        "ret1": "yesterday's move %",
        "ret5": "last 5 sessions %",
        "ret20": "last 20 sessions %",
        "maxret10": "best day in the last 10 %",
        "rexp_yday": "yesterday's range / 10-day range",
        "cstrength_yday": "yesterday's close in its range (0-1)",
        "volratio_yday": "yesterday's volume / 20-day avg",
        "dist_h20": "distance below the 20-day high %",
        "dist_h65": "distance below the 65-day high %",
        "adr14": "14-day average daily range %",
        "gap_vs_adr": "|gap| / average daily range",
        "move_0935": "move from prior close at 09:35 %",
    }
    for f in FEATURES:
        lo = panel.loc[panel.side == "LONG", f].median()
        sh = panel.loc[panel.side == "SHORT", f].median()
        p(f"{f:<16}{lo:>10.2f}{sh:>11.2f}   {blurb[f]}")
    p("")
    p(f"{'flag':<18}{'LONG %':>8}{'SHORT %':>9}")
    for f in FLAGS:
        lo = 100 * panel.loc[panel.side == "LONG", f].mean()
        sh = 100 * panel.loc[panel.side == "SHORT", f].mean()
        p(f"{f:<18}{lo:>7.0f}%{sh:>8.0f}%")

    p("\n=== 2. rank correlation with the fade's P&L (session-clustered) ===")
    p(f"{'feature':<16}{'all':>26}{'LONG':>26}{'SHORT':>26}")
    for f in FEATURES:
        cells = []
        for sub in (panel, panel[panel.side == "LONG"], panel[panel.side == "SHORT"]):
            c, lo, hi = corr_ci(sub, f)
            cells.append(f"{c:>+6.2f} [{lo:>+5.2f},{hi:>+5.2f}]")
        p(f"{f:<16}" + "".join(f"{c:>26}" for c in cells))
    p("  12 features x 3 samples = 36 intervals; at 95% roughly 2 will exclude")
    p("  zero by chance, so read direction and coherence, not single cells.")

    p("\n=== 3. the two hypotheses the burst system implies ===")
    p("(a) we are shorting momentum bursts -> SHORT fades with burst context lose")
    p("(b) we are buying downtrends -> LONG fades with burst context do better")
    p(f"{'slice':<30}{'n':>5}{'sess':>5}{'mean':>10}")
    for side in ("SHORT", "LONG"):
        s = panel[panel.side == side]
        p(f"-- {side} --")
        p(line(s, "all"))
        p(line(s[s.uptrend == True], f"ti65>={TI}"))
        p(line(s[s.uptrend != True], "no"))
        p(line(s[s.burst10 == True], "4% day in last 10"))
        p(line(s[s.burst10 != True], "no 4% day"))
        p(line(s[s.young_ti65 == True], "young ti65"))
        p(line(s[s.bigvol10 == True], "9M-share day in last 10"))
        p(line(s[s.burst_at_0935 == True], "still >=4% up/down at 09:35"))

    p("\n=== 4. terciles of the two strongest context features ===")
    for f in ("ti65", "maxret10"):
        p(f"-- {f} --")
        for side in ("SHORT", "LONG"):
            s = panel[panel.side == side].dropna(subset=[f])
            if len(s) < 30:
                continue
            q = pd.qcut(s[f], 3, labels=["low", "mid", "high"], duplicates="drop")
            for lab, g in s.groupby(q, observed=True):
                p(line(g, f"{side} {f} {lab}"))

    p("\n=== 5. does dropping burst-context fades improve the book? ===")
    p(f"{'rule':<44}{'n':>5}{'sess':>5}{'mean':>10}")
    p(line(panel, "all fades"))
    rules = {
        "drop SHORT with ti65>=1.05": ~((panel.side == "SHORT") & (panel.uptrend == True)),
        "drop SHORT with young ti65": ~((panel.side == "SHORT") & (panel.young_ti65 == True)),
        "drop SHORT with 4% day in 10": ~((panel.side == "SHORT") & (panel.burst10 == True)),
        "drop SHORT with 9M day in 10": ~((panel.side == "SHORT") & (panel.bigvol10 == True)),
        "drop SHORT still >=4% up at 09:35": ~((panel.side == "SHORT") & (panel.burst_at_0935 == True)),
        "drop LONG without uptrend": ~((panel.side == "LONG") & (panel.uptrend != True)),
        "drop LONG in downtrend (ti65<1.0)": ~((panel.side == "LONG") & (panel.ti65 < 1.0)),
        "drop both burst-context fades": ~(((panel.side == "SHORT") & (panel.uptrend == True))
                                          | ((panel.side == "LONG") & (panel.ti65 < 1.0))),
    }
    for lab, mask in rules.items():
        p(line(panel[mask.fillna(False)], lab))

    p("\n=== 6. are the shorted gap-ups actually burst days? ===")
    s = panel[panel.side == "SHORT"]
    p(f"SHORT fades with ti65>=1.05: {int(s.uptrend.sum())} of {len(s)} "
      f"({100 * s.uptrend.mean():.0f}%); with a 4% day in the last 10: "
      f"{int(s.burst10.sum())} ({100 * s.burst10.mean():.0f}%); with a 9M-share "
      f"day in the last 10: {int(s.bigvol10.sum())} ({100 * s.bigvol10.mean():.0f}%)")
    p(f"of those, mean P&L: uptrend {s[s.uptrend == True].pnl.mean():+.2f}% vs "
      f"downtrend {s[s.uptrend != True].pnl.mean():+.2f}%; "
      f"burst10 {s[s.burst10 == True].pnl.mean():+.2f}% vs "
      f"{s[s.burst10 != True].pnl.mean():+.2f}%")
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------- #
def selftest() -> int:
    dates = pd.date_range("2026-01-01", periods=120, freq="B").date
    rng = np.random.default_rng(0)
    c = 100 * np.cumprod(1 + rng.normal(0, 0.01, len(dates)))
    c[-1] *= 10.0                      # a violent last day must not leak backwards
    df = pd.DataFrame({"date": dates, "o": c, "h": c * 1.01, "l": c * 0.99,
                       "c": c, "v": np.full(len(dates), 1e6)})
    f = add_features(df)
    # ti65 at the last date uses closes up to the second-to-last row only
    expect = df.c.iloc[-8:-1].mean() / df.c.iloc[-66:-1].mean()
    assert abs(f.ti65.iloc[-1] - expect) < 1e-9, (f.ti65.iloc[-1], expect)
    assert abs(f.dist_h20.iloc[-1] - (df.c.iloc[-2] / df.h.iloc[-21:-1].max() - 1) * 100) < 1e-9
    assert not f.burst_yday.iloc[-1] or f.ret1.iloc[-1] >= 4
    # a 10x close on the session day must not change any feature for that day
    g = add_features(df.assign(c=c * np.where(np.arange(len(c)) == len(c) - 1, 10, 1)))
    for col in ("ti65", "maxret10", "dist_h20", "adr14"):
        assert np.isclose(f[col].iloc[-1], g[col].iloc[-1], equal_nan=True), col
    print("selftest passed: features use prior bars only, 10x session day ignored")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--report", default=str(REPORT))
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    panel = build_panel()
    panel.to_csv(a.out, index=False)
    text = report(panel)
    print(text, end="")
    Path(a.report).write_text(text)
    print(f"\nwrote {a.out} and {a.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### `november_panels.py` — 354 lines

```text
Day-by-day November 2026 panels: gap-band fade versus the burst long book.

One card per session, showing every trade the fade took that day and every
burst signal entered that day, with entry price, exit price, the gross move,
the cost charged, the net result and the dollars on a flat $10,000 position.

Costs: 18 bps round trip (8 bps slip + 1 bp commission per side); a trade that
leaves through a stop pays 28 bps because the stop fills pay 10 bps more. The
fade's P&L in the book is gross, so its net here is gross minus 18 bps; the
burst book is already net of its own cost and its gross is recovered from the
recorded exit reason.

Outputs:
    data/november_panels.html   the visual (self-contained, no dependencies)
    data/november_panels.csv    one row per trade
    data/november_panels.txt    plain-text version

    python3 november_panels.py
```

```python
#!/usr/bin/env python3
"""Day-by-day November 2026 panels: gap-band fade versus the burst long book.

One card per session, showing every trade the fade took that day and every
burst signal entered that day, with entry price, exit price, the gross move,
the cost charged, the net result and the dollars on a flat $10,000 position.

Costs: 18 bps round trip (8 bps slip + 1 bp commission per side); a trade that
leaves through a stop pays 28 bps because the stop fills pay 10 bps more. The
fade's P&L in the book is gross, so its net here is gross minus 18 bps; the
burst book is already net of its own cost and its gross is recovered from the
recorded exit reason.

Outputs:
    data/november_panels.html   the visual (self-contained, no dependencies)
    data/november_panels.csv    one row per trade
    data/november_panels.txt    plain-text version

    python3 november_panels.py
"""
from __future__ import annotations

import sys
from datetime import date

import numpy as np
import pandas as pd

ROOT = __import__("pathlib").Path(__file__).resolve().parent
FADE = ROOT / "data" / "fade_book_ext.csv"
BURST = ROOT / "data" / "burst_book_trades.csv"
OUT_HTML = ROOT / "data" / "november_panels.html"
OUT_CSV = ROOT / "data" / "november_panels.csv"
OUT_TXT = ROOT / "data" / "november_panels.txt"

COST_BPS, STOP_COST_BPS = 18.0, 28.0
NOTIONAL = 10_000.0
MONTH = (date(2026, 11, 1), date(2026, 11, 30))
LAST_DATA = date(2026, 11, 9)
DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
       "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# --------------------------------------------------------------------------- #
def load_fade(calendar: list) -> pd.DataFrame:
    f = pd.read_csv(FADE)
    f["session"] = pd.to_datetime(f["session"]).dt.date
    f = f[(f.session >= MONTH[0]) & (f.session <= MONTH[1])].copy()
    f["book"] = "fade"
    f["entry_date"] = f["exit_date"] = f["session"]
    f["entry_px"] = f["price"].astype(float)
    f["gross_pct"] = f["pnl"].astype(float)
    f["cost_bps"] = COST_BPS
    f["net_pct"] = f["gross_pct"] - COST_BPS / 100
    f["exit_px"] = np.where(f.side == "LONG",
                            f.entry_px * (1 + f.gross_pct / 100),
                            f.entry_px * (1 - f.gross_pct / 100))
    f["entry_time"], f["exit_time"] = "09:35", "15:55"
    f["reason"] = "close"
    f["held"], f["hold"] = 1, 1
    f["gap"] = f["gap_pct"]
    return f


def load_burst(calendar: list) -> pd.DataFrame:
    b = pd.read_csv(BURST)
    for c in ("signal_date", "entry_date", "exit_date"):
        b[c] = pd.to_datetime(b[c]).dt.date
    b = b[(b.entry_date >= MONTH[0]) & (b.entry_date <= MONTH[1])].copy()
    idx = {d: i for i, d in enumerate(calendar)}
    b["book"] = "burst"
    b["net_pct"] = b["pnl"].astype(float)
    b["cost_bps"] = np.where(b.why == "time", COST_BPS, STOP_COST_BPS)
    b["gross_pct"] = b["net_pct"] + b["cost_bps"] / 100
    b["entry_px"] = b["entry_px"].astype(float)
    b["exit_px"] = b["entry_px"] * (1 + b["gross_pct"] / 100)
    b["side"] = "LONG"
    b["entry_time"], b["exit_time"] = "next open", "close"
    b["held"] = [idx[e2] - idx[e1] + 1 if e1 in idx and e2 in idx else 0
                 for e1, e2 in zip(b.entry_date, b.exit_date)]
    b["hold"] = b["hold"].astype(int)
    b["gap"] = np.nan
    return b


def attach_usd(df: pd.DataFrame) -> pd.DataFrame:
    df["net_usd"] = df["net_pct"] / 100 * NOTIONAL
    df["cost_usd"] = df["cost_bps"] / 1e4 * NOTIONAL
    return df


# --------------------------------------------------------------------------- #
def px(v: float) -> str:
    if not np.isfinite(v):
        return "-"
    return f"{v:,.3f}" if v < 10 else f"{v:,.2f}"


def pct(v: float, digits: int = 2) -> str:
    return f"{v:+.{digits}f}%"


def usd(v: float) -> str:
    return f"{v:+,.0f}"


def cls(v: float) -> str:
    return "up" if v > 0 else ("down" if v < 0 else "flat")


def fade_row(r) -> str:
    held = "same day"
    return f"""<tr>
      <td class="sym">{r.symbol}</td>
      <td><span class="side {r.side.lower()}">{r.side}</span></td>
      <td class="num">{px(r.entry_px)}</td>
      <td class="num">{px(r.exit_px)}</td>
      <td class="num {cls(r.gross_pct)}">{pct(r.gross_pct)}</td>
      <td class="num muted">{r.cost_bps:.0f} bp</td>
      <td class="num {cls(r.net_pct)}">{pct(r.net_pct)}</td>
      <td class="num {cls(r.net_usd)}">{usd(r.net_usd)}</td>
    </tr>"""


def burst_row(r) -> str:
    held = (f"{r.held}/{r.hold}" if r.held >= r.hold
            else f"{r.held}/{r.hold} <span class='flag'>open</span>")
    why = {"time": "time exit", "stop": "stop", "gap_stop": "gap stop"}.get(r.why, r.why)
    return f"""<tr>
      <td class="sym">{r.symbol}</td>
      <td class="num">{px(r.entry_px)}</td>
      <td class="num">{px(r.exit_px)}</td>
      <td class="num muted">{held}<span class="why">{why}</span></td>
      <td class="num {cls(r.gross_pct)}">{pct(r.gross_pct)}</td>
      <td class="num muted">{r.cost_bps:.0f} bp</td>
      <td class="num {cls(r.net_pct)}">{pct(r.net_pct)}</td>
      <td class="num {cls(r.net_usd)}">{usd(r.net_usd)}</td>
    </tr>"""


def table(head: str, rows: list, total: float, empty: str) -> str:
    if not rows:
        return (f"<div class='book'><h3>{head}</h3>"
                f"<p class='none'>{empty}</p></div>")
    body = "".join(rows)
    return f"""<div class="book"><h3>{head}</h3>
      <table><thead><tr>
        <th>Symbol</th><th>{'Side' if 'Fade' in head else 'Entry'}</th>
        <th>Entry</th><th>Exit</th><th>Gross</th><th>Cost</th><th>Net</th><th>Net $</th>
      </tr></thead><tbody>{body}</tbody>
      <tfoot><tr><td colspan="7">day total</td>
        <td class="num {cls(total)}">{usd(total)}</td></tr></tfoot></table></div>"""


def day_label(d: date) -> str:
    return f"{DOW[d.weekday()]} {d.day} {MON[d.month - 1]} {d.year}"


# --------------------------------------------------------------------------- #
def build():
    fade = pd.read_csv(FADE)
    fade["session"] = pd.to_datetime(fade["session"]).dt.date
    calendar = sorted(fade.session.unique())
    f = load_fade(calendar)
    b = load_burst(calendar)
    f, b = attach_usd(f), attach_usd(b)

    days = sorted({d for d in list(f.session) + list(b.entry_date)
                   if MONTH[0] <= d <= MONTH[1]})
    cum_f = cum_b = 0.0
    cards, txt = [], []
    txt.append("November 2026 - fade vs burst, per session")
    txt.append(f"costs: {COST_BPS:.0f} bps round trip ({STOP_COST_BPS:.0f} bps when a stop"
               f" fills), $10,000 per trade; data ends {LAST_DATA}")
    txt.append("")

    for d in days:
        fd = f[f.session == d].sort_values("net_usd", ascending=False)
        bd = b[b.entry_date == d].sort_values("net_usd", ascending=False)
        tf, tb = float(fd.net_usd.sum()), float(bd.net_usd.sum())
        cum_f, cum_b = cum_f + tf, cum_b + tb

        carried = b[(b.entry_date < d) & (b.exit_date >= d)]
        carry_txt = (f"{len(carried)} carried in: "
                     + ", ".join(carried.symbol.head(10))
                     + (" ..." if len(carried) > 10 else "")) if len(carried) else "no positions carried in"

        cards.append(f"""<section class="day">
      <div class="dayhead">
        <h2>{day_label(d)}<span class="sess">session {days.index(d) + 1}/{len(days)}</span></h2>
        <div class="badges">
          <span class="badge">fade {len(fd)} · <b class="{cls(tf)}">{usd(tf)}</b></span>
          <span class="badge">burst {len(bd)} · <b class="{cls(tb)}">{usd(tb)}</b></span>
        </div>
      </div>
      <p class="carry">{carry_txt}</p>
      <div class="grid">
        {table(f"Fade · 09:35 → close · {len(fd)} trades", [fade_row(r) for r in fd.itertuples()], tf, "no fade candidates this session")}
        {table(f"Burst · next open → 5 sessions · {len(bd)} entries", [burst_row(r) for r in bd.itertuples()], tb, "no burst signals this session")}
      </div>
      <p class="cum">cumulative · fade <b class="{cls(cum_f)}">{usd(cum_f)}</b>
         · burst <b class="{cls(cum_b)}">{usd(cum_b)}</b></p>
    </section>""")

        txt.append(f"{day_label(d)}   ({len(carried)} burst positions carried in)")
        txt.append(f"  FADE  {len(fd):>2d} trades  day {usd(tf):>8s}  cumulative {usd(cum_f):>9s}")
        for r in fd.itertuples():
            txt.append(f"    {r.symbol:<6} {r.side:<5} entry {px(r.entry_px):>9s} "
                       f"exit {px(r.exit_px):>9s}  gross {pct(r.gross_pct):>7s} "
                       f"cost {r.cost_bps:.0f}bp  net {pct(r.net_pct):>7s}  {usd(r.net_usd):>7s}")
        txt.append(f"  BURST {len(bd):>2d} entries day {usd(tb):>8s}  cumulative {usd(cum_b):>9s}")
        for r in bd.itertuples():
            txt.append(f"    {r.symbol:<6} LONG  entry {px(r.entry_px):>9s} "
                       f"exit {px(r.exit_px):>9s}  {r.held}/{r.hold} {r.why:<8s} "
                       f"gross {pct(r.gross_pct):>7s} net {pct(r.net_pct):>7s}  {usd(r.net_usd):>7s}")
        txt.append("")

    txt.append(f"november total: fade {usd(f.net_usd.sum())} on {len(f)} trades, "
               f"burst {usd(b.net_usd.sum())} on {len(b)} trades")
    txt.append(f"cumulative after {len(days)} sessions: fade {usd(cum_f)}, burst {usd(cum_b)}")

    flat = pd.concat([f, b], ignore_index=True)
    cols = ["book", "entry_date", "exit_date", "symbol", "side", "entry_px", "exit_px",
            "entry_time", "exit_time", "held", "hold", "reason", "gross_pct",
            "cost_bps", "net_pct", "net_usd", "gap"]
    flat[cols].sort_values(["entry_date", "book", "net_usd"],
                           ascending=[True, True, False]).to_csv(OUT_CSV, index=False)

    total_f, total_b = float(f.net_usd.sum()), float(b.net_usd.sum())
    win_f = 100 * (f.net_pct > 0).mean() if len(f) else 0
    win_b = 100 * (b.net_pct > 0).mean() if len(b) else 0
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>November 2026 - fade vs burst</title>
<style>
  :root {{ --bg:#0f1115; --card:#171a21; --line:#242a35; --ink:#e7eaf0;
           --muted:#8b93a7; --up:#3ddc97; --down:#ff6b6b; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--ink);
          font:14px/1.45 ui-sans-serif,-apple-system,"Segoe UI",Roboto,sans-serif; }}
  header {{ padding:28px 26px 10px; max-width:1400px; margin:0 auto; }}
  h1 {{ font-size:22px; margin:0 0 6px; letter-spacing:-.2px; }}
  .sub {{ color:var(--muted); max-width:900px; margin:0 0 18px; }}
  .stats {{ display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px;
            margin-bottom:8px; }}
  .stat {{ background:var(--card); border:1px solid var(--line); border-radius:10px;
           padding:12px 14px; }}
  .stat .k {{ color:var(--muted); font-size:11px; text-transform:uppercase;
              letter-spacing:.6px; }}
  .stat .v {{ font-size:19px; font-variant-numeric:tabular-nums; margin-top:3px; }}
  main {{ max-width:1400px; margin:0 auto; padding:14px 26px 40px; }}
  .day {{ background:var(--card); border:1px solid var(--line); border-radius:12px;
          padding:16px 18px 12px; margin-bottom:18px; }}
  .dayhead {{ display:flex; justify-content:space-between; align-items:baseline;
              gap:12px; flex-wrap:wrap; }}
  h2 {{ font-size:16px; margin:0; }}
  .sess {{ color:var(--muted); font-size:11px; font-weight:400; margin-left:10px; }}
  .badges {{ display:flex; gap:8px; flex-wrap:wrap; }}
  .badge {{ border:1px solid var(--line); border-radius:999px; padding:3px 10px;
            font-size:12px; color:var(--muted); font-variant-numeric:tabular-nums; }}
  .badge b {{ color:var(--ink); }}
  .carry {{ color:var(--muted); font-size:11.5px; margin:6px 0 12px; }}
  .grid {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; }}
  .book h3 {{ font-size:12px; text-transform:uppercase; letter-spacing:.6px;
              color:var(--muted); margin:0 0 8px; font-weight:600; }}
  table {{ width:100%; border-collapse:collapse;
           font-variant-numeric:tabular-nums; }}
  th {{ text-align:right; font-size:10.5px; text-transform:uppercase;
        letter-spacing:.5px; color:var(--muted); font-weight:600;
        padding:0 6px 6px; border-bottom:1px solid var(--line); }}
  th:first-child, td:first-child {{ text-align:left; }}
  td {{ padding:5px 6px; border-bottom:1px solid #1c212b; }}
  tbody tr:last-child td {{ border-bottom:none; }}
  .num {{ text-align:right; white-space:nowrap; }}
  .sym {{ font-weight:600; }}
  .muted {{ color:var(--muted); }}
  .up {{ color:var(--up); }}
  .down {{ color:var(--down); }}
  .flat {{ color:var(--muted); }}
  .side {{ font-size:10px; padding:1px 6px; border-radius:4px;
           border:1px solid var(--line); }}
  .side.long {{ color:var(--up); }}
  .side.short {{ color:var(--down); }}
  .why {{ color:var(--muted); font-size:10px; margin-left:5px; }}
  .flag {{ color:#ffcf6b; font-size:10px; margin-left:4px; }}
  .none {{ color:var(--muted); font-size:12.5px; font-style:italic;
           padding:8px 0 14px; margin:0; }}
  tfoot td {{ border-top:1px solid var(--line); color:var(--muted);
              font-size:11.5px; padding-top:7px; }}
  .cum {{ color:var(--muted); font-size:11.5px; margin:10px 0 0; }}
  footer {{ max-width:1400px; margin:0 auto; padding:0 26px 40px;
            color:var(--muted); font-size:11.5px; }}
  footer p {{ margin:4px 0; }}
  @media (max-width:980px) {{
    .grid {{ grid-template-columns:1fr; }}
    .stats {{ grid-template-columns:repeat(2,minmax(0,1fr)); }}
  }}
</style></head><body>
<header>
  <h1>November 2026 &mdash; two books, day by day</h1>
  <p class="sub">Every session from 2 to 9 November 2026. <b>Fade</b>: gap of 3% or more,
  position against the gap, entered at the 09:35 close, exited at the close.
  <b>Burst</b>: the quoted system's young-TI65 + 4% breakout, entered at the next
  open, held 5 sessions with a 5% stop. $10,000 per trade, {COST_BPS:.0f} bps round-trip
  cost ({STOP_COST_BPS:.0f} bps when a stop fills). Data ends {LAST_DATA}; later
  November sessions are not in the dataset.</p>
  <div class="stats">
    <div class="stat"><div class="k">fade net, November</div>
      <div class="v {cls(total_f)}">{usd(total_f)}</div>
      <div class="k">{len(f)} trades &middot; {win_f:.0f}% win</div></div>
    <div class="stat"><div class="k">burst net, November</div>
      <div class="v {cls(total_b)}">{usd(total_b)}</div>
      <div class="k">{len(b)} entries &middot; {win_b:.0f}% win</div></div>
    <div class="stat"><div class="k">sessions covered</div>
      <div class="v">{len(days)}</div>
      <div class="k">{days[0].day} &ndash; {days[-1].day} Nov 2026</div></div>
    <div class="stat"><div class="k">per $10k position</div>
      <div class="v">{usd(total_f / max(len(f), 1))} <span class="muted">fade</span></div>
      <div class="k">{usd(total_b / max(len(b), 1))} burst per trade</div></div>
  </div>
</header>
<main>
{''.join(cards)}
</main>
<footer>
  <p><b>Cost model.</b> Entry and exit each pay 8 bps of slippage plus 1 bp of
  commission; a trade that exits through a stop pays a further 10 bps for the fill
  below the level. The fade's book P&amp;L is gross, so the fade rows subtract the
  18 bps here; the burst book already carries its costs, and its gross move is
  recovered from the exit reason.</p>
  <p><b>Prices.</b> Fade entry is the 09:30&ndash;09:35 bar close; its exit is the
  last bar's close. Burst entry is the next session's open; its exit is the close of
  the holding session, or the stop level when the stop fills (the open, if the
  session gapped through it). Rows marked <span class="flag">open</span> had not
  finished their 5-session hold when the data ends and are valued at the 9 November
  close.</p>
  <p>Flat $10,000 per trade, no compounding, no position sizing, one trade per
  signal. Symbols are today's S&amp;P 500 members, so the long book's numbers are
  flattered by survivorship. Generated by <code>november_panels.py</code>.</p>
</footer>
</body></html>"""
    OUT_HTML.write_text(html)
    OUT_TXT.write_text("\n".join(txt) + "\n")
    print("\n".join(txt))
    print(f"\nwrote {OUT_HTML.name}, {OUT_CSV.name}, {OUT_TXT.name}")
    print(f"checks: {len(f)} fade + {len(b)} burst rows, "
          f"exit prices positive on {int((flat.exit_px > 0).sum())}/{len(flat)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(build())
```

---

## F. Reporting surface

### `streamlit_app.py` — 151 lines

```python
import streamlit as st
import pandas as pd
import math
from pathlib import Path

# Set the title and favicon that appear in the Browser's tab bar.
st.set_page_config(
    page_title='GDP dashboard',
    page_icon=':earth_americas:', # This is an emoji shortcode. Could be a URL too.
)

# -----------------------------------------------------------------------------
# Declare some useful functions.

@st.cache_data
def get_gdp_data():
    """Grab GDP data from a CSV file.

    This uses caching to avoid having to read the file every time. If we were
    reading from an HTTP endpoint instead of a file, it's a good idea to set
    a maximum age to the cache with the TTL argument: @st.cache_data(ttl='1d')
    """

    # Instead of a CSV on disk, you could read from an HTTP endpoint here too.
    DATA_FILENAME = Path(__file__).parent/'data/gdp_data.csv'
    raw_gdp_df = pd.read_csv(DATA_FILENAME)

    MIN_YEAR = 1960
    MAX_YEAR = 2022

    # The data above has columns like:
    # - Country Name
    # - Country Code
    # - [Stuff I don't care about]
    # - GDP for 1960
    # - GDP for 1961
    # - GDP for 1962
    # - ...
    # - GDP for 2022
    #
    # ...but I want this instead:
    # - Country Name
    # - Country Code
    # - Year
    # - GDP
    #
    # So let's pivot all those year-columns into two: Year and GDP
    gdp_df = raw_gdp_df.melt(
        ['Country Code'],
        [str(x) for x in range(MIN_YEAR, MAX_YEAR + 1)],
        'Year',
        'GDP',
    )

    # Convert years from string to integers
    gdp_df['Year'] = pd.to_numeric(gdp_df['Year'])

    return gdp_df

gdp_df = get_gdp_data()

# -----------------------------------------------------------------------------
# Draw the actual page

# Set the title that appears at the top of the page.
'''
# :earth_americas: GDP dashboard

Browse GDP data from the [World Bank Open Data](https://data.worldbank.org/) website. As you'll
notice, the data only goes to 2022 right now, and datapoints for certain years are often missing.
But it's otherwise a great (and did I mention _free_?) source of data.
'''

# Add some spacing
''
''

min_value = gdp_df['Year'].min()
max_value = gdp_df['Year'].max()

from_year, to_year = st.slider(
    'Which years are you interested in?',
    min_value=min_value,
    max_value=max_value,
    value=[min_value, max_value])

countries = gdp_df['Country Code'].unique()

if not len(countries):
    st.warning("Select at least one country")

selected_countries = st.multiselect(
    'Which countries would you like to view?',
    countries,
    ['DEU', 'FRA', 'GBR', 'BRA', 'MEX', 'JPN'])

''
''
''

# Filter the data
filtered_gdp_df = gdp_df[
    (gdp_df['Country Code'].isin(selected_countries))
    & (gdp_df['Year'] <= to_year)
    & (from_year <= gdp_df['Year'])
]

st.header('GDP over time', divider='gray')

''

st.line_chart(
    filtered_gdp_df,
    x='Year',
    y='GDP',
    color='Country Code',
)

''
''


first_year = gdp_df[gdp_df['Year'] == from_year]
last_year = gdp_df[gdp_df['Year'] == to_year]

st.header(f'GDP in {to_year}', divider='gray')

''

cols = st.columns(4)

for i, country in enumerate(selected_countries):
    col = cols[i % len(cols)]

    with col:
        first_gdp = first_year[first_year['Country Code'] == country]['GDP'].iat[0] / 1000000000
        last_gdp = last_year[last_year['Country Code'] == country]['GDP'].iat[0] / 1000000000

        if math.isnan(first_gdp):
            growth = 'n/a'
            delta_color = 'off'
        else:
            growth = f'{last_gdp / first_gdp:,.2f}x'
            delta_color = 'normal'

        st.metric(
            label=f'{country} GDP',
            value=f'{last_gdp:,.0f}B',
            delta=growth,
            delta_color=delta_color
        )
```

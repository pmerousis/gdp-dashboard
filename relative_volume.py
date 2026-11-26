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

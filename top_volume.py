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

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

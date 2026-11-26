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

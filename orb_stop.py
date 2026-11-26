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

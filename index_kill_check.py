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

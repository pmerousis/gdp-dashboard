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

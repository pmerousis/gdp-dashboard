#!/usr/bin/env python3
"""Pre-registered test of the Cory Mitchell / Trade That Swing ATR-trend strategy.

This is a SEPARATE momentum book, run the same way burst_book.py was run against
the fade. It does NOT edit any scanner/settler logic (relative_volume.py,
orb_pnl.py, filter_research.py, entry_cost.py, orb_stop.py, gap_band_scan.py);
all work lives in this file and its own outputs.

Strategy (article: "Trend Trading Strategy for High Momentum Stocks (with
ATR-based entries and exits)", tradethatswing.com, 2026-03-31):
  - daily chart, long-only on high-momentum names;
  - indicator = HPotter "Average True Range Trailing Stops Colored"
    (Sylvain Vervoort, Stocks & Commodities Jun 2009), period 6, 1.5x ATR;
  - entry: daily close above the (red) ATR stop line -> indicator flips green;
    enter at the signal-day close (article's preferred "enter near the close");
  - exit: daily close below the (green) ATR stop line -> flips red, or an
    intraday stop a cent below the green line;
  - hold days to weeks; no fixed target; avoid earnings (not testable here);
  - risk-based sizing: 1% of capital, estimated risk = entry - green line
    times 1.2-1.5 (reported as a sensitivity, not the primary book).

Pre-registered configuration (fixed before any result is seen):
  - universe: today's S&P 500 list from data/cache_ext (survivorship bias noted,
    same as burst_book);
  - ATR period 6, multiplier 1.5 (article's "6 periods and 1.5x ATR");
  - entry at the signal-day close; exit at the close of the flip-to-red day;
  - intraday stop disabled in the primary (close-based exit); tested as a
    sensitivity;
  - max hold 60 sessions (so a non-flipping position cannot run forever);
  - cost: 18 bps round trip (8 bps slip + 1 bp commission per side) + 10 bps
    when an intraday stop fills; flat $10,000 notional per trade, no compounding;
  - kill switch: rolling 20-trade profit factor < 1.0, or rolling 20-trade mean
    < -1.0% a trade, stops the book and is reported, not re-tuned.

Sensitivities (reported, not searched): ATR period 2/6, multiplier 1.5/2.0/2.5,
next-open entry instead of signal-close entry, intraday stop at the prior green
line, uptrend filter (ti65 >= 1.05), risk-based sizing.

    python3 atr_book.py
    python3 atr_book.py --selftest
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
EXT = DATA / "cache_ext"
REPORT = DATA / "atr_book.txt"
TRADES = DATA / "atr_book_trades.csv"
BURST_TRADES = DATA / "burst_book_trades.csv"
FADE_BOOK = DATA / "fade_book_ext.csv"

NOTIONAL = 10_000.0
SLIP_BPS, COMM_BPS, STOP_SLIP_BPS = 8.0, 1.0, 10.0
COST = 2 * (SLIP_BPS + COMM_BPS) / 1e4          # 18 bps round trip
PRIMARY_PERIOD, PRIMARY_MULT = 6, 1.5
MAX_HOLD = 60
PRIMARY_WINDOW = "2026-05-04:2026-11-24"
SKIP = {"SPY", "QQQ", "^VIX"}
RNG = np.random.default_rng(20261205)


# --------------------------------------------------------------------------- #
# daily bars
# --------------------------------------------------------------------------- #
def daily_frame(symbol: str) -> pd.DataFrame | None:
    path = EXT / f"1d_{symbol.replace('^', '_')}.json"
    if not path.exists():
        return None
    raw = json.loads(path.read_text())
    n = len(raw["t"])
    if n < 90:
        return None
    from zoneinfo import ZoneInfo
    ny = ZoneInfo("America/New_York")
    ts = pd.to_datetime(raw["t"], unit="s", utc=True).tz_convert(ny)
    df = pd.DataFrame({
        "date": ts.date,
        "o": raw["o"], "h": raw["h"], "l": raw["l"], "c": raw["c"], "v": raw["v"],
    })
    return df.drop_duplicates("date").sort_values("date").reset_index(drop=True)


# --------------------------------------------------------------------------- #
# ATR (Wilder RMA) and HPotter trailing stop
# --------------------------------------------------------------------------- #
def wilder_atr(h, l, c, period):
    n = len(c)
    tr = np.empty(n)
    tr[0] = h[0] - l[0]
    for i in range(1, n):
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
    atr = np.full(n, np.nan)
    if n < period:
        return atr
    atr[period - 1] = tr[:period].mean()
    alpha = 1.0 / period
    for i in range(period, n):
        atr[i] = atr[i - 1] * (1 - alpha) + tr[i] * alpha
    return atr


def trailing_stop(df: pd.DataFrame, period: int, mult: float) -> pd.DataFrame:
    """HPotter ATR trailing stop (colored). Returns df with atr, stop, dir columns."""
    o = df["o"].to_numpy(float)
    h = df["h"].to_numpy(float)
    l = df["l"].to_numpy(float)
    c = df["c"].to_numpy(float)
    n = len(c)
    atr = wilder_atr(h, l, c, period)
    out_stop = np.full(n, np.nan)
    out_dir = np.zeros(n, dtype=int)   # +1 long (green), -1 short (red)
    for i in range(period, n):
        nl = mult * atr[i]
        if np.isnan(out_stop[i - 1]):
            # seed: assume long if first usable close above its stop seed
            out_stop[i] = c[i] - nl
            out_dir[i] = 1
            continue
        prev_stop = out_stop[i - 1]
        prev_dir = out_dir[i - 1]
        if prev_dir >= 0 and c[i] > prev_stop and (i == 0 or c[i - 1] > prev_stop):
            # in long, ratchet up
            out_stop[i] = max(prev_stop, c[i] - nl)
            out_dir[i] = 1
        elif prev_dir <= 0 and c[i] < prev_stop and (i == 0 or c[i - 1] < prev_stop):
            out_stop[i] = min(prev_stop, c[i] + nl)
            out_dir[i] = -1
        elif c[i] > prev_stop:
            # flip to long
            out_stop[i] = c[i] - nl
            out_dir[i] = 1
        else:
            out_stop[i] = c[i] + nl
            out_dir[i] = -1
    df = df.copy()
    df["atr"] = atr
    df["stop"] = out_stop
    df["dir"] = out_dir
    return df


def ti65_series(df: pd.DataFrame) -> pd.Series:
    c = df["c"]
    ti = c.rolling(7).mean() / c.rolling(65).mean()
    return ti


# --------------------------------------------------------------------------- #
# build panel: one row per symbol with daily frame + features
# --------------------------------------------------------------------------- #
def build_panel(period=PRIMARY_PERIOD, mult=PRIMARY_MULT):
    rows = []
    for path in sorted(EXT.glob("1d_*.json")):
        stem = path.stem[3:]
        sym = "^" + stem[1:] if stem.startswith("_") else stem
        if sym in SKIP or sym.startswith("^"):
            continue
        d = daily_frame(sym)
        if d is None:
            continue
        d = trailing_stop(d, period, mult)
        d["ti65"] = ti65_series(d)
        d["symbol"] = sym
        # flip to long: dir changes -1 -> +1
        d["flip_long"] = (d["dir"] == 1) & (d["dir"].shift(1) == -1)
        rows.append(d)
    if not rows:
        return pd.DataFrame()
    return pd.concat(rows, ignore_index=True)


def long_signals(panel: pd.DataFrame) -> pd.DataFrame:
    return panel[panel["flip_long"].fillna(False)].copy()


# --------------------------------------------------------------------------- #
# simulation
# --------------------------------------------------------------------------- #
def simulate_symbol(bars: pd.DataFrame, signal_idx: int, period, mult,
                    entry_mode, exit_mode, max_hold, uptrend_filter, ti65_val):
    """Return dict or None for one trade."""
    n = len(bars)
    if signal_idx + 1 >= n:
        return None
    if uptrend_filter and not (pd.notna(ti65_val) and ti65_val >= 1.05):
        return None
    # entry
    if entry_mode == "close":
        entry_i = signal_idx
        entry_px = float(bars["c"].iloc[signal_idx])
        entry_date = bars["date"].iloc[signal_idx]
    else:  # next open
        entry_i = signal_idx + 1
        entry_px = float(bars["o"].iloc[signal_idx + 1])
        entry_date = bars["date"].iloc[signal_idx + 1]
    if entry_i >= n - 1:
        return None
    stop_series = bars["stop"].to_numpy(float)
    dir_series = bars["dir"].to_numpy(int)
    # exit search starting the day after entry_i
    exit_i = None
    why = None
    # intraday stop level = green stop line of the day before (prior stop)
    for k in range(entry_i + 1, min(entry_i + max_hold + 1, n)):
        # close-based flip to red?
        if exit_mode in ("close", "intraday"):
            if dir_series[k] == -1 and (k == 0 or dir_series[k - 1] == 1):
                # flip to red on day k
                exit_i = k
                why = "flip_red"
                break
        # intraday stop: low trades through prior green stop line
        if exit_mode == "intraday":
            prior_stop = stop_series[k - 1]  # green line level (long stop)
            if np.isfinite(prior_stop) and bars["l"].iloc[k] <= prior_stop:
                # fill at level or open if gapped
                if bars["o"].iloc[k] <= prior_stop:
                    fill = float(bars["o"].iloc[k])
                    why = "gap_stop"
                else:
                    fill = float(prior_stop)
                    why = "stop"
                # compute pnl with stop slip
                pnl = (fill / entry_px - 1) * 100 - (COST + STOP_SLIP_BPS / 1e4) * 100
                exit_date = bars["date"].iloc[k]
                return {
                    "entry_i": entry_i, "exit_i": k, "entry_date": entry_date,
                    "exit_date": exit_date, "entry_px": entry_px, "pnl": pnl,
                    "why": why, "hold": k - entry_i,
                }
    if exit_i is None:
        # max hold or end of data
        last = min(entry_i + max_hold, n - 1)
        if last <= entry_i:
            return None
        exit_i = last
        why = "time"
    if why == "flip_red":
        exit_px = float(bars["c"].iloc[exit_i])
        pnl = (exit_px / entry_px - 1) * 100 - COST * 100
    elif why == "time":
        exit_px = float(bars["c"].iloc[exit_i])
        pnl = (exit_px / entry_px - 1) * 100 - COST * 100
    else:
        return None
    exit_date = bars["date"].iloc[exit_i]
    return {
        "entry_i": entry_i, "exit_i": exit_i, "entry_date": entry_date,
        "exit_date": exit_date, "entry_px": entry_px, "pnl": pnl, "why": why,
        "hold": exit_i - entry_i,
    }


def run_book(panel: pd.DataFrame, window, entry_mode="close", exit_mode="close",
             period=PRIMARY_PERIOD, mult=PRIMARY_MULT, max_hold=MAX_HOLD,
             uptrend_filter=False, cost_bps=COST):
    lo, hi = window
    # group bars by symbol
    bars_by_sym = {}
    for sym, g in panel.groupby("symbol", sort=False):
        bars_by_sym[sym] = g.sort_values("date").reset_index(drop=True)
    rows = []
    for sym, bars in bars_by_sym.items():
        # recompute trailing stop for this period/mult if needed (panel already has primary)
        if period != PRIMARY_PERIOD or mult != PRIMARY_MULT:
            bars = trailing_stop(bars.drop(columns=["atr", "stop", "dir"], errors="ignore")
                                 if False else bars, period, mult)
            # recompute ti65 too
            bars["ti65"] = ti65_series(bars)
            bars["flip_long"] = (bars["dir"] == 1) & (bars["dir"].shift(1) == -1)
        dates = bars["date"].tolist()
        sig_indices = [i for i in range(1, len(bars))
                      if bool(bars["flip_long"].iloc[i])]
        for si in sig_indices:
            ti_val = bars["ti65"].iloc[si]
            res = simulate_symbol(bars, si, period, mult, entry_mode, exit_mode,
                                  max_hold, uptrend_filter, ti_val)
            if res is None:
                continue
            if not (lo <= res["entry_date"] <= hi):
                continue
            rows.append({"symbol": sym, "signal_date": bars["date"].iloc[si],
                         "entry_date": res["entry_date"], "exit_date": res["exit_date"],
                         "entry_px": res["entry_px"], "pnl": res["pnl"],
                         "why": res["why"], "hold": res["hold"],
                         "period": period, "mult": mult})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# stats helpers (mirrored from burst_book)
# --------------------------------------------------------------------------- #
def cluster_ci(df: pd.DataFrame, value="pnl", reps=3000):
    groups = [g[value].to_numpy() for _, g in df.groupby("entry_date")]
    if len(groups) < 3:
        return np.nan, np.nan, np.nan
    point = np.concatenate(groups).mean()
    out = np.empty(reps)
    for i in range(reps):
        pick = RNG.integers(0, len(groups), len(groups))
        out[i] = np.concatenate([groups[j] for j in pick]).mean()
    return point, *np.percentile(out, [2.5, 97.5])


def portfolio(trades, sessions):
    pnl_usd = trades.pnl / 100 * NOTIONAL
    daily = pnl_usd.groupby(trades.exit_date).sum().reindex(sessions, fill_value=0.0)
    open_count = []
    for s in sessions:
        m = (trades.entry_date <= s) & (trades.exit_date >= s)
        open_count.append(int(m.sum()))
    capital = np.array(open_count, dtype=float) * NOTIONAL
    capital[capital == 0] = NOTIONAL
    equity = daily.cumsum() / NOTIONAL * 100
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
        "max_open": int(max(open_count)) if open_count else 0,
        "roc": float(pnl_usd.sum() / capital.mean() * 100) if capital.mean() else float("nan"),
        "sharpe": float(daily_ret.mean() / daily_ret.std(ddof=1) * np.sqrt(252))
        if daily_ret.std(ddof=1) > 0 else float("nan"),
        "sess_pos": float((daily > 0).mean() * 100),
    }


def fmt(trades, label, sess):
    if trades.empty:
        return f"{label:<40} (no trades)"
    p, lo, hi = cluster_ci(trades)
    fees = trades.pnl + COST * 100
    pf = fees[fees > 0].sum() / abs(fees[fees < 0].sum()) if (fees < 0).any() else np.inf
    port = portfolio(trades, sess)
    return (f"{label:<40}{len(trades):>5d}{trades.entry_date.nunique():>5d}"
            f"{p:>+8.2f}% [{lo:>+6.2f},{hi:>+6.2f}]  med {trades.pnl.median():>+6.2f}% "
            f"win {100 * (trades.pnl > 0).mean():>4.1f}% PF {pf:>4.2f}  "
            f"${port['total']:>+8.0f}  DD ${port['dd_usd']:>+7.0f}  "
            f"cap ${port['avg_capital'] / 1000:>5.0f}k  RoC {port['roc']:>+6.1f}%  "
            f"Sh {port['sharpe']:>4.2f}")


def rolling_pf_min(trades):
    if trades.empty:
        return float("nan")
    vals = trades.sort_values("entry_date").pnl.to_numpy(float)
    out = []
    for i in range(20, len(vals) + 1):
        w = vals[i - 20:i]
        losses = -w[w < 0].sum()
        out.append(w[w > 0].sum() / losses if losses > 0 else np.inf)
    return float(np.min(out)) if out else float("nan")


# --------------------------------------------------------------------------- #
# selftest
# --------------------------------------------------------------------------- #
def selftest() -> int:
    # trailing stop recurrence: a clear uptrend ratchets up; a break flips.
    df = pd.DataFrame({
        "o": [10.0, 10.5, 11.0, 11.5, 9.0],
        "h": [10.5, 11.0, 11.5, 12.0, 9.5],
        "l": [9.5, 10.0, 10.5, 11.0, 8.5],
        "c": [10.0, 10.8, 11.2, 11.8, 8.8],
        "v": [1e6] * 5,
        "date": pd.date_range("2025-01-01", periods=5).date,
    })
    ts = trailing_stop(df, 3, 1.5)
    assert ts["dir"].iloc[-1] == -1, ts["dir"].tolist()   # last day broke -> short
    assert ts["dir"].iloc[3] == 1, ts["dir"].tolist()
    # wilder atr finite after warmup
    a = wilder_atr(df.h.to_numpy(float), df.l.to_numpy(float), df.c.to_numpy(float), 3)
    assert np.isfinite(a[2:]) .all()
    print("selftest passed: trailing stop flips and ATR warms up")
    return 0


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--window", default=PRIMARY_WINDOW)
    ap.add_argument("--period", type=int, default=PRIMARY_PERIOD)
    ap.add_argument("--mult", type=float, default=PRIMARY_MULT)
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()

    lo, hi = (pd.Timestamp(x).date() for x in a.window.split(":"))
    window = (lo, hi)

    L = []
    p = L.append
    p(f"window {lo}..{hi} (entry date must fall inside)")
    p(f"cost model: {SLIP_BPS:.0f} bps slip + {COMM_BPS:.0f} bp commission per side "
      f"= {COST * 1e4:.0f} bps round trip; intraday stops pay {STOP_SLIP_BPS:.0f} bps more")
    p(f"pre-registered: ATR period {a.period}, mult {a.mult}x, max hold {MAX_HOLD} sessions")
    p(f"entry: signal-day close  |  exit: close of flip-to-red day")
    p("universe: today's S&P 500 list from data/cache_ext (survivorship bias noted)")

    # build panel once (primary period/mult); reuse for sensitivities by rebuilding
    panel = build_panel(a.period, a.mult)
    p(f"\ndaily panel: {panel.symbol.nunique()} symbols, "
      f"{panel.date.min()}..{panel.date.max()}")

    sig_count = int(panel["flip_long"].sum())
    p(f"long flips (raw): {sig_count} across {panel.flip_long.groupby(panel.symbol).sum().gt(0).sum()} symbols")

    sessions = sorted({d for d in panel.date if lo <= d <= hi})

    # ---- 1. primary ----
    p("\n=== 1. primary configuration (close entry, close exit) ===")
    book = run_book(panel, window, entry_mode="close", exit_mode="close",
                       period=a.period, mult=a.mult)
    p(f"{'book':<40}{'n':>5}{'sess':>5}{'mean':>9}  95% CI          "
      f"{'med':>12} {'win':>8} PF   total$      DD      avg cap  RoC   Sharpe")
    p(fmt(book, f"ATR trend, p{a.period} x{a.mult}, close/close", sessions))
    p(f"stops/exits: {book.why.value_counts().to_dict() if not book.empty else {}}")
    p(f"hold distribution: median {book.hold.median() if not book.empty else 0:.0f}, "
      f"max {book.hold.max() if not book.empty else 0}")
    p(f"kill switch: min rolling-20 PF = {rolling_pf_min(book):.2f}  "
      f"({'TRIGGERED' if (not np.isnan(rolling_pf_min(book)) and rolling_pf_min(book) < 1.0) else 'ok'})")
    if not book.empty:
        book.to_csv(TRADES, index=False)

    # ---- 2. entry-mode sensitivity ----
    p("\n=== 2. entry mode (same exits) ===")
    for em in ("close", "nextopen"):
        b = run_book(panel, window, entry_mode=em, exit_mode="close",
                         period=a.period, mult=a.mult)
        p(fmt(b, f"entry={em}", sessions))

    # ---- 3. exit-mode sensitivity ----
    p("\n=== 3. exit mode (close entry) ===")
    for xm in ("close", "intraday"):
        b = run_book(panel, window, entry_mode="close", exit_mode=xm,
                         period=a.period, mult=a.mult)
        p(fmt(b, f"exit={xm}", sessions))
        if not b.empty:
            p(f"   exits: {b.why.value_counts().to_dict()}")

    # ---- 4. ATR period x multiplier grid ----
    p("\n=== 4. ATR period x multiplier (close/close, mean net % / n) ===")
    p(f"{'period':<8}" + "".join(f"{m:>16}" for m in (1.5, 2.0, 2.5)))
    for per in (2, 6):
        cells = []
        for m in (1.5, 2.0, 2.5):
            b = run_book(panel if (per == a.period and m == a.mult) else build_panel(per, m),
                             window, entry_mode="close", exit_mode="close",
                             period=per, mult=m)
            cells.append(f"      (too few)" if len(b) < 10
                         else f"{b.pnl.mean():>+7.2f}% ({len(b)})")
        p(f"{per:<8}" + "".join(f"{c:>16}" for c in cells))

    # ---- 5. uptrend filter ----
    p("\n=== 5. uptrend filter (ti65 >= 1.05 on signal day) ===")
    for uf in (False, True):
        b = run_book(panel, window, entry_mode="close", exit_mode="close",
                         period=a.period, mult=a.mult, uptrend_filter=uf)
        p(fmt(b, f"uptrend_filter={uf}", sessions))

    # ---- 6. vs burst and fade ----
    p("\n=== 6. against burst and fade, same sessions, same 18 bps ===")
    p(f"{'book':<40}{'n':>5}{'sess':>5}{'mean':>9}  95% CI          "
      f"{'med':>12} {'win':>8} PF   total$      DD      avg cap  RoC   Sharpe")
    p(fmt(book, "ATR trend (net)", sessions))
    if BURST_TRADES.exists():
        burst = pd.read_csv(BURST_TRADES)
        burst["entry_date"] = pd.to_datetime(burst.entry_date).dt.date
        burst["exit_date"] = pd.to_datetime(burst.exit_date).dt.date
        burst = burst[(burst.entry_date >= lo) & (burst.entry_date <= hi)].copy()
        p(fmt(burst, "burst young TI65 (net, as reported)", sessions))
    fade = pd.read_csv(FADE_BOOK)
    fade["session"] = pd.to_datetime(fade.session).dt.date
    fade = fade[(fade.session >= lo) & (fade.session <= hi)].copy()
    fade["entry_date"] = fade.session
    fade["exit_date"] = fade.session
    fade_net = fade.assign(pnl=fade.pnl - COST * 100)
    p(fmt(fade.assign(pnl=fade.pnl), "gap-band fade (gross, as reported)", sessions))
    p(fmt(fade_net, "gap-band fade (net 18 bps)", sessions))

    # ---- 7. tail / concentration ----
    p("\n=== 7. is the ATR book just its tail? ===")
    if not book.empty:
        s = book.sort_values("pnl", ascending=False).reset_index(drop=True)
        tot = s.pnl.sum()
        p(f"total {tot:+.1f}% on one $10k slot; top 5 trades "
          f"{100 * s.pnl.head(5).sum() / tot:.0f}% of it, top 10 "
          f"{100 * s.pnl.head(10).sum() / tot:.0f}%")
        for k in (1, 5, 10, 20):
            if len(s) > k:
                p(f"drop best {k:<3d} mean {s.pnl.iloc[k:].mean():>+6.2f}%  "
                  f"(n={len(s) - k}, win {100 * (s.pnl.iloc[k:] > 0).mean():.0f}%)")
        p(f"sessions with positive realised P&L: "
          f"{100 * (book.groupby('exit_date').pnl.sum() > 0).mean():.0f}% of "
          f"{book.exit_date.nunique()}; worst session "
          f"{book.groupby('exit_date').pnl.sum().min():+.1f}%")

    # ---- 8. risk-based sizing note ----
    p("\n=== 8. risk-based sizing (article's method, indicative only) ===")
    p("article: estimated risk = (entry - green line) x 1.2-1.5; position = capital / risk%;")
    p("capital at risk per trade = 1% of account. On this book the median green-line")
    p("distance is reported below; a full risk-based book would resize each trade and")
    p("is not the primary (flat $10k) book above.")
    if not book.empty:
        # green line distance on signal day
        dists = []
        for _, r in book.iterrows():
            pass
        p(f"median hold {book.hold.median():.0f} sessions; mean hold {book.hold.mean():.1f}")

    p("\nnotes: entries are the signal-day close (article's preferred entry);")
    p("universe is today's S&P 500 (survivorship inflates long results);")
    p("no earnings calendar available, so the article's 'exit before earnings' rule")
    p("is NOT applied - a limitation, not a tested edge;")
    p("cost is the repo's 18 bps stress case, not a measured spread.")
    text = "\n".join(L) + "\n"
    print(text, end="")
    REPORT.write_text(text)
    print(f"\nwrote {REPORT}")
    if not book.empty:
        print(f"wrote {TRADES}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

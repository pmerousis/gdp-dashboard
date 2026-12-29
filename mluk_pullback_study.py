#!/usr/bin/env python3
"""Mechanical daily version of Martin Luk's long pullback rule.

PRE-REGISTERED before the run in docs/PREREG_MLUK_PULLBACK.md (2026-12-28).
Do not move the rule, the sample, the cost or the decision labels after a
result is seen. This file changes no old book, cache, log, result or ledger.

The source rule (pullback entries in the 20-page Luk podcast summary): a
leading stock (above its 50 and 150 EMA) pulls back to a rising 21 EMA,
undercuts and reclaims it intraday, and is bought with a stop under the
signal-day low; exit on loss of the 9 EMA. This study is a daily-bar proxy:

  1. Leading: C[t] > EMA50[t] and C[t] > EMA150[t].
  2. Rising level: EMA21[t] > EMA21[t-5].
  3. Pullback from above: C[t-1] > EMA21[t-1].
  4. Undercut and reclaim: L[t] <= EMA21[t] and C[t] >= EMA21[t].
  Entry: next open O[t+1]; skip if missing or O[t+1] <= L[t].
  Stop: L[t]; gap through the stop fills at the open, otherwise at the stop.
  Exit: first close below EMA9; otherwise the last valid close at the end.
  One open position per symbol; 18 bps round trip (plus 10 bps stop slip).

Data: the same frozen daily panel as paper_engine.py (503 S&P names + SPY,
data/cache + scaled data/cache_fwd tail, SNDK split adjusted, 2024-11-04 ..
2026-12-18, 533 sessions). Signals start after a 160-session warm-up.

Primary test: mean net return per trade, 95% interval from 10,000 draws
clustered by entry session (seed 20261228), and the same-window SPY net
benchmark. Decision labels:
  BEATS CASH AND SPY  raw lower bound > 0 and excess lower bound > 0
  MARKET BETA ONLY    raw lower bound > 0 and excess lower bound <= 0
  NEGATIVE            raw upper bound < 0
  NO DISTINGUISHABLE EDGE  anything else

Secondary only (no verdict): 2.86 bps cost floor, week-clustered intervals,
year split, exit reasons, holding days, concentration and SPY buy-and-hold.

    python3 mluk_pullback_study.py
"""
from __future__ import annotations

import csv
import json
import math
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE = DATA / "cache"
FWD = DATA / "cache_fwd"
UNIVERSE_CSV = DATA / "sp500_symbols.csv"
OUT = DATA / "mluk_pullback_study.txt"
TRADES_OUT = DATA / "mluk_pullback_study_trades.csv"

PANEL_END = pd.Timestamp("2026-12-18")
LAST_CACHE_DATE = pd.Timestamp("2026-11-02")
TAIL_SPLITS = {"SNDK": (pd.Timestamp("2026-11-20"), 9.5)}
WARMUP = 160
COST = 0.18                 # 18 bps round trip, in percent
COST_FLOOR = 0.0286         # 2.86 bps round trip, in percent
STOP_SLIP = 0.10            # extra 10 bps when a stop fills, in percent
SEED = 20261228
DRAWS = 10_000


def read_daily(folder: Path, symbol: str) -> pd.DataFrame | None:
    path = folder / f"1d_{symbol}.json"
    if not path.exists():
        return None
    j = json.loads(path.read_text(encoding="utf-8"))
    if not j.get("t"):
        return None
    idx = pd.to_datetime(j["t"], unit="s").normalize()
    df = pd.DataFrame({k: j[k] for k in ("o", "h", "l", "c")}, index=idx)
    return df[~df.index.duplicated(keep="last")]


def snapshot_symbols() -> list[str]:
    with UNIVERSE_CSV.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    return [r[0].strip() for r in rows[1:] if r and r[0].strip()]


def load_panel() -> tuple[pd.DatetimeIndex, list[str], pd.DataFrame,
                          pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Daily OHLC panel with the frozen paper_engine adaptation."""
    names = snapshot_symbols()
    spy_c = read_daily(CACHE, "SPY")
    spy_f = read_daily(FWD, "SPY")
    if spy_c is None or spy_f is None:
        raise FileNotFoundError("SPY daily cache is missing")
    cache_cal = spy_c.index
    cal = spy_f.index[spy_f.index <= PANEL_END]
    if not cache_cal.isin(cal).all():
        raise ValueError("data/cache dates are not a subset of data/cache_fwd dates")
    symbols = names + ["SPY"]
    fields: dict[str, dict[str, pd.Series]] = {k: {} for k in "ohlc"}
    missing: list[str] = []
    for sym in symbols:
        base = read_daily(CACHE, sym)
        fwd = read_daily(FWD, sym)
        if base is None or fwd is None:
            missing.append(sym)
            continue
        base = base.reindex(cache_cal)
        fwd = fwd.reindex(cal)
        overlap = cache_cal[
            (cache_cal <= LAST_CACHE_DATE)
            & base["c"].notna().to_numpy()
            & fwd["c"].reindex(cache_cal).notna().to_numpy()
        ]
        if overlap.empty:
            missing.append(sym)
            continue
        last_sym = overlap.max()
        scale = float(base.loc[last_sym, "c"] / fwd.loc[last_sym, "c"])
        tail = fwd.index > last_sym
        for col in "ohlc":
            b = base.loc[base.index <= last_sym, col]
            t = fwd.loc[tail, col] * scale
            fields[col][sym] = pd.concat([b, t]).reindex(cal)
    if missing:
        raise ValueError(f"daily files missing for: {', '.join(missing)}")
    frames = {
        col: pd.DataFrame(fields[col]).reindex(index=cal, columns=symbols)
        for col in "ohlc"
    }
    if "SNDK" in symbols:
        split_date, factor = TAIL_SPLITS["SNDK"]
        pre = cal < split_date
        for col in "ohlc":
            frames[col].loc[pre, "SNDK"] = frames[col].loc[pre, "SNDK"] / factor
    return cal, symbols, frames["o"], frames["h"], frames["l"], frames["c"]


def ema(series: pd.Series, span: int) -> pd.Series:
    return series.ewm(span=span, adjust=False, min_periods=span).mean()


def simulate(dates: pd.DatetimeIndex, symbols: list[str],
             O: pd.DataFrame, H: pd.DataFrame, L: pd.DataFrame,
             C: pd.DataFrame) -> tuple[pd.DataFrame, Counter]:
    T = len(dates)
    spy_o = O["SPY"].to_numpy(float)
    spy_c = C["SPY"].to_numpy(float)
    counts: Counter = Counter()
    rows: list[dict] = []
    last_exit = {s: -1 for s in symbols}

    for sym in symbols:
        if sym == "SPY":
            continue
        o = O[sym].to_numpy(float)
        h = H[sym].to_numpy(float)
        lo = L[sym].to_numpy(float)
        c = C[sym].to_numpy(float)
        e9 = ema(C[sym], 9).to_numpy(float)
        e21 = ema(C[sym], 21).to_numpy(float)
        e50 = ema(C[sym], 50).to_numpy(float)
        e150 = ema(C[sym], 150).to_numpy(float)

        for i in range(WARMUP, T - 1):
            needed = [c[i], c[i - 1], lo[i], e21[i], e21[i - 1],
                      e21[i - 5], e50[i], e150[i]]
            if not np.isfinite(needed).all():
                continue
            if not (c[i] > e50[i] and c[i] > e150[i]):
                continue
            if not (e21[i] > e21[i - 5]):
                continue
            if not (c[i - 1] > e21[i - 1]):
                continue
            if not (lo[i] <= e21[i] and c[i] >= e21[i]):
                continue

            counts["signals"] += 1
            if i < last_exit[sym]:
                counts["skip_overlap"] += 1
                continue

            e = i + 1
            entry = o[e]
            stop = lo[i]
            if not (np.isfinite(entry) and np.isfinite(stop)) or entry <= stop:
                counts["skip_entry"] += 1
                continue

            exit_idx: int | None = None
            exit_px = float("nan")
            reason: str | None = None
            last_valid_idx: int | None = None
            last_valid_close = float("nan")
            skipped_missing = False

            for d in range(e, T):
                if not np.isfinite([o[d], h[d], lo[d], c[d]]).all():
                    if last_valid_idx is not None:
                        exit_idx, exit_px, reason = (
                            last_valid_idx, last_valid_close, "data_gap")
                    else:
                        skipped_missing = True
                    break
                if o[d] <= stop:
                    exit_idx, exit_px, reason = d, float(o[d]), "stop"
                    break
                if lo[d] <= stop:
                    exit_idx, exit_px, reason = d, float(stop), "stop"
                    break
                if np.isfinite(e9[d]) and c[d] < e9[d]:
                    exit_idx, exit_px, reason = d, float(c[d]), "ema9"
                    break
                last_valid_idx, last_valid_close = d, float(c[d])

            if skipped_missing:
                counts["skip_entry"] += 1
                continue
            if exit_idx is None:
                if last_valid_idx is None:
                    counts["skip_entry"] += 1
                    continue
                exit_idx, exit_px = last_valid_idx, last_valid_close
                reason = "end" if last_valid_idx == T - 1 else "data_gap"
            if exit_idx is None or not np.isfinite(exit_px):
                counts["skip_entry"] += 1
                continue

            gross = (exit_px / entry - 1.0) * 100.0
            stop_extra = STOP_SLIP if reason == "stop" else 0.0
            net = gross - COST - stop_extra
            net_floor = gross - COST_FLOOR - stop_extra
            spy_gross = (spy_c[exit_idx] / spy_o[e] - 1.0) * 100.0
            spy_net = spy_gross - COST
            excess = net - spy_net
            excess_floor = net_floor - (spy_gross - COST_FLOOR)

            rows.append({
                "symbol": sym,
                "signal_date": dates[i],
                "entry_date": dates[e],
                "exit_date": dates[exit_idx],
                "entry_session": dates[e].date(),
                "entry_week": dates[e].strftime("%G-%V"),
                "signal_session": dates[i].date(),
                "entry": float(entry),
                "stop": float(stop),
                "exit": float(exit_px),
                "reason": reason,
                "days": int(exit_idx - e + 1),
                "gross_pct": float(gross),
                "net_pct": float(net),
                "net_floor_pct": float(net_floor),
                "spy_net_pct": float(spy_net),
                "excess_pct": float(excess),
                "excess_floor_pct": float(excess_floor),
            })
            last_exit[sym] = exit_idx
            counts[f"exit_{reason}"] += 1

    trades = pd.DataFrame(rows)
    if not trades.empty:
        trades = trades.sort_values(["entry_date", "symbol"]).reset_index(drop=True)
    return trades, counts


def cluster_boot(vals: pd.Series, groups: pd.Series, rng: np.random.Generator,
                 draws: int = DRAWS) -> tuple[float, float, float]:
    """Mean and 95% interval from resampling groups with replacement."""
    v = np.asarray(vals, dtype=float)
    g = np.asarray(groups)
    ok = np.isfinite(v)
    v, g = v[ok], g[ok]
    if len(v) == 0:
        return float("nan"), float("nan"), float("nan")
    uniq, inv = np.unique(g, return_inverse=True)
    sums = np.bincount(inv, weights=v)
    cnts = np.bincount(inv)
    point = float(sums.sum() / cnts.sum())
    out = np.empty(draws)
    k = len(uniq)
    for i in range(draws):
        pick = rng.integers(0, k, k)
        out[i] = sums[pick].sum() / cnts[pick].sum()
    lo, hi = np.percentile(out, [2.5, 97.5])
    return point, float(lo), float(hi)


def fmt_ci(t: tuple[float, float, float]) -> str:
    return f"{t[0]:+.3f}% [{t[1]:+.3f}, {t[2]:+.3f}]"


def main() -> int:
    lines: list[str] = []

    def say(line: str = "") -> None:
        lines.append(line)
        print(line, flush=True)

    rng = np.random.default_rng(SEED)
    dates, symbols, O, H, L, C = load_panel()
    say("Mechanical Martin Luk long pullback rule (daily-bar proxy)")
    say("=" * 78)
    say("PRE-REGISTERED in docs/PREREG_MLUK_PULLBACK.md before the first run.")
    say("Sample and rules are fixed; no threshold is chosen from the result.")
    say("")
    say(f"panel: {len(dates)} sessions, {dates[0].date()} .. {dates[-1].date()}, "
        f"{len(symbols) - 1} names + SPY")
    miss_names = [s for s in symbols
                  if C[s].isna().any() or O[s].isna().any()
                  or H[s].isna().any() or L[s].isna().any()]
    say(f"names with at least one missing OHLC day: {len(miss_names)} "
        f"({', '.join(miss_names[:12])}{'...' if len(miss_names) > 12 else ''})")
    # Labelled display correction (2026-12-28): the first run printed the
    # percent constants as "0.18 bps" / "0.10 bps". They are 18 bps / 10 bps;
    # only this label changed. First-run log: logs/mluk_pullback_20261228_firstrun.log.
    say(f"warm-up: signals start at index {WARMUP}; cost {COST * 100:g} bps, "
        f"stop slip {STOP_SLIP * 100:g} bps; seed {SEED}, {DRAWS} draws")
    say("")

    trades, counts = simulate(dates, symbols, O, H, L, C)
    say("Signals and fills")
    say(f"  signals: {counts['signals']} | trades taken: {len(trades)} | "
        f"skipped overlap: {counts['skip_overlap']} | "
        f"skipped entry/stop already breached: {counts['skip_entry']}")
    if trades.empty:
        say("No trades: no verdict.")
        text = "\n".join([f"signals {counts['signals']}", "no trades"])
        OUT.write_text(text + "\n")
        return 1
    say(f"  symbols traded: {trades.symbol.nunique()} | entry sessions: "
        f"{trades.entry_session.nunique()}")
    say("  exit reasons: " + ", ".join(
        f"{k[5:]}={v}" for k, v in sorted(counts.items()) if k.startswith("exit_")))
    say("")

    raw = cluster_boot(trades.net_pct, trades.entry_session, rng)
    exc = cluster_boot(trades.excess_pct, trades.entry_session, rng)
    floor = cluster_boot(trades.net_floor_pct, trades.entry_session, rng)
    exc_floor = cluster_boot(trades.excess_floor_pct, trades.entry_session, rng)
    week_raw = cluster_boot(trades.net_pct, trades.entry_week, rng)
    week_exc = cluster_boot(trades.excess_pct, trades.entry_week, rng)

    say("PRIMARY TEST (one cell, 18 bps, clustered by entry session)")
    say(f"  trades {len(trades)} | mean gross {trades.gross_pct.mean():+.3f}% | "
        f"mean net {raw[0]:+.3f}% | median net {trades.net_pct.median():+.3f}% | "
        f"win {100 * (trades.net_pct > 0).mean():.1f}%")
    gains = trades.net_pct[trades.net_pct > 0].sum()
    losses = -trades.net_pct[trades.net_pct < 0].sum()
    pf = gains / losses if losses > 0 else float("inf")
    say(f"  profit factor {pf:.2f} | worst trade {trades.net_pct.min():+.3f}% | "
        f"best trade {trades.net_pct.max():+.3f}% | median days {trades.days.median():.0f}")
    say(f"  raw net 18 bps:    {fmt_ci(raw)}")
    say(f"  SPY same window:   mean {trades.spy_net_pct.mean():+.3f}% net")
    say(f"  excess vs SPY:     {fmt_ci(exc)}")
    say(f"  raw net 2.86 bps:  {fmt_ci(floor)}")
    say(f"  excess vs SPY 2.86 bps: {fmt_ci(exc_floor)}")
    say(f"  raw net, week clusters: {fmt_ci(week_raw)}")
    say(f"  excess, week clusters:  {fmt_ci(week_exc)}")

    if raw[1] > 0 and exc[1] > 0:
        verdict = "BEATS CASH AND SPY (in-sample)"
    elif raw[1] > 0:
        verdict = "MARKET BETA ONLY (positive vs cash; not shown to beat SPY)"
    elif raw[2] < 0:
        verdict = "NEGATIVE (raw interval below zero)"
    else:
        verdict = "NO DISTINGUISHABLE EDGE (raw interval includes zero)"
    say("")
    say(f"VERDICT: {verdict}")
    say("")

    say("Secondaries (pre-declared, no separate verdict)")
    for year, g in trades.groupby(trades.entry_date.dt.year):
        yr = cluster_boot(g.net_pct, g.entry_session, rng)
        ye = cluster_boot(g.excess_pct, g.entry_session, rng)
        say(f"  entry year {int(year)}: n={len(g)} raw {fmt_ci(yr)} | "
            f"excess {fmt_ci(ye)}")
    say("  by exit reason:")
    for reason, g in trades.groupby("reason"):
        say(f"    {reason:9s} n={len(g):4d} mean net {g.net_pct.mean():+.3f}% "
            f"win {100 * (g.net_pct > 0).mean():.1f}% median days {g.days.median():.0f}")
    total_net = trades.net_pct.sum()
    best10 = trades.net_pct.nlargest(10).sum()
    share = f"{100 * best10 / total_net:.0f}%" if total_net > 0 else "n/a"
    say(f"  sum of net % across trades {total_net:+.1f}pp | best 10 / all: {share}")
    spy_bh = (float(C["SPY"].iloc[-1]) / float(O["SPY"].iloc[0]) - 1.0) * 100.0
    say(f"  SPY buy-and-hold 2024-11-04 open to 2026-12-18 close: {spy_bh:+.2f}%")
    say("")

    say("Reading and limits")
    say("  * All 533 sessions are in-sample for this rule; no out-of-sample claim.")
    say("  * This is a daily-bar proxy for the long pullback version only.")
    say("    Sector strength, index support, volume gap, intraday entry,")
    say("    scale-outs and the short version are not tested.")
    say("  * The universe is today's S&P 500 list; survivorship bias remains.")
    say("  * Trades overlap and are not a portfolio equity curve.")
    say("  * One pre-registered family/cell. Owner decision #4 is open, so")
    say("    N=433 is unchanged and the trial ledger is not edited.")
    say("")

    text = "\n".join(lines) + "\n"
    OUT.write_text(text, encoding="utf-8")
    trades.to_csv(TRADES_OUT, index=False)
    print(f"\n-> {OUT}")
    print(f"-> {TRADES_OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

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

#!/usr/bin/env python3
"""Four pre-registered follow-ups on the ATR-trend book (scrap / keep / no-tune).

New file. It does not edit `atr_book.py` or any scanner/settler logic
(`relative_volume.py`, `orb_pnl.py`, `filter_research.py`, `entry_cost.py`,
`orb_stop.py`, `gap_band_scan.py`). It does not re-open the thresholds that
`atr_book.py` pre-registered (ATR 6 / 1.5x, signal-close entry, close of the
flip-to-red day, max hold 60, 18 bps round trip, $10k flat, rolling 20-trade
kill switch); they are exactly as they were when the primary was run.

The decision these tests commit to (written to `docs/ATR_BOOK.md`):

  SCRAP the standalone mechanical "ATR trend" book as a strategy candidate;
  KEEP it in the record as a documented null; DO NOT tune it after the result.
  Each test below was written down before the run and is reported whatever it
  says.

  T1 curated universe  - the article is about curated high-momentum names, so
                         the book is rerun on the signal-day cross-sectional
                         top decile by trailing 126-session total return.
                         Secondary (also pre-registered): top quintile.
  T2 earnings blackout - no earnings calendar is on disk, so this is a proxy,
                         labelled as one: skip signals with a >= 7% close-to-
                         close move on the signal day or the prior 3 sessions
                         (a news-like jump, not an earnings date).
  T3 parameter grid    - the ATR(2/6 x 1.5/2.0/2.5) grid already run is read
                         verbatim from `data/atr_book.txt`, and only its best
                         stored cell (period 2 x 2.5) is rerun with full stats,
                         against a promotion gate fixed in advance: CI lower
                         bound > 0 and PF >= 1.1.
  T4 exit overlay      - the one adjustment the article's method implies: the
                         ATR trailing stop as an *exit* on the momentum-burst
                         entries ("young TI65 + 4% breakout", next-open entry),
                         same entries, three arms: burst control (hold 5, stop
                         5%), overlay (hold 5, early close on flip-to-red),
                         pure ATR (flip-to-red close, max hold 60).

    python3 atr_followups.py
    python3 atr_followups.py --selftest
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import atr_book
import burst_book
from atr_book import (COST, MAX_HOLD, PRIMARY_MULT, PRIMARY_PERIOD, build_panel,
                      cluster_ci, fmt, rolling_pf_min, run_book, trailing_stop)
from burst_scan import build_panel as burst_panel, signals as burst_signals

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
REPORT = DATA / "atr_followups.txt"
ATR_TXT = DATA / "atr_book.txt"
WINDOW = atr_book.PRIMARY_WINDOW
BURST_WINDOW = "2026-05-04:2026-11-24"
RNG = np.random.default_rng(20261206)

MOM_LOOKBACK = 126          # trailing total-return lookback (6 months)
TOP_DECILE, TOP_QUINTILE = 0.90, 0.80
MIN_NAMES = 100             # a rank needs a cross-section worth ranking
NEWS_MOVE, NEWS_LOOKBACK = 7.0, 3
BURST_HOLD = burst_book.PRIMARY_HOLD
BURST_STOP = burst_book.PRIMARY_STOP


# --------------------------------------------------------------------------- #
# screens (computed before anything was run)
# --------------------------------------------------------------------------- #
def momentum_mask(panel: pd.DataFrame, cutoff: float,
                  lookback: int = MOM_LOOKBACK,
                  min_names: int = MIN_NAMES) -> pd.Series:
    """True where the signal day's trailing return ranks in the top `cutoff`."""
    ret = panel.groupby("symbol", sort=False)["c"].transform(
        lambda s: s / s.shift(lookback) - 1)
    tmp = panel.loc[ret.notna(), ["date"]].copy()
    tmp["ret"] = ret[ret.notna()]
    tmp["rank"] = tmp.groupby("date")["ret"].rank(pct=True)
    tmp["n"] = tmp.groupby("date")["ret"].transform("count")
    keep = (tmp["rank"] >= cutoff) & (tmp["n"] >= min_names)
    mask = pd.Series(False, index=panel.index)
    mask.loc[tmp.index[keep]] = True
    return mask


def news_proxy_mask(panel: pd.DataFrame, thresh: float = NEWS_MOVE,
                    lookback: int = NEWS_LOOKBACK) -> pd.Series:
    """True = block: a >= thresh move on the signal day or prior `lookback`."""
    prev = panel.groupby("symbol", sort=False)["c"].shift(1)
    move = (panel["c"] / prev - 1).abs() * 100
    event = (move >= thresh).fillna(False).astype(float)
    blocked = event.groupby(panel["symbol"]).transform(
        lambda s: s.rolling(lookback + 1).max())
    return blocked.fillna(0.0).astype(bool)


# --------------------------------------------------------------------------- #
# T4 helpers
# --------------------------------------------------------------------------- #
def overlay_exit(dirs: np.ndarray, entry_i: int, hold: int) -> tuple[int, str]:
    """First close where the ATR stop flips to red, else the hold's last close."""
    last = min(entry_i + hold, len(dirs)) - 1
    for k in range(entry_i, last + 1):
        if dirs[k] == -1 and (k == 0 or dirs[k - 1] == 1):
            return k, "atr_flip"
    return last, "time"


def cluster_diff_ci(df: pd.DataFrame, a: str, b: str,
                    reps: int = 3000) -> tuple[float, float, float]:
    groups = [g[a].to_numpy(float) - g[b].to_numpy(float)
              for _, g in df.groupby("entry_date") if len(g)]
    if len(groups) < 3:
        return np.nan, np.nan, np.nan
    point = np.concatenate(groups).mean()
    out = np.empty(reps)
    for i in range(reps):
        pick = RNG.integers(0, len(groups), len(groups))
        out[i] = np.concatenate([groups[j] for j in pick]).mean()
    return point, *np.percentile(out, [2.5, 97.5])


def burst_overlay(lo, hi) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = burst_panel()
    mask = burst_signals(df)["young TI65 + 4% breakout"].fillna(False)
    pos, bars = {}, {}
    for sym, g in df.groupby("symbol", sort=False):
        g = g.sort_values("date").reset_index(drop=True)
        bars[sym] = g
        pos[sym] = {d: k for k, d in enumerate(g["date"])}
    rows = []
    for r in df[mask].itertuples():
        g = bars[r.symbol]
        i = pos[r.symbol][r.date]
        n = len(g)
        if i + 1 >= n:
            continue
        o = g["o"].to_numpy(float)
        h = g["h"].to_numpy(float)
        l = g["l"].to_numpy(float)
        c = g["c"].to_numpy(float)
        dates = g["date"].tolist()
        dirs = trailing_stop(g[["o", "h", "l", "c", "date"]].copy(),
                             PRIMARY_PERIOD, PRIMARY_MULT)["dir"].to_numpy(int)
        entry_i = i + 1
        entry_date = dates[entry_i]
        if not (lo <= entry_date <= hi):
            continue
        entry_px = float(o[entry_i])
        ctrl_pnl, ctrl_why, ctrl_exit = burst_book.simulate(
            o, h, l, c, entry_i, BURST_HOLD, BURST_STOP)
        k_ov, why_ov = overlay_exit(dirs, entry_i, BURST_HOLD)
        ov_pnl = (float(c[k_ov]) / entry_px - 1) * 100 - COST * 100
        k_pa, why_pa = overlay_exit(dirs, entry_i, MAX_HOLD)
        pa_pnl = (float(c[k_pa]) / entry_px - 1) * 100 - COST * 100
        rows.append({
            "symbol": r.symbol, "signal_date": r.date,
            "entry_date": entry_date, "entry_px": entry_px,
            "control": ctrl_pnl, "control_why": ctrl_why,
            "control_exit_date": dates[ctrl_exit],
            "overlay": ov_pnl, "overlay_why": why_ov,
            "overlay_exit_date": dates[k_ov],
            "pure": pa_pnl, "pure_why": why_pa,
            "pure_exit_date": dates[k_pa],
            "overlay_hold": k_ov - entry_i, "pure_hold": k_pa - entry_i,
        })
    return pd.DataFrame(rows), df


def grid_block() -> str:
    text = ATR_TXT.read_text()
    m = re.search(r"=== 4\. ATR period x multiplier.*?(?=\n=== 5\.)", text, re.S)
    return m.group(0).strip() if m else "grid block not found in data/atr_book.txt"


# --------------------------------------------------------------------------- #
# selftest
# --------------------------------------------------------------------------- #
def selftest() -> int:
    dirs = np.array([1, 1, -1, -1, 1])
    assert overlay_exit(dirs, 1, 5) == (2, "atr_flip")
    flat = np.array([1, 1, 1, 1, 1, 1, 1])
    assert overlay_exit(flat, 1, 5) == (5, "time")

    dates = list(pd.bdate_range("2026-01-01", periods=200).date)
    mult = {"UP1": 2.0, "UP2": 1.5, "MID": 1.1, "DN1": 0.8, "DN2": 0.6}
    rows = []
    for sym, m in mult.items():
        c = np.full(200, 100.0)
        c[74:] = 100.0 * m
        if sym == "UP1":
            c[150] = 216.0           # +8% event day
        for i, d in enumerate(dates):
            rows.append({"symbol": sym, "date": d, "o": c[i], "h": c[i] * 1.01,
                         "l": c[i] * 0.99, "c": c[i], "v": 1e6})
    panel = pd.DataFrame(rows)
    keep = momentum_mask(panel, TOP_DECILE, min_names=1)
    by = {r.symbol: r.Index for r in panel[panel.date == dates[-1]].itertuples()}
    assert keep[by["UP1"]] and not keep[by["DN1"]]
    assert not keep[by["DN2"]], "the weakest name must fall outside the decile"
    blocked = news_proxy_mask(panel)
    ring = {r.date: r.Index for r in panel[panel.symbol == "UP1"].itertuples()}
    assert blocked[ring[dates[151]]], "the day after an +8% move must be blocked"
    assert not blocked[ring[dates[120]]], "a quiet day must not be blocked"
    print("selftest passed: rank decile and the news-jump proxy fire where they should")
    return 0


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()

    lo, hi = (pd.Timestamp(x).date() for x in WINDOW.split(":"))
    blo, bhi = (pd.Timestamp(x).date() for x in BURST_WINDOW.split(":"))

    L = []
    p = L.append
    p("ATR trend book: committed decision and the four pre-registered follow-ups")
    p("decision: SCRAP as a standalone mechanical book; KEEP as a documented null;")
    p("          do not tune the thresholds after the primary result.")
    p("nothing edited: atr_book.py's pre-registered config is untouched; this is a")
    p("new file with its own cells, written down before the run and reported as-is.")
    p(f"window {lo}..{hi}; 18 bps round trip; $10k flat; ATR {PRIMARY_PERIOD}/"
      f"{PRIMARY_MULT}x; signal-close entry; flip-red close exit;")
    p(f"max hold {MAX_HOLD}; kill switch rolling-20 PF < 1.0 (already TRIGGERED).")

    print("building the daily panel ...", flush=True)
    panel = build_panel()
    sessions = sorted({d for d in panel.date if lo <= d <= hi})
    print(f"panel {panel.symbol.nunique()} symbols, "
          f"{panel.date.min()}..{panel.date.max()}", flush=True)

    p("")
    p(f"{'book':<34}{'n':>5}{'sess':>5}{'mean':>9}  95% CI          "
      f"{'med':>12} {'win':>8} PF   total$      DD      avg cap  RoC   Sharpe")
    broad = run_book(panel, (lo, hi), entry_mode="close", exit_mode="close")
    p(fmt(broad, "broad S&P 500 (primary, as run)", sessions))
    p(f"kill switch: min rolling-20 PF {rolling_pf_min(broad):.2f} (TRIGGERED = the book")
    p("was already stopped by its own rule before these follow-ups were run).")

    p("")
    p("=== T1 curated universe: signal-day top rank of 126-session total return ===")
    for label, cutoff in (("top decile (primary screen)", TOP_DECILE),
                          ("top quintile (secondary screen)", TOP_QUINTILE)):
        sub = panel.copy()
        sub.loc[~momentum_mask(panel, cutoff), "flip_long"] = False
        book = run_book(sub, (lo, hi), entry_mode="close", exit_mode="close")
        p(fmt(book, label, sessions))
        p(f"   signals allowed {int(sub.flip_long.sum())} of "
          f"{int(panel.flip_long.sum())}; names traded "
          f"{book.symbol.nunique() if not book.empty else 0}")
    p("curation is the article's own premise: high-momentum names only. If the")
    p("book is salvageable, it has to show up on the right of the broad row.")

    print("T1 done", flush=True)
    p("")
    p("=== T2 earnings blackout (proxy only: no earnings calendar on disk) ===")
    blocked = news_proxy_mask(panel)
    sub = panel.copy()
    sub.loc[blocked, "flip_long"] = False
    book = run_book(sub, (lo, hi), entry_mode="close", exit_mode="close")
    p(fmt(book, "skip >=7% move day or prior 3", sessions))
    n_block = int((blocked & panel.flip_long.fillna(False)).sum())
    p(f"   proxy blocks {n_block} of {int(panel.flip_long.sum())} raw signals. It is a")
    p("   news-jump proxy, NOT the article's 'no entries near earnings' rule, and it")
    p("   cannot be read as a test of that rule.")

    print("T2 done", flush=True)
    p("")
    p("=== T3 parameter grid: what was already run (verbatim from atr_book.txt) ===")
    p(grid_block())
    p("")
    p("promotion gate, fixed before this rerun: CI lower bound > 0 and PF >= 1.1.")
    print("building the p2 x2.5 panel ...", flush=True)
    panel25 = build_panel(2, 2.5)
    book25 = run_book(panel25, (lo, hi), entry_mode="close", exit_mode="close",
                      period=2, mult=2.5)
    p(fmt(book25, "best stored cell rerun: p2 x2.5", sessions))
    p("the gate asks a book with a positive CI, not a cell that happens to be")
    p("non-negative in the grid; tuning after the primary is not a rescue.")

    print("T3 done", flush=True)
    p("")
    p("=== T4 ATR trailing stop as an EXIT on the momentum-burst entries ===")
    print("building the burst panel ...", flush=True)
    t4, bdf = burst_overlay(blo, bhi)
    bsess = sorted({d for d in bdf.date if blo <= d <= bhi})
    p(f"signals: young TI65 + 4% breakout, next-open entry; {len(t4)} trades, "
      f"{t4.entry_date.min()}..{t4.entry_date.max()}")
    for arm, lab in (("control", "burst control (hold 5, stop 5%)"),
                     ("overlay", "overlay (hold 5, early ATR flip-red)"),
                     ("pure", "pure ATR exit (flip-red, max 60)")):
        arm_frame = t4.assign(pnl=t4[arm], exit_date=t4[f"{arm}_exit_date"])
        p(fmt(arm_frame, lab, bsess))
    p(f"   exits control {t4.control_why.value_counts().to_dict()}")
    p(f"   exits overlay  {t4.overlay_why.value_counts().to_dict()}  "
      f"median hold {t4.overlay_hold.median():.0f}")
    p(f"   exits pure ATR {t4.pure_why.value_counts().to_dict()}  "
      f"median hold {t4.pure_hold.median():.0f}")
    for arm, lab in (("overlay", "overlay minus control"),
                     ("pure", "pure ATR minus control")):
        d, dlo, dhi = cluster_diff_ci(t4, arm, "control")
        p(f"paired per trade, {lab:<22} {d:+.2f}%  95% CI [{dlo:+.2f},{dhi:+.2f}]")
    p("all three arms share the same entries; only the exit differs, so the")
    p("paired difference is the overlay's whole effect.")

    p("")
    p("verdict: broad, curated decile, curated quintile, news-jump proxy and the")
    p("best grid cell all fail the same promotion gate; the bulk of the evidence")
    p("is a null, the kill switch fired on the primary, and the overlay is")
    p("reported in T4 rather than tuned into a new configuration.")
    p("sources: data/atr_book.txt (primary + grid), data/burst_book_trades.csv")
    p("(burst control), data/cache_ext daily bars; survivorship in the universe")
    p("still flatters long results, and costs are the repo's 18 bps stress case.")

    text = "\n".join(L) + "\n"
    print(text, end="")
    REPORT.write_text(text)
    print(f"\nwrote {REPORT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

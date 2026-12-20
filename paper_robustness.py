#!/usr/bin/env python3
"""Pre-registered robustness check for H1/H2: lookback and factor choice.

PRE-REGISTRATION (written 2026-12-20, before this run was seen):

The main paper tests (paper_backtests.py) used a 60-session OLS window and the
SPY daily return as the only factor. Two alternatives are run here, both on the
same 533-session panel, monthly 21-session formation / 21-session hold,
equal-weight deciles, 18 bps:

  A. lookback = 120 sessions, SPY factor.
  B. lookback = 60 sessions, equal-weight market factor (the mean daily return
     of the 503 stocks on each date, SPY and QQQ excluded).

Both run residual and conventional reversal with the same code path as H1/H2.

Decision rules:
  H2 risk robustness: PASS if, in BOTH A and B, the residual book's
    mean |net beta| is lower than the conventional book's AND the residual
    book's annualised volatility is lower than the conventional book's.
    Otherwise FAIL.
  H1 robustness: report paired residual - conventional net difference and its
    10,000-draw bootstrap 95% CI (seed 20261220). "UNCHANGED" if the CI
    includes zero in both A and B; "CHANGED" otherwise. This is a robustness
    note, not a new support verdict for H1.

Outputs: data/paper_robustness.txt; copy in logs/paper_robustness_1220.log.
Exit codes: 0 both runs completed, 2 missing input.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

import paper_engine as pe

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = DATA / "paper_robustness.txt"
LOG = ROOT / "logs" / "paper_robustness_1220.log"
DRAWS = 10_000
SEED = 20261220

_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def paired_ci(a: np.ndarray, b: np.ndarray) -> tuple[float, float, float]:
    d = np.asarray(a, float) - np.asarray(b, float)
    rng = np.random.default_rng(SEED)
    means = rng.choice(d, size=(DRAWS, len(d)), replace=True).mean(axis=1)
    return float(d.mean()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def pct(x: float) -> str:
    return f"{x * 100:+.3f}%"


def run_one(panel: pe.Panel, label: str, factor: np.ndarray, lookback: int) -> dict:
    r = pe.backtest_reversal(panel, mode="residual", formation=21, hold=21,
                             lookback=lookback, weight="decile", cost_bps=18.0,
                             factor=factor)
    c = pe.backtest_reversal(panel, mode="conventional", formation=21, hold=21,
                             lookback=lookback, weight="decile", cost_bps=18.0,
                             factor=factor)
    diff, lo, hi = paired_ci(r["periods"]["net"].to_numpy(float),
                             c["periods"]["net"].to_numpy(float))
    rs, cs = r["summary"], c["summary"]
    say(f"\n[{label}] lookback {lookback}, periods {len(r['periods'])}")
    say(f"  residual:     net {pct(rs['mean_net_pct'] / 100)} gross {pct(rs['mean_gross_pct'] / 100)} "
        f"vol {rs['perf_ann_vol'] * 100:.2f}% Sharpe {rs['perf_sharpe']:+.2f} "
        f"mean |net beta| {rs['mean_abs_net_beta']:.3f} mean net beta {rs['mean_net_beta']:+.3f}")
    say(f"  conventional: net {pct(cs['mean_net_pct'] / 100)} gross {pct(cs['mean_gross_pct'] / 100)} "
        f"vol {cs['perf_ann_vol'] * 100:.2f}% Sharpe {cs['perf_sharpe']:+.2f} "
        f"mean |net beta| {cs['mean_abs_net_beta']:.3f} mean net beta {cs['mean_net_beta']:+.3f}")
    say(f"  paired residual - conventional: {pct(diff)} 95% CI [{pct(lo)}, {pct(hi)}]")
    return {"r": r, "c": c, "diff": diff, "lo": lo, "hi": hi, "label": label}


def main() -> int:
    for p in (pe.UNIVERSE_CSV, pe.CACHE, pe.FWD):
        if not p.exists():
            print(f"missing input: {p}")
            return 2
    panel = pe.load_panel()
    spy = panel.factor.to_numpy(float)
    stocks = [s for s in panel.symbols if s not in ("SPY", "QQQ")]
    ew = panel.returns[stocks].mean(axis=1, skipna=True).to_numpy(float)

    say("H1 / H2 robustness: lookback and factor choice (pre-registered 2026-12-20)")
    say(f"panel {len(panel.dates)} sessions {panel.dates[0].date()} .. {panel.dates[-1].date()}, "
        f"{len(stocks)} stocks; monthly 21/21 decile, 18 bps; seed {SEED}")
    a = run_one(panel, "A: 120-session SPY factor", spy, 120)
    b = run_one(panel, "B: 60-session equal-weight factor", ew, 60)

    h2 = []
    h1 = []
    for x in (a, b):
        rs, cs = x["r"]["summary"], x["c"]["summary"]
        h2.append(rs["mean_abs_net_beta"] < cs["mean_abs_net_beta"]
                  and rs["perf_ann_vol"] < cs["perf_ann_vol"])
        h1.append(x["lo"] <= 0.0 <= x["hi"])
    say("\nH2 risk robustness: " + ("PASS" if all(h2) else "FAIL")
        + " (needs mean |net beta| lower and vol lower in BOTH alternatives)")
    say("H1 robustness: " + ("UNCHANGED" if all(h1) else "CHANGED")
        + " (needs CI including zero in BOTH alternatives)")

    OUT.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    LOG.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    print(f"\nwrote {OUT.relative_to(ROOT)} and {LOG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

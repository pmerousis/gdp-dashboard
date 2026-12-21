#!/usr/bin/env python3
"""Pre-registered robustness check for H3: does the OU screen verdict hold?

PRE-REGISTRATION (written 2026-12-21, before this run was seen):

paper_backtests.py H3 tested the conventional OU screen (kappa > 8.4) on the
60-session SPY-factor residual: weekly 5/5 decile residual reversal at 18 bps
improved net mean from -0.176% to -0.156% and net Sharpe from -0.81 to -0.71,
with a paired screened-minus-unscreened net difference of +0.020%/week,
95% CI [+0.001%, +0.040%]. H3 was labelled ADOPT SCREEN for the engine variant
even though both books lose money. This check tests whether that label survives
three alternatives, on the same 533-session panel (503 stocks + SPY + QQQ),
weekly formation 5 / hold 5, equal-weight deciles, residual mode, same code
path (paper_engine.screen=True):

  A. cost 2.86 bps (tick-floor lower bound), 60-session lookback, SPY factor.
  B. lookback 120 sessions, SPY factor, 18 bps.
  C. 60-session lookback, equal-weight market factor (mean daily return of the
     503 stocks, SPY and QQQ excluded), 18 bps.

Decision rules:
  H3 screen robustness: ROBUST if, in ALL THREE alternatives, the screened
    book's net mean is higher than the unscreened book's, its net Sharpe is
    higher, AND the paired 10,000-draw bootstrap 95% CI (seed 20261221) of
    screened minus unscreened net period return lies entirely above zero.
    Otherwise NOT ROBUST.
  Profitability: reported separately for each alternative - is the screened
    book's net mean above zero? Label PROFITABLE n/3 if n > 0, else LOSING IN
    ALL THREE. The primary H3 rule had no profitability clause; this is
    reported so the verdict cannot be read as a profitable strategy.
  This is a robustness note on the engine variant. It does not change H3's
  primary verdict, any live rule, book, forward log, ledger or threshold.

Outputs: data/paper_h3_robustness.txt; copy in logs/paper_h3_robustness_1221.log.
Exit codes: 0 all three alternatives completed, 2 missing input.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

import paper_engine as pe

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = DATA / "paper_h3_robustness.txt"
LOG = ROOT / "logs" / "paper_h3_robustness_1221.log"
DRAWS = 10_000
SEED = 20261221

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


def run_one(panel: pe.Panel, label: str, factor: np.ndarray, lookback: int,
            cost: float) -> dict:
    uns = pe.backtest_reversal(panel, mode="residual", formation=5, hold=5,
                               lookback=lookback, weight="decile",
                               cost_bps=cost, screen=False, factor=factor)
    scr = pe.backtest_reversal(panel, mode="residual", formation=5, hold=5,
                               lookback=lookback, weight="decile",
                               cost_bps=cost, screen=True, factor=factor)
    u = uns["periods"].set_index("rebalance")["net"]
    s = scr["periods"].set_index("rebalance")["net"]
    common = u.index.intersection(s.index)
    diff, lo, hi = paired_ci(s.loc[common].to_numpy(float),
                             u.loc[common].to_numpy(float))
    us, ss = uns["summary"], scr["summary"]
    say(f"\n[{label}] lookback {lookback}, cost {cost:g} bps, periods {len(common)}")
    say(f"  unscreened: net {pct(us['mean_net_pct'] / 100)} gross {pct(us['mean_gross_pct'] / 100)} "
        f"Sharpe {us['perf_sharpe']:+.2f} turn {us['mean_turnover']:.2f} "
        f"names {uns['periods']['n_names'].mean():.1f}")
    say(f"  screened:   net {pct(ss['mean_net_pct'] / 100)} gross {pct(ss['mean_gross_pct'] / 100)} "
        f"Sharpe {ss['perf_sharpe']:+.2f} turn {ss['mean_turnover']:.2f} "
        f"names {scr['periods']['n_names'].mean():.1f}")
    say(f"  paired screened - unscreened: {pct(diff)} 95% CI [{pct(lo)}, {pct(hi)}]")
    return {"uns": uns, "scr": scr, "diff": diff, "lo": lo, "hi": hi,
            "periods": len(common)}


def main() -> int:
    for p in (pe.UNIVERSE_CSV, pe.CACHE, pe.FWD):
        if not p.exists():
            print(f"missing input: {p}")
            return 2
    panel = pe.load_panel()
    spy = panel.factor.to_numpy(float)
    stocks = [s for s in panel.symbols if s not in ("SPY", "QQQ")]
    ew = panel.returns[stocks].mean(axis=1, skipna=True).to_numpy(float)

    say("H3 robustness: OU screen verdict under cost, lookback and factor choice "
        "(pre-registered 2026-12-21)")
    say(f"panel {len(panel.dates)} sessions {panel.dates[0].date()} .. "
        f"{panel.dates[-1].date()}, {len(stocks)} stocks; weekly 5/5 decile residual "
        f"reversal; seed {SEED}")
    say("primary H3 (paper_backtests.py): 60-session SPY factor, 18 bps, "
        "screened -0.156% vs unscreened -0.176%, paired CI [+0.001%, +0.040%] -> ADOPT SCREEN")

    alts = [
        ("A: floor cost 2.86 bps, SPY factor", spy, 60, 2.86),
        ("B: 120-session lookback, SPY factor", spy, 120, 18.0),
        ("C: 60-session equal-weight factor", ew, 60, 18.0),
    ]
    results = [run_one(panel, label, fac, lb, cost) for label, fac, lb, cost in alts]

    robust = []
    profitable = []
    for x in results:
        us, ss = x["uns"]["summary"], x["scr"]["summary"]
        robust.append(bool(ss["mean_net_pct"] > us["mean_net_pct"]
                           and ss["perf_sharpe"] > us["perf_sharpe"] and x["lo"] > 0))
        profitable.append(bool(ss["mean_net_pct"] > 0))
    nprof = sum(profitable)
    say("")
    say("H3 screen robustness: " + ("ROBUST" if all(robust) else "NOT ROBUST")
        + " (needs screened net mean and Sharpe higher and CI > 0 in ALL THREE alternatives)")
    say(f"  by alternative: " + ", ".join(
        f"{lbl.split(':')[0]} {'yes' if ok else 'no'}" for (lbl, *_), ok in zip(alts, robust)))
    say("Profitability of the screened book (separate note): "
        + (f"PROFITABLE {nprof}/3" if nprof else "LOSING IN ALL THREE")
        + " (needs screened net mean > 0)")

    OUT.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    LOG.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    print(f"\nwrote {OUT.relative_to(ROOT)} and {LOG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

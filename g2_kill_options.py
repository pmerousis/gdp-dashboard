#!/usr/bin/env python3
"""Owner options for the G2 kill switch: trigger rates by threshold (simulation).

PRE-REGISTRATION (written 2026-12-21, before this run was seen):

g2_power.py and g2_power_clauses.py showed that the pre-registered kill switch
(PREREG_GE6 section 5: any rolling 20 forward >=6% trades with profit factor
< 0.8 or mean < -1.0% net at the floor cost) fires in 79.8% of null logs, and
that the profit-factor clause alone causes the combined rate. The live >=6%
forward log holds 13 trades, so the first 20-trade window is near. This file
gives the owner trigger rates for alternative thresholds on the same
simulation. It adopts nothing and changes no rule.

Same simulation as g2_power.py: pooled >=6% trades of the book and era
(249 trades / 124 sessions), net of the 2.86 bps floor; one simulated log =
resample 20 sessions with replacement and add sessions (up to 60) until the
log holds >= 40 trades; 2,000 logs per scenario, seed 20261221 for every
scenario in the order S0..S3, identical draw order to g2_power.py. For each
log record the worst rolling 20-trade profit factor and the worst rolling
20-trade mean net over every window in log order (no G2 interval is computed
here).

Scenarios (true net mean per trade, as in g2_power.py):
  S0 null 0.0%, S1 pooled >=6% effect (+0.619%), S2 decay +0.10%,
  S3 current forward mean (-0.497%).

Thresholds, fixed before the run:
  Combined grid: profit factor < {0.8, 0.6, 0.5, 0.4} OR mean < {-1.0, -1.5,
  -2.0}% net.
  Single clauses: profit factor only < {0.8, 0.5}; mean only < {-1.0, -2.0}%.
A log triggers a rule when any rolling 20-trade window satisfies the rule.

Decision rule: this is an options table for the owner, not a test and not a
change. No threshold is selected here, no threshold in PREREG_GE6 section 5
is changed, and no book, forward log or ledger is edited. Exit 0 completed,
2 missing input.

Outputs: data/g2_kill_options.txt; copy in logs/g2_kill_options_1221.log.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

import g2_power as gp

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = DATA / "g2_kill_options.txt"
LOG = ROOT / "logs" / "g2_kill_options_1221.log"
PF_GRID = (0.8, 0.6, 0.5, 0.4)
MEAN_GRID = (-1.0, -1.5, -2.0)
PF_ONLY = (0.8, 0.5)
MEAN_ONLY = (-1.0, -2.0)

_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def one_log(groups: list[np.ndarray], rng: np.random.Generator
            ) -> tuple[float, float]:
    """Identical session draws to g2_power.one_sim; returns (worst PF, worst mean)."""
    n = len(groups)
    picks = list(rng.integers(0, n, size=gp.MIN_SESSIONS))
    count = int(sum(len(groups[j]) for j in picks))
    while count < gp.MIN_TRADES and len(picks) < gp.MAX_SESSIONS:
        j = int(rng.integers(0, n))
        picks.append(j)
        count += len(groups[j])
    vals = np.concatenate([groups[j] for j in picks])
    k = len(picks)
    sums = np.array([float(groups[j].sum()) for j in picks])
    cnts = np.array([float(len(groups[j])) for j in picks])
    pp = rng.integers(0, k, size=(gp.INNER, k))          # same draw as g2_power
    _ = sums[pp].sum(axis=1) / cnts[pp].sum(axis=1)
    worst_pf = float("inf")
    worst_mean = float("inf")
    if len(vals) >= 20:
        for i in range(20, len(vals) + 1):
            w = vals[i - 20:i]
            mean_w = float(w.mean())
            losses = float(-w[w < 0].sum())
            pf = float(w[w > 0].sum()) / losses if losses > 0 else float("inf")
            worst_pf = min(worst_pf, pf)
            worst_mean = min(worst_mean, mean_w)
    return worst_pf, worst_mean


def simulate(groups: list[np.ndarray], true_mean: float, pooled_mean: float,
             sims: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    shift = true_mean - pooled_mean
    shifted = [g + shift for g in groups]
    rng = np.random.default_rng(seed)
    pfs = np.empty(sims)
    means = np.empty(sims)
    for i in range(sims):
        pfs[i], means[i] = one_log(shifted, rng)
    return pfs, means


def main() -> int:
    for p in (DATA / "fade_book_ext.csv", DATA / "fade_book_oos.csv",
              DATA / "ge6_forward_log.csv"):
        if not p.exists():
            print(f"missing input: {p}")
            return 2
    groups, pooled_net, fwd_net = gp.load_sessions()
    scenarios = [
        ("S0 null", 0.0),
        ("S1 pooled", pooled_net),
        ("S2 decay", 0.10),
        ("S3 forward", fwd_net),
    ]
    res = {}
    for label, truth in scenarios:
        res[label] = simulate(groups, truth, pooled_net, gp.SIMS, gp.SEED)

    say("G2 kill-switch owner options: trigger rate by threshold pair "
        "(pre-registered 2026-12-21)")
    say(f"population: {int(sum(len(g) for g in groups))} trades / {len(groups)} sessions, "
        f"net of {gp.FLOOR_BPS} bps floor; pooled mean {pooled_net:+.3f}%, forward mean "
        f"{fwd_net:+.3f}%")
    say(f"simulation: {gp.SIMS} logs per scenario, {gp.MIN_SESSIONS} sessions (add until "
        f">= {gp.MIN_TRADES} trades), seed {gp.SEED}; rolling 20-trade windows")
    say(f"true means: " + ", ".join(f"{l} {t:+.3f}%" for l, t in scenarios))
    say("\ncombined rule: trigger if any 20-trade window has PF < pf_cut OR mean < mean_cut")
    say("pf_cut \\ mean_cut   " + "".join(f"{m:>10.1f}%" for m in MEAN_GRID))
    for pf in PF_GRID:
        cells = []
        for m in MEAN_GRID:
            cells.append("/".join(
                f"{100.0 * np.mean((res[label][0] < pf) | (res[label][1] < m)):5.1f}"
                for label, _ in scenarios))
        say(f"PF < {pf:3.1f}           " + "  ".join(f"{c:>16}" for c in cells))
    say("  (each cell lists S0/null, S1/pooled, S2/decay, S3/forward in %)\n")
    say("single clauses (trigger if any 20-trade window satisfies only that clause):")
    say("rule                          S0 null   S1 pooled  S2 decay   S3 forward")
    for pf in PF_ONLY:
        cells = "".join(f"{100.0 * np.mean(res[l][0] < pf):9.1f}%  " for l, _ in scenarios)
        say(f"PF < {pf:3.1f} only                  {cells}")
    for m in MEAN_ONLY:
        cells = "".join(f"{100.0 * np.mean(res[l][1] < m):9.1f}%  " for l, _ in scenarios)
        say(f"mean < {m:4.1f}% only              {cells}")
    say("\nNo threshold is selected here; PREREG_GE6 section 5's rule (PF < 0.8 or "
        "mean < -1.0%) stands until the owner decides otherwise. Any change is a new "
        "trial and an owner decision, not a side effect of this table.")

    OUT.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    LOG.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    print(f"\nwrote {OUT.relative_to(ROOT)} and {LOG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Pre-registered clause split of the G2 kill-switch simulation.

PRE-REGISTRATION (written 2026-12-21, before this run was seen):

g2_power.py (pre-registered earlier on 2026-12-21) simulated gate G2 and the
kill switch at the 40-trade / 20-session floor on the pooled >=6% trades and
found the combined kill switch fired in 79.8% of null logs. Question: which
clause causes that rate? The kill-switch rule (docs/PREREG_GE6.md section 5):
any rolling 20 forward >=6% trades with profit factor < 0.8 OR mean < -1.0%
per trade at the 2.86 bps floor cost withdraws the cell.

Same simulation as g2_power.py, with identical population (249 pooled >=6%
trades over 124 sessions, net of the 2.86 bps floor), identical scenarios
(S0 null 0.0%, S1 pooled net mean +0.619%, S2 decay +0.10%, S3 current forward
mean -0.497%), 2,000 simulated logs per scenario, 400 session-bootstrap draws
for the G2 interval, seed 20261221 for every scenario in the order S0..S3, and
the identical random draw order, so the combined kill-switch rate must equal
g2_power.py's rate exactly.

Per simulated log, over every rolling 20-trade window in log order (the same
windows g2_power.py checks), record:
  pf_any     = at least one window has profit factor < 0.8
  mean_any   = at least one window has mean < -1.0% net
  union_any  = pf_any OR mean_any (the combined kill switch)
  pf_only    = pf_any AND NOT mean_any
  mean_only  = mean_any AND NOT pf_any
  both       = pf_any AND mean_any (the two clauses may fire on different
               windows or on the same window)
  first      = clause of the earliest triggering window: "both" if that window
               meets both clauses, else "PF" or "mean"; "none" if never.

Reported per scenario: count and percent of logs for each of those six labels,
plus descriptive medians over logs of the worst (lowest) window profit factor
and the worst (lowest) window mean. Decision/reconciliation rule: the
union_any rate must equal the combined kill-switch rate from g2_power.py's
simulate() for the same scenario (exact match); otherwise the run FAILS.

Outputs: data/g2_power_clauses.txt; copy in logs/g2_power_clauses_1221.log.
Exit codes: 0 completed and reconciled, 1 reconciliation mismatch, 2 missing
input.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

import g2_power as gp

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = DATA / "g2_power_clauses.txt"
LOG = ROOT / "logs" / "g2_power_clauses_1221.log"

_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def one_sim(groups: list[np.ndarray], rng: np.random.Generator,
            inner: int) -> dict:
    """Identical draws to g2_power.one_sim, plus per-clause flags."""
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
    pp = rng.integers(0, k, size=(inner, k))
    means = sums[pp].sum(axis=1) / cnts[pp].sum(axis=1)
    lo, hi = np.percentile(means, [2.5, 97.5])
    passed = bool(lo > 0)
    failed = bool(hi < 0)

    pf_any = mean_any = False
    first = "none"
    min_pf = float("inf")
    worst_mean = float("inf")
    if len(vals) >= 20:
        for i in range(20, len(vals) + 1):
            w = vals[i - 20:i]
            mean_w = float(w.mean())
            losses = float(-w[w < 0].sum())
            pf = float(w[w > 0].sum()) / losses if losses > 0 else float("inf")
            pf_f = bool(pf < gp.PF_KILL)
            mean_f = bool(mean_w < gp.MEAN_KILL)
            min_pf = min(min_pf, pf)
            worst_mean = min(worst_mean, mean_w)
            if pf_f:
                pf_any = True
            if mean_f:
                mean_any = True
            if (pf_f or mean_f) and first == "none":
                first = "both" if (pf_f and mean_f) else ("PF" if pf_f else "mean")
    return {"pass": passed, "fail": failed,
            "pf_any": pf_any, "mean_any": mean_any,
            "union_any": pf_any or mean_any,
            "pf_only": pf_any and not mean_any,
            "mean_only": mean_any and not pf_any,
            "both": pf_any and mean_any,
            "first": first, "min_pf": min_pf, "worst_mean": worst_mean}


def simulate(groups: list[np.ndarray], true_mean: float, pooled_mean: float,
             sims: int, seed: int) -> dict:
    shift = true_mean - pooled_mean
    shifted = [g + shift for g in groups]
    rng = np.random.default_rng(seed)
    keys = ("pass", "fail", "pf_any", "mean_any", "union_any",
            "pf_only", "mean_only", "both")
    counts = {k: 0 for k in keys}
    first = {"none": 0, "PF": 0, "mean": 0, "both": 0}
    min_pfs, worst_means = [], []
    for _ in range(sims):
        r = one_sim(shifted, rng, gp.INNER)
        for k in keys:
            counts[k] += int(r[k])
        first[r["first"]] += 1
        min_pfs.append(r["min_pf"])
        worst_means.append(r["worst_mean"])
    rates = {k: v / sims for k, v in counts.items()}
    return {"rates": rates, "first": {k: v / sims for k, v in first.items()},
            "median_min_pf": float(np.median(min_pfs)),
            "median_worst_mean": float(np.median(worst_means))}


def main() -> int:
    for p in (DATA / "fade_book_ext.csv", DATA / "fade_book_oos.csv",
              DATA / "ge6_forward_log.csv"):
        if not p.exists():
            print(f"missing input: {p}")
            return 2
    groups, pooled_net, fwd_net = gp.load_sessions()
    ntr = int(sum(len(g) for g in groups))

    say("G2 kill-switch clause split in the simulation (pre-registered 2026-12-21)")
    say(f"population: {ntr} trades over {len(groups)} sessions, net of "
        f"{gp.FLOOR_BPS} bps floor; pooled net mean {pooled_net:+.3f}%; "
        f"forward log mean {fwd_net:+.3f}%")
    say(f"clauses: PF < {gp.PF_KILL} on any rolling 20-trade window, or mean < "
        f"{gp.MEAN_KILL:.1f}% on any rolling 20-trade window (PREREG_GE6 section 5)")
    say(f"simulation: {gp.SIMS} logs per scenario, same draws as g2_power.py "
        f"({gp.INNER} inner draws, seed {gp.SEED})")

    scenarios = [
        ("S0 null (true mean 0.000%)", 0.0),
        (f"S1 pooled >=6% effect ({pooled_net:+.3f}%)", pooled_net),
        ("S2 decay (true mean +0.100%)", 0.10),
        (f"S3 current forward mean ({fwd_net:+.3f}%)", fwd_net),
    ]
    mismatches = []
    for label, truth in scenarios:
        r = simulate(groups, truth, pooled_net, gp.SIMS, gp.SEED)
        ref = gp.simulate(groups, truth, pooled_net, gp.SIMS, gp.SEED)
        rt = r["rates"]
        say(f"\n[{label}]")
        say(f"  combined kill switch (union): {rt['union_any'] * 100:5.1f}%  "
            f"(g2_power.py: {ref['kill'] * 100:5.1f}%)")
        if abs(rt["union_any"] - ref["kill"]) > 1e-12:
            mismatches.append(label)
            say("  RECONCILIATION MISMATCH")
        say(f"  PF clause ever (< {gp.PF_KILL}):        {rt['pf_any'] * 100:5.1f}%")
        say(f"  mean clause ever (< {gp.MEAN_KILL:.1f}%):      {rt['mean_any'] * 100:5.1f}%")
        say(f"  PF only:                    {rt['pf_only'] * 100:5.1f}%")
        say(f"  mean only:                  {rt['mean_only'] * 100:5.1f}%")
        say(f"  both clauses (any windows): {rt['both'] * 100:5.1f}%")
        fs = r["first"]
        say(f"  earliest triggering window: PF only {fs['PF'] * 100:4.1f}%, "
            f"mean only {fs['mean'] * 100:4.1f}%, both {fs['both'] * 100:4.1f}%, "
            f"never {fs['none'] * 100:4.1f}%")
        say(f"  median over logs of worst window PF {r['median_min_pf']:.2f}, "
            f"worst window mean {r['median_worst_mean']:+.2f}%")

    say("")
    if mismatches:
        say(f"VERDICT: FAIL - union rate differs from g2_power.py in: {mismatches}")
        rc = 1
    else:
        say("VERDICT: RECONCILED - union clause rate equals g2_power.py's combined "
            "kill-switch rate in every scenario")
        rc = 0
    say("No rule, threshold, book, forward log or ledger is changed; this is a "
        "breakdown of the existing kill-switch rule's simulated triggers.")

    OUT.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    LOG.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    print(f"\nwrote {OUT.relative_to(ROOT)} and {LOG.relative_to(ROOT)}")
    return rc


if __name__ == "__main__":
    sys.exit(main())

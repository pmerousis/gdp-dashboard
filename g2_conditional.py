#!/usr/bin/env python3
"""Conditional operating characteristic of G2 and the kill switch from the stored log.

PRE-REGISTRATION (written 2026-12-22, before this run was seen):

Rule under test (docs/PREREG_GE6.md sections 3 and 5, unchanged):
  G2: promote the >=6% cell only when the forward log holds >= 40 trades over
      >= 20 sessions AND the session-clustered 95% interval on net P&L per
      trade, at the 2.86 bps floor cost, lies entirely above zero (below zero
      entirely -> FAIL; otherwise the gate stays COLLECTING).
  Kill switch: any rolling 20 forward >=6% trades with profit factor < 0.8 or
      mean < -1.0% per trade at the floor cost withdraws the cell; it takes
      precedence over the gate.

Question: starting from the stored forward log as it stands (13 trades over 9
sessions), what does the existing rule do if later sessions arrive from the
same session distribution as the stored log? This is the conditional operating
characteristic of the rule, not a new trial and not a re-score: it changes no
rule, threshold, book, log, lock or ledger.

Input: data/ge6_forward_log.csv, sessions after 2026-11-24, in file order.
Net per trade is the `net` column, checked to equal gross - 2.86 bps within
1e-3 on every row.

Samples:
  - PRIMARY: the full stored log (13 trades over 9 sessions).
  - SECONDARY: the stored log without the rows dated 2026-11-27 (11 trades
    over 8 sessions), the disclosed early-close session. Sensitivity only; the
    primary log is the gate sample and no filter is applied by this script.

Simulation design:
  - The sample's own sessions are the population: each stored session is one
    cluster holding its trades in file order. Future sessions are drawn with
    replacement from these clusters; each draw appends that session's trades
    after the stored trades. The stored trades stay in place and are not
    resampled.
  - Stopping: draw and append sessions until the log holds >= 40 trades AND
    >= 20 sessions (the G2 sample floor). Trade and session counts are stored
    plus appended.
  - Kill switch (section 5): over every rolling window of 20 consecutive
    trades in the final log order (stored then appended), profit factor =
    sum(positive net) / |sum(negative net)| (infinite with no loss) and mean
    net; any window with PF < 0.8 OR mean < -1.0% -> WITHDRAWN. That includes
    every window that existed at an earlier point of the same log. WITHDRAWN
    takes precedence over the gate, as in g2_gate.py.
  - Gate G2 (section 3): only when the kill switch did not fire, on the final
    log: session-clustered bootstrap of the mean net per trade, appended and
    stored sessions resampled with replacement, 10,000 draws, seed 20261222;
    95% interval = the 2.5% and 97.5% sample percentiles, index rule as in
    g2_gate.py; lo > 0 -> PASS; hi < 0 -> FAIL; otherwise COLLECTING.
    The draw stream is vectorized in NumPy with the same seed and settings.
  - 2,000 simulated logs per sample; outer RNG seed 20261222 (NumPy
    default_rng), inner bootstrap seed 20261222 for every simulated log.
  -     Report: P(PASS), P(FAIL), P(COLLECTING), P(WITHDRAWN); Monte Carlo
    standard error of the largest probability; mean trades and sessions at
    the floor; withdrawal split by clause (PF met ever, mean met ever, both
    ever, over all windows of all simulated logs); mean net per trade of the
    simulated logs that PASS. A simulation is an operating characteristic,
    not a trial (0 under the trial accounting proposal).

Post-run code correction (2026-12-22, review), labelled: the first run (kept
in logs/g2_conditional_1222_firstrun.log) stopped the kill-window scan at the
first firing window, so a log was classed "PF only" even when a later window
also met the mean clause (and the reverse). The scan now covers every window
of every simulated log. The withdrawal rule, the gate, the seeds, the draws
and the PASS/FAIL/COLLECTING/WITHDRAWN probabilities are unchanged; only the
clause shares can change. The corrected run is the second run.

Outputs: data/g2_conditional.txt; copy in logs/g2_conditional_1222.log.
Exit codes: 0 completed, 2 missing input.
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LOG_CSV = DATA / "ge6_forward_log.csv"
OUT = DATA / "g2_conditional.txt"
RUN_LOG = ROOT / "logs" / "g2_conditional_1222.log"
FLOOR_BPS = 2.86
FLOOR = FLOOR_BPS / 100.0
SEED = 20261222
DRAWS = 10_000
SIMS = 2_000
GATE_TRADES, GATE_SESSIONS = 40, 20
KILL_WINDOW = 20
PF_CUT = 0.8
MEAN_CUT = -1.0
DISCLOSED = "2026-11-27"

_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def read_log() -> list[dict]:
    rows = []
    with LOG_CSV.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["session"] <= "2026-11-24":
                continue
            gross, net = float(r["gross"]), float(r["net"])
            if abs(net - (gross - FLOOR_BPS / 100.0)) > 1e-3:
                raise ValueError(f"net != gross - floor on {r['session']} {r['symbol']}")
            rows.append({"session": r["session"], "symbol": r["symbol"],
                         "side": r["side"], "gross": gross, "net": net})
    return rows


def session_groups(rows: list[dict]) -> list[np.ndarray]:
    """Stored sessions as clusters, in order of first appearance (= file order)."""
    order: list[str] = []
    by: dict[str, list[float]] = {}
    for r in rows:
        if r["session"] not in by:
            order.append(r["session"])
            by[r["session"]] = []
        by[r["session"]].append(r["net"])
    return [np.array(by[s], dtype=float) for s in order]


def kill_fires(vals: np.ndarray) -> tuple[bool, bool, bool]:
    """(fired, pf_clause met, mean_clause met) over all rolling 20-trade windows."""
    pf_hit = mean_hit = False
    for i in range(KILL_WINDOW, len(vals) + 1):
        w = vals[i - KILL_WINDOW:i]
        loss = -float(w[w < 0].sum())
        gain = float(w[w > 0].sum())
        pf_hit |= (gain / loss if loss > 0 else float("inf")) < PF_CUT
        mean_hit |= float(w.mean()) < MEAN_CUT
    return pf_hit or mean_hit, pf_hit, mean_hit


def gate_verdict(groups: list[np.ndarray]) -> tuple[str, float]:
    """G2 gate on a session-cluster list; returns (verdict, mean net)."""
    sums = np.array([g.sum() for g in groups], dtype=float)
    cnts = np.array([len(g) for g in groups], dtype=float)
    mean = float(sums.sum() / cnts.sum())
    k = len(groups)
    rng = np.random.default_rng(SEED)
    pp = rng.integers(0, k, size=(DRAWS, k))
    means = sums[pp].sum(axis=1) / cnts[pp].sum(axis=1)
    means.sort()
    lo = float(means[int(0.025 * DRAWS)])
    hi = float(means[int(0.975 * DRAWS) - 1])
    if lo > 0:
        return "PASS", mean
    if hi < 0:
        return "FAIL", mean
    return "COLLECTING", mean


def simulate(rows: list[dict], label: str) -> dict:
    clusters = session_groups(rows)
    start_vals = np.array([r["net"] for r in rows], dtype=float)
    start_sessions = len(clusters)
    start_trades = len(rows)
    rng = np.random.default_rng(SEED)
    counts = {"PASS": 0, "FAIL": 0, "COLLECTING": 0, "WITHDRAWN": 0}
    pf_only = mean_only = both = 0
    pass_means: list[float] = []
    trades_at_stop: list[int] = []
    sessions_at_stop: list[int] = []
    n = len(clusters)
    for _ in range(SIMS):
        picks: list[int] = []
        nt = start_trades
        ns = start_sessions
        while nt < GATE_TRADES or ns < GATE_SESSIONS:
            j = int(rng.integers(0, n))
            picks.append(j)
            nt += len(clusters[j])
            ns += 1
        vals = np.concatenate([start_vals] + [clusters[j] for j in picks])
        fired, pf_hit, mean_hit = kill_fires(vals)
        trades_at_stop.append(nt)
        sessions_at_stop.append(ns)
        if fired:
            verdict = "WITHDRAWN"
            if pf_hit and mean_hit:
                both += 1
            elif pf_hit:
                pf_only += 1
            else:
                mean_only += 1
        else:
            verdict, mn = gate_verdict(clusters + [clusters[j] for j in picks])
            if verdict == "PASS":
                pass_means.append(mn)
        counts[verdict] += 1
    return {
        "label": label, "counts": counts,
        "pf_only": pf_only, "mean_only": mean_only, "both": both,
        "pass_mean": float(np.mean(pass_means)) if pass_means else float("nan"),
        "trades": float(np.mean(trades_at_stop)),
        "sessions": float(np.mean(sessions_at_stop)),
    }


def pct(k: int) -> float:
    return 100.0 * k / SIMS


def se_max(counts: dict) -> float:
    p = max(counts.values()) / SIMS
    return 100.0 * (p * (1.0 - p) / SIMS) ** 0.5


def describe(rows: list[dict], name: str) -> None:
    nets = np.array([r["net"] for r in rows])
    gross = np.array([r["gross"] for r in rows])
    say(f"  {name}: {len(rows)} trades / {len({r['session'] for r in rows})} sessions "
        f"({min(r['session'] for r in rows)} .. {max(r['session'] for r in rows)}); "
        f"gross mean {gross.mean():+.3f}%, net mean {nets.mean():+.3f}%, "
        f"win {100.0 * (nets > 0).mean():.1f}%")


def main() -> int:
    if not LOG_CSV.exists():
        print(f"missing input: {LOG_CSV.relative_to(ROOT)}")
        return 2
    rows = read_log()
    if not rows:
        print("missing input: data/ge6_forward_log.csv holds no sessions after 2026-11-24")
        return 2
    primary = rows
    secondary = [r for r in rows if r["session"] != DISCLOSED]

    say("Conditional operating characteristic of G2 and the kill switch "
        "(pre-registered 2026-12-22)")
    say(f"stored forward log: data/ge6_forward_log.csv; net = gross - {FLOOR_BPS} bps floor; "
        "sessions after 2026-11-24")
    describe(primary, "PRIMARY (full log)")
    describe(secondary, f"SECONDARY (excl. {DISCLOSED})")
    say(f"\nrules: G2 floor >= {GATE_TRADES} trades and >= {GATE_SESSIONS} sessions; "
        f"clustered 95% interval, {DRAWS} draws, seed {SEED};")
    say(f"       kill switch rolling {KILL_WINDOW}-trade PF < {PF_CUT} or mean < "
        f"{MEAN_CUT:.1f}% net, takes precedence over the gate")
    say(f"simulation: {SIMS} future paths per sample, outer seed {SEED}; future sessions "
        "drawn with replacement from the sample's own stored sessions; stored trades "
        "stay in place; stop at the 40/20 floor")
    say("\nsample                                P(PASS)  P(FAIL)  P(COLLECT)  "
        "P(WITHDRAWN)  se_max  trades  sessions")
    results = []
    for rows_i, name in ((primary, "PRIMARY"), (secondary, "SECONDARY")):
        label = f"{name} ({len(rows_i)}/{len({r['session'] for r in rows_i})})"
        r = simulate(rows_i, label)
        results.append(r)
        c = r["counts"]
        say(f"{label:36} {pct(c['PASS']):7.1f}%  {pct(c['FAIL']):6.1f}%  "
            f"{pct(c['COLLECTING']):10.1f}%  {pct(c['WITHDRAWN']):11.1f}%  "
            f"{se_max(c):5.2f}  {r['trades']:6.1f}  {r['sessions']:8.1f}")
    say("\nwithdrawal clauses among all simulated logs:")
    for r in results:
        say(f"  {r['label']:16} PF clause only {pct(r['pf_only']):5.1f}% | "
            f"mean clause only {pct(r['mean_only']):5.1f}% | both {pct(r['both']):5.1f}%")
    say("\nmean net per trade at the floor of simulated logs that PASS:")
    for r in results:
        say(f"  {r['label']:16} {r['pass_mean']:+.3f}%")
    say("\nReading: these probabilities are the operating characteristic of the "
        "existing G2 gate and kill switch, conditional on the stored log's own "
        "session distribution. They are not a new trial, not a verdict on the "
        ">=6% cell, and they change no rule, threshold, book, log, lock or ledger. "
        "The stored log itself is at COLLECTING (13/9); the kill-switch windows "
        "are not evaluable until a log holds 20 trades, which this simulation "
        "reaches by construction.")

    text = "\n".join(_lines) + "\n"
    OUT.write_text(text, encoding="utf-8")
    RUN_LOG.parent.mkdir(exist_ok=True)
    RUN_LOG.write_text(text, encoding="utf-8")
    print(f"\nwrote {OUT.relative_to(ROOT)} and {RUN_LOG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

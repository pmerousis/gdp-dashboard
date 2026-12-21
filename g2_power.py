#!/usr/bin/env python3
"""Pre-registered power and operating characteristics of gate G2 and the kill switch.

PRE-REGISTRATION (written 2026-12-21, before this run was seen):

Rule under test (docs/PREREG_GE6.md sections 3 and 5, unchanged):
  G2: promote the >=6% cell only when the forward log holds >= 40 trades over
      >= 20 sessions AND the session-clustered 95% interval on net P&L per
      trade, at the 2.86 bps floor cost, lies entirely above zero.
  Kill switch: any rolling 20 forward >=6% trades with profit factor < 0.8 or
      mean < -1.0% per trade at the floor cost withdraws the cell.

Inputs (stored, no new data): the pooled >=6% trades of data/fade_book_ext.csv
(179 trades, 86 sessions) and data/fade_book_oos.csv (70 trades, 38 sessions):
249 trades over 124 sessions, net per trade = gross pnl - 0.0286 pp. Sessions
are the clusters: a simulated forward log is built by resampling those 124
sessions with replacement.

Simulation design:
  - One simulated forward log: draw 20 sessions with replacement; if the sample
    holds fewer than 40 trades, keep drawing further sessions (up to 60) until
    it holds at least 40 trades - so every simulated log meets the G2 sample
    floor. Trades within a session stay together and in stored order.
  - G2 test on that log: session-clustered 95% percentile bootstrap interval of
    the mean net pnl per trade, 400 draws, resampling sessions with
    replacement; PASS if the lower percentile > 0, FAIL if the upper percentile
    < 0 (the rule's "entirely below zero"), otherwise COLLECTING.
  - Kill switch on that log: computed over every rolling 20-trade window in log
    order; triggered if any window has profit factor < 0.8 or mean < -1.0%.
  - Scenarios (true net mean per trade; every pooled trade is shifted by
    true_mean minus the pooled net mean, keeping the full distribution and
    clustering):
      S0 null: 0.0% (false-promotion rate of the gate)
      S1 pooled >=6% effect: the observed pooled net mean (reported)
      S2 decay: +0.10%
      S3 current forward mean: the mean net of data/ge6_forward_log.csv
  - 2,000 simulated logs per scenario, common random numbers not required,
    numpy default_rng seed 20261221 for every scenario in the order S0..S3.
  - MDE at 80% power: smallest true net mean (bisection on [0, 5]%, 1,000
    simulated logs per point, at most 12 steps, same seed and procedure) at
    which P(G2 PASS) >= 0.80.

Outputs: data/g2_power.txt; copy in logs/g2_power_1221.log.
Exit codes: 0 completed, 2 missing input.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = DATA / "g2_power.txt"
LOG = ROOT / "logs" / "g2_power_1221.log"
FLOOR_BPS = 2.86
FLOOR = FLOOR_BPS / 100.0
SEED = 20261221
SIMS = 2_000
INNER = 400
MDE_SIMS = 1_000
MIN_SESSIONS = 20
MIN_TRADES = 40
MAX_SESSIONS = 60
PF_KILL = 0.8
MEAN_KILL = -1.0

_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def load_sessions() -> tuple[list[np.ndarray], float, float]:
    frames = []
    for path in (DATA / "fade_book_ext.csv", DATA / "fade_book_oos.csv"):
        d = pd.read_csv(path)
        d = d[d["gap_pct"].abs() >= 6.0]
        frames.append(d[["session", "pnl"]])
    allg = pd.concat(frames, ignore_index=True)
    allg["net"] = allg["pnl"] - FLOOR_BPS / 100.0
    groups = [g["net"].to_numpy(float)
              for _, g in allg.sort_values("session", kind="mergesort").groupby("session", sort=True)]
    pooled_net = float(allg["net"].mean())
    fwd = pd.read_csv(DATA / "ge6_forward_log.csv")
    fwd_net = float(fwd["net"].mean())
    return groups, pooled_net, fwd_net


def one_sim(groups: list[np.ndarray], rng: np.random.Generator,
            inner: int) -> tuple[bool, bool, bool, int, int]:
    """One simulated log -> (gate_pass, gate_fail, kill, trades, sessions)."""
    n = len(groups)
    picks = list(rng.integers(0, n, size=MIN_SESSIONS))
    count = int(sum(len(groups[j]) for j in picks))
    while count < MIN_TRADES and len(picks) < MAX_SESSIONS:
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
    kill = False
    if len(vals) >= 20:
        for i in range(20, len(vals) + 1):
            w = vals[i - 20:i]
            mean_w = float(w.mean())
            losses = float(-w[w < 0].sum())
            pf = float(w[w > 0].sum()) / losses if losses > 0 else float("inf")
            if pf < PF_KILL or mean_w < MEAN_KILL:
                kill = True
                break
    return passed, failed, kill, int(len(vals)), k


def simulate(groups: list[np.ndarray], true_mean: float, pooled_mean: float,
             sims: int, seed: int) -> dict:
    shift = true_mean - pooled_mean
    shifted = [g + shift for g in groups]
    rng = np.random.default_rng(seed)
    npass = nfail = nkill = 0
    trades, sessions = [], []
    for _ in range(sims):
        p, f, k, nt, ns = one_sim(shifted, rng, INNER)
        npass += p
        nfail += f
        nkill += k
        trades.append(nt)
        sessions.append(ns)
    return {"pass": npass / sims, "fail": nfail / sims,
            "collect": 1.0 - (npass + nfail) / sims, "kill": nkill / sims,
            "trades_mean": float(np.mean(trades)), "sessions_mean": float(np.mean(sessions))}


def mde80(groups: list[np.ndarray], pooled_mean: float) -> tuple[float, float]:
    lo, hi = 0.0, 5.0
    rng_seed = SEED + 1000
    best = hi
    for _ in range(12):
        mid = 0.5 * (lo + hi)
        r = simulate(groups, mid, pooled_mean, MDE_SIMS, rng_seed)
        rng_seed += 1
        best = mid
        if r["pass"] >= 0.80:
            hi = mid
        else:
            lo = mid
        if hi - lo < 0.02:
            break
    return best if best is not None else float("nan"), 0.0


def main() -> int:
    for p in (DATA / "fade_book_ext.csv", DATA / "fade_book_oos.csv",
              DATA / "ge6_forward_log.csv"):
        if not p.exists():
            print(f"missing input: {p}")
            return 2
    groups, pooled_net, fwd_net = load_sessions()
    ntr = int(sum(len(g) for g in groups))

    say("G2 gate and kill-switch power: simulation on the pooled >=6% trades "
        "(pre-registered 2026-12-21)")
    say(f"population: {ntr} trades over {len(groups)} sessions (book 179/86 + era 70/38), "
        f"net of {FLOOR_BPS} bps floor; pooled net mean {pooled_net:+.3f}%; "
        f"forward log mean {fwd_net:+.3f}%")
    say(f"rules: G2 needs >= {MIN_TRADES} trades over >= {MIN_SESSIONS} sessions and a "
        f"clustered 95% CI above zero; kill switch: rolling 20-trade PF < {PF_KILL} or "
        f"mean < {MEAN_KILL:.1f}%")
    say(f"simulation: {SIMS} logs per scenario, {INNER} session-bootstrap draws for the "
        f"CI, seed {SEED}; tick-floor net cost {FLOOR_BPS} bps")

    scenarios = [
        ("S0 null (true mean 0.000%)", 0.0),
        (f"S1 pooled >=6% effect ({pooled_net:+.3f}%)", pooled_net),
        ("S2 decay (true mean +0.100%)", 0.10),
        (f"S3 current forward mean ({fwd_net:+.3f}%)", fwd_net),
    ]
    say("\nscenario                               P(G2 PASS)  P(G2 FAIL)  P(collect)  "
        "P(kill switch)  trades  sessions")
    out = {}
    for label, truth in scenarios:
        r = simulate(groups, truth, pooled_net, SIMS, SEED)
        out[label] = r
        say(f"{label:38} {r['pass'] * 100:9.1f}%  {r['fail'] * 100:9.1f}%  "
            f"{r['collect'] * 100:9.1f}%  {r['kill'] * 100:13.1f}%  "
            f"{r['trades_mean']:6.1f}  {r['sessions_mean']:8.1f}")

    mde, _ = mde80(groups, pooled_net)
    say(f"\nMDE at 80% power for G2: true net mean {mde:+.3f}%/trade "
        f"(bisection on [0, 5]%, {MDE_SIMS} logs per point)")
    say("\nReading: P(G2 PASS) under the null is the gate's false-promotion rate at "
        "its 40-trade / 20-session floor; P(G2 PASS) under S1 is its power to "
        "promote the pooled >=6% cell if that effect is the true one. No rule, "
        "threshold, book, forward log or ledger is changed.")

    OUT.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    LOG.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    print(f"\nwrote {OUT.relative_to(ROOT)} and {LOG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""G2 gate and kill-switch runner for the forward >=6% log (PREREG_GE6 §3, §5).

`docs/PREREG_GE6.md` §3 fixes gate G2: the >=6% cell is promoted only when the
forward log holds >= 40 trades over >= 20 sessions AND the session-clustered
95% interval on net P&L per trade, at the floor cost, lies entirely above
zero; it fails if the interval lies entirely below zero and stays collecting
otherwise. §5 fixes the kill switch: any rolling 20 forward >=6% trades with
profit factor < 0.8 or mean < -1.0% a trade at the floor cost withdraws the
cell. Until now no script executed either rule; they were printed by hand on
the progress page. This file executes them and changes no rule, book, log or
ledger.

Operational reading (written 2026-12-22, before the first run; the live log
holds 13 trades over 9 sessions, so neither the gate floor nor a 20-trade
window is reached yet):
  - data: data/ge6_forward_log.csv (one row per forward >=6% trade), in file
    order (session, then symbol as written); sessions after 2026-11-24.
  - net per trade: the `net` column (gross minus the 2.86 bps tick floor),
    checked to equal gross - 2.86 bps within 1e-3 on every row.
  - gate floor: >= 40 trades AND >= 20 sessions (§3).
  - G2 interval: session-clustered bootstrap, sessions resampled with
    replacement, 10,000 draws, seed 20261222; each draw is the mean net per
    trade over the drawn sessions' trades; 95% interval = the 2.5% and 97.5%
    percentiles. §3 names no seed or draw count, so they are fixed here
    before the floor is reached and are not changed afterwards.
    interval entirely above zero -> PASS (promote);
    interval entirely below zero -> FAIL;
    otherwise -> COLLECTING (no verdict; the gate stays open).
  - kill switch (§5): every rolling window of 20 consecutive trades in log
    order; profit factor = sum(positive net) / |sum(negative net)| (infinite
    when there is no loss); mean = window mean net. Any window with PF < 0.8
    OR mean < -1.0% -> WITHDRAWN. Not evaluable while the log holds < 20
    trades. The kill switch takes precedence over the gate: WITHDRAWN is
    reported even if the gate floor is met.
  - one-shot lock: when a decision is reached (PASS, FAIL or WITHDRAWN) the
    text is written to data/g2_gate.txt and a later run refuses to overwrite
    it unless --overwrite is passed (for a data correction, not a re-look).
    While the state is COLLECTING nothing is locked; the status is printed
    and copied to logs/g2_gate_1222.log.

Usage:
    python3 g2_gate.py               # status; decides only when a rule is reached
    python3 g2_gate.py --selfcheck   # synthetic logs only, never reads the log
    python3 g2_gate.py --overwrite   # allow a second write (data correction)

Exit codes:
    0  G2 PASS, or selfcheck passed
    1  G2 FAIL or kill switch WITHDRAWN, or selfcheck failed
    2  input missing
    3  COLLECTING, or the decision file already exists (one-shot locked)
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LOG_CSV = DATA / "ge6_forward_log.csv"
OUT = DATA / "g2_gate.txt"
RUN_LOG = ROOT / "logs" / "g2_gate_1222.log"
FLOOR_BPS = 2.86
SEED = 20261222
DRAWS = 10_000
GATE_TRADES, GATE_SESSIONS = 40, 20
KILL_WINDOW = 20
PF_CUT = 0.8
MEAN_CUT = -1.0


def read_log() -> list[tuple[str, float]]:
    rows: list[tuple[str, float]] = []
    with LOG_CSV.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["session"] <= "2026-11-24":
                continue
            gross = float(r["gross"])
            net = float(r["net"])
            if abs(net - (gross - FLOOR_BPS / 100.0)) > 1e-3:
                raise ValueError(f"ge6 log net {net} != gross - floor on "
                                 f"{r['session']} {r['symbol']}")
            rows.append((r["session"], net))
    return rows


def interval(rows: list[tuple[str, float]], seed: int = SEED,
             draws: int = DRAWS) -> tuple[float, float, float]:
    by: dict[str, list[float]] = {}
    for s, v in rows:
        by.setdefault(s, []).append(v)
    keys = list(by)
    rng = random.Random(seed)
    means = []
    for _ in range(draws):
        flat = [x for _ in keys for x in by[keys[rng.randrange(len(keys))]]]
        means.append(sum(flat) / len(flat))
    means.sort()
    return (means[int(0.025 * draws)], means[int(0.975 * draws) - 1],
            sum(v for _, v in rows) / len(rows))


def kill_windows(rows: list[tuple[str, float]]) -> tuple[float, float, int]:
    """Worst rolling 20-trade PF and mean over the log, and windows checked."""
    worst_pf = float("inf")
    worst_mean = float("inf")
    n = 0
    for i in range(KILL_WINDOW, len(rows) + 1):
        w = [v for _, v in rows[i - KILL_WINDOW:i]]
        gain = sum(x for x in w if x > 0)
        loss = -sum(x for x in w if x < 0)
        pf = gain / loss if loss > 0 else float("inf")
        worst_pf = min(worst_pf, pf)
        worst_mean = min(worst_mean, sum(w) / len(w))
        n += 1
    return worst_pf, worst_mean, n


def evaluate(rows: list[tuple[str, float]]) -> tuple[str, list[str]]:
    sessions = len({s for s, _ in rows})
    lines = [f"G2 gate and kill switch (docs/PREREG_GE6.md §3, §5)",
             f"sample: {len(rows)} forward >=6% trades over {sessions} sessions "
             f"(data/ge6_forward_log.csv, sessions after 2026-11-24), net of "
             f"{FLOOR_BPS} bps floor"]
    if len(rows) < KILL_WINDOW:
        lines.append(f"kill switch: not evaluable ({len(rows)} < {KILL_WINDOW} "
                     "trades in the log)")
    else:
        pf, mean, n = kill_windows(rows)
        fired = pf < PF_CUT or mean < MEAN_CUT
        lines.append(f"kill switch: {n} rolling {KILL_WINDOW}-trade window(s); "
                     f"worst PF {pf:.2f} (cut < {PF_CUT}), worst mean "
                     f"{mean:+.3f}% (cut < {MEAN_CUT:.1f}%) -> "
                     f"{'WITHDRAWN' if fired else 'not triggered'}")
        if fired:
            lines += ["", "VERDICT: WITHDRAWN (kill switch, PREREG_GE6 §5)"]
            return "WITHDRAWN", lines
    if len(rows) < GATE_TRADES or sessions < GATE_SESSIONS:
        lines.append(f"gate G2: collecting - {len(rows)}/{GATE_TRADES} trades, "
                     f"{sessions}/{GATE_SESSIONS} sessions; no interval computed")
        lines += ["", "VERDICT: COLLECTING"]
        return "COLLECTING", lines
    lo, hi, mean = interval(rows)
    if lo > 0:
        verdict = "PASS"
    elif hi < 0:
        verdict = "FAIL"
    else:
        verdict = "COLLECTING"
    lines.append(f"gate G2: mean net {mean:+.3f}%/trade; session-clustered 95% "
                 f"interval [{lo:+.3f}, {hi:+.3f}] (seed {SEED}, {DRAWS} draws)")
    lines += ["", f"VERDICT: {verdict}"]
    return verdict, lines


def selfcheck() -> int:
    ok = True
    # a) 40 trades over 20 sessions, every trade +0.5%: gate PASS
    good = [(f"2026-12-{i // 2 + 1:02d}", 0.5) for i in range(40)]
    v, _ = evaluate(good)
    print(f"selfcheck steady gain:   {v} (expect PASS)")
    ok &= v == "PASS"
    # b) 40 trades over 20 sessions, every trade -0.5%: kill switch WITHDRAWN
    bad = [(f"2026-12-{i // 2 + 1:02d}", -0.5) for i in range(40)]
    v, _ = evaluate(bad)
    print(f"selfcheck steady loss:   {v} (expect WITHDRAWN)")
    ok &= v == "WITHDRAWN"
    # c) alternating +0.2 / -0.2: PF 1.0, mean 0.0, interval spans zero
    flat = [(f"2026-12-{i // 2 + 1:02d}", 0.2 if i % 2 else -0.2) for i in range(40)]
    v, _ = evaluate(flat)
    print(f"selfcheck flat noise:    {v} (expect COLLECTING)")
    ok &= v == "COLLECTING"
    # d) too few trades: COLLECTING
    v, _ = evaluate(good[:13])
    print(f"selfcheck 13 trades:     {v} (expect COLLECTING)")
    ok &= v == "COLLECTING"
    # e) 20-trade window: one -120% loss and 19 wins of +5.2% -> PF 0.82 but
    #    mean -1.06%: the mean clause alone must withdraw the cell
    mixed = [(f"2026-12-{i // 2 + 1:02d}", -120.0 if i == 0 else 5.2) for i in range(20)]
    pf, mean, _ = kill_windows(mixed)
    v = "WITHDRAWN" if (pf < PF_CUT or mean < MEAN_CUT) else "COLLECTING"
    print(f"selfcheck mean clause:   {v} (expect WITHDRAWN; PF {pf:.2f}, mean {mean:+.2f})")
    ok &= v == "WITHDRAWN" and pf >= PF_CUT and mean < MEAN_CUT
    print("SELFCHECK:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--selfcheck", action="store_true")
    ap.add_argument("--overwrite", action="store_true")
    a = ap.parse_args(argv)
    if a.selfcheck:
        return selfcheck()
    if not LOG_CSV.exists():
        print(f"missing: {LOG_CSV.relative_to(ROOT)}")
        return 2
    if OUT.exists() and not a.overwrite:
        print(f"NOT RUNNABLE - {OUT.relative_to(ROOT)} already exists; the gate "
              "decision is one-shot (use --overwrite only for a data correction)")
        return 3
    verdict, lines = evaluate(read_log())
    text = "\n".join(lines) + "\n"
    print(text, end="")
    if verdict == "COLLECTING":
        RUN_LOG.parent.mkdir(exist_ok=True)
        RUN_LOG.write_text(text, encoding="utf-8")
        return 3
    OUT.write_text(text, encoding="utf-8")
    RUN_LOG.parent.mkdir(exist_ok=True)
    RUN_LOG.write_text(text, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

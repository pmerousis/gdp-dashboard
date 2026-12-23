#!/usr/bin/env python3
"""LONG-only forward >=6% diagnostic runner (docs/PREREG_LONG_FORWARD.md).

`docs/PREREG_LONG_FORWARD.md` (written 2026-12-22) fixes a separate diagnostic
on the LONG rows of the forward >=6% log. This file executes that rule. It
changes no rule in `docs/PREREG_GE6.md`, no book, forward log or ledger, and
it never writes `data/g2_gate.txt` or `data/f3_isotonic.txt`.

Operational reading (runner written 2026-12-23, before the floor is reached;
the log then holds 5 LONG trades over 5 sessions, so no verdict is possible):
  - data: `data/ge6_forward_log.csv`, sessions after 2026-11-24, rows with
    side == "LONG", in file order.
  - net per trade: the `net` column (gross minus the 2.86 bps tick floor),
    checked to equal gross - 2.86 bps within 1e-3 on every row.
  - declared early closes: 2026-11-27 and 2026-12-24 (docs/PREREG_GE6.md §7,
    the same dates as `early_close_check.py`). A LONG row on a declared early
    close is excluded from the primary sample; an all-LONG-rows sensitivity is
    printed beside it and does not set the label.
  - floor: >= 40 LONG trades AND >= 20 sessions in the primary sample. Before
    the floor the state is COLLECTING: counts only, no interval, no label and
    no lock.
  - kill switch: every rolling window of 20 consecutive LONG trades of the
    primary sample, in log order; profit factor = sum(positive net) /
    |sum(negative net)| (infinite when there is no loss); mean = window mean
    net. Any window with PF < 0.8 OR mean < -1.0% -> WITHDRAWN. Evaluable from
    the 20th LONG trade, before the floor. WITHDRAWN takes precedence over the
    gate.
  - interval: session-clustered bootstrap, sessions resampled with
    replacement, 10,000 draws, seed 20261222; each draw is the mean net per
    trade over the drawn sessions' trades; 95% interval = the 2.5% and 97.5%
    sample percentiles. Entirely above zero -> PASS; entirely below zero ->
    FAIL; otherwise COLLECTING.
  - one-shot lock: the first PASS, FAIL or WITHDRAWN is written to
    `data/long_gate.txt`; a later run refuses to overwrite it unless
    --overwrite is passed (only for a labelled data correction, not a
    re-look). The lock is never deleted. COLLECTING writes
    `logs/long_gate_1223.log` only and locks nothing.

Usage:
    python3 long_gate.py               # status; decides only when a rule is reached
    python3 long_gate.py --selfcheck   # synthetic logs only, never reads the log
    python3 long_gate.py --overwrite   # allow a second write (data correction)

Exit codes:
    0  PASS, or selfcheck passed
    1  FAIL or WITHDRAWN, or selfcheck failed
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
OUT = DATA / "long_gate.txt"
RUN_LOG = ROOT / "logs" / "long_gate_1223.log"
FLOOR_BPS = 2.86
SEED = 20261222
DRAWS = 10_000
GATE_TRADES, GATE_SESSIONS = 40, 20
KILL_WINDOW = 20
PF_CUT = 0.8
MEAN_CUT = -1.0
EARLY_CLOSES = {"2026-11-27", "2026-12-24"}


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
            if r.get("side") == "LONG":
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
    """Worst rolling 20-trade PF and mean over the rows, and windows checked."""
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
    excluded = [(s, v) for s, v in rows if s in EARLY_CLOSES]
    primary = [(s, v) for s, v in rows if s not in EARLY_CLOSES]
    p_sessions = len({s for s, _ in primary})
    p_mean = sum(v for _, v in primary) / len(primary) if primary else float("nan")
    lines = ["LONG-only forward >=6% diagnostic (docs/PREREG_LONG_FORWARD.md)",
             f"LONG rows: {len(rows)} trades over {sessions} sessions "
             f"(data/ge6_forward_log.csv, sessions after 2026-11-24, net of "
             f"{FLOOR_BPS} bps floor)",
             f"primary sample (declared early closes excluded): {len(primary)} "
             f"trades over {p_sessions} sessions"
             + (f", mean net {p_mean:+.3f}%" if primary else "")]
    if excluded:
        lines.append("early-close LONG rows excluded from primary: "
                     f"{len(excluded)} (sessions: "
                     + ", ".join(sorted({s for s, _ in excluded})) + "); kept "
                     "in the all-rows sensitivity, never edited")
    if len(excluded) != 0:
        all_mean = sum(v for _, v in rows) / len(rows)
        lines.append(f"sensitivity (all LONG rows including early closes, "
                     f"descriptive, no label): {len(rows)} trades over "
                     f"{sessions} sessions, mean net {all_mean:+.3f}%")
    if len(primary) < KILL_WINDOW:
        lines.append(f"kill switch: not evaluable ({len(primary)} < "
                     f"{KILL_WINDOW} LONG trades in the primary sample)")
    else:
        pf, mean, n = kill_windows(primary)
        fired = pf < PF_CUT or mean < MEAN_CUT
        lines.append(f"kill switch: {n} rolling {KILL_WINDOW}-trade window(s); "
                     f"worst PF {pf:.2f} (cut < {PF_CUT}), worst mean "
                     f"{mean:+.3f}% (cut < {MEAN_CUT:.1f}%) -> "
                     f"{'WITHDRAWN' if fired else 'not triggered'}")
        if fired:
            lines += ["", "VERDICT: WITHDRAWN (kill switch, PREREG_LONG_FORWARD §3)"]
            return "WITHDRAWN", lines
    if len(primary) < GATE_TRADES or p_sessions < GATE_SESSIONS:
        lines.append(f"gate: collecting - {len(primary)}/{GATE_TRADES} LONG "
                     f"trades, {p_sessions}/{GATE_SESSIONS} sessions; no "
                     "interval computed")
        lines += ["", "VERDICT: COLLECTING"]
        return "COLLECTING", lines
    lo, hi, mean = interval(primary)
    if lo > 0:
        verdict = "PASS"
    elif hi < 0:
        verdict = "FAIL"
    else:
        verdict = "COLLECTING"
    lines.append(f"gate: LONG mean net {mean:+.3f}%/trade; session-clustered "
                 f"95% interval [{lo:+.3f}, {hi:+.3f}] (seed {SEED}, "
                 f"{DRAWS} draws)")
    lines += ["", f"VERDICT: {verdict}"]
    return verdict, lines


def selfcheck() -> int:
    ok = True
    good = [(f"2026-12-{i // 2 + 1:02d}", 0.5) for i in range(40)]
    v, _ = evaluate(good)
    print(f"selfcheck steady gain:   {v} (expect PASS)")
    ok &= v == "PASS"
    bad = [(f"2026-12-{i // 2 + 1:02d}", -0.5) for i in range(40)]
    v, _ = evaluate(bad)
    print(f"selfcheck steady loss:   {v} (expect WITHDRAWN)")
    ok &= v == "WITHDRAWN"
    flat = [(f"2026-12-{i // 2 + 1:02d}", 0.2 if i % 2 else -0.2) for i in range(40)]
    v, _ = evaluate(flat)
    print(f"selfcheck flat noise:    {v} (expect COLLECTING)")
    ok &= v == "COLLECTING"
    v, _ = evaluate(good[:13])
    print(f"selfcheck 13 trades:     {v} (expect COLLECTING)")
    ok &= v == "COLLECTING"
    mixed = [(f"2026-12-{i // 2 + 1:02d}", -120.0 if i == 0 else 5.2) for i in range(20)]
    pf, mean, _ = kill_windows(mixed)
    v = "WITHDRAWN" if (pf < PF_CUT or mean < MEAN_CUT) else "COLLECTING"
    print(f"selfcheck mean clause:   {v} (expect WITHDRAWN; PF {pf:.2f}, mean {mean:+.2f})")
    ok &= v == "WITHDRAWN" and pf >= PF_CUT and mean < MEAN_CUT
    # a large LONG loss on a declared early close is excluded from the primary
    # sample: 40 good LONG trades plus one -50% row on 2026-11-27 -> PASS
    with_early = good + [("2026-11-27", -50.0)]
    v, lines = evaluate(with_early)
    print(f"selfcheck early-close exclusion: {v} (expect PASS)")
    ok &= v == "PASS" and any("early-close LONG rows excluded" in ln for ln in lines)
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
        print(f"NOT RUNNABLE - {OUT.relative_to(ROOT)} already exists; the "
              "LONG diagnostic is one-shot (use --overwrite only for a data "
              "correction)")
        return 3
    verdict, lines = evaluate(read_log())
    text = "\n".join(lines) + "\n"
    print(text, end="")
    RUN_LOG.parent.mkdir(exist_ok=True)
    RUN_LOG.write_text(text, encoding="utf-8")
    if verdict == "COLLECTING":
        return 3
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0 if verdict == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

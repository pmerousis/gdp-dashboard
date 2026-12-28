#!/usr/bin/env python3
"""One command to run the record's checks and print a pass/fail table.

The checks are spread over separate scripts; until now there was no single
front door. This file runs them in a fixed order and prints one line per
check: exit code, seconds and the last line of output. It changes no rule,
book, threshold or ledger; checks that write output files write their own
(the same files as when run alone).

Decision rule, written before the first run (2026-12-22):
  Fast suite (default, 18 checks), each run from the repo root with the current Python:
    corporate_action_audit.py --guard   forward tail has no >25% jump
    paper_data_check.py                 daily-cache nine-name fault guard
    paper_5m_check.py                   5-minute feed fault audit
    era_cache_audit.py                  era cache corporate-action audit
    fwd_log_check.py                    ge6 log rebuilt after the forward book
    early_close_check.py                declared early-close rule on forward
    panel_date_check.py                 daily panel is the in-sample snapshot
    progress_check.py                   progress.html matches stored data
    ledger_check.py                     ledger count and source traceability
    forward_repro_check.py              forward book and ge6 log reproduce
    gap_breadth_monitor.py              P3 decay monitor series and P3 cross-check
    doc_check.py                        docs' check counts and refresh lists match code
    paper_engine.py --selfcheck         paper engine selfcheck
    f3_isotonic.py --selfcheck          F3 runner selfcheck (reads no log)
    g2_gate.py --selfcheck              G2/kill-switch runner selfcheck
    long_gate.py --selfcheck            LONG-only diagnostic runner selfcheck
    frozen_manifest.py                  frozen books and ledger match md5 manifest
    forward_freshness.py                forward record vs declared trading calendar
  Heavy suite (--heavy): the fast suite plus the three slow checks
    repro_check.py                      rebuilds the 344-trade book (~8 min)
    era_repro_check.py                  rebuilds the 148-trade era book (~2.5 min)
    gap_inputs_probe_selfcheck.py       quote/era probe selfcheck (~160 s)
  Each check is expected to exit 0; the table marks it PASS or FAIL with its
  exit code. Any nonzero check -> exit 1, with every failing name listed.
  A script missing on disk -> exit 2. All pass -> exit 0.
  Status commands that are not pass/fail (f3_isotonic.py and g2_gate.py on the
  live log, paper_long_history_check.py) are not in the suite: they return 3
  while a gate is not reached, by design.
  Selector (rule written 2026-12-22, before the first run):
    --list prints every check (fast then heavy: suite, label, command) and
    exits 0. --only NAMES takes comma-separated script file names or exact
    labels (case-insensitive) and runs only those checks, in fast-then-heavy
    order; --heavy is ignored with --only. An empty or unknown name prints
    the known names and exits 2. The table, PASS/FAIL rule and exit codes are
    the same as the full suite. This lets one slow check run inside the
    command time limit.

Usage:
    python3 run_checks.py            # fast suite (18 checks)
    python3 run_checks.py --heavy    # fast suite + the 3 slow checks
    python3 run_checks.py --list     # print the 21 checks and exit
    python3 run_checks.py --only repro_check.py
    python3 run_checks.py --only "doc claims,ledger_check.py"
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent

FAST: list[tuple[str, list[str]]] = [
    ("corporate-action guard", ["corporate_action_audit.py", "--guard"]),
    ("daily cache fault", ["paper_data_check.py"]),
    ("5-minute cache fault", ["paper_5m_check.py"]),
    ("era cache audit", ["era_cache_audit.py"]),
    ("forward log rebuilt", ["fwd_log_check.py"]),
    ("early-close rule", ["early_close_check.py"]),
    ("daily panel snapshot", ["panel_date_check.py"]),
    ("progress page", ["progress_check.py"]),
    ("trial ledger", ["ledger_check.py"]),
    ("forward reproduce", ["forward_repro_check.py"]),
    ("P3 gap-breadth monitor", ["gap_breadth_monitor.py"]),
    ("doc claims", ["doc_check.py"]),
    ("paper engine selfcheck", ["paper_engine.py", "--selfcheck"]),
    ("F3 runner selfcheck", ["f3_isotonic.py", "--selfcheck"]),
    ("G2 runner selfcheck", ["g2_gate.py", "--selfcheck"]),
    ("LONG runner selfcheck", ["long_gate.py", "--selfcheck"]),
    ("frozen record manifest", ["frozen_manifest.py"]),
    ("forward freshness", ["forward_freshness.py"]),
]
HEAVY: list[tuple[str, list[str]]] = [
    ("book rebuild (slow)", ["repro_check.py"]),
    ("era book reproduce (slow)", ["era_repro_check.py"]),
    ("inputs probe selfcheck", ["gap_inputs_probe_selfcheck.py"]),
]


def last_line(text: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    return lines[-1][:110] if lines else ""


def select(names: list[str]) -> tuple[list[tuple[str, list[str]]], list[str]]:
    """Pick checks by script file name or exact label, in fast-then-heavy order."""
    pool = FAST + HEAVY
    chosen: list[int] = []
    unknown: list[str] = []
    for raw in names:
        key = raw.strip().lower()
        hits = [i for i, (label, cmd) in enumerate(pool)
                if cmd[0].lower() == key or label.lower() == key]
        if not hits:
            unknown.append(raw.strip())
        for i in hits:
            if i not in chosen:
                chosen.append(i)
    return [pool[i] for i in sorted(chosen)], unknown


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--heavy", action="store_true")
    ap.add_argument("--only", default=None,
                    help="comma-separated script names or labels to run")
    ap.add_argument("--list", action="store_true", help="print the checks and exit")
    a = ap.parse_args(argv)
    if a.list:
        for tag, group in (("fast", FAST), ("heavy", HEAVY)):
            for label, cmd in group:
                print(f"{tag:5} {label:26} {' '.join(cmd)}")
        print(f"\n{len(FAST)} fast checks, {len(HEAVY)} heavy checks")
        return 0
    if a.only is not None:
        names = [x for x in a.only.split(",") if x.strip()]
        if not names:
            print("--only: no check names given")
            return 2
        suite, unknown = select(names)
        if unknown:
            print(f"--only: unknown check(s): {', '.join(unknown)}")
            print("known: " + ", ".join(cmd[0] for _, cmd in FAST + HEAVY))
            return 2
        mode = "selected"
    else:
        suite = FAST + (HEAVY if a.heavy else [])
        mode = "heavy" if a.heavy else "fast"
    missing = [cmd[0] for _, cmd in suite if not (ROOT / cmd[0]).exists()]
    if missing:
        print(f"missing script(s): {', '.join(missing)}")
        return 2
    if mode == "selected":
        print(f"run_checks: {len(suite)} selected check(s)\n")
    else:
        print(f"run_checks: {len(suite)} checks ({mode} suite)\n")
    print(f"{'check':26} {'result':6} {'rc':>3} {'sec':>6}  last line")
    failed = []
    for label, cmd in suite:
        t0 = time.time()
        res = subprocess.run([sys.executable, *cmd], cwd=ROOT,
                             capture_output=True, text=True)
        dt = time.time() - t0
        state = "PASS" if res.returncode == 0 else "FAIL"
        if res.returncode != 0:
            failed.append((label, res.returncode))
        tail = last_line(res.stdout + "\n" + res.stderr)
        print(f"{label:26} {state:6} {res.returncode:3} {dt:6.1f}  {tail}")
    print("")
    if failed:
        print(f"VERDICT: FAIL - {len(failed)} check(s) failed: "
              + ", ".join(f"{l} (rc={rc})" for l, rc in failed))
        return 1
    print(f"VERDICT: PASS - all {len(suite)} checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())

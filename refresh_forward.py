#!/usr/bin/env python3
"""One command to refresh the forward record and the pages, then check them.

Runs the walkthrough's step 1 as one sequence on the unchanged pipeline:
  fetch (optional) -> forward_cache --build -> forward_cache --run
  -> desk_followups -> progress_page -> checks.

Nothing here changes a rule, threshold, book or ledger. Each step is run with
the current interpreter in the repo root; the run stops at the first failed
step and returns its exit code.

Fetch window: always from 2026-11-25, because `forward_pull.py --fetch`
overwrites each symbol file with only the requested window. The end date is
exclusive: by default it is today (UTC) plus one day when the UTC hour is 22 or
later (the US session is closed), otherwise today, so an in-progress session is
never pulled. Pass --end to set it yourself.

Checks at the end (11): corporate_action_audit --guard, paper_data_check,
fwd_log_check, early_close_check, panel_date_check, era_cache_audit,
forward_repro_check, gap_breadth_monitor, progress_check, ledger_check,
forward_freshness. Each
is printed with its exit code; the first nonzero code is the command's exit
code. The same 11 checks, plus paper_5m_check.py, doc_check.py,
frozen_manifest.py and the four selfchecks (18 in all), are available as
`python3 run_checks.py`.

Usage:
    python3 refresh_forward.py                 # fetch, rebuild, check
    python3 refresh_forward.py --no-fetch      # rebuild from cache and check
    python3 refresh_forward.py --end 2026-12-20 --rpm 5

If a fetch is requested, a preflight checks the saved key's shape before any
request: a missing key, or a value containing a URL separator or whitespace
(or longer than 80 characters), stops with exit 3 and fetches nothing. The key
value is never printed. `--no-fetch` does not need a key.

Exit codes: 0 all steps and checks passed; 3 fetch requested but the saved key
is missing or link-shaped (nothing fetched); otherwise the first failing step's code.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
START = "2026-11-25"


def default_end() -> str:
    now = datetime.now(timezone.utc)
    day = now.date() + (timedelta(days=1) if now.hour >= 22 else timedelta(0))
    return day.isoformat()


def key_shape_problem(key: str | None) -> str | None:
    if not key:
        return "POLYGON_API_KEY is not set"
    if "://" in key or "/" in key or len(key) > 80 or any(c.isspace() for c in key):
        return (f"the saved secret does not look like an API key ({len(key)} chars; "
                "contains a URL separator or whitespace, or is too long). "
                "Save the bare key in Settings -> Project settings -> Secrets as "
                "POLYGON_API_KEY")
    return None


def run(label: str, cmd: list[str]) -> int:
    print(f"\n== {label}: {' '.join(cmd)}", flush=True)
    res = subprocess.run(cmd, cwd=ROOT)
    print(f"== {label}: rc={res.returncode}", flush=True)
    return res.returncode


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--end", default=None, help="exclusive end date (YYYY-MM-DD)")
    ap.add_argument("--rpm", default="5")
    a = ap.parse_args(argv)
    py = sys.executable
    steps: list[tuple[str, list[str]]] = []
    if not a.no_fetch:
        key = os.environ.get("POLYGON_API_KEY") or os.environ.get("MASSIVE_API_KEY")
        problem = key_shape_problem(key)
        if problem:
            print(f"\n== preflight: fetch NOT started - {problem}", flush=True)
            return 3
        steps.append(("fetch", [py, "forward_pull.py", "--fetch", "--start", START,
                                "--end", a.end or default_end(), "--rpm", a.rpm]))
    steps += [
        ("cache", [py, "forward_cache.py", "--build"]),
        ("book", [py, "forward_cache.py", "--run"]),
        ("followups", [py, "desk_followups.py"]),
        ("progress", [py, "progress_page.py"]),
    ]
    for label, cmd in steps:
        rc = run(label, cmd)
        if rc != 0:
            return rc
    checks = [
        ("corporate_action_guard", [py, "corporate_action_audit.py", "--guard"]),
        ("paper_data_check", [py, "paper_data_check.py"]),
        ("fwd_log_check", [py, "fwd_log_check.py"]),
        ("early_close_check", [py, "early_close_check.py"]),
        ("panel_date_check", [py, "panel_date_check.py"]),
        ("era_cache_audit", [py, "era_cache_audit.py"]),
        ("forward_repro_check", [py, "forward_repro_check.py"]),
        ("gap_breadth_monitor", [py, "gap_breadth_monitor.py"]),
        ("progress_check", [py, "progress_check.py"]),
        ("ledger_check", [py, "ledger_check.py"]),
        ("forward_freshness", [py, "forward_freshness.py"]),
    ]
    first = 0
    for label, cmd in checks:
        rc = run(label, cmd)
        if rc != 0 and first == 0:
            first = rc
    print("\nrefresh_forward:", "all checks passed" if first == 0 else f"a check failed (rc={first})")
    return first


if __name__ == "__main__":
    sys.exit(main())

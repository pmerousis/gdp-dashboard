#!/usr/bin/env python3
"""Readiness check for the longer-history rerun of paper H1/H2.

Background (docs/PAPER_ENGINE.md section 2.3, 2026-12-20): the paper-engine
tests run on a local daily panel of 533 sessions (2024-11-04 .. 2026-12-18,
22 non-overlapping monthly periods after the 60-session lookback). That is
too short to settle H1/H2; the same tests on at least 120 monthly periods
(60 + 120 x 21 = 2,580 sessions, about 10 years) would carry real power.
This file checks whether such a history exists
locally and records the rule for the rerun before it can be run. It changes
no data, book, rule or ledger.

Pre-registered rule for the rerun (written 2026-12-21, before any longer
history exists):
  - Readiness: RUNNABLE only when the clean daily panel (paper_engine.load_panel
    or a replacement long panel) holds >= 2,580 sessions (60-session lookback
    plus >= 120 non-overlapping 21-session monthly periods) AND the data guards
    pass (paper_data_check.py
    exit 0, corporate_action_audit.py exit 0, and the long cache passes the
    same corporate-action audit). Otherwise NOT RUNNABLE, exit 3.
  - When RUNNABLE, rerun paper_backtests.py H1 and H2 on the long clean panel
    with the same definitions: monthly 21-session formation / 21-session hold,
    equal-weight deciles, 18 bps; 60-session SPY-factor OLS with intercept,
    cross-sectional; paired bootstrap 10,000 draws, seed 20261220. The H1
    rule is unchanged: SUPPORTED only if the paired residual minus
    conventional CI is above zero AND residual net mean > 0 at 18 bps. The H2
    rule is unchanged: SUPPORTED only if residual mean |net beta| <
    conventional mean |net beta| AND |conventional mean net beta| > 0.10.
    Also report the paper_robustness.py A/B alternatives. No new rule, cell
    or threshold is added by the rerun.
  - Any longer history must be a new cache directory (for example data/cache_long)
    with the same 1d_{SYM}.json format, split-adjusted, never an edit of
    data/cache, any book, forward log or ledger. Survivorship bias (current
    index snapshot) and the market-only factor remain stated limits.

Outputs: data/paper_long_history_check.txt; copy in
logs/paper_long_history_check_1221.log.
Exit codes: 0 RUNNABLE, 3 NOT RUNNABLE, 2 missing input.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = DATA / "paper_long_history_check.txt"
LOG = ROOT / "logs" / "paper_long_history_check_1221.log"
LOOKBACK = 60
NEED_PERIODS = 120
NEED_SESSIONS = LOOKBACK + NEED_PERIODS * 21   # 2,580 sessions


def daily_sessions(folder: Path) -> int:
    """Number of distinct daily dates in a directory's 1d_*.json files."""
    files = sorted(folder.glob("1d_*.json"))
    if not files:
        return 0
    dates = set()
    for f in files:
        try:
            j = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        for t in j.get("t", []):
            dates.add(int(int(t) // 86400))
    return len(dates)


def main() -> int:
    for p in (DATA / "cache", DATA / "cache_fwd", ROOT / "paper_engine.py"):
        if not p.exists():
            print(f"missing input: {p}")
            return 2
    import paper_engine as pe

    panel = pe.load_panel()
    sessions = len(panel.dates)
    periods = max(0, (sessions - LOOKBACK) // 21)
    lines = [
        "Longer-history readiness for the paper H1/H2 rerun (2026-12-21)",
        f"clean panel: {sessions} sessions ({panel.dates[0].date()} .. "
        f"{panel.dates[-1].date()}), {periods} non-overlapping monthly periods",
        f"required: >= {NEED_PERIODS} monthly periods ({NEED_SESSIONS} sessions)",
    ]
    for name in ("cache", "cache_ext", "cache_fwd", "cache_oos"):
        d = DATA / name
        if d.exists():
            lines.append(f"  data/{name}: {daily_sessions(d)} distinct daily dates in 1d_*.json")
    guards = {}
    for script in ("paper_data_check.py", "corporate_action_audit.py"):
        res = subprocess.run([sys.executable, script], cwd=ROOT,
                             capture_output=True, text=True)
        guards[script] = res.returncode
        lines.append(f"  guard {script}: exit {res.returncode}")
    ok = sessions >= NEED_SESSIONS and all(v == 0 for v in guards.values())
    lines.append("")
    if ok:
        lines.append("VERDICT: RUNNABLE - a clean daily panel of >= 120 monthly periods "
                     "is present and the guards pass. Rerun paper_backtests.py H1/H2 "
                     f"and paper_robustness.py with the pre-registered rule (seed {20261220}).")
        rc = 0
    else:
        lines.append(f"VERDICT: NOT RUNNABLE - the clean panel holds {sessions} sessions "
                     f"({periods} monthly periods) against {NEED_SESSIONS} required "
                     f"({NEED_PERIODS} periods). Local caches start 2024-11-04 "
                     "(pm_hist starts 2026-05 and holds intraday bars, not daily history). "
                     "A longer split-adjusted daily feed is needed; see "
                     "docs/LONGER_HISTORY_PLAN.md. No score was computed.")
        rc = 3
    text = "\n".join(lines) + "\n"
    print(text, end="")
    OUT.write_text(text, encoding="utf-8")
    LOG.write_text(text, encoding="utf-8")
    return rc


if __name__ == "__main__":
    sys.exit(main())

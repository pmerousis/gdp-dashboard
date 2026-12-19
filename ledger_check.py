#!/usr/bin/env python3
"""Check the trial ledger against the prose that quotes it, and trace its sources.

This is a check, not a study: it changes nothing. It reads
`data/fade_trial_ledger.csv` and the markdown files that cite its total, and
prints what it finds. No rule, threshold, book or ledger row is touched.

Decision rule, written before the first run (2026-12-19):

  count (P4 of docs/TRIAL_LEDGER_POLICY.md)
    N is the sum of the `variants` column of data/fade_trial_ledger.csv.
    Every number that the prose attaches to the word "trial" (for example
    "433 trials") or to "N =" is collected from README.md, reports/README.md
    and docs/*.md. A number
      == N                 -> OK      (the ledger total)
      == N + 1             -> NOTE    (the open P5 question: one extra trial
                                       would give this count; not an error)
      <  N                 -> OTHER   (a smaller count, e.g. an earlier
                                       book-only ledger state; printed, no verdict)
      >  N + 1             -> MISMATCH (prose claims more trials than the ledger)
    ("1 (no multiplicity)" and similar table cells not attached to "trial" or
    "N =" are not collected.)
    Any MISMATCH -> exit 1; none -> exit 0.

  traceability (P1)
    For each ledger row, the `source` field is scanned for repo paths
    (data/..., docs/..., logs/..., *.py, *.csv, *.txt, *.md).
      a study file or a pre-registration doc named   -> OK
      only a logs/*.log file named                   -> LOG-ONLY (P1 asks the
                                                        source to name the study
                                                        file or pre-registration,
                                                        not a log)
      no such path in the source, or a named path does not exist on disk
                                                     -> MISSING -> exit 1
    LOG-ONLY rows are printed as warnings and do not fail the check: changing a
    ledger row is an owner decision, not a check's job.

Exit codes:
    0  no mismatch and every ledger source path exists
    1  a cited count exceeds N+1, or a ledger source path is missing
    2  the ledger or a prose file is missing

Usage:
    python3 ledger_check.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LEDGER = ROOT / "data" / "fade_trial_ledger.csv"
PROSE = [
    ROOT / "README.md",
    ROOT / "reports" / "README.md",
    *sorted((ROOT / "docs").glob("*.md")),
]

PATH_RE = re.compile(r"(?<![\w/.-])((?:data|docs|logs)/[\w./_-]+|[\w.-]+\.(?:py|csv|txt|md))")
TRIAL_RE = re.compile(r"(\d[\d,]*)\s+trials?\b", re.IGNORECASE)
NEQ_RE = re.compile(r"\bN\s*=\s*(\d[\d,]*)")


def read_ledger() -> list[dict]:
    import csv

    with LEDGER.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def check_sources(rows: list[dict]) -> list[str]:
    problems: list[str] = []
    print("source traceability (P1)")
    for r in rows:
        src = r["source"]
        paths = [m.group(1).rstrip(".,;") for m in PATH_RE.finditer(src)]
        resolved = []
        missing = []
        for p in paths:
            hit = next((c for c in (ROOT / p, ROOT / "data" / p, ROOT / "logs" / p,
                                    ROOT / "docs" / p) if c.exists()), None)
            if hit is None:
                missing.append(p)
            else:
                resolved.append(str(hit.relative_to(ROOT)))
        existing = resolved
        study = [p for p in existing if not p.startswith("logs/")]
        if missing:
            state = "MISSING"
            problems.append(f"{r['family']}: source path not found: {', '.join(missing)}")
        elif study or any(p.startswith("docs/") for p in existing):
            state = "OK"
        elif existing:
            state = "LOG-ONLY"
        else:
            state = "NO FILE"
            problems.append(f"{r['family']}: source names no file: {src}")
        print(f"  {state:8} {r['variants']:>4}  {r['family']:38} {src}")
    return problems


def check_prose(n: int) -> tuple[list[str], list[str]]:
    cited: list[tuple[str, int, int, str]] = []
    for path in PROSE:
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for rx in (TRIAL_RE, NEQ_RE):
                for m in rx.finditer(line):
                    val = int(m.group(1).replace(",", ""))
                    cited.append((str(path.relative_to(ROOT)), lineno, val, line.strip()))
    mismatches = [c for c in cited if c[2] > n + 1]
    print(f"\ncount check (P4): ledger total N = {n} over {len(cited)} citations")
    for name, lineno, val, text in cited:
        if val == n:
            state = "OK"
        elif val == n + 1:
            state = "NOTE"
        elif val < n:
            state = "OTHER"
        else:
            state = "MISMATCH"
        if state != "OK":
            print(f"  {state:8} {name}:{lineno}  {val}  | {text[:110]}")
    print(f"  citations equal to N: {sum(1 for c in cited if c[2] == n)}; "
          f"N+1: {sum(1 for c in cited if c[2] == n + 1)}; "
          f"smaller: {sum(1 for c in cited if c[2] < n)}; "
          f"mismatch: {len(mismatches)}")
    return [], [f"{c[0]}:{c[1]} cites {c[2]} trials" for c in mismatches]


def main() -> int:
    missing = [str(p.relative_to(ROOT)) for p in [LEDGER, *PROSE] if not p.exists()]
    if missing:
        print(f"missing: {', '.join(missing)}")
        return 2
    rows = read_ledger()
    n = sum(int(r["variants"]) for r in rows)
    problems = check_sources(rows)
    _, mismatches = check_prose(n)
    problems.extend(mismatches)
    if problems:
        print(f"\nVERDICT: FAIL - {len(problems)} problem(s)")
        for p in problems:
            print(f"  - {p}")
        return 1
    print("\nVERDICT: PASS - no cited count exceeds N+1 and every ledger source path exists")
    return 0


if __name__ == "__main__":
    sys.exit(main())

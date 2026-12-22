#!/usr/bin/env python3
"""Check that the docs' check counts and refresh-step lists match the code.

The check runner (`run_checks.py`), the daily refresh (`refresh_forward.py`),
the README and the script docstrings all state how many checks exist and which
steps run them. Those numbers have drifted twice (a stale 13-check suite and a
stale refresh list). This file parses the claims and compares them with the
lists the code actually holds. It changes no rule, book, threshold or ledger.

Decision rule, written 2026-12-22 before the first run:
  Read `run_checks.py` (FAST and HEAVY lists) and `refresh_forward.py` (the
  checks list and its docstring); read `README.md`. Require all of:
    1. README "fast check suite (N checks)" has N == len(FAST).
    2. README "`--heavy` adds ..." names exactly the HEAVY scripts, in order.
    3. README "runs R of those N checks at the end (all except ...)" has
       R == len(refresh checks), N == len(FAST), and the named exceptions are
       exactly the FAST scripts that are not refresh checks.
    4. README "then R checks: ..." lists exactly the refresh scripts, in the
       same order as refresh_forward.py.
    5. run_checks.py docstring: "Fast suite (default, N checks)" has N ==
       len(FAST), the usage comment for --heavy gives len(HEAVY), and every
       FAST and HEAVY script is named in its docstring.
    6. refresh_forward.py docstring: "Checks at the end (R): ..." lists its
       checks in code order with R == len(refresh checks); its "The same R
       checks, plus ... (N in all)" sentence has R == len(refresh checks),
       N == len(FAST), and names the FAST extras that are not selfchecks, with
       the rest being the selfchecks (`--selfcheck` commands in FAST).
  All seven hold -> PASS (exit 0). Any mismatch -> FAIL (exit 1), each
  mismatch printed. Missing input file -> exit 2. A claim that cannot be
  parsed is a FAIL.

Parser correction after the first run (2026-12-22), labelled: the first run
returned FAIL (exit 1) and is kept byte for byte in
logs/doc_check_1222_firstrun.log. Cause: the README matcher did not allow the
`python3 ` prefix in "`python3 run_checks.py` runs the fast check suite", and
the `--heavy` sentence matcher stopped at the first ".py" period. The claims
checked and their expected values are unchanged; the corrected run is the
second run.

Outputs: data/doc_check.txt; copy in logs/doc_check_1222.log.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
README = ROOT / "README.md"
RUN_CHECKS = ROOT / "run_checks.py"
REFRESH = ROOT / "refresh_forward.py"
OUT = ROOT / "data" / "doc_check.txt"
LOG = ROOT / "logs" / "doc_check_1222.log"

_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def backticked(segment: str) -> list[str]:
    return [t.strip() for t in re.findall(r"`([^`]+)`", segment)]


def main() -> int:
    for p in (README, RUN_CHECKS, REFRESH):
        if not p.exists():
            print(f"missing input: {p.relative_to(ROOT)}")
            return 2
    import run_checks as rc

    fast = [cmd[0] for _, cmd in rc.FAST]
    heavy = [cmd[0] for _, cmd in rc.HEAVY]
    refresh_src = REFRESH.read_text(encoding="utf-8")
    block = refresh_src.split("checks = [", 1)[1].split("    ]\n", 1)[0]
    refresh = re.findall(r'\[py, "([^"]+)"', block)
    excluded = set(fast) - set(refresh)
    selfchecks = {cmd[0] for _, cmd in rc.FAST if "--selfcheck" in cmd}

    readme = norm(README.read_text(encoding="utf-8"))
    rc_doc = rc.__doc__ or ""
    rf_doc = refresh_src.split('"""')[1]
    rf_doc_n = norm(rf_doc)

    say("Documentation claims check (pre-registered 2026-12-22)")
    say(f"code: run_checks FAST {len(fast)} checks, HEAVY {len(heavy)}; "
        f"refresh_forward checks {len(refresh)}")
    problems: list[str] = []

    # 1. README fast count
    m = re.search(r"`(?:python3 )?run_checks\.py` runs the fast check suite \((\d+) checks", readme)
    if not m:
        problems.append("README: fast check suite count not found")
    elif int(m.group(1)) != len(fast):
        problems.append(f"README fast suite says {m.group(1)}, code has {len(fast)}")

    # 2. README heavy additions
    m = re.search(r"`--heavy` adds ((?:`[^`]+`(?:, | and )?)+)\.", readme)
    if not m:
        problems.append("README: --heavy additions not found")
    else:
        names = re.findall(r"`([a-z0-9_]+\.py)`", m.group(1))
        if names != heavy:
            problems.append(f"README --heavy adds {names}, code HEAVY is {heavy}")

    # 3. README refresh count and exceptions
    m = re.search(r"`refresh_forward\.py` runs (\d+) of those (\d+) checks at the end "
                  r"\(all except (.*?)\)\.", readme)
    if not m:
        problems.append("README: refresh check count / exceptions sentence not found")
    else:
        if int(m.group(1)) != len(refresh):
            problems.append(f"README refresh says {m.group(1)} checks, code has {len(refresh)}")
        if int(m.group(2)) != len(fast):
            problems.append(f"README refresh says of {m.group(2)} fast checks, code has {len(fast)}")
        exc = set(re.findall(r"`([a-z0-9_]+\.py)`", m.group(3)))
        if exc != excluded:
            problems.append(f"README refresh exceptions {sorted(exc)}, code extra "
                            f"checks are {sorted(excluded)}")

    # 4. README refresh list
    m = re.search(r"then (\d+) checks: (.*?)\. On \d{4}-\d{2}-\d{2}", readme)
    if not m:
        problems.append("README: 'then N checks' refresh list not found")
    else:
        listed = [t.split()[0] for t in backticked(m.group(2))]
        if int(m.group(1)) != len(refresh):
            problems.append(f"README 'then {m.group(1)} checks' != code {len(refresh)}")
        if listed != refresh:
            problems.append(f"README refresh list {listed} != code {refresh}")

    # 5. run_checks.py docstring
    m = re.search(r"Fast suite \(default, (\d+) checks\)", rc_doc)
    if not m:
        problems.append("run_checks docstring: 'Fast suite (default, N checks)' not found")
    elif int(m.group(1)) != len(fast):
        problems.append(f"run_checks docstring says {m.group(1)} fast checks, code has {len(fast)}")
    m = re.search(r"# fast suite \+ the (\d+) slow checks", rc_doc)
    if not m:
        problems.append("run_checks docstring: --heavy usage comment not found")
    elif int(m.group(1)) != len(heavy):
        problems.append(f"run_checks docstring says {m.group(1)} slow checks, code has {len(heavy)}")
    for s in fast + heavy:
        if s not in rc_doc:
            problems.append(f"run_checks docstring does not name {s}")

    # 6. refresh_forward.py docstring
    m = re.search(r"Checks at the end \((\d+)\): (.*?)\. Each", rf_doc_n)
    if not m:
        problems.append("refresh_forward docstring: 'Checks at the end (N)' list not found")
    else:
        stems = [re.sub(r" --guard$", "", t.strip()) for t in m.group(2).split(",")]
        want = [Path(s).stem for s in refresh]
        if int(m.group(1)) != len(refresh):
            problems.append(f"refresh_forward docstring says {m.group(1)} checks, code has {len(refresh)}")
        if stems != want:
            problems.append(f"refresh_forward docstring list {stems} != code {want}")
    m = re.search(r"The same (\d+) checks, plus (.*?) \((\d+) in all\)", rf_doc_n)
    if not m:
        problems.append("refresh_forward docstring: 'The same N checks, plus ... (M in all)' not found")
    else:
        named = set(re.findall(r"`?([a-z0-9_]+\.py)`?", m.group(2)))
        words = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}
        want_word = words.get(len(selfchecks), str(len(selfchecks)))
        if int(m.group(1)) != len(refresh):
            problems.append(f"refresh_forward docstring 'same {m.group(1)} checks' != code {len(refresh)}")
        if int(m.group(3)) != len(fast):
            problems.append(f"refresh_forward docstring '({m.group(3)} in all)' != code {len(fast)}")
        if named != excluded - selfchecks:
            problems.append(f"refresh_forward docstring names extras {sorted(named)}; "
                            f"code non-selfcheck extras are {sorted(excluded - selfchecks)}")
        if f"the {want_word} selfchecks" not in m.group(2):
            problems.append(f"refresh_forward docstring should say 'the {want_word} selfchecks'")

    say(f"claims checked: README fast count, --heavy additions, refresh count/exceptions, "
        f"refresh list, run_checks docstring, refresh_forward docstring")
    if problems:
        say("")
        for p in problems:
            say(f"  MISMATCH  {p}")
        say(f"\nVERDICT: FAIL - {len(problems)} documentation claim(s) do not match the code")
        rc_out = 1
    else:
        say(f"\nVERDICT: PASS - the README, run_checks.py and refresh_forward.py state the "
            f"same counts and lists as the code: {len(fast)} fast checks, {len(heavy)} heavy "
            f"checks, {len(refresh)} refresh checks, {len(excluded)} fast checks not in refresh. "
            "No rule, book or ledger changed.")
        rc_out = 0
    text = "\n".join(_lines) + "\n"
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(text, encoding="utf-8")
    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text(text, encoding="utf-8")
    return rc_out


if __name__ == "__main__":
    sys.exit(main())

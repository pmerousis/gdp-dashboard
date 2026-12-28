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

Extended 2026-12-27 (labelled; the rule above is unchanged): claims 7-12
check the README's own numeric claims against the stored files:
    7. Book line: `data/fade_book_ext.csv` — trades, sessions, date range and
       md5 equal the file on disk (counted and hashed here).
    8. State table fade row: trades, sessions, net at 18 bps (mean pnl - 0.18,
       three decimals with sign) and total dollars on $10k/trade equal the
       book's own columns.
    9. Known-artifact names: "For nine names (...)" equals the nine names in
       paper_data_check.EXPECTED_SEGMENTS (count word and sorted list).
   10. Known-artifact names: "six more names (...)" equals
       paper_data_check.EXPECTED_SINGLE_DAY.
   11. 5-minute fault row counts: the fade book touches 4 rows (2 boundary,
       2 interior) equal paper_5m_check.EXPECTED_BOUNDARY and
       EXPECTED_INTERIOR, with the named pairs and dates quoted.
   12. Era audit summary: data/era_cache_audit.txt (mismatch name count, step
       names and factor, exposed rows with gap/pnl, clean-era and pooled
       sensitivity n, sessions and mean) agrees with the README paragraph.
      Each mismatch or unparsed claim is a FAIL; no check above is weakened.
  Extension first run (2026-12-27): claim 12 compared the era mismatch count
  as a word ("twelve") while the README writes "12 names"; that FAIL is kept in
  logs/doc_check_1227_firstrun.log. It was a parser word-form fault, not a doc
  error: word() now uses digits above nine.

Extended 2026-12-28 (labelled; the rule above is unchanged): claims 13-15
check the README's forward-record claims against the stored files:
   13. Forward data pulled-to date: the three README dates ("forward record
       to DATE", window "2026-11-25 .. DATE", "Forward data to DATE lives")
       equal the last daily SPY session in `data/cache_fwd/1d_SPY.json`.
   14. LONG forward diagnostic line ("holds N LONG trades / S sessions
       (+X% net)") equals the LONG rows of `data/ge6_forward_log.csv`.
       First run (2026-12-28) FAILED: the matcher took the % sign outside the
       captured group ("+0.642" vs "+0.642%"); the output is kept in
       logs/doc_check_1228_firstrun.log. Parser-only fix, labelled below; the
       claim is unchanged.
   15. Forward rebuild line ("It reproduces: N trades, md5 `...`, L log rows")
       equals `data/fade_book_fwd.csv` (trades and md5) and the `data/ge6_forward_log.csv`
       row count.
      Each mismatch or unparsed claim is a FAIL; no check above is weakened.


Parser correction after the first run (2026-12-28), labelled: claim 14's first
run returned FAIL (exit 1) and is kept byte for byte in
logs/doc_check_1228_firstrun.log. Cause: the regex captured "+0.642" with the
% sign outside the group. The claim and its expected value are unchanged; the
corrected run is the second run.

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

import csv
import hashlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
README = ROOT / "README.md"
RUN_CHECKS = ROOT / "run_checks.py"
REFRESH = ROOT / "refresh_forward.py"
BOOK = ROOT / "data" / "fade_book_ext.csv"
ERA_AUDIT = ROOT / "data" / "era_cache_audit.txt"
FWD_BOOK = ROOT / "data" / "fade_book_fwd.csv"
GE6_LOG = ROOT / "data" / "ge6_forward_log.csv"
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


def flat(text: str) -> str:
    """Normalised text with the typographic minus read as an ASCII minus."""
    return norm(text).replace("\u2212", "-")


def word(n: int) -> str:
    words = {0: "zero", 1: "one", 2: "two", 3: "three", 4: "four", 5: "five",
             6: "six", 7: "seven", 8: "eight", 9: "nine"}
    return words.get(n, str(n))


def numeric_claims(flat_readme: str, problems: list[str]) -> list[str]:
    """Claims 7-12: README numeric claims against the stored files (2026-12-27)."""
    from paper_5m_check import EXPECTED_BOUNDARY, EXPECTED_INTERIOR
    from paper_data_check import EXPECTED_SEGMENTS, EXPECTED_SINGLE_DAY

    done: list[str] = []
    with BOOK.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    n, sess = len(rows), len({r["session"] for r in rows})
    first, last = min(r["session"] for r in rows), max(r["session"] for r in rows)
    digest = hashlib.md5(BOOK.read_bytes()).hexdigest()

    # 7. book line
    m = re.search(r"`data/fade_book_ext\.csv` — (\d+) trades, (\d+) sessions, "
                  r"(\d{4}-\d{2}-\d{2}) \.\. (\d{4}-\d{2}-\d{2}), md5 `([0-9a-f]{32})`",
                  flat_readme)
    if not m:
        problems.append("README: fade book line not found")
    else:
        got = list(m.groups())
        want = [str(n), str(sess), first, last, digest]
        if got != want:
            problems.append(f"README book line {got} != disk {want}")
        else:
            done.append("book line (trades/sessions/dates/md5)")

    # 8. state table fade row
    mean = sum(float(r["pnl"]) for r in rows) / n
    net_s = f"{mean - 0.18:+.3f}%"
    total = (mean - 0.18) / 100.0 * 10_000.0 * n
    tot_s = f"{'+' if total >= 0 else '-'}${abs(total):,.0f}"
    m = re.search(r"\| \*\*fade\*\* — gap-opposed 09:35 entry, close exit \| "
                  r"(\d+) \| (\d+) \| \*\*([^*]+)\*\* \| \*\*([^*]+)\*\* \|",
                  flat_readme)
    if not m:
        problems.append("README: fade state-table row not found")
    else:
        got = list(m.groups())
        want = [str(n), str(sess), net_s, tot_s]
        if got != want:
            problems.append(f"README fade state row {got} != disk {want}")
        else:
            done.append("fade state row (trades/sessions/net/total)")

    # 9-10. known-artifact name lists
    for label, names in (("nine-name fault", sorted(EXPECTED_SEGMENTS)),
                         ("single-day names", sorted(EXPECTED_SINGLE_DAY))):
        kind = "For" if label == "nine-name fault" else "more"
        head = (f"For {word(len(names))} names ({', '.join(names)})" if kind == "For"
                else f"{word(len(names))} more names ({', '.join(names)})")
        if head not in flat_readme:
            problems.append(f"README: {label} list is not '{head}'")
        else:
            done.append(f"{label} list")

    # 11. 5-minute fault row counts and names
    bnd, intr = sorted(EXPECTED_BOUNDARY), sorted(EXPECTED_INTERIOR)
    needles = [f"touches {len(bnd) + len(intr)} rows on these names:",
               f"{len(bnd)} boundary rows",
               f"{len(intr)} interior {intr[0][0]} rows"]
    needles += [f"{sym} {date}" for sym, date in bnd]
    needles.append("(" + ", ".join(d for _, d in intr) + ")")
    missing_needles = [x for x in needles if x not in flat_readme]
    if missing_needles:
        problems.append(f"README: 5-minute fault row claims missing {missing_needles}")
    else:
        done.append("5-minute fault row counts")

    # 12. era audit summary against data/era_cache_audit.txt
    audit = ERA_AUDIT.read_text(encoding="utf-8")
    m = re.search(r"mismatch names: (\d+):", audit)
    if not m:
        problems.append("era_cache_audit: mismatch name count not found")
    else:
        need = f"merge boundary at 2026-01-20 for {word(int(m.group(1)))} names"
        if need not in flat_readme:
            problems.append(f"README: era mismatch claim is not '{need}'")
        else:
            done.append("era mismatch name count")
    m = re.search(r"in-era steps: (\d+): (.*)", audit)
    if not m:
        problems.append("era_cache_audit: step line not found")
    else:
        cnt, items = int(m.group(1)), [x.strip() for x in m.group(2).split(",")]
        need = f"{word(cnt)} corporate actions inside the era window"
        if need not in flat_readme:
            problems.append(f"README: era action count is not '{need}'")
        for item in items:
            if item not in flat_readme:
                problems.append(f"README: era step '{item}' not quoted")
        for ln in audit.splitlines():
            sm = re.match(r"\s+(\w+)\s+(\d{4}-\d{2}-\d{2})\s+ratio ([0-9.]+) -> "
                          r"[0-9.]+\s+raw factor [0-9.]+\s+([a-z/]+)-consistent", ln)
            if sm and sm.group(4).startswith("distribution"):
                fac = float(sm.group(3))
                if f"(factor {fac:.3f})" not in flat_readme:
                    problems.append(f"README: era step {sm.group(1)} factor "
                                    f"'{fac:.3f}' not quoted")
        if not any("era step" in p for p in problems):
            done.append("era step names/count/factor")
    exposed = re.findall(r"EXPOSED (\d{4}-\d{2}-\d{2}) (\w+)\s+(?:LONG|SHORT)\s+gap\s+"
                         r"([+-]?[0-9.]+)%\s+gross pnl\s+([+-][0-9.]+)%", audit)
    need = f"holds {word(len(exposed))} exposed rows"
    if need not in flat_readme:
        problems.append(f"README: era exposed count is not '{need}'")
    for date, sym, gap, pnl in exposed:
        needle = f"{sym} {date} gap {gap}%, pnl {pnl}%"
        if needle not in flat_readme:
            problems.append(f"README: exposed row '{needle}' not quoted")
    if not any("exposed" in p for p in problems):
        done.append("era exposed rows")
    m = re.search(r"era, without exposed\s+n=(\d+) sessions=\s*(\d+) gross mean "
                  r"([+-][0-9.]+)%", audit)
    if not m:
        problems.append("era_cache_audit: clean era summary not found")
    else:
        need = f"{m.group(1)} trades / {m.group(2)} sessions at {m.group(3)}% gross"
        if need not in flat_readme:
            problems.append(f"README: clean era summary is not '{need}'")
        else:
            done.append("clean era summary")
    m = re.search(r"book\+era, without exposed\s+n=(\d+) sessions=\s*\d+ gross mean "
                  r"([+-][0-9.]+)%", audit)
    if not m:
        problems.append("era_cache_audit: pooled summary not found")
    else:
        need = f"{m.group(1)} trades at {m.group(2)}%"
        if need not in flat_readme:
            problems.append(f"README: pooled book+era summary is not '{need}'")
        else:
            done.append("pooled book+era summary")
    return done


def forward_claims(flat_readme: str, problems: list[str]) -> list[str]:
    """Claims 13-15: README forward-record claims against the stored files (2026-12-28)."""
    import forward_freshness as ff

    done: list[str] = []
    pulled = ff.record_last_session().isoformat()

    # 13. pulled-to date in the three README forward sentences
    date_patterns = (
        r"forward record to (\d{4}-\d{2}-\d{2})",
        r"window 2026-11-25 \.\. (\d{4}-\d{2}-\d{2})",
        r"Forward data to (\d{4}-\d{2}-\d{2}) lives",
    )
    for pat in date_patterns:
        m = re.search(pat, flat_readme)
        if not m:
            problems.append(f"README: forward date claim /{pat}/ not found")
        elif m.group(1) != pulled:
            problems.append(f"README: forward date /{pat}/ says {m.group(1)}, "
                            f"record pulled to {pulled}")
    if not any("forward date" in p for p in problems):
        done.append("forward pulled-to date")

    with FWD_BOOK.open(newline="", encoding="utf-8") as fh:
        fb = list(csv.DictReader(fh))
    with GE6_LOG.open(newline="", encoding="utf-8") as fh:
        ge6 = list(csv.DictReader(fh))

    # 14. LONG forward diagnostic line
    long_rows = [r for r in ge6 if r["side"] == "LONG"]
    mean = sum(float(r["net"]) for r in long_rows) / len(long_rows)
    m = re.search(r"on \d{4}-\d{2}-\d{2} it holds (\d+) LONG trades / "
                  r"(\d+) sessions \(([+-][0-9.]+% net)\)", flat_readme)
    if not m:
        problems.append("README: LONG diagnostic claim not found")
    else:
        got = list(m.groups())
        want = [str(len(long_rows)), str(len({r["session"] for r in long_rows})),
                f"{mean:+.3f}% net"]
        if got != want:
            problems.append(f"README LONG claim {got} != log {want}")
        else:
            done.append("LONG trades/sessions/net")

    # 15. forward rebuild line (trades / md5 / log rows)
    digest = hashlib.md5(FWD_BOOK.read_bytes()).hexdigest()
    m = re.search(r"It reproduces: (\d+) trades, md5 `([0-9a-f]{32})`, "
                  r"(\d+) log rows, exit 0\.", flat_readme)
    if not m:
        problems.append("README: forward rebuild line not found")
    else:
        got = list(m.groups())
        want = [str(len(fb)), digest, str(len(ge6))]
        if got != want:
            problems.append(f"README forward rebuild line {got} != disk {want}")
        else:
            done.append("forward rebuild (trades/md5/log rows)")
    return done


def main() -> int:
    for p in (README, RUN_CHECKS, REFRESH, BOOK, ERA_AUDIT, FWD_BOOK, GE6_LOG):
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

    done = numeric_claims(flat(readme), problems)
    done += forward_claims(flat(readme), problems)
    say(f"claims checked: README fast count, --heavy additions, refresh count/exceptions, "
        f"refresh list, run_checks docstring, refresh_forward docstring; "
        f"numeric claims ok: {', '.join(done) if done else 'none'}")
    if problems:
        say("")
        for p in problems:
            say(f"  MISMATCH  {p}")
        say(f"\nVERDICT: FAIL - {len(problems)} documentation claim(s) do not match the code")
        rc_out = 1
    else:
        say(f"\nVERDICT: PASS - the README, run_checks.py and refresh_forward.py state the "
            f"same counts and lists as the code: {len(fast)} fast checks, {len(heavy)} heavy "
            f"checks, {len(refresh)} refresh checks, {len(excluded)} fast checks not in refresh; "
            f"and the README numeric claims match the stored files. "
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

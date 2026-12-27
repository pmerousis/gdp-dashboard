#!/usr/bin/env python3
"""Check the declared early-close rule on the forward book and >=6% log.

Rule checked (docs/PREREG_GE6.md section 7, unchanged): on a declared exchange
early close, no new entries are taken and the session is marked on the panels.
Declared early closes: 2026-11-27 (1 pm, day after Thanksgiving) and 2026-12-24
(1 pm, Christmas Eve). The forward window starts 2026-11-25, so 2026-11-27 is
the one declared early close already inside the forward data; 2026-12-24 is
the first declared early close after section 7 was written (2026-12-02).

Decision rule, written before the first run (2026-12-21):
  - A declared early-close date on or after 2026-12-24 with any row in
    data/fade_book_fwd.csv or data/ge6_forward_log.csv -> FLAGGED, exit 1.
    The forward pipeline must not take entries on that session; this check
    does not edit the book or log.
  - No such rows -> CLEAR, exit 0. Rows on 2026-11-27 are reported as the
    disclosed state and are never edited here.
  - Sensitivity (reported, no verdict): forward-book and >=6% log summaries,
    gate G2 counts and the kill-switch reading with and without the disclosed
    2026-11-27 rows. No rule, book, threshold or ledger is changed.
  - Missing input -> exit 2.

Owner decision 1 (2026-12-26): no trades after 1 pm on declared early closes.
`forward_cache.py --run` (and `forward_repro_check.py`) drops forward rows on a
declared early close from 2026-12-24 onward, so this check should return CLEAR;
if it still flags a row, stop and report. No rule in this check is changed.

Outputs: data/early_close_check.txt; copy in logs/early_close_check_1221.log.

Usage:
    python3 early_close_check.py
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
BOOK = DATA / "fade_book_fwd.csv"
GE6 = DATA / "ge6_forward_log.csv"
OUT = DATA / "early_close_check.txt"
LOG = ROOT / "logs" / "early_close_check_1221.log"

EARLY_CLOSES = {
    "2026-11-27": "1 pm close, day after Thanksgiving",
    "2026-12-24": "1 pm close, Christmas Eve",
}
DISCLOSED = "2026-11-27"
ENFORCED_FROM = "2026-12-24"
FLOOR = 2.86 / 100.0
GATE_TRADES, GATE_SESSIONS = 40, 20


def read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def summarise(vals: list[float], sessions: list[str]) -> dict:
    n = len(vals)
    return {
        "n": n, "sessions": len(set(sessions)),
        "mean": sum(vals) / n if n else float("nan"),
        "win": 100.0 * sum(1 for v in vals if v > 0) / n if n else float("nan"),
        "sum": sum(vals),
    }


def kill_switch(nets: list[float]) -> str:
    if len(nets) < 20:
        return f"not evaluable ({len(nets)} trades < 20)"
    worst_pf = float("inf")
    worst_mean = float("inf")
    fired = False
    for i in range(20, len(nets) + 1):
        w = nets[i - 20:i]
        mean_w = sum(w) / 20.0
        losses = -sum(x for x in w if x < 0)
        gains = sum(x for x in w if x > 0)
        pf = gains / losses if losses > 0 else float("inf")
        worst_pf = min(worst_pf, pf)
        worst_mean = min(worst_mean, mean_w)
        if pf < 0.8 or mean_w < -1.0:
            fired = True
    return (f"{'TRIGGERED' if fired else 'not triggered'}; worst window PF "
            f"{worst_pf:.2f}, worst mean {worst_mean:+.2f}%")


def main() -> int:
    for p in (BOOK, GE6):
        if not p.exists():
            print(f"missing: {p.relative_to(ROOT)}")
            return 2
    book = read(BOOK)
    ge6 = read(GE6)
    lines: list[str] = []

    def say(s: str = "") -> None:
        print(s)
        lines.append(s)

    say("Early-close check on the forward book and >=6% log (PREREG_GE6 section 7)")
    say(f"declared early closes: {', '.join(f'{k} ({v})' for k, v in EARLY_CLOSES.items())}")
    last_book = max(r["session"] for r in book) if book else "-"
    say(f"forward book: {len(book)} trades, last session {last_book}; "
        f">=6% log: {len(ge6)} trades, last session {max(r['session'] for r in ge6)}")

    flagged: list[str] = []
    for date, why in sorted(EARLY_CLOSES.items()):
        brows = [r for r in book if r["session"] == date]
        grows = [r for r in ge6 if r["session"] == date]
        tag = "DISCLOSED" if date <= DISCLOSED else ("FLAGGED" if (brows or grows) else "clear")
        say(f"\n{date} ({why}): {tag}")
        say(f"  forward book rows: {len(brows)}"
            + (f" (gross sum {sum(float(r['pnl']) for r in brows):+.3f}%)" if brows else "")
            + f"; >=6% log rows: {len(grows)}"
            + (f" (net sum {sum(float(r['net']) for r in grows):+.3f}%)" if grows else ""))
        for r in grows:
            say(f"    {date} {r['symbol']} {r['side']} gap {float(r['gap_pct']):+.3f}% "
                f"gross {float(r['gross']):+.3f}% net {float(r['net']):+.3f}%")
        if date > last_book:
            say("  not yet in the forward data")
        if date >= ENFORCED_FROM and (brows or grows):
            flagged.append(date)

    # sensitivity without the disclosed 2026-11-27 rows
    b_keep = [r for r in book if r["session"] != DISCLOSED]
    g_keep = [r for r in ge6 if r["session"] != DISCLOSED]
    sb = summarise([float(r["pnl"]) for r in book], [r["session"] for r in book])
    sbk = summarise([float(r["pnl"]) for r in b_keep], [r["session"] for r in b_keep])
    sg = summarise([float(r["net"]) for r in ge6], [r["session"] for r in ge6])
    sgk = summarise([float(r["net"]) for r in g_keep], [r["session"] for r in g_keep])
    gg = summarise([float(r["gross"]) for r in ge6], [r["session"] for r in ge6])
    ggk = summarise([float(r["gross"]) for r in g_keep], [r["session"] for r in g_keep])

    say("\nSensitivity (descriptive, no verdict): forward numbers with all rows vs "
        f"excluding the disclosed {DISCLOSED} rows")
    say(f"  forward book: all {sb['n']} trades / {sb['sessions']} sessions, mean gross "
        f"{sb['mean']:+.3f}%, win {sb['win']:.1f}%  |  without {DISCLOSED}: {sbk['n']} / "
        f"{sbk['sessions']}, mean gross {sbk['mean']:+.3f}%, win {sbk['win']:.1f}%")
    say(f"  >=6% log gross mean: all {gg['mean']:+.3f}%  |  without {DISCLOSED}: "
        f"{ggk['mean']:+.3f}%")
    say(f"  >=6% log net at floor: all {sg['n']} trades / {sg['sessions']} sessions, mean "
        f"{sg['mean']:+.3f}%  |  without {DISCLOSED}: {sgk['n']} / {sgk['sessions']}, "
        f"mean {sgk['mean']:+.3f}%")
    say(f"  G2 progress (needs {GATE_TRADES} trades / {GATE_SESSIONS} sessions): all "
        f"{gg['n']}/{gg['sessions']}  |  without {DISCLOSED}: {ggk['n']}/{ggk['sessions']}")
    say(f"  kill switch on >=6% log net: all {kill_switch([float(r['net']) for r in ge6])}"
        f"  |  without {DISCLOSED}: {kill_switch([float(r['net']) for r in g_keep])}")
    say("\nThe disclosed 2026-11-27 rows are not edited here. Owner decision 1 "
        "(2026-12-26): no trades after 1 pm on declared early closes; forward rows "
        "on a declared early close from 2026-12-24 onward are dropped by "
        "forward_cache.py --run.")

    say("")
    if flagged:
        say(f"VERDICT: FLAGGED - declared early-close session(s) with forward rows: "
            f"{', '.join(flagged)}. PREREG_GE6 section 7 says no new entries on a declared "
            "early close; do not promote or log these rows until the owner decides the filter.")
        rc = 1
    else:
        say("VERDICT: CLEAR - no forward rows on a declared early close from "
            f"{ENFORCED_FROM} onward; the {DISCLOSED} rows are disclosed above.")
        rc = 0

    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    LOG.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nwrote {OUT.relative_to(ROOT)} and {LOG.relative_to(ROOT)}")
    return rc


if __name__ == "__main__":
    sys.exit(main())

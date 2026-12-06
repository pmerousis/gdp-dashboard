#!/usr/bin/env python3
"""Concentration -- which trades carry each gap band's aggregate share.

Read-only companion to `fade_airlock.py`: it imports that file's `legs` and
`BANDS`, so the legs and the band edges are the same objects rather than a
second definition that could drift. It changes no threshold and issues no
verdict; the pre-registered rules stay in that file.

A cell's aggregate share is a ratio of two sums, and the first can be raised
from either side: a few large reversals add to `sum(airlock)`, and trades whose
reversal went negative subtract from `sum(airlock + rest)`. So both are
printed -- which trades supply the numerator, and what the denominator loses --
because a share above 100% needs the second to happen as well.

    PYTHONPATH=. python3 fade_concentration.py [--out data/fade_concentration.txt]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from fade_airlock import BANDS, legs
from fade_common import DATA, read_book

QS = (10, 25, 50, 75, 90)
TOPS = (1, 3, 5, 10)
MIN_N = 15      # fade_airlock's floor for a cell: below it a band is not reported


def ratio(frame: pd.DataFrame) -> float:
    """The cell's aggregate share -- summed airlock over summed reversal.

    The only place this formula is written; the block below reports the two sums
    and calls this for the share itself, rather than repeating the division.
    """
    num = float(frame.airlock.sum())
    den = float((frame.airlock + frame.rest).sum())
    return num / den if den else float("nan")


def block(add, label: str, frame: pd.DataFrame) -> None:
    if len(frame) < MIN_N:
        add(f"{label}: n={len(frame)} -- below {MIN_N}, not reported")
        return
    rev = frame.airlock + frame.rest
    agg = ratio(frame)
    num, den = float(frame.airlock.sum()), float(rev.sum())
    s = (frame.airlock / rev).replace([np.inf, -np.inf], np.nan).dropna()
    s = s.to_numpy(dtype=float)
    add(f"{label}  n={len(frame):3d} sessions {frame.session.nunique():3d}  "
        f"aggregate {agg*100:6.1f}%  median {np.median(s)*100:5.1f}%  "
        f"sum(airlock) {num:+7.1f} pp  sum(airlock+rest) {den:+7.1f} pp")
    add("  per-trade share  " + " ".join(
        f"p{q:02d} {np.percentile(s, q)*100:+6.1f}" for q in QS)
        + f"  | {int((s >= 1).sum())} of {len(s)} trades at or above 1.0")

    top = np.sort(frame.airlock.to_numpy())[::-1]
    if num > 0:
        add("  largest airlock legs carry " + " / ".join(
            f"top {k} {top[:k].sum()/num*100:5.1f}%" for k in TOPS if k <= len(top))
            + " of sum(airlock)")
        cum = np.cumsum(top) / num
        half = int(np.searchsorted(cum, 0.5) + 1)
        add(f"  {half} trades ({half/len(frame)*100:.0f}% of the cell) carry half "
            f"of sum(airlock)")

    largest = frame.reindex(frame.airlock.abs().sort_values(ascending=False).index)
    for _, r in largest.head(3).iterrows():
        add(f"    largest: {r.symbol:6s} {r.session} {r.side:5s} "
            f"gap {r.gap:+6.2f}%  airlock {r.airlock:+6.2f}  rest {r.rest:+6.2f}"
            f"  ({r.airlock/num*100:5.1f}% of sum(airlock))")

    parts = []
    for k in (1, 3, 5):
        sub = frame.drop(largest.index[:k])
        parts.append(f"drop {k}: {ratio(sub)*100:6.1f}% (n={len(sub)})")
    add("  aggregate share after " + " | ".join(parts))

    neg = rev < 0
    if neg.any():
        lost = float(rev[neg].sum())
        add(f"  {int(neg.sum())} of {len(frame)} trades reversed negatively, taking "
            f"{lost:+.1f} pp off the denominator "
            f"({abs(lost)/abs(den)*100:.0f}% of it)")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DATA / "fade_concentration.txt")
    args = ap.parse_args(argv)

    book = read_book()
    frame, checks = legs(book)
    lines: list[str] = []
    add = lines.append

    add("Concentration: which trades carry each cell's aggregate airlock share")
    add("=" * 78)
    add(f"book {len(book)} trades | priced {len(frame)} | "
        f"skipped {sum(checks['miss'].values())} {checks['miss']}")
    add("legs and band edges imported from fade_airlock.py, not redefined; "
        "no threshold here, no verdict")
    add("notional $10,000 a trade, so 1 pp of a leg is $100")
    add("aggregate = sum(airlock) / sum(airlock+rest); median = median of the "
        "per-trade ratio")
    add("")
    block(add, "book", frame)
    add("")
    for a, b, label in BANDS:
        sub = frame[(frame.gap_pct.abs() >= a) & (frame.gap_pct.abs() < b)]
        block(add, label, sub)
        add("")

    text = "\n".join(lines).rstrip() + "\n"
    print(text)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text)
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

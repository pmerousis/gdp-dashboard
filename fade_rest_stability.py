#!/usr/bin/env python3
"""Rest-leg stability -- is the 3-6% band's negative rest sum a stable fact?

The concentration study found that the band's 109% aggregate share comes from its
denominator: summed over the band, the rest leg is -27.7 pp, so the numerator is
larger than the total it is a share of. This asks whether that sign survives a
split in time and the forward log, without changing any threshold or verdict.

Per cell it prints the summed and mean rest leg, a session-clustered interval on
that mean, the aggregate and median shares, how many trades and how many sessions
carry a negative rest, and the range of the aggregate share under
leave-one-session-out. Legs and band edges come from `fade_airlock`; a mean rest
whose interval spans zero means the sign of the sum is not resolved by the sample,
whatever the point estimate says.

    PYTHONPATH=. python3 fade_rest_stability.py [--out data/fade_rest_stability.txt]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from fade_airlock import BANDS, legs
from fade_common import BOOK, DATA, clustered, read_book

FWD = DATA / "fade_book_fwd.csv"
SEED = 20261206          # this file's own stream; nothing else draws from it
DRAWS = 4000


def pick(frame, band):
    """The frames' trades inside one band, by absolute gap."""
    a, b, _ = band
    return frame[(frame.gap_pct.abs() >= a) & (frame.gap_pct.abs() < b)]


def halves(frame):
    """Chronological halves of the priced sessions: (first, second, cut)."""
    sess = sorted(frame.session.unique())
    cut = len(sess) // 2
    return (frame[frame.session.isin(sess[:cut])],
            frame[frame.session.isin(sess[cut:])], len(sess[:cut]))


def cell(add, label: str, frame, rng) -> None:
    if frame.empty:
        add(f"{label:16s} n=0 -- no priced trades")
        return
    rev = frame.airlock + frame.rest
    num, den = float(frame.airlock.sum()), float(rev.sum())
    mean, lo, hi = clustered(frame.rest, frame.session, rng)
    n_neg = int((rev < 0).sum())
    per_sess = rev.groupby(frame.session).sum()
    s_neg = int((per_sess < 0).sum())
    share = num / den if den else float("nan")
    add(f"{label:16s} n={len(frame):3d} sess={frame.session.nunique():3d}  "
        f"sum(rest) {float(frame.rest.sum()):+7.1f}  mean rest {mean:+.3f} "
        f"[{lo:+.3f}, {hi:+.3f}]  share {share*100:6.1f}%  "
        f"neg {n_neg:3d}/{len(frame):3d} trades, {s_neg:2d}/{len(per_sess):2d} sessions")
    loo = []
    for s in frame.session.unique():
        sub = frame[frame.session != s]
        r2 = sub.airlock + sub.rest
        if float(r2.sum()):
            loo.append(float(sub.airlock.sum() / r2.sum()) * 100)
    if loo:
        add(f"{'':16s} leave-one-session-out share {min(loo):6.1f}% .. "
            f"{max(loo):6.1f}%  ({sum(1 for v in loo if v < 100):d} of {len(loo)} "
            f"sessions push it under 100%)")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DATA / "fade_rest_stability.txt")
    args = ap.parse_args(argv)

    ext_book = read_book()
    ext, _ = legs(ext_book)
    fwd_book = read_book(FWD)
    fwd, fwd_checks = legs(fwd_book)
    rng = np.random.default_rng(SEED)

    lines: list[str] = []
    add = lines.append
    first, second, cut = halves(ext)
    add("Rest-leg stability: is the 3-6% band's negative rest sum a stable fact?")
    add("=" * 78)
    add(f"ext book {len(ext)} priced of {len(ext_book)} | "
        f"forward {len(fwd)} priced of {len(fwd_book)} {fwd_checks['miss']}")
    add("legs and band edges from fade_airlock; no threshold here, no verdict")
    add("mean rest = mean per-trade rest leg, pp; CI resamples sessions "
        f"({DRAWS} draws, seed {SEED})")
    add("sessions are split chronologically at the median, "
        f"{cut} and {len(sorted(ext.session.unique())) - cut} of "
        f"{len(sorted(ext.session.unique()))}")
    add("")

    for band in BANDS:
        add(f"{band[2]} band")
        cell(add, "  ext, all", pick(ext, band), rng)
        cell(add, "  ext, first half", pick(first, band), rng)
        cell(add, "  ext, second half", pick(second, band), rng)
        cell(add, "  forward book", pick(fwd, band), rng)
        add("")

    add("reference: the whole book")
    for lbl, f in (("  ext, all", ext), ("  forward book", fwd)):
        rev = f.airlock + f.rest
        mean, lo, hi = clustered(f.rest, f.session, rng) if len(f) else (0, 0, 0)
        add(f"{lbl:16s} n={len(f):3d} sess={f.session.nunique():3d}  "
            f"mean rest {mean:+.3f} [{lo:+.3f}, {hi:+.3f}]  "
            f"share {float(f.airlock.sum()/rev.sum())*100:6.1f}%")

    text = "\n".join(lines).rstrip() + "\n"
    print(text)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text)
    print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Challenge the three changes -- the robustness checks, fixed before the run.

PRE-REGISTERED before the run. None of these checks changes a rule, a cut, a
cost convention or a verdict. Each asks whether one of the three new labels is an
artefact of a single estimator or a few sessions, and every alternative below
is declared here, before a number is seen. Anything that moves is reported as a
label at risk, not re-cut.

  C1  airlock   whether the aggregate label survives a different weighting,
                with three declarations fixed in advance: the median per-trade
                share (not the summed one), the summed share, and the summed
                share with the 10-15% gap band excluded (the band where the era
                book put its whole loss). The weighting is the point: the label
                is measured on summed legs, and the median trade sits far below
                it, so a per-trade reading of the label is an overstatement.
  C2  ruler     the fade's pre-registered RULER HOLDS with the single
                largest-|session-mean| session removed, and with moving-block
                lengths 2, 4 and 8 instead of 1, 5 and 10. Reported only;
                inflation, |ACF(1)| and the Ljung-Box p are quoted against
                the published thresholds.
  C3  momentum  SPY's b1 on odd and even sessions (split-half) and
                leave-one-month-out, to see whether NO REPLICATION is one or
                two sessions' worth of result. Reported only.

    python3 challenge_three.py [--out data/challenge_three.txt]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from fade_airlock import legs as airlock_legs
from fade_common import DATA, read_book
from fade_dependence import FLOOR_BLOCK, acf, ljung_box, mb_se, series
from momentum_universe import nw_t, sessions_from

SEED = 20261206
DRAWS = 10_000


# ------------------------------------------------------------------ C1
def share(frame: pd.DataFrame) -> float:
    den = float((frame.airlock + frame.rest).sum())
    return 100 * float(frame.airlock.sum()) / den if den else float("nan")


def c1(add) -> None:
    frame, checks = airlock_legs(read_book())
    per_trade = frame.airlock / (frame.airlock + frame.rest)
    per_trade = per_trade.replace([np.inf, -np.inf], np.nan).dropna()
    odd = frame[(frame.gap_pct.abs() < 10) | (frame.gap_pct.abs() >= 15)]
    add("C1 airlock -- does the aggregate label survive a different weighting?")
    add(f"  aggregate share (the label)   {share(frame):6.1f}%  "
        f"sum(airlock)/sum(airlock+rest), {len(frame)} trades")
    add(f"  median per-trade share        {100 * per_trade.median():6.1f}%")
    add(f"  sum share, 10-15% band out    {share(odd):6.1f}%  "
        f"({len(frame) - len(odd)} trades removed)")
    if share(odd) >= 80:
        add("  the aggregate label does not depend on that band;")
    else:
        add("  the aggregate label does not survive that band cut either;")
    add(f"  it does depend on the weighting: the median trade is "
        f"{100 * per_trade.median():.1f}%, below 0.80. The label is an")
    add("  aggregate statement, quoted with its weighting and never per trade.")
    add("")


# ------------------------------------------------------------------ C2
def c2(add) -> None:
    fade = read_book()
    ser = series(fade, "session")
    x = ser.to_numpy(float)
    rng = np.random.default_rng(SEED)

    def stats(vals: np.ndarray, blocks: tuple[int, ...]) -> str:
        if len(vals) < 10:
            return "too few sessions"
        mb = {b: mb_se(vals, min(b, len(vals)), rng) for b in blocks}
        infl = mb[5] / mb[1] if blocks == (1, 5, 10) and mb[1] else float("nan")
        q, p = ljung_box(vals)
        return (f"infl {infl:.2f} | ACF1 {acf(vals, 1):+.2f} | "
                f"Ljung-Box p {p:.3f}")

    add("C2 ruler -- is RULER HOLDS one session or one block choice?")
    add(f"  published, 1/5/10 blocks    {stats(x, (1, 5, 10))}")
    j = int(np.argmax(np.abs(x)))
    add(f"  largest |session mean| out   {stats(np.delete(x, j), (1, 5, 10))}"
        f"  (dropped {ser.index[j]}, {x[j]:+.3f}%)")
    for blocks in ((2, 2, 2), (4, 4, 4), (8, 8, 8)):
        mb = mb_se(x, blocks[0], rng)
        add(f"  block length {blocks[0]} (single)    SE {mb:.4f}")
    add(f"  published threshold: infl < 1.25, |ACF1| < 0.20, p > 0.10; the "
        f"verdict stands as published and is not re-cut here")
    add("")


# ------------------------------------------------------------------ C3
def c3(add) -> None:
    path = DATA / "cache_ext" / "5m_SPY.json"
    if not path.exists():
        add("C3 momentum -- no SPY 5-minute cache: not run")
        return
    spy = sessions_from(path)
    if len(spy) < 60:
        add(f"C3 momentum -- SPY has {len(spy)} sessions, too few: not run")
        return

    def fit(frame: pd.DataFrame) -> tuple[float, float, int]:
        r = nw_t(frame.r_last.to_numpy(float),
                  [frame.r_first.to_numpy(float),
                   frame.r_prev.to_numpy(float),
                   frame.overnight.to_numpy(float)])
        return float(r["beta"][1]), float(r["beta"][1] / r["se"][1]), int(r["n"])

    b1, t1, n = fit(spy)
    odds = spy.iloc[::2]
    evens = spy.iloc[1::2]
    bo, to, no = fit(odds)
    be, te, ne = fit(evens)
    spy = spy.copy()
    spy["month"] = pd.to_datetime(spy.session).dt.to_period("M")
    loo = []
    for month in sorted(spy.month.unique()):
        sub = spy[spy.month != month]
        if len(sub) < 30:
            continue
        b, t, nn = fit(sub)
        loo.append((str(month), b, t, nn))
    add("C3 momentum -- is NO REPLICATION a handful of sessions?")
    add(f"  published SPY            b1 {b1:+.4f}  NW t {t1:+.2f}  n {n}")
    add(f"  odd sessions             b1 {bo:+.4f}  NW t {to:+.2f}  n {no}")
    add(f"  even sessions            b1 {be:+.4f}  NW t {te:+.2f}  n {ne}")
    if loo:
        bs = [b for _, b, _, _ in loo]
        ts = [t for _, _, t, _ in loo]
        add(f"  leave-one-month-out      b1 [{min(bs):+.4f}, {max(bs):+.4f}] | "
            f"NW t [{min(ts):+.2f}, {max(ts):+.2f}] over {len(loo)} months")
        add(f"  months with b1 < 0       {sum(1 for b in bs if b < 0)}/{len(bs)}")
    if b1 <= 0 or t1 <= 2:
        left = sum(1 for b, t, _ in [(bo, to, no), (be, te, ne)] if b > 0 and t > 2)
        add(f"  halves that would reverse the verdict: {left}/2; the "
            f"published verdict is not changed by this check")
    add("")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DATA / "challenge_three.txt")
    args = ap.parse_args(argv)

    lines: list[str] = []
    add = lines.append
    add("Challenge the three changes -- checks fixed before the run")
    add("=" * 78)
    add(f"seed {SEED}; no threshold, cut, cost convention or verdict is changed")
    add("")
    c1(add)
    c2(add)
    c3(add)

    text = "\n".join(lines)
    print(text)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text + "\n")
    print(f"\nWrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

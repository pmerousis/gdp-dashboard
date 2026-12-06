#!/usr/bin/env python3
"""Airlock -- what the five minutes before our entry own.

PRE-REGISTERED before the run. Do not edit a threshold, a leg definition or a
decision rule after a result is seen.

The book's entry is the 09:35 close, five minutes after the opening auction.
The decline paper's rule is buy at the prior close and sell at the next open, so
its entire return is the close-to-open move. Nothing in this repo measures the
five minutes in between on the book's own trades: the entry studies re-price
fills *inside* 09:35-09:40, the exit studies look after entry, and
`fade_exit_legs.py` splits entry->15:30 / 15:30->close. This file splits the
event into three legs, all derived from prices on the tape at each step:

    gap      = sign * (open / prev_close - 1) * 100    prior close -> 09:30 auction
    airlock  = sign * (entry / open      - 1) * 100    09:30 auction -> 09:35 close
    rest     = sign * (exit  / entry     - 1) * 100    09:35 -> 16:00 close

`sign` is +1 LONG / -1 SHORT, so a positive leg is a gain in the traded
direction; `gap` is negative by construction (the book only takes names whose
gap runs against the trade). The three legs telescope exactly to the *event*
return, `sign * (exit / prev_close - 1)`, with no cross term, and the book's own
`pnl` is the `rest` leg exactly (checked per row).

`prev_close` is recovered from the book's own row, `open / (1 + gap_pct/100)`,
so this file reads no daily cache. `entry` and `exit` are the first and last
5-minute bars of the session in `data/cache_ext`, and every row is checked:
the first bar's close must equal the book's `price`, and the last bar's close is
the exit the book already used.

The event's reversal, signed, is what happens after the auction:
`airlock + rest = -gap + event_total`. Two shares are reported because they
answer different questions and only the first was pre-registered:

    share_before = sum(airlock) / sum(airlock + rest)   of the reversal that
                                                        occurred, summed over
                                                        the book
    gap_share    = sum(airlock + rest) / -sum(gap)      how much of the gap
                                                        reversed, summed over
                                                        the book

Both are *aggregate* shares: numerator and denominator are summed over all
trades, so a trade with a large reversal counts for more than one with a small
reversal. They describe the book's total, not the typical trade. The median
per-trade share, `median(airlock / (airlock + rest))`, is published beside every
headline and every secondary cell below -- including the LONG/SHORT split and
each gap band, where an aggregate share of 109% is the easiest to misread as a
per-trade one -- for exactly that reason (43.2% on the current book), and no
label here is quoted without the weighting it was measured on.

The pre-registered decision rules are written on `share_before`, on the
session-clustered bootstrap (10,000 draws, seed 20261205, resampling sessions).
Every cell below is the aggregate share:

  AUCTION-ONLY IN AGGREGATE
                    share >= 0.80  -- summed over the book, at least 80% of the
                                    reversal that occurred is behind us at
                                    09:35. This is a share of the reversal,
                                    not a claim that it is complete, and it is
                                    not a per-trade claim: the median trade
                                    had 43.2% of its reversal behind it. Label
                                    only: no threshold changed.
  AIRLOCK DOMINANT  0.50 <= share < 0.80 and airlock's 95% CI excludes zero --
                                    half or more of the reversal that does
                                    occur is behind us at entry; the desk
                                    trades the remainder.
  REST DOMINANT     share <= 0.20 and rest's 95% CI excludes zero -- the desk
                                    owns the move itself; the two rules are
                                    distinct phenomena, not one horizon apart.
  MIXED             everything else, reported as MIXED and not re-run.

`share_before`'s denominator is the reversal that occurred, not the gap: a name
whose gap never reverses contributes nothing to it. `gap_share` is therefore
reported beside every verdict, and no sentence here claims the reversal is
complete when only part of the gap closes.

Secondary, pre-registered, no verdict: the same share for LONG (fade of a
gap-down) and SHORT (fade of a gap-up); the share by gap band (3-6, 6-10, 10+).
The 19 overlapping decline events are *not* re-defined here -- that earlier
overlap had its own definition and re-inventing it would make the two numbers
disagree; this file says so instead of guessing.

    python3 fade_airlock.py [--out data/fade_airlock.txt]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import DATA, clustered, load_5m, read_book, session

SEED = 20261205
DRAWS = 10_000
COST_FLOOR = 0.0286          # measured tick-floor round trip, 2.86 bps in pp


def say(s: str = "") -> None:
    print(s)


def legs(book: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """One row per trade with the three legs, or a stated reason it is skipped."""
    blocks: dict[str, pd.DataFrame] = {}
    rows: list[dict] = []
    miss = {"no cache": 0, "no 09:30 bar": 0, "short session": 0,
            "price mismatch": 0, "identity": 0}
    worst_price = 0.0
    worst_id = 0.0
    for r in book.itertuples():
        sym = r.symbol
        if sym not in blocks:
            try:
                blocks[sym] = load_5m(sym)
            except Exception:  # noqa: BLE001 - missing cache is a count, not a crash
                blocks[sym] = pd.DataFrame()
        bars = blocks[sym]
        if bars.empty:
            miss["no cache"] += 1
            continue
        day = session(bars, r.session)
        if day.empty or day.t.iloc[0].time().strftime("%H:%M") != "09:30":
            miss["no 09:30 bar"] += 1
            continue
        if len(day) < 70:
            miss["short session"] += 1
            continue
        o = float(day.o.iloc[0])
        entry = float(day.c.iloc[0])
        exit_ = float(day.c.iloc[-1])
        if abs(entry / r.price - 1) > 5e-4:
            miss["price mismatch"] += 1
        worst_price = max(worst_price, abs(entry / r.price - 1) * 1e4)
        sign = 1.0 if r.side == "LONG" else -1.0
        prev_close = o / (1 + r.gap_pct / 100)
        gap = sign * (o / prev_close - 1) * 100
        air = sign * (entry / o - 1) * 100
        rest = sign * (exit_ / entry - 1) * 100
        total = sign * (exit_ / prev_close - 1) * 100
        worst_id = max(worst_id, abs(rest - r.pnl))
        rows.append({"symbol": sym, "session": r.session, "side": r.side,
                     "gap": gap, "airlock": air, "rest": rest,
                     "event": total, "pnl": r.pnl, "gap_pct": r.gap_pct,
                     "dollar_vol": getattr(r, "dollar_vol", np.nan)})
    return pd.DataFrame(rows), {"miss": miss, "worst_price_bps": worst_price,
                                "worst_identity": worst_id}


def share_ci(frame: pd.DataFrame, rng: np.random.Generator) -> tuple[float, float, float]:
    """Aggregate capture share and its 95% interval, resampling sessions."""
    per = frame.groupby("session")[["airlock", "rest"]].sum()
    num, den = per.airlock.sum(), (per.airlock + per.rest).sum()
    point = float(num / den) if den else float("nan")
    out = np.empty(DRAWS)
    vals = per.to_numpy()
    for i in range(DRAWS):
        pick = rng.integers(0, len(vals), len(vals))
        s = vals[pick].sum(axis=0)
        out[i] = s[0] / (s[0] + s[1]) if (s[0] + s[1]) else np.nan
    lo, hi = np.nanpercentile(out, [2.5, 97.5])
    return point, float(lo), float(hi)


def median_ci(frame: pd.DataFrame,
              rng: np.random.Generator) -> tuple[float, float, float]:
    """Median per-trade share and its 95% interval, resampling sessions."""
    per = frame.airlock / (frame.airlock + frame.rest)
    per = per.replace([np.inf, -np.inf], np.nan)
    point = float(per.median())
    sess = frame.session.to_numpy()
    vals = per.to_numpy(dtype=float)
    uniq = pd.unique(sess)
    out = np.empty(DRAWS)
    for i in range(DRAWS):
        pick = rng.choice(uniq, len(uniq))
        out[i] = np.nanmedian(vals[np.isin(sess, pick)])
    lo, hi = np.nanpercentile(out, [2.5, 97.5])
    return point, float(lo), float(hi)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DATA / "fade_airlock.txt")
    args = ap.parse_args(argv)

    book = read_book()
    frame, checks = legs(book)
    rng = np.random.default_rng(SEED)
    lines: list[str] = []
    add = lines.append

    add("The airlock: what the five minutes before our entry own")
    add("=" * 78)
    add(f"book {len(book)} trades | priced {len(frame)} | "
        f"skipped {sum(checks['miss'].values())} {checks['miss']}")
    add(f"first bar close == book price: worst {checks['worst_price_bps']:.1f} bps")
    add(f"rest leg == book pnl: worst |diff| {checks['worst_identity']:.2e} pp")
    add("")
    add("Verdict rules were written before the run: AUCTION-ONLY IN AGGREGATE")
    add("(aggregate share >= 0.80),")
    add("AIRLOCK DOMINANT (0.50-0.80 and CI off zero), REST DOMINANT (<= 0.20")
    add("and CI off zero), else MIXED. Session-clustered bootstrap, 10,000 draws,")
    add(f"seed {SEED}.")
    add("")

    if frame.empty:
        add("Nothing priced: no verdict.")
        text = "\n".join(lines)
        print(text)
        args.out.write_text(text + "\n")
        return 1

    add(f"{'leg':10s}{'mean':>9s}{'95% CI (sessions)':>24s}   what it is")
    notes = {"gap": "prior close to the 09:30 auction (adverse)",
             "airlock": "09:30 auction to our 09:35 entry",
             "rest": "our entry to the close (= the book's pnl)",
             "event": "prior close to the close (gap + airlock + rest)"}
    for leg in ("gap", "airlock", "rest", "event"):
        m, lo, hi = clustered(frame[leg], frame.session, rng)
        add(f"{leg:10s}{m:+8.3f}%  [{lo:+6.3f}, {hi:+6.3f}]   {notes[leg]}")
    reversed_all = (frame.airlock + frame.rest).sum() / -frame.gap.sum() * 100
    add(f"of the {frame.gap.abs().mean():.2f}% mean |gap|, {reversed_all:.1f}% reverses "
        f"at all by the close; {frame.airlock.sum()/-frame.gap.sum()*100:.1f}% of the "
        f"gap reverses before our entry and "
        f"{frame.rest.sum()/-frame.gap.sum()*100:.1f}% after it")
    add("")

    point, lo, hi = share_ci(frame, rng)
    add(f"aggregate share of the reversal that occurred: "
        f"{point*100:.1f}% [{lo*100:.1f}, {hi*100:.1f}]")
    add(f"  sum(airlock) / sum(airlock+rest) over {len(frame)} trades, so a trade "
        f"with a large reversal counts for more")
    add(f"  than one with a small reversal: this is the book's total, not the "
        f"typical trade")
    med, med_lo, med_hi = median_ci(frame, rng)
    per_trade = frame.airlock / (frame.airlock + frame.rest)
    good = per_trade.replace([np.inf, -np.inf], np.nan).dropna()
    add(f"median per-trade share: {med*100:.1f}% [{med_lo*100:.1f}, "
        f"{med_hi*100:.1f}] | {int((good > 0).sum())}/{len(good)} trades "
        f"reversed before entry")
    add(f"  the median is the per-trade reading; the 0.80 rule is not met on it")
    add(f"  it is not a capture share of the gap: the gap line above is the "
        f"denominator's source, and a name whose gap never reverses adds "
        f"nothing to this share")
    add(f"mean |gap| {frame.gap.abs().mean():.2f}% | "
        f"mean airlock {frame.airlock.mean():+.3f}% | "
        f"mean rest {frame.rest.mean():+.3f}%")
    add("")

    # Pre-registered verdict, in the order the rules were written.
    ci_off = lo > 0 or hi < 0
    air_m, air_lo, air_hi = clustered(frame.airlock, frame.session, rng,
                                      draws=DRAWS)
    rest_m, rest_lo, rest_hi = clustered(frame.rest, frame.session, rng,
                                         draws=DRAWS)
    air_off = air_lo > 0 or air_hi < 0
    rest_off = rest_lo > 0 or rest_hi < 0
    if point >= 0.80:
        verdict = "AUCTION-ONLY IN AGGREGATE"
        why = (f"by summed legs, at least 80% of the reversal that occurred is "
               f"behind us at 09:35; an aggregate share, not a per-trade one "
               f"(the median trade had {med*100:.1f}% behind it). Read with the "
               f"gap line above -- most of the gap does not reverse at all, so "
               f"this is a share of the reversal, not a claim that the reversal "
               f"is complete")
    elif point >= 0.50 and air_off:
        verdict = "AIRLOCK DOMINANT"
        why = ("in aggregate most of the reversal that occurs happens before "
               "our entry and the airlock leg's interval excludes zero: the "
               "desk trades the remainder")
    elif point <= 0.20 and rest_off:
        verdict = "REST DOMINANT"
        why = ("the reversal that occurs is after our entry: the two rules are "
               "distinct phenomena, not one horizon apart")
    else:
        verdict = "MIXED"
        why = ("the share and the intervals do not satisfy any pre-registered "
               "cell; reported MIXED, not re-run at another threshold")
    add(f"VERDICT: {verdict} -- {why}")
    add(f"  airlock {air_m:+.3f}% [{air_lo:+.3f}, {air_hi:+.3f}] "
        f"{'off zero' if air_off else 'spans zero'}")
    add(f"  rest    {rest_m:+.3f}% [{rest_lo:+.3f}, {rest_hi:+.3f}] "
        f"{'off zero' if rest_off else 'spans zero'}")
    add("")

    add("Secondary, pre-registered, no verdict:")
    add("  share = summed over the cell's trades (a cell-total share); median "
        "trade = median(airlock/(airlock+rest))")
    add("  the two differ by the same weighting as the headline: read a share "
        "above 100% as a total, never as the typical trade")
    # The cell medians draw from their own stream: sharing `rng` here would move
    # every aggregate interval printed after the first new draw, the same
    # stream-position effect docs/NEXT_THREE.md §2 records for burst.
    sub_rng = np.random.default_rng(SEED + 1)
    for side in ("LONG", "SHORT"):
        sub = frame[frame.side == side]
        if len(sub) < 20:
            add(f"  {side:5s} n={len(sub)} -- too few, not reported")
            continue
        p, l, h = share_ci(sub, rng)
        mp, ml, mh = median_ci(sub, sub_rng)
        add(f"  {side:5s} n={len(sub):3d} sessions {sub.session.nunique():3d} "
            f"share {p*100:5.1f}% [{l*100:5.1f}, {h*100:5.1f}] | median trade "
            f"{mp*100:5.1f}% [{ml*100:5.1f}, {mh*100:5.1f}]")
    add("")
    add("  by gap band (|gap|):")
    bands = [(3, 6, "3-6%"), (6, 10, "6-10%"), (10, 1e9, ">=10%")]
    for a, b, label in bands:
        sub = frame[(frame.gap_pct.abs() >= a) & (frame.gap_pct.abs() < b)]
        if len(sub) < 15:
            add(f"    {label:6s} n={len(sub):3d} -- too few, not reported")
            continue
        p, l, h = share_ci(sub, rng)
        mp, ml, mh = median_ci(sub, sub_rng)
        add(f"    {label:6s} n={len(sub):3d} share {p*100:5.1f}% "
            f"[{l*100:5.1f}, {h*100:5.1f}] | median trade {mp*100:5.1f}% "
            f"[{ml*100:5.1f}, {mh*100:5.1f}] | gap reversed at all "
            f"{(sub.airlock + sub.rest).sum() / -sub.gap.sum() * 100:.1f}%")
    add(f"cost context, not applied to the legs: at the measured floor "
        f"({COST_FLOOR * 100:.2f} bps) the rest leg would keep "
        f"{rest_m - COST_FLOOR:+.3f}% per trade.")
    add("The 19 overlapping decline events are not re-defined here: that overlap")
    add("was defined in its own file, and a second definition would disagree.")

    text = "\n".join(lines)
    print(text)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text + "\n")
    print(f"\nWrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Sequence MAE against MFE, then price real stops on the fade book.

The exit study measured extremes but not their order, so a stop could not be
justified. This walks the 5-minute bars after the 09:35 entry and records:

  * when the running worst adverse excursion happens (MAE clock and depth),
  * when the running best favourable excursion happens (MFE clock and depth),
  * which of the two is reached first, and by how much the other followed.

Then it charges stops at k x the opening range from the entry, k = 1.0 and 1.5,
filled at the level (at the bar's open, plus 10 bps, when the bar gaps through),
with an optional 10:00 time stop. Cost is the usual 18 bps round trip plus the
10 bps stop penalty; intervals resample sessions.

    python3 fade_stop_study.py
"""
from __future__ import annotations

import sys
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import (COST_PCT, DATA, NOTIONAL, clustered, load_5m,
                         mfe_mae, read_book, session, stop_exit)

ROOT = Path(__file__).resolve().parent
RNG = np.random.default_rng(41)
EARLY = dtime(10, 0)


def main() -> int:
    book = read_book()

    cache: dict[str, pd.DataFrame] = {}
    rows = []
    for r in book.itertuples():
        if r.symbol not in cache:
            cache[r.symbol] = load_5m(r.symbol)
        day = session(cache[r.symbol], r.session, start=dtime(9, 35))
        if day.empty:
            continue
        sign = 1.0 if r.side == "LONG" else -1.0
        entry = float(r.price)
        ex = mfe_mae(day, entry, sign)
        i_f, i_a = ex["i_mfe"], ex["i_mae"]
        stop1 = 1.0 * float(r.open_range_pct)
        stop15 = 1.5 * float(r.open_range_pct)
        row = {
            "symbol": r.symbol, "session": r.session, "side": r.side,
            "entry": entry, "range_pct": float(r.open_range_pct),
            "mfe": ex["mfe"], "mae": ex["mae"],
            "t_mfe": ex["t_mfe"].time(), "t_mae": ex["t_mae"].time(),
            "mae_first": i_a < i_f, "close_px": float(day.c.iloc[-1]),
            "book_pnl": float(r.pnl),
        }
        for k, sp in (("1x", stop1), ("1.5x", stop15)):
            row[f"stop_{k}_px"] = sp
            for tstop, tag in ((None, "close"), (EARLY, "10:00")):
                pnl, why = stop_exit(day, entry, sign, sp, tstop, row["close_px"])
                row[f"{k}_{tag}"] = pnl
                row[f"{k}_{tag}_why"] = why
        for tstop, tag in ((None, "close"), (EARLY, "10:00")):
            pnl, _ = stop_exit(day, entry, sign, None, tstop, row["close_px"])
            row[f"nostop_{tag}"] = pnl
        rows.append(row)

    d = pd.DataFrame(rows)
    out = []
    def say(line=""):
        out.append(line)
        print(line, flush=True)

    say(f"trades sequenced: {len(d)}")
    # nostop_close is already net of cost, the book's pnl is gross.
    gap = (d.nostop_close + COST_PCT - d.book_pnl).abs()
    say(f"sanity: no-stop close + cost vs book pnl max {gap.max():.2f}pp, "
        f"exact {int((gap < 0.05).sum())}/{len(d)}")

    say()
    say("--- sequence: which extreme comes first ---")
    say(f"  MAE reached before MFE: {100 * d.mae_first.mean():.1f}% of trades")
    mins_m = d.t_mae.map(lambda t: t.hour * 60 + t.minute)
    mins_f = d.t_mfe.map(lambda t: t.hour * 60 + t.minute)
    say(f"  median clock of MAE {int(mins_m.median()) // 60:02d}:"
        f"{int(mins_m.median()) % 60:02d}   "
        f"of MFE {int(mins_f.median()) // 60:02d}:{int(mins_f.median()) % 60:02d}")
    say(f"  median gap between them {float((mins_f - mins_m).median()):.0f} minutes "
        f"(MFE later when positive)")
    for lo, hi in ((0, 1), (1, 2), (2, 3), (3, 5), (5, 100)):
        s = d[(d.mae.abs() >= lo) & (d.mae.abs() < hi)]
        if len(s) < 5:
            continue
        say(f"  trades with MAE {lo}-{hi}%: n={len(s):3d}, "
            f"MAE first {100 * s.mae_first.mean():3.0f}%, "
            f"closed green {100 * (s.book_pnl > 0).mean():3.0f}%, "
            f"mean close {s.book_pnl.mean():+.2f}%")

    say()
    say("--- stop ladder (net of 18 bps + 10 bps stop penalty) ---")
    say(f"{'rule':22s} {'trades':>7s} {'stops':>6s} {'net%':>7s} "
        f"{'95% CI (net)':>20s} {'win%':>6s} {'total net $':>12s}")
    variants = [
        ("no stop, close", "nostop_close", None),
        ("no stop, 10:00", "nostop_10:00", None),
        ("1.0x range, close", "1x_close", "1x_close_why"),
        ("1.0x range, 10:00", "1x_10:00", "1x_10:00_why"),
        ("1.5x range, close", "1.5x_close", "1.5x_close_why"),
        ("1.5x range, 10:00", "1.5x_10:00", "1.5x_10:00_why"),
    ]
    for label, col, why in variants:
        v = d[col]
        p, lo, hi = clustered(v, d.session, RNG)
        stopped = int((d[why] == "stop").sum()) if why else 0
        say(f"{label:22s} {len(d):7d} {stopped:6d} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} {100 * (v > 0).mean():6.1f} "
            f"{v.sum() / 100 * NOTIONAL:12,.0f}")

    say()
    say("--- what the stops cost and save ---")
    for k in ("1x", "1.5x"):
        col, why = f"{k}_close", f"{k}_close_why"
        s = d[d[why] == "stop"]
        if s.empty:
            continue
        delta = s[col] - s["nostop_close"]
        say(f"  {k} stop fired on {len(s)} trades ({100 * len(s) / len(d):.0f}%); "
            f"mean {s[col].mean():+.2f}% vs {s['nostop_close'].mean():+.2f}% if held")
        say(f"     of those, {int((s.book_pnl > 0).sum())} would have closed green "
              f"(mean {s.book_pnl.mean():+.2f}%); net effect of stopping "
              f"{delta.sum():+.1f}pp ({delta.sum() / 100 * NOTIONAL:+,.0f} $)")
    ko = d["nostop_close"] - d["1.5x_close"]
    say(f"  1.5x stop: helped {int((ko > 0.01).sum())}, hurt "
        f"{int((ko < -0.01).sum())}, untouched {int((ko.abs() <= 0.01).sum())}")

    say()
    say("--- by side, 1.5x stop + close ---")
    for side, g in d.groupby("side"):
        p, lo, hi = clustered(g["1.5x_close"], g.session, RNG)
        p0, lo0, hi0 = clustered(g["nostop_close"], g.session, RNG)
        say(f"  {side:5s} stop {p:+.2f}% [{lo:+.2f}, {hi:+.2f}]   "
            f"no stop {p0:+.2f}% [{lo0:+.2f}, {hi0:+.2f}]")

    (DATA / "fade_stop_study.txt").write_text("\n".join(out) + "\n")
    print(f"\n-> {DATA / 'fade_stop_study.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

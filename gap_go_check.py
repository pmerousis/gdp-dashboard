"""Breakout entries on the gap-band candidates, measured against the fade.

Three ways to trade the same 09:30-09:35 bar, all decided at 09:35:

  fade        enter at the 09:35 close against the opening bar's direction
              (what the scanner does; the reference line)
  gap-and-go  one stop order, at the extreme the GAP points to: buy stop at the
              bar's high for a gap-up name, sell stop at the low for a gap-down
  straddle    two stop orders, high and low; whichever is touched first fills
              and the other is cancelled (this is orb_stop.py's rule)

The gap-and-go variant is the literal version of "the high broke, we would have
banked": if it fills, the break happened. The question is how often it fills and
what it fills into.

Both exit conventions are reported:
  close    hold to the 15:55 bar, no stop
  + stop   protective stop at the bar's opposite extreme

Usage:
    python gap_go_check.py            # cached 5m bars, 21 sessions
"""

from __future__ import annotations

import argparse

import pandas as pd

from gap_band_scan import cached_5m

#  Reference lines from entry_cost_report.txt, gap>=3% opposed, n=55.
FADE_CLOSE = 1.075   # sect. 4: close entry, hold to close
FADE_STOP = 0.956    # sect. 6: close entry + stop-loss


def day_bars(sym: str, sess, cache: dict) -> list[dict]:
    if sym not in cache:
        cache[sym] = cached_5m(sym) or []
    return sorted((b for b in cache[sym] if b["ts"].date() == sess),
                  key=lambda b: b["ts"])


def first_touch(d: list[dict], level: float, side: int) -> int | None:
    """Index of the first bar that trades through `level`, or None."""
    for k, b in enumerate(d):
        if (b["high"] >= level) if side > 0 else (b["low"] <= level):
            return k
    return None


def exit_pnl(d: list[dict], idx: int, level: float, side: int,
             other: float, use_sl: bool) -> tuple[float, bool]:
    """P&L (%) from a fill at `level` on bar `idx`, to the close or to `other`.

    With use_sl the stop is checked from the fill bar onward; a fill bar that
    also trades through `other` is booked as a stop (the order of the two
    touches inside one 5-minute bar is unknown, so take the worse one).
    """
    if use_sl:
        for b in d[idx:]:
            if (b["low"] <= other) if side > 0 else (b["high"] >= other):
                return (other / level - 1) * 100 * side, True
    return (d[-1]["close"] / level - 1) * 100 * side, False


def run(df: pd.DataFrame, use_sl: bool) -> pd.DataFrame:
    cache: dict = {}
    out = []
    for r in df.itertuples():
        d = day_bars(r.symbol, r.session, cache)
        if len(d) < 40 or (d[0]["ts"].hour, d[0]["ts"].minute) != (9, 30):
            continue
        hi, lo, close35 = d[0]["high"], d[0]["low"], d[0]["close"]
        nan = float("nan")

        # 1. fade, entered at the 09:35 close
        side = 1 if r.side == "LONG" else -1
        fade, _ = exit_pnl(d, 1, close35, side, lo if side > 0 else hi, use_sl)

        # 2. gap-and-go: the single stop the gap points to
        gap_up = r.gap_pct > 0
        lvl, oth, gs = (hi, lo, 1) if gap_up else (lo, hi, -1)
        k = first_touch(d[1:], lvl, gs)
        gg, gg_stop = (exit_pnl(d, k + 1, lvl, gs, oth, use_sl)
                       if k is not None else (nan, False))

        # 3. straddle: whichever extreme is touched first
        up = first_touch(d[1:], hi, 1)
        dn = first_touch(d[1:], lo, -1)
        if up is None and dn is None:
            st, st_stop = nan, False
        elif up is None or dn is None or up != dn:
            first_up = dn is None or (up is not None and up < dn)
            s2 = 1 if first_up else -1
            i2 = up if first_up else dn
            st, st_stop = exit_pnl(d, i2 + 1, hi if first_up else lo, s2,
                                   lo if first_up else hi, use_sl)
        else:
            st, st_stop = nan, False   # both extremes touched in one bar

        out.append({"sym": r.symbol, "sess": r.session, "fade": fade,
                    "high_broke": up is not None, "low_broke": dn is not None,
                    "gg": gg, "gg_stop": gg_stop, "st": st, "st_stop": st_stop})
    return pd.DataFrame(out)


def report(d: pd.DataFrame, label: str) -> None:
    print(f"  {label}: {len(d)} names, opening-bar high broken "
          f"{d.high_broke.mean() * 100:.0f}%, low broken {d.low_broke.mean() * 100:.0f}%")
    for name, col in (("fade", "fade"), ("gap-and-go", "gg"), ("straddle", "st")):
        s = d[col].dropna()
        if s.empty:
            print(f"    {name:11} no fills")
            continue
        per = d.dropna(subset=[col]).groupby("sess")[col].mean()
        print(f"    {name:11} n={len(s):3d}  mean {s.mean():+.3f}%  win "
              f"{(s > 0).mean() * 100:4.0f}%  median {s.median():+.2f}%  "
              f"worst {s.min():+.2f}%  sessions {(per > 0).sum()}/{len(per)}")


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser().parse_args(argv)
    df = pd.read_csv("data/entry_cost_trades.csv", parse_dates=["session"])
    df["session"] = df.session.dt.date
    opp = df[((df.gap_pct > 0) & (df.side == "SHORT")) |
             ((df.gap_pct < 0) & (df.side == "LONG"))]
    big = opp[opp.gap_pct.abs() >= 3]

    for use_sl, tag in ((False, "hold to the 15:55 bar, no stop"),
                        (True, "stop at the bar's opposite extreme")):
        print(f"\n=== {tag} ===")
        report(run(df, use_sl), "all 320 candidates")
        report(run(big, use_sl), "gap>=3% opposed (the live population)")
    print(f"\nreport lines: fade on gap>=3% opposed {FADE_CLOSE:+.2f}%/trade to the close, "
          f"{FADE_STOP:+.2f}% with the stop; 65%/60% win, 15/18 and 12/18 sessions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

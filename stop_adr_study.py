#!/usr/bin/env python3
"""Does a stop ladder become non-flat when its distance is normalised by daily ADR?

fade_stop_study.py laddered stops at k x the opening range (1.0, 1.5) and found the
ladder flat: every variant landed at +0.18/+0.19% net against +0.21% for holding.
The panel review's first-ranked proposal was that this flatness is a units problem,
not a result: a stop should be specified against the stock's daily volatility
budget (Qullamaggie's "never wider than 1 ADR, usually about half an ATR"), not
against a single noisy 09:35-09:40 bar.

This prices stops at 0.5, 0.75, 1.0 and 1.5 x ADR14 on the same 312 trades, using
the same fill and cost conventions as the range ladder, so the only thing that
changes is the unit the stop is expressed in:

  * ADR14 = mean over the previous 14 daily sessions of (high - low) / close * 100,
    taken from the daily cache and shifted one session, identically to
    filter_research.py's `adr14_pct`. No trade-day information enters the stop.
  * fills at the level, or at the bar's open when the bar gaps through it, with
    the usual 18 bps round trip plus a 10 bps stop penalty.
  * intervals resample sessions, not trades.

It also reports the range ladder under the same seed, and the distance-matched
comparison, because a normalised ladder that is simply wider or tighter than the
range ladder would look "non-flat" for a reason that has nothing to do with units.

    python3 stop_adr_study.py
"""
from __future__ import annotations

import json
import sys
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import (COST_PCT, DATA, NOTIONAL, clustered, load_5m,
                         read_book, session, stop_exit)

ROOT = Path(__file__).resolve().parent
DAILY = DATA / "cache_ext"
RNG = np.random.default_rng(71)
EARLY = dtime(10, 0)
LOOKBACK = 14
KS = (0.5, 0.75, 1.0, 1.5)


def load_daily(symbol: str) -> pd.DataFrame:
    """Cached daily bars: epoch seconds or milliseconds, New York dates."""
    d = json.loads((DAILY / f"1d_{symbol.replace('^', '_')}.json").read_text())
    df = pd.DataFrame(d if isinstance(d, list) else {k: d[k] for k in ("t", "o", "h", "l", "c", "v")})
    unit = "s" if float(df["t"].max()) < 1e11 else "ms"
    df["t"] = pd.to_datetime(df["t"], unit=unit, utc=True).dt.tz_convert("America/New_York")
    df = df.sort_values("t").reset_index(drop=True)
    df["day"] = df.t.dt.date
    return df


def adr14_prior(daily: pd.DataFrame, day) -> float | None:
    """ADR14 in % as known before `day`: 14 sessions strictly before it, then shift."""
    hist = daily[daily.day < day]
    if len(hist) < LOOKBACK:
        return None
    rng = (hist.h.iloc[-LOOKBACK:] - hist.l.iloc[-LOOKBACK:]) / hist.c.iloc[-LOOKBACK:] * 100
    return float(rng.mean())


def main() -> int:
    book = read_book()
    daily_cache: dict[str, pd.DataFrame] = {}
    bar_cache: dict[str, pd.DataFrame] = {}

    rows = []
    missing = 0
    for r in book.itertuples():
        if r.symbol not in daily_cache:
            try:
                daily_cache[r.symbol] = load_daily(r.symbol)
            except FileNotFoundError:
                daily_cache[r.symbol] = pd.DataFrame()
        adr = adr14_prior(daily_cache[r.symbol], r.session) if len(daily_cache[r.symbol]) else None
        if adr is None:
            missing += 1
            continue
        if r.symbol not in bar_cache:
            bar_cache[r.symbol] = load_5m(r.symbol)
        d5 = session(bar_cache[r.symbol], r.session, start=dtime(9, 35))
        if d5.empty:
            missing += 1
            continue

        sign = 1.0 if r.side == "LONG" else -1.0
        entry = float(r.price)
        close_px = float(d5.c.iloc[-1])
        row = {"symbol": r.symbol, "session": r.session, "side": r.side, "entry": entry,
               "adr14": adr, "range_pct": float(r.open_range_pct),
               "ratio": float(r.open_range_pct) / adr, "book_pnl": float(r.pnl),
               "close_px": close_px}
        # Distance-matched control: the range ladder, under this study's seed.
        for tag, mult in (("range1.0", 1.0), ("range1.5", 1.5)):
            sp = mult * float(r.open_range_pct)
            pnl, why = stop_exit(d5, entry, sign, sp, None, close_px)
            row[f"{tag}_close"], row[f"{tag}_why"] = pnl, why
            row[f"{tag}_dist"] = sp
        for k in KS:
            sp = k * adr
            row[f"adr{k}_dist"] = sp
            for tstop, tag in ((None, "close"), (EARLY, "10:00")):
                pnl, why = stop_exit(d5, entry, sign, sp, tstop, close_px)
                row[f"adr{k}_{tag}"] = pnl
                row[f"adr{k}_{tag}_why"] = why
        for tstop, tag in ((None, "close"), (EARLY, "10:00")):
            pnl, _ = stop_exit(d5, entry, sign, None, tstop, close_px)
            row[f"nostop_{tag}"] = pnl
        rows.append(row)

    d = pd.DataFrame(rows)
    out: list[str] = []

    def say(line: str = "") -> None:
        out.append(line)
        print(line, flush=True)

    say(f"book: {len(book)} trades, {book.symbol.nunique()} symbols, "
        f"{book.session.min()}..{book.session.max()}")
    say(f"priced: {len(d)} trades ({missing} dropped for missing ADR or bars)")
    gap = (d.nostop_close + COST_PCT - d.book_pnl).abs()
    say(f"sanity: no-stop close + cost vs book pnl max {gap.max():.2f}pp, "
        f"exact {int((gap < 0.05).sum())}/{len(d)}")

    say()
    say("--- units: what the two ladders are actually measuring ---")
    say(f"  ADR14   median {d.adr14.median():.2f}%   "
        f"quartiles {d.adr14.quantile(.25):.2f} / {d.adr14.quantile(.75):.2f}%   "
        f"range {d.adr14.min():.2f}..{d.adr14.max():.2f}%")
    say(f"  open range median {d.range_pct.median():.2f}%   "
        f"quartiles {d.range_pct.quantile(.25):.2f} / {d.range_pct.quantile(.75):.2f}%")
    say(f"  open range as a fraction of ADR14: median {d.ratio.median():.2f}x, "
        f"quartiles {d.ratio.quantile(.25):.2f} / {d.ratio.quantile(.75):.2f}x, "
        f"corr(range, ADR) {d.range_pct.corr(d.adr14):.2f}")
    say("  implied stop distance (% of entry), median:")
    for k in KS:
        say(f"    {k:4.2f}x ADR  {d[f'adr{k}_dist'].median():5.2f}%")
    for tag, mult in (("range1.0", 1.0), ("range1.5", 1.5)):
        say(f"    {mult:4.1f}x range {d[f'{tag}_dist'].median():5.2f}%")
    eq = float(d.range_pct.median() / d.adr14.median())
    say(f"  a 1.0x-range stop is worth about {eq:.2f}x ADR14 at the median, "
        f"so the distance-matched ADR rung is ~{eq:.2f}x")
    say(f"  ADR14 x 0.5/0.75/1.0/1.5 spans {d['adr0.5_dist'].median():.2f}%.."
        f"{d['adr1.5_dist'].median():.2f}% of entry, i.e. a real distance ladder, "
        f"not a relabelling")

    say()
    say("--- ADR ladder (net of 18 bps + 10 bps stop penalty) ---")
    say(f"{'rule':22s} {'trades':>7s} {'stops':>6s} {'net%':>7s} "
        f"{'95% CI (net)':>20s} {'win%':>6s} {'total net $':>12s}")
    variants = [("no stop, close", "nostop_close", None),
                ("no stop, 10:00", "nostop_10:00", None)]
    for k in KS:
        for tag in ("close", "10:00"):
            variants.append((f"{k:g}x ADR, {tag}", f"adr{k}_{tag}", f"adr{k}_{tag}_why"))
    for tag, mult in (("range1.0", 1.0), ("range1.5", 1.5)):
        variants.append((f"{mult:g}x range, close", f"{tag}_close", f"{tag}_why"))

    for label, col, why in variants:
        v = d[col]
        p, lo, hi = clustered(v, d.session, RNG)
        stopped = int((d[why] == "stop").sum()) if why else 0
        say(f"{label:22s} {len(d):7d} {stopped:6d} {p:7.2f} "
            f"{f'[{lo:+.2f}, {hi:+.2f}]':>20s} {100 * (v > 0).mean():6.1f} "
            f"{v.sum() / 100 * NOTIONAL:12,.0f}")

    say()
    say("--- paired against holding to the close (net, session-clustered) ---")
    for label, col in ([(f"{k:g}x ADR, close", f"adr{k}_close") for k in KS]
                       + [(f"{k:g}x ADR, 10:00", f"adr{k}_10:00") for k in KS]
                       + [("1.0x range, close", "range1.0_close"),
                          ("1.5x range, close", "range1.5_close")]):
        delta = d[col] - d.nostop_close
        p, lo, hi = clustered(delta, d.session, RNG)
        star = "  *" if (lo > 0 or hi < 0) else ""
        say(f"  {label:22s} {p:+.2f}pp  [{lo:+.2f}, {hi:+.2f}]{star}")

    say()
    say("--- what each ADR stop costs and saves ---")
    for k in KS:
        s = d[d[f"adr{k}_close_why"] == "stop"]
        if s.empty:
            continue
        delta = s[f"adr{k}_close"] - s.nostop_close
        say(f"  {k:g}x ADR fired on {len(s)} trades ({100 * len(s) / len(d):.0f}%); "
            f"mean {s[f'adr{k}_close'].mean():+.2f}% vs {s.nostop_close.mean():+.2f}% if held")
        say(f"     of those, {int((s.book_pnl > 0).sum())} would have closed green "
            f"(mean {s.book_pnl.mean():+.2f}%); net effect of stopping "
            f"{delta.sum():+.1f}pp ({delta.sum() / 100 * NOTIONAL:+,.0f} $)")

    say()
    say("--- distance-matched: stops of similar width, different units ---")
    near = min(KS, key=lambda k: abs(k - eq))
    say(f"  {near:g}x ADR (median {d[f'adr{near}_dist'].median():.2f}%) vs "
        f"1.0x range (median {d['range1.0_dist'].median():.2f}%):")
    a = d[f"adr{near}_close"] - d["range1.0_close"]
    p, lo, hi = clustered(a, d.session, RNG)
    say(f"    paired difference per trade {p:+.2f}pp  [{lo:+.2f}, {hi:+.2f}], "
        f"agreement {100 * (a.abs() < 0.01).mean():.0f}% of trades")

    say()
    say("--- by side, at each stop distance (close exit, net) ---")
    for side, g in d.groupby("side"):
        p0, lo0, hi0 = clustered(g.nostop_close, g.session, RNG)
        bits = [f"hold {p0:+.2f}% [{lo0:+.2f}, {hi0:+.2f}]"]
        for k in KS:
            p, lo, hi = clustered(g[f"adr{k}_close"], g.session, RNG)
            bits.append(f"{k:g}xADR {p:+.2f}%")
        say(f"  {side:5s} n={len(g):3d}  " + "  ".join(bits))

    say()
    say("--- verdict inputs ---")
    for tag, pairs in (("ADR ladder", [(f"adr{k}_close", f"adr{k}_close_why") for k in KS]),
                       ("range ladder", [("range1.0_close", "range1.0_why"),
                                         ("range1.5_close", "range1.5_why")])):
        pts = [clustered(d[c], d.session, RNG)[0] for c, _ in pairs]
        stops = [int((d[w] == 'stop').sum()) for _, w in pairs]
        say(f"  {tag:13s} net% {', '.join(f'{p:+.2f}' for p in pts)}   "
            f"spread {max(pts) - min(pts):.2f}pp   stops fired {stops}")
    hold = clustered(d.nostop_close, d.session, RNG)[0]
    sig = []
    for c, _ in [(f"adr{k}_close", None) for k in KS] + [("range1.0_close", None),
                                                         ("range1.5_close", None)]:
        _, lo, hi = clustered(d[c] - d.nostop_close, d.session, RNG)
        if lo > 0 or hi < 0:
            sig.append(c)
    say(f"  holding to close {hold:+.2f}% net; rungs whose paired interval excludes zero: "
        f"{sig if sig else 'none'}")

    (DATA / "stop_adr_study.txt").write_text("\n".join(out) + "\n")
    (DATA / "stop_adr_study_trades.csv").write_text(d.to_csv(index=False))
    print(f"\n-> {DATA / 'stop_adr_study.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

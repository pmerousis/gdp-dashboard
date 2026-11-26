#!/usr/bin/env python3
"""Audit the book's `price` column, then price two alternative entries.

The gap-fill study found that `gap_pct` is quoted at the 09:30 open while `price`
is the 09:35 print. That makes `price` the close of the 09:30-09:35 opening bar,
which is what orb_pnl.py documents ("enter at the close of the 09:30-09:35 bar").
Before testing entry variants, this proves it rather than assuming it, against
data/pm_5m -- the only cache that carries the 09:30 bar (cache_ext starts at 09:35,
pm_hist is pre-market only).

Audit, all on 312 trades:
  * price vs the 09:30 bar's close, and vs the 09:35 bar's open
  * gap_pct vs (09:30 open / prior daily close - 1)
  * bar_pct vs (price / 09:30 open - 1)
  * open_range_pct vs the 09:30 bar's own range under each plausible denominator
  * whether open_range_pct could instead be the 09:35 bar's range, i.e. look-ahead
  * whether price always lies inside the opening bar

Then three entries, same side, same close exit, 18 bps round trip, session-clustered:
  A  09:35 print (the book's entry)             -- must reproduce the book exactly
  B  the 09:40 close (five minutes of patience)
  C  stop through the far side of the opening range -- short breaks the 09:30 bar's
     low, long breaks its high; fill at the level, or at the bar's open when the bar
     opens through it. C only trades the trades that trigger, so it is also compared
     with A restricted to that same subset, which separates selection from entry price.

    python3 entry_study.py
"""
from __future__ import annotations

import json
import sys
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import (COST_PCT, DATA, NOTIONAL, NY, clustered, read_book,
                         stop_exit)

ROOT = Path(__file__).resolve().parent
PM5 = DATA / "pm_5m"
DAILY = DATA / "cache_ext"
RNG = np.random.default_rng(79)
EARLY = dtime(10, 0)
OPEN_BAR = dtime(9, 30)


def load_pm5(symbol: str) -> pd.DataFrame:
    """Rows of 5-minute RTH bars from 09:30 (pm_5m), with vwap and trade count."""
    d = json.loads((PM5 / f"{symbol.replace('^', '_')}.json").read_text())
    rows = d["bars"] if isinstance(d, dict) and "bars" in d else d
    df = pd.DataFrame(rows)
    unit = "s" if float(df["t"].max()) < 1e11 else "ms"
    df["t"] = pd.to_datetime(df["t"], unit=unit, utc=True).dt.tz_convert(NY)
    return df.sort_values("t").reset_index(drop=True)


def prior_close(symbol: str, day) -> float | None:
    d = json.loads((DAILY / f"1d_{symbol.replace('^', '_')}.json").read_text())
    df = pd.DataFrame(d if isinstance(d, list) else {k: d[k] for k in ("t", "o", "h", "l", "c", "v")})
    unit = "s" if float(df["t"].max()) < 1e11 else "ms"
    t = pd.to_datetime(df["t"], unit=unit, utc=True).dt.tz_convert(NY)
    hist = df.assign(day=t.dt.date)[t.dt.date < day]
    return float(hist.c.iloc[-1]) if len(hist) else None


def fill_from(day: pd.DataFrame, entry: float, sign: float,
              time_stop: dtime | None) -> tuple[float, str]:
    """Net % from a given entry price to the close (or a clock exit)."""
    if time_stop is None:
        px, why = float(day.c.iloc[-1]), "close"
    else:
        sel = day[day.t.dt.time < time_stop]
        px, why = (float(sel.c.iloc[-1]), "clock") if len(sel) else (float(day.c.iloc[-1]), "close")
    return sign * (px / entry - 1) * 100 - COST_PCT, why


def main() -> int:
    book = read_book()
    out: list[str] = []

    def say(line: str = "") -> None:
        out.append(line)
        print(line, flush=True)

    rows = []
    dropped = 0
    for r in book.itertuples():
        try:
            m = load_pm5(r.symbol)
        except FileNotFoundError:
            dropped += 1
            continue
        day = m[m.t.dt.date == r.session]
        if day.empty:
            dropped += 1
            continue
        pc = prior_close(r.symbol, r.session)
        ob = day[day.t.dt.time == OPEN_BAR]
        if pc is None or ob.empty:
            dropped += 1
            continue
        ob = ob.iloc[0]
        after = day[day.t.dt.time > OPEN_BAR].reset_index(drop=True)
        if after.empty:
            dropped += 1
            continue

        sign = 1.0 if r.side == "LONG" else -1.0
        price = float(r.price)
        rng_pct = float(r.open_range_pct)
        close_px = float(day.c.iloc[-1])

        row = {"symbol": r.symbol, "session": r.session, "side": r.side,
               "sign": sign, "price": price, "prior_close": pc, "close_px": close_px,
               "book_pnl": float(r.pnl), "gap_pct": float(r.gap_pct),
               "bar_pct": float(r.bar_pct), "open_range_pct": rng_pct,
               "ob_o": float(ob.o), "ob_h": float(ob.h), "ob_l": float(ob.l),
               "ob_c": float(ob.c), "ob_vw": float(ob.vw) if "vw" in ob else np.nan,
               "ob_n": float(ob.n) if "n" in ob else np.nan,
               "b935_o": float(after.o.iloc[0]), "b935_c": float(after.c.iloc[0]),
               "first_after": after.t.iloc[0].time()}
        # A: the book's entry
        row["a_close"], _ = fill_from(day[day.t.dt.time >= dtime(9, 35)], price, sign, None)
        row["a_1000"], _ = fill_from(day[day.t.dt.time >= dtime(9, 35)], price, sign, EARLY)
        # B: the 09:40 close (close of the 09:35 bar)
        e40 = float(after.c.iloc[0])
        row["b_935_40"] = e40
        row["b_close"], _ = fill_from(after.iloc[1:], e40, sign, None) if len(after) > 1 else (np.nan, "")
        row["b_1000"], _ = fill_from(after.iloc[1:], e40, sign, EARLY) if len(after) > 1 else (np.nan, "")
        # C: stop through the far side of the 09:30-09:35 range
        level = float(ob.l) if sign < 0 else float(ob.h)
        row["c_level"] = level
        row["c_dist_pct"] = (level / price - 1) * 100
        filled, c_px, c_time, c_why = False, np.nan, None, "no trigger"
        for b in after.itertuples():
            hit = (b.l <= level) if sign < 0 else (b.h >= level)
            if hit:
                beyond = (b.o <= level) if sign < 0 else (b.o >= level)
                c_px = float(b.o) if beyond else level
                c_time, filled, c_why = b.t.time(), True, "open" if beyond else "level"
                rest = after[after.t >= b.t]
                break
        row["c_filled"], row["c_time"], row["c_why"] = filled, c_time, c_why
        if filled:
            row["c_close"], _ = fill_from(rest.iloc[1:] if len(rest) > 1 else rest, c_px, sign, None)
            row["c_1000"], _ = fill_from(rest.iloc[1:] if len(rest) > 1 else rest, c_px, sign, EARLY)
            row["c_px"] = c_px
            # A restricted to the same trades, from the same 09:35 price.
            row["a_on_c_subset"] = row["a_close"]
        else:
            row["c_close"] = row["c_1000"] = row["a_on_c_subset"] = np.nan
            row["c_px"] = np.nan
        rows.append(row)

    d = pd.DataFrame(rows)
    say(f"book: {len(book)} trades, {book.session.nunique()} sessions, "
        f"{book.session.min()}..{book.session.max()}")
    say(f"priced from data/pm_5m: {len(d)} trades ({dropped} dropped)")

    # ------------------------------------------------------------------ audit
    say()
    say("=== audit: what is `price`? ===")
    eq_c = (d.price - d.ob_c).abs()
    eq_o = (d.price - d.b935_o).abs()
    say(f"  price vs the 09:30 bar's CLOSE:      max diff {eq_c.max():.4f}, "
        f"exact within 1c on {int((eq_c <= 0.01).sum())}/{len(d)}")
    say(f"  price vs the 09:35 bar's OPEN:       max diff {eq_o.max():.4f}, "
        f"exact within 1c on {int((eq_o <= 0.01).sum())}/{len(d)}")
    say(f"  price inside the opening bar [l, h]: "
        f"{int(((d.price >= d.ob_l - 1e-9) & (d.price <= d.ob_h + 1e-9)).sum())}/{len(d)}")
    zero = (d.ob_h - d.ob_l) <= 1e-9
    say(f"  opening bars with zero range: {int(zero.sum())}")
    gp = (d.ob_o / d.prior_close - 1) * 100
    say(f"  book gap_pct vs (09:30 open / prior close - 1): "
        f"max {float((gp - d.gap_pct).abs().max()):.4f}pp, "
        f"median {float((gp - d.gap_pct).abs().median()):.4f}pp")
    bp = (d.price / d.ob_o - 1) * 100
    say(f"  book bar_pct vs (price / 09:30 open - 1):        "
        f"max {float((bp - d.bar_pct).abs().max()):.4f}pp, "
        f"median {float((bp - d.bar_pct).abs().median()):.4f}pp")
    say("  book open_range_pct vs the opening bar's range under each denominator:")
    for name, den in (("open", d.ob_o), ("close (price)", d.ob_c), ("mid", (d.ob_h + d.ob_l) / 2)):
        cand = (d.ob_h - d.ob_l) / den * 100
        say(f"    (h-l)/{name:13s}: max diff {float((cand - d.open_range_pct).abs().max()):.4f}pp, "
            f"exact within 0.01pp on {int(((cand - d.open_range_pct).abs() <= 0.01).sum())}/{len(d)}")
    # Look-ahead test: is open_range_pct actually the POST-entry bar's range?
    # cache_ext starts at 09:35, so only the opening bar's width is in the book;
    # if the width tracked the 09:35 bar instead, the stop ladder would be using
    # prices formed after the entry.
    r935 = (d.b935_o - d.b935_c).abs() / d.b935_o * 100
    say(f"  look-ahead test -- open_range_pct vs the 09:35 bar's move "
        f"(a lower bound on that bar's range): median {d.open_range_pct.median():.2f}% vs "
        f"{r935.median():.2f}%, corr {float(d.open_range_pct.corr(r935)):.2f}, "
        f"identical within 0.01pp on {int(((d.open_range_pct - r935).abs() <= 0.01).sum())}/{len(d)}")

    # ------------------------------------------------------- entry variants
    say()
    say("=== entries: net of 18 bps, close exit ===")
    say(f"{'entry':30s} {'n':>4s} {'net%':>7s} {'95% CI (net)':>20s} {'win%':>6s} "
        f"{'med%':>6s} {'total net $':>12s}")
    for label, col in (("A  09:35 print (book)", "a_close"),
                       ("B  09:40 close", "b_close"),
                       ("C  stop through opening range", "c_close")):
        v = d[col].dropna()
        s = d.loc[v.index]
        p, lo, hi = clustered(v, s.session, RNG)
        say(f"{label:30s} {len(v):4d} {p:7.2f} {f'[{lo:+.2f}, {hi:+.2f}]':>20s} "
            f"{100 * (v > 0).mean():6.1f} {v.median():6.2f} {v.sum() / 100 * NOTIONAL:12,.0f}")

    say()
    say("=== paired ===")
    pairs = [("B - A (same 312 trades)", "b_close", "a_close"),
             ("C - A (triggered subset, different price)",
              "c_close", "a_on_c_subset")]
    for label, x, y in pairs:
        sub = d[[x, y]].dropna()
        delta = sub[x] - sub[y]
        p, lo, hi = clustered(delta, d.loc[sub.index, "session"], RNG)
        star = "  *" if (lo > 0 or hi < 0) else ""
        say(f"  {label:44s} n={len(sub):3d}  {p:+.2f}pp  [{lo:+.2f}, {hi:+.2f}]{star}")

    say()
    say("=== trigger diagnostics (variant C) ===")
    say(f"  trades that never trigger: {int((~d.c_filled).sum())} "
        f"({100 * (~d.c_filled).mean():.0f}%)")
    tr = d[d.c_filled]
    mins = tr.c_time.map(lambda t: t.hour * 60 + t.minute)
    say(f"  triggered {len(tr)}: median at {int(mins.median()) // 60:02d}:"
        f"{int(mins.median()) % 60:02d}, quartiles {int(mins.quantile(.25)) // 60:02d}:"
        f"{int(mins.quantile(.25)) % 60:02d} / {int(mins.quantile(.75)) // 60:02d}:"
        f"{int(mins.quantile(.75)) % 60:02d}")
    say(f"  fill at the level {int((tr.c_why == 'level').sum())}, "
        f"at the bar's open when it opened through {int((tr.c_why == 'open').sum())}")
    say(f"  trigger distance from the 09:35 price: median {tr.c_dist_pct.median():+.2f}% "
        f"(quartiles {tr.c_dist_pct.quantile(.25):+.2f} / {tr.c_dist_pct.quantile(.75):+.2f})")

    say()
    say("=== how much the five minutes cost or paid (B - A, per trade) ===")
    slip = (d.b_935_40 / d.price - 1) * 100
    say(f"  price move 09:35 -> 09:40, against the fade side: "
        f"mean {float((slip * -d.sign).mean()):+.3f}%, median {float((slip * -d.sign).median()):+.3f}%")
    say(f"  the delay moved against us on {int(((slip * -d.sign) > 0).sum())} trades "
        f"({100 * ((slip * -d.sign) > 0).mean():.0f}%), for us on "
        f"{int(((slip * -d.sign) < 0).sum())}")

    say()
    say("=== by side ===")
    for side, g in d.groupby("side"):
        bits = [f"n={len(g):3d}"]
        for label, col in (("A", "a_close"), ("B", "b_close"), ("C", "c_close")):
            v = g[col].dropna()
            p, lo, hi = clustered(v, g.loc[v.index, "session"], RNG)
            bits.append(f"{label} {p:+.2f}% [{lo:+.2f}, {hi:+.2f}] (n={len(v)})")
        say("  " + g.side.iloc[0] + ": " + "   ".join(bits))

    say()
    say("=== where variant C's P&L comes from: selection vs entry price ===")
    gone = d[~d.c_filled]
    kept = d[d.c_filled]
    say(f"  C skips {len(gone)} trades ({100 * len(gone) / len(d):.0f}%). Under the book's entry "
        f"those averaged {gone.a_close.mean():+.2f}% net "
        f"(median {gone.a_close.median():+.2f}%, {100 * (gone.a_close > 0).mean():.0f}% winners), "
        f"so skipping them adds {-gone.a_close.sum() / len(d):+.2f}pp per book trade")
    worse = -((kept.c_px / kept.price - 1) * 100 * -kept.sign).mean()
    say(f"  on the {len(kept)} it keeps, it enters {worse:+.3f}% "
        f"worse on average than the 09:35 print (relative to the trade's side), which costs it "
        f"{-float((kept.c_close - kept.a_on_c_subset).mean()):.2f}pp per trade")
    say(f"  the two effects nearly cancel: A on all trades {clustered(d.a_close, d.session, RNG)[0]:+.2f}%, "
        f"C on its subset {clustered(kept.c_close, kept.session, RNG)[0]:+.2f}%")
    say(f"  untriggered trades by side: "
        + ", ".join(f"{s} {n}" for s, n in gone.side.value_counts().items()))

    say()
    say("=== paired, by side ===")
    for side, g in d.groupby("side"):
        for label, x, y in (("B - A", "b_close", "a_close"),
                            ("C - A (subset)", "c_close", "a_on_c_subset")):
            sub = g[[x, y]].dropna()
            if len(sub) < 5:
                continue
            p, lo, hi = clustered(sub[x] - sub[y], g.loc[sub.index, "session"], RNG)
            star = "  *" if (lo > 0 or hi < 0) else ""
            say(f"  {side:5s} {label:16s} n={len(sub):3d}  {p:+.2f}pp  "
                f"[{lo:+.2f}, {hi:+.2f}]{star}")

    say()
    say("=== 10:00 exit instead of the close ===")
    for label, col in (("A  09:35 print", "a_1000"),
                       ("B  09:40 close", "b_1000"),
                       ("C  opening-range stop", "c_1000")):
        v = d[col].dropna()
        s = d.loc[v.index]
        p, lo, hi = clustered(v, s.session, RNG)
        say(f"  {label:26s} n={len(v):3d}  {p:+.2f}%  [{lo:+.2f}, {hi:+.2f}]  "
            f"win {100 * (v > 0).mean():.1f}%")

    say()
    say("=== checks ===")
    gap = (d.a_close + COST_PCT - d.book_pnl).abs()
    say(f"  A + 18 bps vs book pnl: max {gap.max():.2f}pp, "
        f"exact {int((gap < 0.05).sum())}/{len(d)}")
    say(f"  sides against the gap sign: "
        f"{int((np.sign(d.gap_pct) * -d.sign == 1).sum())}/{len(d)} "
        f"(1 means the trade always fades the gap)")

    (DATA / "entry_study.txt").write_text("\n".join(out) + "\n")
    d.to_csv(DATA / "entry_study_trades.csv", index=False)
    print(f"\n-> {DATA / 'entry_study.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

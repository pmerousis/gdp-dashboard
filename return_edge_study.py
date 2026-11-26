#!/usr/bin/env python3
"""Two-condition entry: opening bar closed away from the fade-side edge, then returned.

PRE-REGISTRATION (fixed before the run, written down here so it cannot move afterwards)

Hypothesis, from extreme_close_study.py's cross-tab: among trades whose opening bar
closed well away from the fade-side extreme, the ones where price later returns to
that edge are profitable, and the ones that never return are the disasters. Entering
only on the return should therefore beat the 09:35 entry on the same subset.

Condition 1 (known at 09:35):  e >= E_MIN, where e = distance from the fade-side
    extreme (low for a short, high for a long) as a fraction of the opening bar's range.
Condition 2 (live, after 09:35): price returns to that edge -- the first bar whose
    low (short) or high (long) reaches the opening bar's low/high. Fill at the edge,
    or at the bar's open when the bar opens through it (the worse of the two, the same
    convention as entry_study.py, so E_MIN=0 must reproduce that study's variant C).

PRIMARY TEST (one cell, this is the one that decides):
    E_MIN = 0.20, delta = 0, exit = close, paired against the 09:35 entry on the
    same subset. Session-clustered interval.

PRE-DECLARED SECONDARY CELLS (each one variation from the primary, 4 tests in total):
    a) E_MIN = 0.30, delta = 0, close
    b) E_MIN = 0.20, delta = 0.25 x ADR14 beyond the edge, close
    c) E_MIN = 0.20, delta = 0, 10:00 exit

DECISION RULE: with 4 tests the family-wise 5% threshold is |t| ~ 2.50 (Bonferroni
1.25% two-sided). A cell counts only if its clustered interval excludes zero AND its
|t| clears 2.50. Anything else is reported as not established, whatever its mean.

WHAT THIS IS NOT: an out-of-sample test. The hypothesis was read off these same 312
trades, so pre-registering the thresholds prevents threshold-shopping but not
sample-fitting. Treat a positive result as "worth testing on new sessions", nothing more.

    python3 return_edge_study.py
"""
from __future__ import annotations

import json
import sys
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import (COST_PCT, DATA, NOTIONAL, NY, clustered, load_5m,
                         read_book, session)

ROOT = Path(__file__).resolve().parent
PM5 = DATA / "pm_5m"
DAILY = DATA / "cache_ext"
RNG = np.random.default_rng(89)
EARLY = dtime(10, 0)
OPEN_BAR = dtime(9, 30)
PRIMARY_E = 0.20
SECONDARY_E = 0.30
DELTA_ADR = 0.25
TESTS = 4
T_CRIT = 2.50


def load_pm5(symbol: str) -> pd.DataFrame:
    d = json.loads((PM5 / f"{symbol.replace('^', '_')}.json").read_text())
    rows = d["bars"] if isinstance(d, dict) and "bars" in d else d
    df = pd.DataFrame(rows)
    unit = "s" if float(df["t"].max()) < 1e11 else "ms"
    df["t"] = pd.to_datetime(df["t"], unit=unit, utc=True).dt.tz_convert(NY)
    return df.sort_values("t").reset_index(drop=True)


def adr14_prior(symbol: str, day) -> float | None:
    p = DAILY / f"1d_{symbol.replace('^', '_')}.json"
    if not p.exists():
        return None
    d = json.loads(p.read_text())
    df = pd.DataFrame(d if isinstance(d, list) else {k: d[k] for k in ("t", "o", "h", "l", "c", "v")})
    unit = "s" if float(df["t"].max()) < 1e11 else "ms"
    t = pd.to_datetime(df["t"], unit=unit, utc=True).dt.tz_convert(NY)
    hist = df.assign(day=t.dt.date)[t.dt.date < day]
    if len(hist) < 14:
        return None
    h = hist.iloc[-14:]
    return float(((h.h - h.l) / h.c * 100).mean())


def t_approx(mean: float, lo: float, hi: float) -> float:
    se = (hi - lo) / (2 * 1.96)
    return mean / se if se > 0 else float("nan")


def main() -> int:
    book = read_book()
    out: list[str] = []

    def say(line: str = "") -> None:
        out.append(line)
        print(line, flush=True)

    rows, dropped = [], 0
    for r in book.itertuples():
        try:
            m = load_pm5(r.symbol)
        except FileNotFoundError:
            dropped += 1
            continue
        day = m[m.t.dt.date == r.session]
        ob = day[day.t.dt.time == OPEN_BAR]
        after = day[day.t.dt.time > OPEN_BAR].reset_index(drop=True)
        if ob.empty or after.empty:
            dropped += 1
            continue
        ob = ob.iloc[0]
        sign = 1.0 if r.side == "LONG" else -1.0
        entry = float(r.price)
        hi, lo = float(ob.h), float(ob.l)
        rng = hi - lo
        e = ((entry - lo) / rng) if sign < 0 else ((hi - entry) / rng)
        level = lo if sign < 0 else hi
        close_px = float(day.c.iloc[-1])
        adr = adr14_prior(r.symbol, r.session)

        row = {"symbol": r.symbol, "session": r.session, "side": r.side, "sign": sign,
               "entry": entry, "e": e, "level": level, "adr14": adr,
               "a_close": sign * (close_px / entry - 1) * 100 - COST_PCT,
               "a_1000": sign * (float(day[day.t.dt.time < EARLY].c.iloc[-1]) / entry - 1) * 100 - COST_PCT
                         if len(day[day.t.dt.time < EARLY]) else np.nan}

        for tag, dmult in (("d0", 0.0), ("dadr", DELTA_ADR)):
            trig = level * (1 - sign * dmult * (adr or 0) / 100)
            row[f"lvl_{tag}"] = trig
            filled, px, when = False, np.nan, None
            for b in after.itertuples():
                hit = (b.l <= trig) if sign < 0 else (b.h >= trig)
                if hit:
                    beyond = (b.o <= trig) if sign < 0 else (b.o >= trig)
                    px = float(b.o) if beyond else trig
                    when, filled = b.t.time(), True
                    rest = after[after.t >= b.t]
                    break
            row[f"filled_{tag}"] = filled
            row[f"t_{tag}"] = when
            if filled:
                tail = rest.iloc[1:] if len(rest) > 1 else rest
                last = tail if len(tail) else rest
                row[f"px_{tag}"] = px
                row[f"net_{tag}_close"] = sign * (float(last.c.iloc[-1]) / px - 1) * 100 - COST_PCT
                sel = rest[rest.t.dt.time < EARLY]
                row[f"net_{tag}_1000"] = (sign * (float(sel.c.iloc[-1]) / px - 1) * 100 - COST_PCT
                                          if len(sel) else np.nan)
            else:
                row[f"px_{tag}"] = np.nan
                row[f"net_{tag}_close"] = np.nan
                row[f"net_{tag}_1000"] = np.nan
        rows.append(row)

    d = pd.DataFrame(rows)
    say(f"book: {len(book)} trades, {book.session.nunique()} sessions ({dropped} dropped)")
    say(f"pre-registered: PRIMARY e>={PRIMARY_E}, delta=0, close exit. "
        f"Secondary: e>={SECONDARY_E}; delta={DELTA_ADR}xADR; 10:00 exit. "
        f"{TESTS} tests, |t| threshold {T_CRIT:.2f}.")

    # validation: e_min=0 with delta=0 must reproduce entry_study's variant C
    allt = d[d.filled_d0]
    p_all, l_all, h_all = clustered(allt.net_d0_close, allt.session, RNG)
    say()
    say(f"validation: delta=0 ignoring e -> n={len(allt)}, net {p_all:+.2f}% "
        f"[{l_all:+.2f}, {h_all:+.2f}]  (entry_study's variant C was n=264, +0.20%)")
    say(f"            same subset at the 09:35 entry: "
        f"{clustered(allt.a_close, allt.session, RNG)[0]:+.2f}%")

    def cell(label, e_min, tag, col, primary=False):
        kick = d[d.e >= e_min]                      # condition 1
        tr = kick[kick[f"filled_{tag}"]].dropna(subset=[col])   # condition 2
        if len(tr) < 10:
            say(f"  {label:38s} n={len(tr):3d} -- too few, not reported")
            return
        p, lo, hi = clustered(tr[col], tr.session, RNG)
        t = t_approx(p, lo, hi)
        dp, dlo, dhi = clustered(tr[col] - tr.a_close, tr.session, RNG)
        if len(tr) < len(kick[kick[f"filled_{tag}"]]):
            label = f"{label} (n by clock)"
        dt_ = t_approx(dp, dlo, dhi)
        ok = (lo > 0 or hi < 0) and abs(t) >= T_CRIT and (dlo > 0 or dhi < 0)
        mark = "PASS" if ok else "fail"
        say(f"  {label:38s} n={len(tr):3d}  net {p:+.2f}% [{lo:+.2f}, {hi:+.2f}] t={t:+.2f}  "
            f"vs 09:35 {dp:+.2f}pp [{dlo:+.2f}, {dhi:+.2f}] t={dt_:+.2f}  {mark}")

    say()
    say("--- pre-registered cells (paired against the 09:35 entry on the same trades) ---")
    cell(f"PRIMARY e>={PRIMARY_E}, delta=0, close", PRIMARY_E, "d0", "net_d0_close", True)
    cell(f"e>={SECONDARY_E}, delta=0, close", SECONDARY_E, "d0", "net_d0_close")
    cell(f"e>={PRIMARY_E}, delta=0.25xADR, close", PRIMARY_E, "dadr", "net_dadr_close")
    cell(f"e>={PRIMARY_E}, delta=0, 10:00", PRIMARY_E, "d0", "net_d0_1000")

    say()
    say("--- the primary cell in detail ---")
    kick = d[d.e >= PRIMARY_E]
    tr = kick[kick.filled_d0]
    no_ret = kick[~kick.filled_d0]
    low_e = d[d.e < PRIMARY_E]
    say(f"  e >= {PRIMARY_E}: {len(kick)} trades; {len(tr)} returned to the edge, "
        f"{len(no_ret)} never did; {len(low_e)} excluded by condition 1")
    say(f"  the ones condition 2 removes would have made {no_ret.a_close.mean():+.2f}% at "
        f"the 09:35 entry ({100 * (no_ret.a_close > 0).mean():.0f}% winners)")
    say(f"  the ones condition 1 removes made {low_e.a_close.mean():+.2f}%")
    say(f"  entry price vs the 09:35 print: "
        f"{-float((tr.px_d0 / tr.entry - 1).mul(-tr.sign).mean() * 100):+.3f}% worse on average")
    mins = tr.t_d0.map(lambda t: t.hour * 60 + t.minute)
    say(f"  entry time: median {int(mins.median()) // 60:02d}:{int(mins.median()) % 60:02d}, "
        f"quartiles {int(mins.quantile(.25)) // 60:02d}:{int(mins.quantile(.25)) % 60:02d} / "
        f"{int(mins.quantile(.75)) // 60:02d}:{int(mins.quantile(.75)) % 60:02d}")
    say(f"  win {100 * (tr.net_d0_close > 0).mean():.1f}%, median {tr.net_d0_close.median():+.2f}%, "
        f"total {tr.net_d0_close.sum() / 100 * NOTIONAL:+,.0f} $")
    say(f"  book-wide if adopted: {tr.net_d0_close.sum() / len(d) / 100 * NOTIONAL:+,.0f} $ per "
        f"book trade vs {d.a_close.sum() / len(d) / 100 * NOTIONAL:+,.0f} $ for trading all of them")
    say(f"  share of the book's gross P&L retained: "
        f"{100 * tr.net_d0_close.sum() / d.a_close.sum():.0f}% from "
        f"{100 * len(tr) / len(d):.0f}% of the trades")

    say()
    say("--- sensitivity, not tests (read as shape only) ---")
    for e_min in (0.0, 0.10, 0.20, 0.30, 0.40):
        kick = d[d.e >= e_min]
        trs = kick[kick.filled_d0]
        if len(trs) < 10:
            continue
        p, lo, hi = clustered(trs.net_d0_close, trs.session, RNG)
        dp, dlo, dhi = clustered(trs.net_d0_close - trs.a_close, trs.session, RNG)
        say(f"  e>={e_min:.2f}: n={len(trs):3d}  net {p:+.2f}% [{lo:+.2f}, {hi:+.2f}]  "
            f"vs 09:35 {dp:+.2f}pp [{dlo:+.2f}, {dhi:+.2f}]")
    say("  condition 1 alone, at the 09:35 entry (no waiting):")
    for e_min in (0.10, 0.20, 0.30):
        kick = d[d.e >= e_min]
        p, lo, hi = clustered(kick.a_close, kick.session, RNG)
        say(f"    e>={e_min:.2f}: n={len(kick):3d}  {p:+.2f}% [{lo:+.2f}, {hi:+.2f}]  "
            f"(all trades {clustered(d.a_close, d.session, RNG)[0]:+.2f}%)")

    say()
    say("--- by side, primary cell ---")
    for side, g in tr.groupby("side"):
        p, lo, hi = clustered(g.net_d0_close, g.session, RNG)
        dp, dlo, dhi = clustered(g.net_d0_close - g.a_close, g.session, RNG)
        say(f"  {side:5s} n={len(g):3d}  net {p:+.2f}% [{lo:+.2f}, {hi:+.2f}]  "
            f"vs 09:35 {dp:+.2f}pp [{dlo:+.2f}, {dhi:+.2f}]")

    say()
    say("--- multiplicity ledger ---")
    say(f"  pre-registered cells tested: {TESTS}; threshold |t| >= {T_CRIT:.2f}")
    say(f"  conditioning searches this hypothesis already survived: the extreme-close "
        f"study (19 cells) plus this one")
    say(f"  sessions: {d.session.nunique()}, trades: {len(d)} -- one regime, in-sample")

    (DATA / "return_edge_study.txt").write_text("\n".join(out) + "\n")
    d.to_csv(DATA / "return_edge_study_trades.csv", index=False)
    print(f"\n-> {DATA / 'return_edge_study.txt'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

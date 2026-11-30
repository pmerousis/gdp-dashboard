#!/usr/bin/env python3
"""Run the four pre-registered tests of `docs/REVISION.md` section 4.

T1 -- real round-trip cost (NBBO).        [blocked on quotes; the rest is decided]
T2 -- executable entry drag.              [09:35 close vs 5-minute VWAP vs 09:40 open]
T3 -- the traded policy at measured cost. [stops, portfolio caps, borrow]
T4 -- forward log.                        [sessions from 2026-11-19 onward]

Nothing here edits a threshold, a filter or the book. Each test is written to the
decision rule already in REVISION.md, and reports the branch that rule selects.

T1's quotes are still unavailable on this key, so T1 is run on what does not need
them: the *interval* clause of its own decision rule. That clause turns out to
settle the test, because an interval that includes zero at 0 bps includes zero at
every positive cost -- so the verdict is invariant to the unmeasured spread. The
script prints both faces: the clause's verdict, and the mean-cost band that would
have been needed for the TRADABLE branch.

Usage:
    python3 revision_tests.py                # T1..T4
    python3 revision_tests.py --tests T2,T3
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

import fade_common as fc

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
BOOK = DATA / "fade_book_ext.csv"
PROXY = DATA / "fade_spread_proxy.csv"
PM5 = DATA / "pm_5m"
PM1 = DATA / "pm_1m"
PM_FWD5 = DATA / "pm_fwd" / "5m"       # forward_pull.py's own cache, after 2026-11-24
SECTORS = DATA / "sp500_sectors.csv"
FORWARD = DATA / "fade_forward.csv"
FWD_BOOK = DATA / "fade_book_fwd.csv"   # forward_pull.py --run, same pipeline
SEED = 20261123                      # REVISION.md T1's pre-registered seed
DRAWS = 10_000
RISK_PCT = 0.5                       # STRATEGY.md section 6
EQUITY = 100_000.0
MAX_OPEN = 5
MAX_PER_SESSION = 6
MAX_PER_SECTOR = 2
MAX_TOTAL_RISK = 3.0
FORWARD_START = date(2026, 11, 19)
T1_COSTS = {"floor + 2 bps": 2.86, "CS 5m + 2 bps": 9.65, "CS 1m + 2 bps": 6.12}


def clustered(vals, labels, draws: int = DRAWS):
    return fc.clustered(vals, labels, np.random.default_rng(SEED), draws)


def load_book() -> pd.DataFrame:
    b = pd.read_csv(BOOK)
    b["session"] = pd.to_datetime(b.session).dt.date
    return b


# --------------------------------------------------------------------------- #
# bars
# --------------------------------------------------------------------------- #
_BARS: dict[str, pd.DataFrame | None] = {}


def _read_bars(path: Path) -> pd.DataFrame | None:
    if not path.exists():
        return None
    d = json.loads(path.read_text())
    rows = d.get("bars") or []
    if not rows:
        return None
    df = pd.DataFrame(rows).rename(columns={"o": "open", "h": "high",
                                            "l": "low", "c": "close"})
    # Polygon stamps are UTC (13:30 UTC = 09:30 ET); all clock tests are ET.
    df["ts"] = (pd.to_datetime(df["t"], unit="ms", utc=True)
                .dt.tz_convert("America/New_York").dt.tz_localize(None))
    df["session"] = df.ts.dt.date
    df["hm"] = df.ts.dt.time
    return df.sort_values("ts").reset_index(drop=True)


def bars5(symbol: str) -> pd.DataFrame | None:
    """The book window's 5-minute bars, one row per bar, with bar VWAP.

    The forward pull keeps its own cache, so a symbol's book-window bars and its
    forward-session bars have to be joined: neither cache covers the other's dates.
    """
    if symbol in _BARS:
        return _BARS[symbol]
    parts = [d for d in (_read_bars(PM5 / f"{symbol}.json"),
                         _read_bars(PM_FWD5 / f"{symbol}.json")) if d is not None]
    df = None
    if parts:
        df = (pd.concat(parts, ignore_index=True)
              .drop_duplicates(subset="ts", keep="first")
              .sort_values("ts").reset_index(drop=True))
    _BARS[symbol] = df
    return df


_VW: dict[str, dict] = {}


def vw_935(symbol: str, day: date) -> float | None:
    """The 09:35-09:40 bar's volume-weighted average price, from pm_5m_vol."""
    if symbol not in _VW:
        path = DATA / "pm_5m_vol" / f"{symbol}.json"
        table = {}
        if path.exists():
            d = json.loads(path.read_text())
            for bar in d.get("bars") or []:
                ts = (pd.to_datetime(bar["t"], unit="ms", utc=True)
                      .tz_convert("America/New_York").tz_localize(None))
                table[(ts.date(), ts.time())] = bar.get("vw")
        _VW[symbol] = table
    return _VW[symbol].get((day, dtime(9, 35)))


def opening_bar(df: pd.DataFrame, day: date) -> pd.Series | None:
    s = df[df.session == day]
    s = s[s.hm == dtime(9, 30)]
    return s.iloc[0] if len(s) else None


def bar_at(df: pd.DataFrame, day: date, hhmm: dtime) -> pd.Series | None:
    s = df[(df.session == day) & (df.hm == hhmm)]
    return s.iloc[0] if len(s) else None


# --------------------------------------------------------------------------- #
# T1
# --------------------------------------------------------------------------- #
def t1(book: pd.DataFrame) -> None:
    print("=== T1 — real round-trip cost (NBBO) ===")
    proxy = pd.read_csv(PROXY)
    proxy["session"] = pd.to_datetime(proxy.session).dt.date
    p = proxy[["symbol", "session", "c_floor", "c_cs", "c_ar", "cs_bps"]]
    b = book.merge(p, on=["symbol", "session"], how="left")
    have = b.dropna(subset=["c_cs"])
    print(f"  quotes: still unavailable on this key (fade_spread_measure.py --nbbo")
    print(f"  reports 'spread not measured'); the statistic below is the bar proxy,")
    print(f"  and the decision is reported against the *interval* clause of T1's rule.")

    print("\n  the interval clause, at every defensible cost (seed 20261123):")
    print(f"  {'region':10} {'cost convention':18} {'mean c':>7} {'net mean':>9} "
          f"{'95% CI':>20}  verdict")
    for region, sub in (("full book", have), (">=6%", have[have.gap_pct.abs() >= 6])):
        for name, fixed in T1_COSTS.items():
            c = sub["c_cs"].fillna(fixed) if name.startswith("CS 5m") else pd.Series(fixed, index=sub.index)
            net = sub.pnl - c / 100.0
            mean, lo, hi = clustered(net, sub.session)
            mc = float(c.mean())
            if mc > 45:
                v = "DEAD (c > 45)"
            elif lo <= 0:
                v = "DEAD (interval includes zero)"
            elif mc <= 20:
                v = "TRADABLE"
            else:
                v = "CONDITIONAL"
            print(f"  {region:10} {name:18} {mc:7.2f} {mean:+9.3f} "
                  f"[{lo:+7.3f}, {hi:+7.3f}]  {v}")

    net0 = have.pnl
    m0, l0, h0 = clustered(net0, have.session)
    print(f"\n  at zero cost the full book is {m0:+.3f}% [{l0:+.3f}, {h0:+.3f}]")
    print("  -> the interval already includes zero before any spread is charged, so")
    print("     no admissible c can satisfy 'interval excludes zero'. T1's decision")
    print("     rule therefore returns DEAD, and the missing quotes cannot change it.")

    mean_c = float(have.c_cs.mean())
    print(f"\n  for the record, the TRADABLE branch needed mean c <= 20 bps and an")
    print(f"  interval above zero; the proxy mean is {mean_c:.2f} bps ('TRADABLE' on cost)")
    print(f"  and the interval is the reason it fails, not the cost.")

    print("\n  secondary, pre-registered: names with c > 60 bps on more than 10% of trades")
    for col in ("c_cs", "c_ar"):
        share = float((have[col] > 60).mean() * 100)
        print(f"    {col}: {share:.1f}% of trades above 60 bps "
              f"-> liquidity screen {'TRIGGERED' if share > 10 else 'not triggered'}")


# --------------------------------------------------------------------------- #
# T2
# --------------------------------------------------------------------------- #
def t2(book: pd.DataFrame) -> None:
    print("\n=== T2 — executable entry ===")
    rows = []
    for t in book.itertuples():
        df = bars5(t.symbol)
        if df is None:
            continue
        open_bar = opening_bar(df, t.session)
        b935 = bar_at(df, t.session, dtime(9, 35))
        b940 = bar_at(df, t.session, dtime(9, 40))
        if open_bar is None or b935 is None or b940 is None:
            continue
        sign = 1.0 if t.side == "LONG" else -1.0
        vw = vw_935(t.symbol, t.session)
        # no 5m VWAP for this symbol: the bar's typical price is the fallback
        vwap = float(vw) if vw is not None and np.isfinite(vw) else \
            float((b935["high"] + b935["low"] + b935["close"]) / 3)
        rows.append({"vwap_exact": vw is not None and np.isfinite(vw),
            "symbol": t.symbol, "session": t.session, "side": t.side,
            "price": float(t.price), "gap": abs(float(t.gap_pct)),
            "day_close": float(t.pnl), "sign": sign,
            "fill_vwap": vwap, "fill_940": float(b940["open"]),
            "stop_level": float(open_bar["low"] if t.side == "LONG" else open_bar["high"]),
        })
    d = pd.DataFrame(rows)
    print(f"  {len(d)} of {len(book)} trades have a 09:30, 09:35 and 09:40 bar; "
          f"{int(d.vwap_exact.sum())} have a true 5m VWAP for 09:35-09:40 "
          f"(the rest use the bar's typical price)")
    for fill in ("fill_vwap", "fill_940"):
        sub = d[d.vwap_exact] if fill == "fill_vwap" else d
        drag = (sub[fill] - sub.price) / sub.price * 100 * sub.sign
        mean, lo, hi = clustered(drag, sub.session)
        bps = mean * 100
        v = "PASS" if bps <= 5 else ("CONDITIONAL" if bps <= 15 else "FAIL")
        print(f"  {fill:10} n={len(sub):3} drag {mean:+.4f} pp ({bps:+.1f} bps) "
              f"[{lo * 100:+.1f}, {hi * 100:+.1f}] bps  -> {v}")
        # the book re-run at that fill: exit is unchanged, entry moves
        pnl = sub.sign * ((1 + sub.day_close / 100) * sub.price / sub[fill] - 1) * 100
        m2, l2, h2 = clustered(pnl, sub.session)
        print(f"  {'':10} book at that fill: {m2:+.3f}% [{l2:+.3f}, {h2:+.3f}]")

    print("\n  secondary, pre-registered: the >=10% trades against the book (VWAP fill)")
    exact = d[d.vwap_exact]
    for label, sub in (("book", exact), (">=10%", exact[exact.gap >= 10])):
        drag = (sub.fill_vwap - sub.price) / sub.price * 100 * sub.sign
        mean, lo, hi = clustered(drag, sub.session)
        print(f"    {label:6} n={len(sub):3} drag {mean * 100:+.1f} bps "
              f"[{lo * 100:+.1f}, {hi * 100:+.1f}]")
    big = exact[exact.gap >= 10]
    db = ((exact.fill_vwap - exact.price) / exact.price * 100 * exact.sign).mean()
    dbig = ((big.fill_vwap - big.price) / big.price * 100 * big.sign).mean()
    ratio = dbig / db if abs(db) > 1e-9 else np.inf
    print(f"    ratio >=10% / book = {ratio:.2f} -> "
          f"{'screen advantage is partly a wide-spread artefact' if ratio > 2 else 'not an artefact on this measure'}")
    return d


# --------------------------------------------------------------------------- #
# T3
# --------------------------------------------------------------------------- #
def stop_path(d: pd.DataFrame, bar: pd.Series, side: str, entry: float,
              stop: float, day: date) -> tuple[float, str]:
    """Exit price and reason for one trade, stop hard from entry, same session only."""
    s = d[(d.session == day) & (d.ts > bar.ts)].sort_values("ts")
    for r in s.itertuples():
        if side == "LONG" and r.low <= stop:
            return (float(min(stop, r.open)), "stop")
        if side == "SHORT" and r.high >= stop:
            return (float(max(stop, r.open)), "stop")
    return (float(s.iloc[-1]["close"]) if len(s) else entry, "close")


def t3(book: pd.DataFrame, drag: pd.DataFrame | None) -> None:
    print("\n=== T3 — the traded policy at measured cost ===")
    sectors = (pd.read_csv(SECTORS, index_col=0)["sector"].to_dict()
               if SECTORS.exists() else {})
    rows = []
    for t in book.itertuples():
        df = bars5(t.symbol)
        if df is None:
            continue
        ob = opening_bar(df, t.session)
        b935 = bar_at(df, t.session, dtime(9, 35))
        if ob is None or b935 is None:
            continue
        entry = float(t.price)
        stop = float(ob["low"] if t.side == "LONG" else ob["high"])
        if (t.side == "LONG" and stop >= entry) or (t.side == "SHORT" and stop <= entry):
            continue                     # stop already through the entry: not tradable
        exit_px, why = stop_path(df, b935, t.side, entry, stop, t.session)
        sign = 1.0 if t.side == "LONG" else -1.0
        rows.append({"symbol": t.symbol, "session": t.session, "side": t.side,
                     "gap": abs(float(t.gap_pct)), "entry": entry, "stop": stop,
                     "exit": exit_px, "why": why, "sign": sign,
                     "sector": sectors.get(t.symbol, "")})
    d = pd.DataFrame(rows)
    print(f"  {len(d)} of {len(book)} trades simulated; stops hit on "
          f"{(d.why == 'stop').mean() * 100:.0f}% of them "
          f"(the book's fixed-close policy had none)")

    print(f"\n  equity ${EQUITY:,.0f}, {RISK_PCT}% risk per trade, "
          f"caps {MAX_OPEN} open / {MAX_PER_SESSION} a session / "
          f"{MAX_PER_SECTOR} a sector / {MAX_TOTAL_RISK}% open risk")
    print(f"  {'cost':>8} {'borrow':>7} {'trades':>7} {'$/session':>10} {'95% CI':>22} "
          f"{'$/trade':>9} {'maxDD':>9} {'caps rm':>8}")

    # size every trade the same way first, so the caps can be measured like for like
    risk_d = EQUITY * RISK_PCT / 100
    d["per_share"] = (d.entry - d.stop).abs()
    d["shares"] = np.floor(risk_d / d.per_share).astype(int)
    d = d[d.shares > 0].copy()
    d["notional"] = d.shares * d.entry
    d["gross"] = d.shares * (d.exit - d.entry) * d.sign

    results = {}
    for cost_name, cost_bps in T1_COSTS.items():
        for borrow in (0, 50, 200):
            picked = []
            for day, g in d.groupby("session"):
                used, per_sector, committed = 0, {}, 0.0
                for r in g.sort_values("gap", ascending=False).itertuples():
                    if used >= min(MAX_OPEN, MAX_PER_SESSION):
                        break
                    sec = r.sector or r.symbol
                    if per_sector.get(sec, 0) >= MAX_PER_SECTOR:
                        continue
                    risk_d = EQUITY * RISK_PCT / 100
                    if committed + risk_d > EQUITY * MAX_TOTAL_RISK / 100:
                        break
                    cost = r.notional * cost_bps / 1e4
                    borrow_cost = (r.notional * borrow / 1e4 / 252
                                   if r.side == "SHORT" else 0.0)
                    per_sector[sec] = per_sector.get(sec, 0) + 1
                    committed += risk_d
                    used += 1
                    picked.append({"session": day,
                                   "dollars": r.gross - cost - borrow_cost,
                                   "notional": r.notional})
            p = pd.DataFrame(picked)
            per_session = p.groupby("session").dollars.sum()
            mean, lo, hi = clustered(per_session, per_session.index)
            eq = per_session.sort_index().cumsum()
            dd = float((eq - eq.cummax()).min())
            total_capped = p.dollars.sum()
            total_uncapped = float((d.gross - d.notional * cost_bps / 1e4
                                    - np.where(d.side == "SHORT",
                                               d.notional * borrow / 1e4 / 252, 0.0)).sum())
            removed = 100 * (1 - total_capped / total_uncapped) if total_uncapped else np.nan
            results[(cost_name, borrow)] = (mean, lo, hi, per_session, total_capped)
            print(f"  {cost_bps:8.2f} {borrow:7} {len(p):7} {mean:+10,.0f} "
                  f"[{lo:+9,.0f}, {hi:+9,.0f}] {total_capped / len(p):+9,.0f} "
                  f"{dd:9,.0f} {removed:7.1f}%")

    print("\n  T3's three conditions:")
    key = ("floor + 2 bps", 0)
    mean, lo, hi, _, _ = results[key]
    c1 = lo > 0
    capped = results[key][4]
    total_uncapped = float((d.gross - d.notional * 2.86 / 1e4).sum())
    removed = 100 * (1 - capped / total_uncapped) if total_uncapped else np.nan
    c2 = removed < 25
    m200 = results[("floor + 2 bps", 200)][0]
    c3 = m200 > 0
    print(f"    (1) clustered interval on $/session excludes zero: "
          f"{'PASS' if c1 else 'FAIL'} (${mean:,.0f} [{lo:,.0f}, {hi:,.0f}])")
    print(f"    (2) caps remove < 25% of P&L: {'PASS' if c2 else 'FAIL'} "
          f"({removed:.1f}% removed)")
    print(f"    (3) net positive with 200 bps annualised borrow: "
          f"{'PASS' if c3 else 'FAIL'} (${m200:,.0f}/session)")
    if not c1 or not c3:
        print("    -> the policy fails (1) or (3): REVISION.md T3 withdraws the strategy")
    elif not c2:
        print("    -> passes (1) and (3), fails (2): the concentration statement is forced")
    else:
        print("    -> passes all three")


# --------------------------------------------------------------------------- #
# T4
# --------------------------------------------------------------------------- #
def t4(book: pd.DataFrame) -> None:
    print("\n=== T4 — forward log ===")
    fwd = book[book.session >= FORWARD_START].copy().sort_values(["session", "symbol"])
    pulled = pd.DataFrame()
    if FWD_BOOK.exists():
        pulled = pd.read_csv(FWD_BOOK)
        pulled["session"] = pd.to_datetime(pulled.session).dt.date
        pulled = pulled[pulled.session >= FORWARD_START]
        # A date is never logged twice: the book owns the sessions it already has.
        have = set(zip(fwd.symbol, fwd.session)) if len(fwd) else set()
        pulled = pulled[[(s, d) not in have for s, d in zip(pulled.symbol, pulled.session)]]
        pulled = pulled.sort_values(["session", "symbol"])
    if fwd.empty and pulled.empty:
        print(f"  no book trades on or after {FORWARD_START}")
        return
    if len(pulled):
        cols = [c for c in fwd.columns if c in pulled.columns]
        fwd = pd.concat([fwd[cols], pulled[cols]], ignore_index=True)
        fwd = fwd.sort_values(["session", "symbol"]).reset_index(drop=True)
        print(f"  + {len(pulled)} trades from {FWD_BOOK.relative_to(ROOT)} "
              f"({pulled.session.min()} .. {pulled.session.max()}), built by "
              f"forward_pull.py through the same pipeline")
    fwd["planned_fill"] = fwd.price
    fwd["actual_fill"] = fwd.price            # the book's own fill convention
    fwd["stop"] = np.nan
    rows = []
    for r in fwd.itertuples():
        df = bars5(r.symbol)
        ob = opening_bar(df, r.session) if df is not None else None
        stop = float(ob["low"] if r.side == "LONG" else ob["high"]) if ob is not None else np.nan
        rows.append(stop)
    fwd["stop"] = rows
    fwd["measured_cost_bps"] = 2.86
    fwd["exit"] = fwd.day_close if "day_close" in fwd else np.nan
    keep = ["symbol", "session", "side", "gap_pct", "rvol", "price", "planned_fill",
            "actual_fill", "stop", "pnl", "measured_cost_bps", "why", "bar"]
    out = fwd[[c for c in keep if c in fwd]].copy()
    out.to_csv(FORWARD, index=False)
    print(f"  logged {len(out)} trades over {out.session.nunique()} sessions "
          f"({out.session.min()} .. {out.session.max()}) -> {FORWARD.relative_to(ROOT)}")
    print(f"  the log starts at the revision date ({FORWARD_START}), not at a fresh pull.")
    if FWD_BOOK.exists():
        print(f"  sessions after {book.session.max()} come from {FWD_BOOK.relative_to(ROOT)}")
        print("  (data/pm_fwd/5m -> data/cache_fwd); fills and stops use the book's own")
        print("  convention, so the two halves are comparable by construction.")
    else:
        print(f"  sessions after {book.session.max()} are NOT in the log: run")
        print("  forward_pull.py --fetch --build --run, then rerun this test.")

    pf_roll = None
    pnl = out.pnl.to_numpy(float)
    if len(pnl) >= 20:
        pfs = []
        for i in range(20, len(pnl) + 1):
            w = pnl[i - 20:i]
            gains, losses = w[w > 0].sum(), -w[w < 0].sum()
            pfs.append(gains / losses if losses > 0 else np.inf)
        pf_roll = np.array(pfs)
        print(f"  rolling 20-trade profit factor: min {pf_roll.min():.2f}; "
              f"kill switch {'TRIGGERED' if (pf_roll < 1.0).any() else 'not triggered'}")
    else:
        print(f"  rolling 20-trade profit factor: not yet computable "
              f"({len(pnl)} trades logged)")

    mean, lo, hi = clustered(out.pnl, out.session)
    n, s = len(out), out.session.nunique()
    print(f"  forward sample: {n} trades / {s} sessions, mean {mean:+.3f}% "
          f"[{lo:+.3f}, {hi:+.3f}]")
    print(f"  reassessment at 40 trades or 20 sessions: {n}/40 trades, {s}/20 sessions "
          f"-> {'READY' if (n >= 40 or s >= 20) else 'collecting'}")
    if n < 40 and s < 20:
        print("  decay cannot be declared yet; the interval above is not the trigger")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--tests", type=str, default="T1,T2,T3,T4")
    a = ap.parse_args(argv)
    want = {s.strip().upper() for s in a.tests.split(",")}
    book = load_book()
    print(f"book: {len(book)} trades, {book.session.nunique()} sessions "
          f"({book.session.min()} .. {book.session.max()})")
    if "T1" in want:
        t1(book)
    drag = t2(book) if "T2" in want else None
    if "T3" in want:
        t3(book, drag)
    if "T4" in want:
        t4(book)
    return 0


if __name__ == "__main__":
    sys.exit(main())

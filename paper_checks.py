"""Do the two attached papers say anything about our 55 gap trades?

1. Gao, Han, Li & Zhou (2018), "Market Intraday Momentum": the market's first
   half-hour return (prior close -> 10:00) predicts its last half-hour return.
   Test: is our fade hurt when the index is trending the other way?
2. Haendler, Heston, Korajczyk & Sadka (2025): close-interval periodicity is the
   strongest of the day. Test: does our 15:55 exit cost us the last half-hour?
3. Heston, Korajczyk & Sadka (2010): a stock's return in a given interval repeats
   across days. Test: does a name's own typical 09:35->close drift help or hurt?

Read-only: uses data/entry_cost_trades.csv and data/cache/.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from datetime import date, datetime, time as dtime, timedelta

from gap_band_scan import NY, cached_5m

TRADES = "data/entry_cost_trades.csv"


def bars(symbol: str, session: date | None = None) -> list[dict]:
    raw = cached_5m(symbol) or []
    out = [b for b in raw if session is None or b["ts"].date() == session]
    return sorted(out, key=lambda b: b["ts"])


def at(bars_: list[dict], hh: int, mm: int) -> float | None:
    """Close of the bar that ends at hh:mm."""
    for b in bars_:
        end = b["ts"] + timedelta(minutes=5)
        if end.hour == hh and end.minute == mm:
            return b["close"]
    return None


def load_trades() -> pd.DataFrame:
    t = pd.read_csv(TRADES, parse_dates=["session"])
    t["session"] = t["session"].dt.date
    t = t[(t.gap_pct.abs() >= 3) & (~t.gap_aligned)].copy()
    t["sign"] = np.where(t.side == "LONG", 1.0, -1.0)
    return t.sort_values("session").reset_index(drop=True)


# --------------------------------------------------------------------------- #
def spy_by_session() -> dict[date, dict]:
    allb = bars("SPY")
    sessions = sorted({b["ts"].date() for b in allb})
    out: dict[date, dict] = {}
    for i, s in enumerate(sessions):
        d = bars("SPY", s)
        if len(d) < 40:
            continue
        rec = {"open": d[0]["open"], "0935": at(d, 9, 35), "1000": at(d, 10, 0),
               "1530": at(d, 15, 30), "1555": at(d, 15, 55),
               "1600": d[-1]["close"]}
        rec["prev_close"] = (bars("SPY", sessions[i - 1])[-1]["close"]
                             if i else None)
        out[s] = rec
    return out


def section1(tr: pd.DataFrame) -> None:
    print("=" * 78)
    print("1. MARKET INTRADAY MOMENTUM (Gao et al. 2018) AS A REGIME FILTER")
    print("=" * 78)
    spy = spy_by_session()

    # Their claim, on our 21 sessions: first half-hour -> last half-hour.
    rows = []
    for s, r in spy.items():
        if r["prev_close"] and r["1000"] and r["1530"]:
            rows.append({"session": s,
                         "r1": (r["1000"] / r["prev_close"] - 1) * 100,
                         "r13": (r["1600"] / r["1530"] - 1) * 100,
                         "r2_13": (r["1600"] / r["1000"] - 1) * 100})
    m = pd.DataFrame(rows)
    if len(m) > 3:
        for y in ("r13", "r2_13"):
            c = np.corrcoef(m.r1, m[y])[0, 1]
            print(f"   SPY r1 -> {y:5}: n={len(m)} corr={c:+.2f}  "
                  f"(paper: R2 1.6% over 5000 days, i.e. corr ~0.13)")
    print(f"   (n={len(m)} sessions — far too few to confirm or refute their result)")

    # Our trades, split by whether the index's morning move agreed with us.
    tr = tr.copy()
    tr["mkt_r1"] = tr.session.map(dict(zip(m.session, m.r1)))
    tr = tr.dropna(subset=["mkt_r1"])
    tr["with_us"] = np.sign(tr.mkt_r1) == tr.sign
    tr["aligned_move"] = tr.mkt_r1 * tr.sign

    print("\n   our 55 gap trades, by whether SPY's first half-hour agreed:")
    for lab, g in [("index with us", tr[tr.with_us]), ("index against us", tr[~tr.with_us])]:
        print(f"     {lab:16} n={len(g):3}  win={(g.close_pct > 0).mean() * 100:4.0f}%  "
              f"mean={g.close_pct.mean():+.2f}%  median={g.close_pct.median():+.2f}%  "
              f"worst={g.close_pct.min():+.2f}%")

    print("\n   by strength of the index's move in our favour (|r1| terciles):")
    tr["bucket"] = pd.qcut(tr.aligned_move, 3, labels=["against us", "mixed", "with us"])
    for lab, g in tr.groupby("bucket", observed=True):
        print(f"     {str(lab):11} n={len(g):3}  win={(g.close_pct > 0).mean() * 100:4.0f}%  "
              f"mean={g.close_pct.mean():+.2f}%  sessions={g.session.nunique()}")
    c = np.corrcoef(tr.aligned_move, tr.close_pct)[0, 1]
    print(f"\n   corr(index morning move in our direction, trade P&L) = {c:+.2f}")


# --------------------------------------------------------------------------- #
def section2(tr: pd.DataFrame) -> None:
    print("\n" + "=" * 78)
    print("2. THE LAST HALF-HOUR (Haendler et al. 2025) — IS OUR 15:55 EXIT RIGHT?")
    print("=" * 78)
    exits = {"15:30": (15, 30), "15:55": (15, 55), "16:00": (16, 0)}
    res = {k: [] for k in exits}
    for r in tr.itertuples():
        d = bars(r.symbol, r.session)
        if len(d) < 40:
            continue
        opening = [b for b in d if b["ts"].hour == 9 and b["ts"].minute == 30]
        if not opening:
            continue
        later = d[d.index(opening[0]) + 1:]
        stop = r.price * (1 - r.sign * r.risk_close_pct / 100)
        hit_at = None
        for b in later:
            if (b["low"] <= stop) if r.sign > 0 else (b["high"] >= stop):
                hit_at = b["ts"]
                break
        for lab, (hh, mm) in exits.items():
            exit_dt = datetime.combine(r.session, dtime(hh, mm), tzinfo=NY)
            if hit_at is not None and hit_at + timedelta(minutes=5) <= exit_dt:
                res[lab].append(-r.risk_close_pct)
                continue
            px = at(d, hh, mm)
            res[lab].append((px / r.price - 1) * 100 * r.sign if px else np.nan)

    print(f"   {'exit':>6}{'n':>5}{'mean':>9}{'median':>9}{'win':>7}{'worst':>9}")
    for lab, v in res.items():
        a = np.array([x for x in v if x == x])
        print(f"   {lab:>6}{len(a):>5}{a.mean():>+8.2f}%{np.median(a):>+8.2f}%"
              f"{(a > 0).mean() * 100:>6.0f}%{a.min():>+8.2f}%")
    a, b = np.array(res["15:30"]), np.array(res["16:00"])
    ok = (a == a) & (b == b)
    print(f"\n   holding 15:30 -> 16:00 instead: {(b - a)[ok].mean():+.2f}%/trade "
          f"({((b - a)[ok] > 0).mean() * 100:.0f}% of trades helped)")


# --------------------------------------------------------------------------- #
def section3(tr: pd.DataFrame) -> None:
    print("\n" + "=" * 78)
    print("3. A NAME'S OWN INTRADAY DRIFT (Heston et al. 2010) — DOES IT MATTER?")
    print("=" * 78)
    rows = []
    for r in tr.itertuples():
        allb = bars(r.symbol)
        prior = sorted({b["ts"].date() for b in allb if b["ts"].date() < r.session})
        rets = []
        for s in prior:
            d = bars(r.symbol, s)
            if len(d) < 40:
                continue
            p935, p1600 = at(d, 9, 35), d[-1]["close"]
            if p935 and p1600:
                rets.append((p1600 / p935 - 1) * 100)
        if len(rets) < 5:
            continue
        rows.append({"drift": float(np.mean(rets)), "n_hist": len(rets),
                     "pnl": r.close_pct, "sign": r.sign, "symbol": r.symbol})
    h = pd.DataFrame(rows)
    if h.empty:
        print("   not enough cache history")
        return
    h["with_us"] = np.sign(h["drift"]) == h["sign"]
    print(f"   {len(h)} of {len(tr)} trades have >=5 prior sessions in the cache "
          f"(cache starts 2026-10-05, so early trades are short of history)")
    for lab, g in [("drift with us", h[h.with_us]), ("drift against us", h[~h.with_us])]:
        print(f"     {lab:17} n={len(g):3}  win={(g.pnl > 0).mean() * 100:4.0f}%  "
              f"mean={g.pnl.mean():+.2f}%")
    c = np.corrcoef(h["drift"] * h["sign"], h.pnl)[0, 1]
    print(f"   corr(prior 09:35->close drift in our direction, trade P&L) = {c:+.2f}")


def main() -> int:
    tr = load_trades()
    print(f"{len(tr)} gap trades on {tr.session.nunique()} sessions "
          f"({min(tr.session)} -> {max(tr.session)})\n")
    section1(tr)
    section2(tr)
    section3(tr)
    section4(tr)
    return 0



# --------------------------------------------------------------------------- #
def section4(tr: pd.DataFrame) -> None:
    print("\n" + "=" * 78)
    print("4. THEIR PREDICTOR APPLIED TO THE NAMES WE TRADE (stock-level analogue)")
    print("=" * 78)
    # Gao et al: sign(prior close -> 10:00) predicts 10:00 -> close.
    # In our book the gap dominates the opening bar, so their sign is usually
    # the OPPOSITE of our side: if the effect worked here, we would lose.
    rows = []
    for r in tr.itertuples():
        d = bars(r.symbol, r.session)
        earlier = bars(r.symbol)
        prior = sorted({b["ts"].date() for b in earlier if b["ts"].date() < r.session})
        if not prior or len(d) < 40:
            continue
        prev_close = bars(r.symbol, prior[-1])[-1]["close"]
        p1000, p1600 = at(d, 10, 0), d[-1]["close"]
        if not (prev_close and p1000 and p1600):
            continue
        r1 = (p1000 / prev_close - 1) * 100
        rest = (p1600 / p1000 - 1) * 100
        rows.append({"symbol": r.symbol, "r1": r1, "rest": rest,
                     "their_pnl": np.sign(r1) * rest, "our_pnl": r.close_pct})
    p = pd.DataFrame(rows)
    print(f"   n={len(p)} of our scanned names with a prior close in the cache")
    print(f"   corr(stock first half-hour, stock 10:00->close) = "
          f"{np.corrcoef(p.r1, p.rest)[0, 1]:+.2f}   (paper's market-level claim is positive)")
    print(f"   following their signal 10:00 -> close (sign of r1): "
          f"{p.their_pnl.mean():+.2f}%/name, win {(p.their_pnl > 0).mean() * 100:.0f}%")
    print(f"   fading these same names 09:35 -> close (our rule): "
          f"{p.our_pnl.mean():+.2f}%/name, win {(p.our_pnl > 0).mean() * 100:.0f}%")
    print(f"   (windows differ by 25 minutes; the point is the sign, not the level)")
if __name__ == "__main__":
    raise SystemExit(main())

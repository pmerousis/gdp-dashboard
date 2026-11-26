#!/usr/bin/env python3
"""Does anything about the pre-market tape predict the gap-band fade?

Every other fetch in this project uses includePrePost=false, so nothing we
have measured so far sees the 04:00-09:30 tape at all. This pulls one
pre-market panel per symbol and asks whether it separates good trades from
bad ones.

Source limit worth stating up front: Yahoo's chart endpoint returns pre-market
OHLC but **volume is 0.0 on every pre-market bar** (checked at 1m, 5m, 30m and
1h, live included), so pre-market *volume* cannot be tested from this feed.
Only price structure is available. Features below are all knowable at 09:30:

  pm_move      % from the first pre-market price to the 09:30 open
  pm_range     (pre-market high - low) / 09:30 open, %
  pm_pos       where the 09:30 open sits in the pre-market range, 0 = low
  pm_at_edge   pm_pos for a SHORT, 1 - pm_pos for a LONG: how close the fade
               sells/buys to the pre-market extreme in the gap's direction
  pm_early     % move 04:00 -> 09:00
  pm_last30    % move 09:00 -> 09:30

Usage:
  python premarket_check.py              # fetch (cached) + report
  python premarket_check.py --refresh
  python premarket_check.py --today      # pre-market read for today's names
"""
from __future__ import annotations

import argparse
import json
import statistics as st
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from index_kill_check import population, run

DATA_DIR = Path(__file__).resolve().parent / "data"
PANEL = DATA_DIR / "premarket_features.csv"
UA = {"User-Agent": "Mozilla/5.0 (compatible; premarket-check/1.0)"}
URL = ("https://query1.finance.yahoo.com/v8/finance/chart/{s}"
       "?period1={p1}&period2={p2}&interval=5m&includePrePost=true")
NY = ZoneInfo("America/New_York")
RTH_OPEN = dtime(9, 30)
EARLY_CUT = dtime(9, 0)


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def fetch_prepost(symbol: str, retries: int = 4) -> list[dict]:
    """~60 days of 5-minute bars including pre-market -> list of dicts."""
    end = int(time.time()) + 86_400
    url = URL.format(s=urllib.parse.quote(symbol), p1=end - 59 * 86_400, p2=end)
    for attempt in range(retries):
        try:
            raw = urllib.request.urlopen(
                urllib.request.Request(url, headers=UA), timeout=45).read()
            res = json.loads(raw)["chart"]["result"][0]
            q = res["indicators"]["quote"][0]
            bars = []
            for ts, o, c, v in zip(res["timestamp"], q["open"], q["close"], q["volume"]):
                if None in (o, c):
                    continue
                bars.append({"ts": datetime.fromtimestamp(ts, NY),
                             "open": float(o), "close": float(c),
                             "volume": float(v or 0.0)})
            return bars
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                time.sleep(4.0 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, KeyError, IndexError):
            if attempt == retries - 1:
                raise
            time.sleep(1.5)
    return []


def features(bars: list[dict], symbol: str, session: date, side: int) -> dict | None:
    """Pre-market price structure for one session, all known at 09:30."""
    pm = [b for b in bars if b["ts"].date() == session and b["ts"].time() < RTH_OPEN]
    rth = [b for b in bars if b["ts"].date() == session and b["ts"].time() >= RTH_OPEN]
    if len(pm) < 3 or not rth:
        return None
    open_px = rth[0]["open"]
    first = pm[0]["close"]
    hi = max(b["close"] for b in pm)
    lo = min(b["close"] for b in pm)
    early = [b for b in pm if b["ts"].time() < EARLY_CUT]
    if not early:
        return None
    e_px = early[-1]["close"]
    rng = hi - lo
    pos = (open_px - lo) / rng if rng > 0 else 0.5
    return {
        "symbol": symbol, "session": session, "side": side,
        "pm_bars": len(pm),
        "pm_first_t": pm[0]["ts"].strftime("%H:%M"),
        "pm_move": (open_px / first - 1.0) * 100.0,
        "pm_range": rng / open_px * 100.0,
        "pm_pos": pos,
        "pm_at_edge": pos if side < 0 else 1.0 - pos,
        "pm_early": (e_px / first - 1.0) * 100.0,
        "pm_last30": (open_px / e_px - 1.0) * 100.0,
    }


def build_panel(trades: pd.DataFrame, refresh: bool = False) -> pd.DataFrame:
    if PANEL.exists() and not refresh:
        got = pd.read_csv(PANEL, parse_dates=["session"])
        got["session"] = got["session"].dt.date
    else:
        got = pd.DataFrame()
    have = set(zip(got.symbol, got.session)) if len(got) else set()
    need = [r for r in trades[["symbol", "session", "side"]].drop_duplicates().itertuples()
            if (r.symbol, r.session) not in have]
    if not need:
        print(f"panel: {len(got)} rows from {PANEL.name}")
        return got
    symbols = sorted({r.symbol for r in need})
    print(f"panel: fetching {len(symbols)} symbols for {len(need)} sessions ...")
    rows = []
    for i, sym in enumerate(symbols, 1):
        try:
            bars = fetch_prepost(sym)
        except Exception as exc:
            print(f"  {sym}: fetch failed ({exc.__class__.__name__})")
            continue
        for r in [x for x in need if x.symbol == sym]:
            f = features(bars, sym, r.session, 1 if r.side == "LONG" else -1)
            if f:
                rows.append(f)
        if i % 15 == 0 or i == len(symbols):
            print(f"  {i}/{len(symbols)} symbols")
        time.sleep(0.35)
    new = pd.DataFrame(rows)
    out = pd.concat([got, new], ignore_index=True) if len(got) else new
    out.to_csv(PANEL, index=False)
    print(f"panel: {len(new)} new rows -> {PANEL.name} ({len(out)} total)")
    return out


# --------------------------------------------------------------------------- #
# Analysis
# --------------------------------------------------------------------------- #
def spearman(x, y) -> float:
    x = pd.Series(x); y = pd.Series(y)
    m = x.notna() & y.notna()
    if m.sum() < 8:
        return np.nan
    return float(x[m].rank().corr(y[m].rank()))


def boot_spearman(df: pd.DataFrame, col: str, target: str = "pnl",
                  B: int = 1500, seed: int = 7):
    rng = np.random.default_rng(seed)
    d = df.dropna(subset=[col, target])
    obs = spearman(d[col], d[target])
    sess = d.session.unique()
    if len(sess) < 4:
        return obs, np.nan, np.nan
    out = []
    for _ in range(B):
        pick = rng.choice(sess, len(sess))
        sub = pd.concat([d[d.session == s] for s in pick])
        out.append(spearman(sub[col], sub[target]))
    lo, hi = np.nanpercentile(out, [5, 95])
    return obs, lo, hi


def terciles(df: pd.DataFrame, col: str, target: str = "pnl") -> pd.DataFrame:
    d = df.dropna(subset=[col]).copy()
    if len(d) < 9:
        return pd.DataFrame()
    d["bucket"] = pd.qcut(d[col], 3, labels=["low", "mid", "high"])
    g = d.groupby("bucket", observed=True)[target].agg(
        n="size", mean_pnl="mean", win_pct=lambda x: (x > 0).mean() * 100)
    lo, hi = d[col].min(), d[col].max()
    step = (hi - lo) / 3
    g.index = [f"{lo + i * step:+.2f}..{lo + (i + 1) * step:+.2f}" for i in range(3)]
    return g.round(2)


FEATS = ["pm_at_edge", "pm_pos", "pm_move", "pm_range", "pm_early", "pm_last30"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--today", action="store_true")
    args = ap.parse_args()

    trades = population()
    base = run(trades, None, False)          # plain fade, no stop, no switch
    if args.today:
        today_read(trades)
        return

    pm = build_panel(trades)
    df = base.merge(pm, on=["symbol", "session"], how="left")
    feat_cols = [c for c in ("rvol", "gap_pct", "bar_pct", "open_range_pct",
                             "adx14", "adr14_pct", "body_frac", "close_pos")
                 if c in trades]
    df = df.merge(trades[["symbol", "session"] + feat_cols],
                  on=["symbol", "session"], how="left", suffixes=("", "_t"))
    have = df.dropna(subset=["pm_pos"])
    print(f"\nmatched {len(have)}/{len(df)} trades "
          f"({have.session.nunique()} sessions, {have.symbol.nunique()} symbols)")
    print(f"pre-market bars/trade: median {have.pm_bars.median():.0f}, "
          f"earliest bar {have.pm_first_t.mode().iat[0]}")

    print("\n=== trade level: winners vs losers ===")
    print(f"{'feature':12} {'winners':>9} {'losers':>9} {'spearman':>9}   90% CI")
    for f in FEATS:
        w = have[have.pnl > 0][f].mean()
        l = have[have.pnl <= 0][f].mean()
        obs, lo, hi = boot_spearman(have, f)
        print(f"{f:12} {w:9.2f} {l:9.2f} {obs:+9.2f}   [{lo:+.2f}, {hi:+.2f}]")

    for f in ("pm_at_edge", "pm_range", "pm_last30"):
        t = terciles(have, f)
        if len(t):
            print(f"\n=== fade P&L by {f} tercile ===")
            print(t.to_string())

    print("\n=== session level: losing days vs winning days ===")
    s = have.groupby("session").agg(pm_at_edge=("pm_at_edge", "median"),
                                    pm_range=("pm_range", "median"),
                                    pm_last30=("pm_last30", "median"),
                                    n=("pnl", "size"), fade=("pnl", "mean"))
    s["kind"] = np.where(s.fade > 0, "win", "loss")
    print(s.groupby("kind")[["pm_at_edge", "pm_range", "pm_last30", "fade"]]
          .mean().round(2).to_string())
    print("\nlosing sessions:")
    print(s[s.kind == "loss"].round(2).to_string())
    print(f"\nsession corr, fade P&L vs median pm_at_edge: "
          f"{spearman(s.pm_at_edge, s.fade):+.2f}")

    # does pre-market structure add anything over the 09:35 inputs we already use?
    print("\n=== does it survive next to the 09:35 inputs? (trade level) ===")
    known = ["rvol", "gap_pct", "bar_pct", "open_range_pct"]
    for f in FEATS:
        pair = have[[c for c in known + [f, "pnl", "session"] if c in have]].dropna()
        if len(pair) < 12:
            continue
        raw, lo, hi = boot_spearman(pair, f)
        # partial rank correlation: residualise ranks of f and pnl on the known set
        rk = pair.rank()
        X = np.column_stack([np.ones(len(rk))] +
                            [rk[c].values for c in known if c in pair])
        def resid(y):
            beta, *_ = np.linalg.lstsq(X, y, rcond=None)
            return y - X @ beta
        part = np.corrcoef(resid(rk[f].values), resid(rk["pnl"].values))[0, 1]
        print(f"  {f:12} raw {raw:+.2f} [{lo:+.2f},{hi:+.2f}]   partial {part:+.2f}"
              f"  (n={len(pair)}, {len(known)} controls)")

    # the only tercile that looked like anything: a wide pre-market range
    print("\n=== is the wide-pre-market-range effect real? ===")
    d = have.dropna(subset=["pm_range"]).copy()
    cut = d.pm_range.quantile(2 / 3)
    d["wide"] = d.pm_range > cut
    rng = np.random.default_rng(7)
    sess = d.session.unique()
    gaps, shares = [], []
    for _ in range(3000):
        sub = pd.concat([d[d.session == s] for s in rng.choice(sess, len(sess))])
        if sub.wide.any() and (~sub.wide).any():
            gaps.append(sub[sub.wide].pnl.mean() - sub[~sub.wide].pnl.mean())
            shares.append(sub.pnl[sub.wide].sum() / sub.pnl.sum())
    w, nw = d[d.wide], d[~d.wide]
    print(f"  wide (> {cut:.2f}% pre-market range): n={len(w)}, mean {w.pnl.mean():+.2f}%, "
          f"win {(w.pnl > 0).mean()*100:.0f}%")
    print(f"  rest:                              n={len(nw)}, mean {nw.pnl.mean():+.2f}%, "
          f"win {(nw.pnl > 0).mean()*100:.0f}%")
    print(f"  difference {w.pnl.mean() - nw.pnl.mean():+.2f}%/trade  "
          f"90% CI [{np.percentile(gaps, 5):+.2f}, {np.percentile(gaps, 95):+.2f}]")
    print(f"  share of all P&L that came from wide-range names: {shares and np.median(shares)*100:.0f}% "
          f"(they are {d.wide.mean()*100:.0f}% of trades)")


def today_read(trades: pd.DataFrame) -> None:
    """What the pre-market tape says about the names in play right now."""
    from relative_volume import fetch_5m
    now = datetime.now(NY)
    sess = now.date()
    names = [("NVDA", 1), ("NRG", -1), ("AMD", -1), ("CEG", -1)]
    print(f"pre-market read for {sess} (as of {now:%H:%M} ET)\n")
    print(f"{'sym':5} {'side':5} {'pm_move':>8} {'pm_range':>8} {'pm_pos':>7} "
          f"{'pm_at_edge':>10} {'pm_last30':>10}")
    for sym, side in names:
        b = fetch_prepost(sym)
        f = features(b, sym, sess, side)
        if not f:
            print(f"{sym:5} no pre-market bars yet")
            continue
        print(f"{sym:5} {'LONG' if side > 0 else 'SHORT':5} {f['pm_move']:+8.2f} "
              f"{f['pm_range']:8.2f} {f['pm_pos']:7.2f} {f['pm_at_edge']:10.2f} "
              f"{f['pm_last30']:+10.2f}")
    pm = build_panel(trades)
    d = pm.dropna(subset=["pm_at_edge"])
    if len(d) >= 9:
        hi = d.pm_at_edge.quantile(0.67)
        print(f"\nfor reference, the top tercile of pm_at_edge in the 55-trade "
              f"sample starts at {hi:.2f}; the median is {d.pm_at_edge.median():.2f}")


if __name__ == "__main__":
    main()

"""Which general filter would have excluded the losing opening-range trades?

Read-only study. It reuses the RVOL definition and the long/short side rule from
relative_volume.py and the entry/exit convention from orb_pnl.py, then evaluates
standard market filters (breadth, EMA alignment, ADR, ADX) on those exact trades.

Nothing here changes the scanner's results; it only annotates them.

Usage:
    python build_cache.py        # once, resumable, populates data/cache/
    python filter_research.py    # prints the comparison, writes CSVs
"""

from __future__ import annotations

import json
from datetime import date, datetime, time as dtime
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from top_volume import DATA_DIR

NY = ZoneInfo("America/New_York")
CACHE = DATA_DIR / "cache"
LOOKBACK = 14
TOP = 20
MIN_TRADES = 60
INDEX_SYMBOLS = {"SPY", "QQQ", "^VIX"}


# --------------------------------------------------------------------------- #
# Cache loading
# --------------------------------------------------------------------------- #
def load(symbol: str, interval: str) -> dict | None:
    path = CACHE / f"{interval}_{symbol.replace('^', '_')}.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text())
    except json.JSONDecodeError:
        return None


def bars_5m(payload: dict) -> pd.DataFrame:
    ts = [datetime.fromtimestamp(t, NY) for t in payload["t"]]
    df = pd.DataFrame({"ts": ts, "open": payload["o"], "high": payload["h"],
                       "low": payload["l"], "close": payload["c"],
                       "volume": payload["v"]}).dropna()
    df["date"] = [t.date() for t in df["ts"]]
    df["hm"] = [t.time().replace(tzinfo=None) for t in df["ts"]]
    return df


def bars_1d(payload: dict) -> pd.DataFrame:
    idx = [datetime.fromtimestamp(t, NY).date() for t in payload["t"]]
    df = pd.DataFrame({"date": idx, "open": payload["o"], "high": payload["h"],
                       "low": payload["l"], "close": payload["c"],
                       "volume": payload["v"]}).dropna()
    return df.set_index("date").sort_index()


def rma(series: pd.Series, n: int = LOOKBACK) -> pd.Series:
    """Wilder smoothing (RMA), the basis of ATR/ADX."""
    return series.ewm(alpha=1 / n, adjust=False).mean()


def adx14(df: pd.DataFrame) -> pd.Series:
    high, low, close = df["high"], df["low"], df["close"]
    tr = pd.concat([high - low, (high - close.shift()).abs(),
                    (low - close.shift()).abs()], axis=1).max(axis=1)
    up, down = high.diff(), -low.diff()
    plus_dm = pd.Series(np.where((up > down) & (up > 0), up, 0.0), index=df.index)
    minus_dm = pd.Series(np.where((down > up) & (down > 0), down, 0.0), index=df.index)
    atr = rma(tr)
    plus_di = 100 * rma(plus_dm) / atr
    minus_di = 100 * rma(minus_dm) / atr
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    return rma(dx)


# --------------------------------------------------------------------------- #
# Per-symbol panel: one row per session, features known at the 09:35 entry
# --------------------------------------------------------------------------- #
def symbol_panel(symbol: str) -> pd.DataFrame | None:
    p5, p1 = load(symbol, "5m"), load(symbol, "1d")
    if not p5 or not p1:
        return None
    d5, dd = bars_5m(p5), bars_1d(p1)
    if d5.empty or dd.empty:
        return None

    opening = d5[d5["hm"] == dtime(9, 30)].set_index("date")
    complete = set(d5.loc[d5["hm"] >= dtime(15, 55), "date"])
    opening = opening[opening.index.isin(complete)]
    if opening.empty:
        return None

    close, high, low = dd["close"], dd["high"], dd["low"]
    feats = pd.DataFrame({
        "prior_close": close.shift(1),
        "day_close": close,
        "ema20": close.ewm(span=20, adjust=False).mean().shift(1),
        "ema50": close.ewm(span=50, adjust=False).mean().shift(1),
        "ema200": close.ewm(span=200, adjust=False).mean().shift(1),
        "adx14": adx14(dd).shift(1),
        "adr14_pct": ((high - low) / close * 100).rolling(LOOKBACK).mean().shift(1),
        "dvol14": dd["volume"].rolling(LOOKBACK).mean().shift(1),
        "atr14_pct": (rma(pd.concat([high - low, (high - close.shift()).abs(),
                                     (low - close.shift()).abs()], axis=1).max(axis=1))
                      / close * 100).shift(1),
    })
    panel = opening[["open", "high", "low", "close", "volume"]].join(feats, how="inner")
    panel = panel.dropna(subset=["prior_close", "day_close", "ema20", "ema50",
                                 "adx14", "adr14_pct", "dvol14"])
    panel = panel[panel["dvol14"] > 0]
    if panel.empty:
        return None

    panel["symbol"] = symbol
    panel["rvol"] = panel["volume"] / panel["dvol14"]
    panel["entry"] = panel["close"]
    panel["exit"] = panel["day_close"]
    panel["bar_pct"] = (panel["entry"] / panel["open"] - 1) * 100
    panel["gap_pct"] = (panel["open"] / panel["prior_close"] - 1) * 100
    panel["side"] = np.where(panel["bar_pct"] > 0, "LONG",
                             np.where(panel["bar_pct"] < 0, "SHORT", "NONE"))
    panel["above_prev_0935"] = panel["entry"] > panel["prior_close"]
    panel["above_prev_close"] = panel["day_close"] > panel["prior_close"]
    # The index carries the session date; reset_index names it "date" here.
    return panel.reset_index().rename(columns={"date": "session", "index": "session"})


# --------------------------------------------------------------------------- #
# Study
# --------------------------------------------------------------------------- #
def build_trades(panels: dict[str, pd.DataFrame]) -> tuple[pd.DataFrame, pd.DataFrame]:
    # Breadth must be measured on stocks only; an index or VIX would skew it.
    stocks = {k: v for k, v in panels.items() if k not in INDEX_SYMBOLS}
    everything = pd.concat(stocks.values(), ignore_index=True)

    breadth = everything.groupby("session").agg(
        breadth_0935=("above_prev_0935", "mean"),
        breadth_close=("above_prev_close", "mean"),
        names=("symbol", "nunique"),
    ).reset_index()

    vix = panels.get("^VIX")
    if vix is not None:
        v = vix[["session", "prior_close", "day_close"]].copy()
        v["vix"] = v["day_close"]
        v["vix_chg_pct"] = (v["day_close"] / v["prior_close"] - 1) * 100
        breadth = breadth.merge(v[["session", "vix", "vix_chg_pct"]], on="session", how="left")

    spy = panels.get("SPY")
    if spy is not None:
        s = spy[["session", "entry", "prior_close", "bar_pct"]].copy()
        s["spy_0935_pct"] = (s["entry"] / s["prior_close"] - 1) * 100
        s["spy_bar_dir"] = np.sign(s["bar_pct"]).astype(int)
        breadth = breadth.merge(s[["session", "spy_0935_pct", "spy_bar_dir"]],
                                on="session", how="left")

    rows = []
    for session, group in everything.groupby("session"):
        if len(group) < 400:  # incomplete session (holiday, partial cache)
            continue
        top = group.nlargest(TOP, "rvol")
        rows.append(top)
    trades = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
    if trades.empty:
        return trades, breadth

    trades = trades[trades["side"] != "NONE"].copy()
    sign = np.where(trades["side"] == "LONG", 1.0, -1.0)
    trades["move_pct"] = sign * (trades["exit"] / trades["entry"] - 1) * 100
    trades["pnl_10k"] = trades["move_pct"] * 100  # $10,000 notional per trade
    trades["dist_ema20_pct"] = (trades["entry"] / trades["ema20"] - 1) * 100
    trades["dist_ema50_pct"] = (trades["entry"] / trades["ema50"] - 1) * 100
    trades["dist_ema200_pct"] = (trades["entry"] / trades["ema200"] - 1) * 100
    trades = trades.merge(breadth, on="session", how="left")
    return trades, breadth


def metrics(sub: pd.DataFrame) -> dict:
    return {
        "trades": len(sub),
        "sessions": sub["session"].nunique(),
        "win_pct": (sub["move_pct"] > 0).mean() * 100 if len(sub) else np.nan,
        "avg_pct": sub["move_pct"].mean() if len(sub) else np.nan,
        "median_pct": sub["move_pct"].median() if len(sub) else np.nan,
        "total_10k": sub["pnl_10k"].sum() if len(sub) else 0.0,
    }


def main() -> int:
    from top_volume import load_universe

    symbols = [e["symbol"] for e in load_universe(None)] + ["SPY", "QQQ", "^VIX"]
    panels = {}
    for sym in symbols:
        panel = symbol_panel(sym)
        if panel is not None and not panel.empty:
            panels[sym] = panel
    print(f"panels built: {len(panels)} symbols")

    trades, breadth = build_trades(panels)
    if trades.empty:
        print("not enough cached history yet")
        return 1

    sessions = sorted(trades["session"].unique())
    print(f"sample: {len(trades)} trades over {len(sessions)} sessions "
          f"({sessions[0]} .. {sessions[-1]}), ~{len(trades) / len(sessions):.0f}/session")

    aligned = lambda d: (((d["side"] == "LONG") & (d["entry"] > d["ema20"])) |
                         ((d["side"] == "SHORT") & (d["entry"] < d["ema20"])))
    aligned50 = lambda d: (((d["side"] == "LONG") & (d["entry"] > d["ema50"])) |
                           ((d["side"] == "SHORT") & (d["entry"] < d["ema50"])))
    aligned200 = lambda d: (((d["side"] == "LONG") & (d["entry"] > d["ema200"])) |
                            ((d["side"] == "SHORT") & (d["entry"] < d["ema200"])))
    breadth_rule = lambda t: (((d := trades)["side"] == "LONG") & (d["breadth_0935"] >= t)) | \
                             ((d["side"] == "SHORT") & (d["breadth_0935"] <= 1 - t))
    rules = {
        "baseline: all 20, no filter": lambda d: pd.Series(True, index=d.index),
        "ADX14 >= 20": lambda d: d["adx14"] >= 20,
        "ADX14 >= 25": lambda d: d["adx14"] >= 25,
        "ADX14 < 20 (range)": lambda d: d["adx14"] < 20,
        "EMA20 aligned": aligned,
        "EMA50 aligned": aligned50,
        "EMA200 aligned": aligned200,
        "EMA20 + EMA50 aligned": lambda d: aligned(d) & aligned50(d),
        "ADR14 >= 2%": lambda d: d["adr14_pct"] >= 2,
        "ADR14 >= 3%": lambda d: d["adr14_pct"] >= 3,
        "ADR14 >= 4%": lambda d: d["adr14_pct"] >= 4,
        "breadth 50% aligned": lambda d: breadth_rule(0.50),
        "breadth 55% aligned": lambda d: breadth_rule(0.55),
        "breadth 60% aligned": lambda d: breadth_rule(0.60),
        "SPY opening bar aligned": lambda d: np.sign(d["bar_pct"]) == d["spy_bar_dir"],
        "EMA20 + ADR>=3%": lambda d: aligned(d) & (d["adr14_pct"] >= 3),
        "EMA20 + breadth 55%": lambda d: aligned(d) & breadth_rule(0.55),
        "EMA20 + ADX>=20": lambda d: aligned(d) & (d["adx14"] >= 20),
        "EMA20 + ADR>=3% + breadth 55%": lambda d: aligned(d) & (d["adr14_pct"] >= 3) & breadth_rule(0.55),
        "ADR>=3% + breadth 55%": lambda d: (d["adr14_pct"] >= 3) & breadth_rule(0.55),
        "RVOL >= 2 (scanner threshold)": lambda d: d["rvol"] >= 2,
        "opening bar >= 1%": lambda d: d["bar_pct"].abs() >= 1,
        "opening bar >= 2%": lambda d: d["bar_pct"].abs() >= 2,
        "gap aligned with side": lambda d: np.sign(d["gap_pct"]) == np.where(d["side"] == "LONG", 1, -1),
        "price >= $10": lambda d: d["entry"] >= 10,
        "$ volume 14d >= $50M": lambda d: d["dvol14"] * d["entry"] >= 50e6,
    }

    summary = []
    for name, fn in rules.items():
        mask = fn(trades).fillna(False)
        sub = trades[mask]
        row = {"rule": name, **metrics(sub)}
        summary.append(row)
    summary = pd.DataFrame(summary).sort_values("avg_pct", ascending=False)
    summary.to_csv(DATA_DIR / "filter_rules_summary.csv", index=False)

    with pd.option_context("display.width", 200, "display.max_columns", None):
        print("\nPooled results (all trades the rule would have taken, $10k each):")
        print(summary.round(2).to_string(index=False))

    held = {}
    for name, fn in rules.items():
        mask = fn(trades).fillna(False)
        per = trades[mask].groupby("session")["move_pct"].mean()
        held[name] = {"sessions_traded": len(per),
                      "sessions_positive": int((per > 0).sum()),
                      "worst_session": round(per.min(), 2) if len(per) else np.nan,
                      "best_session": round(per.max(), 2) if len(per) else np.nan}
    held_df = pd.DataFrame(held).T.reset_index().rename(columns={"index": "rule"})
    print("\nPer-session robustness (mean trade return per session):")
    with pd.option_context("display.width", 200):
        print(held_df.round(2).to_string(index=False))

    # Yesterday in detail
    nov2 = trades[trades["session"] == date(2026, 11, 2)].copy()
    context = f"2026-11-02 breadth at 09:35: {nov2['breadth_0935'].iloc[0]:.1%} of names above prior close"
    if "spy_0935_pct" in nov2 and nov2["spy_0935_pct"].notna().any():
        context += f", SPY {nov2['spy_0935_pct'].iloc[0]:+.2f}% at 09:35"
    if "vix" in nov2 and nov2["vix"].notna().any():
        context += f", VIX {nov2['vix'].iloc[0]:.1f} ({nov2['vix_chg_pct'].iloc[0]:+.1f}%)"
    print(f"\n{context}")

    detail = pd.DataFrame({
        "symbol": nov2["symbol"], "side": nov2["side"],
        "move_pct": nov2["move_pct"].round(2),
        "rvol": nov2["rvol"].round(2), "bar_pct": nov2["bar_pct"].round(2),
        "gap_pct": nov2["gap_pct"].round(2),
        "ema20_dist_pct": nov2["dist_ema20_pct"].round(2),
        "adr14_pct": nov2["adr14_pct"].round(1),
        "adx14": nov2["adx14"].round(1),
    }).sort_values("move_pct")
    detail.to_csv(DATA_DIR / "filter_nov2_detail.csv", index=False)
    with pd.option_context("display.width", 200, "display.max_columns", None):
        print(detail.to_string(index=False))

    print("\nWhat each rule does to 2026-11-02 specifically "
          "(kept = trades still taken, day avg = mean return of those):")
    base = nov2["move_pct"]
    print(f"  {'':36s}   day avg (baseline {base.mean():+.2f}%, n={len(nov2)})")
    for name, fn in rules.items():
        mask = fn(trades).fillna(False)
        kept = nov2[mask.loc[nov2.index]]
        removed = nov2[~mask.loc[nov2.index]]
        if kept.empty:
            print(f"  {name:36s} kept  0  (nothing left to trade)")
            continue
        print(f"  {name:36s} kept {len(kept):2d}  removed {len(removed):2d}  "
              f"{kept['move_pct'].mean():+.2f}%  losers removed {int((removed['move_pct'] < 0).sum())}, "
              f"winners lost {int((removed['move_pct'] > 0).sum())}")

    # Per-trade verdict on the rules that matter most
    watch = {k: rules[k] for k in (
        "ADX14 < 20 (range)", "ADX14 >= 25", "ADR14 >= 3%", "EMA20 aligned",
        "breadth 55% aligned", "RVOL >= 2 (scanner threshold)",
        "opening bar >= 1%", "gap aligned with side") if k in rules}
    verdict = pd.DataFrame({"symbol": nov2["symbol"], "side": nov2["side"],
                            "move_pct": nov2["move_pct"].round(2)})
    for label, fn in watch.items():
        mask = fn(trades).fillna(False)
        verdict[label] = np.where(mask.loc[nov2.index], "keep", "drop")
    verdict = verdict.sort_values("move_pct")
    verdict.to_csv(DATA_DIR / "filter_nov2_verdicts.csv", index=False)
    print("\n2026-11-02 per-trade verdicts:")
    with pd.option_context("display.width", 240, "display.max_columns", None):
        print(verdict.to_string(index=False))

    print(f"\nwrote {DATA_DIR / 'filter_rules_summary.csv'} and "
          f"{DATA_DIR / 'filter_nov2_detail.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

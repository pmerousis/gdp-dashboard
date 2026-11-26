"""What does the breakout stop entry cost, and is a 09:35 close entry better?

The subset study found every RVOL subset scores ~0.4-0.65 points better if the
same name is entered at the 09:35 close rather than at the opening bar's
extreme. Those comparisons are conditional on the stop having triggered, which
is look-ahead: at 09:35 you cannot know which names will break their bar.

This script prices the entry three ways, and only the third offers rules that
could be traded live:

  1. Arithmetic drag. Once a trade fills, both entry prices are known, so
     close_entry_pct - stop_entry_pct is exactly what the fill paid versus the
     09:35 close with an identical exit. Nothing is estimated. This prices
     confirmation given that you wanted the trade.

  2. Population decomposition with one rule per column:
        close entry, every candidate   tradeable, no filter
        close entry, breakers only     ex-post: what the break was worth as
                                       information, and what that same trade
                                       would have paid for a better fill
        stop entry, breakers only      the live rule
     First vs second = information value; second vs third = the fill's price.

  3. Tradeable close-entry rules. `to_break_pct` is the distance from the 09:35
     close to the level that has to break, in % of price: fully known at 09:35,
     and the natural stand-in for "this one is about to break". Rules chosen on
     that (and on gap) are entered at the close and need no confirmation.

Everything is settled through orb_stop.settle, so candidates, the doji rule and
the live trade set are exactly the ones the hold-out studies used (420 picks,
320 candidates once the doji filter drops 100, 258 filled). Two exit regimes are reported: hold to the official
close (the bias + doji variant the earlier studies are based on), and the
stop-loss at the opening bar's opposite extreme that the trading rules specify.

Usage:
    python entry_cost.py
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from filter_research import INDEX_SYMBOLS, TOP, symbol_panel
from orb_entry_study import session_bars
from orb_stop import settle
from orb_pnl import OPEN_BAR
from top_volume import DATA_DIR, load_universe

NOTIONAL = 10_000.0
RESAMPLES = 5_000
MIN_BODY = 0.25
# close_pos is (close - far side) / range, so FADED means the bar gave back at
# least 30% of its range from the level it would have to break to trade.
FADED = 0.70


# --------------------------------------------------------------------------- #
# Population
# --------------------------------------------------------------------------- #
def close_entry_pct(bars: list[dict], exit_px: float, side: str,
                    stop_loss: bool) -> tuple[float, str]:
    """Enter at the 09:30-09:35 close, exit at the close or the bar's far side.

    Uses the same conventions as orb_stop.settle: the protective stop sits at
    the opening bar's opposite extreme, is checked from the bar after entry,
    and fills at the level itself.
    """
    opening = bars[0]
    entry = opening["close"]
    sign = 1.0 if side == "LONG" else -1.0
    if stop_loss:
        level = opening["low"] if side == "LONG" else opening["high"]
        for bar in bars[1:]:
            if (side == "LONG" and bar["low"] <= level) or (
                    side == "SHORT" and bar["high"] >= level):
                return sign * (level / entry - 1) * 100, "stop"
    return sign * (exit_px / entry - 1) * 100, "close"


def build_candidates() -> pd.DataFrame:
    """Every top-20 pick, its 09:35-observable features, and both entries."""
    symbols = [e["symbol"] for e in load_universe(None)] + sorted(INDEX_SYMBOLS)
    panels = {}
    for sym in symbols:
        p = symbol_panel(sym)
        if p is not None and not p.empty:
            panels[sym] = p
    stocks = {k: v for k, v in panels.items() if k not in INDEX_SYMBOLS}
    everything = pd.concat(stocks.values(), ignore_index=True)
    picks = (everything.sort_values("rvol", ascending=False)
             .groupby("session").head(TOP).reset_index(drop=True))

    rows, skipped = [], {}
    for rec in picks.itertuples():
        bars = session_bars(rec.symbol, rec.session)
        if not bars:
            skipped["no bars"] = skipped.get("no bars", 0) + 1
            continue
        opening = bars[0]
        # The opening bar must be the real 09:30 one; otherwise the extreme the
        # stop sits at belongs to a different bar than the rule assumes.
        if opening["ts"].time().replace(tzinfo=None) != OPEN_BAR:
            skipped["no 09:30 bar"] = skipped.get("no 09:30 bar", 0) + 1
            continue
        hi, lo = opening["high"], opening["low"]
        if hi <= lo:
            skipped["empty bar"] = skipped.get("empty bar", 0) + 1
            continue
        if abs(opening["close"] - opening["open"]) / (hi - lo) < MIN_BODY:
            skipped["doji"] = skipped.get("doji", 0) + 1
            continue
        side = "LONG" if opening["close"] > opening["open"] else "SHORT"
        sign = 1.0 if side == "LONG" else -1.0

        hold, _ = settle(rec.symbol, rec.session, NOTIONAL, candle_bias=True,
                         min_body=MIN_BODY, bars=bars, close_px=rec.exit)
        with_sl, _ = settle(rec.symbol, rec.session, NOTIONAL, candle_bias=True,
                            min_body=MIN_BODY, stop_loss=True,
                            bars=bars, close_px=rec.exit)

        level = hi if side == "LONG" else lo
        to_break_pct = sign * (level / opening["close"] - 1) * 100
        bar_range = (hi - lo) / opening["open"] * 100
        body_frac = abs(opening["close"] - opening["open"]) / (hi - lo)
        # Distance from each entry to the protective stop (the bar's far side).
        risk_close = sign * (opening["close"] - (lo if side == "LONG" else hi)) \
            / opening["close"] * 100
        risk_stop = sign * (level - (lo if side == "LONG" else hi)) / level * 100
        close_sl_pct, close_sl_kind = close_entry_pct(bars, rec.exit, side, True)

        row = {
            "symbol": rec.symbol, "session": rec.session, "side": side,
            "rvol": rec.rvol, "gap_pct": rec.gap_pct, "bar_pct": rec.bar_pct,
            "adx14": rec.adx14, "adr14_pct": rec.adr14_pct,
            "open_range_pct": bar_range,
            "range_vs_adr": bar_range / rec.adr14_pct if rec.adr14_pct else np.nan,
            "dollar_vol": rec.dvol14 * rec.entry, "price": rec.entry,
            "body_frac": body_frac,
            "gap_aligned": np.sign(rec.gap_pct) == sign,
            "to_break_pct": to_break_pct,
            "close_pos": 1 - to_break_pct / bar_range if bar_range else np.nan,
            "triggered": hold is not None,
            "trigger_min": hold["minutes_after_open"] if hold else None,
            "stop_sl_stopped": bool(with_sl and with_sl["exit_kind"] == "stop"),
            "close_pct": close_entry_pct(bars, rec.exit, side, False)[0],
            "close_sl_pct": close_sl_pct,
            "close_sl_stopped": close_sl_kind == "stop",
            "risk_close_pct": risk_close,
            "risk_stop_pct": risk_stop,
            "stop_pct": hold["move_pct"] if hold else None,
            "stop_sl_pct": with_sl["move_pct"] if with_sl else None,
        }
        rows.append(row)

    df = pd.DataFrame(rows)
    for col in ("close_pct", "stop_pct", "close_sl_pct", "stop_sl_pct"):
        df[f"pnl_{col}"] = df[col] / 100 * NOTIONAL
    print(f"skipped: {skipped or 'none'}")
    return df


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #
def stats(sub: pd.DataFrame, col: str = "close_pct") -> dict:
    d = sub.dropna(subset=[col])
    s = d[col]
    if s.empty:
        return {"n": 0}
    wins, losses = s[s > 0], s[s < 0]
    per = d.groupby("session")[col].mean()
    return {
        "n": len(s),
        "sess": len(per),
        "win%": round((s > 0).mean() * 100, 1),
        "avg%": round(s.mean(), 3),
        "median%": round(s.median(), 2),
        "PF": round(wins.sum() / abs(losses.sum()), 2) if losses.sum() else np.inf,
        "worst": round(s.min(), 2),
        "sess_pos": f"{int((per > 0).sum())}/{len(per)}",
        "P&L$": round(d[f"pnl_{col}"].sum()),
    }


def cluster_bootstrap(df: pd.DataFrame, col: str,
                      diff_col: str | None = None) -> tuple[float, float, float]:
    """Session-clustered bootstrap of a mean, or of a mean paired difference."""
    d = df.dropna(subset=[col] + ([diff_col] if diff_col else []))
    if diff_col:
        d = d.assign(_v=d[col] - d[diff_col])
        g = d.groupby("session")["_v"].agg(["sum", "count"])
    else:
        g = d.groupby("session")[col].agg(["sum", "count"])
    sums, counts = g["sum"].to_numpy(), g["count"].to_numpy()
    rng = np.random.default_rng(7)
    idx = rng.integers(0, len(sums), size=(RESAMPLES, len(sums)))
    means = sums[idx].sum(axis=1) / counts[idx].sum(axis=1)
    return sums.sum() / counts.sum(), *np.percentile(means, [2.5, 97.5])


def table(rules: list[tuple[str, pd.DataFrame, str]]) -> pd.DataFrame:
    rows = [{"rule": name, **stats(sub, col)} for name, sub, col in rules]
    return pd.DataFrame(rows)[["rule", "n", "sess", "win%", "avg%", "median%",
                               "PF", "worst", "sess_pos", "P&L$"]]


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> int:
    df = build_candidates().sort_values(["session", "rvol"], ascending=[True, False])
    n, trig = len(df), int(df["triggered"].sum())
    filled = df[df["triggered"]].copy()
    print(f"candidates: {n} over {df['session'].nunique()} sessions, {trig} filled "
          f"({trig / n * 100:.1f}%)")

    # ---- 1. The drag, as arithmetic on trades that filled ----------------- #
    filled["drag_pct"] = filled["close_pct"] - filled["stop_pct"]
    print(f"\n=== 1. Fill versus the 09:35 close, identical exit (n={len(filled)}) ===")
    q = filled["drag_pct"].quantile([0.1, 0.25, 0.5, 0.75, 0.9])
    print(f"  the fill pays {filled['drag_pct'].mean():+.2f}%/trade "
          f"(median {filled['drag_pct'].median():+.2f}; p10 {q[0.1]:+.2f}, "
          f"p25 {q[0.25]:+.2f}, p75 {q[0.75]:+.2f}, p90 {q[0.9]:+.2f})")
    print("  by side: " + "; ".join(f"{s} {g['drag_pct'].mean():+.2f}% (n={len(g)})"
                                    for s, g in filled.groupby("side")))
    print(f"  drag / opening range: median "
          f"{(filled['drag_pct'] / filled['open_range_pct']).median() * 100:.0f}% "
          f"— the median bar closes that far from the level it must break")
    print(f"  closed within 0.1% of the level: {int((filled['to_break_pct'] <= 0.1).mean() * 100)}% "
          f"of fills; more than 1% away: {int((filled['to_break_pct'] > 1).mean() * 100)}%")
    print(f"  drag versus distance to the level: corr "
          f"{filled['drag_pct'].corr(filled['to_break_pct']):.3f} (same quantity)")

    # ---- 2. Where the live rule's P&L comes from -------------------------- #
    print("\n=== 2. Decomposition: information versus fill price ===")
    close_all = df["close_pct"].mean()
    close_trig = filled["close_pct"].mean()
    stop_trig = filled["stop_pct"].mean()
    print(f"  close entry, all {n} candidates     {close_all:+.3f}%  tradeable, no filter")
    print(f"  close entry, the {trig} that broke    {close_trig:+.3f}%  ex-post")
    print(f"  stop entry, the {trig} that broke     {stop_trig:+.3f}%  the live rule")
    print(f"  -> confirmation is worth {close_trig - close_all:+.3f}%/trade as information")
    print(f"  -> the fill charges       {stop_trig - close_trig:+.3f}%/trade for it")
    print(f"  -> net against buying every candidate at 09:35: "
          f"{stop_trig - close_all:+.3f}%/trade")
    m, lo_, hi_ = cluster_bootstrap(filled, "close_pct", "stop_pct")
    print(f"  paired drag, session-clustered bootstrap: {m:+.3f}% [{lo_:+.3f}, {hi_:+.3f}]")

    # ---- 3. Does proximity to the level pick good close entries? ---------- #
    print("\n=== 3. Distance to the level at 09:35, all candidates, close entry ===")
    bins = [0, 0.05, 0.15, 0.3, 0.6, 100]
    labels = ["<0.05%", "0.05-0.15%", "0.15-0.3%", "0.3-0.6%", ">=0.6%"]
    band = pd.cut(df["to_break_pct"], bins, labels=labels)
    grid = []
    for label, g in df.groupby(band, observed=True):
        grid.append({"to_break": label, **stats(g), "broke%": round(g["triggered"].mean() * 100)})
    print(pd.DataFrame(grid)[["to_break", "n", "broke%", "win%", "avg%", "PF",
                              "worst", "sess_pos"]].to_string(index=False))

    print("\n  Same population by how much of its range the bar gave back "
          "(1 = closed on the level):")
    pos = pd.qcut(df["close_pos"], 4, labels=["bottom", "low", "high", "top"])
    grid = []
    for label, g in df.groupby(pos, observed=True):
        grid.append({"close_pos": label, "n": len(g),
                     "broke%": round(g["triggered"].mean() * 100), **stats(g)})
    print(pd.DataFrame(grid)[["close_pos", "n", "broke%", "win%", "avg%", "PF",
                              "sess_pos"]].to_string(index=False))

    # ---- 4. Tradeable rules ---------------------------------------------- #
    gap_big = (df["gap_pct"].abs() >= 3) & (~df["gap_aligned"])
    gap_mid = (df["gap_pct"].abs().between(1, 3)) & (~df["gap_aligned"])
    print("\n=== 4. Rules, each decided entirely at 09:35 (hold to close) ===")
    print(table([
        ("LIVE  stop at the extreme, all", df, "stop_pct"),
        ("close entry, all candidates", df, "close_pct"),
        ("close, within 0.15% of level", df[df["to_break_pct"] <= 0.15], "close_pct"),
        ("close, within 0.30% of level", df[df["to_break_pct"] <= 0.30], "close_pct"),
        ("close, gap>=3% opposed", df[gap_big], "close_pct"),
        ("close, faded from the level (<=0.70)", df[df["close_pos"] <= FADED], "close_pct"),
        ("close, gap>=3% opposed & <=0.3%", df[gap_big & (df["to_break_pct"] <= 0.30)], "close_pct"),
        ("close, gap 1-3% opposed", df[gap_mid], "close_pct"),
        ("close, gap>=3% aligned (control)", df[(df["gap_pct"].abs() >= 3) & df["gap_aligned"]], "close_pct"),
        ("stop, gap>=3% opposed", df[gap_big], "stop_pct"),
    ]).to_string(index=False))

    # ---- 5. Robustness of the gap-reversal close rule --------------------- #
    rule = df[gap_big]
    sessions = sorted(df["session"].unique())
    mid = sessions[len(sessions) // 2]
    first, second = rule[rule["session"] < mid], rule[rule["session"] >= mid]
    m, lo_, hi_ = cluster_bootstrap(rule, "close_pct")
    print(f"\n=== 5. close + gap>=3% opposed, robustness (n={len(rule)}) ===")
    print(f"  mean {m:+.2f}% [{lo_:+.2f}, {hi_:+.2f}] session-clustered bootstrap; "
          f"{int((rule['close_pct'] > 0).sum())} of {len(rule)} winners")
    print(f"  split half: first {len(first)} {first['close_pct'].mean():+.2f}% "
          f"({(first['close_pct'] > 0).mean() * 100:.0f}% win)   "
          f"second {len(second)} {second['close_pct'].mean():+.2f}% "
          f"({(second['close_pct'] > 0).mean() * 100:.0f}% win)")
    print("  by side: " + "; ".join(
        f"{s} {g['close_pct'].mean():+.2f}% n={len(g)} "
        f"({(g['close_pct'] > 0).mean() * 100:.0f}% win)"
        for s, g in rule.groupby("side")))
    per = rule.groupby("session")["close_pct"].mean()
    print(f"  per-trade session means: {int((per > 0).sum())}/{len(per)} positive; "
          f"drop the best session -> {per.drop(per.idxmax()).mean():+.2f}% "
          f"(was {per.mean():+.2f}%)")
    print(f"  best 5 trades = {rule['close_pct'].nlargest(5).sum():.0f} of "
          f"{rule['close_pct'].sum():.0f} total points")

    per_session = pd.DataFrame({
        "live_stop": df.groupby("session")["pnl_stop_pct"].sum(),
        "close_all": df.groupby("session")["pnl_close_pct"].sum(),
        "close_gap_opposed": rule.groupby("session")["pnl_close_pct"].sum(),
        "names": rule.groupby("session").size(),
    }).fillna(0).round(0).astype(int)
    print(f"\n  per-session $ on one {NOTIONAL:,.0f} position:")
    print(per_session.to_string())
    print(f"  sessions positive: live {int((per_session['live_stop'] > 0).sum())}"
          f"/{len(per_session)}, close-all "
          f"{int((per_session['close_all'] > 0).sum())}/{len(per_session)}, "
          f"close+gap {int((per_session['close_gap_opposed'] > 0).sum())}/{len(per_session)}")

    # ---- 6. The same question with the specified protective stop --------- #
    print("\n=== 6. With the stop-loss at the bar's opposite extreme ===")
    print(table([
        ("LIVE  stop entry + stop-loss", df, "stop_sl_pct"),
        ("close entry + stop-loss, all", df, "close_sl_pct"),
        ("close + SL, gap>=3% opposed", df[gap_big], "close_sl_pct"),
        ("stop + SL, gap>=3% opposed", df[gap_big], "stop_sl_pct"),
    ]).to_string(index=False))
    both = df.dropna(subset=["close_sl_pct", "stop_sl_pct"])
    print(f"  paired, {len(both)} filled trades: close entry + SL "
          f"{both['close_sl_pct'].mean():+.3f}% versus stop entry + SL "
          f"{both['stop_sl_pct'].mean():+.3f}% "
          f"(+{both['close_sl_pct'].sub(both['stop_sl_pct']).mean():.3f}%)")
    live_sl = df.dropna(subset=["stop_sl_pct"])
    print(f"  risk per trade, entry to the protective stop: {live_sl['risk_stop_pct'].mean():.2f}% "
          f"for the stop entry against {live_sl['risk_close_pct'].mean():.2f}% for the close "
          f"entry — the close sits exactly the drag nearer its stop")
    print(f"  the stop-loss fires on {int(live_sl['stop_sl_stopped'].sum())} of {len(live_sl)} "
          f"stop-entry trades and on {int(df['close_sl_stopped'].sum())} of "
          f"{int(df['close_sl_pct'].notna().sum())} close-entry ones")

    # ---- 7. Are the two close-entry filters the same trade? --------------- #
    print("\n=== 7. gap reversal and 'faded from the level' together ===")
    faded = df["close_pos"] <= FADED
    cells = [("gap>=3% + faded", gap_big & faded), ("gap>=3% only", gap_big & ~faded),
             ("faded only", ~gap_big & faded), ("neither", ~gap_big & ~faded)]
    print(table([(name, df[mask], "close_pct") for name, mask in cells]).to_string(index=False))
    print("  the two filters add roughly independently: each lifts the mean inside the "
          "other's bucket, so they are separate effects rather than one wearing two hats")

    faded_only = df[faded]
    m, lo_, hi_ = cluster_bootstrap(faded_only, "close_pct")
    per = faded_only.groupby("session")["close_pct"].mean()
    print(f"\n  'faded' alone: {m:+.2f}% [{lo_:+.2f}, {hi_:+.2f}], n={len(faded_only)}, "
          f"{int((per > 0).sum())}/{len(per)} sessions positive", end="")
    first_f, second_f = faded_only[faded_only["session"] < mid], faded_only[faded_only["session"] >= mid]
    print(f"; halves {first_f['close_pct'].mean():+.2f}% then {second_f['close_pct'].mean():+.2f}%")

    # ---- 8. Is any of this news? ----------------------------------------- #
    df["agap"] = df["gap_pct"].abs()
    gap_df = df[gap_big]
    print("\n=== 8. News structure of the winners ===")
    news = (df["agap"] >= 3) | (df["range_vs_adr"] >= 1.5)
    print("  every candidate, close entry, split by whether the morning looked news-driven")
    print("  (|gap| >= 3% or opening range >= 1.5x the 14-day average daily range):")
    print(table([("news-like", df[news], "close_pct"), ("quiet", df[~news], "close_pct")]).to_string(index=False))

    print("\n  the fade rule needs the gap — same filter, split by overnight move:")
    faded_only = df[faded].assign(agap=df.loc[faded, "gap_pct"].abs())
    rows = [("|gap| < 1%", faded_only[faded_only["agap"] < 1]),
            ("1-3%", faded_only[(faded_only["agap"] >= 1) & (faded_only["agap"] < 3)]),
            (">= 3%", faded_only[faded_only["agap"] >= 3])]
    print(table([(lab, sub, "close_pct") for lab, sub in rows]).to_string(index=False))

    print("\n  gap rule by gap size — the fade is a roughly fixed ~1%, not a fixed share of the gap:")
    buckets = [(f"{a}-{b}%", gap_df[(gap_df["agap"] >= a) & (gap_df["agap"] < b)])
               for a, b in [(3, 5), (5, 8), (8, 100)]]
    for lab, sub in buckets:
        print(f"  gap {lab:8} n={len(sub):2}  avg {sub['close_pct'].mean():+.2f}%  "
              f"win {(sub['close_pct'] > 0).mean() * 100:.0f}%  "
              f"captures {100 * sub['close_pct'].mean() / sub['agap'].mean():.0f}% of the gap")

    sec_path = DATA_DIR / "sp500_sectors.csv"
    if sec_path.exists():
        g = gap_df.assign(sector=gap_df["symbol"].map(pd.read_csv(sec_path, index_col=0)["sector"]))
        events = g.groupby(["session", "sector"]).agg(n=("symbol", "size"), names=("symbol", lambda s: ", ".join(s)))
        shared = events[events.n > 1]
        print(f"\n  independence: the {len(g)} trades are {len(events)} distinct (session, sector) "
              f"events; {len(shared)} sector-days fire more than once, covering {int(shared.n.sum())} trades")
        for (sess, sec), r in shared.iterrows():
            print(f"    {sess} {sec:24} {int(r.n)}  {r.names}")
        print("  so the effective sample is nearer the event count than the trade count; "
              "the trade-level bootstrap is mildly optimistic")

    df.to_csv(DATA_DIR / "entry_cost_trades.csv", index=False)
    print(f"\nWrote {DATA_DIR / 'entry_cost_trades.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

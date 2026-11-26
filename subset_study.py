"""Is there any subset of the RVOL candidates with a positive base rate?

The 21-session hold-out (see vwap_stop_study.py) put the bias + doji stop entry at
-0.11% per trade, PF 0.89. No exit rule fixes that, so this asks a different
question: do the features known at 09:35 separate the winners from the losers?
If they do, the rule should be traded on a subset, not on all 20 names.

Everything is measured on the cached 5m/1d history, so this is the same hold-out
sample as vwap_stop_study.py: 5 Oct - 2 Nov 2026, top 20 by RVOL each session.

Features (all known when the opening bar closes):
    rvol            opening-bar volume / 14-day average daily volume
    gap_pct         open vs prior close
    bar_pct         opening bar's own move
    adx14           Wilder ADX on the daily chart, prior day
    adr14_pct       14-day average daily range, % of price
    open_range_pct  opening bar's range, % of its open
    range_vs_adr    that range as a fraction of the daily ADR
    dollar_vol      14-day average dollar volume
    price           share price
    ema20_aligned   trade side agrees with the daily EMA20
    trigger_min     minutes after 09:35 until the stop filled
    breadth_0935    share of names above their prior close at 09:35
    spy_0935_pct    SPY's move at 09:35

Three passes: single-feature quartiles, discrete cuts, then an exhaustive
two-condition search scored against a within-session permutation null so the
best-looking combination has to beat what 300 random searches would find.

Usage:
    python subset_study.py
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from filter_research import INDEX_SYMBOLS, TOP, symbol_panel
from orb_entry_study import session_bars
from orb_stop import settle
from top_volume import DATA_DIR, load_universe

PERMUTATIONS = 400
MIN_COMBO_N = 40


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def build_trades() -> pd.DataFrame:
    symbols = [e["symbol"] for e in load_universe(None)] + sorted(INDEX_SYMBOLS)
    panels = {}
    for sym in symbols:
        p = symbol_panel(sym)
        if p is not None and not p.empty:
            panels[sym] = p

    stocks = {k: v for k, v in panels.items() if k not in INDEX_SYMBOLS}
    everything = pd.concat(stocks.values(), ignore_index=True)
    breadth = (everything.groupby("session")
               .agg(breadth_0935=("above_prev_0935", "mean"),
                    names=("symbol", "nunique"))
               .reset_index())
    breadth = breadth[breadth["names"] >= 400]

    spy = panels.get("SPY")
    if spy is not None:
        s = spy[["session", "entry", "prior_close"]].copy()
        s["spy_0935_pct"] = (s["entry"] / s["prior_close"] - 1) * 100
        breadth = breadth.merge(s[["session", "spy_0935_pct"]], on="session", how="left")

    picks = (everything.sort_values("rvol", ascending=False)
             .groupby("session").head(TOP).reset_index(drop=True))
    picks = picks.merge(breadth[["session", "breadth_0935", "spy_0935_pct"]],
                        on="session", how="left")

    rows = []
    for rec in picks.itertuples():
        bars = session_bars(rec.symbol, rec.session)
        if not bars or len(bars) < 2:
            continue
        row, _status = settle(rec.symbol, rec.session, 10_000.0,
                              candle_bias=True, min_body=0.25,
                              bars=bars, close_px=rec.exit)
        if not row:
            continue
        side_sign = 1.0 if row["side"] == "LONG" else -1.0
        bar_range = (rec.high - rec.low) / rec.open * 100
        rows.append({
            **row,
            "rvol": rec.rvol,
            "gap_pct": rec.gap_pct,
            "adx14": rec.adx14,
            "adr14_pct": rec.adr14_pct,
            "atr14_pct": rec.atr14_pct,
            "open_range_pct": bar_range,
            "range_vs_adr": bar_range / rec.adr14_pct if rec.adr14_pct else np.nan,
            "dollar_vol": rec.dvol14 * rec.entry,
            "price": rec.entry,
            "dist_ema20_pct": (rec.entry / rec.ema20 - 1) * 100,
            "ema20_aligned": np.sign(rec.entry - rec.ema20) == side_sign,
            "gap_aligned": np.sign(rec.gap_pct) == side_sign,
            "breadth_0935": rec.breadth_0935,
            "spy_0935_pct": rec.spy_0935_pct,
            "trigger_min": row["minutes_after_open"],
            "close_entry_pct": side_sign * (rec.exit / rec.entry - 1) * 100,
        })
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #
def score(sub: pd.DataFrame) -> dict:
    s = sub["move_pct"]
    wins, losses = s[s > 0], s[s < 0]
    per_session = sub.groupby("session")["move_pct"].mean()
    return {
        "n": len(s),
        "sessions": len(per_session),
        "win%": round((s > 0).mean() * 100, 1) if len(s) else np.nan,
        "avg%": round(s.mean(), 2) if len(s) else np.nan,
        "median%": round(s.median(), 2) if len(s) else np.nan,
        "avg_win": round(wins.mean(), 2) if len(wins) else np.nan,
        "avg_loss": round(losses.mean(), 2) if len(losses) else np.nan,
        "PF": round(wins.sum() / abs(losses.sum()), 2) if losses.sum() else np.inf,
        "worst": round(s.min(), 2) if len(s) else np.nan,
        "sess_pos": f"{int((per_session > 0).sum())}/{len(per_session)}",
        "P&L$": round(sub["pnl_on_notional"].sum()) if len(sub) else 0,
    }


# Trade-level features only. Breadth and SPY are constant inside a session, so
# they are handled as session-level series further down instead of being
# bucketed into fake trade groups.
NUMERIC = ["rvol", "gap_pct", "bar_pct", "adx14", "adr14_pct", "open_range_pct",
           "range_vs_adr", "dollar_vol", "price"]


def quartiles(df: pd.DataFrame) -> pd.DataFrame:
    out = []
    for col in NUMERIC:
        x = df[col]
        if x.notna().sum() < 40 or x.nunique() < 4:
            continue
        try:
            bucket = pd.qcut(x, 4, duplicates="drop")
        except ValueError:
            continue
        for interval, sub in df.groupby(bucket, observed=True):
            out.append({"feature": col,
                        "range": f"{interval.left:.2f} .. {interval.right:.2f}",
                        **score(sub)})

    # Trigger delay is on a 5-minute grid, which collapses qcut's edges, so it
    # gets fixed bins instead.
    bins = pd.cut(df["trigger_min"], [0, 15, 30, 60, 10_000],
                  labels=["<=15m", "15-30m", "30-60m", ">60m"])
    for label, sub in df.groupby(bins, observed=True):
        out.append({"feature": "trigger_min", "range": str(label), **score(sub)})
    return pd.DataFrame(out)


def conditions(df: pd.DataFrame) -> dict[str, pd.Series]:
    c: dict[str, pd.Series] = {}
    for t in (2, 3, 4, 6, 8):
        c[f"rvol>={t}"] = df["rvol"] >= t
    for t in (2, 4):
        c[f"rvol<{t}"] = df["rvol"] < t
    for t in (1, 2, 3):
        c[f"|gap|>={t}"] = df["gap_pct"].abs() >= t
    c["gap aligned"] = df["gap_aligned"]
    c["gap opposed"] = ~df["gap_aligned"]
    for t in (0.5, 1, 2):
        c[f"|bar|>={t}%"] = df["bar_pct"].abs() >= t
    for t in (20, 25, 30):
        c[f"adx>={t}"] = df["adx14"] >= t
    c["adx<20"] = df["adx14"] < 20
    for t in (2, 3, 4):
        c[f"adr>={t}%"] = df["adr14_pct"] >= t
    c["range<=0.6xADR"] = df["range_vs_adr"] <= 0.6
    c["range>=1.0xADR"] = df["range_vs_adr"] >= 1.0
    for t in (50e6, 200e6, 1e9):
        c[f"$vol>={t/1e6:.0f}M"] = df["dollar_vol"] >= t
    c["price>=$50"] = df["price"] >= 50
    c["ema20 aligned"] = df["ema20_aligned"]
    c["trigger<=15m"] = df["trigger_min"] <= 15
    c["trigger>=60m"] = df["trigger_min"] >= 60
    c["LONG"] = df["side"] == "LONG"
    c["SHORT"] = df["side"] == "SHORT"
    c["breadth>=0.55 aligned"] = pd.Series(
        np.where(df["side"] == "LONG", df["breadth_0935"] >= 0.55,
                 df["breadth_0935"] <= 0.45), index=df.index)
    c["SPY 09:35 aligned"] = np.sign(df["bar_pct"]) == np.sign(df["spy_0935_pct"])
    return {k: v.fillna(False).astype(bool) for k, v in c.items()}


def pair_grid(df: pd.DataFrame) -> tuple[list[str], np.ndarray]:
    conds = conditions(df)
    names = list(conds)
    masks, labels = [], []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            m = (conds[a] & conds[b]).to_numpy()
            if m.sum() >= MIN_COMBO_N and m.sum() < len(df):
                labels.append(f"{a} + {b}")
                masks.append(m)
    return labels, np.vstack(masks).astype(float) if masks else np.empty((0, len(df)))


def permutation_null(M: np.ndarray, y: np.ndarray, sessions: np.ndarray,
                     observed: float, rng: np.random.Generator) -> float:
    """P(best of the same search beats `observed`) with returns shuffled inside
    each session, so the day-level structure that the search could latch onto is
    preserved but the link between features and outcomes is broken."""
    groups = [np.flatnonzero(sessions == s) for s in np.unique(sessions)]
    counts = M.sum(axis=1)
    best = []
    for _ in range(PERMUTATIONS):
        yp = y.copy()
        for idx in groups:
            yp[idx] = rng.permutation(y[idx])
        avg = (M @ yp) / counts
        best.append(np.nanmax(avg))
    return float(np.mean(np.array(best) >= observed))


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> int:
    df = build_trades()
    if df.empty:
        print("no trades")
        return 1
    print(f"{len(df)} filled trades over {df['session'].nunique()} sessions "
          f"({df['session'].min()} .. {df['session'].max()})")
    base = score(df)
    print(f"baseline (all trades): {base}")

    print("\n=== Single features, quartiles (n, win%, avg%, PF, sessions positive) ===")
    q = quartiles(df)
    q = q.sort_values(["feature", "range"])
    print(q[["feature", "range", "n", "win%", "avg%", "median%", "PF", "worst",
             "sess_pos", "P&L$"]].to_string(index=False))
    q.to_csv(DATA_DIR / "subset_study_buckets.csv", index=False)

    print("\n=== Quick check: does the close entry show the same picture? ===")
    print(f"close entry avg {df['close_entry_pct'].mean():+.3f}% vs stop entry "
          f"{df['move_pct'].mean():+.3f}%  (n={len(df)})")

    print("\n=== Session-level features (21 sessions, not trade buckets) ===")
    sess = (df.groupby("session")
            .agg(mean_move=("move_pct", "mean"), n=("move_pct", "size"),
                 breadth=("breadth_0935", "first"), spy=("spy_0935_pct", "first")))
    for col in ("breadth", "spy"):
        r = sess[[col, "mean_move"]].corr(method="spearman").iloc[0, 1]
        groups = pd.qcut(sess[col], 3, labels=["low", "mid", "high"])
        by = sess.groupby(groups, observed=True)["mean_move"].agg(avg="mean", n="count")
        print(f"  {col:8} spearman {r:+.2f} | session mean return by tercile: "
              + "  ".join(f"{k} {v.avg:+.2f}% (n={int(v.n)} sessions)"
                          for k, v in by.iterrows()))

    labels, M = pair_grid(df)
    y = df["move_pct"].to_numpy()
    sessions = df["session"].to_numpy()
    counts = M.sum(axis=1)
    avg = (M @ y) / counts
    win = (M @ (y > 0)) / counts * 100
    pnl = M @ df["pnl_on_notional"].to_numpy()
    close_avg = (M @ df["close_entry_pct"].to_numpy()) / counts
    combos = pd.DataFrame({"subset": labels, "n": counts.astype(int),
                           "win%": win.round(1), "avg%": avg.round(2),
                           "close_avg%": close_avg.round(2),
                           "P&L$": pnl.round()}).sort_values("avg%", ascending=False)

    def sessions_positive(mask: np.ndarray) -> str:
        s = df[mask.astype(bool)].groupby("session")["move_pct"].mean()
        return f"{int((s > 0).sum())}/{len(s)}"

    print(f"\n=== Two-condition subsets (tested {len(combos)}, n>={MIN_COMBO_N}) ===")
    show = combos.head(12).copy()
    show["sess_pos"] = [sessions_positive(M[i]) for i in combos.head(12).index]
    print(show.to_string(index=False))
    print("\nWorst 4, for reference:")
    print(combos.tail(4).to_string(index=False))
    combos.to_csv(DATA_DIR / "subset_study_combos.csv", index=False)

    best_i = combos.index[0]
    best_avg = float(combos["avg%"].iloc[0])
    p = permutation_null(M, y, sessions, best_avg, np.random.default_rng(11))
    print(f"\nBest subset averages {best_avg:+.2f}%/trade. Within-session permutation "
          f"null over {PERMUTATIONS} shuffles: P(best of {len(combos)} searches >= that) "
          f"= {p:.2f}")

    # Per-session detail for the best few, so a one-day animal is visible.
    print("\nPer-session mean for the top 3 subsets:")
    detail = pd.DataFrame({
        labels[i][:48]: df[M[i].astype(bool)].groupby("session")["move_pct"].mean()
        for i in combos.index[:3]})
    print(detail.round(2).to_string())

    sd = df["move_pct"].std()
    print(f"\nStandard error of a mean on this sample: {sd:.2f}/sqrt(n) -> "
          f"{sd / np.sqrt(65):.2f}% for an n=65 bucket, "
          f"{sd / np.sqrt(len(df)):.2f}% for all {len(df)} trades")

    print("\n=== Gap family: is 'gap opposed' a real effect? ===")
    bands = pd.cut(df["gap_pct"].abs(), [0, 1, 3, 100], labels=["<1%", "1-3%", ">=3%"])
    grid = []
    for (aligned, band), sub in df.groupby([df["gap_aligned"], bands], observed=True):
        grid.append({"gap": f"{'aligned' if aligned else 'opposed'} {band}", **score(sub)})
    print(pd.DataFrame(grid)[["gap", "n", "win%", "avg%", "median%", "PF", "worst"]].to_string(index=False))

    sessions_sorted = sorted(df["session"])
    mid = sessions_sorted[len(sessions_sorted) // 2]
    print(f"\nSplit-half stability (first half ends {mid}):")
    family = {
        "gap opposed (all)": ~df["gap_aligned"],
        "|gap|>=3 + opposed": (~df["gap_aligned"]) & (df["gap_pct"].abs() >= 3),
        "gap opposed + SHORT": (~df["gap_aligned"]) & (df["side"] == "SHORT"),
        "gap opposed + adx<20": (~df["gap_aligned"]) & (df["adx14"] < 20),
        "gap aligned (control)": df["gap_aligned"],
    }
    for name, mask in family.items():
        a, b = df[mask & (df["session"] < mid)], df[mask & (df["session"] >= mid)]
        print(f"  {name:22} first {len(a):3} trades {a['move_pct'].mean():+.2f}% "
              f"({(a['move_pct'] > 0).mean() * 100:.0f}% win)   "
              f"second {len(b):3} trades {b['move_pct'].mean():+.2f}% "
              f"({(b['move_pct'] > 0).mean() * 100:.0f}% win)")

    print("\nConcentration of the best family cell:")
    cell = df[(~df["gap_aligned"]) & (df["gap_pct"].abs() >= 3)]
    per = cell.groupby("session")["move_pct"].mean()
    print(f"  n={len(cell)} over {len(per)} sessions, {int((per > 0).sum())} sessions positive; "
          f"dropping its best session leaves {per.drop(per.idxmax()).mean():+.2f}% "
          f"(vs {per.mean():+.2f}%)")
    print(f"  its 5 best trades make up {cell['move_pct'].nlargest(5).sum():.0f} of "
          f"{cell['move_pct'].sum():.0f} total points")

    # Whole-distribution test: does any single feature separate the outcomes?
    print("\nSpread between a feature's best and worst quartile (avg%):")
    spread = (q.groupby("feature")["avg%"].agg(["min", "max", "count"])
              .assign(spread=lambda d: d["max"] - d["min"])
              .sort_values("spread", ascending=False))
    print(spread.round(2).to_string())

    df.to_csv(DATA_DIR / "subset_study_trades.csv", index=False)
    print(f"\nWrote {DATA_DIR / 'subset_study_trades.csv'} and the two summary CSVs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

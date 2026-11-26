"""Out-of-sample check of the floored VWAP stop on the 21-session cache.

The floor was picked on 2-6 Nov. This replays the same candidates from the
build_cache.py history (5 Oct - 2 Nov, 21 sessions) through orb_stop.settle so
the stop variants are judged on sessions that played no part in choosing them.

Read-only: no network, no refetching, everything comes from data/cache.

Variants
    C  candle bias + doji filter, hold to the official close (baseline)
    D  C + stop at the opposite extreme of the opening bar
    I  C + VWAP stop, 1 sigma, sigma floored at 0.5x the opening range
    J  C + VWAP stop, 1 sigma, sigma floored at 1.0x the opening range
    H  C + VWAP band as a profit exit (arms 1 sigma out, exits on the VWAP cross)

Usage:
    python build_cache.py          # once, resumable
    python vwap_stop_study.py
"""

from __future__ import annotations

import math

import pandas as pd

from filter_research import INDEX_SYMBOLS, TOP, symbol_panel
from orb_entry_study import session_bars
from orb_stop import settle
from top_volume import DATA_DIR, load_universe

VARIANTS = {
    "C  no stop": {},
    "C0 no doji filter": {"min_body": 0.0},
    "D  bar-extreme stop": {"stop_loss": True},
    "I  VWAP 1s, floor 0.5x": {"vwap_stop": True, "vwap_k": 1.0, "vwap_floor": 0.5},
    "J  VWAP 1s, floor 1.0x": {"vwap_stop": True, "vwap_k": 1.0, "vwap_floor": 1.0},
    "J0 floor 1.0x, no doji": {"vwap_stop": True, "vwap_k": 1.0, "vwap_floor": 1.0,
                               "min_body": 0.0},
    "H  VWAP profit exit": {"vwap_trail": True, "trail_arm": 1.0, "trail_exit": "vwap"},
}


def summarize(df: pd.DataFrame, label: str) -> dict:
    s = df["move_pct"]
    wins, losses = s[s > 0], s[s < 0]
    exits = df["exit_kind"].isin(["stop", "trail"])
    return {
        "variant": label,
        "trades": len(df),
        "win%": round((s > 0).mean() * 100, 1),
        "avg%": round(s.mean(), 2),
        "median%": round(s.median(), 2),
        "avg_win": round(wins.mean(), 2),
        "avg_loss": round(losses.mean(), 2),
        "PF": round(wins.sum() / abs(losses.sum()), 2) if losses.sum() else float("inf"),
        "worst": round(s.min(), 2),
        "stops": int(exits.sum()),
        "P&L$": round(df.loc[~exits, "pnl_on_notional"].sum()
                      + df.loc[exits, "pnl_on_notional"].sum()),
    }


def main() -> int:
    symbols = [e["symbol"] for e in load_universe(None)] + sorted(INDEX_SYMBOLS)
    panels = {}
    for sym in symbols:
        p = symbol_panel(sym)
        if p is not None and not p.empty:
            panels[sym] = p
    stocks = {k: v for k, v in panels.items() if k not in INDEX_SYMBOLS}
    everything = pd.concat([p.assign(symbol_=p["symbol"]) for p in stocks.values()],
                           ignore_index=True)
    picks = (everything.sort_values("rvol", ascending=False)
             .groupby("session").head(TOP).reset_index(drop=True))
    print(f"panels: {len(panels)} symbols; candidates: {len(picks)} over "
          f"{picks['session'].nunique()} sessions "
          f"({min(picks['session'])} to {max(picks['session'])})")

    rows, missing = [], 0
    for rec in picks.itertuples():
        bars = session_bars(rec.symbol, rec.session)
        if not bars or len(bars) < 2:
            missing += 1
            continue
        for label, kwargs in VARIANTS.items():
            row, _status = settle(rec.symbol, rec.session, 10_000.0,
                                  candle_bias=True, min_body=kwargs.pop("min_body", 0.25),
                                  bars=bars, close_px=rec.exit, **kwargs)
            if row:
                rows.append({**row, "variant": label, "rvol": rec.rvol})

    df = pd.DataFrame(rows)
    if missing:
        print(f"(skipped {missing} candidates with no cached session bars)")

    summary = pd.DataFrame([summarize(df[df["variant"] == v], v) for v in VARIANTS])
    print("\nPooled, 5 Oct - 2 Nov 2026, $10k per position:")
    print(summary.to_string(index=False))

    # Paired comparison against the no-stop baseline on trades both sides took.
    base = df[df["variant"] == "C  no stop"].set_index(["session", "symbol"])
    print("\nPaired against C on the same trades:")
    for v in list(VARIANTS)[1:]:
        d = df[df["variant"] == v].set_index(["session", "symbol"])
        common = d.index.intersection(base.index)
        delta = (d.loc[common, "move_pct"] - base.loc[common, "move_pct"]).dropna()
        se = delta.std(ddof=1) / math.sqrt(len(delta)) if len(delta) > 1 else float("nan")
        t = delta.mean() / se if se else float("nan")
        print(f"  {v:24} n={len(delta):3}  delta {delta.mean():+.3f}% "
              f"(se {se:.3f}, t {t:+.2f})  better on {int((delta > 0).sum())} trades, "
              f"worse on {int((delta < 0).sum())}")

    print("\nPer-session average %, and how often the variant beat C:")
    piv = df.pivot_table(index="session", columns="variant", values="move_pct", aggfunc="mean")
    print(piv.round(2).to_string())
    for v in list(VARIANTS)[1:]:
        beats = int((piv[v] > piv["C  no stop"]).sum())
        print(f"  {v:24} beat C in {beats}/{len(piv)} sessions, "
              f"leave-one-out range {piv[v].mean():+.2f}% -> "
              f"{(piv[v].sum() - piv[v].max()) / (len(piv) - 1):+.2f}% (dropping best)")

    out = DATA_DIR / "vwap_stop_study.csv"
    df.to_csv(out, index=False)
    summary.to_csv(DATA_DIR / "vwap_stop_study_summary.csv", index=False)
    piv.round(3).to_csv(DATA_DIR / "vwap_stop_study_by_session.csv")
    print(f"\nWrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

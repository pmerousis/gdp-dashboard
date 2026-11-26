"""Compare the opening-range trade variants over the live sessions.

Variants (all $10,000 per position, exit at the official close unless stopped):

  close       enter at the 09:35 close, side from the opening bar's colour
  oco         both stops armed, first touch wins, no touch = no trade
  bias        only the stop matching the bar's colour, doji = no trade
  bias+sl     bias + protective stop at the opposite extreme of the opening bar
  vwaptrail   bias + VWAP band used as a profit exit that arms 1 sigma out
  vwapf05/10  bias + VWAP stop whose sigma is floored at 0.5x / 1.0x the opening range

Usage:
    python compare_variants.py
"""

from __future__ import annotations

import pandas as pd

from top_volume import DATA_DIR

SESSIONS = ["2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05", "2026-11-06"]

FILES = {
    "close": {
        "2026-11-02": DATA_DIR / "orb_pnl.csv",
        **{s: DATA_DIR / f"orb_pnl_{s}.csv" for s in SESSIONS[1:]},
    },
    "oco": {s: DATA_DIR / f"orb_stop_{s}.csv" for s in SESSIONS},
    "bias": {s: DATA_DIR / f"orb_bias_{s}.csv" for s in SESSIONS},
    "bias+sl": {s: DATA_DIR / f"orb_sl_{s}.csv" for s in SESSIONS},
    "vwaptrail": {s: DATA_DIR / f"orb_vwaptrail_{s}.csv" for s in SESSIONS},
    "vwapf05": {s: DATA_DIR / f"orb_vwapf05_{s}.csv" for s in SESSIONS},
    "vwapf10": {s: DATA_DIR / f"orb_vwapf10_{s}.csv" for s in SESSIONS},
}

LABELS = {
    "close": "A  close 09:35",
    "oco": "B  OCO both stops",
    "bias": "C  direction stop + doji",
    "bias+sl": "D  C + stop loss at opposite extreme",
    "vwaptrail": "H  C + VWAP band as profit exit",
    "vwapf05": "I  C + VWAP stop, sigma floor 0.5x range",
    "vwapf10": "J  C + VWAP stop, sigma floor 1.0x range",
}


def load(variant: str) -> pd.DataFrame:
    frames = []
    for s, path in FILES[variant].items():
        df = pd.read_csv(path)
        df["session"] = s
        df["variant"] = variant
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


def main() -> int:
    all_df = pd.concat([load(v) for v in FILES], ignore_index=True)

    print("=" * 108)
    print("POOLED over 2-6 Nov 2026 (5 sessions; 6 Nov marked intraday)")
    print("=" * 108)
    rows = []
    for v, label in LABELS.items():
        d = all_df[all_df["variant"] == v]
        pnl = d["pnl_on_notional"].sum()
        wins, losses = d.loc[d["move_pct"] > 0, "move_pct"], d.loc[d["move_pct"] < 0, "move_pct"]
        gross_win, gross_loss = wins.sum(), -losses.sum()
        per_sess = d.groupby("session")["pnl_on_notional"].sum()
        rows.append({
            "variant": label,
            "trades": len(d),
            "win%": round(len(wins) / len(d) * 100, 1),
            "avg%": round(d["move_pct"].mean(), 2),
            "median%": round(d["move_pct"].median(), 2),
            "avg_win%": round(wins.mean(), 2),
            "avg_loss%": round(losses.mean(), 2),
            "profit_factor": round(gross_win / gross_loss, 2),
            "best%": round(d["move_pct"].max(), 1),
            "worst%": round(d["move_pct"].min(), 1),
            "P&L $": round(pnl),
            "ret_on_capital%": round(pnl / (len(d) * 10_000) * 100, 2),
            "sessions>0": f"{int((per_sess > 0).sum())}/5",
        })
    print(pd.DataFrame(rows).to_string(index=False))

    print("\nPer-session P&L ($10k per position):")
    per = all_df.pivot_table(index="session", columns="variant",
                             values="pnl_on_notional", aggfunc="sum").round(0)
    per = per[[c for c in LABELS if c in per.columns]].rename(columns=LABELS)
    per["trades C/D"] = (
        all_df[all_df["variant"] == "bias"].groupby("session").size().astype(str)
        + "/" +
        all_df[all_df["variant"] == "bias+sl"].groupby("session").size().astype(str))
    print(per.to_string())

    print("\nPer-session trade count and win rate:")
    for v, label in LABELS.items():
        d = all_df[all_df["variant"] == v]
        line = "  ".join(
            f"{s[5:]}: {len(g)}t {len(g[g['move_pct'] > 0])}w {g['move_pct'].mean():+.2f}%"
            for s, g in d.groupby("session"))
        print(f"{label:42s} {line}")

    base = all_df[all_df["variant"] == "bias"].set_index(["session", "symbol"])
    for v in ("bias+sl", "vwaptrail", "vwapf05", "vwapf10"):
        d = all_df[all_df["variant"] == v]
        stops = d[d["exit_kind"].isin(["stop", "trail"])]
        if stops.empty:
            continue
        idx = pd.MultiIndex.from_arrays([stops["session"], stops["symbol"]])
        held = base.reindex(idx)["move_pct"].values
        delta = stops["move_pct"].values - held
        dist = stops["stop_distance_pct"].median()
        extra = f", median stop distance at entry {dist:.2f}%" if pd.notna(dist) else ""
        print(f"\n{LABELS[v]}: {len(stops)}/{len(d)} stopped ({len(stops) / len(d) * 100:.0f}%), "
              f"avg stop {stops['move_pct'].mean():+.2f}%{extra}")
        print(f"   vs holding to the close: {int((delta > 0).sum())} stops saved money "
              f"({delta[delta > 0].sum():+.1f}%), {int((delta < 0).sum())} cost money "
              f"({delta[delta < 0].sum():+.1f}%), net {delta.sum():+.1f}%")
        print(f"   {int((held > 0).sum())} of those {len(stops)} would have closed profitable")

    out = DATA_DIR / "variant_comparison.csv"
    all_df.to_csv(out, index=False)
    pd.DataFrame(rows).to_csv(DATA_DIR / "variant_comparison_summary.csv", index=False)
    print(f"\nWrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

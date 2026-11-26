"""Does stop-entry (buy stop at the first bar's high, sell stop at its low)
beat entering at the 09:35 close?

Read-only. Uses the 21 sessions cached by build_cache.py, ranks each session's
top 20 by the same RVOL definition as relative_volume.py, and settles three
entry variants against the same official close:

    close  entry at the close of the 09:30-09:35 bar, side from the bar's colour
    oco    both stops armed, first touch fills, other cancels, no touch = no trade
    bias   only the stop matching the bar's colour, no touch = no trade

Usage:
    python build_cache.py         # once, resumable
    python orb_entry_study.py
"""

from __future__ import annotations

import pandas as pd

from filter_research import INDEX_SYMBOLS, TOP, bars_5m, load, symbol_panel
from top_volume import DATA_DIR, load_universe


def session_bars(symbol: str, session) -> list[dict] | None:
    payload = load(symbol, "5m")
    if not payload:
        return None
    df = bars_5m(payload)
    day = df[df["date"] == session].sort_values("ts")
    if day.empty:
        return None
    return day.to_dict("records")


def simulate(bars: list[dict], close_px: float) -> dict:
    """Return per-variant (side, entry, pnl_pct) for one session's opening bar."""
    opening = bars[0]
    hi, lo = opening["high"], opening["low"]
    out = {"close": None, "oco": None, "bias": None}
    if hi <= lo:
        return out

    colour = "LONG" if opening["close"] > opening["open"] else (
        "SHORT" if opening["close"] < opening["open"] else None)

    # close entry
    if colour:
        sign = 1.0 if colour == "LONG" else -1.0
        out["close"] = (colour, opening["close"],
                        sign * (close_px / opening["close"] - 1) * 100)

    # stop entry: first touch after the opening bar
    side = None
    for bar in bars[1:]:
        hit_hi, hit_lo = bar["high"] >= hi, bar["low"] <= lo
        if hit_hi and hit_lo:
            side = "LONG" if abs(bar["open"] - hi) <= abs(bar["open"] - lo) else "SHORT"
        elif hit_hi:
            side = "LONG"
        elif hit_lo:
            side = "SHORT"
        if side:
            break

    if side:
        level = hi if side == "LONG" else lo
        sign = 1.0 if side == "LONG" else -1.0
        pnl = sign * (close_px / level - 1) * 100
        out["oco"] = (side, level, pnl)
        if side == colour:
            out["bias"] = (side, level, pnl)
    return out


def main() -> int:
    symbols = [e["symbol"] for e in load_universe(None)] + sorted(INDEX_SYMBOLS)
    panels, failed = {}, []
    for sym in symbols:
        p = symbol_panel(sym)
        if p is None or p.empty:
            failed.append(sym)
        else:
            panels[sym] = p
    print(f"panels: {len(panels)} symbols ({len(failed)} failed)")

    everything = pd.concat([p.assign(symbol_=p["symbol"]) for s, p in panels.items()
                            if s not in INDEX_SYMBOLS], ignore_index=True)
    # Top N per session by RVOL, exactly like the scanner's ranking.
    picks = (everything.sort_values("rvol", ascending=False)
             .groupby("session").head(TOP).reset_index(drop=True))
    print(f"candidate trades: {len(picks)} over {picks['session'].nunique()} sessions")

    rows = []
    for rec in picks.itertuples():
        bars = session_bars(rec.symbol, rec.session)
        if not bars:
            continue
        sim = simulate(bars, rec.exit)
        if sim["close"] is None:
            continue
        row = {"symbol": rec.symbol, "session": rec.session, "rvol": rec.rvol,
               "bar_pct": rec.bar_pct, "exit": rec.exit}
        for variant in ("close", "oco", "bias"):
            v = sim[variant]
            row[f"{variant}_side"] = v[0] if v else None
            row[f"{variant}_pnl"] = v[2] if v else None
        rows.append(row)

    df = pd.DataFrame(rows)
    print(f"simulated: {len(df)}")

    print("\nPooled, one equal-weight unit per trade:")
    summary = []
    for variant in ("close", "oco", "bias"):
        s = df[f"{variant}_pnl"].dropna()
        n = len(s)
        summary.append({
            "entry": {"close": "close 09:35 (current)",
                      "oco": "OCO both stops",
                      "bias": "stop + candle bias"}[variant],
            "trades": n,
            "skipped_pct": round((len(df) - n) / len(df) * 100, 1),
            "win_pct": round((s > 0).mean() * 100, 1),
            "avg_pct": round(s.mean(), 3),
            "median_pct": round(s.median(), 3),
            "total_units": round(s.sum(), 1),
        })
    print(pd.DataFrame(summary).to_string(index=False))

    print("\nPer-session total (sum of % across that session's trades):")
    per = df.groupby("session")[["close_pnl", "oco_pnl", "bias_pnl"]].sum().round(2)
    per["sessions_better"] = (per["oco_pnl"] > per["close_pnl"]).astype(int)
    print(per.to_string())
    print(f"\nOCO beat the close entry in {int((per['oco_pnl'] > per['close_pnl']).sum())}"
          f"/{len(per)} sessions; bias variant in "
          f"{int((per['bias_pnl'] > per['close_pnl']).sum())}/{len(per)}")

    # Cost of entering at the extreme instead of the close, on trades that agreed
    agree = df.dropna(subset=["oco_pnl", "close_pnl"])
    agree = agree[agree["oco_side"] == agree["close_side"]]
    delta = agree["oco_pnl"] - agree["close_pnl"]
    print(f"\nSame side on {len(agree)} trades: stop entry costs "
          f"{delta.mean():+.3f}% per trade on average "
          f"(median {delta.median():+.3f}%)")
    flipped = df.dropna(subset=["oco_pnl", "close_pnl"])
    flipped = flipped[flipped["oco_side"] != flipped["close_side"]]
    fdelta = flipped["oco_pnl"] - flipped["close_pnl"]
    print(f"Side flipped on {len(flipped)} trades: stop entry gains "
          f"{fdelta.mean():+.3f}% per trade (median {fdelta.median():+.3f}%)")

    out = DATA_DIR / "orb_entry_study.csv"
    df.to_csv(out, index=False)
    per.to_csv(DATA_DIR / "orb_entry_study_by_session.csv")
    print(f"\nWrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

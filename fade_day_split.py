"""What separated the sessions the fades won from the sessions they lost?

Splits the gap>=3% opposed population by session P&L and reports only
features that are knowable at 09:35:00 ET, so anything that separates the
groups here is a candidate filter (not a fitted one).

Run: python3 fade_day_split.py
"""
import numpy as np
import pandas as pd
from pathlib import Path

from gap_band_scan import cached_5m, cached_daily

DATA = Path("data")

bars_5m = cached_5m


def daily(sym):
    return cached_daily(sym) or {}


def spy_day(sess, spy5, spy1):
    d = [b for b in spy5 if b["ts"].date() == sess]
    if len(d) < 6:
        return None
    op = d[0]["open"]
    r5 = d[0]["close"] / op - 1                      # 09:30-09:35, known at 09:35
    day = d[-1]["close"] / op - 1
    prev = None
    for k in sorted(spy1):
        if k < sess:
            prev = spy1[k]
    gap = (op / float(prev) - 1) if prev else np.nan
    r60 = d[11]["close"] / op - 1 if len(d) > 11 else np.nan   # 09:30-10:30
    hi = max(b["high"] for b in d)
    lo = min(b["low"] for b in d)
    close_loc = (d[-1]["close"] - lo) / (hi - lo) if hi > lo else np.nan
    return dict(spy_gap=gap * 100, spy_r5=r5 * 100, spy_day=day * 100,
                spy_r60=r60 * 100, spy_close_loc=close_loc * 100,
                spy_open_range=(d[0]["high"] - d[0]["low"]) / op * 100)


def main():
    df = pd.read_csv(DATA / "entry_cost_trades.csv", parse_dates=["session"])
    df["session"] = df.session.dt.date
    opp = df[((df.gap_pct > 0) & (df.side == "SHORT")) |
             ((df.gap_pct < 0) & (df.side == "LONG"))]
    big = opp[opp.gap_pct.abs() >= 3].copy()

    spy5, spy1 = bars_5m("SPY"), daily("SPY")
    rows = []
    for sess, g in big.groupby("session"):
        sd = spy_day(sess, spy5, spy1)
        if sd is None:
            continue
        signs = np.sign(g.gap_pct.values)
        mean_gap = float(g.gap_pct.mean())
        # the book's directional bet is against the gaps
        bet_dir = -np.sign(mean_gap) if mean_gap else 0.0
        rows.append(dict(
            session=sess, n=len(g),
            fade=float(g.pnl_close_pct.mean()),
            fade_sl=float(g.pnl_close_sl_pct.mean()),
            gaps_up=int((signs > 0).sum()), gaps_down=int((signs < 0).sum()),
            agree=float(abs(signs.mean())),           # 1.0 = all one side
            mean_gap=mean_gap, mean_absgap=float(g.gap_pct.abs().mean()),
            gap_sd=float(g.gap_pct.std(ddof=0)),
            rvol=float(g.rvol.median()),
            open_range=float(g.open_range_pct.mean()),
            range_adr=float(g.range_vs_adr.mean()),
            adx=float(g.adx14.mean()),
            body=float(g.body_frac.abs().mean()),
            bet_dir=bet_dir,
            **sd,
        ))
    t = pd.DataFrame(rows).sort_values("fade").reset_index(drop=True)
    # headwind: did the index move the way the gaps pointed (us = against it)?
    t["idx_headwind"] = np.sign(t.mean_gap) * t.spy_r5
    t["idx_headwind_day"] = np.sign(t.mean_gap) * t.spy_day

    pd.set_option("display.width", 200)
    cols = ["session", "n", "gaps_up", "gaps_down", "agree", "mean_gap",
            "mean_absgap", "rvol", "open_range", "spy_gap", "spy_r5",
            "idx_headwind", "spy_day", "idx_headwind_day", "fade", "fade_sl"]
    print("=== sessions sorted by fade P&L (gap>=3% opposed) ===")
    print(t[cols].round(2).to_string(index=False))

    t["win"] = t.fade > 0
    print("\n=== feature means: fade-positive vs fade-negative sessions ===")
    feats = ["n", "agree", "mean_absgap", "gap_sd", "rvol", "open_range",
             "range_adr", "adx", "spy_gap", "spy_r5", "idx_headwind",
             "spy_open_range", "spy_day", "idx_headwind_day", "fade", "fade_sl"]
    cmp = pd.DataFrame({
        "win_sessions": t[t.win][feats].mean(),
        "loss_sessions": t[~t.win][feats].mean(),
    })
    cmp["diff"] = cmp.win_sessions - cmp.loss_sessions
    print(cmp.round(2).to_string())
    print(f"\nsessions {len(t)}  positive {int(t.win.sum())}  negative {int((~t.win).sum())}")

    print("\n=== correlation with session fade P&L (Spearman) ===")
    for f in ["agree", "mean_absgap", "gap_sd", "rvol", "open_range",
              "range_adr", "adx", "spy_gap", "spy_r5", "idx_headwind",
              "spy_open_range", "spy_day", "idx_headwind_day"]:
        r = t[f].corr(t.fade, method="spearman")
        print(f"  {f:18} {r:+.2f}")
    return t


if __name__ == "__main__":
    main()

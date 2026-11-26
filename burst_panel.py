#!/usr/bin/env python3
"""Put the momentum-burst / episodic-pivot conditions on the fade book.

The burst system is a *long* selection system: TI65 (avgC7/avgC65 >= 1.05),
a 4% up day on higher volume, a dollar breakout, a 9M-share day, range
expansion, tight consolidation. Our book shorts names that gapped *up* and
bought names that gapped *down*, so the interesting question is whether those
burst conditions mark the fades that fail - i.e. whether we are shorting
momentum bursts and buying into downtrends.

Every feature is computed from bars that closed before the 09:35 entry
(daily closes through the previous session, plus the opening bar's own move),
so a filter built from them is tradeable. Nothing here reads the rest of the
trade's day.

    python3 burst_panel.py                 # panel -> data/burst_features_ext.csv
    python3 burst_panel.py --selftest
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
EXT = ROOT / "data" / "cache_ext"
BOOK = ROOT / "data" / "fade_book_ext.csv"
OUT = ROOT / "data" / "burst_features_ext.csv"
REPORT = ROOT / "data" / "burst_report.txt"
BIG_VOL = 9e6            # the EP scan's 9-million-share flag
TI = 1.05                # avgC7 / avgC65 threshold
RNG = np.random.default_rng(11)


# --------------------------------------------------------------------------- #
# daily features
# --------------------------------------------------------------------------- #
def daily_frame(symbol: str) -> pd.DataFrame | None:
    path = EXT / f"1d_{symbol.replace('^', '_')}.json"
    if not path.exists():
        return None
    raw = json.loads(path.read_text())
    n = len(raw["t"])
    vol = raw.get("v") or [0] * n
    df = pd.DataFrame({
        "date": pd.to_datetime(raw["t"], unit="s", utc=True)
                    .tz_convert("America/New_York").date,
        "o": raw["o"], "h": raw["h"], "l": raw["l"], "c": raw["c"],
        "v": vol,
    })
    return df.drop_duplicates("date").sort_values("date").reset_index(drop=True)


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    """Every column is shifted so the value at date d uses only dates < d."""
    c, h, l, v = df["c"], df["h"], df["l"], df["v"]
    rng = h - l
    ret = c.pct_change() * 100
    ti = c.rolling(7).mean() / c.rolling(65).mean()
    df["ti65"] = ti.shift(1)
    df["ti65_25"] = ti.shift(26)                  # same ratio, 25 bars earlier
    df["young_ti65"] = (df.ti65 >= TI) & (df.ti65_25 <= TI)
    df["uptrend"] = df.ti65 >= TI
    df["ret1"] = ret.shift(1)
    df["ret5"] = ((c / c.shift(5) - 1) * 100).shift(1)
    df["ret20"] = ((c / c.shift(20) - 1) * 100).shift(1)
    df["maxret10"] = ret.rolling(10).max().shift(1)
    df["burst10"] = df.maxret10 >= 4.0
    df["burst_yday"] = df.ret1 >= 4.0
    df["rexp_yday"] = rng.shift(1) / rng.rolling(10).mean().shift(2)
    df["range_exp_yday"] = df.rexp_yday >= 1.5
    df["cstrength_yday"] = ((c - l) / rng.replace(0, np.nan)).shift(1)
    df["volratio_yday"] = v.shift(1) / v.rolling(20).mean().shift(2)
    df["bigvol10"] = (v >= BIG_VOL).rolling(10).max().shift(1) == 1
    df["dist_h20"] = (c.shift(1) / h.rolling(20).max().shift(1) - 1) * 100
    df["dist_h65"] = (c.shift(1) / h.rolling(65).max().shift(1) - 1) * 100
    df["adr14"] = (((h - l) / c) * 100).rolling(14).mean().shift(1)
    df["prior_close"] = c.shift(1)
    df["gap_vs_adr"] = None
    return df


FEATURES = [
    "ti65", "ti65_25", "ret1", "ret5", "ret20", "maxret10", "rexp_yday",
    "cstrength_yday", "volratio_yday", "dist_h20", "dist_h65", "adr14",
    "gap_vs_adr", "move_0935",
]
FLAGS = ["uptrend", "young_ti65", "burst10", "burst_yday", "range_exp_yday",
         "bigvol10", "burst_at_0935"]


def build_panel() -> pd.DataFrame:
    book = pd.read_csv(BOOK)
    book["session"] = pd.to_datetime(book["session"]).dt.date
    book["move_0935"] = ((1 + book.gap_pct / 100) * (1 + book.bar_pct / 100) - 1) * 100
    book["burst_at_0935"] = book.move_0935 >= 4.0      # the "4% breakout" as of 09:35
    book["gap_vs_adr"] = book.gap_pct.abs() / book.open_range_pct.replace(0, np.nan)

    frames = {}
    rows = []
    for sym, grp in book.groupby("symbol"):
        d = daily_frame(sym)
        if d is None:
            continue
        d = add_features(d).set_index("date")
        frames[sym] = d
        for r in grp.itertuples():
            if r.session not in d.index:
                continue
            f = d.loc[r.session]
            rows.append({
                "symbol": sym, "session": r.session, "side": r.side,
                **{k: f[k] for k in FEATURES if k in d.columns and k != "move_0935"},
                **{k: bool(f[k]) if pd.notna(f[k]) else np.nan
                   for k in FLAGS if k in d.columns and k != "burst_at_0935"},
                "move_0935": r.move_0935, "burst_at_0935": r.burst_at_0935,
                "adr14": f["adr14"],
            })
    panel = pd.DataFrame(rows)
    # gap_vs_adr needs the book's gap, which the loop above did not carry
    panel = panel.drop(columns=["gap_vs_adr"], errors="ignore")
    panel["session"] = pd.to_datetime(panel["session"]).dt.date
    book["session"] = pd.to_datetime(book["session"]).dt.date
    panel = panel.merge(book[["symbol", "session", "side", "pnl", "gap_pct",
                              "rvol", "dollar_vol", "price"]],
                        on=["symbol", "session", "side"], how="left")
    panel["gap_vs_adr"] = panel.gap_pct.abs() / panel.adr14.replace(0, np.nan)
    return panel.sort_values(["session", "symbol"]).reset_index(drop=True)


# --------------------------------------------------------------------------- #
# statistics
# --------------------------------------------------------------------------- #
def cluster_ci(df: pd.DataFrame, value: str = "pnl", reps: int = 3000,
               stat: str = "mean") -> tuple[float, float, float]:
    groups = [g[value].dropna().to_numpy() for _, g in df.groupby("session")]
    groups = [g for g in groups if len(g)]
    if not groups:
        return np.nan, np.nan, np.nan
    fn = np.mean if stat == "mean" else np.median
    point = fn(np.concatenate(groups))
    idx = np.arange(len(groups))
    out = np.empty(reps)
    for i in range(reps):
        pick = RNG.choice(idx, size=len(idx), replace=True)
        out[i] = fn(np.concatenate([groups[j] for j in pick]))
    return point, *np.percentile(out, [2.5, 97.5])


def line(df: pd.DataFrame, label: str, w: int = 30) -> str:
    p, lo, hi = cluster_ci(df)
    n_s = df.session.nunique()
    return (f"{label:<{w}} {len(df):>4d} {n_s:>4d} {p:>+8.3f}% "
            f"[{lo:>+6.2f},{hi:>+6.2f}] med {df.pnl.median():>+6.2f}% "
            f"win {100 * (df.pnl > 0).mean():>4.1f}%")


def corr_ci(df: pd.DataFrame, col: str, reps: int = 2000) -> tuple[float, float, float]:
    d = df.dropna(subset=[col, "pnl"])
    if len(d) < 12:
        return np.nan, np.nan, np.nan
    x = d[col].rank().to_numpy()
    y = d.pnl.rank().to_numpy()

    def sp(sample_idx):
        a, b = x[sample_idx], y[sample_idx]
        if a.std() == 0 or b.std() == 0:
            return np.nan
        return float(np.corrcoef(a, b)[0, 1])

    point = sp(np.arange(len(d)))
    groups = list(d.groupby("session").indices.values())
    out = np.empty(reps)
    for i in range(reps):
        pick = RNG.integers(0, len(groups), len(groups))
        out[i] = sp(np.concatenate([groups[j] for j in pick]))
    out = out[~np.isnan(out)]
    return point, *np.percentile(out, [2.5, 97.5])


# --------------------------------------------------------------------------- #
# report
# --------------------------------------------------------------------------- #
def report(panel: pd.DataFrame) -> str:
    L = []
    p = L.append
    booked = len(pd.read_csv(BOOK))
    p(f"panel: {len(panel)} of {booked} fades carry burst features "
      f"({panel.session.nunique()} sessions)")
    K = [0.1, 0.5, 0.9]
    p(f"coverage: ti65 {panel.ti65.notna().mean() * 100:.0f}%, "
      f"maxret10 {panel.maxret10.notna().mean() * 100:.0f}%, "
      f"dist_h65 {panel.dist_h65.notna().mean() * 100:.0f}%, "
      f"adr14 {panel.adr14.notna().mean() * 100:.0f}%")

    p("\n=== 1. the burst conditions on our fades, by side ===")
    p(f"{'feature':<16}{'LONG med':>10}{'SHORT med':>11}   what it measures")
    blurb = {
        "ti65": "avgC7/avgC65 (>=1.05 = uptrend)",
        "ti65_25": "same ratio 25 bars earlier",
        "ret1": "yesterday's move %",
        "ret5": "last 5 sessions %",
        "ret20": "last 20 sessions %",
        "maxret10": "best day in the last 10 %",
        "rexp_yday": "yesterday's range / 10-day range",
        "cstrength_yday": "yesterday's close in its range (0-1)",
        "volratio_yday": "yesterday's volume / 20-day avg",
        "dist_h20": "distance below the 20-day high %",
        "dist_h65": "distance below the 65-day high %",
        "adr14": "14-day average daily range %",
        "gap_vs_adr": "|gap| / average daily range",
        "move_0935": "move from prior close at 09:35 %",
    }
    for f in FEATURES:
        lo = panel.loc[panel.side == "LONG", f].median()
        sh = panel.loc[panel.side == "SHORT", f].median()
        p(f"{f:<16}{lo:>10.2f}{sh:>11.2f}   {blurb[f]}")
    p("")
    p(f"{'flag':<18}{'LONG %':>8}{'SHORT %':>9}")
    for f in FLAGS:
        lo = 100 * panel.loc[panel.side == "LONG", f].mean()
        sh = 100 * panel.loc[panel.side == "SHORT", f].mean()
        p(f"{f:<18}{lo:>7.0f}%{sh:>8.0f}%")

    p("\n=== 2. rank correlation with the fade's P&L (session-clustered) ===")
    p(f"{'feature':<16}{'all':>26}{'LONG':>26}{'SHORT':>26}")
    for f in FEATURES:
        cells = []
        for sub in (panel, panel[panel.side == "LONG"], panel[panel.side == "SHORT"]):
            c, lo, hi = corr_ci(sub, f)
            cells.append(f"{c:>+6.2f} [{lo:>+5.2f},{hi:>+5.2f}]")
        p(f"{f:<16}" + "".join(f"{c:>26}" for c in cells))
    p("  12 features x 3 samples = 36 intervals; at 95% roughly 2 will exclude")
    p("  zero by chance, so read direction and coherence, not single cells.")

    p("\n=== 3. the two hypotheses the burst system implies ===")
    p("(a) we are shorting momentum bursts -> SHORT fades with burst context lose")
    p("(b) we are buying downtrends -> LONG fades with burst context do better")
    p(f"{'slice':<30}{'n':>5}{'sess':>5}{'mean':>10}")
    for side in ("SHORT", "LONG"):
        s = panel[panel.side == side]
        p(f"-- {side} --")
        p(line(s, "all"))
        p(line(s[s.uptrend == True], f"ti65>={TI}"))
        p(line(s[s.uptrend != True], "no"))
        p(line(s[s.burst10 == True], "4% day in last 10"))
        p(line(s[s.burst10 != True], "no 4% day"))
        p(line(s[s.young_ti65 == True], "young ti65"))
        p(line(s[s.bigvol10 == True], "9M-share day in last 10"))
        p(line(s[s.burst_at_0935 == True], "still >=4% up/down at 09:35"))

    p("\n=== 4. terciles of the two strongest context features ===")
    for f in ("ti65", "maxret10"):
        p(f"-- {f} --")
        for side in ("SHORT", "LONG"):
            s = panel[panel.side == side].dropna(subset=[f])
            if len(s) < 30:
                continue
            q = pd.qcut(s[f], 3, labels=["low", "mid", "high"], duplicates="drop")
            for lab, g in s.groupby(q, observed=True):
                p(line(g, f"{side} {f} {lab}"))

    p("\n=== 5. does dropping burst-context fades improve the book? ===")
    p(f"{'rule':<44}{'n':>5}{'sess':>5}{'mean':>10}")
    p(line(panel, "all fades"))
    rules = {
        "drop SHORT with ti65>=1.05": ~((panel.side == "SHORT") & (panel.uptrend == True)),
        "drop SHORT with young ti65": ~((panel.side == "SHORT") & (panel.young_ti65 == True)),
        "drop SHORT with 4% day in 10": ~((panel.side == "SHORT") & (panel.burst10 == True)),
        "drop SHORT with 9M day in 10": ~((panel.side == "SHORT") & (panel.bigvol10 == True)),
        "drop SHORT still >=4% up at 09:35": ~((panel.side == "SHORT") & (panel.burst_at_0935 == True)),
        "drop LONG without uptrend": ~((panel.side == "LONG") & (panel.uptrend != True)),
        "drop LONG in downtrend (ti65<1.0)": ~((panel.side == "LONG") & (panel.ti65 < 1.0)),
        "drop both burst-context fades": ~(((panel.side == "SHORT") & (panel.uptrend == True))
                                          | ((panel.side == "LONG") & (panel.ti65 < 1.0))),
    }
    for lab, mask in rules.items():
        p(line(panel[mask.fillna(False)], lab))

    p("\n=== 6. are the shorted gap-ups actually burst days? ===")
    s = panel[panel.side == "SHORT"]
    p(f"SHORT fades with ti65>=1.05: {int(s.uptrend.sum())} of {len(s)} "
      f"({100 * s.uptrend.mean():.0f}%); with a 4% day in the last 10: "
      f"{int(s.burst10.sum())} ({100 * s.burst10.mean():.0f}%); with a 9M-share "
      f"day in the last 10: {int(s.bigvol10.sum())} ({100 * s.bigvol10.mean():.0f}%)")
    p(f"of those, mean P&L: uptrend {s[s.uptrend == True].pnl.mean():+.2f}% vs "
      f"downtrend {s[s.uptrend != True].pnl.mean():+.2f}%; "
      f"burst10 {s[s.burst10 == True].pnl.mean():+.2f}% vs "
      f"{s[s.burst10 != True].pnl.mean():+.2f}%")
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------- #
def selftest() -> int:
    dates = pd.date_range("2026-01-01", periods=120, freq="B").date
    rng = np.random.default_rng(0)
    c = 100 * np.cumprod(1 + rng.normal(0, 0.01, len(dates)))
    c[-1] *= 10.0                      # a violent last day must not leak backwards
    df = pd.DataFrame({"date": dates, "o": c, "h": c * 1.01, "l": c * 0.99,
                       "c": c, "v": np.full(len(dates), 1e6)})
    f = add_features(df)
    # ti65 at the last date uses closes up to the second-to-last row only
    expect = df.c.iloc[-8:-1].mean() / df.c.iloc[-66:-1].mean()
    assert abs(f.ti65.iloc[-1] - expect) < 1e-9, (f.ti65.iloc[-1], expect)
    assert abs(f.dist_h20.iloc[-1] - (df.c.iloc[-2] / df.h.iloc[-21:-1].max() - 1) * 100) < 1e-9
    assert not f.burst_yday.iloc[-1] or f.ret1.iloc[-1] >= 4
    # a 10x close on the session day must not change any feature for that day
    g = add_features(df.assign(c=c * np.where(np.arange(len(c)) == len(c) - 1, 10, 1)))
    for col in ("ti65", "maxret10", "dist_h20", "adr14"):
        assert np.isclose(f[col].iloc[-1], g[col].iloc[-1], equal_nan=True), col
    print("selftest passed: features use prior bars only, 10x session day ignored")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--report", default=str(REPORT))
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    panel = build_panel()
    panel.to_csv(a.out, index=False)
    text = report(panel)
    print(text, end="")
    Path(a.report).write_text(text)
    print(f"\nwrote {a.out} and {a.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

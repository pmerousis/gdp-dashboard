#!/usr/bin/env python3
"""The kept-strategy panel: every number the panel shows, computed from the books.

`docs/REVISION.md` §1 keeps a small set of things and withdraws the rest. This
script does not test anything new and does not re-derive a study. It reads the
two trade books that already exist and prints the figures the panel quotes:

    data/fade_book_ext.csv   the book     344 trades / 114 sessions (2026-05-04..)
    data/fade_book_oos.csv   the era      148 trades /  60 sessions (2026-01-20..)

Per group it reports the gross mean, the mean net of the measured tick floor
(2.86 bps round trip), the mean net of the old assumed cost (18 bps), a
session-clustered 95% interval on the floor-cost number, win rate, profit
factor, the worst trade, the break-even round-trip cost in bps, and how much of
the gross P&L the ten best trades carry. Those are the numbers the decisions in
`docs/REVISION_TESTS.md` turn on.

No threshold, cut, seed or cost convention is introduced here. The floor cost is
REVISION.md's 2.86 bps, the stress cost its 18 bps, the interval is
`fade_common.clustered` resampling sessions (4,000 draws, seed 20261129), and
the region cut is the pre-registered ">= 6%".

Run: python3 kept_panel.py            -> data/kept_panel.json + stdout
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import DATA, NOTIONAL, clustered

BOOK = DATA / "fade_book_ext.csv"
ERA = DATA / "fade_book_oos.csv"
OUT = DATA / "kept_panel.json"

COST_FLOOR_BPS = 2.86      # measured lower bound, REVISION.md §0
COST_STRESS_BPS = 18.0     # the old assumed figure, kept as the stress case
REGION_PCT = 6.0           # the pre-registered region, REVISION.md §1.3
SEED = 20261129

BANDS = [(-1e9, 6.0, "3–6%"), (6.0, 10.0, "6–10%"),
         (10.0, 15.0, "10–15%"), (15.0, 1e9, "≥15%")]


def load(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["session"] = pd.to_datetime(df["session"]).dt.date
    return df


def pct(x: float) -> float:
    """Percent of notional -> percent of notional, rounded to 1e-4."""
    return round(float(x), 4)


def stats(df: pd.DataFrame, label: str, seed: int) -> dict:
    g = df["pnl"].astype(float)
    rng = np.random.default_rng(seed)
    point, lo, hi = clustered(g - COST_FLOOR_BPS / 100.0, df["session"], rng)
    _, slo, shi = clustered(g - COST_STRESS_BPS / 100.0, df["session"], rng)
    wins, losses = g[g > 0], g[g < 0]
    top10 = g.nlargest(10).sum()
    return {
        "label": label,
        "trades": int(len(g)),
        "sessions": int(df["session"].nunique()),
        "symbols": int(df["symbol"].nunique()),
        "first": str(df["session"].min()),
        "last": str(df["session"].max()),
        "gross_pct": pct(g.mean()),
        "median_pct": pct(g.median()),
        "net_floor_pct": pct(point),
        "ci_lo_pct": pct(lo),
        "ci_hi_pct": pct(hi),
        "net_stress_pct": pct(g.mean() - COST_STRESS_BPS / 100.0),
        "stress_lo_pct": pct(slo),
        "stress_hi_pct": pct(shi),
        "win_rate": round(float((g > 0).mean()), 4),
        "profit_factor": round(float(wins.sum() / abs(losses.sum())), 3),
        "worst_pct": pct(g.min()),
        "best_pct": pct(g.max()),
        "breakeven_bps": round(float(g.mean()) * 100, 1),
        "top10_share": round(float(top10 / g.sum()), 4) if g.sum() > 0 else None,
        "total_usd_gross": round(float((g / 100 * NOTIONAL).sum()), 0),
        "total_usd_floor": round(float(((g - COST_FLOOR_BPS / 100.0) / 100 * NOTIONAL).sum()), 0),
    }


def bands(df: pd.DataFrame, start_seed: int) -> list[dict]:
    out = []
    for i, (lo, hi, name) in enumerate(BANDS):
        sub = df[(df["gap_pct"].abs() >= lo) & (df["gap_pct"].abs() < hi)]
        if sub.empty:
            continue
        out.append(stats(sub, name, start_seed + i))
    return out


def monthly(df: pd.DataFrame, label: str) -> list[dict]:
    d = df.copy()
    d["month"] = pd.to_datetime(d["session"]).dt.strftime("%Y-%m")
    rows = []
    for (m, sub) in d.groupby("month", sort=True):
        rows.append({"month": f"{m}-01", "book": label,
                     "trades": int(len(sub)),
                     "gross_pct": pct(sub["pnl"].mean()),
                     "net_floor_pct": pct(sub["pnl"].mean() - COST_FLOOR_BPS / 100.0),
                     "usd_floor": round(float(((sub["pnl"] - COST_FLOOR_BPS / 100.0)
                                              / 100 * NOTIONAL).sum()), 0)})
    return rows


def main() -> None:
    book, era = load(BOOK), load(ERA)

    groups = {
        "book_full": stats(book, "full book", SEED),
        "book_region": stats(book[book["gap_pct"].abs() >= REGION_PCT],
                             f">= {REGION_PCT:.0f}% region", SEED + 1),
        "book_below": stats(book[book["gap_pct"].abs() < REGION_PCT],
                            f"< {REGION_PCT:.0f}%", SEED + 2),
        "era_full": stats(era, "era (out of sample)", SEED + 3),
        "era_region": stats(era[era["gap_pct"].abs() >= REGION_PCT],
                            "era >= 6%", SEED + 4),
    }
    pooled = pd.concat([book, era], ignore_index=True)
    groups["pooled"] = stats(pooled, "pooled book + era", SEED + 5)
    groups["pooled_region"] = stats(pooled[pooled["gap_pct"].abs() >= REGION_PCT],
                                    "pooled >= 6%", SEED + 6)

    payload = {
        "generated_by": "kept_panel.py",
        "cost_floor_bps": COST_FLOOR_BPS,
        "cost_stress_bps": COST_STRESS_BPS,
        "region_pct": REGION_PCT,
        "seed": SEED,
        "groups": groups,
        "bands_book": bands(book, SEED + 10),
        "bands_era": bands(era, SEED + 20),
        "monthly": monthly(book, "book") + monthly(era, "era"),
    }
    OUT.write_text(json.dumps(payload, indent=2) + "\n")

    print(f"{'group':<22}{'n':>5}{'sess':>6}{'gross':>9}{'floor':>8}"
          f"{'95% CI':>18}{'win':>7}{'PF':>6}{'BE bps':>8}")
    for k, s in groups.items():
        print(f"{k:<22}{s['trades']:>5}{s['sessions']:>6}{s['gross_pct']:>+9.3f}"
              f"{s['net_floor_pct']:>+8.3f}"
              f"{'[' + format(s['ci_lo_pct'], '+.3f') + ',' + format(s['ci_hi_pct'], '+.3f') + ']':>18}"
              f"{s['win_rate']:>7.1%}{s['profit_factor']:>6.2f}{s['breakeven_bps']:>8.1f}")
    print(f"\nwrote {OUT.relative_to(DATA.parent)}")


if __name__ == "__main__":
    main()

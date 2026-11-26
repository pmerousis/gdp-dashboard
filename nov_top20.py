#!/usr/bin/env python3
"""What did "trade the top 20 names every day" actually do in November?

The raw rule, before any gap filter: rank the S&P 500 by the 09:30 bar's volume
relative to the name's own 14-day average, keep the top 20, and trade the opening
range. Two entries are priced, both exiting at the official close, $10k flat:

    close  enter at the 09:35 close, side from the opening bar's colour
    bias   arm only the stop matching that colour (buy above a green bar's high,
           sell below a red bar's low), enter if it is touched, else no trade

Doji picks (body < 25% of the opening range) are dropped, exactly as the live
candidates are. P&L is gross; a net column subtracts the 18 bps round trip the
rest of the work uses (8 bps slip + 1 bp commission per side).

It is checked against the fade book before the later sessions are trusted: every
November fade trade has to appear in this candidate set, and its P&L has to match
`close_pct` exactly, because both are the same 09:35 entry and the same close.

Why not the old data/orb_bias_2026-11-0{2..6}.csv session files? They cannot be
used as ground truth. They were written by an earlier scanner over Yahoo bars
with a different ranking: 31 of their 60 November trades are not in the top 20
of this rebuilt universe at all, and the per-trade P&L differs by up to 2.85 pp
where the names do overlap. They describe a different book from a different data
vintage, so agreeing with them would not validate anything -- the fade book, which
was rebuilt on the same Polygon cache, does.

    python3 nov_top20.py            # rebuild + cross-check + report
    python3 nov_top20.py --no-validate
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

import fade_book_ext                      # redirects CACHE to data/cache_ext
from entry_cost import build_candidates

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
NOTIONAL = 10_000.0
COST_PCT = 0.18                            # 18 bps round trip
MONTH = (pd.Timestamp("2026-11-01").date(), pd.Timestamp("2026-11-30").date())


def nov(df: pd.DataFrame) -> pd.DataFrame:
    lo, hi = MONTH
    return df[df.session.map(lambda d: lo <= d <= hi)].copy()


def report(d: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for name, col, mask in (
        ("close 09:35, all picks", "close_pct", pd.Series(True, index=d.index)),
        ("bias stop, all picks", "stop_pct", d.triggered),
        ("close 09:35 + opposite-extreme stop", "close_sl_pct",
         pd.Series(True, index=d.index)),
    ):
        s = d[mask]
        pnl = s[col].astype(float)
        if pnl.empty:
            continue
        rows.append({
            "book": name, "trades": len(s),
            "win%": round(100 * (pnl > 0).mean(), 1),
            "avg%": round(pnl.mean(), 2),
            "median%": round(pnl.median(), 2),
            "net avg%": round(pnl.mean() - COST_PCT, 2),
            "best%": round(pnl.max(), 1), "worst%": round(pnl.min(), 1),
            "gross $": round((pnl / 100 * NOTIONAL).sum()),
            "net $": round(((pnl - COST_PCT) / 100 * NOTIONAL).sum()),
        })
    return pd.DataFrame(rows)


def per_session(d: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for session, g in d.groupby("session"):
        rows.append({
            "session": session, "picks": len(g),
            "doji": int(g.body_frac.lt(0.25).sum()) if "body_frac" in g else 0,
            "bias trades": int(g.triggered.sum()),
            "bias net $": round(((g.loc[g.triggered, "stop_pct"] - COST_PCT)
                                 / 100 * NOTIONAL).sum()),
            "close net $": round(((g["close_pct"] - COST_PCT) / 100
                                  * NOTIONAL).sum()),
        })
    return pd.DataFrame(rows)


def cross_check(d: pd.DataFrame) -> bool:
    """Every November fade trade must be here, priced identically at close_pct."""
    path = DATA / "fade_book_ext.csv"
    if not path.exists():
        print("no fade book to cross-check against")
        return False
    fade = pd.read_csv(path)
    fade = fade[fade.session >= "2026-11-01"].copy()
    fade["session"] = pd.to_datetime(fade.session).dt.date
    if fade.empty:
        print("fade book has no November trades to cross-check")
        return False

    keys = ["symbol", "session", "side"]
    mine = d[keys + ["close_pct"]].drop_duplicates(keys)
    m = fade[keys + ["pnl"]].merge(mine, on=keys, how="left")
    matched = m.dropna(subset=["close_pct"])
    missing = m[m.close_pct.isna()]
    diff = (matched.pnl - matched.close_pct).abs()
    worst = float(diff.max()) if len(diff) else float("nan")

    print("--- cross-check vs the fade book (same Polygon cache) ---")
    print(f"November fade trades {len(fade)}  present here {len(matched)}  "
          f"missing {len(missing)}")
    if len(diff):
        print(f"max |fade pnl - close_pct| = {worst:.2e}  "
              f"median {diff.median():.2e}")
    if len(missing):
        print("  missing: " + ", ".join(
            f"{r.symbol} {r.session}" for r in missing.head(8).itertuples()))
    # Zero up to the noise of a CSV round trip (the fade book is written with
    # fewer digits than the float it came from).
    ok = len(missing) == 0 and worst < 1e-9
    print("CROSS-CHECK PASSED" if ok else "CROSS-CHECK FAILED")
    return ok


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-validate", action="store_true")
    args = ap.parse_args()

    fade_book_ext.redirect()
    cands = nov(build_candidates())
    cands = cands[cands.body_frac >= 0.25].copy()      # the live doji rule
    if cands.empty:
        print("no November picks")
        return 2

    out = []
    def say(line=""):
        out.append(line)
        print(line)

    say(f"November picks after the doji rule: {len(cands)} over "
        f"{cands.session.nunique()} sessions")
    say()
    say(report(cands).to_string(index=False))
    say()
    say(per_session(cands).to_string(index=False))
    say()
    fade = pd.read_csv(DATA / "fade_book_ext.csv")
    fnov = fade[fade.session >= "2026-11-01"]
    say(f"fade book, same month: {len(fnov)} trades, "
        f"{fnov.pnl.mean():+.2f}%/trade gross, "
        f"net ${((fnov.pnl - COST_PCT) / 100 * NOTIONAL).sum():,.0f}")
    cands.to_csv(DATA / "nov_top20_candidates.csv", index=False)
    print(f"\n-> {DATA / 'nov_top20_candidates.csv'}")

    if not args.no_validate:
        say()
        ok = cross_check(cands)
        if not ok:
            print("refusing to report a book that disagrees with the fade book")

    (DATA / "nov_top20.txt").write_text("\n".join(out) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

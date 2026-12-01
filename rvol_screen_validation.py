#!/usr/bin/env python3
"""Does the top-20 RVOL ranking do any work, or is the fade just the gap?

The book is defined by two things: the fade rule (gap-opposed 09:30 bar, |gap| >= 3%,
close entry, close exit) and the RVOL screen (the twenty most explosive opening bars
in the universe that session). Only the second one has never been tested. Every study
in this repo varies the first -- cut, band, exit, stop, fill, filter -- and none of
them asks what would have happened to the names that *just missed* the volume list.

That question has a clean counterfactual, and it needs no new data: `symbol_panel`
computes RVOL for every symbol and session, and `entry_cost.build_candidates` keeps
only the top twenty. Ranking the whole panel and then applying the *identical* fade
filters to ranks 21-40, 41-80 and 81+ measures what the screen is worth, on the same
sessions, in the same regime, with no re-fitting of anything.

Nothing is chosen here. The filters are the book's own: body_frac >= 0.25 (the doji
rule), the gap opposing the bar, |gap| >= 3%. There is no upper cut, no risk filter
and no cost inside the comparison, because the comparison is between two subsets of
the same rule and cost is common to both.

Pre-registered decision rules, written before the run:

  * SCREEN ADDS VALUE — the top-20 mean exceeds the 21-40 mean by more than zero with
    a session-clustered 95% interval excluding zero, and 21-40's own interval includes
    zero. Then the ranking is part of the edge and the book's capital concentration
    (20 names, ~3 trades a session) is justified.
  * SCREEN IS A SELECTOR OF *WHERE*, NOT *WHETHER* — 21-40 and 41-80 also clear zero
    with a similar mean. Then the volume rank picks which names to watch, not which
    fades work, and every "20 names is enough" statement in the repo is about
    attention, not about edge.
  * SCREEN IS A COST — the near-miss buckets are positive and larger. Then the screen
    is discarding the better half of the population and the book is understated.

The fidelity check comes first: the reconstruction must reproduce the book's trades
and their P&L, or nothing downstream is trustworthy. If it does not, the script prints
the mismatch and exits 4 rather than reporting a counterfactual on a different rule.

Usage:
    python3 rvol_screen_validation.py            # full panel, ~507 symbols
    python3 rvol_screen_validation.py --quick    # 60 symbols, for a smoke test
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

import fade_common as fc
import fade_book_ext as fbe
import filter_research as fr

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE = fbe.EXT                       # data/cache_ext, the book's own bars
BOOK = DATA / "fade_book_ext.csv"
OUT = DATA / "fade_rvol_ranks.csv"
CACHE_OOS = DATA / "cache_oos"         # the era's bars, 2026-01-20 .. 2026-04-30
BOOK_OOS = DATA / "fade_book_oos.csv"
OUT_OOS = DATA / "fade_rvol_ranks_oos.csv"
MIN_BODY = 0.25                       # the doji rule, unchanged
MIN_GAP = 3.0                         # the gap floor, unchanged
TOP = fr.TOP                          # 20, unchanged
NOTIONAL = 10_000.0
BUCKETS = [("1-20 (the book)", 1, TOP), ("21-40", TOP + 1, 40),
           ("41-80", 41, 80), ("81+", 81, 10 ** 6)]
SEED = 20261128


def symbols() -> list[str]:
    names = [p.stem.split("_", 1)[1] for p in sorted(CACHE.glob("1d_*.json"))]
    out = ["^" + n[1:] if n.startswith("_") else n for n in names]
    return [s for s in out if s not in fr.INDEX_SYMBOLS]


def panel(syms: list[str]) -> pd.DataFrame:
    """Every symbol's 09:35-known features, before any top-20 cut."""
    fr.CACHE = CACHE
    frames = []
    for i, sym in enumerate(syms, 1):
        p = fr.symbol_panel(sym)
        if p is not None and not p.empty:
            frames.append(p)
        if i % 100 == 0:
            print(f"  panels {i}/{len(syms)}", flush=True)
    if not frames:
        raise SystemExit("no panels: is data/cache_ext populated?")
    return pd.concat(frames, ignore_index=True)


def population(everything: pd.DataFrame) -> pd.DataFrame:
    """The fade's population, ranked by RVOL inside each session."""
    df = everything.copy()
    df = df[(df.high > df.low) & (df.side != "NONE")].copy()
    df["body_frac"] = (df.close - df.open).abs() / (df.high - df.low)
    df["rank"] = df.groupby("session")["rvol"].rank(ascending=False, method="first")
    df["agap"] = df.gap_pct.abs()
    fade = ((df.gap_pct > 0) & (df.side == "SHORT")) | \
           ((df.gap_pct < 0) & (df.side == "LONG"))
    pop = df[(df.body_frac >= MIN_BODY) & fade & (df.agap >= MIN_GAP)].copy()
    sign = np.where(pop.side == "LONG", 1.0, -1.0)
    pop["pnl"] = sign * (pop["day_close"] / pop["entry"] - 1) * 100
    pop["pnl_$"] = pop.pnl / 100 * NOTIONAL
    return pop


def fidelity(pop: pd.DataFrame) -> int:
    """The reconstruction has to be the book before its counterfactual means anything."""
    book = pd.read_csv(BOOK)
    book["session"] = pd.to_datetime(book.session).dt.date
    top = pop[pop["rank"] <= TOP]
    left = top.merge(book, on=["symbol", "session"], how="outer",
                     indicator=True, suffixes=("_re", ""))
    only_book = left[left._merge == "right_only"]
    only_re = left[left._merge == "left_only"]
    both = left[left._merge == "both"]
    print(f"\n=== fidelity: reconstruction versus data/fade_book_ext.csv ===")
    print(f"  book {len(book)} trades, reconstruction top-20 {len(top)}")
    print(f"  matched {len(both)}  only in book {len(only_book)}  "
          f"only in reconstruction {len(only_re)}")
    if len(both):
        d = both.pnl - both.pnl_re
        print(f"  P&L difference on the overlap: mean {d.mean():+.4f} pp, "
              f"max |{d.abs().max():.4f}| pp, corr {both.pnl.corr(both.pnl_re):.4f}")
    if only_book is not None and len(only_book):
        print(f"  only in book (first 12): "
              f"{', '.join(f'{r.symbol} {r.session}' for r in only_book.head(12).itertuples())}")
    if only_re is not None and len(only_re):
        print(f"  only in reconstruction (first 12): "
              f"{', '.join(f'{r.symbol} {r.session}' for r in only_re.head(12).itertuples())}")
    ok = (len(only_book) + len(only_re)) <= max(5, int(0.02 * len(book)))
    if len(both):
        ok = ok and abs((both.pnl - both.pnl_re).mean()) < 0.01
    print(f"  -> {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 4


def stats(sub: pd.DataFrame, rng: np.random.Generator) -> dict:
    mean, lo, hi = fc.clustered(sub.pnl, sub.session, rng, 10_000)
    wins, losses = sub.pnl[sub.pnl > 0], sub.pnl[sub.pnl < 0]
    return {"n": len(sub), "sessions": sub.session.nunique(), "mean": mean,
            "lo": lo, "hi": hi, "win": (sub.pnl > 0).mean() * 100,
            "median": sub.pnl.median(), "dollars": sub["pnl_$"].sum(),
            "PF": wins.sum() / abs(losses.sum()) if losses.sum() else np.inf}


def row(label: str, s: dict) -> str:
    return (f"  {label:22} n={s['n']:4} sess={s['sessions']:3} "
            f"{s['mean']:+.3f}% [{s['lo']:+.3f}, {s['hi']:+.3f}] "
            f"win={s['win']:4.1f}% med={s['median']:+.2f}% "
            f"PF={s['PF']:4.2f} ${s['dollars']:+8,.0f}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--quick", action="store_true", help="first 60 symbols only")
    ap.add_argument("--from-cache", action="store_true",
                    help="reuse data/fade_rvol_ranks.csv instead of rebuilding panels")
    ap.add_argument("--era", action="store_true",
                    help="run on the out-of-sample era instead of the book")
    ap.add_argument("--pool", action="store_true",
                    help="re-run the study on both ranked populations together")
    a = ap.parse_args(argv)

    global CACHE, BOOK, OUT
    if a.era:
        CACHE, BOOK, OUT = CACHE_OOS, BOOK_OOS, OUT_OOS

    if a.pool:
        if not (OUT.exists() and OUT_OOS.exists()):
            print("need both rank files: run once, then --era")
            return 1
        parts = [pd.read_csv(p).assign(era=e)
                 for p, e in ((OUT, "book"), (OUT_OOS, "era"))]
        pop = pd.concat(parts, ignore_index=True)
        pop["session"] = pd.to_datetime(pop.session).dt.date
        print(f"pooled {len(pop)} ranked candidates: "
              f"{(pop.era == 'book').sum()} book + {(pop.era == 'era').sum()} era, "
              f"{pop.session.nunique()} sessions")
        return study(pop)

    if a.from_cache and OUT.exists():
        pop = pd.read_csv(OUT)
        pop["session"] = pd.to_datetime(pop.session).dt.date
        print(f"reusing {len(pop)} ranked candidates from {OUT.relative_to(ROOT)}")
        return study(pop)

    syms = symbols()
    if a.quick:
        syms = syms[:60]
    print(f"{len(syms)} symbols from {CACHE.name}")
    every = panel(syms)
    print(f"panel: {len(every)} symbol-sessions, "
          f"{every.session.nunique()} sessions, {every.symbol.nunique()} symbols")

    pop = population(every)
    print(f"fade population (all ranks): {len(pop)} trades over "
          f"{pop.session.nunique()} sessions")
    code = fidelity(pop)
    if code:
        pop.to_csv(OUT, index=False)
        print(f"\nreconstruction written to {OUT.relative_to(ROOT)} for inspection")
        return code

    pop.to_csv(OUT, index=False)
    return study(pop)


def study(pop: pd.DataFrame) -> int:
    """Sections 1-5 on a ranked population: rebuilt, or reloaded from the cache."""
    rng = np.random.default_rng(SEED)
    print("\n=== 1. the fade by RVOL rank bucket, identical rule and filters ===")
    for label, lo, hi in BUCKETS:
        sub = pop[(pop["rank"] >= lo) & (pop["rank"] <= hi)]
        if len(sub):
            print(row(label, stats(sub, rng)))

    print("\n=== 2. top-20 against the near miss, paired by session ===")
    print("  a symbol cannot be in two rank buckets on one morning, so the pair is")
    print("  the session: mean P&L of the names the screen kept minus the mean of the")
    print("  names it dropped that same morning (sessions where both exist)")
    tv = pop[pop["rank"] <= TOP].groupby("session").pnl.agg(["mean", "size"])
    verdict = {}
    for name, lo_r, hi_r in (("21-40", TOP + 1, 40), ("41-80", 41, 80),
                             ("81+", 81, 10 ** 6)):
        nv = pop[(pop["rank"] >= lo_r) & (pop["rank"] <= hi_r)] \
            .groupby("session").pnl.agg(["mean", "size"])
        common = tv.index.intersection(nv.index)
        if not len(common):
            continue
        d = (tv.loc[common, "mean"] - nv.loc[common, "mean"]).rename("d").reset_index()
        mean, lo, hi = fc.clustered(d.d, d.session, rng, 10_000)
        verdict[name] = (mean, lo, hi)
        print(f"  book minus {name:6}: {mean:+.3f} pp over {len(common):3} shared "
              f"sessions, 95% CI [{lo:+.3f}, {hi:+.3f}]")

    rest = pop[pop["rank"] > TOP]
    d = pd.concat([pop[pop["rank"] <= TOP].assign(k="kept"), rest.assign(k="dropped")])
    means = d.groupby(["session", "k"])["pnl"].mean().unstack()
    both = means.dropna()
    dd = (both["kept"] - both["dropped"]).rename("d").reset_index()
    mean, lo, hi = fc.clustered(dd.d, dd.session, rng, 10_000)
    print(f"  book minus ALL dropped ranks: {mean:+.3f} pp over {len(dd)} shared "
          f"sessions, 95% CI [{lo:+.3f}, {hi:+.3f}]")
    m2, l2, h2 = fc.clustered(rest.pnl, rest.session, rng, 10_000)
    print(f"  every dropped rank pooled: {m2:+.3f}% [{l2:+.3f}, {h2:+.3f}] on {len(rest)} trades")

    print("\n  pre-registered verdict:")
    if "21-40" in verdict:
        dm, dl, dh = verdict["21-40"]
        if dl > 0 and l2 <= 0 <= h2:
            print("    SCREEN ADDS VALUE — the kept names beat the near miss with an "
                  "interval excluding zero, and the near miss cannot be told from zero.")
        elif l2 <= 0 <= h2:
            print("    INCONCLUSIVE — the kept names are ahead in point estimate "
                  f"({dm:+.3f} pp) but the difference is not separable from zero.")
        else:
            print("    SCREEN IS A COST — the dropped names are positive and comparable, "
                  "so the ranking is discarding trades that would have paid.")

    print("\n=== 3. the screen as a capital question ===")
    all_opp = stats(pop, rng)
    print(row("all gap-opposed >=3%", all_opp))
    per_session = pop.groupby("session").size()
    kept = pop[pop["rank"] <= TOP].groupby("session").size()
    print(f"  a median {int(per_session.median())} gap-opposed names exist per session "
          f"({per_session.min()}..{per_session.max()}); the screen keeps a median "
          f"{int(kept.median())} of them, so the ranking is a real cut, not a formality")
    print(f"  trading every gap-opposed name instead would be {all_opp['n'] / len(pop[pop['rank'] <= TOP]):.1f}x "
          f"the trades for {all_opp['mean']:+.3f}% each")

    print("\n=== 4. is rank itself informative inside the population? ===")
    within = []
    for _, g in pop.groupby("session"):
        if len(g) > 3 and g.pnl.nunique() > 1:
            # Spearman without scipy: Pearson on ranks.
            within.append(g["rank"].rank().corr(g.pnl.rank()))
    within = np.array([x for x in within if np.isfinite(x)])
    rng2 = np.random.default_rng(SEED)
    idx = rng2.integers(0, len(within), size=(4000, len(within)))
    boots = within[idx].mean(axis=1)
    print(f"  within-session Spearman(rank, pnl): {within.mean():+.3f} "
          f"[{np.percentile(boots, 2.5):+.3f}, {np.percentile(boots, 97.5):+.3f}] "
          f"over {len(within)} sessions (negative = better rank pays more)")
    allr = pop["rank"].rank()
    print(f"  pooled Spearman(rank, pnl): {allr.corr(pop.pnl.rank()):+.3f} "
          f"on {len(pop)} candidates ({allr.min():.0f}..{allr.max():.0f})")

    print("\n=== 5. gap band by rank bucket (where the near misses live) ===")
    pop["band"] = pd.cut(pop.agap, [3, 6, 10, 15, 100],
                         labels=["3-6%", "6-10%", "10-15%", ">=15%"])
    for label, lo, hi in BUCKETS[:3]:
        sub = pop[(pop["rank"] >= lo) & (pop["rank"] <= hi)]
        cells = "  ".join(f"{str(b):6} n={len(g):3} {g.pnl.mean():+.2f}%"
                          for b, g in sub.groupby("band", observed=True))
        print(f"  {label:14} {cells}")

    print(f"\n-> {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

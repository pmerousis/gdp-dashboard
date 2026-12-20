#!/usr/bin/env python3
"""How much of this book's Sharpe is left after counting every cut and filter tried?

The book reports t = 2.53 on a 5% trimmed mean, +0.421%/trade at measured cost,
and a clustered interval that excludes zero. None of those numbers knows how many
policies were evaluated on the same 110 sessions before this one survived. They
were many: a nine-cut severity ladder, two band rules, a >=12% rule, ten bands,
345 subset combinations, seven entry variants, four exits, five stops, twelve
pre-market cells, ten burst cells, eight kill-switch settings and more. A t of 2.5
chosen from a grid of that size is not the same evidence as a t of 2.5 from a
single pre-registered test, and the difference is exactly what this script
quantifies.

Three things are computed, all from `data/fade_book_ext.csv` and no new data:

  1. TRIAL LEDGER. Every family of evaluation this repo records, with the count of
     variants it reports and the file the count comes from. The counts are the
     number of *reported* variants, so the total is a lower bound on the true
     number of looks at this sample. Written here so the number is auditable
     rather than remembered.

  2. DEFLATED SHARPE RATIO (Bailey & Lopez de Prado, 2014). The expected maximum
     Sharpe of N independent trials is SR0 = sqrt(V[SR]) [(1-g) Z^-1(1-1/N) +
     g Z^-1(1-1/(N e))], g = Euler-Mascheroni, and the deflated statistic is

         DSR = Z( (SR - SR0) sqrt(n-1) /
                  sqrt(1 - skew*SR + ((kurt-1)/4) SR^2) )

     DSR is the probability that the observed SR is not the best of N noise draws.
     V[SR] is estimated from the dispersion of the Sharpe ratios of the cut
     ladder on this same book -- a knob-sensitivity measure, stated as such,
     because truly independent trials from the same population do not exist here.

  3. MINIMUM DETECTABLE EFFECT. With the book's own volatility and its measured
     session clustering (design effect), what effect can 344 trades detect at 80%
     power, how many trades would the observed effect need, and -- the question
     T4 actually depends on -- what true mean would the pre-registered 40-trade
     forward reassessment be able to call "decay"? If 40 trades cannot detect a
     decay that matters, saying so now is worth more than a rule that cannot fire.

No pre-registered threshold is touched. T1-T4 in REVISION.md §4 stand exactly as
written; this script measures how much evidence a given sample can carry, which is
a property of the data, not a re-parameterisation of the rule.

Usage:
    python3 deflated_sharpe.py
    python3 deflated_sharpe.py --trials 88     # book-only ledger
"""

from __future__ import annotations

import argparse
import sys
from math import e, sqrt
from pathlib import Path
from statistics import NormalDist

import numpy as np
import pandas as pd

import fade_common as fc

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LEDGER_OUT = DATA / "fade_trial_ledger.csv"
NOTIONAL = 10_000.0
SEED = 20261128
EULER = 0.5772156649015329
ND = NormalDist()

# family, variants reported, where the count comes from
LEDGER = [
    ("severity cut ladder (3..20%)", 9, "data/fade_severity_ladder.csv"),
    ("cut/band policies R0-R3", 4, "data/fade_band_vs_cut_rules.csv"),
    (">=12% rule", 1, "data/fade_cut12_rules.csv"),
    ("severity bands", 10, "data/fade_severity_bands.csv"),
    ("subset combinations", 345, "data/subset_study_combos.csv"),
    ("entry variants A-J", 7, "data/variant_comparison_summary.csv"),
    ("exit clocks", 4, "data/fade_exit_study.txt"),
    ("stop ladder", 5, "data/fade_stop_study.txt"),
    ("pre-market cells (volume, price, controls)", 12, "docs/STRATEGY.md §9.7"),
    ("burst overlay features", 10, "data/burst_report.txt"),
    ("index kill-switch settings", 8, "docs/STRATEGY.md §9.6"),
    ("entry timing / fill rules", 5, "gap_go_check.py, fade_entry_fills.csv"),
    ("VWAP exit and stop variants", 8, "fade_vwap_1m.py, fade_vwap_volume.py"),
    ("gap-floor scans", 2, "data/gap_floor_scan.txt, data/gap_floor_holdout.txt"),
    ("adaptive cut selection", 3, "fade_severity_screen.py (S7), fade_band_vs_cut.py"),
]


def sr(x: np.ndarray) -> float:
    sd = x.std(ddof=1)
    return float(x.mean() / sd) if sd else float("nan")


def deflated(observed: float, n: int, skew: float, kurt: float,
             var_sr: float, trials: int) -> tuple[float, float]:
    """(SR0, DSR) for a per-period Sharpe and a trial count."""
    if trials <= 1 or var_sr <= 0:
        return 0.0, ND.cdf(observed * sqrt(max(n - 1, 1))
                           / sqrt(1 - skew * observed + (kurt - 1) / 4 * observed ** 2))
    z1 = ND.inv_cdf(1 - 1 / trials)
    z2 = ND.inv_cdf(1 - 1 / (trials * e))
    sr0 = sqrt(var_sr) * ((1 - EULER) * z1 + EULER * z2)
    denom = sqrt(max(1e-12, 1 - skew * observed + (kurt - 1) / 4 * observed ** 2))
    return sr0, ND.cdf((observed - sr0) * sqrt(max(n - 1, 1)) / denom)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--trials", type=int, default=None,
                    help="override the ledger total for the headline DSR")
    ap.add_argument("--pool", action="store_true",
                    help="book + out-of-sample era as one 492-trade sample")
    a = ap.parse_args(argv)

    ledger = pd.DataFrame(LEDGER, columns=["family", "variants", "source"])
    ledger.to_csv(LEDGER_OUT, index=False)
    n_all = int(ledger.variants.sum())
    n_book = int(ledger[ledger.family != "subset combinations"].variants.sum())

    print("=== 1. trial ledger: every look at this sample the repo records ===")
    for r in ledger.itertuples():
        print(f"  {r.family:46} {r.variants:4}  {r.source}")
    print(f"  {'TOTAL (lower bound on distinct evaluations)':46} {n_all:4}")
    print(f"  {'excluding the 55-trade subset study':46} {n_book:4}")

    b = fc.read_book()
    if a.pool:
        oos = pd.read_csv(Path(__file__).resolve().parent / "data" / "fade_book_oos.csv")
        oos["session"] = pd.to_datetime(oos.session).dt.date
        b = pd.concat([b, oos], ignore_index=True)
        print(f"pooled sample: {len(b)} trades over {b.session.nunique()} sessions "
              f"(book 344 + era 148, no shared sessions)\n")
    x = b.pnl.to_numpy(float)
    n = len(x)
    observed = sr(x)
    skew = float(pd.Series(x).skew())
    kurt = float(pd.Series(x).kurt() + 3.0)          # pandas gives excess kurtosis
    sessions = b.session.nunique()
    per_session = n / sessions

    print(f"\n=== 2. the book's Sharpe, before and after deflation ===")
    print(f"  n={n} trades / {sessions} sessions ({per_session:.2f}/session), "
          f"sd {x.std(ddof=1):.2f}%, skew {skew:+.2f}, kurtosis {kurt:.2f}")
    print(f"  per-trade Sharpe {observed:.4f} "
          f"(annualised x sqrt({252 * per_session:.0f} trades/yr) = "
          f"{observed * sqrt(252 * per_session):.2f})")
    print(f"  nominal t {observed * sqrt(n):.2f}, naive p "
          f"{2 * (1 - ND.cdf(abs(observed) * sqrt(n))):.2e}")

    # Knob sensitivity: the cut ladder's own Sharpe ratios, same book, one knob.
    ladder = []
    for cut in (3, 4, 5, 6, 8, 10, 12, 15, 20):
        sub = x[b.gap_pct.abs().to_numpy() >= cut]
        if len(sub) > 20:
            ladder.append(sr(sub))
    var_sr = float(np.var(ladder, ddof=1))
    print(f"  V[SR] from the {len(ladder)} cut variants: {var_sr:.4f} "
          f"(sr spread {min(ladder):+.3f} to {max(ladder):+.3f})")
    print(f"  V[SR] fallback 1/(n-1) = {1 / (n - 1):.4f}; "
          f"using the larger of the two is the conservative choice")

    trials = a.trials if a.trials else n_all
    for label, t in (("no multiplicity (N=1)", 1), (f"book-only ledger (N={n_book})", n_book),
                     (f"full ledger (N={n_all})", n_all),
                     ("the 345-combination grid alone", 345)):
        sr0, dsr = deflated(observed, n, skew, kurt, max(var_sr, 1 / (n - 1)), t)
        print(f"  {label:34} SR0 {sr0:+.3f}  DSR {dsr:.3f}  "
              f"{'stands' if dsr > 0.95 else 'weak' if dsr > 0.5 else 'not significant'}")
    sr0, dsr = deflated(observed, n, skew, kurt, max(var_sr, 1 / (n - 1)), trials)
    print(f"\n  headline (N={trials}): DSR {dsr:.3f}. Read it as: after {trials} "
          f"evaluations on these sessions,\n  there is a {dsr * 100:.0f}% chance the "
          f"book's Sharpe is not the maximum of {trials} noise draws.")

    print(f"\n=== 3. how much effect this sample can actually carry ===")
    rng = np.random.default_rng(SEED)
    groups = [g.to_numpy(float) for _, g in b.groupby("session").pnl]
    draws = np.empty(10_000)
    for i in range(10_000):
        pick = rng.integers(0, len(groups), len(groups))
        draws[i] = np.concatenate([groups[j] for j in pick]).mean()
    se_cl = float(draws.std(ddof=1))
    se_iid = float(x.std(ddof=1) / sqrt(n))
    deff = (se_cl / se_iid) ** 2
    z = ND.inv_cdf(0.975) + ND.inv_cdf(0.80)
    mde = z * se_cl
    mean = float(x.mean())
    print(f"  iid SE {se_iid:.4f} pp, session-clustered SE {se_cl:.4f} pp, "
          f"design effect {deff:.2f} (effective n {n / deff:.0f})")
    print(f"  observed {mean:+.3f}%/trade; MDE at 80% power, 5% two-sided: "
          f"{mde:.3f} pp")
    print(f"  the observed effect is {mean / se_cl:.2f} clustered SEs from zero; "
          f"80% power at that effect needs n = "
          f"{(z * x.std(ddof=1) * sqrt(deff) / mean) ** 2:.0f} trades "
          f"({(z * x.std(ddof=1) * sqrt(deff) / mean) ** 2 / per_session:.0f} sessions)")

    print("\n  the forward log's pre-registered reassessment (T4: 40 trades or 20 "
          "sessions):")
    for k in (40, 80, 160):
        se_k = x.std(ddof=1) * sqrt(deff) / sqrt(k)
        p_detect = 1 - ND.cdf(ND.inv_cdf(0.975) - mean / se_k)
        floor = 0.10 - ND.inv_cdf(0.975) * se_k            # decay declared if CI_hi < +0.10
        print(f"    n={k:3}: MDE {z * se_k:.2f} pp; power to separate {mean:+.2f}% "
              f"from zero {p_detect * 100:3.0f}%; smallest true mean that would be "
              f"declared decay {floor:+.2f}%")
    se_40 = x.std(ddof=1) * sqrt(deff) / sqrt(40)
    print(f"  -> at 40 trades the rule fires only if the forward mean is below "
          f"{0.10 - ND.inv_cdf(0.975) * se_40:+.2f}%/trade, i.e. it can catch a "
          f"collapse, not a decay to +0.10%.")
    print(f"  -> detecting a fall from {mean:+.2f}% to +0.10% at 80% power needs "
          f"n = {(z * x.std(ddof=1) * sqrt(deff) / (mean - 0.10)) ** 2:.0f} trades, "
          f"about {(z * x.std(ddof=1) * sqrt(deff) / (mean - 0.10)) ** 2 / per_session:.0f} "
          f"sessions.")

    print(f"\n-> {LEDGER_OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

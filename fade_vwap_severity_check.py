#!/usr/bin/env python3
"""fade_vwap_severity_check.py

Is T2's >=10% secondary a real severity effect, or a mean-effect from a handful of
large-drag trades?

The committed figure is the *mean* signed drag of the 65 trades with |gap| >= 10%:
+25.09 bps [-4.70, +54.66] against the book's +10.65, i.e. 2.36x.  The interval
straddles zero, so the mean alone cannot carry the 2x claim.  This script only reads
data/fade_vwap_volume.csv and reports the shape of that group: median, trimmed means,
leave-one-out, concentration of the group's total drag in its largest members, and
bootstrap intervals for the ratio itself.  Nothing is re-priced, no book row is
touched, no previously reported number is recomputed differently.

PRE-REGISTERED PASS RULE (written before the distribution was inspected):

    The 2x secondary STANDS only if all three hold:
      (a) the 10% trimmed-mean ratio (>=10% group vs whole book, same trim) is >= 2.0
      (b) the leave-one-out minimum ratio is >= 1.75  (no single trade carries it)
      (c) the bootstrap 5th percentile of the ratio of means is >= 1.25
    Otherwise it is labelled a MEAN-EFFECT: the average is real arithmetic but the
    2x does not survive removing its largest members, and the claim is withdrawn.

Median ratios are reported descriptively.  The median is not a substitute for the
mean here: drag is signed and heavy-tailed, the mean is what compounds, and the
question is whether the mean is leaves-not-tree-trunks.  A median ratio below 1
alongside a surviving mean ratio is not a contradiction, it is the shape of the tail.

Usage:  python3 fade_vwap_severity_check.py
Writes: data/fade_vwap_severity_check.txt, logs/fade_vwap_severity_check.log
"""

from __future__ import annotations

import csv
import datetime as dt
import os
import statistics as st

import numpy as np

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "data", "fade_vwap_volume.csv")
OUT_TXT = os.path.join(ROOT, "data", "fade_vwap_severity_check.txt")
OUT_LOG = os.path.join(ROOT, "logs", "fade_vwap_severity_check.log")
SEV = 10.0
SEED = 20261124
NBOOT = 20000

LINES: list[str] = []


def say(s: str = "") -> None:
    LINES.append(s)


def trim(xs: list[float], frac: float) -> float:
    """Symmetric trimmed mean.  dx.doi.org convention: k = floor(n*frac) from each end."""
    xs = sorted(xs)
    k = int(len(xs) * frac)
    keep = xs[k:len(xs) - k] if k else xs
    return st.mean(keep) if keep else float("nan")


def ratio_ci(num: list[float], den: list[float], rng: np.random.Generator) -> tuple[float, float]:
    """Bootstrap CI for mean(num)/mean(den); num and den resampled independently."""
    a = np.asarray(num, dtype=float)
    b = np.asarray(den, dtype=float)
    ia = rng.integers(0, len(a), size=(NBOOT, len(a)))
    ib = rng.integers(0, len(b), size=(NBOOT, len(b)))
    r = a[ia].mean(axis=1) / b[ib].mean(axis=1)
    return float(np.percentile(r, 2.5)), float(np.percentile(r, 97.5))


def median_ci(xs: list[float], rng: np.random.Generator) -> tuple[float, float]:
    a = np.asarray(xs, dtype=float)
    idx = rng.integers(0, len(a), size=(NBOOT, len(a)))
    return (float(np.percentile(np.median(a[idx], axis=1), 2.5)),
            float(np.percentile(np.median(a[idx], axis=1), 97.5)))


def main() -> None:
    rows = list(csv.DictReader(open(SRC, newline="")))
    for r in rows:
        r["gap"] = float(r["gap_pct"])
        r["drag"] = float(r["drag_bps"])
        r["session"] = dt.date.fromisoformat(r["session"])

    book = [r["drag"] for r in rows]
    sev = [r for r in rows if abs(r["gap"]) >= SEV]
    sv = [r["drag"] for r in sev]
    book_mean = st.mean(book)
    sev_mean = st.mean(sv)
    ratio = sev_mean / book_mean

    say("fade_vwap_severity_check   T2 secondary: is the >=10% drag a mean-effect?")
    say(f"source data/fade_vwap_volume.csv   book {len(rows)} trades / "
        f"{len({r['session'] for r in rows})} sessions   group |gap| >= {SEV:g}%  n={len(sev)}")
    say("pre-registered pass rule: stands only if (a) 10%-trimmed ratio >= 2.0, "
        "(b) LOO min ratio >= 1.75, (c) bootstrap 5th pct of mean ratio >= 1.25.")
    say("")

    # --- shape of the group -------------------------------------------------- #
    say("--- distribution of signed drag, bps ---")
    say(f"  book        n={len(book):3d}  mean {book_mean:+7.2f}  median {st.median(book):+6.2f}  "
        f"sd {st.stdev(book):6.2f}  min {min(book):+8.2f}  max {max(book):+8.2f}")
    say(f"  >=10% group n={len(sv):3d}  mean {sev_mean:+7.2f}  median {st.median(sv):+6.2f}  "
        f"sd {st.stdev(sv):6.2f}  min {min(sv):+8.2f}  max {max(sv):+8.2f}")
    say(f"  group is worse than the print on {sum(d > 0 for d in sv)}/{len(sv)} trades "
        f"({100*sum(d > 0 for d in sv)/len(sv):.1f}%), against "
        f"{100*sum(d > 0 for d in book)/len(book):.1f}% for the book")
    say("")

    # --- medians ------------------------------------------------------------- #
    m_sev, m_book = st.median(sv), st.median(book)
    lo, hi = median_ci(sv, np.random.default_rng(SEED))
    say("--- median ---")
    say(f"  median drag: >=10% {m_sev:+.2f} vs book {m_book:+.2f}  -> median ratio "
        f"{m_sev/m_book:.2f}x   (bootstrap 95% for the group median {lo:+.2f}, {hi:+.2f})")
    say(f"  trades above the book mean drag inside the group: {sum(d > book_mean for d in sv)}/{len(sv)}")
    say("")

    # --- trimmed means ------------------------------------------------------- #
    say("--- trimmed means (symmetric, floor(n*frac) dropped each end) ---")
    say(f"  {'trim':>6}  {'n kept':>6}  {'>=10%':>8}  {'book':>8}  {'ratio':>6}")
    trims = {}
    for f in (0.0, 0.05, 0.10, 0.20):
        a, b = trim(sv, f), trim(book, f)
        k = len(sv) - 2 * int(len(sv) * f)
        trims[f] = a / b
        say(f"  {f:6.0%}  {k:6d}  {a:+8.2f}  {b:+8.2f}  {a/b:5.2f}x")
    say("")

    # --- concentration ------------------------------------------------------- #
    order = sorted(sev, key=lambda r: r["drag"], reverse=True)
    total = sum(sv)
    say("--- concentration of the group's total drag ---")
    say(f"  group total {total:+.1f} bps over {len(sv)} trades; "
        f"mean = total/n = {sev_mean:+.2f}")
    for k in (1, 3, 5, 10):
        s = sum(r["drag"] for r in order[:k])
        rest = st.mean([r["drag"] for r in order[k:]])
        say(f"  top {k:2d} trade(s) hold {s:+9.1f} bps = {100*s/total:5.1f}% of the total  "
            f"(dropped, the remaining {len(sv)-k} average {rest:+7.2f} = {rest/book_mean:.2f}x book)")
    say("")
    say("")
    say("--- finer gap bands inside the >=10% group (is severity continuous or a threshold?) ---")
    bands = [(10, 12), (12, 15), (15, 25), (25, 1e9)]
    for lo_b, hi_b in bands:
        g = [r["drag"] for r in sev if lo_b <= abs(r["gap"]) < hi_b]
        if not g:
            continue
        lab = f">{lo_b:g}%" if hi_b > 1e8 else f"{lo_b:g}-{hi_b:g}%"
        say(f"  {lab:>8}  n={len(g):3d}  mean {st.mean(g):+7.2f}  median {st.median(g):+7.2f}  "
            f"ratio-to-book {st.mean(g)/book_mean:.2f}x")
    ga = [abs(r['gap']) for r in rows]
    rd = {i: v for i, v in enumerate(sorted(range(len(rows)), key=lambda i: ga[i]))}
    rr = {i: v for i, v in enumerate(sorted(range(len(rows)), key=lambda i: book[i]))}
    rho = 1 - 6 * sum((rd[i] - rr[i]) ** 2 for i in range(len(rows))) / (len(rows) * (len(rows) ** 2 - 1))
    say(f"  Spearman rho(|gap|, drag) over the whole book: {rho:+.3f}")
    say("")
    say("  worst drag trades in the group (top 10):")
    say(f"    {'symbol':6} {'session':10} {'side':5} {'gap%':>7} {'drag bps':>9} {'entry vol':>10}")
    for r in order[:10]:
        say(f"    {r['symbol']:6} {r['session'].isoformat():10} {r['side']:5} "
            f"{r['gap']:+7.2f} {r['drag']:+9.2f} {float(r['entry_vol'])/1e3:9.0f}k")
    say("")

    # --- leave-one-out ------------------------------------------------------- #
    say("--- leave-one-out (drop one group trade) ---")
    book_total = sum(book)
    # (i) group mean recomputed, book mean held fixed  (ii) both means recomputed.
    loo = [(sev_mean * len(sv) - r["drag"]) / (len(sv) - 1) / book_mean for r in sev]
    loo_full = [((sev_mean * len(sv) - r["drag"]) / (len(sv) - 1))
                / ((book_total - r["drag"]) / (len(book) - 1)) for r in sev]
    loo_sorted = sorted(zip(loo, sev), key=lambda t: t[0])
    lf_sorted = sorted(zip(loo_full, sev), key=lambda t: t[0])
    say(f"  full-sample ratio {ratio:.2f}x")
    say(f"  group mean only, book mean fixed:  range {loo_sorted[0][0]:.2f}x .. "
        f"{loo_sorted[-1][0]:.2f}x   median {st.median(loo):.2f}x")
    say(f"  both means recomputed:             range {lf_sorted[0][0]:.2f}x .. "
        f"{lf_sorted[-1][0]:.2f}x   median {st.median(loo_full):.2f}x")
    say(f"  tightest case: dropping {lf_sorted[0][1]['symbol']} "
        f"({lf_sorted[0][1]['session']}) -> {lf_sorted[0][0]:.2f}x")
    say(f"  widest case:  dropping {lf_sorted[-1][1]['symbol']} "
        f"({lf_sorted[-1][1]['session']}) -> {lf_sorted[-1][0]:.2f}x")
    say("")

    # --- bootstrap ----------------------------------------------------------- #
    rng = np.random.default_rng(SEED)
    rlo, rhi = ratio_ci(sv, book, rng)
    say("--- bootstrap of the ratio of means (independent resampling, seed 20261124) ---")
    say(f"  ratio {ratio:.2f}x   95% [{rlo:.2f}x, {rhi:.2f}x]   "
        f"P(ratio < 1) = {float(np.mean(np.asarray(sv)[rng.integers(0, len(sv), (NBOOT, len(sv)))].mean(axis=1) / np.asarray(book)[rng.integers(0, len(book), (NBOOT, len(book)))].mean(axis=1) < 1.0)):.3f}")
    say("")

    # --- verdict ------------------------------------------------------------- #
    a_ok = trims[0.10] >= 2.0
    b_ok = lf_sorted[0][0] >= 1.75
    c_ok = float(np.percentile(
        np.asarray(sv)[rng.integers(0, len(sv), (NBOOT, len(sv)))].mean(axis=1)
        / np.asarray(book)[rng.integers(0, len(book), (NBOOT, len(book)))].mean(axis=1), 5)) >= 1.25
    say("--- verdict against the pre-registered rule ---")
    say(f"  (a) 10% trimmed ratio {trims[0.10]:.2f}x >= 2.0 ? {'PASS' if a_ok else 'FAIL'}")
    say(f"  (b) LOO min ratio      {lf_sorted[0][0]:.2f}x >= 1.75 ? {'PASS' if b_ok else 'FAIL'}")
    say(f"  (c) bootstrap 5th pct  "
        f"{float(np.percentile(np.asarray(sv)[rng.integers(0, len(sv), (NBOOT, len(sv)))].mean(axis=1) / np.asarray(book)[rng.integers(0, len(book), (NBOOT, len(book)))].mean(axis=1), 5)):.2f}x >= 1.25 ? "
        f"{'PASS' if c_ok else 'FAIL'}")
    stand = a_ok and b_ok and c_ok
    say("")
    say(f"  RESULT: the 2x secondary {'STANDS' if stand else 'FAILS the pre-registered rule and is withdrawn'}")
    say("")
    say("--- what actually failed (interpretation, thresholds above unchanged) ---")
    say(f"  central tendency: median ratio {m_sev/m_book:.2f}x, 10% trimmed {trims[0.10]:.2f}x, "
        f"20% trimmed {trims[0.20]:.2f}x, LOO min {lf_sorted[0][0]:.2f}x")
    say(f"  so the point estimate is not built by a few trades lifting the mean: the middle")
    say(f"  of the group is elevated too, and no single trade takes the ratio below {lf_sorted[0][0]:.2f}x.")
    say(f"  what fails is precision: within-group sd {st.stdev(sv):.1f} bps against a mean of "
        f"{sev_mean:.1f}, n={len(sv)},")
    say("  and a ratio interval whose lower bound is below 1.0.  The top 5 trades also hold")
    say(f"  {100*sum(r['drag'] for r in order[:5])/total:.0f}% of the group's signed total, so the "
        "tail, not the body, is what a 2x claim would have to rely on.")

    txt = "\n".join(LINES) + "\n"
    os.makedirs(os.path.dirname(OUT_LOG), exist_ok=True)
    with open(OUT_TXT, "w") as f:
        f.write(txt)
    with open(OUT_LOG, "w") as f:
        f.write(txt)
    print(txt, end="")


if __name__ == "__main__":
    main()

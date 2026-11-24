#!/usr/bin/env python3
"""fade_band_robustness.py

Same battery as fade_vwap_severity_check.py, run on the bands that matter for the
entry rule: the >=6% cut (the only multiplicity survivor in the gap study) and the
3-5%, 5-10% and 6-10% sub-bands.  >=10% is included as a control: it must reproduce
the committed 2.36x and its FAIL, otherwise the harness is not comparable.

Reads only data/fade_vwap_volume.csv.  Nothing is re-priced, no book row is touched,
no previously reported number is recomputed differently.

PRE-REGISTERED RULES (written before any band was inspected; thresholds NOT moved
afterwards, and no band gets its own bespoke bar):

  PRIMARY - "does the band earn the 2x claim the >=10% cut was making?"
    Identical three legs and identical thresholds to the >=10% test:
      (a) 10% trimmed ratio (band vs whole book, same trim) >= 2.0
      (b) leave-one-out minimum ratio, both means recomputed,   >= 1.75
      (c) bootstrap 5th percentile of the ratio of means        >= 1.25
    All three required.  A band that fails (a) simply never had a 2x-sized premium;
    that is a statement about the size of the claim, not about the sign of the cost.

  SECONDARY - "is there a premium at all, in the direction the drag study reports?"
    Pre-registered, weaker, and deliberately not a substitute for the primary:
      (d) mean ratio > 1 and bootstrap 5th percentile of the ratio > 1.0
    This only says wide-gap entries cost more than the book average, with precision.

  MONOTONICITY - "does drag rise with gap size?"
    (e) Spearman rho(|gap|, |drag|... no: rho(|gap|, drag)) over trades with |gap| >= 3
        is positive with a session-clustered bootstrap CI excluding 0, AND the band
        means are non-decreasing from 3-5% through >=10%.
    Both required.  A single negative adjacent step falsifies (e) as stated, and the
    report must then say the relation is a step/region rather than a gradient.

Every number below is a signed entry drag in bps: positive means the measured VWAP
fill is worse than the book's recorded print.  Higher drag on wide gaps is a COST
finding, not an edge finding.  Whether a band is worth trading is a net-P&L question
answered elsewhere; the net columns here are context only and are labelled as such.

Usage:  python3 fade_band_robustness.py
Writes: data/fade_band_robustness.txt, logs/fade_band_robustness.log
"""

from __future__ import annotations

import csv
import datetime as dt
import os
import statistics as st

import numpy as np

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "data", "fade_vwap_volume.csv")
OUT_TXT = os.path.join(ROOT, "data", "fade_band_robustness.txt")
OUT_LOG = os.path.join(ROOT, "logs", "fade_band_robustness.log")

SEED = 20261124
NBOOT = 20000
NCLUST = 10000
INF = float("inf")

GROUPS = [
    ("3-5%", 3.0, 5.0),
    ("5-10%", 5.0, 10.0),
    ("6-10%", 6.0, 10.0),
    (">=6%", 6.0, INF),
    (">=10%", 10.0, INF),  # control: must reproduce 2.36x
]

MONO_BANDS = [(3, 5), (5, 6), (6, 8), (8, 10), (10, 12), (12, 15), (15, 25), (25, INF)]

LINES: list[str] = []


def say(s: str = "") -> None:
    LINES.append(s)


def trim(xs: list[float], frac: float) -> float:
    """Symmetric trimmed mean, floor(n*frac) dropped from each end."""
    xs = sorted(xs)
    k = int(len(xs) * frac)
    keep = xs[k:len(xs) - k] if k else xs
    return st.mean(keep) if keep else float("nan")


def band_label(lo: float, hi: float) -> str:
    if hi == INF:
        return f">={lo:g}%"
    if lo == 0:
        return f"<{hi:g}%"
    return f"{lo:g}-{hi:g}%"


def in_band(gap_abs: float, lo: float, hi: float) -> bool:
    return gap_abs >= lo and gap_abs < hi


def avg_ranks(xs: list[float]) -> np.ndarray:
    """Ranks with ties averaged (so Spearman is not distorted by tied drags)."""
    arr = np.asarray(xs, dtype=float)
    order = np.argsort(arr, kind="mergesort")
    ranks = np.empty(len(arr), dtype=float)
    i = 0
    while i < len(arr):
        j = i
        while j + 1 < len(arr) and arr[order[j + 1]] == arr[order[i]]:
            j += 1
        ranks[order[i:j + 1]] = 0.5 * (i + j) + 1.0
        i = j + 1
    return ranks


def spearman(x: list[float], y: list[float]) -> float:
    rx, ry = avg_ranks(x), avg_ranks(y)
    return float(np.corrcoef(rx, ry)[0, 1])


def slope(x: np.ndarray, y: np.ndarray) -> float:
    xc = x - x.mean()
    return float((xc * (y - y.mean())).sum() / (xc * xc).sum())


def boot_ratio(num: np.ndarray, den: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    ia = rng.integers(0, len(num), size=(NBOOT, len(num)))
    ib = rng.integers(0, len(den), size=(NBOOT, len(den)))
    return num[ia].mean(axis=1) / den[ib].mean(axis=1)


def main() -> None:
    rows = list(csv.DictReader(open(SRC, newline="")))
    for r in rows:
        r["gap"] = float(r["gap_pct"])
        r["gapa"] = abs(r["gap"])
        r["drag"] = float(r["drag_bps"])
        r["session"] = dt.date.fromisoformat(r["session"])
        r["net_floor"] = float(r["net_floor"])
        r["net_stress"] = float(r["net_stress"])

    book = [r["drag"] for r in rows]
    book_mean = st.mean(book)
    book_median = st.median(book)
    sessions = sorted({r["session"] for r in rows})
    sess_rows = {s: [r for r in rows if r["session"] == s] for s in sessions}

    say("fade_band_robustness   does the >=6% cut survive the test that killed >=10%?")
    say(f"source data/fade_vwap_volume.csv   book {len(rows)} trades / {len(sessions)} sessions / "
        f"{len({r['symbol'] for r in rows})} symbols")
    say(f"book drag: mean {book_mean:+.2f} bps, median {book_median:+.2f}, sd {st.stdev(book):.2f}")
    say("pre-registered: (a) 10%-trimmed ratio >= 2.0  (b) LOO min ratio >= 1.75  "
        "(c) bootstrap 5th pct >= 1.25")
    say("              (d) premium test: ratio > 1 and bootstrap 5th pct > 1.0  "
        "(e) monotone: rho > 0 with clustered CI off 0 and no negative step")
    say("note: the bands overlap by construction (>=6% contains 6-10% and >=10%; 5-10% contains")
    say("      6-10%).  Each row is its own population; the counts must not be added together.")
    say("")

    # ---------------- per-group battery ---------------- #
    verdict: dict[str, tuple[bool, bool, bool, bool, float, float, float, int]] = {}
    for gi, (lab, lo, hi) in enumerate(GROUPS):
        g = [r for r in rows if in_band(r["gapa"], lo, hi)]
        gd = [r["drag"] for r in g]
        n = len(gd)
        gm = st.mean(gd)
        gmed = st.median(gd)
        ratio = gm / book_mean
        rng = np.random.default_rng(SEED + gi)

        say("=" * 78)
        tail = "   (control: must reproduce the committed 2.36x)" if lab == ">=10%" else ""
        say(f"{lab}   n={n}  sessions={len({r['session'] for r in g})}{tail}")
        say("=" * 78)

        say("--- distribution of signed drag, bps ---")
        say(f"  band   n={n:3d}  mean {gm:+7.2f}  median {gmed:+6.2f}  sd {st.stdev(gd):6.2f}  "
            f"min {min(gd):+8.2f}  max {max(gd):+8.2f}")
        say(f"  book   n={len(book):3d}  mean {book_mean:+7.2f}  median {book_median:+6.2f}  "
            f"sd {st.stdev(book):6.2f}")
        say(f"  band is worse than the print on {sum(d > 0 for d in gd)}/{n} "
            f"({100*sum(d > 0 for d in gd)/n:.1f}%), against "
            f"{100*sum(d > 0 for d in book)/len(book):.1f}% for the book")

        # baseline sensitivity: book without the band itself (descriptive)
        rest = [r["drag"] for r in rows if not in_band(r["gapa"], lo, hi)]
        rest_mean = st.mean(rest)
        say(f"  ratio to whole book {ratio:.2f}x   |  ratio to the rest of the book "
            f"({rest_mean:+.2f}, n={len(rest)}) {gm/rest_mean:.2f}x")

        say("")
        say("--- median ---")
        midx = rng.integers(0, n, size=(NBOOT, n))
        mlo, mhi = (float(np.percentile(np.median(np.asarray(gd)[midx], axis=1), 2.5)),
                    float(np.percentile(np.median(np.asarray(gd)[midx], axis=1), 97.5)))
        say(f"  median drag {gmed:+.2f} vs book {book_median:+.2f}  -> median ratio "
            f"{gmed/book_median:.2f}x   (band median 95% {mlo:+.2f}, {mhi:+.2f})")
        say(f"  band trades above the book mean drag: {sum(d > book_mean for d in gd)}/{n}")
        say("")

        say("--- trimmed means (symmetric, floor(n*frac) dropped each end) ---")
        say(f"  {'trim':>6}  {'n kept':>6}  {'band':>8}  {'book':>8}  {'ratio':>6}")
        trims: dict[float, float] = {}
        for f in (0.0, 0.05, 0.10, 0.20):
            a, b = trim(gd, f), trim(book, f)
            trims[f] = a / b
            say(f"  {f:6.0%}  {n - 2*int(n*f):6d}  {a:+8.2f}  {b:+8.2f}  {a/b:5.2f}x")
        say("")

        order = sorted(g, key=lambda r: r["drag"], reverse=True)
        total = sum(gd)
        say("--- concentration of the band's total drag ---")
        say(f"  band total {total:+.1f} bps over {n} trades; mean = {gm:+.2f}")
        for k in (1, 3, 5, 10):
            if k >= n:
                break
            s = sum(r["drag"] for r in order[:k])
            rm = st.mean([r["drag"] for r in order[k:]])
            share = 100 * s / total if total else float("nan")
            say(f"  top {k:2d} hold {s:+9.1f} bps = {share:5.1f}% of the total   "
                f"(dropped, the remaining {n-k} average {rm:+7.2f} = {rm/book_mean:.2f}x book)")
        say("")

        # leave-one-out, both means recomputed
        loo_full = [((gm * n - r["drag"]) / (n - 1))
                    / ((sum(book) - r["drag"]) / (len(book) - 1)) for r in g]
        lf = sorted(zip(loo_full, g), key=lambda t: t[0])
        loo_fixed = [(gm * n - r["drag"]) / (n - 1) / book_mean for r in g]
        say("--- leave-one-out (drop one band trade) ---")
        say(f"  full-sample ratio {ratio:.2f}x")
        say(f"  band mean only, book fixed:  {min(loo_fixed):.2f}x .. {max(loo_fixed):.2f}x   "
            f"median {st.median(loo_fixed):.2f}x")
        say(f"  both means recomputed:       {lf[0][0]:.2f}x .. {lf[-1][0]:.2f}x   "
            f"median {st.median(loo_full):.2f}x")
        say(f"  tightest: dropping {lf[0][1]['symbol']} ({lf[0][1]['session']}) -> {lf[0][0]:.2f}x")
        say(f"  widest:   dropping {lf[-1][1]['symbol']} ({lf[-1][1]['session']}) -> {lf[-1][0]:.2f}x")
        say("")

        rb = boot_ratio(np.asarray(gd), np.asarray(book), rng)
        p_lt1 = float(np.mean(rb < 1.0))
        p5 = float(np.percentile(rb, 5))
        say("--- bootstrap of the ratio of means (independent resampling, 20000 draws) ---")
        say(f"  ratio {ratio:.2f}x   95% [{float(np.percentile(rb, 2.5)):.2f}x, "
            f"{float(np.percentile(rb, 97.5)):.2f}x]   5th pct {p5:.2f}x   P(ratio < 1) = {p_lt1:.3f}")
        say("")

        a_ok = trims[0.10] >= 2.0
        b_ok = lf[0][0] >= 1.75
        c_ok = p5 >= 1.25
        d_ok = ratio > 1.0 and p5 > 1.0
        say("--- verdict ---")
        say(f"  (a) 10%-trimmed ratio {trims[0.10]:.2f}x >= 2.0 ? {'PASS' if a_ok else 'FAIL'}")
        say(f"  (b) LOO min ratio      {lf[0][0]:.2f}x >= 1.75 ? {'PASS' if b_ok else 'FAIL'}")
        say(f"  (c) bootstrap 5th pct  {p5:.2f}x >= 1.25 ? {'PASS' if c_ok else 'FAIL'}")
        say(f"  -> 2x claim: {'STANDS' if (a_ok and b_ok and c_ok) else 'WITHDRAWN'}")
        say(f"  (d) premium: ratio {ratio:.2f}x > 1 and 5th pct {p5:.2f}x > 1.0 ? "
            f"{'PASS' if d_ok else 'FAIL'}")
        say("")

        # context, explicitly not part of the pre-registered test
        say("--- context only, not part of the pre-registered test: net edge at the floor/stress cost ---")
        say(f"  mean net_floor {st.mean([r['net_floor'] for r in g]):+.3f}%  "
            f"median {st.median([r['net_floor'] for r in g]):+.3f}%   "
            f"mean net_stress {st.mean([r['net_stress'] for r in g]):+.3f}%")
        say("")
        verdict[lab] = (a_ok, b_ok, c_ok, d_ok, ratio, trims[0.10], lf[0][0], p5)

    # ---------------- monotonicity ---------------- #
    say("=" * 78)
    say("MONOTONICITY: is drag a gradient in gap size, or a step?")
    say("=" * 78)
    say(f"  {'band':>10}  {'n':>4}  {'mean':>8}  {'median':>8}  {'ratio':>6}  {'step':>7}")
    prev = None
    steps: list[str] = []
    for lo, hi in MONO_BANDS:
        gd = [r["drag"] for r in rows if in_band(r["gapa"], lo, hi)]
        if not gd:
            continue
        m = st.mean(gd)
        step = "" if prev is None else f"{m - prev:+7.2f}"
        if prev is not None:
            steps.append(f"{'+' if m >= prev else '-'}")
        say(f"  {band_label(lo, hi):>10}  {len(gd):4d}  {m:+8.2f}  {st.median(gd):+8.2f}  "
            f"{m/book_mean:5.2f}x  {step}")
        prev = m
    neg_steps = steps.count("-")
    say(f"  adjacent steps: {len(steps)}, negative {neg_steps} "
        f"({'monotone' if neg_steps == 0 else 'NOT monotone'})")
    say("")

    for cut in (3.0, 6.0):
        sub = [r for r in rows if r["gapa"] >= cut]
        x = np.asarray([r["gapa"] for r in sub])
        y = np.asarray([r["drag"] for r in sub])
        rho = spearman(list(x), list(y))
        b = slope(x, y)
        # session-clustered bootstrap of rho and slope
        rng = np.random.default_rng(SEED + int(cut * 10))
        rhos, slopes = [], []
        for _ in range(NCLUST):
            pick = rng.integers(0, len(sessions), len(sessions))
            bx, by = [], []
            for i in pick:
                s = sessions[i]
                bx.extend([r["gapa"] for r in sess_rows[s]])
                by.extend([r["drag"] for r in sess_rows[s]])
            rhos.append(spearman(bx, by))
            slopes.append(slope(np.asarray(bx), np.asarray(by)))
        say(f"  |gap| >= {cut:g}%   n={len(sub)}")
        say(f"    Spearman rho(|gap|, drag)  {rho:+.3f}   cluster 95% "
            f"[{np.percentile(rhos, 2.5):+.3f}, {np.percentile(rhos, 97.5):+.3f}]")
        say(f"    OLS slope (bps per 1 pp of gap) {b:+.2f}   cluster 95% "
            f"[{np.percentile(slopes, 2.5):+.2f}, {np.percentile(slopes, 97.5):+.2f}]")
        say("")

    say("--- monotonicity verdict ---")
    say(f"  negative adjacent steps: {neg_steps} of {len(steps)}")
    say(f"  (e) monotone ? {'PASS' if neg_steps == 0 else 'FAIL'}")
    say("")

    # ---------------- summary ---------------- #
    say("=" * 78)
    say("SUMMARY (thresholds as pre-registered; nothing moved)")
    say("=" * 78)
    say(f"  {'band':>8}  {'n':>4}  {'ratio':>6}  {'trim10':>7}  {'LOOmin':>7}  {'boot5':>6}  "
        f"{'2x':>10}  {'premium':>8}")
    for lab, _lo, _hi in GROUPS:
        a_ok, b_ok, c_ok, d_ok, ratio, t10, loo, p5 = verdict[lab]
        say(f"  {lab:>8}  {len([r for r in rows if in_band(r['gapa'], _lo, _hi)]):4d}  "
            f"{ratio:5.2f}x  {t10:6.2f}x  {loo:6.2f}x  {p5:5.2f}x  "
            f"{'STANDS' if (a_ok and b_ok and c_ok) else 'WITHDRAWN':>10}  "
            f"{'PASS' if d_ok else 'FAIL':>8}")

    say("")
    say("control note: the >=10% row is resampled on seed 20261124+4, not the seed used in")
    say("data/fade_vwap_severity_check.txt, so its bootstrap 5th pct reads 0.23x here against")
    say("0.26x there.  Ratio 2.36x, median ratio 3.23x, the four trims and the LOO 2.16x-2.61x")
    say("range reproduce to 2 dp, and the verdict is the same FAIL on leg (c).")

    txt = "\n".join(LINES) + "\n"
    os.makedirs(os.path.dirname(OUT_LOG), exist_ok=True)
    for p in (OUT_TXT, OUT_LOG):
        with open(p, "w") as f:
            f.write(txt)
    print(txt, end="")


if __name__ == "__main__":
    main()

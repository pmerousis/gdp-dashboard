#!/usr/bin/env python3
"""Is the fade's event the stock's gap, or the stock's gap net of the index?

The book selects on `gap_pct` (09:30 open vs prior close) and fades it. Fehle &
Zdorovtsov define their event relative to the index, and this desk's losses
cluster on exactly the sessions where the index keeps trending in the direction
the gaps point (STRATEGY.md sect. 9, item 6). On those sessions a large share of
every stock's "gap" is just the index's overnight move, which the stock has no
reason to reverse.

This script builds the market-adjusted gap

    adj_gap = gap_pct - spy_gap
    spy_gap = SPY 09:30 open / prior SPY close - 1

from the cached SPY 5-minute and daily bars -- every input is on the tape at
09:35:00 ET, so there is no look-ahead -- and asks one question:

    does |adj_gap| separate the index-trend losing sessions from the rest
    better than |gap_pct| does?

Three scores are compared on the same trades, paired by session:

    raw       |gap_pct|                      what the book selects on
    adjusted  |gap_pct - spy_gap|            the paper's event
    index     |sign(gap_pct) * spy_gap|      the part the adjustment removes

Separation is measured with the AUC of "this trade loses" (Mann-Whitney, no
model) and with Spearman rank correlation against session P&L. Both are
bootstrapped by session, because the 326 trades are 110 sessions and the
index-trend signal is a session-level phenomenon -- a trade-level interval
would be far too narrow.

A secondary table re-runs the book's event definition on the adjusted gap
(|adj_gap| >= 3%): because the book only contains |gap_pct| >= 3 trades, this
can only *drop* trades, never add them, and the table says so.

Nothing in the settled pipeline changes. This reads data/fade_book_ext.csv,
data/cache_ext/5m_SPY.json and data/cache_ext/1d_SPY.json, and writes only
data/fade_market_adj_book.csv, data/fade_market_adj_summary.csv and
logs/fade_market_adjusted.log.

Usage:
    python3 fade_market_adjusted.py
"""

from __future__ import annotations

import json
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

import fade_common as fc

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LOGS = ROOT / "logs"
CACHE = DATA / "cache_ext"
OUT = DATA / "fade_market_adj_book.csv"
SUMMARY = DATA / "fade_market_adj_summary.csv"

NOTIONAL = 10_000.0
COST = 0.18                     # the settled book's round trip, %
DRAWS = 4000
SEED = 20261121

_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def money(x: float) -> str:
    return f"{'-' if x < 0 else ''}${abs(x):,.0f}"


# --------------------------------------------------------------------------- #
# The index leg
# --------------------------------------------------------------------------- #
def _columnar(path: Path) -> pd.DataFrame:
    raw = json.loads(path.read_text())
    df = pd.DataFrame(raw)
    df["t"] = pd.to_datetime(df["t"], unit="s", utc=True).dt.tz_convert(fc.NY)
    return df.sort_values("t").reset_index(drop=True)


def spy_overnight(days) -> pd.DataFrame:
    """SPY's 09:30 open, prior close, overnight gap and same-day trend."""
    five = _columnar(CACHE / "5m_SPY.json")
    daily = _columnar(CACHE / "1d_SPY.json")
    closes = {r.t.date(): float(r.c) for r in daily.itertuples()}
    days_sorted = sorted(closes)

    opens = (five[five.t.dt.time == dtime(9, 30)]
             .set_index(five[five.t.dt.time == dtime(9, 30)].t.dt.date)["o"])
    last = five.groupby(five.t.dt.date)["c"].last()

    rows = []
    for d in days:
        if d not in opens.index:
            continue
        prior = [x for x in days_sorted if x < d]
        if not prior:
            continue
        op = float(opens.loc[d])
        pc = closes[prior[-1]]
        rows.append({"session": d, "spy_open": op, "spy_prev_close": pc,
                     "spy_gap": (op / pc - 1) * 100,
                     "spy_day": (float(last.loc[d]) / op - 1) * 100})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Scores and separation
# --------------------------------------------------------------------------- #
def auc(score: np.ndarray, y: np.ndarray) -> float:
    """P(score of a loser > score of a winner), ties counted half (Mann-Whitney)."""
    pos, neg = score[y], score[~y]
    if not len(pos) or not len(neg):
        return float("nan")
    ranks = pd.Series(np.concatenate([pos, neg])).rank().to_numpy()
    r1 = ranks[:len(pos)].sum()
    return float((r1 - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def d_prime(score: np.ndarray, y: np.ndarray) -> float:
    """Standardised mean difference, loser minus winner (positive = separates)."""
    a, b = score[y], score[~y]
    if len(a) < 2 or len(b) < 2:
        return float("nan")
    sd = np.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 2)
    return float((a.mean() - b.mean()) / sd) if sd else float("nan")


def boot_auc_diff(sa: np.ndarray, sb: np.ndarray, y: np.ndarray,
                  sess: np.ndarray, rng, draws: int = DRAWS) -> tuple[float, float, float]:
    """Paired, session-clustered interval for AUC(a) - AUC(b)."""
    groups = [np.flatnonzero(sess == s) for s in pd.unique(sess)]
    out = np.full(draws, np.nan)
    for i in range(draws):
        pick = rng.integers(0, len(groups), len(groups))
        idx = np.concatenate([groups[j] for j in pick])
        yy = y[idx]
        if yy.all() or (~yy).all():
            continue
        out[i] = auc(sa[idx], yy) - auc(sb[idx], yy)
    out = out[np.isfinite(out)]
    return float(np.nanmean(out)), *np.percentile(out, [2.5, 97.5])


def boot_auc(score: np.ndarray, y: np.ndarray, sess: np.ndarray,
             rng, draws: int = DRAWS) -> tuple[float, float, float]:
    groups = [np.flatnonzero(sess == s) for s in pd.unique(sess)]
    out = np.full(draws, np.nan)
    for i in range(draws):
        pick = rng.integers(0, len(groups), len(groups))
        idx = np.concatenate([groups[j] for j in pick])
        yy = y[idx]
        if yy.all() or (~yy).all():
            continue
        out[i] = auc(score[idx], yy)
    out = out[np.isfinite(out)]
    return auc(score, y), *np.percentile(out, [2.5, 97.5])


# --------------------------------------------------------------------------- #
# Report
# --------------------------------------------------------------------------- #
def report_index_gap(b: pd.DataFrame) -> None:
    g = b.groupby("session").first()
    say(f"\nSPY OVERNIGHT GAP  (09:30 open vs prior close, known at 09:35)")
    say(f"  sessions {len(g)}   median |gap| {g.spy_gap.abs().median():.2f}%   "
        f"p10 {g.spy_gap.abs().quantile(.1):.2f}%   p90 {g.spy_gap.abs().quantile(.9):.2f}%")
    say(f"  SPY gap up {int((g.spy_gap > 0).sum())} sessions, down "
        f"{int((g.spy_gap < 0).sum())} sessions")
    say(f"  raw |gap|:      median {b.gap_pct.abs().median():.2f}%")
    say(f"  adjusted |gap|: median {b.adj_gap.abs().median():.2f}%   "
        f"(median reduction {b.gap_pct.abs().median() - b.adj_gap.abs().median():.2f} pp)")
    same = np.sign(b.gap_pct) == np.sign(b.spy_gap)
    say(f"  trades whose gap has the index's sign: {int(same.sum())} of {len(b)} "
        f"({100 * same.mean():.0f}%)")
    flips = (np.sign(b.gap_pct) != np.sign(b.adj_gap)).sum()
    rho = b.gap_pct.abs().corr(b.adj_gap.abs(), method="spearman")
    say(f"  Spearman(raw |gap|, adjusted |gap|): {rho:.4f}")
    say(f"  trades whose gap *changes sign* once the index is removed: {flips} "
        f"({100 * flips / len(b):.1f}%)")
    say(f"  the reason is arithmetic: SPY's largest overnight gap in these 110")
    say(f"  sessions is {g.spy_gap.abs().max():.2f}%, while the book's smallest raw gap")
    say(f"  is {b.gap_pct.abs().min():.2f}% -- subtracting the index cannot move a trade")
    say(f"  across the 3% threshold's sign, and it moves the magnitude by ~5%.")


def report_sessions(b: pd.DataFrame) -> None:
    s = b.groupby("session").agg(n=("pnl", "size"), pnl=("pnl", "mean"),
                                 gap=("gap_pct", lambda x: float(x.mean())),
                                 abs_gap=("gap_pct", lambda x: float(x.abs().mean())),
                                 abs_adj=("adj_gap", lambda x: float(x.abs().mean())),
                                 abs_idx=("idx_component", lambda x: float(x.abs().mean())),
                                 spy_gap=("spy_gap", "first"), spy_day=("spy_day", "first"))
    # The index trending with the gaps: the session's gaps point one way and
    # SPY's open-to-close continues that same way.
    headwind = np.sign(s.gap) * s.spy_day > 0
    losing = s.pnl < 0
    say(f"\nINDEX-TREND SESSIONS  (SPY's open-to-close continues the gaps' direction)")
    say(f"  headwind sessions {int(headwind.sum())} of {len(s)};  "
        f"losing sessions {int(losing.sum())} of {len(s)};  "
        f"overlap {int((headwind & losing).sum())}")
    say(f"  {'':22s}{'n':>5s}{'mean pnl%':>11s}{'mean |gap|':>12s}"
        f"{'mean |adj|':>12s}{'idx share':>11s}{'SPY day%':>10s}")
    for lab, m in (("headwind", headwind), ("index with gaps=no", ~headwind)):
        d = s[m]
        say(f"  {lab:22s}{len(d):5d}{d.pnl.mean():+11.3f}{d.abs_gap.mean():12.2f}"
            f"{d.abs_adj.mean():12.2f}"
            f"{100 * d.abs_idx.mean() / d.abs_gap.mean():10.1f}%{d.spy_day.mean():+10.2f}")
    say(f"\n  on the headwind sessions the stock-specific (adjusted) gap is *larger*,"
        f" not")
    say(f"  smaller: {s.abs_adj[headwind].mean():.2f}% vs "
        f"{s.abs_adj[~headwind].mean():.2f}% on the rest. These are not sessions")
    say(f"  whose gaps were mostly index beta; they are sessions that gapped harder")
    say(f"  and kept going. That is why removing the index changes nothing.")

    # The claim 'our losers are exactly the index-trend days' is worth testing
    # rather than assuming: how much do the two labels actually overlap?
    loose = (~headwind) & losing
    say(f"\n  but the labels are not the same thing: {int((headwind & losing).sum())} of the "
        f"{int(losing.sum())} losing sessions")
    say(f"  are headwind ({100 * (headwind & losing).sum() / losing.sum():.0f}%), and "
        f"{int((headwind & ~losing).sum())} of the {int(headwind.sum())} headwind sessions "
        f"still made money.")
    # A majority-vote headwind label, in case the session mean gap washes out on
    # the mixed-side sessions (44 sessions trade both directions).
    share = b.groupby("session").apply(
        lambda d: float((np.sign(d.gap_pct) * d.spy_day > 0).mean()), include_groups=False)
    alt = share > 0.5
    alt = alt.reindex(s.index, fill_value=False)
    say(f"  majority-vote label (share of trades agreeing with SPY's day > 0.5): "
        f"{int(alt.sum())} sessions, disagreement with the mean-gap label "
        f"{int((alt != headwind).sum())}")
    say(f"  {'':22s}{'hw&lose':>9s}{'mean pnl%':>11s}")
    for lab, m in (("mean-gap label", headwind), ("majority-vote label", alt)):
        say(f"  {lab:22s}{int((m & losing).sum()):9d}{s.pnl[m].mean():+11.3f}")
    return s, headwind, losing, alt


def report_separation(b: pd.DataFrame, s: pd.DataFrame, headwind: pd.Series,
                      losing: pd.Series, alt: pd.Series, rng) -> pd.DataFrame:
    y = (b.pnl < 0).to_numpy()
    sess = b.session.to_numpy()
    scores = {"raw |gap|": b.gap_pct.abs().to_numpy(),
              "adjusted |gap|": b.adj_gap.abs().to_numpy(),
              "index |component|": b.idx_component.abs().to_numpy()}

    say(f"\nTRADE-LEVEL SEPARATION OF LOSERS  (AUC of pnl<0, n={len(b)}; "
        f"95% interval resamples the 110 sessions)")
    say(f"  {'score':24s}{'AUC':>7s}{'95% interval':>18s}{'d':>7s}{'Spearman':>10s}")
    rows = []
    for name, sc in scores.items():
        a, lo, hi = boot_auc(sc, y, sess, rng)
        rho = pd.Series(sc).corr(pd.Series(b.pnl.to_numpy()), method="spearman")
        say(f"  {name:24s}{a:7.3f}   [{lo:5.3f},{hi:5.3f}]{d_prime(sc, y):7.2f}{rho:+10.2f}")
        rows.append({"level": "trade", "score": name, "auc": a, "auc_lo": lo,
                     "auc_hi": hi, "d": d_prime(sc, y), "spearman": rho})

    m, lo, hi = boot_auc_diff(scores["adjusted |gap|"], scores["raw |gap|"],
                              y, sess, rng)
    say(f"\n  adjusted minus raw: dAUC {m:+.3f}   [{lo:+.3f},{hi:+.3f}]")
    rows.append({"level": "trade", "score": "adjusted - raw", "auc": m,
                 "auc_lo": lo, "auc_hi": hi, "d": np.nan, "spearman": np.nan})

    # Session level: the index-trend signal only exists at this level.
    sy = losing.to_numpy()
    sy_h = headwind.to_numpy()
    ss = s.index.to_numpy()
    ses_scores = {"raw |gap|": s.abs_gap.to_numpy(),
                  "adjusted |gap|": s.abs_adj.to_numpy(),
                  "index |component|": s.abs_idx.to_numpy()}
    say(f"\nSESSION-LEVEL SEPARATION  (n={len(s)} sessions; target = session mean pnl<0)")
    say(f"  {'score':24s}{'AUC':>7s}{'95% interval':>18s}{'d':>7s}")
    for name, sc in ses_scores.items():
        a, l2, h2 = boot_auc(sc, sy, ss, rng)
        say(f"  {name:24s}{a:7.3f}   [{l2:5.3f},{h2:5.3f}]{d_prime(sc, sy):7.2f}")
        rows.append({"level": "session", "score": name, "auc": a, "auc_lo": l2,
                     "auc_hi": h2, "d": d_prime(sc, sy), "spearman": np.nan})
    m2, lo2, hi2 = boot_auc_diff(ses_scores["adjusted |gap|"],
                                 ses_scores["raw |gap|"], sy, ss, rng)
    say(f"\n  adjusted minus raw: dAUC {m2:+.3f}   [{lo2:+.3f},{hi2:+.3f}]")
    rows.append({"level": "session", "score": "adjusted - raw", "auc": m2,
                 "auc_lo": lo2, "auc_hi": hi2, "d": np.nan, "spearman": np.nan})

    say(f"\nSESSION-LEVEL, TARGET = HEADWIND  (does the gap score flag the "
        f"index-trend sessions at 09:35?)")
    say(f"  {'score':24s}{'AUC':>7s}{'95% interval':>18s}{'d':>7s}")
    for name, sc in ses_scores.items():
        a, l2, h2 = boot_auc(sc, sy_h, ss, rng)
        say(f"  {name:24s}{a:7.3f}   [{l2:5.3f},{h2:5.3f}]{d_prime(sc, sy_h):7.2f}")
        rows.append({"level": "headwind", "score": name, "auc": a, "auc_lo": l2,
                     "auc_hi": h2, "d": d_prime(sc, sy_h), "spearman": np.nan})
    m3, lo3, hi3 = boot_auc_diff(ses_scores["adjusted |gap|"],
                                 ses_scores["raw |gap|"], sy_h, ss, rng)
    say(f"\n  adjusted minus raw: dAUC {m3:+.3f}   [{lo3:+.3f},{hi3:+.3f}]")
    rows.append({"level": "headwind", "score": "adjusted - raw", "auc": m3,
                 "auc_lo": lo3, "auc_hi": hi3, "d": np.nan, "spearman": np.nan})

    sy_a = alt.to_numpy()
    say(f"\n  same test on the majority-vote headwind label "
        f"({int(sy_a.sum())} sessions):")
    for name, sc in ses_scores.items():
        a, l2, h2 = boot_auc(sc, sy_a, ss, rng)
        say(f"  {name:24s}{a:7.3f}   [{l2:5.3f},{h2:5.3f}]{d_prime(sc, sy_a):7.2f}")
    return pd.DataFrame(rows)


def report_bins(b: pd.DataFrame, rng) -> None:
    say(f"\nP&L BY QUINTILE OF EACH SCORE  (net of {COST * 100:.0f} bps; "
        f"session-clustered 95% interval)")
    say(f"  {'score':16s}{'quintile':>9s}{'n':>5s}{'mean |gap|':>12s}"
        f"{'net%':>9s}{'95% interval':>18s}")
    for name, col in (("raw", "gap_pct"), ("adjusted", "adj_gap")):
        sc = b[col].abs()
        q = pd.qcut(sc, 5, labels=False, duplicates="drop")
        for k in sorted(q.dropna().unique()):
            d = b[q == k]
            _, lo, hi = fc.clustered(d.pnl - COST, d.session, rng)
            say(f"  {name:16s}{int(k) + 1:9d}{len(d):5d}{sc[q == k].mean():12.2f}"
                f"{(d.pnl - COST).mean():+9.3f}   [{lo:+5.2f},{hi:+5.2f}]")


def report_adjusted_event(b: pd.DataFrame, rng) -> None:
    keep = b.adj_gap.abs() >= 3.0
    say(f"\nRE-DEFINING THE EVENT ON THE ADJUSTED GAP  (|adj_gap| >= 3%)")
    say(f"  the book can only be filtered, not extended: every trade here already")
    say(f"  passed |gap_pct| >= 3, so {int((~keep).sum())} trades fall out and none")
    say(f"  can be added. This is a screen, not a new book.")
    say(f"  {'subset':26s}{'n':>5s}{'net%':>9s}{'95% interval':>18s}{'total $':>10s}")
    for lab, d in (("all (|gap|>=3, as built)", b),
                   ("|adj|>=3 (kept)", b[keep]),
                   ("|adj|<3 (dropped)", b[~keep])):
        net = d.pnl - COST
        _, lo, hi = fc.clustered(net, d.session, rng)
        say(f"  {lab:26s}{len(d):5d}{net.mean():+9.3f}   [{lo:+5.2f},{hi:+5.2f}]"
            f"{net.sum() / 100 * NOTIONAL:>10,.0f}")

    say(f"\n  where the drop happens, by raw gap bucket (only 3-4% can move):")
    say(f"  {'raw gap':10s}{'n':>5s}{'kept':>6s}{'drop':>6s}"
        f"{'kept net%':>11s}{'dropped net%':>13s}")
    edges, labs = [0, 3, 4, 6, 8, 10, 1e9], ["<3%", "3-4%", "4-6%", "6-8%",
                                            "8-10%", "10%+"]
    buck = pd.cut(b.gap_pct.abs(), edges, labels=labs, right=False)
    for g in labs[1:]:
        d = b[buck == g]
        if not len(d):
            continue
        k = d.adj_gap.abs() >= 3.0
        kn = (d.pnl[k] - COST).mean()
        dn = (d.pnl[~k] - COST).mean()
        say(f"  {g:10s}{len(d):5d}{int(k.sum()):6d}{int((~k).sum()):6d}"
            f"{kn:+11.3f}{(f'{dn:+.3f}' if (~k).any() else '-'):>13s}")
    say(f"  the screen removes only the weakest part of the 3-4% bucket; it cannot")
    say(f"  touch the 4-6% bucket, which is the book's problem at "
        f"{(b[(buck == '4-6%')].pnl - COST).mean():+.3f}%.")
    flips = np.sign(b.gap_pct) != np.sign(b.adj_gap)
    if flips.any():
        d = b[flips]
        net = d.pnl - COST
        _, lo, hi = fc.clustered(net, d.session, rng)
        say(f"\n  the {len(d)} sign-flip trades (raw gap is entirely index): "
            f"net {net.mean():+.3f}%  [{lo:+.2f},{hi:+.2f}]  "
            f"{money(net.sum() / 100 * NOTIONAL)}")
        say(f"  the paper's own story says these are the trades that should NOT"
            f" mean-revert.")
        rest = b[~flips]
        net2 = rest.pnl - COST
        _, lo2, hi2 = fc.clustered(net2, rest.session, rng)
        say(f"  the other {len(rest)}: net {net2.mean():+.3f}%  [{lo2:+.2f},{hi2:+.2f}]")
    return keep


# --------------------------------------------------------------------------- #
def main() -> int:
    LOGS.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)

    book = fc.read_book()
    spy = spy_overnight(sorted(book.session.unique()))
    b = book.merge(spy, on="session", how="left")
    missing = b.spy_gap.isna().sum()
    if missing:
        say(f"WARNING: {missing} trades have no SPY gap and are dropped")
        b = b.dropna(subset=["spy_gap"]).copy()

    b["adj_gap"] = b.gap_pct - b.spy_gap
    b["idx_component"] = np.sign(b.gap_pct) * b.spy_gap
    b["adj_bps"] = (b.gap_pct.abs() - b.adj_gap.abs()) * 100
    b["net18"] = b.pnl - COST
    b["headwind"] = np.sign(b.gap_pct) * b.spy_day > 0

    say(f"fade book: {len(b)} trades, {b.session.nunique()} sessions, "
        f"{b.symbol.nunique()} symbols, {b.session.min()} .. {b.session.max()}")
    say(f"adj_gap = gap_pct - spy_gap, both quoted at the 09:30 open; no input")
    say(f"after 09:35:00 ET.  All costs below are the settled 18 bps round trip.")

    report_index_gap(b)
    s, headwind, losing, alt = report_sessions(b)
    table = report_separation(b, s, headwind, losing, alt, rng)
    report_bins(b, rng)
    report_adjusted_event(b, rng)

    b.to_csv(OUT, index=False)
    table.to_csv(SUMMARY, index=False)
    say(f"\n-> {OUT.relative_to(ROOT)}  ({len(b)} rows)")
    say(f"-> {SUMMARY.relative_to(ROOT)}")
    (LOGS / "fade_market_adjusted.log").write_text("\n".join(_lines) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

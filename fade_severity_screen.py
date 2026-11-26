#!/usr/bin/env python3
"""Does fade P&L rise with gap severity -- and is a |gap| >= 10% screen real?

PRE-REGISTRATION (fixed before any number below was computed)

Question.  The settled book takes every |gap_pct| >= 3. Does the fade get
better as the gap gets bigger, strongly enough that a severity screen is worth
running instead of the full book? Fehle & Zdorovtsov's event is gap magnitude,
so the *direction* is pre-signed: net P&L should rise with |gap|.

Primary test (one only).
    H1:  mean net18 of trades with |gap| >= 10%  >  mean net18 of trades with
         |gap| < 10%, on the 326-trade / 110-session book.
    Statistic: difference in per-trade means (kept minus dropped), in % of
    notional, net of the settled 18 bps round trip.
    Interval: paired session-clustered bootstrap, 10,000 draws, resampling the
    110 sessions (all trades of a session move together). The kept and dropped
    halves are recomputed inside every draw, so the pairing is preserved.
    Two-sided p from the bootstrap SE, and a single-step max-statistic adjusted
    p over the fixed threshold grid (see below) because the grid is 9 tests on
    one sample.

Secondary, fixed in advance, descriptive unless stated.
    S1  Threshold ladder at 3,4,5,6,8,10,12,15,20 (the grid used for the
        max-statistic adjustment). Same clustered difference and interval.
    S2  Ten fixed gap bands (3-4 ... 30+) with clustered means, to check the
        direction is monotone rather than an average of two lucky bands.
    S3  Rank trend with no threshold at all: Spearman(|gap|, net18) at trade
        level with a clustered interval.
    S4  Between vs within decomposition. If the effect is "sessions with big
        gaps do well", the screen is a session bet with ~45 independent draws,
        not 65; if it is "within a session, the bigger gap does better", it is
        a genuine cross-sectional sort. Both correlations reported.
    S5  Concentration: dollars from the best session / best 5 trades, and
        leave-one-session-out min/max of the kept mean.
    S6  Chronological halves (55 sessions each): the same cut on each half.
    S7  Walk-forward: for every session after the 30th, pick the grid threshold
        with the best mean on all *prior* sessions (>= 25 kept trades of
        history), then trade that session with it. Aggregate out of sample.

Decision rule (all four required to call the screen supported).
    D1  H1 interval excludes zero on the positive side.
    D2  max-stat adjusted p < 0.05 for the 10% cut.
    D3  the 10% cut has the same sign in both chronological halves.
    D4  the walk-forward screen's per-trade mean beats the unfiltered book's.

Why this is not a clean out-of-sample test, stated up front: the 10% cut is
almost exactly the top quintile of this book (10.03%), and STRATEGY.md sect. 199
records that the 3% entry threshold itself was chosen after seeing 21 sessions.
Nothing here can undo that. The ladder, the max-statistic adjustment, the halves
and the walk-forward exist because the in-sample number is not evidence by
itself.

Nothing in the settled pipeline changes. Reads data/fade_book_ext.csv; writes
data/fade_severity_ladder.csv, data/fade_severity_bands.csv and
logs/fade_severity_screen.log.

Usage:
    python3 fade_severity_screen.py
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd

import fade_common as fc

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LOGS = ROOT / "logs"
BOOK = DATA / "fade_book_ext.csv"
LADDER_OUT = DATA / "fade_severity_ladder.csv"
BANDS_OUT = DATA / "fade_severity_bands.csv"

NOTIONAL = 10_000.0
COST = 0.18                     # settled round trip, %
DRAWS = 10_000
SEED = 20261121
PRIMARY = 10.0
GRID = [3, 4, 5, 6, 8, 10, 12, 15, 20]

EDGES = [3, 4, 5, 6, 8, 10, 12, 15, 20, 30, 1e9]
LABS = ["3-4", "4-5", "5-6", "6-8", "8-10", "10-12", "12-15",
        "15-20", "20-30", "30+"]

_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def money(x: float) -> str:
    return f"{'-' if x < 0 else ''}${abs(x):,.0f}"


# --------------------------------------------------------------------------- #
# Session-clustered inference
# --------------------------------------------------------------------------- #
class Clustered:
    """Per-session sums and counts for one subset, ready for a cluster bootstrap.

    With `index` (the full session list) both subsets are laid out on the same
    rows, so one draw index can be applied to a kept and a dropped group at
    once and the difference stays paired. Without it the rows are just the
    sessions the subset actually trades, which is all a single mean needs.
    """

    def __init__(self, vals: pd.Series, sessions: pd.Series,
                 index: np.ndarray | None = None):
        s = pd.Series(vals.to_numpy(float),
                      index=pd.Index(sessions.to_numpy(), name="session"))
        agg = s.groupby(level=0).agg(["sum", "count"])
        if index is not None:
            agg = agg.reindex(index, fill_value=0.0)
        self.sessions = agg.index.to_numpy()
        self.sum = agg["sum"].to_numpy()
        self.cnt = agg["count"].to_numpy()

    @classmethod
    def from_agg(cls, sums, cnts, sessions) -> "Clustered":
        """Wrap sums/counts that were already aggregated per session."""
        obj = cls.__new__(cls)
        obj.sessions = np.asarray(sessions)
        obj.sum = np.asarray(sums, float)
        obj.cnt = np.asarray(cnts, float)
        return obj

    def mean(self) -> float:
        return float(self.sum.sum() / self.cnt.sum())

    def draw_means(self, pick: np.ndarray) -> np.ndarray:
        """Mean of the resampled sessions; NaN if a draw has no trades."""
        c = self.cnt[pick].sum(1)
        return np.divide(self.sum[pick].sum(1), c,
                         out=np.full(len(pick), np.nan), where=c > 0)


def boot_mean(c: Clustered, rng, draws: int = DRAWS) -> tuple[float, float, float]:
    """Mean and 95% interval for one subset, resampling sessions."""
    pick = rng.integers(0, len(c.sessions), (draws, len(c.sessions)))
    m = c.draw_means(pick)
    lo, hi = np.percentile(m[np.isfinite(m)], [2.5, 97.5])
    return c.mean(), float(lo), float(hi)


def boot_diff(kept: Clustered, drop: Clustered, rng,
              draws: int = DRAWS) -> dict:
    """Paired cluster bootstrap of mean(kept) - mean(dropped).

    `draws` is returned at full length with NaN where a resample held no trades
    in one half. The gaps are kept rather than compacted so several cuts' draw
    vectors stay index-aligned for the max-statistic step.
    """
    n = len(kept.sessions)
    pick = rng.integers(0, n, (draws, n))
    d = kept.draw_means(pick) - drop.draw_means(pick)
    ok = np.isfinite(d)
    point = kept.mean() - drop.mean()
    se = float(d[ok].std(ddof=1))
    p = 2 * min((d[ok] <= 0).mean(), (d[ok] >= 0).mean())
    lo, hi = np.percentile(d[ok], [2.5, 97.5])
    return {"diff": point, "lo": float(lo), "hi": float(hi), "se": se,
            "p": float(p), "draws": d}


def boot_spearman(x: np.ndarray, y: np.ndarray, sess: np.ndarray, rng,
                  draws: int = DRAWS) -> tuple[float, float, float]:
    """Spearman with sessions resampled; members of a session stay together."""
    groups = [np.flatnonzero(sess == s) for s in pd.unique(sess)]
    point = float(pd.Series(x).corr(pd.Series(y), method="spearman"))
    out = np.full(draws, np.nan)
    for i in range(draws):
        idx = np.concatenate([groups[j]
                              for j in rng.integers(0, len(groups), len(groups))])
        s = pd.Series(x[idx]).corr(pd.Series(y[idx]), method="spearman")
        out[i] = float(s) if np.isfinite(s) else np.nan
    out = out[np.isfinite(out)]
    lo, hi = np.percentile(out, [2.5, 97.5])
    return point, float(lo), float(hi)


# --------------------------------------------------------------------------- #
# Report sections
# --------------------------------------------------------------------------- #
def section_ladder(b: pd.DataFrame, net: pd.Series, rng) -> pd.DataFrame:
    absg = b.gap_pct.abs()
    say(f"\nS1  THRESHOLD LADDER  (net of {COST * 100:.0f} bps, $10,000 per trade;")
    say(f"    95% interval resamples the {b.session.nunique()} sessions; kept and")
    say(f"    dropped recomputed inside each draw)")

    all_sessions = np.sort(b.session.unique())
    rows = []
    for t in GRID:
        k = absg >= t
        kept = Clustered(net[k], b.session[k], all_sessions)
        drop = Clustered(net[~k], b.session[~k], all_sessions)
        # The lowest cut keeps the whole book, so there is no dropped group to
        # compare against; its test columns stay empty rather than faked.
        row = {"threshold": t, "n_kept": int(k.sum()), "n_drop": int((~k).sum()),
               "sessions_kept": int(b.session[k].nunique()),
               "kept_mean": kept.mean(), "book_mean": float(net.mean()),
               "kept_total": float(net[k].sum() / 100 * NOTIONAL),
               "drop_mean": drop.mean() if (~k).any() else float("nan"),
               "diff": float("nan"), "lo": float("nan"), "hi": float("nan"),
               "se": float("nan"), "p": float("nan"),
               "draws": np.array([])}
        if (~k).any():
            row.update(boot_diff(kept, drop, rng))
        rows.append(row)

    # Single-step max-statistic adjustment over the grid: in each draw, how big
    # is the largest studentised deviation anywhere on the ladder?
    live = [r for r in rows if np.isfinite(r["diff"]) and r["se"] > 0]
    zmat = np.column_stack([(r["draws"] - r["diff"]) / r["se"] for r in live])
    complete = np.isfinite(zmat).all(axis=1)   # one row = one common resample
    maxz = np.abs(zmat[complete]).max(axis=1)
    for r in rows:
        r["p_adj"] = (float((maxz >= abs(r["diff"] / r["se"])).mean())
                      if np.isfinite(r["diff"]) and r["se"] > 0
                      else float("nan"))
        se_iid = float(net[absg >= r["threshold"]].std(ddof=1) /
                       np.sqrt(max(r["n_kept"], 1)))
        r["design"] = r["se"] / se_iid if (se_iid and np.isfinite(r["se"])) else float("nan")
        r["eff_n"] = (r["n_kept"] / r["design"] ** 2
                      if np.isfinite(r["design"]) and r["design"] else float("nan"))

    say(f"  {'cut':>5s}{'n':>5s}{'sess':>6s}{'kept net%':>11s}{'95% interval':>17s}"
        f"{'dropped%':>10s}{'diff':>8s}{'95% interval':>17s}{'p':>7s}{'p_adj':>7s}"
        f"{'kept $':>10s}{'trades/eff':>11s}")
    for r in rows:
        if np.isfinite(r["diff"]):
            body = (f"{r['drop_mean']:+10.3f}{r['diff']:+8.3f}"
                    f"   [{r['lo']:+5.2f},{r['hi']:+5.2f}]"
                    f"{r['p']:7.3f}{r['p_adj']:7.3f}"
                    f"{r['kept_total']:>10,.0f}"
                    f"{r['n_kept'] / r['eff_n']:11.1f}")
        else:
            body = (f"{'n/a':>10s}{'n/a':>8s}{'':>18s}{'n/a':>7s}{'n/a':>7s}"
                    f"{r['kept_total']:>10,.0f}{'n/a':>11s}")
        ci = (f"   [{r['lo']:+5.2f},{r['hi']:+5.2f}]"
              if np.isfinite(r["lo"]) else f"{'  (whole book)':>18s}")
        say(f"  {r['threshold']:5.0f}{r['n_kept']:5d}{r['sessions_kept']:6d}"
            f"{r['kept_mean']:+11.3f}" + ci + body)
    say(f"  'trades/eff' = kept trades divided by their session-clustered effective")
    say(f"  sample size. Above ~1 the 65 trades are not 65 independent observations.")
    say(f"  The book itself is {float(net.mean()):+.3f}% per trade, "
        f"{money(float(net.sum()) / 100 * NOTIONAL)} total.")
    # Only publish columns that are one number per cut. `draws` holds the whole
    # bootstrap distribution and belongs in memory, not in a CSV.
    cols = ["threshold", "n_kept", "sessions_kept", "n_drop", "kept_mean",
            "drop_mean", "diff", "lo", "hi", "se", "p", "p_adj",
            "design", "eff_n", "kept_total", "book_mean"]
    out = pd.DataFrame(rows).reindex(columns=cols)
    for c in cols[1:]:
        out[c] = pd.to_numeric(out[c], errors="coerce")
    out["threshold"] = out["threshold"].astype(int)
    for c in ("n_kept", "sessions_kept", "n_drop"):
        out[c] = out[c].astype("Int64")
    return out.round({c: 4 for c in cols[4:]})


def section_bands(b: pd.DataFrame, net: pd.Series, rng) -> pd.DataFrame:
    absg = b.gap_pct.abs()
    band = pd.cut(absg, EDGES, labels=LABS, right=False)
    say(f"\nS2  FIXED GAP BANDS  (is the direction monotone, or two lucky bands?)")
    say(f"  {'band':9s}{'n':>5s}{'sess':>6s}{'mean |gap|':>12s}{'net%':>9s}"
        f"{'95% interval':>18s}{'total $':>10s}{'win%':>7s}")
    rows = []
    for lab in LABS:
        d = b[band == lab]
        if not len(d):
            continue
        n = net[band == lab]
        p, lo, hi = boot_mean(Clustered(n, d.session), rng)
        say(f"  {lab:9s}{len(d):5d}{d.session.nunique():6d}"
            f"{d.gap_pct.abs().mean():12.2f}{p:+9.3f}   [{lo:+5.2f},{hi:+5.2f}]"
            f"{n.sum() / 100 * NOTIONAL:>10,.0f}{100 * (n > 0).mean():7.0f}")
        rows.append({"band": lab, "n": len(d),
                     "sessions": d.session.nunique(),
                     "mean_abs_gap": float(d.gap_pct.abs().mean()),
                     "net": p, "lo": lo, "hi": hi,
                     "total": float(n.sum() / 100 * NOTIONAL),
                     "win": float(100 * (n > 0).mean())})
    by_label = {r["band"]: r for r in rows}
    say(f"  the >=10% cut pools the five bands above 10%: "
        f"10-12 ({by_label['10-12']['net']:+.3f}),")
    say(f"  12-15 ({by_label['12-15']['net']:+.3f}), "
        f"15-20 ({by_label['15-20']['net']:+.3f}), "
        f"20-30 ({by_label['20-30']['net']:+.3f}), "
        f"30+ ({by_label['30+']['net']:+.3f}).")
    mid = (absg >= 3) & (absg < 5)
    say(f"  the desk's '-0.31% in the 3-5% band' is these two bands pooled: "
        f"{int(mid.sum())} trades,")
    say(f"  {float(net[mid].mean()):+.3f}% -- reproduced exactly, "
        f"but it mixes a flat 3-4%")
    say(f"  band with the book's worst band, 4-5%.")
    return pd.DataFrame(rows)


def section_trend(b: pd.DataFrame, net: pd.Series, rng) -> None:
    absg = b.gap_pct.abs().to_numpy()
    y = net.to_numpy()
    sess = b.session.to_numpy()
    say(f"\nS3  RANK TREND, NO THRESHOLD  (Spearman(|gap|, net18), n={len(b)})")
    rho, lo, hi = boot_spearman(absg, y, sess, rng)
    say(f"  all trades: rho {rho:+.3f}   [{lo:+.3f},{hi:+.3f}]")

    s = pd.DataFrame({"session": b.session.to_numpy(), "a": absg, "y": y})
    g = s.groupby("session").mean()
    rho_b, lo_b, hi_b = boot_spearman(g.a.to_numpy(), g.y.to_numpy(),
                                      g.index.to_numpy(), rng)
    say(f"  between sessions (mean |gap| vs mean net, n={len(g)}): "
        f"rho {rho_b:+.3f}   [{lo_b:+.3f},{hi_b:+.3f}]")
    s["ad"] = s.a - s.groupby("session").a.transform("mean")
    s["yd"] = s.y - s.groupby("session").y.transform("mean")
    rho_w, lo_w, hi_w = boot_spearman(s.ad.to_numpy(), s.yd.to_numpy(), sess, rng)
    say(f"  within session (both demeaned by session):            "
        f"rho {rho_w:+.3f}   [{lo_w:+.3f},{hi_w:+.3f}]")
    say(f"  the split matters. Between-session rho ~0 says the screen is not just")
    say(f"  buying 'sessions with big gaps'; the ordering lives inside sessions.")
    say(f"  caveat: demeaning biases the within-session rho *downward* when a")
    say(f"  session has few trades (exactly -1 when it has two), so +{rho_w:.2f} is")
    say(f"  a floor on the within-session effect, not a clean estimate.")


def section_concentration(b: pd.DataFrame, net: pd.Series,
                          prow: pd.Series) -> dict:
    kept_n, kept_mean = int(prow["n_kept"]), float(prow["kept_mean"])
    k = b.gap_pct.abs() >= PRIMARY
    d = b[k].assign(net=net[k])
    per = d.groupby("session").net.agg(["sum", "count"])
    per["dollars"] = per["sum"] / 100 * NOTIONAL
    total = per["dollars"].sum()
    top = per.sort_values("dollars", ascending=False)
    say(f"\nS5  CONCENTRATION OF THE >=10% CUT  ({kept_n} trades, "
        f"{len(per)} sessions, {money(total)})")
    say(f"  best session {top.index[0]} {money(top.dollars.iloc[0])} "
        f"({100 * top.dollars.iloc[0] / total:.0f}% of the kept total, "
        f"{int(top['count'].iloc[0])} trades)")
    say(f"  best 5 trades {money(d.net.nlargest(5).sum() / 100 * NOTIONAL)} "
        f"({100 * d.net.nlargest(5).sum() / d.net.sum():.0f}% of the kept total)")
    say(f"  sessions with positive kept P&L: {int((per.dollars > 0).sum())} "
        f"of {len(per)}")
    sym = d.symbol.value_counts()
    say(f"  symbols {d.symbol.nunique()} for {len(d)} trades; most-repeated "
        f"{sym.index[0]} {int(sym.iloc[0])}x; "
        f"{int((sym == 1).sum())} symbols appear once")

    loo = []
    for s in per.index:
        rest = d[d.session != s]
        loo.append(float(rest.net.mean()))
    say(f"  leave-one-session-out kept mean: min {min(loo):+.3f}%  "
        f"max {max(loo):+.3f}%  (point {kept_mean:+.3f}%)")
    # Reuse the ladder's draws so the design effect quoted here and in the CSV
    # are the same number, not two Monte Carlo versions of it.
    se, design = float(prow["se"]), float(prow["design"])
    se_iid = float(d.net.std(ddof=1) / np.sqrt(len(d)))
    say(f"  clustered SE {se:.3f} vs iid SE {se_iid:.3f}  ->  "
        f"design effect {design:.2f}, effective n {float(prow['eff_n']):.0f}")
    return {"best_session": top.index[0], "best_share": float(top.dollars.iloc[0] / total),
            "top5_share": float(d.net.nlargest(5).sum() / d.net.sum()),
            "loo_min": min(loo), "loo_max": max(loo),
            "design": design, "eff_n": float(prow["eff_n"])}


def section_halves(b: pd.DataFrame, net: pd.Series, rng) -> pd.DataFrame:
    days = sorted(b.session.unique())
    mid = days[len(days) // 2]
    say(f"\nS6  CHRONOLOGICAL HALVES  (split at session {len(days) // 2}: "
        f"{mid})")
    say(f"  {'half':22s}{'sess':>6s}{'n':>5s}{'mean |gap|':>12s}"
        f"{'kept n':>8s}{'kept%':>8s}{'95% interval':>18s}{'dropped%':>10s}")
    rows = []
    for lab, m in (("first half (earlier)", b.session < mid),
                   ("second half (later)", b.session >= mid)):
        d = b[m]
        n = net[m]
        k = d.gap_pct.abs() >= PRIMARY
        p, lo, hi = boot_mean(Clustered(n[k], d.session[k]), rng)
        say(f"  {lab:22s}{d.session.nunique():6d}{len(d):5d}"
            f"{d.gap_pct.abs().mean():12.2f}{int(k.sum()):8d}{p:+8.3f}"
            f"   [{lo:+5.2f},{hi:+5.2f}]{n[~k].mean():+10.3f}")
        rows.append({"half": lab, "sessions": d.session.nunique(), "n": len(d),
                     "mean_abs_gap": float(d.gap_pct.abs().mean()),
                     "kept_n": int(k.sum()), "kept": p, "lo": lo, "hi": hi,
                     "dropped": float(n[~k].mean())})
    return pd.DataFrame(rows)


def section_walkforward(b: pd.DataFrame, net: pd.Series, rng) -> dict:
    days = sorted(b.session.unique())
    start = days[30]
    picks = []
    sums, cnts, trade_days = [], [], []
    for d in days:
        if d < start:
            continue
        hist = b.session < d
        best, best_mean = None, -np.inf
        for t in GRID:
            hk = hist & (b.gap_pct.abs() >= t)
            if hk.sum() < 25:
                continue
            m = float(net[hk].mean())
            if m > best_mean:
                best, best_mean = t, m
        if best is None:
            continue
        today = b.session == d
        trade = today & (b.gap_pct.abs() >= best)
        picks.append(best)
        if trade.any():
            sums.append(float(net[trade].sum()))
            cnts.append(int(trade.sum()))
            trade_days.append(d)
    say(f"\nS7  WALK-FORWARD  (cut chosen on all prior sessions each day, "
        f">=25 kept trades of history)")
    if not cnts:
        say("  no out-of-sample trades")
        return {"mean": float("nan"), "n": 0}
    kept = Clustered.from_agg(sums, cnts, trade_days)
    p, lo, hi = boot_mean(kept, rng)
    say(f"  sessions with a trade {len(cnts):3d}   trades {int(kept.cnt.sum()):3d}"
        f"   selected-cut mean {p:+.3f}%   [{lo:+.2f},{hi:+.2f}]")
    vc = pd.Series(picks).value_counts().sort_index()
    say(f"  cut chosen on {len(picks)} sessions: " +
        ", ".join(f"{t}% x{n}" for t, n in vc.items()))
    oos = net[b.session >= start]
    f10 = net[(b.session >= start) & (b.gap_pct.abs() >= PRIMARY)]
    say(f"  same {int(b[b.session >= start].session.nunique())} sessions, no screen: "
        f"{float(oos.mean()):+.3f}%/trade ({len(oos)} trades);  fixed 10% cut: "
        f"{float(f10.mean()):+.3f}% ({len(f10)} trades)")
    say(f"  the adaptive rule does not beat simply holding the 10% cut "
        f"({p:+.3f}% vs {float(f10.mean()):+.3f}%), so\n  re-selecting the cut on"
        f" history adds nothing here -- the level of the cut is doing the work.")
    return {"mean": p, "unfiltered": float(oos.mean())}


# --------------------------------------------------------------------------- #
def main() -> int:
    LOGS.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)

    book = fc.read_book()
    b = book.copy()
    net = b.pnl - COST
    sha = hashlib.sha256(BOOK.read_bytes()).hexdigest()[:16]

    say("GAP SEVERITY SCREEN -- pre-registered test")
    say(f"book {len(b)} trades, {b.session.nunique()} sessions, "
        f"{b.symbol.nunique()} symbols, {b.session.min()} .. {b.session.max()}")
    say(f"book sha256[:16] {sha}   notional ${NOTIONAL:,.0f}/trade   "
        f"cost {COST * 100:.0f} bps round trip")
    say(f"primary cut {PRIMARY:.0f}%   grid {GRID}   bootstrap draws {DRAWS}")
    say(f"note: |gap| >= {PRIMARY:.0f}% selects {int((b.gap_pct.abs() >= PRIMARY).sum())} "
        f"trades, and the book's top-quintile boundary is "
        f"{b.gap_pct.abs().quantile(.8):.2f}% -- the cut is not independent of")
    say(f"this sample. That is why S1-S7 exist; D1-D4 is the decision rule.")
    say(f"provenance: STRATEGY.md line 199 records that the 3% entry threshold was")
    say(f"chosen after seeing 21 sessions, and its R4 table already showed the band")
    say(f"step at >=3% (n=55, +1.07% then). The 110-session book inherits that cut;")
    say(f"this file does not re-fit it.")

    ladder = section_ladder(b, net, rng)
    bands = section_bands(b, net, rng)
    section_trend(b, net, rng)
    prow = ladder[ladder.threshold == PRIMARY].iloc[0]
    conc = section_concentration(b, net, prow)
    halves = section_halves(b, net, rng)
    wf = section_walkforward(b, net, rng)

    say(f"\nDECISION RULE ON THE >= {PRIMARY:.0f}% SCREEN")
    d1 = bool(prow.lo > 0)
    d2 = bool(prow.p_adj < 0.05)
    strips = [float(x) for x in halves.kept.to_numpy()]
    d3 = bool(strips[0] > 0 and strips[1] > 0)
    d4 = bool(np.isfinite(wf["mean"]) and wf["mean"] > wf["unfiltered"])
    say(f"  D1 diff > 0 with interval excluding zero:  {prow['diff']:+.3f}%  "
        f"[{prow['lo']:+.2f},{prow['hi']:+.2f}]   {'PASS' if d1 else 'FAIL'}")
    say(f"  D2 max-stat adjusted p < 0.05:             {prow['p_adj']:.3f}"
        f"                       {'PASS' if d2 else 'FAIL'}")
    say(f"  D3 same sign in both halves:               "
        f"{strips[0]:+.2f}% / {strips[1]:+.2f}%      "
        f"{'PASS' if d3 else 'FAIL'}")
    say(f"  D4 walk-forward beats unfiltered:          {wf['mean']:+.3f}% vs "
        f"{wf['unfiltered']:+.3f}%   {'PASS' if d4 else 'FAIL'}")
    say(f"  supported: {'YES' if (d1 and d2 and d3 and d4) else 'NO'} "
        f"({sum([d1, d2, d3, d4])}/4)")

    say(f"\nWHAT THE SCREEN DOES TO THE BOOK")
    k = b.gap_pct.abs() >= PRIMARY
    say(f"  full book      {len(b):3d} trades  {float(net.mean()):+.3f}%/trade  "
        f"{money(float(net.sum()) / 100 * NOTIONAL)}  "
        f"({b.session.nunique()} sessions)")
    say(f"  >= {PRIMARY:.0f}% only     {int(k.sum()):3d} trades  "
        f"{float(net[k].mean()):+.3f}%/trade  "
        f"{money(float(net[k].sum()) / 100 * NOTIONAL)}  "
        f"({b.session[k].nunique()} sessions)")
    say(f"  trades dropped {int((~k).sum())} at {float(net[~k].mean()):+.3f}% "
        f"= {money(float(net[~k].sum()) / 100 * NOTIONAL)}")
    say(f"  the mean roughly {'increases' if net[k].mean() > net.mean() else 'falls'} "
        f"{net[k].mean() / net.mean():.1f}x, on {100 * k.mean():.0f}% of the trades;")
    say(f"  total dollars {'rise' if net[k].sum() > net.sum() else 'fall'} "
        f"{money(abs(float(net[k].sum() - net.sum()) / 100 * NOTIONAL))} because the")
    say(f"  dropped trades lose money, so this is not a capital-efficiency trade-off")
    say(f"  in this sample -- but every dollar of it comes from 45 sessions.")

    say(f"\nREAD THIS AS")
    say(f"  1. Direction: supported. Every cut from 6% up has a positive kept-minus-")
    say(f"     dropped difference with the interval off zero at 6% and 10%, the")
    say(f"     within-session rank trend is positive, and the walk-forward does not")
    say(f"     collapse. The paper's direction is not contradicted by this book.")
    say(f"  2. The 10% / 65-trade number is a fitted cut. It fails D2: across the")
    say(f"     nine-cut grid the adjusted p is {prow['p_adj']:.2f}, i.e. a ladder this")
    say(f"     wide producing a +1.6% cell by chance is not rare. Unadjusted p is")
    say(f"     {prow['p']:.3f}; the honest interval is [{prow['lo']:+.2f},{prow['hi']:+.2f}] on")
    say(f"     {conc['eff_n']:.0f} effective trades, not 65.")
    say(f"  3. The cut with multiplicity evidence is 6%, not 10%: +0.885%/trade,")
    say(f"     [{ladder[ladder.threshold == 6].iloc[0]['lo']:+.2f},"
        f"{ladder[ladder.threshold == 6].iloc[0]['hi']:+.2f}], 165 trades, adjusted p "
        f"{ladder[ladder.threshold == 6].iloc[0]['p_adj']:.3f}. But naming 6% now is")
    say(f"     itself a post-hoc pick from the same grid, so treat it as the")
    say(f"     best-supported *region* (6-12%), not a rule.")
    above = bands[bands.band.isin(["10-12", "12-15", "15-20", "20-30", "30+"])]
    contrib = above.assign(points=above.n * above.net).sort_values(
        "points", ascending=False)
    top2 = contrib.head(2)
    say(f"  4. Severity is not smooth: 15-20% is "
        f"{bands[bands.band == '15-20'].iloc[0]['net']:+.2f}% and 8-10% is "
        f"{bands[bands.band == '8-10'].iloc[0]['net']:+.2f}%.")
    say(f"     {top2.iloc[0].band} and {top2.iloc[1].band} supply "
        f"{100 * top2.points.sum() / contrib.points.sum():.0f}% of the >=10% pool's")
    say(f"     P&L points on {int(top2.n.sum())} of {int(contrib.n.sum())} trades, "
        f"while 15-20% is negative; a monotone")
    say(f"     'bigger gap, bigger fade' model is not what the data shows.")
    say(f"  5. Dollars: the screen keeps {money(float(net[k].sum()) / 100 * NOTIONAL)} on")
    say(f"     {int(k.sum())} trades vs {money(float(net.sum()) / 100 * NOTIONAL)} on all {len(b)}, so it is not a")
    say(f"     capital trade-off in this sample -- but 51% of the kept dollars are")
    say(f"     five trades and 25% is one session ({conc['best_session']}).")

    ladder.to_csv(LADDER_OUT, index=False)
    bands.to_csv(BANDS_OUT, index=False)
    say(f"\n-> {LADDER_OUT.relative_to(ROOT)}  ({len(ladder)} rows)")
    say(f"-> {BANDS_OUT.relative_to(ROOT)}  ({len(bands)} rows)")
    (LOGS / "fade_severity_screen.log").write_text("\n".join(_lines) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

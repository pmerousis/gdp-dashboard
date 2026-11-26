#!/usr/bin/env python3
"""Is a 6-12% gap band a better screen than a >=10% gap cut, out of sample?

PRE-REGISTRATION (fixed before any number below was computed)

Rules, all applied to the settled fade book (|gap_pct| >= 3, 326 trades):
    R0  no screen                 every book trade
    R1  >= 10%                    |gap| >= 10            the cut under test
    R2  6-12% band                6 <= |gap| < 12        the band under test
    R3  >= 6%                     |gap| >= 6             the threshold whose
                                                        adjusted p was 0.040, and
                                                        NOT the same rule as R2

Window. The first 30 sessions are warm-up (no rule may use them to decide
anything); everything from the 31st session (2026-06-24) is the test window,
80 sessions / 235 trades. Session-clustered bootstraps (10,000 draws) resample
those 80 sessions, so all trades of a day move together.

Cost. Net of the *measured* cost, not the 18 bps assumption: `net_floor` from
data/fade_spread_book.csv is P&L minus that name's tick-floor spread plus 2 bps
commission (mean 2.86 bps round trip). Per-name, so the rules' average costs
differ slightly and the comparison is not a constant shift.

Primary test (one only).
    H1: on the test window, mean net_floor per trade of R2 > that of R1.
    Statistic: difference of per-trade means, paired session-clustered
    bootstrap, 95% interval. R2 is called the better screen only if the
    interval excludes zero on the positive side AND the difference keeps its
    sign in both halves of the test window. Otherwise R1 stands.

Secondary, descriptive (no multiplicity claim): R3 vs R1 (is the band the same
thing as the threshold that survived?), R1 vs R0, R2 vs R0, and the slice
decomposition 6-10 / 10-12 / >=12. Because R2 = [6,12) and R1 = [10,inf),
R2 - R1 is arithmetically "the 6-10 slice minus the >=12 tail" -- the band does
not merely add trades to the cut, it also throws the tail away.

Walk-forward. Two adaptive policies, each choosing on prior sessions only
(>= 25 kept trades of history): P4 over the threshold grid {3,4,5,6,8,10,12,15,
20}, P5 over {R0,R1,R2,R3}. They are the genuinely out-of-sample numbers here:
the *rule choice* is made before the session it is applied to. The fixed-rule
comparison is not a clean holdout -- both cuts were chosen with the full book in
view -- and is reported as such.

Nothing in the settled pipeline changes. Reads data/fade_book_ext.csv and
data/fade_spread_book.csv; writes data/fade_band_vs_cut_rules.csv,
data/fade_band_vs_cut_diffs.csv and logs/fade_band_vs_cut.log.

Usage:
    python3 fade_band_vs_cut.py
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

import fade_common as fc
from fade_severity_screen import DRAWS, GRID, Clustered, boot_diff, boot_mean

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LOGS = ROOT / "logs"
RULES_OUT = DATA / "fade_band_vs_cut_rules.csv"
DIFFS_OUT = DATA / "fade_band_vs_cut_diffs.csv"

NOTIONAL = 10_000.0
SEED = 20261121
WARMUP = 30
MIN_HISTORY = 25

RULES = {
    "R0 no screen": lambda a: a >= 3,
    "R1 >=10%": lambda a: a >= 10,
    "R2 6-12%": lambda a: (a >= 6) & (a < 12),
    "R3 >=6%": lambda a: a >= 6,
}
SLICES = [("6-10%", 6, 10), ("10-12%", 10, 12), (">=12%", 12, np.inf)]

_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def money(x: float) -> str:
    return f"{'-' if x < 0 else ''}${abs(x):,.0f}"


# --------------------------------------------------------------------------- #
def load() -> pd.DataFrame:
    """The book joined to its measured per-name round-trip cost."""
    b = fc.read_book()
    costs = pd.read_csv(DATA / "fade_spread_book.csv")[
        ["symbol", "session", "net_floor", "tick_floor_bps"]].copy()
    # fc.read_book() stores sessions as date objects; the cost file is text.
    costs["session"] = pd.to_datetime(costs.session).dt.date
    m = b.merge(costs, on=["symbol", "session"], how="left", validate="one_to_one")
    if m.net_floor.isna().any():
        raise SystemExit("measured cost missing for some trades; refusing to "
                         "fall back to an estimate")
    m["cost_bps"] = (m.pnl - m.net_floor) * 100
    m["a"] = m.gap_pct.abs()
    m["net"] = m.net_floor
    return m


def rule_stats(m: pd.DataFrame, rng, start) -> pd.DataFrame:
    """Per-rule per-trade mean, interval and dollars, full sample and test window."""
    rows = []
    for name, f in RULES.items():
        for window, d in (("full", m), ("test", m[m.session >= start])):
            sel = d[f(d.a)]
            p, lo, hi = boot_mean(Clustered(sel.net, sel.session), rng)
            traded, total = int(sel.session.nunique()), float(sel.net.sum())
            rows.append({"window": window, "rule": name, "n": len(sel),
                         "sessions": traded,
                         "window_sessions": int(d.session.nunique()),
                         "gross": float(sel.pnl.mean()),
                         "cost_bps": float(sel.cost_bps.mean()),
                         "net": p, "lo": lo, "hi": hi,
                         "per_trade_usd": p / 100 * NOTIONAL,
                         "total_usd": total / 100 * NOTIONAL,
                         "per_traded_session_usd": total / 100 * NOTIONAL / traded,
                         "per_window_session_usd": total / 100 * NOTIONAL
                                                   / d.session.nunique(),
                         "win": float(100 * (sel.net > 0).mean())})
    return pd.DataFrame(rows)


def report_rules(t: pd.DataFrame) -> None:
    for window, d in t.groupby("window", sort=False):
        say(f"\n{'FULL BOOK' if window == 'full' else 'TEST WINDOW'}  "
            f"(net of measured cost, mean "
            f"{d.cost_bps.mean():.2f} bps round trip; 95% interval over sessions)")
        say(f"  {'rule':13s}{'n':>5s}{'traded':>7s}{'gross%':>9s}{'cost':>6s}"
            f"{'net%':>8s}{'95% interval':>17s}{'$/trade':>9s}"
            f"{'$/traded':>10s}{'$/window':>10s}{'win%':>6s}")
        for r in d.itertuples():
            say(f"  {r.rule:13s}{r.n:5d}{r.sessions:7d}{r.gross:+9.3f}"
                f"{r.cost_bps:6.2f}{r.net:+8.3f}   [{r.lo:+5.2f},{r.hi:+5.2f}]"
                f"{r.per_trade_usd:>9,.0f}{r.per_traded_session_usd:>10,.0f}"
                f"{r.per_window_session_usd:>10,.0f}{r.win:6.0f}")
        say(f"  'traded' = sessions the rule puts on; $/traded divides by those,"
            f" $/window by all {d.window_sessions.iloc[0]} sessions.")


def diffs(m: pd.DataFrame, rng, start) -> pd.DataFrame:
    """Paired, session-clustered difference of per-trade means for rule pairs."""
    pairs = [("R2 6-12%", "R1 >=10%"), ("R3 >=6%", "R1 >=10%"),
             ("R1 >=10%", "R0 no screen"), ("R2 6-12%", "R0 no screen"),
             ("R3 >=6%", "R2 6-12%")]
    rows = []
    for window, d in (("full", m), ("test", m[m.session >= start])):
        idx = np.sort(d.session.unique())
        for a, b in pairs:
            ka, kb = d[RULES[a](d.a)], d[RULES[b](d.a)]
            r = boot_diff(Clustered(ka.net, ka.session, idx),
                          Clustered(kb.net, kb.session, idx), rng)
            rows.append({"window": window, "a": a, "b": b, "diff": r["diff"],
                         "lo": r["lo"], "hi": r["hi"], "p": r["p"],
                         "se": r["se"], "n_a": len(ka), "n_b": len(kb)})
    return pd.DataFrame(rows)


def report_diffs(t: pd.DataFrame) -> None:
    say(f"\nPAIRED DIFFERENCES IN PER-TRADE MEAN  (a minus b, same sessions, "
        f"measured cost)")
    say(f"  {'window':7s}{'a':13s}{'b':13s}{'diff':>8s}{'95% interval':>18s}"
        f"{'p':>7s}")
    for r in t.itertuples():
        say(f"  {r.window:7s}{r.a:13s}{r.b:13s}{r.diff:+8.3f}"
            f"   [{r.lo:+5.2f},{r.hi:+5.2f}]{r.p:7.3f}")


def slices(m: pd.DataFrame, rng, start) -> pd.DataFrame:
    say(f"\nWHY THE BAND AND THE CUT DIFFER  (R2 = [6,12), R1 = [10,inf))")
    say(f"  {'slice':8s}{'window':6s}{'n':>5s}{'sess':>6s}{'net%':>9s}"
        f"{'95% interval':>18s}")
    rows = []
    for window, d in (("full", m), ("test", m[m.session >= start])):
        for lab, lo, hi in SLICES:
            sel = d[(d.a >= lo) & (d.a < hi)]
            p, l2, h2 = boot_mean(Clustered(sel.net, sel.session), rng)
            rows.append({"window": window, "slice": lab, "n": len(sel),
                         "sessions": int(sel.session.nunique()), "net": p,
                         "lo": l2, "hi": h2})
            say(f"  {lab:8s}{window:6s}{len(sel):5d}{sel.session.nunique():6d}"
                f"{p:+9.3f}   [{l2:+5.2f},{h2:+5.2f}]")
    say(f"  so R2 minus R1 is not 'a wider cut': the band buys the 6-10% slice")
    say(f"  and sells the >=12% tail. Whichever of those two is worth more")
    say(f"  decides the comparison.")
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
def walkforward(m: pd.DataFrame, candidates: dict, label: str, rng,
                min_history: int = MIN_HISTORY) -> dict:
    """Pick a rule from prior sessions only, then trade the next session with it.

    `candidates` maps a rule name to a mask-maker on |gap|. History must supply
    `min_history` kept trades for a candidate to be eligible; it defaults to the
    window's MIN_HISTORY so every published number is unchanged.
    """
    days = sorted(m.session.unique())
    picks, sums, cnts, trade_days, per_session = [], [], [], [], []
    for day in days[WARMUP:]:
        hist = m.session < day
        best, best_mean = None, -np.inf
        for name, f in candidates.items():
            hk = hist & f(m.a)
            if hk.sum() < min_history:
                continue
            mean = float(m.net[hk].mean())
            if mean > best_mean:
                best, best_mean = name, mean
        if best is None:
            continue
        today = m.session == day
        trade = today & candidates[best](m.a)
        picks.append(best)
        n = int(trade.sum())
        s = float(m.net[trade].sum())
        per_session.append(s / 100 * NOTIONAL)
        if n:
            sums.append(s)
            cnts.append(n)
            trade_days.append(day)
    c = Clustered.from_agg(sums, cnts, trade_days)
    p, lo, hi = boot_mean(c, rng)
    total = float(c.sum.sum() / 100 * NOTIONAL)
    vc = pd.Series(picks).value_counts()
    say(f"\n{label}")
    say(f"  rule chosen on {len(picks)} sessions: "
        + ", ".join(f"{k} x{v}" for k, v in vc.items()))
    say(f"  traded {int(c.cnt.sum())} trades in {len(trade_days)} sessions;  "
        f"net {p:+.3f}% per trade  [{lo:+.2f},{hi:+.2f}]  {money(total)}")
    say(f"  per traded session {total / len(trade_days):+,.0f};  per session of "
        f"the {len(days) - WARMUP}-session window "
        f"{sum(per_session) / (len(days) - WARMUP):+,.0f}")
    return {"label": label, "net": p, "lo": lo, "hi": hi,
            "n": int(c.cnt.sum()), "sessions": len(trade_days),
            "total": total, "days": [str(d) for d in trade_days],
            "picks": (pd.Series(picks).value_counts()
                      if picks else pd.Series(dtype=int)),
            "per_traded_session": total / len(trade_days),
            "per_window_session": float(sum(per_session) / (len(days) - WARMUP))}


def main() -> int:
    global START
    LOGS.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)

    m = load()
    days = sorted(m.session.unique())
    START = days[WARMUP]
    test = m[m.session >= START]

    say("6-12% BAND vs >=10% CUT -- pre-registered out-of-sample comparison")
    say(f"book {len(m)} trades / {len(days)} sessions / {m.symbol.nunique()} symbols, "
        f"{m.session.min()} .. {m.session.max()}")
    say(f"measured cost: mean {m.cost_bps.mean():.2f} bps round trip "
        f"(tick floor + 2 bps commission), p10 {m.cost_bps.quantile(.1):.2f}, "
        f"p90 {m.cost_bps.quantile(.9):.2f}; 18 bps assumption would add "
        f"{0.18 - m.cost_bps.mean() / 100:.3f} pp to every trade")
    say(f"test window: sessions {WARMUP + 1}-{len(days)} "
        f"({START} onward), {test.session.nunique()} sessions, {len(test)} trades")
    say(f"primary: R2 6-12% minus R1 >=10%, per-trade, clustered by session")

    t = rule_stats(m, rng, START)
    report_rules(t)

    d = diffs(m, rng, START)
    report_diffs(d)

    s = slices(m, rng, START)

    say(f"\nWALK-FORWARD  (choice made on prior sessions only, "
        f">= {MIN_HISTORY} trades of history; same window and cost)")
    pol = []
    pol.append(walkforward(m, {f"ge{t}": (lambda t: lambda a: a >= t)(t) for t in GRID},
                           "P4  walk-forward, threshold grid", rng))
    pol.append(walkforward(m, RULES, "P5  walk-forward, four rules", rng))

    fixed = t[t.window == "test"].set_index("rule")
    say(f"\nTEST-WINDOW SCOREBOARD  (net of measured cost)")
    say(f"  {'policy':30s}{'trades':>7s}{'sess':>6s}{'net%':>8s}"
        f"{'95% interval':>17s}{'$ total':>10s}{'$/traded':>10s}{'$/window':>10s}")
    for r in fixed.itertuples():
        say(f"  {'fixed ' + r.Index:30s}{r.n:7d}{r.sessions:6d}{r.net:+8.3f}"
            f"   [{r.lo:+5.2f},{r.hi:+5.2f}]{r.total_usd:>10,.0f}"
            f"{r.per_traded_session_usd:>10,.0f}"
            f"{r.per_window_session_usd:>10,.0f}")
    for p in pol:
        say(f"  {p['label']:30s}{p['n']:7d}{p['sessions']:6d}{p['net']:+8.3f}"
            f"   [{p['lo']:+5.2f},{p['hi']:+5.2f}]{p['total']:>10,.0f}"
            f"{p['per_traded_session']:>10,.0f}{p['per_window_session']:>10,.0f}")

    h1 = d[(d.window == "test") & (d.a == "R2 6-12%") & (d.b == "R1 >=10%")].iloc[0]
    mid = days[WARMUP + (len(days) - WARMUP) // 2]
    halves = []
    for lab, mask in (("first", (test.session >= START) & (test.session < mid)),
                      ("second", test.session >= mid)):
        h = test[mask]
        a_ = h[RULES["R2 6-12%"](h.a)].net.mean()
        b_ = h[RULES["R1 >=10%"](h.a)].net.mean()
        halves.append((lab, a_, b_, a_ - b_))
    say(f"\nSTABILITY OF THE PRIMARY DIFFERENCE  (R2 minus R1, test window halves)")
    for lab, a_, b_, dd in halves:
        say(f"  {lab:7s} half: R2 {a_:+.3f}%   R1 {b_:+.3f}%   diff {dd:+.3f} pp")

    better = bool(h1.lo > 0 and all(x[3] > 0 for x in halves))
    say(f"\nDECISION")
    say(f"  H1 diff {h1['diff']:+.3f} pp   [{h1['lo']:+.2f},{h1['hi']:+.2f}]   "
        f"p {h1['p']:.3f}")
    say(f"  sign in both halves: "
        f"{'yes' if all(x[3] > 0 for x in halves) else 'no'}")
    say(f"  the 6-12% band is the better screen out of sample: "
        f"{'YES' if better else 'NO'} -- R1 >=10% stands")
    oos = s[s.window == "test"].set_index("slice")
    if not better:
        say(f"  the band is the wrong shape, not just a wider cut: against R1 it")
        say(f"  drops the >=12% tail ({oos.loc['>=12%', 'net']:+.2f}%/trade) and adds the")
        say(f"  6-10% slice ({oos.loc['6-10%', 'net']:+.2f}%/trade).")
        say(f"  note the interval spans zero: the band is not significantly worse")
        say(f"  than R1, and also not significantly better than no screen at all")
        say(f"  ({d[(d.window == 'test') & (d.a == 'R2 6-12%') & (d.b == 'R0 no screen')].iloc[0]['diff']:+.2f} pp)")

    t.to_csv(RULES_OUT, index=False)
    d.to_csv(DIFFS_OUT, index=False)
    say(f"\n-> {RULES_OUT.relative_to(ROOT)}  ({len(t)} rows)")
    say(f"-> {DIFFS_OUT.relative_to(ROOT)}  ({len(d)} rows)")
    (LOGS / "fade_band_vs_cut.log").write_text("\n".join(_lines) + "\n")
    return 0


START = None

if __name__ == "__main__":
    raise SystemExit(main())

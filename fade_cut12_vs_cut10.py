#!/usr/bin/env python3
"""Does a >=12% gap cut beat a >=10% gap cut, out of sample?

PRE-REGISTRATION (written before any P&L was computed for this comparison; the
only thing inspected beforehand was the trade *count* at each cut, to check the
test was estimable at all -- no means, no differences)

Where this question comes from, stated plainly. The severity study named the
>=10% cut and found it failed its own multiplicity-adjusted test; the band study
then found the >=10% pool is not one thing -- on the test window the 10-12%
slice earned +2.05%/trade and the >=12% tail +2.26%/trade. So ">=12%" is the
third cut nominated from this book, and it was nominated *by looking at a slice
of the test window*. That is exactly the kind of pick this file has to be
sceptical about, and the pre-registered rule below is the only protection it
can offer. It is not protection against the 10% and 6% tests already run.

Rules, applied to the settled fade book (|gap_pct| >= 3, 326 trades, 110
sessions), joined to the measured per-name round-trip cost:
    R0  no screen       every book trade
    R1  >= 10%          |gap| >= 10      the incumbent screen
    R4  >= 12%          |gap| >= 12      the cut under test

Window. Identical to the band study: the first 30 sessions are warm-up, the test
window is sessions 31-110 (2026-06-24 onward), 80 sessions / 235 trades. All
bootstraps resample those sessions (10,000 draws), so trades of a day move
together. Seed 20261122, its own stream.

Cost. Net of the *measured* cost, never the 18 bps assumption: `net_floor` from
data/fade_spread_book.csv is P&L minus that name's tick-floor spread plus 2 bps
commission. Per-name, so each rule's average cost differs slightly and the
comparison is not a constant shift.

Primary test (one only).
    H1: on the test window, mean net_floor per trade of R4 > that of R1.
    Statistic: paired session-clustered difference of per-trade means, 95%
    interval. R4 is called the better screen only if DR1, DR2 and DR3 all hold:
      DR1  the difference is positive and its 95% interval excludes zero;
      DR2  the difference has the same sign in both halves of the test window;
      DR3  a walk-forward chooser that may pick *only* R1 or R4, using prior
           sessions only, earns at least the per-trade mean of fixed R1 over the
           same 80-session window. This is the only genuinely out-of-sample
           number here: the rule choice is made before the session it trades.
    Otherwise R1 >= 10% stands.

The arithmetic that makes this a narrow test, declared up front. Because
R4 is a subset of R1 and both are per-trade means,
    mean(R4) - mean(R1) = (n_10_12 / n_ge10) * (mean(ge12) - mean(10-12)).
So H1 is *exactly* the claim "the 10-12% slice is worse than the >=12% tail",
scaled down by the 10-12% slice's share of the kept trades. A real difference
between the two slices can still leave the R4-R1 interval straddling zero; the
report gives the un-diluted slice contrast as well, but the decision is made on
the diluted, rule-level difference, because that is what a desk would trade.

Walk-forward detail, pre-registered. Every walk-forward in this study requires
>= 25 kept trades of history for a candidate to be eligible, and P6 keeps that
bar unchanged. It matters here: >=12% does not accumulate 25 history trades
until session 54, so P6 mechanically holds R1 for sessions 31-53 and can only
consider R4 from session 54. That is a property of the cut (it is sparse), not
of the chooser, and it is reported rather than tuned away. A 10-trade-history
sensitivity (P6b) is reported as such and is NOT part of the decision rule.

Secondary, descriptive: R4 vs R0, R1 vs R0, the slice identity above, halves of
the test window, a five-rule menu walk-forward P7 (adds the 6-12% band and
>=6%), per-rule measured cost (to show cost cannot drive the ranking), and the
dollar/capacity trade-off.

Nothing in the settled pipeline changes and no earlier study is edited. Reads
data/fade_book_ext.csv and data/fade_spread_book.csv; writes
data/fade_cut12_rules.csv, data/fade_cut12_diffs.csv,
data/fade_cut12_walkforward.csv and logs/fade_cut12_vs_cut10.log.

Usage:
    python3 fade_cut12_vs_cut10.py
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

import fade_band_vs_cut as fbc
from fade_severity_screen import GRID, Clustered, boot_diff, boot_mean

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LOGS = ROOT / "logs"
RULES_OUT = DATA / "fade_cut12_rules.csv"
DIFFS_OUT = DATA / "fade_cut12_diffs.csv"
WALK_OUT = DATA / "fade_cut12_walkforward.csv"

NOTIONAL = 10_000.0
SEED = 20261122
WARMUP = 30
MIN_HISTORY = 25

RULES = {
    "R0 no screen": lambda a: a >= 3,
    "R1 >=10%": lambda a: a >= 10,
    "R4 >=12%": lambda a: a >= 12,
}
TWO_ARM = {"R1 >=10%": RULES["R1 >=10%"], "R4 >=12%": RULES["R4 >=12%"]}
MENU = {**RULES, "R2 6-12%": lambda a: (a >= 6) & (a < 12),
        "R3 >=6%": lambda a: a >= 6}

_lines: list[str] = []
START = None


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def money(x: float) -> str:
    return f"{'-' if x < 0 else ''}${abs(x):,.0f}"


# --------------------------------------------------------------------------- #
def stats(m: pd.DataFrame, rng, start) -> pd.DataFrame:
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
            f"(net of measured cost, mean {d.cost_bps.mean():.2f} bps round trip;"
            f" 95% interval over sessions)")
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
    """Paired, session-clustered difference of per-trade means."""
    pairs = [("R4 >=12%", "R1 >=10%"), ("R4 >=12%", "R0 no screen"),
             ("R1 >=10%", "R0 no screen")]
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
        f"{'p':>7s}{'n_a':>5s}{'n_b':>5s}")
    for r in t.itertuples():
        say(f"  {r.window:7s}{r.a:13s}{r.b:13s}{r.diff:+8.3f}"
            f"   [{r.lo:+5.2f},{r.hi:+5.2f}]{r.p:7.3f}{r.n_a:5d}{r.n_b:5d}")


def identity(m: pd.DataFrame, rng, start) -> dict:
    """mean(>=12) - mean(>=10) as the diluted 10-12 vs >=12 slice contrast."""
    d = m[m.session >= start]
    lo_ = d[(d.a >= 10) & (d.a < 12)]
    hi_ = d[d.a >= 12]
    both = d[d.a >= 10]
    p_lo, lo_lo, hi_lo = boot_mean(Clustered(lo_.net, lo_.session), rng)
    p_hi, lo_hi, hi_hi = boot_mean(Clustered(hi_.net, hi_.session), rng)
    w = len(lo_) / len(both)
    raw = p_hi - p_lo
    say(f"\nSLICE IDENTITY  (R4 - R1 = share of 10-12% x (mean >=12% - mean 10-12%))")
    say(f"  {'slice':8s}{'n':>5s}{'sess':>6s}{'net%':>9s}{'95% interval':>18s}")
    say(f"  {'10-12%':8s}{len(lo_):5d}{lo_.session.nunique():6d}{p_lo:+9.3f}"
        f"   [{lo_lo:+5.2f},{hi_lo:+5.2f}]")
    say(f"  {'>=12%':8s}{len(hi_):5d}{hi_.session.nunique():6d}{p_hi:+9.3f}"
        f"   [{lo_hi:+5.2f},{hi_hi:+5.2f}]")
    implied = w * raw
    say(f"  10-12% is {100 * w:.0f}% of the {len(both)} kept trades in the window,"
        f" so the raw slice gap {raw:+.3f} pp")
    say(f"  reaches the rule level as {implied:+.3f} pp, and a 1 pp slice gap is"
        f" only {w:+.2f} pp of R4 - R1.")
    return {"mean_10_12": p_lo, "mean_ge12": p_hi, "raw": raw, "share": w,
            "implied": implied, "n_10_12": len(lo_), "n_ge12": len(hi_)}


def halves(m: pd.DataFrame, rng, start) -> list[tuple]:
    d = m[m.session >= start]
    days = sorted(d.session.unique())
    mid = days[len(days) // 2]
    out = []
    for lab, sel in (("first", d[d.session < mid]),
                     ("second", d[d.session >= mid])):
        a_ = sel[RULES["R4 >=12%"](sel.a)].net
        b_ = sel[RULES["R1 >=10%"](sel.a)].net
        diff = float(a_.mean() - b_.mean())
        out.append((lab, len(sel), len(a_), len(b_),
                    float(a_.mean()), float(b_.mean()), diff))
    return out


# --------------------------------------------------------------------------- #
def eligibility(m: pd.DataFrame, f, min_history: int) -> tuple[object, int]:
    days = sorted(m.session.unique())
    ok = [d for d in days[WARMUP:]
          if int(((m.session < d) & f(m.a)).sum()) >= min_history]
    return (ok[0] if ok else None), len(ok)


def emit_walkforward(m, candidates, label, rng, min_history=MIN_HISTORY) -> dict:
    """Run the shared walk-forward and copy its printed lines into this log.

    The shared function prints as it goes, so only its log buffer is extended
    here -- printing again would show every walk-forward twice on the console.
    """
    before = len(fbc._lines)
    p = fbc.walkforward(m, candidates, label, rng, min_history=min_history)
    _lines.extend(fbc._lines[before:])
    return p


def main() -> int:
    global START
    LOGS.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)

    m = fbc.load()
    days = sorted(m.session.unique())
    START = days[WARMUP]
    test = m[m.session >= START]

    say(">=12% CUT vs >=10% CUT -- pre-registered out-of-sample comparison")
    say(f"book {len(m)} trades / {len(days)} sessions / {m.symbol.nunique()} symbols,"
        f" {m.session.min()} .. {m.session.max()}")
    say(f"measured cost: mean {m.cost_bps.mean():.2f} bps round trip "
        f"(tick floor + 2 bps commission), p10 {m.cost_bps.quantile(.1):.2f}, "
        f"p90 {m.cost_bps.quantile(.9):.2f}; the 18 bps assumption would add "
        f"{0.18 - m.cost_bps.mean() / 100:.3f} pp to every trade")
    say(f"test window: sessions {WARMUP + 1}-{len(days)} ({START} onward), "
        f"{test.session.nunique()} sessions, {len(test)} trades")
    say(f"candidates: R1 |gap| >= 10 ({int((test.a >= 10).sum())} test trades), "
        f"R4 |gap| >= 12 ({int((test.a >= 12).sum())} test trades)")
    say(f"primary: R4 minus R1, per-trade, clustered by session; decision DR1-DR3")

    t = stats(m, rng, START)
    report_rules(t)

    d = diffs(m, rng, START)
    report_diffs(d)

    ident = identity(m, rng, START)

    say(f"\nSTABILITY OF THE PRIMARY DIFFERENCE  (R4 minus R1, test-window halves)")
    say(f"  {'half':8s}{'book':>5s}{'n_R4':>5s}{'n_R1':>5s}{'R4%':>8s}"
        f"{'R1%':>8s}{'diff':>8s}")
    hl = halves(m, rng, START)
    for lab, n_book, n_a, n_b, a_, b_, dd in hl:
        say(f"  {lab:8s}{n_book:5d}{n_a:5d}{n_b:5d}{a_:+8.3f}{b_:+8.3f}{dd:+8.3f}")
    say(f"  each half is ~{len(test) // 2} trades, so a sign test on halves is"
        f" weak here; it is")
    say(f"  reported because it was pre-registered, not because it settles"
        f" anything.")

    say(f"\nWALK-FORWARD  (choice made on prior sessions only, "
        f">= {MIN_HISTORY} kept trades of history; same window and cost)")
    for name in ("R1 >=10%", "R4 >=12%"):
        first, n_ok = eligibility(m, RULES[name], MIN_HISTORY)
        say(f"  {name:9s} eligible as a history-only choice on {n_ok:3d} of "
            f"{len(days) - WARMUP} sessions, from {first}")
    first10, n_ok10 = eligibility(m, RULES["R4 >=12%"], 10)
    say(f"  R4 >=12% with a 10-trade history bar: eligible on {n_ok10:3d} "
        f"sessions, from {first10}")

    pol = [emit_walkforward(m, TWO_ARM, "P6  wf {R1,R4}", rng),
           emit_walkforward(m, TWO_ARM, "P6b wf {R1,R4} 10-history", rng,
                            min_history=10),
           emit_walkforward(m, MENU, "P7  wf five-rule menu", rng)]
    grid = emit_walkforward(
        m, {f"ge{x}": (lambda tt: lambda a: a >= tt)(x) for x in GRID},
        "P8  wf threshold grid (12% included)", rng)

    fixed = t[t.window == "test"].set_index("rule")
    say(f"\nTEST-WINDOW SCOREBOARD  (net of measured cost)")
    say(f"  {'policy':30s}{'trades':>7s}{'sess':>6s}{'net%':>8s}"
        f"{'95% interval':>17s}{'$ total':>10s}{'$/traded':>10s}{'$/window':>10s}")
    for r in fixed.itertuples():
        say(f"  {'fixed ' + r.Index:30s}{r.n:7d}{r.sessions:6d}{r.net:+8.3f}"
            f"   [{r.lo:+5.2f},{r.hi:+5.2f}]{r.total_usd:>10,.0f}"
            f"{r.per_traded_session_usd:>10,.0f}"
            f"{r.per_window_session_usd:>10,.0f}")
    for p in pol + [grid]:
        say(f"  {p['label']:30s}{p['n']:7d}{p['sessions']:6d}{p['net']:+8.3f}"
            f"   [{p['lo']:+5.2f},{p['hi']:+5.2f}]{p['total']:>10,.0f}"
            f"{p['per_traded_session']:>10,.0f}"
            f"{p['per_window_session']:>10,.0f}")

    h1 = d[(d.window == "test") & (d.a == "R4 >=12%")
           & (d.b == "R1 >=10%")].iloc[0]
    # The slice identity is arithmetic, so it must reproduce the rule-level
    # difference exactly. If it does not, something is being compared wrongly.
    if abs(ident["implied"] - float(h1["diff"])) > 1e-9:
        raise SystemExit("slice identity does not reproduce R4 - R1; "
                         "refusing to report")
    p6, p6b = pol[0], pol[1]
    r1_net = float(fixed.loc["R1 >=10%", "net"])
    dr1 = bool(h1["diff"] > 0 and h1.lo > 0)
    dr2 = bool(h1["diff"] > 0 and all(x[6] > 0 for x in hl))
    dr3 = bool(p6["net"] > r1_net)

    say(f"\nDECISION RULE ON THE >= 12% CUT")
    say(f"  DR1 diff > 0 and interval excludes zero:   {h1['diff']:+.3f} pp "
        f"[{h1.lo:+.2f},{h1.hi:+.2f}]  p {h1['p']:.3f}   "
        f"{'PASS' if dr1 else 'FAIL'}")
    say(f"  DR2 same sign in both test halves:         "
        f"{hl[0][6]:+.3f} / {hl[1][6]:+.3f} pp          "
        f"{'PASS' if dr2 else 'FAIL'}")
    say(f"  DR3 walk-forward {{R1,R4}} >= fixed R1:   {p6['net']:+.3f}% vs "
        f"{r1_net:+.3f}%/trade   {'PASS' if dr3 else 'FAIL'}")
    better = dr1 and dr2 and dr3
    say(f"  the >=12% cut is the better screen out of sample: "
        f"{'YES' if better else 'NO'}"
        + ("" if better else " -- R1 >=10% stands"))

    say(f"\nWHAT THE CUT DOES TO THE BOOK")
    for name in ("R0 no screen", "R1 >=10%", "R4 >=12%"):
        r = fixed.loc[name]
        say(f"  {name:13s}{int(r.n):3d} trades  {r.net:+.3f}%/trade  "
            f"{money(r.total_usd)}  ({int(r.sessions)} sessions, "
            f"{r.cost_bps:.2f} bps cost)")
    say(f"  R4 puts on {int(fixed.loc['R4 >=12%', 'n'])} of R1's "
        f"{int(fixed.loc['R1 >=10%', 'n'])} trades and trades "
        f"{int(fixed.loc['R4 >=12%', 'sessions'])} of R1's "
        f"{int(fixed.loc['R1 >=10%', 'sessions'])} sessions, so it is a much")
    say(f"  smaller book: {money(fixed.loc['R4 >=12%', 'total_usd'])} best-case"
        f" dollars vs {money(fixed.loc['R1 >=10%', 'total_usd'])} for R1 at"
        f" $10,000/trade.")
    say(f"  per-rule measured cost {fixed.loc['R1 >=10%', 'cost_bps']:.2f} vs "
        f"{fixed.loc['R4 >=12%', 'cost_bps']:.2f} bps: cost cannot be driving"
        f" the ranking.")
    if not dr1:
        say(f"  the slice gap it rests on is {ident['raw']:+.2f} pp "
            f"(>=12% {ident['mean_ge12']:+.2f} vs 10-12% "
            f"{ident['mean_10_12']:+.2f}), diluted to {h1['diff']:+.2f} pp at the")
        say(f"  rule level, with only {ident['n_ge12']} and {ident['n_10_12']} "
            f"trades in the two slices. On this book the two cuts are not")
        say(f"  separable, and the interval covers zero in both directions -- "
            f"which is not evidence that >=12% is worse, only that the")
        say(f"  data cannot tell them apart.")
    say(f"  note on P8: the threshold grid already contains 12%, so its chooser"
        f" is the second")
    say(f"  out-of-sample read on this cut: it picked 12% on "
        f"{int(grid['picks'].get('ge12', 0))} of {int(grid['picks'].sum())} "
        f"chooser sessions.")
    say(f"  P6b (10-trade history bar, not part of the decision rule): "
        f"{p6b['net']:+.3f}%/trade on {p6b['n']} trades, "
        f"picked 12% on {int(p6b['picks'].get('R4 >=12%', 0))} of "
        f"{int(p6b['picks'].sum())} sessions.")
    say(f"  limitation: this is the third cut (10%, 6%, 12%) tested on one"
        f" 110-session book and")
    say(f"  12% was nominated from a slice of the test window. DR1-DR3 guard"
        f" against a lucky")
    say(f"  interval and against a chooser that cannot find the cut, not"
        f" against having mined")
    say(f"  the same sample three times.")

    t.to_csv(RULES_OUT, index=False)
    d.to_csv(DIFFS_OUT, index=False)
    pd.DataFrame([{k: v for k, v in p.items() if k not in ("days", "picks")}
                  for p in pol + [grid]]).to_csv(WALK_OUT, index=False)
    say(f"\n-> {RULES_OUT.relative_to(ROOT)}  ({len(t)} rows)")
    say(f"-> {DIFFS_OUT.relative_to(ROOT)}  ({len(d)} rows)")
    say(f"-> {WALK_OUT.relative_to(ROOT)}  ({len(pol) + 1} rows)")
    (LOGS / "fade_cut12_vs_cut10.log").write_text("\n".join(_lines) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

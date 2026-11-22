#!/usr/bin/env python3
"""T2 -- executable entry: what does waiting five minutes actually cost?

The fade is priced, in every study in this repo, at the 09:35:00 print -- the
close of the start-stamped 09:30 bar (audit chain, REVISION.md section 1 item 6:
exact 312/312 on the original book). STRATEGY.md tells the desk to send a market
order at 09:35:05-09:35:30, which is not the same thing as being filled at that
print. The 0.22%/5-minute delay cost in the repo is a model, never a fill. This
is T2 of REVISION.md section 4, and it measures the fill instead.

PRE-REGISTRATION (quoted from REVISION.md section 4, T2; fixed before the first
run -- do not edit after a result)

  Data        the 326 trades, from data/pm_5m (the 09:30 bar is there). Compare
              the recorded `price` (09:35 bar close) against (a) the 09:35-09:40
              VWAP and (b) the 09:40 bar's open.
  Statistic   per-trade drag in percentage points, (price - fill)/price x 100,
              session-clustered 95% interval on the mean; then the book re-run
              at each fill.
  Decision rule
    PASS         mean drag <= 5 bps: keep market orders at 09:35:05-09:35:30
    CONDITIONAL  drag in (5, 15] bps: entries must be limit orders at or better
                 than the 09:35 close; the live runbook changes and the
                 limit-fill rate becomes the new measurement
    FAIL         drag >= 15 bps: no market entry; the strategy is not
                 implementable at the size and time it is specified for
  Secondary   the same drag for the 50 >=10% test-window trades separately. If
              that subset's drag is more than 2x the book's, the screen's
              advantage is partly an artefact of entering the widest-spread
              names.

WHAT THIS FILE DELIBERATELY DOES NOT DECIDE

The pre-registration fixes one statistic and one rule. It does not say how to
combine the two fills into a single headline, and its expression is unsigned.
Both gaps are left open rather than closed by invention: every verdict is
reported per fill and per reading, and no aggregate "T2 verdict" is claimed.

1. Sign -- reported both ways. The pre-registered expression (price - fill)/price
   is side-blind: a worse (lower) fill for a short comes out negative, exactly
   like a better (lower) fill for a long. On a 161-long / 165-short book its
   mean is not the mean cost it is named. The sign-corrected form is

       drag = sign * (fill - price) / price * 100

   which is positive when the alternative fill is worse. That is a
   reinterpretation, not the pre-registered statistic, so it is labelled as one
   everywhere it appears and the literal expression keeps its own verdict.

2. VWAP inside one 5-minute bar. data/pm_5m has one bar for 09:35-09:40, with a
   single volume figure, so a print-level VWAP cannot be recovered. The bar's
   volume-weighted typical price, (h + l + c) / 3, is used and labelled as an
   estimator of the 09:35-09:40 VWAP, not as a measured VWAP. Every trade is
   required to have a full, non-zero-volume 09:35 bar; there are no fallbacks.

3. Which fill decides -- both, separately. The rule names two alternatives and
   does not rank them. This file applies it to each and prints a verdict for
   each; it does not elect a "binding" fill or deduce an overall pass/fail.
   Boundary convention: 15.0 bps is CONDITIONAL, following (5, 15].

AND THE LIMIT THAT MATTERS FOR READING ANY VERDICT

Both alternatives are five-minute-delayed fills. (a) is the VWAP of the bar
that starts at 09:35; (b) is the open at 09:40. Neither measures slippage inside
the 09:35:05-09:35:30 window the runbook specifies -- that needs quotes, which
is T1. A FAIL on these fills is a statement about arriving five minutes late.
It says nothing about how a market order sent inside the specified window
fills, and it cannot confirm the pre-registration's PASS language ("keep market
orders at 09:35:05-09:35:30 as written"), which no data in this repo tests.

Cost. Net of the *measured* cost, per trade: `pnl - net_floor` from
data/fade_spread_book.csv (mean 2.86 bps round trip, p10 2.15, p90 4.04), so the
book re-run at each fill is net of the same measured cost the settled numbers
use, not of the 18 bps assumption. That cost is a tick-floor lower bound and is
not re-derived here.

Inference. Session-clustered bootstrap, 10,000 draws, seed 20261125, 95%. T1's
pre-registration fixes seed 20261123 and the P1/P2 study 20261124, so this is
the next seed in the sequence. Differences between fills are paired by trade
inside each session, because the same trade is re-priced, not two samples.

Window. The test window is defined as in fade_band_vs_cut.py: the first 30
sessions are warm-up and everything from the 31st session (2026-06-24) is the
test window, 80 sessions / 235 trades. The secondary subset is |gap| >= 10%
inside that window, the cell REVISION.md section 2 discards as "the cut".

Nothing in the settled pipeline changes: this reads data/fade_book_ext.csv,
data/fade_spread_book.csv and data/pm_5m/, and writes
data/fade_entry_fills.csv, data/fade_entry_fills_summary.csv and
logs/fade_entry_fills.log. fade_book_ext.csv and every reported number are
untouched.

Usage:
    python3 fade_entry_fills.py
"""
from __future__ import annotations

import json
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

import fade_common as fc

ROOT = Path(__file__).resolve().parent
PM = ROOT / "data" / "pm_5m"
COSTS = ROOT / "data" / "fade_spread_book.csv"
OUT_TRADES = ROOT / "data" / "fade_entry_fills.csv"
OUT_SUMMARY = ROOT / "data" / "fade_entry_fills_summary.csv"
LOG = ROOT / "logs" / "fade_entry_fills.log"

T_ENTRY = dtime(9, 30)     # start of the 09:30-09:35 bar; its close is `price`
T_VWAP = dtime(9, 35)      # the 09:35-09:40 bar, one volume print
T_NEXT = dtime(9, 40)      # the next bar's open
WARMUP = 30                # sessions 1-30 are warm-up (fade_band_vs_cut.py)
SUBSET_GAP = 10.0          # secondary: |gap| >= 10% in the test window
SEED = 20261125
DRAWS = 10_000
PASS_BPS = 0.05            # pp, i.e. 5 bps
FAIL_BPS = 0.15            # pp, i.e. 15 bps
RATIO = 2.0                # secondary: subset drag > 2x the book's

_lines: list[str] = []


def say(s: str = "") -> None:
    _lines.append(s)
    print(s)


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def load_pm(symbol: str) -> pd.DataFrame:
    """5-minute RTH bars from the cache fade_book_ext was built from."""
    d = json.loads((PM / f"{symbol.replace('^', '_')}.json").read_text())
    rows = d["bars"] if isinstance(d, dict) and "bars" in d else d
    df = pd.DataFrame(rows)
    unit = "s" if float(df["t"].max()) < 1e11 else "ms"
    df["t"] = pd.to_datetime(df["t"], unit=unit, utc=True).dt.tz_convert(fc.NY)
    return df.sort_values("t").reset_index(drop=True)


def fills(day: pd.DataFrame, price: float, sign: float) -> dict | None:
    """The three entry prices and the exit for one trade, or None if unusable."""
    e = day[day.t.dt.time == T_ENTRY]
    w = day[day.t.dt.time == T_VWAP]
    n = day[day.t.dt.time == T_NEXT]
    if len(e) != 1 or len(w) != 1 or len(n) != 1 or day.empty:
        return None
    rec = float(e.c.iloc[0])
    vol = float(w.v.iloc[0])
    if not np.isfinite(vol) or vol <= 0:
        return None
    typ = float((w.h.iloc[0] + w.l.iloc[0] + w.c.iloc[0]) / 3.0)
    out = {"recorded": rec, "vwap": typ, "next_open": float(n.o.iloc[0]),
           "exit_px": float(day.c.iloc[-1])}
    if not np.isfinite([out["vwap"], out["next_open"], out["exit_px"]]).all():
        return None
    return out


def drag(fill: float, price: float, sign: float) -> float:
    """Signed drag in pp: positive when `fill` is worse than the 09:35 print."""
    return sign * (fill - price) / price * 100.0


def level_shift(fill: float, price: float) -> float:
    """The pre-registered expression applied literally, without the position sign."""
    return (price - fill) / price * 100.0


# --------------------------------------------------------------------------- #
# Inference
# --------------------------------------------------------------------------- #
def ci(vals: pd.Series, sess: pd.Series, rng: np.random.Generator):
    return fc.clustered(vals, sess, rng, draws=DRAWS)


def fmt(m: float, lo: float, hi: float) -> str:
    return f"{m:>+8.3f} [{lo:>+6.2f},{hi:>+6.2f}]"


def verdict(mean: float) -> str:
    if mean <= PASS_BPS:
        return "PASS"
    if mean <= FAIL_BPS:
        return "CONDITIONAL"
    return "FAIL"


# --------------------------------------------------------------------------- #
def main() -> int:
    book = fc.read_book()
    cost = pd.read_csv(COSTS)
    cost["session"] = pd.to_datetime(cost.session).dt.date
    b = book.merge(
        cost[["symbol", "session", "side", "net_floor"]],
        on=["symbol", "session", "side"], how="left", validate="one_to_one")
    if b.net_floor.isna().any():
        raise SystemExit(f"{int(b.net_floor.isna().sum())} trades missing a measured cost")
    b["cost_pp"] = b.pnl - b.net_floor

    sessions = sorted(b.session.unique())
    warm = set(sessions[:WARMUP])
    b["test_window"] = ~b.session.isin(warm)

    say("T2  EXECUTABLE ENTRY -- 09:35 print vs the 09:35-09:40 VWAP vs the 09:40 open")
    say(f"book {len(b)} trades, {b.session.nunique()} sessions, {b.symbol.nunique()} symbols, "
        f"{b.session.min()} .. {b.session.max()}")
    say(f"drag = sign*(fill-price)/price*100 pp, positive = worse fill; "
        f"bootstrap {DRAWS} draws, seed {SEED}, clustered by session")
    say(f"cost = per-trade measured floor (pnl - net_floor), mean "
        f"{b.cost_pp.mean()*100:.2f} bps round trip")
    say("both alternative fills are five minutes after the recorded entry; neither "
        "measures slippage inside 09:35:05-09:35:30")
    say()

    cache: dict = {}
    rows = []
    skipped = []
    for r in b.itertuples():
        df = cache.get(r.symbol)
        if df is None:
            df = cache[r.symbol] = load_pm(r.symbol)
        day = df[df.t.dt.date == r.session]
        sign = 1.0 if r.side == "LONG" else -1.0
        F = fills(day, float(r.price), sign)
        if F is None:
            skipped.append((r.symbol, r.session))
            continue
        if abs(F["recorded"] - float(r.price)) > 1e-6:
            raise SystemExit(f"09:30 bar close is not the recorded entry on "
                             f"{r.symbol} {r.session}: {F['recorded']} vs {r.price}")
        pnl_rec = sign * (F["exit_px"] / F["recorded"] - 1) * 100
        if abs(pnl_rec - float(r.pnl)) > 1e-6:
            raise SystemExit(f"exit identity broken on {r.symbol} {r.session}: "
                             f"{pnl_rec:.9f} vs book {r.pnl:.9f}")
        out = {"symbol": r.symbol, "session": r.session, "side": r.side,
               "gap_pct": r.gap_pct, "price": float(r.price),
               "price_0930_close": F["recorded"], "exit_px": F["exit_px"],
               "vwap": F["vwap"], "next_open": F["next_open"],
               "cost_pp": r.cost_pp, "test_window": bool(r.test_window)}
        for name, fill in (("vwap", F["vwap"]), ("open", F["next_open"])):
            out[f"drag_{name}"] = drag(fill, float(r.price), sign)
            out[f"level_{name}"] = level_shift(fill, float(r.price))
            pnl = sign * (F["exit_px"] / fill - 1) * 100
            out[f"pnl_{name}"] = pnl
            out[f"net_{name}"] = pnl - r.cost_pp
        out["pnl_rec"] = pnl_rec
        out["net_rec"] = pnl_rec - r.cost_pp
        rows.append(out)

    d = pd.DataFrame(rows)
    d["session"] = pd.to_datetime(d.session).dt.date
    if skipped:
        say(f"skipped {len(skipped)} trades without a full 09:30/09:35/09:40 bar set: "
            f"{skipped[:5]}")
    say(f"S1  INTEGRITY  {len(d)}/{len(b)} trades priced on all three entries")
    say(f"    09:30-bar close == recorded `price` on {len(d)}/{len(d)} (1e-6); "
        f"book `pnl` re-derived from the closing print on {len(d)}/{len(d)}")
    say(f"    vwap = (h+l+c)/3 of the single 09:35-09:40 bar: an estimator, "
        f"not a print-level VWAP")
    worst = max(abs(d.drag_vwap - d.drag_open)) if len(d) else float("nan")
    say(f"    |vwap drag - open drag| max {worst:.3f} pp; "
        f"vwap better than open on {(d.vwap < d.next_open).mean()*100:.1f}% of trades")
    say()

    rng = np.random.default_rng(SEED)

    say("S2  ENTRY DRAG  (pp vs the 09:35 print; positive = the alternative fill is worse)")
    say(f"    {'fill':<16}{'n':>5}{'sess':>6}{'drag':>9}  {'95% interval':>18}"
        f"{'median':>9}{'worse %':>9}{'literal':>10}")
    for label, col, lvl in (("09:35-09:40 vwap", "drag_vwap", "level_vwap"),
                            ("09:40 open", "drag_open", "level_open")):
        m, lo, hi = ci(d[col], d.session, rng)
        lit = d[lvl].mean()
        say(f"    {label:<16}{len(d):>5}{d.session.nunique():>6}{m:>+9.3f}"
            f"   [{lo:+.2f},{hi:+.2f}]  {d[col].median():>+8.3f}"
            f"{(d[col] > 0).mean()*100:>8.1f}%{lit:>+10.3f}")
    say("    'worse %' = fills above the recorded entry; 'literal' = the "
        "pre-registered (price-fill)/price expression, unsigned, shown for audit")
    say(f"    {'':<16}{'':>5}{'':>6}{'':>9}   by side, signed drag")
    for side in ("LONG", "SHORT"):
        g = d[d.side == side]
        for label, col in (("vwap", "drag_vwap"), ("open", "drag_open")):
            m, lo, hi = ci(g[col], g.session, rng)
            say(f"    {side + ' ' + label:<16}{len(g):>5}{g.session.nunique():>6}"
                f"{m:>+9.3f}   [{lo:+.2f},{hi:+.2f}]")
    say()

    say("S3  THE BOOK RE-RUN AT EACH FILL  (net of measured cost, % per trade)")
    say(f"    {'entry':<18}{'n':>5}{'sess':>6}{'gross':>9}{'net':>9}"
        f"  {'net 95% interval':>20}{'vs recorded':>14}")
    base = d.net_rec
    for label, pnl, net in (("09:35 print", "pnl_rec", "net_rec"),
                            ("09:35-09:40 vwap", "pnl_vwap", "net_vwap"),
                            ("09:40 open", "pnl_open", "net_open")):
        m, lo, hi = ci(d[net], d.session, rng)
        diff = d[net] - base
        dm, dlo, dhi = ci(diff, d.session, rng)
        say(f"    {label:<18}{len(d):>5}{d.session.nunique():>6}"
            f"{d[pnl].mean():>+9.3f}{m:>+9.3f}   [{lo:+.2f},{hi:+.2f}]"
            f"{dm:>+9.3f} [{dlo:+.2f},{dhi:+.2f}]")
    say("    'vs recorded' is the paired per-trade difference in net %, same trades, "
        "same sessions.")
    say()

    # ---------------- decision ------------------------------------------- #
    say("T2  DECISION -- one pre-registered rule, two readings of its statistic")
    say(f"    thresholds unchanged: PASS <= {PASS_BPS*100:.0f} bps, "
        f"CONDITIONAL ({PASS_BPS*100:.0f}, {FAIL_BPS*100:.0f}], "
        f"FAIL >= {FAIL_BPS*100:.0f} bps")
    say(f"    {'fill':<18}{'statistic':<10}{'mean bps':>10}{'95% interval':>18}"
        f"{'verdict':>13}")
    res = {}
    for label, signed_col, lit_col in (("09:35-09:40 vwap", "drag_vwap", "level_vwap"),
                                       ("09:40 open", "drag_open", "level_open")):
        lit = ci(d[lit_col], d.session, rng)
        sgn = ci(d[signed_col], d.session, rng)
        res[signed_col] = {"label": label, "literal": lit, "signed": sgn,
                           "v_lit": verdict(lit[0]), "v_sgn": verdict(sgn[0])}
        for nm, v in (("literal", lit), ("signed", sgn)):
            say(f"    {label:<18}{nm:<10}{v[0]*100:>+10.2f}"
                f"   [{v[1]*100:+.2f},{v[2]*100:+.2f}]{verdict(v[0]):>13}")
    say("    literal = the pre-registered (price - fill)/price x 100, applied as written;")
    say("    signed  = sign * (fill - price)/price x 100, the labelled reinterpretation")
    vw = res["drag_vwap"]
    op = res["drag_open"]
    say()
    say("    What the two readings say. As written, the rule returns "
        f"{vw['v_lit']} on the vwap ({vw['literal'][0]*100:+.2f} bps) and "
        f"{op['v_lit']} on the open ({op['literal'][0]*100:+.2f} bps).")
    say(f"    Sign-corrected, it returns {vw['v_sgn']} on the vwap "
        f"({vw['signed'][0]*100:+.2f} bps) and {op['v_sgn']} on the open "
        f"({op['signed'][0]*100:+.2f} bps).")
    say("    The readings disagree, so neither is presented as \"the\" result: the")
    say("    literal column is what was pre-registered, and the signed column is the")
    say("    cost a desk pays.")
    say("    No rule for combining the two fills was pre-registered, so none is applied;")
    say("    the per-fill verdicts above are the whole of T2's decision output.")
    say()
    say("    These are five-minute-delayed fills, not the trade's execution window.")
    say("    (a) is the VWAP of 09:35-09:40 and (b) is the 09:40 open; neither is a")
    say("    fill inside 09:35:05-09:35:30. Any FAIL above therefore means arriving")
    say("    five minutes late is too expensive. It does not measure slippage inside")
    say("    the window the runbook specifies, and it cannot confirm the rule's PASS")
    say("    clause about keeping market orders at 09:35:05-09:35:30 as written.")
    say()

    # ---------------- secondary ------------------------------------------ #
    sub = d[(d.test_window) & (d.gap_pct.abs() >= SUBSET_GAP)]
    say(f"S4  SECONDARY, PRE-REGISTERED  |gap| >= {SUBSET_GAP:.0f}% in the test window")
    say(f"    test window {d.test_window.sum()} trades / {d[d.test_window].session.nunique()} "
        f"sessions; subset {len(sub)} trades / {sub.session.nunique()} sessions")
    say(f"    {'group':<18}{'n':>5}{'vwap drag':>26}{'open drag':>26}")
    bookdrag = {}
    for label, g in (("full book", d), (f">= {SUBSET_GAP:.0f}% test", sub)):
        v1 = ci(g.drag_vwap, g.session, rng)
        v2 = ci(g.drag_open, g.session, rng)
        bookdrag[label] = (v1, v2)
        say(f"    {label:<18}{len(g):>5}{fmt(*v1):>26}{fmt(*v2):>26}")
    for col, i, nm in (("drag_vwap", 0, "vwap"), ("drag_open", 1, "open")):
        a = bookdrag[f">= {SUBSET_GAP:.0f}% test"][i][0]
        bb = bookdrag["full book"][i][0]
        ratio = a / bb if bb else float("nan")
        flag = "YES" if (bb > 0 and a > RATIO * bb) else "NO"
        say(f"    {nm}: subset / book = {ratio:.2f}x  "
            f"(threshold > {RATIO:.1f}x) -> artefact? {flag}")
    say("    A 'YES' would mean the >=10% cell's edge is partly the price of entering")
    say("    the widest-spread names; it is reported, not acted on.")
    say()

    out = d.drop(columns=["test_window"])
    out.to_csv(OUT_TRADES, index=False)
    summ = []
    for label, g in (("full book", d), ("test window", d[d.test_window]),
                     (f">= {SUBSET_GAP:.0f}% test", sub)):
        row = {"group": label, "n": len(g), "sessions": g.session.nunique(),
               "gross_rec": g.pnl_rec.mean(), "net_rec": g.net_rec.mean(),
               "gross_vwap": g.pnl_vwap.mean(), "net_vwap": g.net_vwap.mean(),
               "gross_open": g.pnl_open.mean(), "net_open": g.net_open.mean(),
               "drag_vwap": g.drag_vwap.mean(), "drag_open": g.drag_open.mean(),
               "level_vwap": g.level_vwap.mean(), "level_open": g.level_open.mean()}
        summ.append(row)
    pd.DataFrame(summ).to_csv(OUT_SUMMARY, index=False)
    say(f"-> {OUT_TRADES.relative_to(ROOT)}  ({len(out)} rows)")
    say(f"-> {OUT_SUMMARY.relative_to(ROOT)}  ({len(summ)} rows)")

    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text("\n".join(_lines) + "\n")
    say(f"-> {LOG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

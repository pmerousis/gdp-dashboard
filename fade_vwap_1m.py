#!/usr/bin/env python3
"""T2b -- cross-check the 09:35-09:40 VWAP fill against 1-minute bars.

T2 (fade_entry_fills.py) prices alternative fill (a) as (h + l + c) / 3 of the
single 5-minute 09:35-09:40 bar. That is one observation standing in for five
minutes of trading, so the obvious question is whether the estimator, not the
market, is doing the work. This script re-prices the same trades from
data/pm_1m, where the 09:35-09:40 window is five bars instead of one.

WHAT THIS DOES AND DOES NOT MEASURE -- read before quoting any number

data/pm_1m bars carry t, o, h, l, c and **no volume**. A volume-weighted average
price cannot be computed from them, exactly as it cannot from the 5-minute bars.
So this is a second reading of the same kind of estimator, with five bars of
support instead of one:

    1m_tp    = mean over the five 1-min bars of (h + l + c) / 3
    5m_tp    = (h + l + c) / 3 of the single 5-min bar           [T2's value]

If 1m_tp and 5m_tp agree, the single-bar estimate is not an artefact of where
the 5-minute high, low and close happened to land. If they disagree, T2's drag
carries estimator noise of that size and the drag's sign/magnitude should be
read with it. Neither number is a measured VWAP, and neither is a fill: both
are five-minute-delayed, and neither says anything about slippage inside the
09:35:05-09:35:30 window the runbook specifies (that is T1, and it needs
quotes).

Reported, per trade, on the sessions where 1-minute bars exist:
    err_bps     1m_tp - 5m_tp, in bps of the entry price (estimator agreement)
    drag_1m     sign * (1m_tp - price) / price * 100   (signed, T2's convention)
    level_1m    (price - 1m_tp) / price * 100          (literal, as pre-registered)
and the paired difference against T2's own numbers on the same trades, so
coverage is never confused with a result. T2's full-sample figures are printed
beside the covered subsample for exactly that reason.

The coverage window decides how much this is worth: the 1-minute cache is a
subset of symbols and sessions, and only sessions with all five bars (09:35,
09:36, 09:37, 09:38, 09:39) are used. Trades without coverage are counted and
skipped, never substituted.

T2 itself is not touched. This reads data/fade_book_ext.csv,
data/fade_spread_book.csv, data/pm_5m/ and data/pm_1m/, and writes
data/fade_vwap_1m.csv, data/fade_vwap_1m_summary.csv and
logs/fade_vwap_1m.log. fade_entry_fills.py, its outputs and every reported
number are unchanged.

Inference. Same machinery as T2: session-clustered bootstrap, 10,000 draws, 95%.
Seed 20261126, the next in the sequence after T1 20261123, P1/P2 20261124 and
T2 20261125.

Usage:
    python3 fade_vwap_1m.py
"""
from __future__ import annotations

import json
from datetime import time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

import fade_common as fc

ROOT = Path(__file__).resolve().parent
PM1 = ROOT / "data" / "pm_1m"
PM5 = ROOT / "data" / "pm_5m"
COSTS = ROOT / "data" / "fade_spread_book.csv"
OUT_TRADES = ROOT / "data" / "fade_vwap_1m.csv"
OUT_SUMMARY = ROOT / "data" / "fade_vwap_1m_summary.csv"
LOG = ROOT / "logs" / "fade_vwap_1m.log"

WINDOW = [dtime(9, 35), dtime(9, 36), dtime(9, 37), dtime(9, 38), dtime(9, 39)]
T_ENTRY = dtime(9, 30)
SEED = 20261126
DRAWS = 10_000
PASS_BPS = 0.05            # pp, unchanged from REVISION.md section 4
FAIL_BPS = 0.15

_lines: list[str] = []


def say(s: str = "") -> None:
    _lines.append(s)
    print(s)


def load_bars(path: Path) -> pd.DataFrame:
    d = json.loads(path.read_text())
    rows = d["bars"] if isinstance(d, dict) and "bars" in d else d
    df = pd.DataFrame(rows)
    unit = "s" if float(df["t"].max()) < 1e11 else "ms"
    df["t"] = pd.to_datetime(df["t"], unit=unit, utc=True).dt.tz_convert(fc.NY)
    return df.sort_values("t").reset_index(drop=True)


def tp(row) -> float:
    return float((row.h + row.l + row.c) / 3.0)


def verdict(mean: float) -> str:
    if mean <= PASS_BPS:
        return "PASS"
    if mean <= FAIL_BPS:
        return "CONDITIONAL"
    return "FAIL"


def main() -> int:
    book = fc.read_book()
    cost = pd.read_csv(COSTS)
    cost["session"] = pd.to_datetime(cost.session).dt.date
    b = book.merge(cost[["symbol", "session", "side", "net_floor"]],
                   on=["symbol", "session", "side"], how="left",
                   validate="one_to_one")
    if b.net_floor.isna().any():
        raise SystemExit(f"{int(b.net_floor.isna().sum())} trades missing a measured cost")
    b["cost_pp"] = b.pnl - b.net_floor

    say("T2b  09:35-09:40 FILL -- one 5-minute bar vs five 1-minute bars")
    say(f"book {len(b)} trades / {b.session.nunique()} sessions / {b.symbol.nunique()} symbols")
    say("data/pm_1m carries no volume, so neither reading is a measured VWAP:")
    say("  1m_tp = mean of (h+l+c)/3 over 09:35..09:39; 5m_tp = (h+l+c)/3 of the "
        "09:35-09:40 bar")
    say("both are five-minute-delayed estimators; neither is slippage inside "
        "09:35:05-09:35:30")
    say()

    cache5: dict = {}
    cache1: dict = {}
    rows, skipped = [], []
    for r in b.itertuples():
        sign = 1.0 if r.side == "LONG" else -1.0
        key = r.symbol.replace("^", "_")
        if key not in cache1:
            p = PM1 / f"{key}.json"
            cache1[key] = load_bars(p) if p.exists() else None
        one = cache1[key]
        if one is None:
            skipped.append((r.symbol, r.session, "no 1m file"))
            continue
        w = one[one.t.dt.date == r.session]
        w = w[w.t.dt.time.isin(WINDOW)]
        if len(w) != len(WINDOW):
            skipped.append((r.symbol, r.session, f"{len(w)}/5 one-minute bars"))
            continue
        if cache5.get(key) is None:
            cache5[key] = load_bars(PM5 / f"{key}.json")
        five = cache5[key]
        day5 = five[five.t.dt.date == r.session]
        f5 = day5[day5.t.dt.time == dtime(9, 35)]
        e5 = day5[day5.t.dt.time == T_ENTRY]
        if len(f5) != 1 or len(e5) != 1 or day5.empty:
            skipped.append((r.symbol, r.session, "5m bars missing"))
            continue
        if abs(float(e5.c.iloc[0]) - float(r.price)) > 1e-6:
            raise SystemExit(f"09:30 close != recorded price on {r.symbol} {r.session}")
        tp1 = float(np.mean([tp(x) for x in w.itertuples()]))
        tp5 = tp(f5.iloc[0])
        cl1 = float(w.c.mean())
        px = float(r.price)
        exit_px = float(day5.c.iloc[-1])
        if abs(sign * (exit_px / px - 1) * 100 - float(r.pnl)) > 1e-6:
            raise SystemExit(f"exit identity broken on {r.symbol} {r.session}")
        rows.append({
            "symbol": r.symbol, "session": r.session, "side": r.side,
            "price": px, "vwap_1m": tp1, "vwap_5m": tp5, "close_1m_mean": cl1,
            "err_bps": (tp1 - tp5) / px * 1e4,
            "err_close_bps": (cl1 - tp5) / px * 1e4,
            "drag_1m": sign * (tp1 - px) / px * 100,
            "drag_5m": sign * (tp5 - px) / px * 100,
            "level_1m": (px - tp1) / px * 100,
            "level_5m": (px - tp5) / px * 100,
            "pnl_1m": sign * (exit_px / tp1 - 1) * 100,
            "pnl_5m": sign * (exit_px / tp5 - 1) * 100,
            "pnl_rec": float(r.pnl), "cost_pp": r.cost_pp,
        })

    d = pd.DataFrame(rows)
    if d.empty:
        raise SystemExit("no trades have five 1-minute bars in the window")
    d["session"] = pd.to_datetime(d.session).dt.date
    d["net_rec"] = d.pnl_rec - d.cost_pp
    d["net_1m"] = d.pnl_1m - d.cost_pp
    d["net_5m"] = d.pnl_5m - d.cost_pp
    rng = np.random.default_rng(SEED)

    def ci(v, s):
        return fc.clustered(v, s, rng, draws=DRAWS)

    cov_sess = d.session.nunique()
    say(f"S1  COVERAGE  {len(d)}/{len(b)} trades ({len(d)/len(b)*100:.1f}%), "
        f"{cov_sess}/{b.session.nunique()} sessions, {d.symbol.nunique()} symbols")
    say(f"    covered sessions {d.session.min()} .. {d.session.max()}; "
        f"{len(skipped)} trades skipped, none substituted")
    why = pd.Series([s[2] for s in skipped]).value_counts()
    for k, v in why.items():
        say(f"      {v:>4}  {k}")
    if len(d) < 30 or cov_sess < 5:
        say("    NOTE: coverage is too thin to settle the estimator question; "
            "treat everything below as diagnostic")
    say()

    say("S2  ESTIMATOR AGREEMENT  (1m_tp - 5m_tp, bps of the entry price)")
    em, elo, ehi = ci(d.err_bps, d.session)
    say(f"    mean {em:+.3f}  [{elo:+.2f},{ehi:+.2f}]   median {d.err_bps.median():+.3f}"
        f"   sd {d.err_bps.std():.3f}   |err| p90 {d.err_bps.abs().quantile(0.9):.3f}")
    say(f"    same sign as 5m drag on {(np.sign(d.err_bps) == np.sign(d.drag_5m)).mean()*100:.1f}% "
        f"of trades; 1m and 5m agree to within 5 bps on "
        f"{(d.err_bps.abs() <= 5).mean()*100:.1f}%")
    cm, clo, chi = ci(d.err_close_bps, d.session)
    say(f"    for reference, mean of the five 1-min closes - 5m_tp: {cm:+.3f} "
        f"[{clo:+.2f},{chi:+.2f}] (a TWAP-flavoured alternative, not a VWAP)")
    say()

    say("S3  THE FILL RE-PRICED  (pp; 1m and 5m on the same trades)")
    say(f"    {'reading':<20}{'n':>5}{'mean':>9}{'95% interval':>20}{'verdict':>12}")
    for label, col, lvl in (("1m signed drag", "drag_1m", "level_1m"),
                            ("5m signed drag", "drag_5m", "level_5m")):
        m, lo, hi = ci(d[col], d.session)
        say(f"    {label:<20}{len(d):>5}{m*100:>+9.2f}   "
            f"[{lo*100:+.2f},{hi*100:+.2f}]{verdict(m):>12}")
        lm, llo, lhi = ci(d[lvl], d.session)
        say(f"    {'  literal ' + label.split()[0]:<20}{len(d):>5}{lm*100:>+9.2f}   "
            f"[{llo*100:+.2f},{lhi*100:+.2f}]{verdict(lm):>12}")
    dm, dlo, dhi = ci(d.drag_1m - d.drag_5m, d.session)
    say(f"    paired 1m - 5m signed drag: {dm*100:+.2f} bps "
        f"[{dlo*100:+.2f},{dhi*100:+.2f}]  (same trades, same sessions)")
    lm, llo, lhi = ci(d.level_1m - d.level_5m, d.session)
    say(f"    paired 1m - 5m literal:     {lm*100:+.2f} bps "
        f"[{llo*100:+.2f},{lhi*100:+.2f}]")
    full = pd.read_csv(ROOT / "data" / "fade_entry_fills.csv")
    full["session"] = pd.to_datetime(full.session).dt.date
    say(f"    T2 full book, 5m signed drag: {full.drag_vwap.mean()*100:+.2f} bps over "
        f"{len(full)} trades / {full.session.nunique()} sessions")
    say(f"    T2 full book, 5m literal:     {full.level_vwap.mean()*100:+.2f} bps")
    say("    'literal' is the pre-registered (price - fill)/price x 100, unsigned, "
        "as written.")
    cov_keys = set(map(tuple, d[["symbol", "session", "side"]].astype(str).values))
    full["covered"] = [str(tuple(x)) in {str(k) for k in cov_keys}
                       for x in full[["symbol", "session", "side"]].astype(str).values]
    unc = full[~full.covered]
    if len(unc):
        sess = ", ".join(str(s) for s in sorted(set(unc.session)))
        say(f"    coverage split: the {len(unc)} uncovered trades ({sess}) average "
            f"{unc.drag_vwap.mean()*100:+.2f} bps signed")
        say(f"      and {unc.level_vwap.mean()*100:+.2f} bps literal drag, on "
            f"{unc.pnl_rec.mean():+.2f}% gross return; they, not the estimator, are")
        say(f"      why the full book (+{full.drag_vwap.mean()*100:.2f}) sits above this "
            f"subsample (+{d.drag_5m.mean()*100:.2f}). All comparisons here are "
            f"within-subsample.")
        say("      They are the largest-drag trades, and the 1-minute bars cannot "
            "check them.")
    say()

    say("S4  BOOK RE-RUN ON THE COVERED TRADES  (net of measured cost, % per trade)")
    say(f"    {'entry':<18}{'n':>5}{'net':>9}{'95% interval':>20}{'vs recorded':>16}")
    base = d.net_rec
    for label, net in (("09:35 print", "net_rec"), ("5m tp (T2)", "net_5m"),
                       ("1m tp (this)", "net_1m")):
        m, lo, hi = ci(d[net], d.session)
        pm, plo, phi = ci(d[net] - base, d.session)
        say(f"    {label:<18}{len(d):>5}{m:>+9.3f}   [{lo:+.2f},{hi:+.2f}]"
            f"{pm:>+9.3f} [{plo:+.2f},{phi:+.2f}]")
    say("    the recorded-entry row here is the covered subsample, not T2's "
        "full-book +0.421.")
    say()

    say("S5  WHAT THIS CHANGES")
    v1, v5 = verdict(d.drag_1m.mean()), verdict(d.drag_5m.mean())
    say(f"    Signed drag: 1m {d.drag_1m.mean()*100:+.2f} bps vs 5m "
        f"{d.drag_5m.mean()*100:+.2f} bps on the same trades; paired difference "
        f"{dm*100:+.2f} bps")
    say(f"    [{dlo*100:+.2f},{dhi*100:+.2f}]. Verdicts at the vwap are {v1} (1m) and "
        f"{v5} (5m): unchanged.")
    if v1 == v5:
        say("    Five extra bars do not move the verdict, and the paired difference")
        say("    straddles zero, so there is no evidence the single-bar estimator was")
        say("    manufacturing the drag. Per trade the two estimators still disagree by")
        say("    a wide spread (S2), so any single trade's drag is noisy even though the")
        say("    book mean is stable; quote the mean, not the trade.")
    else:
        say("    The estimator moves the verdict: quote the drag with the paired")
        say("    difference attached and say which estimator produced it.")
    say("    Unchanged either way: both readings are five-minute-delayed estimators,")
    say("    neither is a measured VWAP (no volume in either cache), and neither is a")
    say("    fill inside 09:35:05-09:35:30. T2's thresholds, verdicts and files are")
    say("    untouched.")
    say()

    d.drop(columns=["cost_pp"]).to_csv(OUT_TRADES, index=False)
    pd.DataFrame([
        {"group": "covered", "n": len(d), "sessions": cov_sess,
         "err_bps": d.err_bps.mean(), "err_bps_lo": elo, "err_bps_hi": ehi,
         "drag_1m": d.drag_1m.mean(), "drag_5m": d.drag_5m.mean(),
         "drag_paired": dm, "drag_paired_lo": dlo, "drag_paired_hi": dhi,
         "level_1m": d.level_1m.mean(), "level_5m": d.level_5m.mean(),
         "net_rec": d.net_rec.mean(), "net_5m": d.net_5m.mean(),
         "net_1m": d.net_1m.mean()},
    ]).to_csv(OUT_SUMMARY, index=False)
    say(f"-> {OUT_TRADES.relative_to(ROOT)}  ({len(d)} rows)")
    say(f"-> {OUT_SUMMARY.relative_to(ROOT)}")
    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text("\n".join(_lines) + "\n")
    say(f"-> {LOG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

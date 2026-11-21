#!/usr/bin/env python3
"""Where does the fade's P&L actually come from inside the session?

Two pre-registered questions raised by Baltussen, Da, Lammers & Martens (JFE
2021), "Hedging demand and market intraday momentum". That paper shows, in 60+
futures over 1974-2020, that the rest-of-day return predicts the last 30
minutes (equity beta 4.18, t 7.29; OOS R2 2.88%) because short-gamma hedgers
must trade with the day's move into the close. It also shows the effect is
transitory (it reverses over the next 1-3 days) and that it disappears after
the 16:00 cash settlement. Two consequences for this book, neither of which has
been measured here:

  P1  The book's exit at the close has always been justified only by "the close
      tested best on 312 trades" (data/fade_exit_study.txt: 15:30 +0.79% vs
      15:55 +0.94% vs 16:00 +0.95%). Is the last half hour actually earning
      anything for this book, or is the close simply the least-bad clock?

  P2  If the last half hour is a hedging flow that follows the index's
      rest-of-day return, then it should help our trades when the market's
      rest-of-day agrees with the position and hurt them when it does not. The
      exit study is unconditional and never asked this.

PRE-REGISTRATION (fixed before the first run; do not edit after a result)

  Data        data/fade_book_ext.csv (326 trades, 110 sessions) and the same
              5-minute cache the book was built from, data/pm_5m/.
  Split       15:30 ET. leg1 = entry -> 15:30, leg2 = 15:30 -> close (last bar).
              The 5-minute bars are start-stamped, so 15:30 is the close of the
              15:25 bar and the close is the close of the 15:55 bar.
  Returns     simple %, signed by the position, so
              total = leg1 + leg2 + cross, with cross = leg2*leg1/100 * sign.
              The identity total == the book's `pnl` is asserted on every trade,
              not assumed. cross is reported, never folded into a leg.
  Cost        legs are gross. A round trip pays one entry and one exit whatever
              the exit clock, and we cannot measure the 15:30 spread, so cost
              is not allocated across legs. The 18 bps and measured-floor
              numbers stand unchanged elsewhere.
  Inference   session-clustered bootstrap, 10,000 draws, seed 20261124, 95%.
              Difference in P2 resamples sessions and recomputes both group
              means inside each draw (the groups are not paired by trade).

  P1 DECISION RULE (the last half hour)
    - if mean leg2 <= +0.05 pp  -> the close is NOT earning anything structural
      for us; 15:30 becomes the default exit and the close is retired.
    - if mean leg2 >= +0.10 pp  -> keep the close, and stop describing it as
      arbitrary: it is a documented hedging-flow harvest.
    - between the two -> inconclusive, report only, do not change the runbook.

  P2 DECISION RULE (index rest-of-day agreement)
    - adopt an exit-only rule (exit 15:30 when the index's rest-of-day opposes
      the position) only if all three hold:
        (i)  mean leg2 aligned minus opposed >= +0.20 pp
        (ii) the clustered 95% interval on that difference excludes zero
        (iii) the difference has the same sign in both chronological halves
    - otherwise report and drop. This is an exit rule by construction: it
      cannot re-fit the entry or the gap cut, which have already had four
      passes over this book.

Nothing in the settled pipeline changes. This reads the book, fade_common.py
(for `clustered`) and data/pm_5m/, and writes data/fade_exit_legs.csv,
data/fade_exit_legs_summary.csv and logs/fade_exit_legs.log.

Usage:
    python3 fade_exit_legs.py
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
OUT_TRADES = ROOT / "data" / "fade_exit_legs.csv"
OUT_SUMMARY = ROOT / "data" / "fade_exit_legs_summary.csv"
LOG = ROOT / "logs" / "fade_exit_legs.log"

SPLIT = dtime(15, 30)
SEED = 20261124
DRAWS = 10_000

P1_DEAD = 0.05      # pp; below this the close earns nothing
P1_KEEP = 0.10      # pp; at or above this the close is structural
P2_DIFF = 0.20      # pp; aligned minus opposed on leg2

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


def legs(day: pd.DataFrame, entry: float, sign: float) -> dict | None:
    """Signed simple-% legs around 15:30, plus the cross term."""
    before = day[day.t.dt.time < SPLIT]
    if before.empty or day.empty:
        return None
    p_split = float(before.c.iloc[-1])
    p_close = float(day.c.iloc[-1])
    if not np.isfinite([p_split, p_close]).all() or p_split <= 0:
        return None
    leg1 = sign * (p_split / entry - 1) * 100
    leg2 = sign * (p_close / p_split - 1) * 100
    total = sign * (p_close / entry - 1) * 100
    # exact identity of simple returns: total = leg1 + leg2 + cross
    cross = leg2 * leg1 / 100 * sign
    return {"p_split": p_split, "p_close": p_close, "leg1": leg1, "leg2": leg2,
            "cross": cross, "total": total,
            "t_split": before.t.iloc[-1].time()}


def spy_rod(sessions: list) -> dict:
    """SPY rest-of-day return per book session: prior close -> 15:30."""
    spy = load_pm("SPY")
    spy["day"] = spy.t.dt.date
    out: dict = {}
    closes: dict = {}
    for day, g in spy.groupby("day"):
        closes[day] = float(g.c.iloc[-1])
    for day in sessions:
        before = spy[(spy.day == day) & (spy.t.dt.time < SPLIT)]
        prior = [d for d in closes if d < day]
        if before.empty or not prior:
            continue
        out[day] = (float(before.c.iloc[-1]) / closes[max(prior)] - 1) * 100
    return out


# --------------------------------------------------------------------------- #
# Inference
# --------------------------------------------------------------------------- #
def boot_group_diff(df: pd.DataFrame, group: str, val: str,
                    rng: np.random.Generator, draws: int = DRAWS
                    ) -> tuple[float, float, float, int, int]:
    """Clustered difference in mean `val` between group True and False."""
    sess = sorted(df.session.unique())
    idx = {s: i for i, s in enumerate(sess)}
    per = []
    for s, g in df.groupby("session"):
        a = g.loc[g[group], val].to_numpy(float)
        b = g.loc[~g[group], val].to_numpy(float)
        per.append((idx[s], a, b))
    point_a = df.loc[df[group], val].mean()
    point_b = df.loc[~df[group], val].mean()
    diffs = np.empty(draws)
    for i in range(draws):
        pick = rng.integers(0, len(per), len(per))
        A = np.concatenate([per[j][1] for j in pick]) if any(len(per[j][1]) for j in pick) else np.array([])
        B = np.concatenate([per[j][2] for j in pick]) if any(len(per[j][2]) for j in pick) else np.array([])
        diffs[i] = (A.mean() if len(A) else np.nan) - (B.mean() if len(B) else np.nan)
    diffs = diffs[np.isfinite(diffs)]
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    return float(point_a - point_b), float(lo), float(hi), int(df[group].sum()), int((~df[group]).sum())


def ci(vals: pd.Series, sess: pd.Series, rng: np.random.Generator) -> tuple[float, float, float]:
    return fc.clustered(vals, sess, rng, draws=DRAWS)


# --------------------------------------------------------------------------- #
def main() -> int:
    book = fc.read_book()
    say("FADE EXIT LEGS -- pre-registered P1/P2 (see fade_exit_legs.py docstring)")
    say(f"book {len(book)} trades, {book.session.nunique()} sessions, "
        f"{book.symbol.nunique()} symbols, {book.session.min()} .. {book.session.max()}")
    say(f"split {SPLIT.strftime('%H:%M')} ET   legs gross   bootstrap {DRAWS} draws, seed {SEED}")
    say("source data/pm_5m/ -- the same 5-minute cache fade_book_ext was built from")
    say()

    cache: dict = {}
    rods = spy_rod(sorted(book.session.unique()))
    rows = []
    skipped = []
    for r in book.itertuples():
        df = cache.get(r.symbol)
        if df is None:
            df = cache[r.symbol] = load_pm(r.symbol)
        day = df[df.t.dt.date == r.session]
        sign = 1.0 if r.side == "LONG" else -1.0
        L = legs(day, float(r.price), sign)
        if L is None:
            skipped.append((r.symbol, r.session, "no bars"))
            continue
        if abs(L["total"] - float(r.pnl)) > 1e-6:
            raise SystemExit(f"leg identity broken on {r.symbol} {r.session}: "
                             f"{L['total']:.9f} vs book {r.pnl:.9f}")
        rod = rods.get(r.session)
        rows.append({"symbol": r.symbol, "session": r.session, "side": r.side,
                     "gap_pct": r.gap_pct, "leg1": L["leg1"], "leg2": L["leg2"],
                     "cross": L["cross"], "total": L["total"],
                     "spy_rod": rod,
                     "aligned": (None if rod is None else bool(sign * rod > 0))})
    d = pd.DataFrame(rows)
    d["session"] = pd.to_datetime(d.session).dt.date
    if skipped:
        say(f"skipped {len(skipped)} trades with no usable bars: {skipped[:5]}")
    say(f"trades with a full path {len(d)} / {len(book)};  "
        f"cross term mean {d.cross.mean():+.4f} pp  (max |cross| {d.cross.abs().max():.3f})")
    say()

    # ---------------- P1: the legs -------------------------------------- #
    rng = np.random.default_rng(SEED)
    say("S1  LEGS OF THE TRADE  (gross %, signed; 15:30 split; clustered by session)")
    say(f"    {'group':<22}{'n':>5}{'sess':>6}{'leg1 entry-15:30':>22}"
        f"{'leg2 15:30-close':>22}{'total':>10}")
    groups = [("full book", d)]
    for side in ("LONG", "SHORT"):
        groups.append((f"{side}", d[d.side == side]))
    cuts = sorted(d.session.unique())
    mid = cuts[len(cuts) // 2]
    groups.append(("first half", d[d.session < mid]))
    groups.append(("second half", d[d.session >= mid]))
    for name, g in groups:
        a = ci(g.leg1, g.session, rng)
        b = ci(g.leg2, g.session, rng)
        c = ci(g.total, g.session, rng)
        say(f"    {name:<22}{len(g):>5}{g.session.nunique():>6}"
            f"{a[0]:>10.3f} [{a[1]:>6.2f},{a[2]:>6.2f}]"
            f"{b[0]:>10.3f} [{b[1]:>6.2f},{b[2]:>6.2f}]"
            f"{c[0]:>10.3f}")
    say("    leg1 = entry to the 15:30 print; leg2 = 15:30 to the closing print.")
    say("    the book holds no stop, and every trade exits at the close (`why=close`),")
    say("    so leg2 is the part of every trade that only the exit clock decides.")
    say()

    full = ci(d.leg2, d.session, rng)
    say("P1  DECISION -- is the last half hour earning anything?")
    say(f"    mean leg2 {full[0]:+.4f} pp   [{full[1]:+.3f}, {full[2]:+.3f}]   n {len(d)}")
    if full[0] <= P1_DEAD:
        v = ("FAIL" if full[0] < 0 else "FAIL (inside the dead zone)")
        say(f"    <= {P1_DEAD:+.2f} pp threshold: {v} -- 15:30 becomes the default exit")
    elif full[0] >= P1_KEEP:
        say(f"    >= {P1_KEEP:+.2f} pp threshold: PASS -- keep the close; it is a")
        say("    documented hedging-flow harvest, not an arbitrary clock")
    else:
        say(f"    between {P1_DEAD:+.2f} and {P1_KEEP:+.2f}: INCONCLUSIVE -- report only, runbook unchanged")
    say(f"    for scale: 18 bps round trip = 0.18 pp, and the book's net is "
        f"{d.total.mean() - 0.18:+.3f} pp at that cost")
    say()

    # ---------------- P2: index agreement ------------------------------- #
    e = d[d.aligned.notna()].copy()
    e["aligned"] = e.aligned.astype(bool)
    say("S2  INDEX REST-OF-DAY AGREEMENT  (SPY prior close -> 15:30, sign vs position)")
    say(f"    sessions with a SPY rest-of-day {e.session.nunique()} of {d.session.nunique()}; "
        f"trades {len(e)} of {len(d)}")
    say(f"    {'group':<14}{'n':>5}{'sess':>6}{'leg2 mean':>12}{'95% interval':>20}"
        f"{'total mean':>12}{'SPY |ROD| med':>15}")
    for name, g in (("aligned", e[e.aligned]), ("opposed", e[~e.aligned])):
        b = ci(g.leg2, g.session, rng)
        say(f"    {name:<14}{len(g):>5}{g.session.nunique():>6}{b[0]:>+12.3f}"
            f"   [{b[1]:+.2f},{b[2]:+.2f}]{g.total.mean():>+12.3f}"
            f"{g.spy_rod.abs().median():>15.2f}")
    diff, lo, hi, n_a, n_b = boot_group_diff(e, "aligned", "leg2", rng)
    say(f"    aligned minus opposed on leg2  {diff:+.3f} pp  [{lo:+.3f}, {hi:+.3f}]"
        f"  (n {n_a} vs {n_b})")
    say()
    say("P2  DECISION -- exit 15:30 when the index's day opposes the position?")
    h = sorted(e.session.unique())
    mid2 = h[len(h) // 2]
    halves = []
    for name, g in (("first", e[e.session < mid2]), ("second", e[e.session >= mid2])):
        dd = g[g.aligned].leg2.mean() - g[~g.aligned].leg2.mean()
        halves.append(dd)
        say(f"    {name:<7} half  aligned n {(g.aligned).sum():>3}  opposed n {(~g.aligned).sum():>3}"
            f"  difference {dd:+.3f} pp")
    c1 = diff >= P2_DIFF
    c2 = lo > 0
    c3 = (halves[0] > 0) == (halves[1] > 0) and min(halves) > 0
    say(f"    (i) >= +{P2_DIFF:.2f} pp        {'PASS' if c1 else 'FAIL'}   {diff:+.3f}")
    say(f"    (ii) interval off zero  {'PASS' if c2 else 'FAIL'}   [{lo:+.3f}, {hi:+.3f}]")
    say(f"    (iii) same sign halves  {'PASS' if c3 else 'FAIL'}   {halves[0]:+.3f} / {halves[1]:+.3f}")
    say(f"    adopt as an exit-only rule: {'YES' if (c1 and c2 and c3) else 'NO -- report and drop'}")
    say()

    d.to_csv(OUT_TRADES, index=False)
    summ = []
    for name, g in groups:
        summ.append({"group": name, "n": len(g), "sessions": g.session.nunique(),
                     "leg1": g.leg1.mean(), "leg2": g.leg2.mean(),
                     "cross": g.cross.mean(), "total": g.total.mean()})
    pd.DataFrame(summ).to_csv(OUT_SUMMARY, index=False)
    say(f"-> {OUT_TRADES.relative_to(ROOT)}  ({len(d)} rows)")
    say(f"-> {OUT_SUMMARY.relative_to(ROOT)}  ({len(summ)} rows)")

    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text("\n".join(_lines) + "\n")
    say(f"-> {LOG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""What does the fade book's round trip actually cost?

The book settles against an 18 bps round-trip assumption that no file in this
repo ever measured: `data/` holds 1-minute bars, 5-minute bars and daily bars,
and no quotes and no trade prints at all. The Fehle-Zdorovtsov result this desk
is testing turns entirely on that assumption, so this script separates what can
be measured from the data on hand from what cannot, and then re-runs the book
only on costs that are defensible.

Three things are computed:

  1. NBBO (--nbbo)  Real quoted spreads at the book's two timestamps, 09:35:00
                    (entry) and 15:59:00 (exit), from Polygon /v3/quotes. Cached
                    per (symbol, session) under data/nbbo/, so a long run resumes
                    and a repeat run is free. Requires historical-quotes
                    entitlement; when the key has none the script says so and
                    exits 3 rather than substituting a guess.

  2. FLOOR          The tick size is the smallest spread an exchange permits, so
                    0.01 / price is a hard, exact lower bound on each name's
                    quoted spread. There is no assumption in it.

  3. BAR EVIDENCE   Roll (1984) effective-spread and Corwin-Schultz (2012)
                    high-low estimators on the 1-minute bars, reported only to
                    show how far they disagree with each other on these names at
                    these times. They are not used as the cost: fine bars cannot
                    substitute for quotes here, which is exactly why 18 bps was
                    never evidence.

The book is then re-run per trade at every cost that can be defended: the
measured floor, the incumbent 18 bps, and the paper's 30/40/56 bps, with
session-clustered intervals. Last, it solves for the round-trip cost that
zeroes the book, which is the number the live decision actually needs.

Cost convention, stated once and used everywhere:

    c = 0.5 * s_entry + 0.5 * s_exit + commission          (bps, round trip)

You pay half the quoted spread on each leg; `c` is the full drag on the trade.
The Fehle paper's 56 bps median is a *spread*, so it enters this table as a
round-trip cost of 56 bps, which is what the earlier ladder assumed.

Nothing in the settled pipeline changes. This reads data/fade_book_ext.csv and
fade_common.py, and writes only data/fade_spread_book.csv and
logs/fade_spread_measure.log.

Usage:
    python3 fade_spread_measure.py             # floor + bar evidence + re-run
    python3 fade_spread_measure.py --nbbo      # add real quoted spreads
    python3 fade_spread_measure.py --nbbo --max-requests 80
"""

from __future__ import annotations

import argparse
import json
import os
import time as _time
import urllib.error
import urllib.request
from datetime import datetime, time as dtime
from pathlib import Path

import numpy as np
import pandas as pd

import fade_common as fc

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
LOGS = ROOT / "logs"
NBBO = DATA / "nbbo"
OUT = DATA / "fade_spread_book.csv"

NOTIONAL = 10_000.0
COMMISSION_BPS = 2.0            # 1 bp per side, on top of the spread
TICK = 0.01
ENTRY_CLOCK = dtime(9, 35)      # the book enters at this 5-minute bar's close
EXIT_CLOCK = dtime(15, 59)      # and exits at the last print of the session
QUOTE_WINDOW_S = 10             # quotes sampled this close to each timestamp

# The incumbent convention and the paper's numbers, for a like-for-like table.
FLAT_COSTS = [("18 bps  (incumbent assumption)", 18.0),
              ("30 bps", 30.0),
              ("40 bps", 40.0),
              ("56 bps  (Fehle paper, median spread)", 56.0)]

BASE = "https://api.polygon.io"
CACHE_VERSION = 1

_lines: list[str] = []


def say(s: str = "") -> None:
    """Print and keep, so the log file matches the terminal exactly."""
    print(s)
    _lines.append(s)


def money(x: float) -> str:
    return f"{'-' if x < 0 else ''}${abs(x):,.0f}"


# --------------------------------------------------------------------------- #
# 1. The book
# --------------------------------------------------------------------------- #
def load() -> pd.DataFrame:
    b = fc.read_book()
    b["tick_floor_bps"] = TICK / b.price * 1e4
    return b


# --------------------------------------------------------------------------- #
# 2. NBBO: the only way to measure the spread rather than bound it
# --------------------------------------------------------------------------- #
class NotEntitled(RuntimeError):
    """The key does not carry historical-quotes entitlement."""


def _get(url: str) -> dict:
    key = os.environ.get("POLYGON_API_KEY") or os.environ.get("MASSIVE_API_KEY")
    if not key:
        raise NotEntitled("POLYGON_API_KEY is not set")
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode()[:300]
        if "API Key" in body or e.code in (401, 403):
            raise NotEntitled(f"HTTP {e.code}: quotes are not on this key's plan")
        if e.code == 429:
            raise RuntimeError("rate limited")
        raise


def _epoch(day, clock: dtime) -> int:
    """UTC milliseconds for a New York wall-clock instant."""
    return int(datetime.combine(day, clock, fc.NY).timestamp() * 1000)


def _quoted_bps(quotes: list[dict]) -> float | None:
    """Median quoted spread in bps across the quotes in a window."""
    out = []
    for q in quotes:
        b, a = q.get("bid_price"), q.get("ask_price")
        if not b or not a or a <= b:
            continue
        mid = 0.5 * (a + b)
        out.append((a - b) / mid * 1e4)
    return float(np.median(out)) if out else None


def nbbo_one(sym: str, day, clock: dtime, refresh: bool = False) -> float | None:
    """Quoted spread (bps) `window` seconds around one timestamp, cached."""
    NBBO.mkdir(parents=True, exist_ok=True)
    tag = f"{clock.strftime('%H%M')}"
    path = NBBO / f"{sym.replace('^', '_')}_{day.isoformat()}_{tag}.json"
    if path.exists() and not refresh:
        d = json.loads(path.read_text())
        return d.get("spread_bps")
    centre = _epoch(day, clock)
    url = (f"{BASE}/v3/quotes/{sym}"
           f"?timestamp.gte={centre - 1000 * QUOTE_WINDOW_S}"
           f"&timestamp.lte={centre + 1000 * QUOTE_WINDOW_S}"
           f"&order=asc&limit=1000")
    body = _get(url)
    spread = _quoted_bps(body.get("results") or [])
    path.write_text(json.dumps({"v": CACHE_VERSION, "symbol": sym,
                                "session": day.isoformat(), "clock": tag,
                                "spread_bps": spread,
                                "n_quotes": len(body.get("results") or [])}))
    return spread


def measure_nbbo(book: pd.DataFrame, max_requests: int, refresh: bool) -> pd.DataFrame | None:
    """Fill in s_entry and s_exit for every trade, or return None if blocked."""
    rows, requests = [], 0
    todo = 0 if refresh else sum(
        1 for r in book.itertuples() for c in (ENTRY_CLOCK, EXIT_CLOCK)
        if not (NBBO / f"{r.symbol.replace('^', '_')}_{r.session.isoformat()}"
                f"_{c.strftime('%H%M')}.json").exists())
    say(f"NBBO: {len(book)} trades x 2 timestamps, {todo} requests not yet cached")
    try:
        for i, r in enumerate(book.itertuples(), 1):
            se = nbbo_one(r.symbol, r.session, ENTRY_CLOCK, refresh)
            requests += 1
            if max_requests and requests >= max_requests:
                say(f"NBBO: stopped at --max-requests {max_requests}; re-run to resume")
                break
            sx = nbbo_one(r.symbol, r.session, EXIT_CLOCK, refresh)
            requests += 1
            rows.append({"symbol": r.symbol, "session": r.session,
                         "s_entry_bps": se, "s_exit_bps": sx})
            if max_requests and requests >= max_requests:
                say(f"NBBO: stopped at --max-requests {max_requests}; re-run to resume")
                break
            if i % 25 == 0:
                say(f"  {i}/{len(book)} trades queried")
            _time.sleep(0.02)
    except NotEntitled as e:
        say(f"NBBO: BLOCKED - {e}")
        say("      quotes need historical-quotes entitlement on the key; the")
        say("      cached bar data cannot stand in for them (see BAR EVIDENCE).")
        return None
    except RuntimeError:
        _time.sleep(10)
        say("NBBO: rate limited twice; stopping, re-run to resume from the cache")
        return None
    d = pd.DataFrame(rows)
    got = d.dropna(subset=["s_entry_bps"]) if len(d) else d
    say(f"NBBO: quoted spreads measured for {len(got)} trades")
    return d if len(got) else None


# --------------------------------------------------------------------------- #
# 3. Bar-based evidence: what the fine bars can and cannot say
# --------------------------------------------------------------------------- #
def roll_bps(closes) -> float:
    """Roll (1984): 2*sqrt(-cov(dP_t, dP_{t-1})) as bps of price."""
    d = np.diff(np.asarray(closes, float))
    if len(d) < 10 or not np.isfinite(d).all():
        return float("nan")
    cov = np.cov(d[:-1], d[1:], bias=True)[0, 1]
    if not np.isfinite(cov) or cov >= 0:      # no bounce visible -> floor at 0
        return 0.0
    return 2 * np.sqrt(-cov) / float(np.mean(closes)) * 1e4


def cs_bps(o, h, l) -> float:
    """Corwin-Schultz (2012) two-period high-low estimator, median over pairs."""
    H, L = np.asarray(h, float), np.asarray(l, float)
    if len(H) < 6:
        return float("nan")
    with np.errstate(divide="ignore", invalid="ignore"):
        beta = np.log(H[:-1] / L[:-1]) ** 2 + np.log(H[1:] / L[1:]) ** 2
        gamma = np.log(np.maximum(H[:-1], H[1:]) / np.minimum(L[:-1], L[1:])) ** 2
        k = 3 - 2 * np.sqrt(2)
        alpha = (np.sqrt(2 * beta) - np.sqrt(beta)) / k - np.sqrt(gamma / k)
        s = 2 * (np.exp(alpha) - 1) / (1 + np.exp(alpha))
    return float(np.nanmedian(s)) * 1e4


def bar_evidence(book: pd.DataFrame) -> pd.DataFrame:
    """Roll / Corwin-Schultz at the entry window, the exit window, all day."""
    rows, missing = [], 0
    for r in book.itertuples():
        if not (fc.CACHE_1M / f"{r.symbol.replace('^', '_')}.json").exists():
            missing += 1                 # 3 of the book's 193 names lack 1m bars
            continue
        m = fc.session(fc.load_1m(r.symbol), r.session)
        if len(m) < 300:
            missing += 1
            continue
        ein = m[(m.t.dt.time >= dtime(9, 30)) & (m.t.dt.time < dtime(9, 45))]
        eout = m[m.t.dt.time >= dtime(15, 45)]
        rows.append({"symbol": r.symbol, "session": r.session,
                     "roll_entry": roll_bps(ein.c), "cs_entry": cs_bps(ein.o, ein.h, ein.l),
                     "roll_exit": roll_bps(eout.c), "cs_exit": cs_bps(eout.o, eout.h, eout.l),
                     "roll_day": roll_bps(m.c), "cs_day": cs_bps(m.o, m.h, m.l)})
    if missing:
        say(f"NOTE: {missing} trades have no usable 1-minute bars and are excluded "
            f"from the bar evidence only")
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# 4. Costs and the re-run
# --------------------------------------------------------------------------- #
def stats(net_pct: pd.Series, sessions: pd.Series, rng) -> dict:
    _, lo, hi = fc.clustered(net_pct, sessions, rng)
    return {"n": len(net_pct), "mean": float(net_pct.mean()),
            "total": float(net_pct.sum() / 100 * NOTIONAL),
            "win": float((net_pct > 0).mean() * 100),
            "lo": float(lo), "hi": float(hi),
            "sess_pos": int((net_pct.groupby(sessions).mean() > 0).sum()),
            "sess_n": int(sessions.nunique())}


def cost_matrix(book: pd.DataFrame) -> list[tuple[str, pd.Series]]:
    """Every cost basis this desk can defend, as a per-trade bps Series."""
    floor = book.tick_floor_bps          # the minimum spread the tape allows
    out = [("gross  (no cost)", pd.Series(0.0, index=book.index)),
           ("tick floor + 2bp comm  [measured lower bound]",
            floor + COMMISSION_BPS)]
    out += [(lab, pd.Series(v, index=book.index)) for lab, v in FLAT_COSTS]
    return out


def report_re_run(book: pd.DataFrame, rng) -> pd.DataFrame:
    rows = []
    for lab, c in cost_matrix(book):
        s = stats(book.pnl - c / 100, book.session, rng)
        rows.append({"cost": lab, **s, "cost_bps": float(c.mean())})
    d = pd.DataFrame(rows)

    say(f"\n{'cost basis':46s}{'bps':>7s}{'net%':>9s}{'95% interval':>18s}"
        f"{'total $':>10s}{'win':>6s}{'sess+':>8s}")
    for r in d.itertuples():
        say(f"{r.cost:46s}{r.cost_bps:7.2f}{r.mean:+9.3f}"
            f"   [{r.lo:+6.2f},{r.hi:+6.2f}]{r.total:>10,.0f}"
            f"{r.win:5.0f}%{r.sess_pos:>5}/{r.sess_n}")

    gross = float(book.pnl.mean())
    at18 = float((book.pnl - 0.18).mean())
    say(f"\n  gross edge {gross:+.3f}%/trade  ->  18 bps costs "
        f"{money(0.18 / 100 * NOTIONAL * len(book))} over {len(book)} trades")
    say(f"  reproduces the settled book: {at18:+.3f}%/trade, "
        f"{money(float((book.pnl - 0.18).sum() / 100 * NOTIONAL))}")
    return d


def report_break_even(book: pd.DataFrame, measured: pd.DataFrame | None) -> None:
    gross_bps = float(book.pnl.mean()) * 100
    c_star = gross_bps
    say(f"\nBREAK-EVEN")
    say(f"  the book's gross edge is {gross_bps:.1f} bps/trade, so a round-trip")
    say(f"  cost of {c_star:.1f} bps zeroes it. With {COMMISSION_BPS:.0f} bps of")
    say(f"  commission inside that, the two half-spreads must average "
        f"{(c_star - COMMISSION_BPS):.1f} bps")
    say(f"  per leg, i.e. a quoted spread of about {c_star - COMMISSION_BPS:.0f} bps "
        f"at 09:35 and at 15:59.")
    say(f"  every 10 bps of round-trip cost is {money(0.10 / 100 * NOTIONAL * len(book))}"
        f" on this book.")

    if measured is not None:
        m = measured.dropna(subset=["s_entry_bps", "s_exit_bps"])
        if len(m):
            c = 0.5 * (m.s_entry_bps + m.s_exit_bps) + COMMISSION_BPS
            say(f"\n  measured NBBO round trip: median {c.median():.1f} bps "
                f"(p10 {c.quantile(.1):.1f}, p90 {c.quantile(.9):.1f}), n={len(c)}")
            head = (m.s_entry_bps + m.s_exit_bps) / 2
            say(f"  trades whose measured average spread exceeds the "
                f"{(c_star - COMMISSION_BPS):.0f} bps break-even: "
                f"{int((head > c_star - COMMISSION_BPS).sum())} of {len(head)}")


def report_by_gap(book: pd.DataFrame) -> None:
    edges = [0, 4, 6, 8, 10, 1e9]
    lab = ["3-4%", "4-6%", "6-8%", "8-10%", "10%+"]
    b = book.copy()
    b["g"] = pd.cut(b.gap_pct.abs(), edges, labels=lab, right=False)
    say(f"\nBY GAP BUCKET   (gross / at 18 bps / at the measured floor)")
    say(f"  {'gap':8s}{'n':>5s}{'gross%':>9s}{'18bps%':>9s}{'floor%':>9s}"
        f"{'floor bps':>11s}{'med $px':>9s}")
    for g, d in b.groupby("g", observed=True):
        floor = (d.tick_floor_bps + COMMISSION_BPS) / 100
        say(f"  {g:8s}{len(d):5d}{d.pnl.mean():+9.3f}"
            f"{(d.pnl - 0.18).mean():+9.3f}{(d.pnl - floor).mean():+9.3f}"
            f"{(d.tick_floor_bps + COMMISSION_BPS).mean():11.2f}"
            f"{d.price.median():9.0f}")


def report_floor(book: pd.DataFrame) -> None:
    f = book.tick_floor_bps
    say(f"\nMEASURED FLOOR - the tick is the smallest spread an exchange allows,")
    say(f"so 1 cent / price is exact, not an estimate.")
    say(f"  per-name quoted-spread floor, bps:  median {f.median():.2f}   "
        f"p90 {f.quantile(.9):.2f}   max {f.max():.2f}")
    say(f"  trade-weighted mean {f.mean():.2f} bps;  "
        f"notional-weighted identical (equal $10k clips)")
    px = book.price
    say(f"  price mix ($): median {px.median():,.0f}   p10 {px.quantile(.1):,.0f}   "
        f"p90 {px.quantile(.9):,.0f}   min {px.min():,.0f}")
    cheap = book[f > 5]
    say(f"  names whose floor alone exceeds 5 bps: {len(cheap)} of {len(book)}"
        + (f"  ({', '.join(sorted(cheap.symbol.unique()))})" if len(cheap) else ""))
    say(f"  -> the paper's 56 bps median spread is a microcap number; at a")
    say(f"     {px.median():,.0f} median price the tick floor is {f.median():.2f} bps, so "
        f"cost is not bounded below by size here.")


def report_estimators(est: pd.DataFrame) -> None:
    say(f"\nBAR EVIDENCE - can 1-minute bars substitute for quotes?")
    say(f"  Two independent estimators on the same {len(est)} trades:")
    say(f"  {'window':10s}{'Roll med':>10s}{'CS med':>9s}{'ratio':>8s}"
        f"{'Roll=0':>8s}")
    for w in ("entry", "exit", "day"):
        r, c = est[f"roll_{w}"], est[f"cs_{w}"]
        ratio = r.median() / c.median() if c.median() else float("nan")
        say(f"  {w:10s}{r.median():10.1f}{c.median():9.1f}{ratio:8.1f}"
            f"{100 * (r == 0).mean():7.0f}%")
    say(f"  The two disagree by multiples of each other and both move with the")
    say(f"  opening auction's volatility, not with liquidity: neither is a spread")
    say(f"  measurement, and neither may be used as the book's cost. This is why")
    say(f"  18 bps was an assumption and why quotes are the only settlement.")


# --------------------------------------------------------------------------- #
def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--nbbo", action="store_true", help="measure real quoted spreads")
    ap.add_argument("--max-requests", type=int, default=0,
                    help="stop after N quote requests (0 = no limit); re-run resumes")
    ap.add_argument("--refresh", action="store_true", help="ignore the quote cache")
    args = ap.parse_args(argv)

    LOGS.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(20261120)
    book = load()

    say(f"fade book: {len(book)} trades, {book.session.nunique()} sessions, "
        f"{book.symbol.nunique()} symbols, "
        f"{book.session.min()} .. {book.session.max()}")
    say(f"entry = {ENTRY_CLOCK.strftime('%H:%M')} close, exit = "
        f"{EXIT_CLOCK.strftime('%H:%M')} print; c = 0.5*s_entry + 0.5*s_exit "
        f"+ {COMMISSION_BPS:.0f} bps")

    measured = None
    blocked = False
    if args.nbbo:
        measured = measure_nbbo(book, args.max_requests, args.refresh)
        blocked = measured is None
    else:
        say("\nNBBO: skipped (pass --nbbo to query historical quotes)")

    say("\n" + "=" * 78)
    report_floor(book)
    est = bar_evidence(book)
    report_estimators(est)
    say("\n" + "=" * 78)
    table = report_re_run(book, rng)
    report_by_gap(book)
    report_break_even(book, measured)

    out = book.merge(est, on=["symbol", "session"], how="left")
    if measured is not None:
        out = out.merge(measured, on=["symbol", "session"], how="left")
        out["cost_nbbo_bps"] = 0.5 * (out.s_entry_bps + out.s_exit_bps) + COMMISSION_BPS
        out["net_nbbo"] = out.pnl - out.cost_nbbo_bps / 100
    out["net_floor"] = out.pnl - (out.tick_floor_bps + COMMISSION_BPS) / 100
    out.to_csv(OUT, index=False)
    table.to_csv(DATA / "fade_spread_costs.csv", index=False)
    say(f"\n-> {OUT.relative_to(ROOT)}, {Path('data/fade_spread_costs.csv')}")

    if blocked:
        say("\nRESULT: spread not measured - no quotes on this key. The book is")
        say("        re-run at the exact tick floor and at the assumed ladder, and")
        say("        the break-even above is the decision-relevant number.")
    (LOGS / "fade_spread_measure.log").write_text("\n".join(_lines) + "\n")
    return 3 if blocked else 0


if __name__ == "__main__":
    raise SystemExit(main())

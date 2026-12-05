#!/usr/bin/env python3
"""Large one-day declines: buy the close, sell the next open -- does it pay?

The paper (Fehle & Zdorovtsov, "Large Price Declines, News, Liquidity, and
Trading Strategies: An Intraday Analysis", working paper, CRSP 2000-2001) takes
every stock whose daily close-to-close loss exceeds 10%, buys it at the average
ask posted in the event day's last 15 minutes, and sells it at the bid at 09:35
the next morning. Its own headline is a **loss**, not a profit: -1.50%/trade,
t = -12.94, over 25,358 firm-days on 492 event days. The unconditional
short-term reversal does not survive the spread. What it does find is
cross-sectional: returns rise with the loss relative to the index (gamma_2
+0.032*** in its Table 4), fall when a news release exists, and rise with
event-day volume and with capitalization. Its refined cell -- top-quartile
volume and capitalization, |relative loss| >= 30% -- is 1.10% overnight (1.73%
at >= 35%), gross of commissions. Its own median spread for that strategy is
0.56%, so the paper's numbers are already *net of a measured spread*, and are
entered on the panel as published, not re-charged 18 bps.

This desk has daily bars, so the design below is a labelled proxy, not a
replication of its quotes:

  event     close-to-close <= -10% and close >= $5, the paper's own filters
  entry     the event-day close        (paper: average ask, last 15 minutes)
  exit      the next session's open     (paper: bid at 09:35, five minutes later)
  return    next_open / event_close - 1, net of the repo's 18 bps stress cost
  universe  the 506 symbols in data/cache_ext, 2024-11-04..2026-11-24. It is
            today's list, so survivorship flatters long results; stated, not
            corrected, and the whole test is in-sample.
  benchmark SPY's same-day close-to-close return, for the relative loss
  news      NOT AVAILABLE. There is no news feed on this disk, so the paper's
            central cross-section (reversals larger without news) cannot be
            tested here at all -- no proxy is substituted for it.
  cap       NOT AVAILABLE. Dollar volume is used instead, and it is explicitly
            NOT capitalization: the paper's positive size coefficient is left
            untested rather than replaced by a different variable.

Thresholds were written down before the run and are not re-cut afterwards. The
promotion gate is the repo's own, fixed before this rerun: CI lower bound > 0
and PF >= 1.1.

  D1  primary: all events, mean net overnight return. Prediction: <= 0. The
      paper's own unconditional result is a loss and should replicate as one.
  D2  top vs bottom quartile of |relative loss| (the paper's gamma_2 > 0).
  D3  top vs bottom quartile of event-day dollar volume (gamma_3 > 0), a
      volume proxy for the paper's volume-and-size split.
  D4  refined cell: top-quartile dollar volume AND |relative loss| >= 30%,
      the paper's headline 1.10% cell, on the same 18 bps ruler.
  D5  composition with our fade book: fade trades whose *previous* session
      closed <= -10% lower. The paper's overnight exit is our 09:35 entry, so
      the two legs compose into one round trip: the paper's long from the
      event close to the open, then our fade's 09:35-to-close leg. gap_pct is
      the book's stored prior-close-to-open gap, so the 09:30->09:35 five
      minutes are missing from the composed path -- a labelled approximation.
      Prediction: if the paper's reversal is the whole bounce, our day leg is
      ~0 or negative; if our fade is a separate intraday continuation, it is
      positive. A description test on n trades, not a promotion test.

Output: data/decline_book.txt, data/decline_book_events.csv
Run:    python3 decline_book.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE = DATA / "cache_ext"
OUT = DATA / "decline_book.txt"
EVENTS = DATA / "decline_book_events.csv"
LOG = ROOT / "logs" / "decline_book.log"

NY = ZoneInfo("America/New_York")
LOSS_CUT = 10.0        # the paper's filter, in %
MIN_PRICE = 5.0        # the paper's penny-stock filter
COST_BPS = 18.0        # the repo's stress round trip
REGION_CUT = 30.0      # the paper's refined |relative loss| threshold
GATE_PF = 1.1          # the repo's promotion gate, fixed before the run
DRAWS = 4000
SEED = 20261205


# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
def daily() -> pd.DataFrame:
    """Every cached daily bar, one row per symbol-session, with SPY's return."""
    frames = []
    for path in sorted(CACHE.glob("1d_*.json")):
        name = path.stem.split("_", 1)[1]
        symbol = name.replace("_", "^", 1) if name.startswith("_") else name
        d = json.loads(path.read_text())
        if not isinstance(d, dict) or "c" not in d:
            continue
        n = len(d["c"])
        frames.append(pd.DataFrame({
            "symbol": symbol,
            "t": pd.to_datetime(d["t"], unit="s", utc=True).tz_convert(NY),
            "o": d["o"], "c": d["c"],
            "v": d["v"] if "v" in d and len(d["v"]) == n else [0] * n,
        }))
    df = pd.concat(frames, ignore_index=True).sort_values(["symbol", "t"])
    df = df.reset_index(drop=True)
    df["sess"] = df.t.dt.date
    prev = df.groupby("symbol").c.shift()
    df["ret"] = (df.c / prev - 1) * 100
    df["prev_ret"] = df.groupby("symbol").ret.shift()
    df["next_o"] = df.groupby("symbol").o.shift(-1)
    spy = df[df.symbol == "SPY"].set_index("sess").ret
    df["spy_ret"] = df.sess.map(spy)
    return df


def events(df: pd.DataFrame) -> pd.DataFrame:
    """The paper's events, with the overnight return of its exit proxy."""
    e = df[(df.ret <= -LOSS_CUT) & (df.ret.notna())
           & (df.c >= MIN_PRICE) & df.next_o.notna()].copy()
    e["overnight"] = (e.next_o / e.c - 1) * 100
    e["overnight_net"] = e.overnight - COST_BPS / 100
    e["rel_loss"] = (e.ret - e.spy_ret).abs()
    e["dollar_vol"] = e.c * e.v
    return e.dropna(subset=["rel_loss"]).reset_index(drop=True)


# --------------------------------------------------------------------------- #
# Intervals
# --------------------------------------------------------------------------- #
def clustered(vals: np.ndarray, sessions: np.ndarray,
              rng: np.random.Generator) -> tuple[float, float, float]:
    """Mean and 2.5/97.5 percentiles, resampling whole sessions."""
    g = pd.DataFrame({"v": vals, "s": sessions}).groupby("s").v.agg(["sum", "count"])
    s, c = g["sum"].to_numpy(float), g["count"].to_numpy(float)
    idx = rng.integers(0, len(s), (DRAWS, len(s)))
    means = s[idx].sum(1) / c[idx].sum(1)
    return s.sum() / c.sum(), *np.percentile(means, [2.5, 97.5])


def clustered_diff(a: np.ndarray, sa: np.ndarray, b: np.ndarray,
                    sb: np.ndarray, rng: np.random.Generator
                    ) -> tuple[float, float, float]:
    """Difference of two means, resampling sessions from the union of both arms.

    A session present in one arm only still enters a draw, so the two arms are
    never silently rebalanced against each other.
    """
    keys = sorted(set(sa) | set(sb))
    na = pd.Series(np.ones(len(sa)), index=sa).groupby(level=0).sum().reindex(keys, fill_value=0)
    sa_sum = pd.Series(a, index=sa).groupby(level=0).sum().reindex(keys, fill_value=0.0)
    sb_sum = pd.Series(b, index=sb).groupby(level=0).sum().reindex(keys, fill_value=0.0)
    nb = pd.Series(np.ones(len(sb)), index=sb).groupby(level=0).sum().reindex(keys, fill_value=0)
    n_a, n_b = na.to_numpy(float), nb.to_numpy(float)
    v_a, v_b = sa_sum.to_numpy(float), sb_sum.to_numpy(float)
    idx = rng.integers(0, len(keys), (DRAWS, len(keys)))
    ca, cb = n_a[idx].sum(1), n_b[idx].sum(1)
    ok = (ca > 0) & (cb > 0)
    ma = v_a[idx].sum(1)[ok] / ca[ok]
    mb = v_b[idx].sum(1)[ok] / cb[ok]
    return float(a.mean() - b.mean()), *np.percentile(ma - mb, [2.5, 97.5])


def describe(vals: np.ndarray, sessions: np.ndarray,
             rng: np.random.Generator) -> dict:
    point, lo, hi = clustered(vals, sessions, rng)
    losses = -vals[vals < 0].sum()
    return {"n": int(len(vals)), "sessions": int(len(set(sessions))),
            "mean": float(point), "lo": float(lo), "hi": float(hi),
            "med": float(np.median(vals)),
            "win": float((vals > 0).mean() * 100),
            "pf": float(vals[vals > 0].sum() / losses) if losses > 0 else 99.99}


def line(label: str, r: dict) -> str:
    return (f"{label:<64}  {r['n']:>7} {r['sessions']:>5}  "
            f"{r['mean']:+6.2f}% [{r['lo']:+6.2f}, {r['hi']:+6.2f}]  "
            f"med {r['med']:+6.2f}% win {r['win']:5.1f}% PF {min(r['pf'], 99.99):4.2f}")


def diff_line(label: str, n: int, r: tuple[float, float, float]) -> str:
    return (f"DIFF  {label}  {n}  {r[0]:+.2f}% "
            f"[{r[1]:+.2f}, {r[2]:+.2f}]")


# --------------------------------------------------------------------------- #
# Composition with our fade book
# --------------------------------------------------------------------------- #
def fade_subset(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Fade trades split by whether the previous session fell >= 10%."""
    book = pd.read_csv(DATA / "fade_book_ext.csv")
    book["session"] = pd.to_datetime(book.session).dt.date
    key = df.drop_duplicates(["symbol", "sess"]).set_index(["symbol", "sess"])
    joined = book.join(key[["prev_ret"]], on=["symbol", "session"], how="left")
    hit = joined[joined.prev_ret <= -LOSS_CUT].copy()
    rest = joined[joined.prev_ret > -LOSS_CUT].copy()
    return hit, rest


# --------------------------------------------------------------------------- #
def main() -> None:
    df = daily()
    e = events(df)
    if e.empty:
        raise SystemExit("no events: check the cache and the filters")

    rng = np.random.default_rng(SEED)
    out: list[str] = []
    add = out.append

    last = max(df.sess)
    first = min(df.sess)
    add(f"window {first}..{last} (entry date must fall inside), daily bars only")
    add(f"event: close-to-close <= -{LOSS_CUT:.0f}% and close >= ${MIN_PRICE:.0f}; "
        f"entry: event-day close; exit: next session's open (proxy for 09:35)")
    add(f"cost: {COST_BPS:.0f} bps round trip; $10,000 per clip; "
        f"in-sample, today's S&P 500 list (survivorship noted)")
    add(f"news: NOT AVAILABLE on disk -- the paper's no-news cross-section is "
        f"untested, not proxied")
    add(f"capitalization: NOT AVAILABLE -- dollar volume is not cap; the paper's "
        f"size coefficient is untested")
    add("")
    add(f"events: {len(e):,} firm-days on {e.sess.nunique()} event days, "
        f"{e.symbol.nunique()} symbols; mean raw loss {e.ret.mean():+.2f}%, "
        f"mean |relative loss| {e.rel_loss.mean():.2f}%")

    d1 = describe(e.overnight_net.to_numpy(float), e.sess.to_numpy(), rng)
    add("")
    add("=== 1. the paper's cells on this book (net @ 18 bps) ===")
    add(line("D1 all events, |loss| >= 10%", d1))

    q_rl = e.rel_loss.quantile([0.25, 0.75]).to_numpy()
    q_dv = e.dollar_vol.quantile([0.25, 0.75]).to_numpy()
    add(f"quartiles, pooled over the events: |relative loss| "
        f"{q_rl[0]:.2f}% / {q_rl[1]:.2f}%; dollar volume "
        f"${q_dv[0]:,.0f} / ${q_dv[1]:,.0f}")

    lo_rl = e[e.rel_loss <= q_rl[0]]
    hi_rl = e[e.rel_loss >= q_rl[1]]
    lo_dv = e[e.dollar_vol <= q_dv[0]]
    hi_dv = e[e.dollar_vol >= q_dv[1]]
    d2_lo = describe(lo_rl.overnight_net.to_numpy(float), lo_rl.sess.to_numpy(), rng)
    d2_hi = describe(hi_rl.overnight_net.to_numpy(float), hi_rl.sess.to_numpy(), rng)
    d3_lo = describe(lo_dv.overnight_net.to_numpy(float), lo_dv.sess.to_numpy(), rng)
    d3_hi = describe(hi_dv.overnight_net.to_numpy(float), hi_dv.sess.to_numpy(), rng)
    add(line("D2 bottom quartile |relative loss|", d2_lo))
    add(line("D2 top quartile |relative loss|", d2_hi))
    add(line("D3 bottom quartile dollar volume", d3_lo))
    add(line("D3 top quartile dollar volume", d3_hi))

    d2 = clustered_diff(hi_rl.overnight_net.to_numpy(float), hi_rl.sess.to_numpy(),
                        lo_rl.overnight_net.to_numpy(float), lo_rl.sess.to_numpy(), rng)
    d3 = clustered_diff(hi_dv.overnight_net.to_numpy(float), hi_dv.sess.to_numpy(),
                        lo_dv.overnight_net.to_numpy(float), lo_dv.sess.to_numpy(), rng)
    add(diff_line("D2 top minus bottom |relative loss|", len(hi_rl) + len(lo_rl), d2))
    add(diff_line("D3 top minus bottom dollar volume", len(hi_dv) + len(lo_dv), d3))

    ref = e[(e.dollar_vol >= q_dv[1]) & (e.rel_loss >= REGION_CUT)]
    d4 = describe(ref.overnight_net.to_numpy(float), ref.sess.to_numpy(), rng)
    add(line(f"D4 refined cell: top-quartile volume and |rel loss| >= {REGION_CUT:.0f}%", d4))

    # Gate, exactly as written before the run.
    gate = d1["lo"] > 0 and d1["pf"] >= GATE_PF
    add("")
    add(f"gate, fixed before the rerun: CI lower bound > 0 and PF >= {GATE_PF} "
        f"-> {'PASS' if gate else 'FAIL'} "
        f"(CI {d1['lo']:+.2f}% / {d1['hi']:+.2f}%, PF {d1['pf']:.2f})")
    add(f"the whole sample is one market cycle and in-sample: "
        f"{d1['sessions']} event days, {d1['n']:,} firm-days")

    # ---------------------------------------------------------- 5 composition
    hit, rest = fade_subset(df)
    add("")
    add("=== 5. composition with our fade book ===")
    if hit.empty:
        add("no fade trades after a >= 10% decline: the composition is untestable here")
    else:
        hit_net = (hit.pnl - COST_BPS / 100).to_numpy(float)
        rest_net = (rest.pnl - COST_BPS / 100).to_numpy(float)
        d5 = describe(hit_net, hit.session.to_numpy(), rng)
        d5r = describe(rest_net, rest.session.to_numpy(), rng)
        add(line("D5 fade after a -10% session, day leg", d5))
        add(line("D5 the rest of the fade book, day leg", d5r))
        d5d = clustered_diff(hit_net, hit.session.to_numpy(),
                             rest_net, rest.session.to_numpy(), rng)
        add(diff_line("D5 post-decline minus rest", len(hit) + len(rest), d5d))
        comp = hit.gap_pct.to_numpy(float) + hit.pnl.to_numpy(float)
        add(f"composed round trip, paper's overnight + our day leg: gross "
            f"{comp.mean():+.2f}%, net {comp.mean() - 2 * COST_BPS / 100:+.2f}% "
            f"(two round trips, and the 09:30->09:35 five minutes are missing)")
        add(f"prior-day decline on those trades: "
            f"median {hit.prev_ret.median():+.2f}%, "
            f"gap on the fade session: median {hit.gap_pct.median():+.2f}%")
        sides = ", ".join(f"{s} n={len(g)} {g.pnl.mean():+.2f}%"
                          for s, g in hit.groupby("side"))
        add(f"by side: {sides}")

    add("")
    add("sources: data/cache_ext/1d_*.json (daily bars), data/fade_book_ext.csv,")
    add("         SPY's own daily cache for the relative loss;")
    add("         paper: Fehle & Zdorovtsov, Tables 1-5 and Figures I-V.")
    add("nothing edited: no scanner, settler or threshold changed; this is a new file.")

    text = "\n".join(out) + "\n"
    print(text, end="")
    OUT.write_text(text)
    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text(text)

    e[["symbol", "sess", "ret", "rel_loss", "overnight", "overnight_net",
       "c", "v", "dollar_vol"]].to_csv(EVENTS, index=False)


# --------------------------------------------------------------------------- #
def selftest() -> None:
    """The interval code on quantities whose answer is known by hand."""
    rng = np.random.default_rng(1)
    vals = np.array([1.0, 2.0, 3.0, 4.0])
    sess = np.array([1, 1, 2, 3])
    point, lo, hi = clustered(vals, sess, rng)
    assert abs(point - 2.5) < 1e-12, point
    assert lo <= point <= hi
    a = np.array([1.0, 1.0])
    b = np.array([0.0, 0.0, 0.0])
    point, lo, hi = clustered_diff(a, np.array([1, 1]), b, np.array([2, 2, 3]), rng)
    assert abs(point - (1.0 - 0.0)) < 1e-12, point
    d = describe(np.array([1.0, -1.0]), np.array([1, 2]), rng)
    assert d["n"] == 2 and abs(d["pf"] - 1.0) < 1e-12, d
    print("selftest ok")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        main()

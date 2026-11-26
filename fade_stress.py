#!/usr/bin/env python3
"""Stress-test the gap-band fade book kept in data/fade_book_ext.csv.

Answers three questions about the +0.51%/trade headline:
  1. how much of it is the tail,
  2. does it hold month by month,
  3. does it hold on both sides (and is LONG vs SHORT separable).

Everything here is realised P&L read back off the book; nothing is refetched and
no bar after the entry is consulted beyond what the book already stores.
Standard errors resample whole *sessions* (trades inside one session share the
market), so the intervals are wider than a naive per-trade t-test would give.

    python3 fade_stress.py [--book data/fade_book_ext.csv] [--out data/fade_stress.txt]
"""
import argparse
import sys

import numpy as np
import pandas as pd

NBOOT = 4000
RNG = np.random.default_rng(20261111)


def load(path):
    b = pd.read_csv(path)
    b["session"] = pd.to_datetime(b["session"]).dt.date
    for c in ("pnl", "gap_pct", "rvol"):
        b[c] = pd.to_numeric(b[c], errors="coerce")
    b = b.dropna(subset=["pnl"])
    b["month"] = pd.to_datetime(b["session"]).dt.to_period("M").astype(str)
    return b.sort_values(["session", "symbol"]).reset_index(drop=True)


def boot_means(df, reps=NBOOT, value="pnl"):
    """Distribution of the mean, resampling sessions as clusters."""
    groups = [g[value].to_numpy() for _, g in df.groupby("session")]
    if len(groups) == 1:
        return np.array([groups[0].mean()])
    out = np.empty(reps)
    idx = np.arange(len(groups))
    for i in range(reps):
        pick = RNG.choice(idx, size=len(idx), replace=True)
        out[i] = np.concatenate([groups[j] for j in pick]).mean()
    return out


def describe(df, label, width=26):
    if len(df) == 0:
        return f"{label:<{width}} {'-':>5} {'-':>7} {'-':>9} {'-':>9}"
    m = df.pnl.mean()
    boot = boot_means(df)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    t = m / boot.std(ddof=1) if boot.std(ddof=1) > 0 else float("nan")
    return (f"{label:<{width}} {len(df):>5d} {len(df.groupby('session')):>7d} "
            f"{m:>+8.3f}% [{lo:>+6.2f},{hi:>+6.2f}] t={t:>5.2f} "
            f"med {df.pnl.median():>+6.2f}% win {100 * (df.pnl > 0).mean():>4.1f}%")


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("--book", default="data/fade_book_ext.csv")
    ap.add_argument("--out", default="data/fade_stress.txt")
    a = ap.parse_args(argv)

    b = load(a.book)
    L = []
    p = L.append

    p(f"book: {a.book}  {len(b)} trades  {b.session.nunique()} sessions  "
      f"{b.symbol.nunique()} symbols  {min(b.session)}..{max(b.session)}")
    p(f"bootstrap: {NBOOT} draws, resampling sessions (clustered)")
    p("")
    p("=== 1. tail dependence ===")
    p(f"{'slice':<26} {'n':>5} {'sess':>7} {'mean':>9}")
    p(describe(b, "all trades"))

    s = b.sort_values("pnl", ascending=False).reset_index(drop=True)
    total = s.pnl.sum()
    p(f"sum of per-trade returns = {total:+.1f}%  "
      f"(top 1 = {100 * s.pnl.head(1).sum() / total:.1f}% of it, "
      f"top 5 = {100 * s.pnl.head(5).sum() / total:.1f}%, "
      f"top 10 = {100 * s.pnl.head(10).sum() / total:.1f}%, "
      f"top 20 = {100 * s.pnl.head(20).sum() / total:.1f}%)")
    p("")
    for k in (1, 3, 5, 10, 20, 30, 40):
        p(describe(s.iloc[k:], f"drop best {k}"))

    # trimmed mean: symmetric 5% winsorisation-free trim
    k = int(round(0.05 * len(s)))
    p(describe(s.iloc[k:len(s) - k], f"trim best+worst 5% ({k})"))

    # how many winners can be removed before the mean stops clearing zero
    # running[i] = mean of s[i:], i.e. the mean after dropping the best i trades
    running = s.pnl.iloc[::-1].cumsum().iloc[::-1] / np.arange(len(s), 0, -1)
    neg = np.flatnonzero((running.to_numpy() <= 0)[1:]) + 1
    if len(neg):
        p(f"mean stays >0 while dropping the best {neg[0] - 1} trades; "
          f"it first goes non-positive at drop-best {neg[0]} "
          f"({running.iloc[neg[0]]:+.3f}%)")
    else:
        p("mean stays positive even after dropping every winner's top slice")
    p(f"best trade {s.pnl.iloc[0]:+.2f}% ({s.symbol.iloc[0]} {s.session.iloc[0]}), "
      f"worst {s.pnl.iloc[-1]:+.2f}% ({s.symbol.iloc[-1]} {s.session.iloc[-1]})")
    pf = s.pnl[s.pnl > 0].sum() / abs(s.pnl[s.pnl < 0].sum())
    p(f"profit factor {pf:.2f}; gross wins {s.pnl[s.pnl > 0].sum():+.1f}% vs "
      f"gross losses {s.pnl[s.pnl < 0].sum():+.1f}%")

    # a -0.1%/trade extra cost sweep, in case the tail claim is really a cost claim
    p("")
    for c in (0.0, 0.05, 0.10, 0.20):
        adj = b.pnl - c
        boot = boot_means(adj.to_frame("pnl").assign(session=b.session))
        p(f"  after {c:.2f}%/trade extra cost: mean {adj.mean():+.3f}%  "
          f"95% [{np.percentile(boot, 2.5):+.2f},{np.percentile(boot, 97.5):+.2f}]")

    p("")
    p("=== 2. by month ===")
    p(f"{'month':<26} {'n':>5} {'sess':>7} {'mean':>9}")
    for m, g in b.groupby("month"):
        p(describe(g, m))
    months = sorted(b.month.unique())
    loo = [b[b.month != m].pnl.mean() for m in months]
    p(f"leave-one-month-out mean range: {min(loo):+.3f}% .. {max(loo):+.3f}% "
      f"({'all positive' if min(loo) > 0 else 'SIGN FLIP'})")
    sd_month = np.std([b[b.month == m].pnl.mean() for m in months], ddof=1)
    p(f"across-month sd of the monthly mean: {sd_month:.3f}%")

    # half-split by session order
    sess = sorted(b.session.unique())
    mid = sess[len(sess) // 2]
    p("")
    p(describe(b[b.session < mid], f"first half (<{mid})"))
    p(describe(b[b.session >= mid], f"second half (>={mid})"))
    early = b[b.session < mid].pnl.mean()
    late = b[b.session >= mid].pnl.mean()
    p(f"second-half minus first-half: {late - early:+.3f}%")

    p("")
    p("=== 3. by side ===")
    p(f"{'slice':<26} {'n':>5} {'sess':>7} {'mean':>9}")
    for side, g in b.groupby("side"):
        p(describe(g, str(side)))
    sides = sorted(b.side.unique())
    if len(sides) == 2:
        d = [g.pnl.mean() for _, g in b.groupby("side")]
        # difference, resampling sessions per side
        boot = np.empty(2000)
        gs = {sd: [g.pnl.to_numpy() for _, g in b[b.side == sd].groupby("session")]
              for sd in sides}
        for i in range(len(boot)):
            vals = []
            for sd in sides:
                grp = gs[sd]
                pick = RNG.integers(0, len(grp), len(grp))
                vals.append(np.concatenate([grp[j] for j in pick]).mean())
            boot[i] = vals[1] - vals[0]
        p(f"{sides[1]} minus {sides[0]}: {d[1] - d[0]:+.3f}%  "
          f"95% [{np.percentile(boot, 2.5):+.2f},{np.percentile(boot, 97.5):+.2f}]")

    p("")
    p("side x month (mean%/n):")
    tab = b.pivot_table(index="month", columns="side", values="pnl",
                        aggfunc=["mean", "count"])
    p(tab.round(3).to_string())

    p("")
    p("=== 4. concentration ===")
    by_sym = b.groupby("symbol").pnl.agg(["count", "mean", "sum"]).sort_values("sum", ascending=False)
    p(f"{'symbol':<8} {'n':>3} {'mean':>8} {'sum':>8}  sessions")
    for sym, r in by_sym.head(8).iterrows():
        sess = sorted(b[b.symbol == sym].session)
        p(f"{sym:<8} {int(r['count']):>3d} {r['mean']:>+7.2f}% {r['sum']:>+7.1f}%  "
          f"{sess[0]}..{sess[-1]}")
    p(f"top 5 symbols = {100 * by_sym['sum'].head(5).sum() / total:.1f}% of total; "
      f"symbols with a positive sum: {(by_sym['sum'] > 0).mean() * 100:.0f}% of {len(by_sym)}")
    p(f"mean excluding the single best symbol: "
      f"{b[b.symbol != by_sym.index[0]].pnl.mean():+.3f}%")
    boot = boot_means(b[b.symbol != by_sym.index[0]])
    p(f"  its 95% CI [{np.percentile(boot, 2.5):+.2f},{np.percentile(boot, 97.5):+.2f}]")
    by_sess = b.groupby("session").pnl.sum()
    p(f"best session {by_sess.idxmax()} {by_sess.max():+.1f}%, worst "
      f"{by_sess.idxmin()} {by_sess.min():+.1f}%; sessions negative {100 * (by_sess < 0).mean():.0f}%")
    p(f"mean trades/session {len(b) / b.session.nunique():.2f}, "
      f"max {b.groupby('session').size().max()}")

    text = "\n".join(L) + "\n"
    print(text, end="")
    if a.out:
        with open(a.out, "w") as fh:
            fh.write(text)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

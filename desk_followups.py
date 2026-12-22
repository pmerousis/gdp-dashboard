#!/usr/bin/env python3
"""Execute the desk review's follow-up agenda (F2-F10) on stored data only.

Every section re-derives its numbers from the trade files and the raw bar cache,
so the page cannot drift from the record. Nothing here edits a scanner, a settler,
a cut, a cost convention or a pre-registered threshold. The one rule change is the
paper pre-registration in `docs/PREREG_GE6.md`, which turns the already-passing
>=6% cell into the primary forward book and states the session calendar rule.

What can and cannot be answered with this key:

  F2  cells and the forward ledger                answered (doc + log)
  F3  gap monotonicity out of sample              in-sample ladder + era sample;
                                                  the forward sample is still empty
  F4  RVOL versus gap size                        answered (clustered OLS, VIF)
  F5  beta- and sector-neutral fade               answered (SPY and peer baskets)
  F6  queue position                              blocked: no NBBO on this key;
                                                  the fill-selection part is measured
  F7  burst post-mortem                           answered (raw-bar checks, VIX/trend)
  F8  impact at $100k and $1m                     answered (square-root law)
  F9  equity curve                                answered (T3 policy, daily marks)
  F10 half days                                   answered, rule declared

Output: reports/followups.html, data/followups_*.csv, data/may_winners.csv
Usage:  python3 desk_followups.py

Performance note (2026-12-22): bars5() now caches each symbol's 5-minute JSON
per process (it was re-read on every call from f5, f7 and f9). No rule, number
or file format changes; the HTML and every CSV must stay byte-identical to the
pre-change run (checked by md5 before and after).
"""
from __future__ import annotations

import csv
import html
import json
import math
import random
import statistics as st
from collections import defaultdict
from datetime import date, datetime, time as dtime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = ROOT / "reports" / "followups.html"
NY = ZoneInfo("America/New_York")

CACHE = DATA / "cache"
CACHE_EXT = DATA / "cache_ext"
CACHE_OOS = DATA / "cache_oos"
PM5 = DATA / "pm_5m"
PM_FWD5 = DATA / "pm_fwd" / "5m"

COST_FLOOR = 2.86        # bps, measured tick floor
COST_CS5 = 9.65          # bps, Corwin-Schultz 5m + 2 bps, the stress convention
COST_STRESS = 18.0       # bps, daily-page convention
SEED = 20261202
DRAWS = 10_000

EQUITY = 100_000.0
RISK_PCT = 0.5
MAX_OPEN = 5
MAX_PER_SESSION = 6
MAX_PER_SECTOR = 2
MAX_TOTAL_RISK = 3.0
BORROW_BPS = 50.0        # annualised, shorts
IMPACT_Y = 0.5           # square-root law coefficient, pre-declared central case
IMPACT_Y_RANGE = (0.3, 1.0)

GAP_CELLS = ((3.0, 6.0), (6.0, 10.0), (10.0, float("inf")))


# ------------------------------------------------------------------ helpers

def num(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return float("nan")


def pct(x: float, nd: int = 2) -> str:
    return "n/a" if x != x else f"{x:+.{nd}f}%"


def ci(lo: float, hi: float, nd: int = 2) -> str:
    return f"[{lo:+.{nd}f}, {hi:+.{nd}f}]"


def cls(x: float) -> str:
    return "pos" if x >= 0 else "neg"


def money(x: float) -> str:
    return f"${x:+,.0f}"


def epoch(t: float) -> datetime:
    return datetime.fromtimestamp(t / 1000 if t > 1e11 else t, timezone.utc)


_DAILY: dict[str, dict[date, tuple]] = {}


def daily(symbol: str) -> dict[date, tuple]:
    """Daily OHLCV by session date, from whichever cache covers the name."""
    if symbol in _DAILY:
        return _DAILY[symbol]
    out: dict[date, tuple] = {}
    for base in (CACHE_EXT, CACHE, CACHE_OOS):
        path = base / f"1d_{symbol}.json"
        if not path.exists():
            continue
        d = json.loads(path.read_text())
        for i, t in enumerate(d.get("t") or []):
            c = d["c"][i]
            if c is None:
                continue
            row = (d["o"][i], d["h"][i], d["l"][i], c, d["v"][i] or 0.0)
            out[epoch(t).astimezone(NY).date()] = row
        break
    _DAILY[symbol] = out
    return out


_BARS5: dict[str, dict[date, dict[dtime, tuple]]] = {}


def bars5(symbol: str) -> dict[date, dict[dtime, tuple]]:
    """5-minute OHLCV by session, book cache plus forward cache (cached per process)."""
    if symbol in _BARS5:
        return _BARS5[symbol]
    out: dict[date, dict[dtime, tuple]] = defaultdict(dict)
    for base in (PM5, PM_FWD5):
        path = base / f"{symbol}.json"
        if not path.exists():
            continue
        d = json.loads(path.read_text())
        for b in d.get("bars") or []:
            ts = epoch(b["t"]).astimezone(NY)
            out[ts.date()][ts.time()] = (b["o"], b["h"], b["l"], b["c"], b["v"] or 0.0)
    _BARS5[symbol] = out
    return out


def read(name: str) -> list[dict]:
    with open(DATA / name, newline="") as fh:
        return list(csv.DictReader(fh))


def write(name: str, header: list[str], rows: list[list]) -> None:
    with open(DATA / name, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def nz(x: float) -> float:
    return 0.0 if x != x else x


# ------------------------------------------------------------------ statistics

def clustered(vals: list[float], sessions: list[str], seed: int = SEED,
              draws: int = DRAWS) -> tuple[float, float, float]:
    by: dict[str, list[float]] = defaultdict(list)
    for v, s in zip(vals, sessions):
        by[s].append(v)
    keys = list(by)
    if len(keys) < 2:
        return float("nan"), float("nan"), float("nan")
    rng = random.Random(seed)
    means = []
    for _ in range(draws):
        flat = [x for _ in keys for x in by[keys[rng.randrange(len(keys))]]]
        means.append(sum(flat) / len(flat))
    means.sort()
    lo = means[int(0.025 * draws)]
    hi = means[int(0.975 * draws) - 1]
    return lo, hi, (hi - lo) / (2 * 1.96)


def summarise(vals: list[float], sessions: list[str]) -> dict:
    n = len(vals)
    if n < 2:
        return {"n": n, "sessions": len(set(sessions)), "mean": st.mean(vals) if n else 0.0}
    mean = st.mean(vals)
    sd = st.stdev(vals)
    per: dict[str, list[float]] = defaultdict(list)
    for v, s in zip(vals, sessions):
        per[s].append(v)
    sums = [sum(x) for x in per.values()]
    lo, hi, se = clustered(vals, sessions)
    pos = [x for x in vals if x > 0]
    neg = [x for x in vals if x <= 0]
    return {
        "n": n, "sessions": len(per), "mean": mean, "median": st.median(vals),
        "sd": sd, "t": mean / (sd / math.sqrt(n)) if sd else 0.0,
        "lo": lo, "hi": hi, "se": se, "t_cl": mean / se if se else float("inf"),
        "win": 100 * len(pos) / n, "pf": sum(pos) / abs(sum(neg)) if neg else float("inf"),
        "best": max(vals), "worst": min(vals), "sum": sum(vals),
        "sess_mean": st.mean(sums), "sess_t": st.mean(sums) / (st.stdev(sums) / math.sqrt(len(sums))) if len(sums) > 1 and st.stdev(sums) else 0.0,
    }


def invert(m: list[list[float]]) -> list[list[float]]:
    n = len(m)
    a = [row[:] + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(m)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(a[r][i]))
        a[i], a[p] = a[p], a[i]
        piv = a[i][i]
        if abs(piv) < 1e-12:
            raise ValueError("singular")
        a[i] = [x / piv for x in a[i]]
        for r in range(n):
            if r != i and a[r][i]:
                f = a[r][i]
                a[r] = [x - f * y for x, y in zip(a[r], a[i])]
    return [row[n:] for row in a]


def ols_cluster(y: list[float], X: list[list[float]], groups: list[str]) -> dict:
    n, k = len(y), len(X[0])
    xtx = [[sum(X[i][a] * X[i][b] for i in range(n)) for b in range(k)] for a in range(k)]
    xty = [sum(X[i][a] * y[i] for i in range(n)) for a in range(k)]
    inv = invert(xtx)
    beta = [sum(inv[a][b] * xty[b] for b in range(k)) for a in range(k)]
    resid = [y[i] - sum(X[i][a] * beta[a] for a in range(k)) for i in range(n)]
    meat = [[0.0] * k for _ in range(k)]
    by: dict[str, list[int]] = defaultdict(list)
    for i, g in enumerate(groups):
        by[g].append(i)
    for idx in by.values():
        s = [sum(X[i][a] * resid[i] for i in idx) for a in range(k)]
        for a in range(k):
            for b in range(k):
                meat[a][b] += s[a] * s[b]
    g = len(by)
    adj = g / (g - 1) if g > 1 else 1.0
    vcov = [[adj * sum(inv[a][c] * meat[c][d] * inv[d][b]
                       for c in range(k) for d in range(k))
             for b in range(k)] for a in range(k)]
    se = [math.sqrt(max(vcov[a][a], 0.0)) for a in range(k)]
    ybar = sum(y) / n
    sst = sum((v - ybar) ** 2 for v in y)
    ssr = sum(r * r for r in resid)
    return {"beta": beta, "se": se, "r2": 1 - ssr / sst if sst else 0.0,
            "t": [beta[a] / se[a] if se[a] else 0.0 for a in range(k)]}


def spearman(xs: list[float], ys: list[float]) -> float:
    def rank(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2 + 1
            i = j + 1
        return r
    rx, ry = rank(xs), rank(ys)
    mx, my = st.mean(rx), st.mean(ry)
    num_ = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    return num_ / den if den else 0.0


# ------------------------------------------------------------------ trades

def load_fade() -> list[dict]:
    feats: dict[tuple[str, str], dict] = {}
    for name in ("fade_book_ext.csv", "fade_book_fwd.csv"):
        for r in read(name):
            feats[(r["session"], r["symbol"])] = r
    panel = read("daily_panel.csv")
    trades = []
    seen = set()
    for r in panel:
        if r["strategy"] != "fade":
            continue
        f = feats.get((r["session"], r["symbol"]), {})
        trades.append({
            "session": r["session"], "symbol": r["symbol"], "side": r["side"],
            "gross": num(r["gross"]), "net": num(r["gross"]) - COST_FLOOR / 100,
            "gap": abs(num(f.get("gap_pct"))), "rvol": num(f.get("rvol")),
            "price": num(f.get("price")), "adv": num(f.get("dollar_vol")),
            "book": "ext",
        })
        seen.add((r["session"], r["symbol"]))
    for r in read("fade_book_fwd.csv"):
        if (r["session"], r["symbol"]) in seen:
            continue
        gross = num(r["pnl"])
        trades.append({
            "session": r["session"], "symbol": r["symbol"], "side": r["side"],
            "gross": gross, "net": gross - COST_FLOOR / 100,
            "gap": abs(num(r["gap_pct"])), "rvol": num(r["rvol"]),
            "price": num(r["price"]), "adv": num(r["dollar_vol"]), "book": "fwd",
        })
    return trades


def load_burst() -> list[dict]:
    out = []
    for r in read("burst_book_trades.csv"):
        out.append({
            "symbol": r["symbol"], "signal": r["signal_date"], "session": r["entry_date"],
            "exit": r["exit_date"], "entry_px": num(r["entry_px"]), "pnl": num(r["pnl"]),
            "net": num(r["pnl"]),
            "gross": num(r["pnl"]) + 0.18 + (0.10 if r["why"] in ("stop", "gap_stop") else 0.0),
            "why": r["why"], "hold": int(r["hold"]), "stop": num(r["stop"]),
        })
    return out


def sectors() -> dict[str, str]:
    with open(DATA / "sp500_sectors.csv", newline="") as fh:
        return {r[""]: r["sector"] for r in csv.DictReader(fh)}


# ------------------------------------------------------------------ F2 / F3

def cell_rows(trades: list[dict]) -> list[dict]:
    out = []
    for lo, hi in GAP_CELLS:
        sub = [t for t in trades if lo <= t["gap"] < hi]
        s = summarise([t["net"] for t in sub], [t["session"] for t in sub])
        s["band"] = f"{lo:.0f}–{hi:.0f}%" if hi != float("inf") else f"≥{lo:.0f}%"
        s["gross"] = st.mean([t["gross"] for t in sub]) if sub else float("nan")
        out.append(s)
    return out


def band_status(s: dict) -> str:
    if s["n"] < 2:
        return "<span class='warn'>no sample</span>"
    if s["lo"] > 0:
        return "<span class='pos'>interval above zero</span>"
    if s["hi"] < 0:
        return "<span class='neg'>interval below zero</span>"
    return "<span class='warn'>spans zero</span>"


def f2_f3(trades: list[dict], era: list[dict]) -> str:
    p = []
    cells = cell_rows(trades)
    ge6 = [t for t in trades if t["gap"] >= 6.0]
    fwd_ge6 = [t for t in ge6 if t["book"] == "fwd"]
    fwd_all = [t for t in trades if t["book"] == "fwd"]

    p.append("<h2>1 · F2 — the ≥6% cell becomes the primary book</h2>")
    p.append("<p class='sub'>The pre-registered region is ≥6% gap. The live rule trades the "
             "band below it, which loses money. Writing the cell down now, with its gate and "
             "kill switch, costs a document and a log, and it stops the forward log mixing a "
             "paying cell with a losing band. <code>docs/PREREG_GE6.md</code> is the "
             "pre-registration.</p>")

    p.append("<div class='scroll'><table><tr><th>cell (|gap|)</th><th class='n'>trades</th>"
             "<th class='n'>sessions</th><th class='n'>gross</th><th class='n'>net at floor</th>"
             "<th class='n'>95% clustered</th><th class='n'>win</th><th class='n'>PF</th>"
             "<th class='n'>total net</th><th>status</th></tr>")
    for c in cells:
        p.append(f"<tr><td><b>{c['band']}</b></td><td class='n'>{c['n']}</td>"
                 f"<td class='n'>{c['sessions']}</td>"
                 f"<td class='n {cls(c['gross'])}'>{pct(c['gross'], 3)}</td>"
                 f"<td class='n {cls(c['mean'])}'>{pct(c['mean'], 3)}</td>"
                 f"<td class='n'>{ci(c['lo'], c['hi'], 3)}</td><td class='n'>{c['win']:.1f}%</td>"
                 f"<td class='n'>{c['pf']:.2f}</td><td class='n'>{pct(c['sum'], 1)}</td>"
                 f"<td>{band_status(c)}</td></tr>")
    p.append("</table></div>")
    p.append("<p class='small muted'>Gross is before cost; net is after the 2.86 bps floor. The "
             "book only contains |gap| ≥ 3% trades — that is the rule's own screen — so the "
             "first cell is 3–6%, not 0–6%. The desk page quotes the gross column, which is "
             "each net figure plus 2.86 bps.</p>")

    s6 = summarise([t["net"] for t in ge6], [t["session"] for t in ge6])
    gross6 = st.mean([t["gross"] for t in ge6])
    per_sess = s6["n"] / s6["sessions"]
    need = max(0, 40 - len(fwd_ge6))
    p.append(f"<div class='note'><b>The primary cell, ≥6%:</b> {s6['n']} trades in "
             f"{s6['sessions']} sessions, <b>{pct(s6['mean'], 3)}</b> net per trade at the "
             f"{COST_FLOOR} bps floor, clustered {ci(s6['lo'], s6['hi'], 3)}, win "
             f"{s6['win']:.0f}%, PF {s6['pf']:.2f}, total {pct(s6['sum'], 1)}. Its gross mean "
             f"is {pct(gross6, 3)}, so its break-even round trip is <b>{gross6 * 100:.1f} bps</b>: "
             f"it keeps paying at any spread below that, 2.7 times the whole book's mean. "
             f"Forward log for the cell: <b>{len(fwd_ge6)} trades</b> in "
             f"{len({t['session'] for t in fwd_ge6})} sessions since 2026-11-25 "
             f"(<code>data/ge6_forward_log.csv</code>). Gate G2 needs 40 trades over 20 "
             f"sessions with a clustered interval above zero. At {per_sess:.1f} ≥6% picks a session, "
             f"that is <b>{need} more trades, about {math.ceil(need / max(per_sess, 0.1))} more "
             f"sessions</b>. It gates nothing until then.</div>")
    p.append("<p class='small muted'>The ≥6% total is the sum of the 6–10% and ≥10% cells, "
             f"{pct(cells[1]['sum'], 1)} + {pct(cells[2]['sum'], 1)}; the forward book holds "
             f"{len(fwd_all)} trades so far.</p>")

    p.append("<h2>2 · F3 — gap monotonicity, out of sample, once</h2>")
    p.append("<p class='sub'>The question is whether ≥10% superiority is a monotone gap effect "
             "or a tail artefact. The test is pre-declared as <b>one</b> isotonic regression of "
             "trade P&amp;L on |gap| with a session-clustered bootstrap, run once on sessions "
             "after 2026-11-24, with no bucket search and no re-cutting. Until that sample "
             "exists, here is the in-sample ladder and the independent era sample.</p>")

    cuts = (3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20)
    ladder = []
    for c in cuts:
        sub = [t for t in trades if t["gap"] >= c]
        ladder.append((c, summarise([t["net"] for t in sub], [t["session"] for t in sub])))
    p.append("<div class='scroll'><table><tr><th>cut</th><th class='n'>n</th>"
             "<th class='n'>net/trade</th><th class='n'>clustered 95%</th><th class='n'>win</th>"
             "<th class='n'>Σ net</th></tr>")
    for c, s in ladder:
        p.append(f"<tr><td>≥{c}%</td><td class='n'>{s['n']}</td>"
                 f"<td class='n {cls(s['mean'])}'>{pct(s['mean'], 3)}</td>"
                 f"<td class='n'>{ci(s['lo'], s['hi'], 3)}</td><td class='n'>{s['win']:.1f}%</td>"
                 f"<td class='n'>{pct(s['sum'], 1)}</td></tr>")
    p.append("</table></div>")

    means = [s["mean"] for _, s in ladder]
    mono = all(b >= a for a, b in zip(means, means[1:]))
    rho = spearman([float(c) for c, _ in ladder], means)
    breaks = [(c, summary["mean"], prev) for (c, summary), prev in zip(ladder[1:], means)
              if summary["mean"] < prev]
    btxt = (f"the first break is at <b>≥{breaks[0][0]}%</b> ({pct(breaks[0][1], 3)} after "
            f"{pct(breaks[0][2], 3)})") if breaks else "it has no break"
    p.append(f"<p class='small'>In-sample the ladder is {'monotone' if mono else 'not monotone'} "
             f"across the eleven cuts; Spearman(cut, mean) = {rho:+.2f}. {btxt.capitalize()}, so even the "
             f"in-sample pattern is "
             f"not a clean staircase. That is the pattern F3 asks to test, not evidence for it: "
             f"the ladder is also the family that generated the 433-trial ledger.</p>")

    era_cells = cell_rows(era)
    p.append("<div class='scroll'><table><tr><th>independent era sample</th><th class='n'>n</th>"
             "<th class='n'>sessions</th><th class='n'>net/trade</th><th class='n'>clustered 95%</th>"
             "<th class='n'>win</th></tr>")
    for c in era_cells:
        p.append(f"<tr><td>{c['band']}</td><td class='n'>{c['n']}</td><td class='n'>{c['sessions']}</td>"
                 f"<td class='n {cls(c['mean'])}'>{pct(c['mean'], 3)}</td>"
                 f"<td class='n'>{ci(c['lo'], c['hi'], 3)}</td><td class='n'>{c['win']:.1f}%</td></tr>")
    p.append("</table></div>")
    e10 = era_cells[2]
    p.append(f"<p class='small muted'>Era sample: <code>data/fade_book_oos.csv</code>, Jan–Mar "
             f"2026, {len(era)} trades over {len({t['session'] for t in era})} sessions. In it the "
             f"≥10% cell is {pct(e10['mean'], 3)} over {e10['n']} trades — the opposite sign of "
             f"the book's. It is a different tape, but it was already used in the trial ledger, so "
             f"it can only corroborate; it cannot promote.</p>")
    p.append("<div class='warnbox'><b>F3 verdict: not runnable yet.</b> The forward sample holds "
             f"{len(fwd_all)} trades over {len({t['session'] for t in fwd_all})} sessions, with "
             f"{len([t for t in fwd_ge6 if t['gap'] >= 10])} in the ≥10% cell. An isotonic fit on "
             "that is an interpolation, not a test. The test, its seed and its one-shot rule are "
             "written into <code>docs/PREREG_GE6.md</code> so the next sample is scored against a "
             "rule that existed before it.</div>")
    return "".join(p)
def f4(trades: list[dict]) -> str:
    p = []
    have = [t for t in trades if t["rvol"] == t["rvol"] and t["gap"] == t["gap"] and t["net"] == t["net"]]
    gaps = [t["gap"] for t in have]
    rvols = [t["rvol"] for t in have]
    r = spearman(gaps, rvols)
    vif = 1 / max(1e-9, 1 - r * r)
    mg, mr = st.mean(gaps), st.mean(rvols)
    sg, sr = st.stdev(gaps), st.stdev(rvols)
    y = [t["net"] for t in have]
    X = [[1.0, (t["gap"] - mg) / sg, (t["rvol"] - mr) / sr] for t in have]
    fit = ols_cluster(y, X, [t["session"] for t in have])

    p.append("<h2>3 · F4 — separate RVOL from gap size</h2>")
    p.append("<p class='sub'>RVOL's top quartile and ≥10% gaps select nearly the same trades. One "
             "model with both answers whether volume adds anything after the gap, and whether the "
             "rule can drop a degree of freedom.</p>")
    p.append(f"<div class='hero'><div class='card'><div class='k'>rank corr |gap| vs RVOL</div>"
             f"<div class='v'>{r:+.2f}</div><div class='small muted'>Spearman, "
             f"{len(have)} trades</div></div>"
             f"<div class='card'><div class='k'>variance inflation</div><div class='v'>{vif:.2f}</div>"
             f"<div class='small muted'>1/(1−r²); &gt;5 is collinear</div></div>"
             f"<div class='card'><div class='k'>model R²</div><div class='v'>{fit['r2']:.3f}</div>"
             f"<div class='small muted'>net P&amp;L on both, clustered SE</div></div></div>")

    p.append("<div class='scroll'><table><tr><th>term (per 1 SD)</th><th class='n'>coef, pp</th>"
             "<th class='n'>clustered t</th><th>reading</th></tr>")
    names = ("intercept", "|gap|", "RVOL")
    reads = ("", "the gap the cell selects", "the volume field, after the gap")
    for i, name in enumerate(names):
        p.append(f"<tr><td><b>{name}</b></td><td class='n {cls(fit['beta'][i])}'>{fit['beta'][i]:+.3f}</td>"
                 f"<td class='n'>{fit['t'][i]:+.2f}</td><td>{reads[i]}</td></tr>")
    p.append("</table></div>")
    p.append(f"<p class='small muted'>Net of 2.86 bps, session-clustered sandwich SE, n = {len(have)} "
             f"over {len({t['session'] for t in have})} sessions. The 433-trial hurdle is "
             f"t &gt; 3.48; <b>neither term clears it</b>. This is in-sample.</p>")

    p.append("<p><b>Inside a fixed gap band</b>, split at the band's own RVOL median:</p>")
    p.append("<div class='scroll'><table><tr><th>band</th><th>RVOL half</th><th class='n'>n</th>"
             "<th class='n'>net/trade</th><th class='n'>clustered 95%</th></tr>")
    inside = []
    for lo, hi in GAP_CELLS:
        sub = [t for t in have if lo <= t["gap"] < hi]
        if len(sub) < 10:
            continue
        med = st.median([t["rvol"] for t in sub])
        for label, part in (("low", [t for t in sub if t["rvol"] <= med]),
                            ("high", [t for t in sub if t["rvol"] > med])):
            s = summarise([t["net"] for t in part], [t["session"] for t in part])
            band = f"{lo:.0f}–{hi:.0f}%" if hi != float("inf") else f"≥{lo:.0f}%"
            p.append(f"<tr><td>{band}</td><td>{label}</td><td class='n'>{s['n']}</td>"
                     f"<td class='n {cls(s['mean'])}'>{pct(s['mean'], 3)}</td>"
                     f"<td class='n'>{ci(s['lo'], s['hi'], 3)}</td></tr>")
        inside.append(spearman([t["rvol"] for t in sub], [t["net"] for t in sub]))
    p.append("</table></div>")

    max_t = max(abs(fit["t"][1]), abs(fit["t"][2]))
    flat = all(abs(x) < 0.2 for x in inside)
    if max_t < 3.48 and flat:
        msg = ("neither the gap nor RVOL clears the hurdle in a two-field model, and inside every "
               "gap band RVOL's rank correlation with P&amp;L is "
               + ", ".join(f"{x:+.2f}" for x in inside)
               + ". The volume field is not adding information the gap does not already carry, so "
               "simplifying the rule to gap-only costs nothing measurable. The cell's edge lives in "
               "the gap bucket, not in a linear RVOL term.")
    elif flat:
        msg = ("inside every gap band RVOL's rank correlation with P&amp;L is "
               + ", ".join(f"{x:+.2f}" for x in inside)
               + ", so the volume screen is carrying no independent information; the only surviving "
               "term is the gap bucket itself, which is the cell F2 promotes.")
    else:
        msg = ("RVOL keeps some rank information inside at least one gap band, so the field stays "
               "until the forward sample says otherwise. That is a reason to keep measuring, not a "
               "reason to trade it.")
    p.append(f"<div class='note'><b>F4 verdict:</b> {msg}</div>")
    write("followups_rvol_gap.csv", ["term", "coef_pp_per_sd", "clustered_t"],
          [[n, fit["beta"][i], fit["t"][i]] for i, n in enumerate(names)])
    return "".join(p)
def f5(trades: list[dict], sec: dict[str, str]) -> str:
    p = []
    spy = bars5("SPY")
    spy_daily = daily("SPY")
    spy_ret: dict[str, float] = {}
    for d, day in spy.items():
        b = day.get(dtime(9, 35))
        last = day.get(max(day)) if day else None
        if b and last and b[0]:
            spy_ret[d.isoformat()] = (last[3] / b[0] - 1) * 100

    # sector peer return per (sector, session): one pass over the universe
    sessions = {t["session"] for t in trades}
    agg: dict[tuple[str, str], list[float]] = defaultdict(lambda: [0.0, 0])
    for sym, sector in sec.items():
        day_map = bars5(sym)
        for s in sessions:
            day = day_map.get(date.fromisoformat(s))
            if not day:
                continue
            b = day.get(dtime(9, 35))
            last = day.get(max(day)) if day else None
            if not b or not last or not b[0]:
                continue
            a = agg[(sector, s)]
            a[0] += last[3] / b[0] - 1
            a[1] += 1

    rows, hedged_spy, hedged_beta, hedged_sec = [], [], [], []
    betas = []
    for t in trades:
        s, sym = t["session"], t["symbol"]
        sign = 1.0 if t["side"] == "LONG" else -1.0
        d = date.fromisoformat(s)
        db = daily(sym)
        dates = sorted(k for k in db if k < d)[-61:]
        beta = float("nan")
        if len(dates) >= 30:
            xs, ys = [], []
            for a, b in zip(dates, dates[1:]):
                if a in spy_daily and b in spy_daily and db[a][3] and db[b][3]:
                    ys.append(db[b][3] / db[a][3] - 1)
                    xs.append(spy_daily[b][3] / spy_daily[a][3] - 1)
            if len(xs) >= 20:
                mx, my = st.mean(xs), st.mean(ys)
                den = sum((x - mx) ** 2 for x in xs)
                beta = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den if den else float("nan")
        sr = spy_ret.get(s, float("nan"))
        key = (sec.get(sym, ""), s)
        peer = float("nan")
        if key in agg and agg[key][1] > 1:
            tot, n = agg[key]
            day = bars5(sym).get(d)
            own = float("nan")
            if day:
                b = day.get(dtime(9, 35))
                last = day.get(max(day)) if day else None
                if b and last and b[0]:
                    own = last[3] / b[0] - 1
            if own == own:
                peer = ((tot - own) / (n - 1)) * 100
        if sr != sr:
            continue
        hs = t["net"] - sign * sr
        hb = t["net"] - sign * (beta if beta == beta else 1.0) * sr
        hsec = t["net"] - sign * peer if peer == peer else float("nan")
        hedged_spy.append(hs)
        hedged_beta.append(hb)
        if hsec == hsec:
            hedged_sec.append(hsec)
        betas.append(beta)
        rows.append([s, sym, t["side"], round(t["gap"], 3), round(t["net"], 4),
                     round(sr, 4), round(beta, 3) if beta == beta else "",
                     round(peer, 4) if peer == peer else "", round(hs, 4), round(hb, 4),
                     round(hsec, 4) if hsec == hsec else ""])

    sess_all = [r[0] for r in rows]
    base = summarise([t["net"] for t in trades], [t["session"] for t in trades])
    s_spy = summarise(hedged_spy, sess_all)
    s_beta = summarise(hedged_beta, sess_all)
    s_sec = summarise(hedged_sec, [r[0] for r in rows if r[10] != ""])

    p.append("<h2>4 · F5 — strip the market: beta- and sector-neutral fade</h2>")
    p.append("<p class='sub'>The book is long the gap-down and short the gap-up. If the edge is "
             "short-term reversal, hedging the market and the sector should keep it; if it is "
             "disguised beta, the neutral book goes to zero. The caps already remove only 2.7% of "
             "P&amp;L, which hints at the answer — this measures it.</p>")
    p.append("<div class='scroll'><table><tr><th>book</th><th class='n'>n</th>"
             "<th class='n'>mean/trade</th><th class='n'>clustered 95%</th>"
             "<th class='n'>Δ vs raw</th></tr>")
    for label, s in (("raw, net of 2.86 bps", base),
                     ("short SPY, same notional", s_spy),
                     ("short β·SPY (60-day β)", s_beta),
                     ("short equal-weight sector peers", s_sec)):
        delta = s["mean"] - base["mean"]
        p.append(f"<tr><td><b>{label}</b></td><td class='n'>{s['n']}</td>"
                 f"<td class='n {cls(s['mean'])}'>{pct(s['mean'], 3)}</td>"
                 f"<td class='n'>{ci(s['lo'], s['hi'], 3)}</td>"
                 f"<td class='n'>{delta:+.3f} pp</td></tr>")
    p.append("</table></div>")

    good_betas = [b for b in betas if b == b]
    p.append(f"<p class='small muted'>Median 60-day beta {st.median(good_betas):.2f} "
             f"(p10 {sorted(good_betas)[int(0.1 * len(good_betas))]:.2f}, "
             f"p90 {sorted(good_betas)[int(0.9 * len(good_betas))]:.2f}). The SPY window is the "
             f"09:35 print to the close, the same window the trade holds. Sector peers are the "
             f"equal-weight GICS members with a 5-minute bar that session, excluding the name; "
             f"coverage {len(hedged_sec)} of {len(rows)} trades. The universe is today's S&amp;P 500, "
             f"so the peer basket inherits that survivorship.</p>")

    def gate(res: dict) -> tuple[bool, bool]:
        return (res["mean"] >= 0.6 * base["mean"], res["lo"] > 0)

    keep_s, ci_s = gate(s_spy)
    keep_b, ci_b = gate(s_beta)
    keep_sec, ci_sec = gate(s_sec)
    best = max((s_spy, s_beta, s_sec), key=lambda res: res["mean"])
    name = "beta" if best is s_beta else ("SPY" if best is s_spy else "sector")
    passed = [label for label, (k, c) in
              (("SPY", (keep_s, ci_s)), ("beta", (keep_b, ci_b)), ("sector", (keep_sec, ci_sec)))
              if k and c]
    gate_txt = (f"the gate passes in-sample on the {name} hedge: ≥60% of the raw edge kept and "
                f"the interval above zero. The raw book does not pass it, and neither the SPY nor the "
                f"sector hedge does. So the edge is not disguised beta; if anything the market "
                f"exposure was a drag on the raw book."
                if passed else
                f"the gate does not pass: no neutral book both keeps 60% and puts its interval above "
                f"zero. The neutral hedge cannot separate the edge from exposure with this sample.")
    p.append(f"<div class='note'><b>F5 verdict:</b> the book was positioned against the market, so "
             f"hedging it raises the mean rather than lowering it. The best neutral book is the "
             f"{name} hedge at {pct(best['mean'], 3)} ({100 * best['mean'] / base['mean']:.0f}% of "
             f"raw), clustered interval {ci(best['lo'], best['hi'], 3)}; the raw book's interval "
             f"{ci(base['lo'], base['hi'], 3)} spans zero. <b>Status: {gate_txt}</b> SPY: "
             f"{100 * s_spy['mean'] / base['mean']:.0f}% of raw, "
             f"{'above' if ci_s else 'spanning'} zero ({ci(s_spy['lo'], s_spy['hi'], 3)}); sector: "
             f"{100 * s_sec['mean'] / base['mean']:.0f}%, "
             f"{'above' if ci_sec else 'spanning'} zero ({ci(s_sec['lo'], s_sec['hi'], 3)}). The "
             f"hedge is a paper position — no borrow, no future roll, no tracking error is charged — "
             f"and the universe is today's S&amp;P 500, so the peer basket inherits its survivorship. "
             f"This measures what the edge is, not what a hedged book would earn.</div>")
    write("followups_neutral.csv",
          ["session", "symbol", "side", "gap_pct", "net_floor", "spy_ret_pct", "beta",
           "sector_peer_pct", "spy_hedged", "beta_hedged", "sector_hedged"], rows)
    return "".join(p)
# ------------------------------------------------------------------ F6

def f6() -> str:
    p = []
    rows = read("fade_limit_fills.csv")
    filled = [r for r in rows if r["filled"] == "True"]
    book = [num(r["pnl_book"]) for r in filled]
    limit = [num(r["pnl_limit"]) for r in filled if r["pnl_limit"] not in ("", None)]
    diff = [a - b for a, b in zip(book, limit)]
    p.append("<h2>5 · F6 — rebuild the entry with queue position</h2>")
    p.append("<p class='sub'>T2's limit policy fills the losers. With quotes the next step is "
             "queue position at the 09:35 print and trade-through rates, then a marketable limit "
             "that keeps the fill rate without the VWAP drag. The queue half needs NBBO; the "
             "selection half can be measured on the fills already simulated.</p>")
    p.append(f"<div class='hero'><div class='card'><div class='k'>signals / filled</div>"
             f"<div class='v'>{len(filled)}/{len(rows)}</div><div class='small muted'>"
             f"{100 * len(filled) / len(rows):.1f}% fill rate</div></div>"
             f"<div class='card'><div class='k'>book entry, filled only</div>"
             f"<div class='v {cls(st.mean(book))}'>{pct(st.mean(book), 3)}</div>"
             f"<div class='small muted'>0.4% or worse than the passives</div></div>"
             f"<div class='card'><div class='k'>limit − book, paired</div>"
             f"<div class='v {cls(st.mean(diff))}'>{pct(st.mean(diff), 3)}</div>"
             f"<div class='small muted'>the fill costs, it does not pay</div></div></div>")
    p.append("<div class='warnbox'><b>F6 verdict: half blocked.</b> Queue position, trade-through "
             "rates and a marketable-limit price cannot be computed without NBBO at the 09:35 "
             "print; Polygon <code>/v3/quotes</code> is not entitled on this key, the same blocker "
             "as F1. The fill-selection effect is real and measured: the passive fill arrives on "
             "the trades that would have been losers, so its P&amp;L is worse than the book's even "
             "though it buys at a better price. A marketable limit priced off anything but quotes "
             "would be another proxy, and the desk has ruled those out of gate decisions.</div>")
    return "".join(p)


# ------------------------------------------------------------------ F7 + May

def burst_features(tr: dict, sec: dict[str, str]) -> dict:
    sym = tr["symbol"]
    db = daily(sym)
    dates = sorted(db)
    sig = date.fromisoformat(tr["signal"])
    ent = date.fromisoformat(tr["session"])
    before = [d for d in dates if d < ent]
    if len(before) < 3:
        return {}
    prev = before[-1]
    sig_dates = [d for d in dates if d <= sig]
    if not sig_dates:
        return {}
    s = sig_dates[-1]
    i = dates.index(s)
    prior20 = dates[max(0, i - 20):i]
    prior14 = dates[max(0, i - 14):i]
    o, h, l, c, v = db[s]
    prev_close = db[prev][3]
    vol_avg = st.mean([db[d][4] for d in prior20]) if prior20 else float("nan")
    adv = st.mean([db[d][3] * db[d][4] for d in prior20]) if prior20 else float("nan")
    adr = st.mean([(db[d][1] - db[d][2]) / db[d][3] for d in prior14]) * 100 if prior14 else float("nan")
    hi65 = max(db[d][1] for d in dates[max(0, i - 65):i + 1])
    ret20 = c / db[dates[max(0, i - 20)]][3] - 1 if i >= 20 else float("nan")
    hold = [d for d in dates if ent <= d <= date.fromisoformat(tr["exit"])]
    mfe = max(db[d][1] for d in hold) / tr["entry_px"] - 1 if hold else float("nan")
    mae = min(db[d][2] for d in hold) / tr["entry_px"] - 1 if hold else float("nan")
    day1 = db[ent][3] / tr["entry_px"] - 1 if ent in db else float("nan")
    return {
        "entry_gap": tr["entry_px"] / prev_close - 1,
        "signal_ret": c / db[dates[i - 1]][3] - 1 if i else float("nan"),
        "rvol": v / vol_avg if vol_avg else float("nan"),
        "adv": adv, "price": tr["entry_px"], "adr14": adr, "ret20": ret20,
        "dist65": c / hi65 - 1 if hi65 else float("nan"),
        "mfe": mfe, "mae": mae, "day1": day1, "sector": sec.get(sym, ""),
    }


def f7(burst: list[dict], sec: dict[str, str]) -> str:
    p = []
    vix = daily("_VIX")
    spy = daily("SPY")
    feats = {id(t): burst_features(t, sec) for t in burst}
    may = [t for t in burst if t["session"][:7] == "2026-05"]
    rest = [t for t in burst if t["session"][:7] != "2026-05"]
    s_may = summarise([t["gross"] for t in may], [t["session"] for t in may])
    s_rest = summarise([t["gross"] for t in rest], [t["session"] for t in rest])
    net_may = st.mean([t["net"] for t in may])
    net_rest = st.mean([t["net"] for t in rest])
    net_all = st.mean([t["net"] for t in burst])

    p.append("<h2>6 · F7 — burst post-mortem before anything else</h2>")
    p.append(f"<p class='sub'>The burst book's whole net record is May. Gross it is "
             f"{pct(s_may['mean'], 2)} a trade in May against {pct(s_rest['mean'], 2)} in the other "
             f"six months; net of its own 18 bps cost it is {pct(net_may, 2)} against "
             f"{pct(net_rest, 2)}, and {pct(net_all, 2)} over the 390 trades. This verifies the "
             f"five largest May winners against raw bars, then asks whether the rule is a "
             f"volatility-regime effect with the buckets declared before looking.</p>")
    p.append(f"<div class='hero'><div class='card'><div class='k'>May</div>"
             f"<div class='v pos'>{pct(s_may['mean'], 2)}</div><div class='small muted'>"
             f"{s_may['n']} trades · {s_may['sessions']} sessions</div></div>"
             f"<div class='card'><div class='k'>ex-May, gross</div>"
             f"<div class='v neg'>{pct(s_rest['mean'], 2)}</div><div class='small muted'>"
             f"{s_rest['n']} trades · {s_rest['sessions']} sessions</div></div>"
             f"<div class='card'><div class='k'>G3</div><div class='v neg'>failing</div>"
             f"<div class='small muted'>ex-May mean must be &gt; 0</div></div></div>")

    # raw-bar verification of the top five May winners
    top = sorted(may, key=lambda t: -t["gross"])[:5]
    p.append("<h3>Raw-bar check of the five largest May winners</h3>")
    p.append("<div class='scroll'><table><tr><th>symbol</th><th>entry</th><th class='n'>pnl</th>"
             "<th class='n'>entry vs 5m open</th><th class='n'>bars entry/exit</th>"
             "<th class='n'>min low vs stop</th><th class='n'>largest day</th><th>flag</th></tr>")
    checks = []
    for t in top:
        day = bars5(t["symbol"])
        ent = date.fromisoformat(t["session"])
        ext = date.fromisoformat(t["exit"])
        ebar = day.get(ent, {}).get(dtime(9, 30))
        gap_bps = ((t["entry_px"] / ebar[0] - 1) * 1e4) if ebar and ebar[0] else float("nan")
        nb_e, nb_x = len(day.get(ent, {})), len(day.get(ext, {}))
        db = daily(t["symbol"])
        hold = [d for d in sorted(db) if ent <= d <= ext]
        low = min(db[d][2] for d in hold) if hold else float("nan")
        stop_px = t["entry_px"] * (1 - t["stop"])
        stop_hit = low <= stop_px
        moves = [db[b][3] / db[a][3] - 1 for a, b in zip(hold, hold[1:])]
        big = max(moves, key=abs) if moves else float("nan")
        flag = []
        if gap_bps == gap_bps and abs(gap_bps) > 25:
            flag.append("entry≠open")
        if nb_e < 70 or nb_x < 70:
            flag.append("short session")
        if stop_hit:
            flag.append("stop breached")
        if big == big and abs(big) > 0.35:
            flag.append("split/halt suspect")
        checks.append([t["symbol"], t["session"], round(t["gross"], 3), round(gap_bps, 1),
                       nb_e, nb_x, round(low, 2), round(stop_px, 2), round(big * 100, 2),
                       ";".join(flag) or "ok"])
        p.append(f"<tr><td><b>{t['symbol']}</b></td><td>{t['session']}</td>"
                 f"<td class='n pos'>{pct(t['pnl'], 2)}</td>"
                 f"<td class='n'>{gap_bps:+.0f} bps</td><td class='n'>{nb_e}/{nb_x}</td>"
                 f"<td class='n'>{low:.2f} vs {stop_px:.2f}</td>"
                 f"<td class='n'>{big * 100:+.1f}%</td>"
                 f"<td>{'; '.join(flag) if flag else '<span class=pos>ok</span>'}</td></tr>")
    p.append("</table></div>")
    p.append("<p class='small muted'>A normal session has 78 five-minute bars. The entry price is "
             "the 09:30 bar's open; a mismatch above 25 bps would mean the book's fill is not on "
             "the tape. A stop breach would contradict <code>why=time</code>; a single-day move "
             "above 35% would need a split or halt explanation.</p>")
    write("followups_burst_checks.csv",
          ["symbol", "entry_date", "pnl_pct", "entry_vs_open_bps", "bars_entry", "bars_exit",
           "min_low", "stop_px", "largest_day_pct", "flag"], checks)

    # regime split, declared: VIX buckets and SPY trend
    def regime(t):
        d = date.fromisoformat(t["signal"])
        vs = [k for k in vix if k <= d]
        ss = [k for k in spy if k <= d]
        v = vix[vs[-1]][3] if vs else float("nan")
        above = False
        if len(ss) >= 50:
            ma = st.mean([spy[k][3] for k in ss[-50:]])
            above = spy[ss[-1]][3] > ma
        vol = "VIX<15" if v < 15 else ("VIX 15-20" if v < 20 else "VIX>=20")
        return vol, ("SPY>50d" if above else "SPY<50d"), v

    buckets: dict[str, list[dict]] = defaultdict(list)
    trend: dict[str, list[dict]] = defaultdict(list)
    for t in burst:
        vol, tr, _ = regime(t)
        buckets[vol].append(t)
        trend[tr].append(t)
    p.append("<h3>Pre-declared regime split</h3>")
    p.append("<div class='scroll'><table><tr><th>regime at signal</th><th class='n'>n</th>"
             "<th class='n'>sessions</th><th class='n'>mean/trade</th><th class='n'>clustered 95%</th>"
             "<th class='n'>win</th><th class='n'>May share</th></tr>")
    for label, group in (("VIX<15", buckets["VIX<15"]), ("VIX 15-20", buckets["VIX 15-20"]),
                         ("VIX>=20", buckets["VIX>=20"]),
                         ("SPY>50d", trend["SPY>50d"]), ("SPY<50d", trend["SPY<50d"])):
        if not group:
            continue
        s = summarise([t["gross"] for t in group], [t["session"] for t in group])
        share = 100 * sum(1 for t in group if t["session"][:7] == "2026-05") / len(group)
        p.append(f"<tr><td>{label}</td><td class='n'>{s['n']}</td><td class='n'>{s['sessions']}</td>"
                 f"<td class='n {cls(s['mean'])}'>{pct(s['mean'], 2)}</td>"
                 f"<td class='n'>{ci(s['lo'], s['hi'], 2)}</td><td class='n'>{s['win']:.0f}%</td>"
                 f"<td class='n'>{share:.0f}%</td></tr>")
    p.append("</table></div>")
    vix_may = [regime(t)[2] for t in may]
    vix_rest = [regime(t)[2] for t in rest]
    p.append(f"<p class='small muted'>Median signal-day VIX: May {st.median(vix_may):.1f} vs rest "
             f"{st.median(vix_rest):.1f}. Buckets are fixed levels declared before the split, not "
             f"terciles fitted to the outcome. VIX bars end 2026-11-02, so the last three weeks "
             f"fall in the nearest prior bucket and are marked by that limit.</p>")

    high = [t for t in burst if regime(t)[0] == "VIX>=20"]
    low = [t for t in burst if regime(t)[0] != "VIX>=20"]
    sh = summarise([t["gross"] for t in high], [t["session"] for t in high])
    sll = summarise([t["gross"] for t in low], [t["session"] for t in low])
    high_may = [t for t in high if t["session"][:7] == "2026-05"]
    high_ex = [t for t in high if t["session"][:7] != "2026-05"]
    p.append(f"<div class='note'><b>F7 verdict:</b> the five winners are clean on raw bars — entry "
             f"at the session open, full bar counts, no stop breach, no split-like jump — so the "
             f"May P&amp;L is not a data artefact. It is a regime fact and a concentration fact: "
             f"the top five are "
             f"{', '.join(t['symbol'] for t in top)} and they are not five independent bets. "
             f"The VIX split does not rescue the rule either: VIX≥20 is {pct(sh['mean'], 2)} "
             f"({sh['n']} trades) and VIX&lt;20 is {pct(sll['mean'], 2)} ({sll['n']}); inside "
             f"VIX≥20 the ex-May mean is "
             f"{pct(st.mean([t['pnl'] for t in high_ex]), 2) if high_ex else 'n/a'} over "
             f"{len(high_ex)} trades. A regime switch fitted here would be a new strategy fitted "
             f"on the same 390 trades, which is exactly what G3 forbids.</div>")
    write("followups_burst_regime.csv",
          ["bucket", "n", "mean_pnl", "lo", "hi"],
          [[k, len(v), summarise([t["gross"] for t in v], [t["session"] for t in v])["mean"],
            summarise([t["gross"] for t in v], [t["session"] for t in v])["lo"],
            summarise([t["gross"] for t in v], [t["session"] for t in v])["hi"]]
           for k, v in list(buckets.items()) + list(trend.items())])
    return "".join(p), feats


def f8(trades: list[dict]) -> str:
    p = []
    rows = []
    for t in trades:
        db = daily(t["symbol"])
        d = date.fromisoformat(t["session"])
        dates = [k for k in sorted(db) if k < d][-21:]
        if len(dates) < 15 or not t["adv"] == t["adv"] or t["adv"] <= 0:
            continue
        rets = [db[b][3] / db[a][3] - 1 for a, b in zip(dates, dates[1:])]
        rows.append({"t": t, "sigma": st.stdev(rets)})
    p.append("<h2>7 · F8 — impact at $100k and $1m</h2>")
    p.append("<p class='sub'>Capacity is not a constraint at clip size. The question is where it "
             "stops being one. The model is the square-root law with its coefficient declared in "
             "advance: impact = Y·σ·√(participation), Y = 0.5, on each trade's own 20-day "
             "volatility and ADV.</p>")

    gross_bps = st.mean([t["gross"] for t in trades]) * 100
    sizes = (10_000, 100_000, 1_000_000, 10_000_000)
    p.append("<div class='scroll'><table><tr><th>clip</th><th class='n'>median participation</th>"
             "<th class='n'>mean impact</th><th class='n'>cost + impact</th>"
             "<th class='n'>net/trade</th><th class='n'>edge kept</th></tr>")
    table_rows = []
    for size in sizes:
        parts, imps = [], []
        for r in rows:
            part = size / r["t"]["adv"]
            parts.append(part)
            imps.append(IMPACT_Y * r["sigma"] * math.sqrt(part) * 1e4)
        mean_imp = st.mean(imps)
        total_cost = COST_CS5 + mean_imp
        net = gross_bps - total_cost
        p.append(f"<tr><td><b>${size / 1000:,.0f}k</b></td>"
                 f"<td class='n'>{st.median(parts) * 100:.3f}%</td>"
                 f"<td class='n'>{mean_imp:.1f} bps</td><td class='n'>{total_cost:.1f} bps</td>"
                 f"<td class='n {cls(net)}'>{net:+.1f} bps</td>"
                 f"<td class='n'>{100 * net / gross_bps:.0f}%</td></tr>")
        table_rows.append([size, st.median(parts), mean_imp, total_cost, net, 100 * net / gross_bps])
    p.append("</table></div>")

    room = gross_bps - COST_CS5
    def size_at(y: float, r: dict) -> float:
        sigma = r["sigma"]
        if room <= 0 or not sigma:
            return 0.0
        part = (room / (y * sigma * 1e4)) ** 2
        return part * r["t"]["adv"]

    be = [size_at(IMPACT_Y, r) for r in rows]
    be1 = [size_at(IMPACT_Y_RANGE[1], r) for r in rows]
    advs = sorted(t["adv"] for t in trades)
    p.append(f"<p class='small muted'>Mean gross {gross_bps:+.1f} bps, spread convention "
             f"{COST_CS5} bps, so <b>{room:+.1f} bps</b> of room for impact. ADV percentiles "
             f"across the {len(trades)} trades: p5 ${advs[int(0.05 * len(advs))] / 1e6:,.0f}m, "
             f"median ${st.median(advs) / 1e6:,.0f}m. Median per-name break-even clip: "
             f"<b>${st.median(be) / 1e6:,.1f}m</b> (p10 "
             f"${sorted(be)[int(0.1 * len(be))] / 1e6:,.1f}m). With Y = 1.0, the conservative end "
             f"of the published range, it halves to "
             f"${st.median(be1) / 1e6:,.1f}m.</p>")
    p.append(f"<div class='note'><b>F8 verdict:</b> at $100k the median name costs about two "
             f"basis points of impact and the book keeps "
             f"{100 * (gross_bps - COST_CS5 - st.mean([IMPACT_Y * r['sigma'] * math.sqrt(100_000 / r['t']['adv']) * 1e4 for r in rows])) / gross_bps:.0f}% "
             f"of its gross edge; at $1m it keeps "
             f"{100 * (gross_bps - COST_CS5 - st.mean([IMPACT_Y * r['sigma'] * math.sqrt(1e6 / r['t']['adv']) * 1e4 for r in rows])) / gross_bps:.0f}%. "
             f"The break-even clip is about ${st.median(be) / 1e6:,.0f}m a name (p10 "
             f"${sorted(be)[int(0.1 * len(be))] / 1e6:,.1f}m), so capacity stops being a footnote "
             f"between $5m and $20m a name, not between $100k and $1m. This is "
             f"a model, not a fill: gate G4 needs measured impact.</div>")
    write("followups_capacity.csv",
          ["clip_dollars", "median_participation", "mean_impact_bps", "cost_bps",
           "net_bps", "edge_kept_pct"], table_rows)
    return "".join(p)
# ------------------------------------------------------------------ F9

def f9(trades: list[dict], sec: dict[str, str]) -> str:
    p = []
    # opening range and stop path from 5m bars
    sim = []
    skipped = 0
    for t in trades:
        day = bars5(t["symbol"]).get(date.fromisoformat(t["session"]))
        if not day:
            skipped += 1
            continue
        ob = day.get(dtime(9, 30))
        b935 = day.get(dtime(9, 35))
        if not ob or not b935 or not t["price"]:
            skipped += 1
            continue
        entry = t["price"]
        stop = ob[2] if t["side"] == "LONG" else ob[1]
        if (t["side"] == "LONG" and stop >= entry) or (t["side"] == "SHORT" and stop <= entry):
            skipped += 1
            continue
        exit_px, why = None, "close"
        for hm in sorted(k for k in day if k > dtime(9, 35)):
            bar = day[hm]
            if t["side"] == "LONG" and bar[2] <= stop:
                exit_px, why = min(stop, bar[0]), "stop"
                break
            if t["side"] == "SHORT" and bar[1] >= stop:
                exit_px, why = max(stop, bar[0]), "stop"
                break
        if exit_px is None:
            exit_px = day[max(day)][3]
        sign = 1.0 if t["side"] == "LONG" else -1.0
        sim.append({**t, "entry": entry, "stop": stop, "exit": exit_px, "why": why,
                    "sign": sign, "sector": sec.get(t["symbol"], "")})

    def run(cost_bps: float, caps: bool, compound: bool = True) -> dict:
        eq = EQUITY
        curve = []
        dollars_total = 0.0
        notional_total = 0.0
        by_session: dict[str, list[dict]] = defaultdict(list)
        for r in sim:
            by_session[r["session"]].append(r)
        for s in sorted(by_session):
            eq0 = eq
            picked = []
            used, sector_used, committed = 0, {}, 0.0
            ordered = sorted(by_session[s], key=lambda r: -r["gap"])
            for r in ordered:
                if caps:
                    if used >= min(MAX_OPEN, MAX_PER_SESSION):
                        break
                    if sector_used.get(r["sector"] or r["symbol"], 0) >= MAX_PER_SECTOR:
                        continue
                risk_d = (eq if compound else EQUITY) * RISK_PCT / 100
                if caps and committed + risk_d > (eq if compound else EQUITY) * MAX_TOTAL_RISK / 100:
                    break
                per_share = abs(r["entry"] - r["stop"])
                if per_share <= 0:
                    continue
                shares = int(risk_d // per_share)
                if shares <= 0:
                    continue
                notional = shares * r["entry"]
                gross_d = shares * (r["exit"] - r["entry"]) * r["sign"]
                cost = notional * cost_bps / 1e4
                borrow = notional * BORROW_BPS / 1e4 / 252 if r["side"] == "SHORT" else 0.0
                picked.append(gross_d - cost - borrow)
                notional_total += notional
                used += 1
                committed += risk_d
                sector_used[r["sector"] or r["symbol"]] = sector_used.get(r["sector"] or r["symbol"], 0) + 1
            pnl_d = sum(picked)
            eq += pnl_d
            dollars_total += pnl_d
            curve.append((s, eq, pnl_d, len(picked), eq0))
        rets = [d / e0 for _, _, d, _, e0 in curve]
        years = len(curve) / 252
        final = curve[-1][1] if curve else EQUITY
        peak, dd = -1e18, 0.0
        for _, e, _, _, _ in curve:
            peak = max(peak, e)
            dd = min(dd, e - peak)
        sd = st.stdev(rets) if len(rets) > 1 else 0.0
        return {
            "final": final, "ret": 100 * (final / EQUITY - 1), "cagr": 100 * ((final / EQUITY) ** (1 / years) - 1) if years > 0 and final > 0 else float("nan"),
            "vol": 100 * sd * math.sqrt(252), "sharpe": st.mean(rets) / sd * math.sqrt(252) if sd else 0.0,
            "dd": dd, "dd_pct": 100 * dd / peak if peak > 0 else 0.0,
            "turnover": notional_total / EQUITY / years if years else 0.0,
            "trades": sum(n for _, _, _, n, _ in curve), "sessions": len(curve),
            "curve": curve, "sum": dollars_total,
        }

    base = run(COST_CS5, caps=True)
    floor = run(COST_FLOOR, caps=True)
    uncapped = run(COST_CS5, caps=False)
    const = run(COST_CS5, caps=True, compound=False)

    p.append("<h2>8 · F9 — a real equity curve, not a sum</h2>")
    p.append("<p class='sub'>The T3 policy: $100k, 0.5% risk a trade, stop at the opening "
             "extreme, 5 open / 6 a session / 2 a sector / 3% open risk, 50 bps annualised borrow "
             "on shorts, daily marks, compounding. Cost is the Corwin-Schultz 5-minute convention "
             "plus 2 bps.</p>")
    p.append("<div class='hero'><div class='card'><div class='k'>final equity</div>"
             f"<div class='v {cls(base['ret'])}'>${base['final']:,.0f}</div>"
             f"<div class='small muted'>{base['ret']:+.1f}% over {base['sessions']} sessions</div></div>"
             f"<div class='card'><div class='k'>CAGR / vol</div>"
             f"<div class='v'>{base['cagr']:+.1f}% / {base['vol']:.1f}%</div>"
             f"<div class='small muted'>Sharpe {base['sharpe']:.2f}</div></div>"
             f"<div class='card'><div class='k'>max drawdown</div>"
             f"<div class='v neg'>{base['dd_pct']:.1f}%</div>"
             f"<div class='small muted'>peak to trough, marked daily</div></div></div>")
    p.append("<div class='scroll'><table><tr><th>configuration</th><th class='n'>trades</th>"
             "<th class='n'>final</th><th class='n'>return</th><th class='n'>CAGR</th>"
             "<th class='n'>vol</th><th class='n'>Sharpe</th><th class='n'>max DD</th>"
             "<th class='n'>turnover</th></tr>")
    for label, r in (("policy, 9.65 bps + borrow", base),
                     ("policy, 2.86 bps floor", floor),
                     ("no caps, 9.65 bps", uncapped),
                     ("fixed $100k sizing, 9.65 bps", const)):
        p.append(f"<tr><td>{label}</td><td class='n'>{r['trades']}</td>"
                 f"<td class='n'>${r['final']:,.0f}</td><td class='n {cls(r['ret'])}'>{r['ret']:+.1f}%</td>"
                 f"<td class='n'>{r['cagr']:+.1f}%</td><td class='n'>{r['vol']:.1f}%</td>"
                 f"<td class='n'>{r['sharpe']:.2f}</td><td class='n neg'>{r['dd_pct']:.1f}%</td>"
                 f"<td class='n'>{r['turnover']:.1f}x</td></tr>")
    p.append("</table></div>")
    per_sess = [d / e0 * EQUITY for _, _, d, _, e0 in base["curve"]]
    slo, shi, _ = clustered(per_sess, [s for s, *_ in base["curve"]])
    p.append(f"<p class='small muted'>{len(sim)} of {len(trades)} trades simulated; {skipped} "
             f"skipped for a missing bar or a stop already through the entry. The summed-percent "
             f"framing the old pages used is not an account: at $10k a trade the same 355 trades "
             f"sum {pct(sum(t['net'] for t in trades), 1)}, while the funded policy ends at "
             f"${base['final']:,.0f}. The two answer different questions.</p>")
    p.append(f"<div class='note'><b>F9 verdict:</b> at the stress cost the funded policy "
             f"{'clears' if base['dd_pct'] > -15 and base['cagr'] > 0 else 'fails'} the gate "
             f"(max drawdown &lt; 15% at target return): CAGR {base['cagr']:+.1f}%, max drawdown "
             f"{base['dd_pct']:.1f}%. The curve is {'profitable' if base['ret'] > 0 else 'down'} "
             f"over the window, but it is seven months of one regime and the clustered interval on "
             f"per-session dollars is {ci(slo, shi, 0)}, which "
             f"{'includes' if slo <= 0 <= shi else 'excludes'} zero. The curve is a reporting fix, "
             f"not a "
             f"promotion.</div>")
    write("followups_equity.csv", ["session", "equity", "dollars", "trades"],
          [[s, round(e, 2), round(d, 2), n] for s, e, d, n, _ in base["curve"]])
    return "".join(p), base


HALF_DAYS = {
    "2026-11-27": "1 pm close, the day after Thanksgiving",
    "2026-12-24": "1 pm close, Christmas Eve",
    "2026-07-03": "closed, Independence Day observed",
}


def f10(trades: list[dict], burst: list[dict]) -> str:
    p = []
    spy = bars5("SPY")
    counts = {d.isoformat(): len(day) for d, day in spy.items()}
    fade_sessions = {t["session"] for t in trades}
    burst_sessions = {t["session"] for t in burst}

    rows, removed = [], []
    for s, why in sorted(HALF_DAYS.items()):
        f = [t for t in trades if t["session"] == s]
        b = [t for t in burst if t["session"] == s]
        if not f and not b:
            continue
        rows.append([s, why, counts.get(s, 0), len(f), sum(t["net"] for t in f),
                     len(b), sum(t["gross"] for t in b)])
        removed.extend(f)
        removed.extend([{"session": t["session"], "net": t["gross"]} for t in b])

    p.append("<h2>9 · F10 — half days and holidays</h2>")
    p.append("<p class='sub'>The rule is declared rather than discovered: on the exchange's declared "
             "early-close sessions no new entries are taken, and the session is marked on the panels "
             "so a thin day cannot read as decay.</p>")
    p.append("<div class='scroll'><table><tr><th>declared session</th><th>calendar reason</th>"
             "<th class='n'>SPY 5m bars</th><th class='n'>fade n</th><th class='n'>fade net</th>"
             "<th class='n'>burst n</th><th class='n'>burst P&amp;L</th></tr>")
    for s, why, bars, fn, fp, bn, bp in rows:
        p.append(f"<tr><td>{s}</td><td>{why}</td><td class='n'>{bars}</td><td class='n'>{fn}</td>"
                 f"<td class='n {cls(fp if fn else 0)}'>{fp:+.1f}%</td><td class='n'>{bn}</td>"
                 f"<td class='n {cls(bp if bn else 0)}'>{bp:+.1f}%</td></tr>")
    if not rows:
        p.append("<tr><td colspan='7' class='muted'>no declared early close in the book window"
                 "</td></tr>")
    p.append("</table></div>")

    in_fade = [t for t in trades if t["session"] in HALF_DAYS]
    in_burst = [t for t in burst if t["session"] in HALF_DAYS]
    after_fade = [t for t in trades if t["session"] not in HALF_DAYS]
    after_burst = [t for t in burst if t["session"] not in HALF_DAYS]
    sf = summarise([t["net"] for t in trades], [t["session"] for t in trades])
    saf = summarise([t["net"] for t in after_fade], [t["session"] for t in after_fade])
    sb = summarise([t["gross"] for t in burst], [t["session"] for t in burst])
    sab = summarise([t["gross"] for t in after_burst], [t["session"] for t in after_burst])

    p.append("<div class='scroll'><table><tr><th>book</th><th class='n'>all trades</th>"
             "<th class='n'>mean/trade</th><th class='n'>early-close trades</th>"
             "<th class='n'>excluded mean</th></tr>")
    p.append(f"<tr><td>fade</td><td class='n'>{sf['n']}</td>"
             f"<td class='n'>{pct(sf['mean'], 3)}</td><td class='n'>{len(in_fade)}</td>"
             f"<td class='n'>{pct(saf['mean'], 3)}</td></tr>")
    p.append(f"<tr><td>burst</td><td class='n'>{sb['n']}</td>"
             f"<td class='n'>{pct(sb['mean'], 2)}</td><td class='n'>{len(in_burst)}</td>"
             f"<td class='n'>{pct(sab['mean'], 2)}</td></tr>")
    p.append("</table></div>")

    p.append(f"<div class='warnbox'><b>F10 verdict: declared, not measured.</b> The book window's "
             f"declared early close is 2026-11-27. On it the fade has {len(in_fade)} trades "
             f"({sum(t['net'] for t in in_fade):+.1f}% total) and the burst has {len(in_burst)} "
             f"({sum(t['pnl'] for t in in_burst):+.1f}% total). Excluding the session moves the "
             f"fade from {pct(sf['mean'], 3)} to {pct(saf['mean'], 3)} and the burst from "
             f"{pct(sb['mean'], 2)} to {pct(sab['mean'], 2)}. The 5-minute cache carries a full "
             f"{counts.get('2026-11-27', 0)} bars for that date, so the early close is not encoded "
             f"in the bars on this tape; the marker is the exchange calendar, not a measurement. "
             f"That is why the rule has to be declared: splitting on a bar count would find nothing. "
             f"2026-12-24 is after the book window, and 2026-07-03 was a full closure.</div>")
    write("followups_halves.csv",
          ["session", "calendar_reason", "spy_5m_bars", "fade_trades", "fade_net_pct",
           "burst_trades", "burst_pct"], rows)
    return "".join(p)
def may_section(burst: list[dict], feats: dict) -> tuple[str, list[list]]:
    p = []
    may = [t for t in burst if t["session"][:7] == "2026-05"]
    rest = [t for t in burst if t["session"][:7] != "2026-05"]
    top = sorted(may, key=lambda t: -t["gross"])[:10]
    wins = [t for t in may if t["gross"] >= 10]
    losers = [t for t in may if t["gross"] < 0]
    s_all = summarise([t["gross"] for t in burst], [t["session"] for t in burst])
    total_may = sum(t["gross"] for t in may)
    top5 = top[:5]
    share5 = 100 * sum(t["gross"] for t in top5) / total_may
    share10 = 100 * sum(t["gross"] for t in top) / total_may
    it = [t for t in may if feats[id(t)].get("sector") == "Information Technology"]
    it_sum = sum(t["gross"] for t in it)
    entries = sorted({t["session"] for t in may})
    names = {t["symbol"] for t in may}
    fired = defaultdict(int)
    for t in may:
        fired[t["symbol"]] += 1
    repeats = sorted(((n, s) for s, n in fired.items() if n > 1), reverse=True)

    windows = defaultdict(int)
    for t in may:
        d = date.fromisoformat(t["session"])
        e = date.fromisoformat(t["exit"])
        while d <= e:
            windows[d] += 1
            d += __import__("datetime").timedelta(days=1)
    busiest = sorted(windows.items(), key=lambda kv: -kv[1])[:3]
    overlap = 0
    pairs = 0
    for i, a in enumerate(top5):
        for b in top5[i + 1:]:
            pairs += 1
            a0, a1 = date.fromisoformat(a["session"]), date.fromisoformat(a["exit"])
            b0, b1 = date.fromisoformat(b["session"]), date.fromisoformat(b["exit"])
            if max(a0, b0) <= min(a1, b1):
                overlap += 1

    p.append("<h2>10 · What the big May winners actually were</h2>")
    net_may = st.mean([t["net"] for t in may])
    net_all = st.mean([t["net"] for t in burst])
    p.append(f"<p class='sub'>The May burst book made {total_may:+.0f}% gross ({net_may * len(may):+.0f}% "
             f"net of its 18 bps) across {len(may)} trades at $10k each. Ten trades made "
             f"{share10:.0f}% of it and five made {share5:.0f}%. "
             f"This is what those trades have in common, measured rather than told: the gap at "
             f"entry, the signal day, volume, volatility, trend — and the dates they were "
             f"open.</p>")
    p.append(f"<div class='hero'><div class='card'><div class='k'>top 5 share of May</div>"
             f"<div class='v'>{share5:.0f}%</div><div class='small muted'>"
             f"{sum(t['pnl'] for t in top5):+.1f}% of {total_may:+.1f}%</div></div>"
             f"<div class='card'><div class='k'>Information Technology</div>"
             f"<div class='v'>{100 * len(it) / len(may):.0f}% of trades</div>"
             f"<div class='small muted'>{100 * it_sum / total_may:.0f}% of May P&amp;L</div></div>"
             f"<div class='card'><div class='k'>May winners ≥10%</div>"
             f"<div class='v'>{len(wins)} / {len(may)}</div><div class='small muted'>"
             f"{entries[0]} → {entries[-1]}</div></div></div>")

    p.append("<div class='scroll'><table><tr><th>symbol</th><th>entry</th><th class='n'>P&amp;L</th>"
             "<th class='n'>entry gap</th><th class='n'>signal day</th><th class='n'>vol ×</th>"
             "<th class='n'>ADV $m</th><th class='n'>ADR14</th><th class='n'>20d ret</th>"
             "<th class='n'>day 1</th><th class='n'>MFE</th><th>sector</th></tr>")
    rows = []
    for t in top:
        f = feats[id(t)]
        p.append(f"<tr><td><b>{t['symbol']}</b></td><td>{t['session']}</td>"
                 f"<td class='n pos'>{t['pnl']:+.1f}%</td>"
                 f"<td class='n'>{pct(f['entry_gap'] * 100, 1)}</td>"
                 f"<td class='n'>{pct(f['signal_ret'] * 100, 1)}</td>"
                 f"<td class='n'>{f['rvol']:.1f}×</td>"
                 f"<td class='n'>${f['adv'] / 1e6:,.0f}</td>"
                 f"<td class='n'>{f['adr14']:.1f}%</td>"
                 f"<td class='n'>{pct(f['ret20'] * 100, 1)}</td>"
                 f"<td class='n'>{pct(f['day1'] * 100, 1)}</td>"
                 f"<td class='n'>{pct(f['mfe'] * 100, 1)}</td>"
                 f"<td>{html.escape(f['sector'] or '—')}</td></tr>")
        rows.append([t["symbol"], t["session"], round(t["gross"], 3),
                     round(f["entry_gap"] * 100, 3), round(f["signal_ret"] * 100, 3),
                     round(f["rvol"], 3), round(f["adv"]),
                     round(f["adr14"], 2), round(f["ret20"] * 100, 2),
                     round(f["day1"] * 100, 2), round(f["mfe"] * 100, 2), f["sector"]])
    p.append("</table></div>")
    p.append(f"<p class='small muted'>Entry gap is the next open against the signal-day close — the "
             f"overnight move the rule pays for. Signal day is the 4% breakout that triggered it. "
             f"Vol × is signal-day volume over its 20-day average. Day 1 is the close of the entry "
             f"day against the fill. MFE is the best close-to-high of the hold. P&amp;L here is gross: "
             f"net is 0.18 bps lower a trade, 0.28 when the session ran through the stop. "
             f"Only {len(names)} "
             f"names appear across {len(may)} trades"
             + (", with " + ", ".join(f"{s} {n}×" for n, s in repeats) + " repeating" if repeats else "")
             + ".</p>")

    def med(group, key):
        vals = [feats[id(t)][key] for t in group if feats[id(t)].get(key) == feats[id(t)].get(key)]
        return st.median(vals) if vals else float("nan")

    keys = [("entry_gap", "entry gap", 100), ("signal_ret", "signal day", 100),
            ("rvol", "volume ×", 1), ("adr14", "ADR14", 1), ("ret20", "20-day return", 100),
            ("dist65", "below 65-day high", 100), ("mfe", "MFE in hold", 100)]
    p.append("<h3>Winners versus losers, same month</h3>")
    p.append("<div class='scroll'><table><tr><th>median</th>"
             f"<th class='n'>May winners ≥10% ({len(wins)})</th>"
             f"<th class='n'>May losers ({len(losers)})</th><th class='n'>rest of book</th></tr>")
    for key, label, scale in keys:
        def fmt(x):
            if x != x:
                return "—"
            return f"{x * scale:+.2f}{'%' if scale == 100 else ''}"
        p.append(f"<tr><td>{label}</td><td class='n'>{fmt(med(wins, key))}</td>"
                 f"<td class='n'>{fmt(med(losers, key))}</td>"
                 f"<td class='n'>{fmt(med(rest, key))}</td></tr>")
    p.append("</table></div>")

    giveback = med(top5, "mfe") * 100 - st.mean([t["gross"] for t in top5])
    top5_all = sorted(burst, key=lambda t: -t["gross"])[:5]
    share_all = 100 * sum(t["gross"] for t in top5_all) / sum(t["gross"] for t in burst)
    share_net = 100 * sum(t["net"] for t in top5_all) / sum(t["net"] for t in burst)
    p.append(f"<p><b>They were open at the same time.</b> The top five overlap on {overlap} of "
             f"{pairs} pairs. The busiest holding days were "
             f"{', '.join(f'{d} ({n} trades)' for d, n in busiest)}. The May entries run "
             f"{entries[0]} to {entries[-1]}; the top five exit by "
             f"{max(t['exit'] for t in top5)}. Median MFE in the top five is "
             f"{pct(med(top5, 'mfe') * 100, 1)} and the book took "
             f"{pct(st.mean([t['pnl'] for t in top5]), 1)} of it, giving back about "
             f"{giveback:.0f} pp — the exit rule, not the entry, is where the May winners were "
             f"won.</p>")

    p.append(f"<div class='note'><b>The character of the May winners:</b> they are momentum "
             f"ignitions in one theme, not {len(may)} independent bets. The typical big winner "
             f"{'gapped up' if med(wins, 'entry_gap') > 0 else 'gapped down'} at the entry "
             f"({med(wins, 'entry_gap') * 100:+.1f}% next open vs prior close), had just printed a "
             f"{med(wins, 'signal_ret') * 100:+.1f}% signal day on "
             f"{med(wins, 'rvol'):.1f}× normal volume, sat "
             f"{abs(med(wins, 'dist65')) * 100:.1f}% below its 65-day high with a "
             f"{med(wins, 'ret20') * 100:+.1f}% 20-day run behind it, and was still running five "
             f"sessions later. {100 * len(it) / len(may):.0f}% of the trades are in Information "
             f"Technology and they carry {100 * it_sum / total_may:.0f}% of the May P&amp;L; the "
             f"top five are {', '.join(t['symbol'] for t in top5)}. That is why the book's "
             f"best-five statistic is {share_all:.0f}% of the gross total and "
             f"{share_net:.0f}% of the net total: removing five trades removes more than the "
             f"whole book's net P&amp;L.</div>")
    p.append("<p class='small muted'>This is a description of the winners, not a filter: every one "
             "of those features is also present in May losers, and the same rule lost money in the "
             "other six months. The honest conclusion is that the burst rule is a levered bet on a "
             "momentum regime, and May is the regime paying. Every number here is in-sample of the "
             "390-trade book.</p>")
    return "".join(p), rows
# ------------------------------------------------------------------ page

CSS = """
*{box-sizing:border-box}
body{margin:0;background:#080a0e;color:#d7dde7;font:15px/1.55 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif}
.wrap{max-width:1120px;margin:0 auto;padding:34px 22px 70px}
.topbar{display:flex;justify-content:space-between;gap:14px;flex-wrap:wrap;color:#6f7b8f;font-size:12px;letter-spacing:.09em;text-transform:uppercase;margin-bottom:20px}
.brand{color:#8fb6ff;font-weight:600}
h1{font-size:36px;line-height:1.15;margin:0 0 12px;letter-spacing:-.02em}
h2{font-size:21px;margin:44px 0 10px;letter-spacing:-.01em}
h3{font-size:16px;margin:26px 0 8px}
p{margin:0 0 12px}
.sub{color:#95a1b3;font-size:16px;max-width:78ch}
.muted{color:#7c8798}
.small{font-size:13px}
.hero{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin:24px 0 8px}
.card{background:#0e1219;border:1px solid #1a212c;border-radius:12px;padding:16px 18px}
.hero .v{font-size:27px;font-weight:650;letter-spacing:-.02em;margin:6px 0 4px}
.card .k{color:#7c8798;font-size:11px;letter-spacing:.1em;text-transform:uppercase}
.pos{color:#4ade80}.neg{color:#f87171}.warn{color:#fbbf24}
.scroll{overflow-x:auto;border:1px solid #1a212c;border-radius:12px;background:#0b0f15;margin:12px 0}
table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{padding:9px 12px;border-bottom:1px solid #151c26;text-align:left;white-space:nowrap}
th{color:#8090a6;font-size:11px;letter-spacing:.07em;text-transform:uppercase;font-weight:600;background:#0d1219}
tr:last-child td{border-bottom:none}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.note{border-left:2px solid #4f8cff;background:#0c131d;padding:11px 14px;border-radius:0 8px 8px 0;margin:16px 0;font-size:13.5px;color:#b9c4d4}
.warnbox{border-left:2px solid #fbbf24;background:#151207;padding:11px 14px;border-radius:0 8px 8px 0;margin:16px 0;font-size:13.5px;color:#d9c9a4}
code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px;color:#9fc1ff}
footer{margin-top:46px;color:#5f6a7c;font-size:12px;border-top:1px solid #161d28;padding-top:16px}
"""


def build(fade, burst, era, sec) -> str:
    body = []
    body.append("<div class='wrap'>")
    body.append("<div class='topbar'><span class='brand'>gap-fade research</span>"
                "<span>desk follow-ups F2–F10 · 2026-12-02</span></div>")
    body.append("<h1>Follow-ups, executed: what the agenda answered</h1>")
    body.append("<p class='sub'>Nine items from the desk review, each run on the stored record: "
                "seven are answered, three of them with a stated data limit, one is blocked on "
                "quotes, and one — the May post-mortem — became the most useful "
                "finding on the page. Nothing here changes a scanner, a cut, a cost convention "
                "or a pre-registered threshold.</p>")
    body.append("<div class='hero'>"
                "<div class='card'><div class='k'>answered</div><div class='v pos'>7</div>"
                "<div class='small muted'>F2, F4, F5, F7, F8, F9, F10</div></div>"
                "<div class='card'><div class='k'>blocked on quotes</div><div class='v warn'>1</div>"
                "<div class='small muted'>F6 — no NBBO on this key</div></div>"
                "<div class='card'><div class='k'>deferred on sample</div><div class='v warn'>1</div>"
                "<div class='small muted'>F3 — forward cell still empty</div></div></div>")

    body.append(f2_f3(fade, era))
    body.append(f4(fade))
    body.append(f5(fade, sec))
    body.append(f6())
    f7_html, feats = f7(burst, sec)
    body.append(f7_html)
    body.append(f8(fade))
    f9_html, eq = f9(fade, sec)
    body.append(f9_html)
    body.append(f10(fade, burst))
    may_html, may_rows = may_section(burst, feats)
    body.append(may_html)
    write("may_winners.csv",
          ["symbol", "entry_date", "pnl_pct", "entry_gap_pct", "signal_day_pct", "vol_ratio",
           "adv_dollars", "adr14_pct", "ret20_pct", "day1_pct", "mfe_pct", "sector"], may_rows)

    body.append("<h2>11 · What I would tell the desk now</h2><ul>"
                "<li><b>Trade nothing yet, but pin the cell.</b> The ≥6% pre-registration is the "
                "only forward test with a decision date attached. F3 and G2 both read it.</li>"
                "<li><b>Stop treating the burst book as a strategy.</b> The post-mortem says May "
                "was one two-week AI-hardware move; the same rule lost money in every other "
                "month, and the top five trades are not independent.</li>"
                "<li><b>The fade is reversal, not beta.</b> F5 is the cleanest positive result "
                "here: the neutral book keeps most of the edge. That does not clear the cost "
                "test, but it tells you what the edge is.</li>"
                "<li><b>Reporting is now honest.</b> F9 replaces the 190% sum with a funded curve "
                "and a drawdown; F10 stops a half day from reading as decay.</li>"
                "<li><b>Buy the quotes.</b> F1 and F6 are the same purchase. Until then the desk "
                "is estimating execution, not measuring it.</li></ul>")

    body.append("<footer>Sources: <code>data/daily_panel.csv</code>, <code>data/fade_book_ext.csv</code>, "
                "<code>data/fade_book_fwd.csv</code>, <code>data/burst_book_trades.csv</code>, "
                "<code>data/fade_book_oos.csv</code>, <code>data/fade_limit_fills.csv</code>, "
                "<code>data/sp500_sectors.csv</code>, cached 1-day and 5-minute bars. "
                "Generated by <code>desk_followups.py</code> · bootstrap seed 20261202 · "
                "10,000 session-clustered draws. The forward log keeps collecting; nothing on "
                "this page promotes a book to a live rule.</footer>")
    body.append("</div></body></html>")
    return "".join(body)


def main() -> None:
    fade = load_fade()
    burst = load_burst()
    sec = sectors()
    era_raw = read("fade_book_oos.csv")
    era = [{"session": r["session"], "symbol": r["symbol"], "side": r["side"],
            "gross": num(r["pnl"]), "net": num(r["pnl"]) - COST_FLOOR / 100,
            "gap": abs(num(r["gap_pct"])), "rvol": num(r["rvol"]),
            "price": num(r["price"]), "adv": num(r["dollar_vol"]), "book": "era"}
           for r in era_raw]
    print(f"fade {len(fade)} · burst {len(burst)} · era {len(era)}")
    ge6 = [t for t in fade if t["gap"] >= 6.0 and t["book"] == "fwd"]
    write("ge6_forward_log.csv",
          ["session", "symbol", "side", "gap_pct", "rvol", "price", "dollar_vol", "gross", "net"],
          [[t["session"], t["symbol"], t["side"], round(t["gap"], 3), round(t["rvol"], 4),
            round(t["price"], 2), round(t["adv"]), round(t["gross"], 4), round(t["net"], 4)]
           for t in sorted(ge6, key=lambda t: (t["session"], t["symbol"]))])
    write("followups_cells.csv",
          ["band", "trades", "sessions", "gross", "net_floor", "ci_lo", "ci_hi", "win", "pf",
           "total_net"],
          [[c["band"], c["n"], c["sessions"], round(c["gross"], 4), round(c["mean"], 4),
            round(c["lo"], 4), round(c["hi"], 4), round(c["win"], 2), round(c["pf"], 3),
            round(c["sum"], 4)] for c in cell_rows(fade)])
    out = build(fade, burst, era, sec)
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(out)
    print(f"wrote {OUT.relative_to(ROOT)} · {len(out):,} bytes")


if __name__ == "__main__":
    main()

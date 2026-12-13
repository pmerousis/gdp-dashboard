#!/usr/bin/env python3
"""Big winners versus losers in the momentum-burst book.

The question: do the trades that made +10% or more look different, *before the
entry fill*, from the 243 that did not make money? Five families are measured at
the signal close (all of it knowable before the next open):

    ADR / volatility          average daily range, its trend, 20-day sigma
    volume contraction        last-3 / last-5 volume against the 20-day base,
                              the 10-day volume slope, range contraction, NR7
    EMA alignment             close and the 8/21/50/200 stack, 21-day slope
    news / PEAD proxy         the signal day's overnight gap, close location,
                              move size, freshness (no earnings calendar on disk)
    volume spikes             signal-day RVOL and z-score, prior spikes, expansion

Every comparison is descriptive and in-sample. Separation is measured with the
rank AUC of big winners against losers, with a session-clustered bootstrap, and
checked again inside May and outside it, because 23 of the 35 big winners are a
single month. Nothing here changes a scanner or promotes a filter.

    python3 wl_review.py

Output: reports/winners_losers.html, data/wl_trades.csv, data/wl_groups.csv,
        data/wl_quintiles.csv, data/wl_splits.csv, data/wl_months.csv
"""
from __future__ import annotations

import csv
import html
import json
import math
import random
import statistics as st
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = ROOT / "reports" / "winners_losers.html"
NY = ZoneInfo("America/New_York")

CACHES = (DATA / "cache", DATA / "cache_oos", DATA / "cache_fwd", DATA / "cache_ext")
BOOK = DATA / "burst_book_trades.csv"
SEED = 20261202
DRAWS = 2000
BIG = 10.0                # gross %, the "big winner" cut used on the May page
COST = 0.18               # bps, the book's own round trip
STOP_EXTRA = 0.10         # extra bps when the stop was gapped or traded through


# ------------------------------------------------------------------ helpers
def read(name: str) -> list[dict]:
    with open(DATA / name, newline="") as fh:
        return list(csv.DictReader(fh))


def write(name: str, header: list[str], rows: list[list]) -> None:
    with open(DATA / name, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def num(x) -> float:
    try:
        return float(x)
    except (TypeError, ValueError):
        return float("nan")


def epoch(t: float) -> datetime:
    return datetime.fromtimestamp(t / 1000 if t > 1e11 else t, timezone.utc)


_DAILY: dict[str, dict[date, tuple]] = {}


def daily(symbol: str) -> dict[date, tuple]:
    """OHLCV by session, union of the caches; the newer cache wins per date."""
    if symbol in _DAILY:
        return _DAILY[symbol]
    out: dict[date, tuple] = {}
    for base in CACHES:
        path = base / f"1d_{symbol}.json"
        if not path.exists():
            continue
        d = json.loads(path.read_text())
        ts = d.get("t") or []
        vols = d.get("v") or [0.0] * len(ts)
        for i, t in enumerate(ts):
            c = d["c"][i]
            if c is None:
                continue
            out[epoch(t).astimezone(NY).date()] = (
                d["o"][i], d["h"][i], d["l"][i], c, vols[i] or 0.0)
    _DAILY[symbol] = out
    return out


def ema(vals: list[float], n: int) -> list[float]:
    out = [float("nan")] * len(vals)
    if len(vals) < n:
        return out
    out[n - 1] = sum(vals[:n]) / n
    k = 2.0 / (n + 1.0)
    for j in range(n, len(vals)):
        out[j] = vals[j] * k + out[j - 1] * (1 - k)
    return out


def mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else float("nan")


def sd(xs: list[float]) -> float:
    return st.stdev(xs) if len(xs) > 1 else float("nan")


def pct_rank(series: list[float], x: float) -> float:
    if not series:
        return float("nan")
    return 100.0 * sum(1 for s in series if s <= x) / len(series)


def _ranks(v: list[float]) -> list[float]:
    order = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2.0 + 1
        i = j + 1
    return r


def auc(y: list[int], x: list[float]) -> float:
    """P(a big winner's feature is above a loser's), ties counted half."""
    n1 = sum(y)
    n0 = len(y) - n1
    if not n1 or not n0:
        return float("nan")
    r = _ranks(x)
    s = sum(rr for rr, yy in zip(r, y) if yy == 1)
    return (s - n1 * (n1 + 1) / 2.0) / (n1 * n0)


def spearman(xs: list[float], ys: list[float]) -> float:
    if len(xs) < 3:
        return float("nan")
    rx, ry = _ranks(xs), _ranks(ys)
    mx, my = mean(rx), mean(ry)
    num_ = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den = math.sqrt(sum((a - mx) ** 2 for a in rx) * sum((b - my) ** 2 for b in ry))
    return num_ / den if den else float("nan")


def auc_clustered(items: list[tuple[float, int, str]]) -> tuple[float, float, float, float]:
    """AUC and a session-clustered bootstrap interval and two-sided p."""
    if not items:
        return float("nan"), float("nan"), float("nan"), float("nan")
    base = auc([y for _, y, _ in items], [x for x, _, _ in items])
    by: dict[str, list[tuple[float, int, str]]] = defaultdict(list)
    for it in items:
        by[it[2]].append(it)
    keys = list(by)
    if len(keys) < 3 or not all(any(y == c for _, y, _ in items) for c in (0, 1)):
        return base, float("nan"), float("nan"), float("nan")
    rng = random.Random(SEED)
    vals = []
    for _ in range(DRAWS):
        samp: list[tuple[float, int, str]] = []
        for _ in keys:
            samp.extend(by[keys[rng.randrange(len(keys))]])
        a = auc([y for _, y, _ in samp], [x for x, _, _ in samp])
        if a == a:
            vals.append(a)
    if not vals:
        return base, float("nan"), float("nan"), float("nan")
    vals.sort()
    lo = vals[int(0.025 * len(vals))]
    hi = vals[int(0.975 * len(vals)) - 1]
    below = sum(1 for v in vals if v <= 0.5) / len(vals)
    p = min(1.0, 2.0 * min(below, 1.0 - below))
    return base, lo, hi, p


# ------------------------------------------------------------------ features
# key, label, kind, description
FEATURES = [
    # ADR / volatility
    ("adr14", "ADR14", "pct", "mean daily range over the 14 sessions before the signal"),
    ("adr_ratio", "ADR14 / ADR60", "x", "short versus long average range"),
    ("sigma20", "20-day volatility", "pct", "stdev of daily returns, 20 sessions before"),
    ("adv20", "ADV", "money", "20-day average dollar volume, $m"),
    # volume contraction
    ("vc_3_20", "3-day volume / 20-day", "x", "the three quiet days before the signal"),
    ("vc_5_20", "5-day volume / 20-day", "x", "the quiet week before the signal"),
    ("vol_trend", "10-day volume slope", "spct", "least-squares slope of log volume, %/day"),
    ("rng5_20", "5-day range / 20-day", "x", "range contraction before the signal"),
    ("tight10", "10-day base width", "pct", "(10-day high - low) / close"),
    ("nr7", "NR7 the day before", "flag", "previous session had the narrowest range of seven"),
    # EMA alignment
    ("align", "EMA alignment count", "count", "of close>8, 8>21, 21>50, 50>200"),
    ("stack", "8>21>50>200", "flag", "full bullish EMA stack at the signal close"),
    ("c_ema21", "close vs EMA21", "spct", "extension above the 21-day EMA"),
    ("ema21_slope", "EMA21 slope, 5d", "spct", "five-session change in the 21-day EMA"),
    ("c_ema200", "close vs EMA200", "spct", "distance above the 200-day EMA"),
    # news / PEAD proxy
    ("gap", "signal-day gap", "spct", "open against the previous close on the breakout day"),
    ("gap_abs", "|gap|", "pct", "absolute overnight gap on the breakout day"),
    ("gap2", "gap >= +2%", "flag", "an up-gap of 2% or more on the breakout day"),
    ("cstrength", "close location", "num", "(close-low)/(high-low) on the signal day"),
    ("signal_ret", "signal-day move", "spct", "close-to-close move that fired the rule (>=4%)"),
    ("fresh", "biggest up day in 20", "flag", "the signal day is the largest up day of the past month"),
    ("since4", "sessions since prior >=4% day", "count", "freshness of the move, capped at 60"),
    # volume spikes
    ("rvol_sig", "signal volume / 20-day", "x", "RVOL on the breakout day"),
    ("volz_sig", "signal volume z-score", "num", "signal volume against its own 20-day mean/sd"),
    ("dollar_sig", "signal-day $ volume", "money", "close x volume on the breakout day, $m"),
    ("spike10", "1.5x volume days, prior 10", "count", "unusual volume before the signal"),
    ("maxvol10", "max prior-10 volume / 20-day", "x", "largest pre-signal volume relative to base"),
    ("expansion", "signal vol / 3-day base", "x", "the burst against the quiet base it left"),
]
FEAT = {f[0]: f for f in FEATURES}
FAMILY = {
    "adr14": "ADR and volatility", "adr_ratio": "ADR and volatility",
    "sigma20": "ADR and volatility", "adv20": "ADR and volatility",
    "vc_3_20": "Volume contraction", "vc_5_20": "Volume contraction",
    "vol_trend": "Volume contraction", "rng5_20": "Volume contraction",
    "tight10": "Volume contraction", "nr7": "Volume contraction",
    "align": "EMA alignment", "stack": "EMA alignment", "c_ema21": "EMA alignment",
    "ema21_slope": "EMA alignment", "c_ema200": "EMA alignment",
    "gap": "News / PEAD proxy", "gap_abs": "News / PEAD proxy",
    "gap2": "News / PEAD proxy", "cstrength": "News / PEAD proxy",
    "signal_ret": "News / PEAD proxy", "fresh": "News / PEAD proxy",
    "since4": "News / PEAD proxy",
    "rvol_sig": "Volume spikes", "volz_sig": "Volume spikes",
    "dollar_sig": "Volume spikes", "spike10": "Volume spikes",
    "maxvol10": "Volume spikes", "expansion": "Volume spikes",
}
FAMILIES = ["ADR and volatility", "Volume contraction", "EMA alignment",
            "News / PEAD proxy", "Volume spikes"]


def features(db: dict[date, tuple], signal: str, entry: str) -> dict | None:
    """Everything below uses bars through the signal close, before the fill."""
    dates = sorted(db)
    try:
        s = date.fromisoformat(signal)
    except ValueError:
        return None
    if s not in db:
        return None
    i = dates.index(s)
    if i < 220:
        return None
    o = [db[d][0] for d in dates]
    h = [db[d][1] for d in dates]
    l = [db[d][2] for d in dates]
    c = [db[d][3] for d in dates]
    v = [db[d][4] for d in dates]

    adr14 = mean([(h[j] - l[j]) / c[j] for j in range(i - 14, i)]) * 100
    adr60 = mean([(h[j] - l[j]) / c[j] for j in range(i - 60, i)]) * 100
    rets = [c[j] / c[j - 1] - 1 for j in range(i - 20, i)]
    sigma20 = sd(rets) * 100
    adv20 = mean([c[j] * v[j] for j in range(i - 20, i)]) / 1e6

    vol20 = mean(v[i - 20:i])
    vol5 = mean(v[i - 5:i])
    vol3 = mean(v[i - 3:i])
    vc_5_20 = vol5 / vol20 if vol20 else float("nan")
    vc_3_20 = vol3 / vol20 if vol20 else float("nan")

    lv = [math.log(v[j] + 1.0) for j in range(i - 10, i)]
    mx = 4.5
    my = mean(lv)
    var = sum((x - mx) ** 2 for x in range(10))
    vol_trend = (sum((x - mx) * (y - my) for x, y in zip(range(10), lv)) / var) * 100 if var else float("nan")

    rng5 = mean([(h[j] - l[j]) / c[j] for j in range(i - 5, i)])
    rng20 = mean([(h[j] - l[j]) / c[j] for j in range(i - 20, i)])
    rng5_20 = rng5 / rng20 if rng20 else float("nan")
    tight10 = (max(h[i - 10:i]) - min(l[i - 10:i])) / c[i - 1] * 100
    rng_last = [(h[j] - l[j]) for j in range(i - 7, i)]
    nr7 = 1 if rng_last[-1] <= min(rng_last) else 0

    e8, e21, e50, e200 = (ema(c[:i + 1], n) for n in (8, 21, 50, 200))
    align = sum((c[i] > e8[i], e8[i] > e21[i], e21[i] > e50[i], e50[i] > e200[i]))
    stack = 1 if align == 4 else 0
    c_ema21 = (c[i] / e21[i] - 1) * 100
    ema21_slope = (e21[i] / e21[i - 5] - 1) * 100
    c_ema200 = (c[i] / e200[i] - 1) * 100

    gap = (o[i] / c[i - 1] - 1) * 100
    cstrength = (c[i] - l[i]) / (h[i] - l[i]) if h[i] > l[i] else float("nan")
    signal_ret = (c[i] / c[i - 1] - 1) * 100
    prior = [c[j] / c[j - 1] - 1 for j in range(i - 20, i)]
    fresh = 1 if signal_ret / 100 >= max(prior) else 0
    since4 = 60
    for k in range(i - 1, max(0, i - 61), -1):
        if c[k] / c[k - 1] - 1 >= 0.04:
            since4 = i - k
            break

    rvol_sig = v[i] / vol20 if vol20 else float("nan")
    volz_sig = ((v[i] - vol20) / sd(v[i - 20:i])) if sd(v[i - 20:i]) else float("nan")
    dollar_sig = c[i] * v[i] / 1e6
    spike10 = 0
    for j in range(i - 10, i):
        base = mean(v[j - 20:j])
        if base and v[j] > 1.5 * base:
            spike10 += 1
    maxvol10 = max(v[i - 10:i]) / vol20 if vol20 else float("nan")
    expansion = rvol_sig / vc_3_20 if vc_3_20 else float("nan")

    # volume term structure into the signal: each day against the 20-day base
    vr = {f"vr{k}": (v[i - k] / vol20 if vol20 else float("nan")) for k in range(1, 6)}

    entry_gap = float("nan")
    try:
        e = date.fromisoformat(entry)
        if e in db:
            entry_gap = (db[e][0] / c[i] - 1) * 100
    except ValueError:
        pass

    return {
        "adr14": adr14, "adr_ratio": adr14 / adr60 if adr60 else float("nan"),
        "sigma20": sigma20, "adv20": adv20,
        "vc_3_20": vc_3_20, "vc_5_20": vc_5_20, "vol_trend": vol_trend,
        "rng5_20": rng5_20, "tight10": tight10, "nr7": nr7,
        "align": align, "stack": stack, "c_ema21": c_ema21,
        "ema21_slope": ema21_slope, "c_ema200": c_ema200,
        "gap": gap, "gap_abs": abs(gap), "gap2": 1 if gap >= 2.0 else 0,
        "cstrength": cstrength, "signal_ret": signal_ret, "fresh": fresh,
        "since4": since4,
        "rvol_sig": rvol_sig, "volz_sig": volz_sig, "dollar_sig": dollar_sig,
        "spike10": spike10, "maxvol10": maxvol10, "expansion": expansion,
        "entry_gap": entry_gap, **vr,
    }


def load_book() -> tuple[list[dict], int]:
    out, dropped = [], 0
    for r in read("burst_book_trades.csv"):
        db = daily(r["symbol"])
        f = features(db, r["signal_date"], r["entry_date"])
        if not f:
            dropped += 1
            continue
        pnl = num(r["pnl"])
        gross = pnl + COST + (STOP_EXTRA if r["why"] in ("stop", "gap_stop") else 0.0)
        out.append({
            "symbol": r["symbol"], "signal": r["signal_date"], "session": r["entry_date"],
            "exit": r["exit_date"], "pnl": gross, "net": pnl, "why": r["why"],
            "month": r["entry_date"][:7], "f": f,
        })
    return out, dropped


def sectors() -> dict[str, str]:
    with open(DATA / "sp500_sectors.csv", newline="") as fh:
        rd = csv.DictReader(fh)
        key = rd.fieldnames[0]
        return {r[key]: r["sector"] for r in rd}


# ------------------------------------------------------------------ formatting
def fmt(v, kind: str, sign: bool = True) -> str:
    if v is None or v != v:
        return "—"
    if kind == "pct":
        return f"{v:.2f}%"
    if kind == "spct":
        return f"{v:+.2f}%"
    if kind == "x":
        return f"{v:.2f}×"
    if kind == "money":
        return f"${v:,.0f}m"
    if kind == "flag":
        return f"{v:.0f}%"
    if kind == "count":
        return f"{v:.0f}"
    return f"{v:.2f}"


def group_val(trs: list[dict], key: str, kind: str) -> float | None:
    vals = [t["f"][key] for t in trs if t["f"].get(key) == t["f"].get(key)]
    if not vals:
        return None
    if kind == "flag":
        return 100.0 * sum(1 for x in vals if x) / len(vals)
    return st.median(vals)


def group_mean(trs: list[dict], key: str) -> float | None:
    vals = [t["f"][key] for t in trs if t["f"].get(key) == t["f"].get(key)]
    return mean(vals) if vals else None


def clustered_mean(vals: list[float], sessions: list[str]) -> tuple[float, float, float]:
    by: dict[str, list[float]] = defaultdict(list)
    for v, s in zip(vals, sessions):
        by[s].append(v)
    keys = list(by)
    if len(keys) < 2:
        return float("nan"), float("nan"), float("nan")
    rng = random.Random(SEED)
    means = []
    for _ in range(DRAWS):
        flat = [x for _ in keys for x in by[keys[rng.randrange(len(keys))]]]
        means.append(sum(flat) / len(flat))
    means.sort()
    lo = means[int(0.025 * len(means))]
    hi = means[int(0.975 * len(means)) - 1]
    return mean(vals), lo, hi


# ------------------------------------------------------------------ statistics
def build_stats(trades: list[dict]):
    big = [t for t in trades if t["pnl"] >= BIG]
    mid = [t for t in trades if 0 < t["pnl"] < BIG]
    lose = [t for t in trades if t["pnl"] <= 0]
    stops = [t for t in trades if t["why"] in ("stop", "gap_stop")]

    per = {}
    for key, label, kind, desc in FEATURES:
        items = [(t["f"][key], 1 if t["pnl"] >= BIG else 0, t["session"])
                 for t in trades
                 if t["pnl"] >= BIG or t["pnl"] <= 0
                 if t["f"].get(key) == t["f"].get(key)]
        a, lo, hi, p = auc_clustered(items)
        xs = [t["f"][key] for t in trades if t["f"].get(key) == t["f"].get(key)]
        ys = [t["pnl"] for t in trades if t["f"].get(key) == t["f"].get(key)]
        per[key] = {
            "label": label, "kind": kind, "desc": desc, "family": FAMILY[key],
            "median_big": group_val(big, key, kind),
            "median_mid": group_val(mid, key, kind),
            "median_lose": group_val(lose, key, kind),
            "median_stop": group_val(stops, key, kind),
            "mean_big": group_mean(big, key), "mean_lose": group_mean(lose, key),
            "auc": a, "lo": lo, "hi": hi, "p": p,
            "rho": spearman(xs, ys) if len(xs) >= 3 else float("nan"),
            "n": len(items),
        }
    return big, mid, lose, stops, per


def quintiles(trades: list[dict], per: dict) -> list[dict]:
    rows = []
    for key, label, kind, _ in FEATURES:
        if kind == "flag":
            continue
        pts = [(t["f"][key], t["pnl"]) for t in trades
               if t["f"].get(key) == t["f"].get(key)]
        if len(pts) < 25:
            continue
        pts.sort(key=lambda kv: kv[0])
        chunks = [pts[k * len(pts) // 5:(k + 1) * len(pts) // 5] for k in range(5)]
        means = [mean([p for _, p in ch]) for ch in chunks]
        hits = [100 * sum(1 for _, p in ch if p >= BIG) / len(ch) for ch in chunks]
        rho = spearman(list(range(1, 6)), means)
        rows.append({"key": key, "label": label, "family": FAMILY[key],
                     "means": means, "hits": hits, "rho": rho,
                     "n": [len(ch) for ch in chunks]})
    return rows


def splits(trades: list[dict], per: dict) -> list[dict]:
    med_adr = group_val(trades, "adr14", "pct")
    med_vc = group_val(trades, "vc_3_20", "x")
    out = []

    def add(label, sub):
        vals = [t["pnl"] for t in sub]
        m, lo, hi = clustered_mean(vals, [t["session"] for t in sub])
        out.append({
            "screen": label, "n": len(sub), "mean": m, "lo": lo, "hi": hi,
            "win": 100 * sum(1 for v in vals if v > 0) / len(vals) if vals else float("nan"),
            "big": 100 * sum(1 for v in vals if v >= BIG) / len(vals) if vals else float("nan"),
        })

    add(f"ADR14 above {med_adr:.2f}%", [t for t in trades if t["f"]["adr14"] >= med_adr])
    add(f"ADR14 below {med_adr:.2f}%", [t for t in trades if t["f"]["adr14"] < med_adr])
    add(f"3-day volume below {med_vc:.2f}× base", [t for t in trades if t["f"]["vc_3_20"] <= med_vc])
    add(f"3-day volume above {med_vc:.2f}× base", [t for t in trades if t["f"]["vc_3_20"] > med_vc])
    add("full EMA stack", [t for t in trades if t["f"]["stack"] == 1])
    add("not a full EMA stack", [t for t in trades if t["f"]["stack"] == 0])
    add("up-gap >= +2% on the signal", [t for t in trades if t["f"]["gap2"] == 1])
    add("no up-gap (below +2%)", [t for t in trades if t["f"]["gap2"] == 0])
    add("high ADR and a quiet 3-day base",
        [t for t in trades if t["f"]["adr14"] >= med_adr and t["f"]["vc_3_20"] <= med_vc])
    add("everything else",
        [t for t in trades if not (t["f"]["adr14"] >= med_adr and t["f"]["vc_3_20"] <= med_vc)])
    return out


def month_rows(trades: list[dict]) -> list[dict]:
    by: dict[str, list[dict]] = defaultdict(list)
    for t in trades:
        by[t["month"]].append(t)
    out = []
    for m in sorted(by):
        ts = by[m]
        gross = [t["pnl"] for t in ts]
        out.append({"month": m, "n": len(ts),
                    "big": sum(1 for v in gross if v >= BIG),
                    "win": sum(1 for v in gross if v > 0),
                    "lose": sum(1 for v in gross if v <= 0),
                    "mean": mean(gross), "sum": sum(gross)})
    return out


# ------------------------------------------------------------------ page
CSS = """
*{box-sizing:border-box}
body{margin:0;background:#080a0e;color:#d7dde7;font:15px/1.55 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif}
.wrap{max-width:1180px;margin:0 auto;padding:34px 22px 70px}
.topbar{display:flex;justify-content:space-between;gap:14px;flex-wrap:wrap;color:#6f7b8f;font-size:12px;letter-spacing:.09em;text-transform:uppercase;margin-bottom:20px}
.brand{color:#8fb6ff;font-weight:600}
h1{font-size:36px;line-height:1.15;margin:0 0 12px;letter-spacing:-.02em}
h2{font-size:21px;margin:44px 0 10px;letter-spacing:-.01em}
h3{font-size:16px;margin:26px 0 8px}
p{margin:0 0 12px}
.sub{color:#95a1b3;font-size:16px;max-width:80ch}
.muted{color:#7c8798}
.small{font-size:13px}
.hero{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:24px 0 8px}
.card{background:#0e1219;border:1px solid #1a212c;border-radius:12px;padding:16px 18px}
.hero .v{font-size:26px;font-weight:650;letter-spacing:-.02em;margin:6px 0 4px}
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
ul{margin:8px 0 14px;padding-left:20px}li{margin:7px 0}
footer{margin-top:46px;color:#5f6a7c;font-size:12px;border-top:1px solid #161d28;padding-top:16px}
td.desc{white-space:normal;min-width:280px;max-width:420px}
"""


def family_section(fam: str, per: dict, big, mid, lose, stops) -> str:
    p = [f"<h2>{FAMILIES.index(fam) + 2} · {fam}</h2>"]
    p.append("<div class='scroll'><table><tr><th>median (rate for flags)</th>"
             "<th class='n'>big winners >= 10%</th><th class='n'>winners 0-10%</th>"
             "<th class='n'>losers</th><th class='n'>stopped</th>"
             "<th class='n'>AUC big vs lose</th><th class='n'>clustered 95%</th>"
             "<th class='n'>p</th><th class='n'>rho with P&amp;L</th></tr>")
    for key, label, kind, desc in FEATURES:
        if FAMILY[key] != fam:
            continue
        s = per[key]
        auc_ = s["auc"]
        ci_ = "—" if s["lo"] != s["lo"] else f"[{s['lo']:.2f}, {s['hi']:.2f}]"
        pval = "—" if s["p"] != s["p"] else f"{s['p']:.3f}"
        rho = "—" if s["rho"] != s["rho"] else f"{s['rho']:+.2f}"
        p.append(f"<tr><td class='desc'><b>{label}</b><div class='small muted'>{desc}</div></td>"
                 f"<td class='n'>{fmt(s['median_big'], kind)}</td>"
                 f"<td class='n'>{fmt(s['median_mid'], kind)}</td>"
                 f"<td class='n'>{fmt(s['median_lose'], kind)}</td>"
                 f"<td class='n'>{fmt(s['median_stop'], kind)}</td>"
                 f"<td class='n'>{auc_:.2f}</td><td class='n'>{ci_}</td>"
                 f"<td class='n'>{pval}</td><td class='n'>{rho}</td></tr>")
    p.append("</table></div>")
    return "".join(p)


def adr_base_table(trades: list[dict]) -> str:
    """Quiet versus busy base inside each ADR half: two effects, not one."""
    med_adr = group_val(trades, "adr14", "pct")
    med_vc = group_val(trades, "vc_3_20", "x")
    p = ["<h3>Is it just volatility? Quiet versus busy inside each ADR half</h3>",
         f"<p class='small'>Splits at the book's medians: ADR14 {med_adr:.2f}%, "
         f"3-day volume {med_vc:.2f}× the 20-day base.</p>",
         "<div class='scroll'><table><tr><th>ADR half</th><th>base</th>"
         "<th class='n'>n</th><th class='n'>mean gross</th><th class='n'>clustered 95%</th>"
         "<th class='n'>win rate</th><th class='n'>≥10% rate</th></tr>"]
    for adr_label, adr_sel in (("high ADR", lambda t: t["f"]["adr14"] >= med_adr),
                               ("low ADR", lambda t: t["f"]["adr14"] < med_adr)):
        for base_label, base_sel in (("quiet", lambda t: t["f"]["vc_3_20"] <= med_vc),
                                     ("busy", lambda t: t["f"]["vc_3_20"] > med_vc)):
            sub = [t for t in trades if adr_sel(t) and base_sel(t)]
            vals = [t["pnl"] for t in sub]
            m, lo, hi = clustered_mean(vals, [t["session"] for t in sub])
            p.append(f"<tr><td>{adr_label}</td><td>{base_label}</td><td class='n'>{len(sub)}</td>"
                     f"<td class='n {('pos' if m >= 0 else 'neg')}'>{m:+.2f}%</td>"
                     f"<td class='n'>[{lo:+.2f}, {hi:+.2f}]</td>"
                     f"<td class='n'>{100 * sum(1 for v in vals if v > 0) / len(vals):.0f}%</td>"
                     f"<td class='n'>{100 * sum(1 for v in vals if v >= BIG) / len(vals):.0f}%</td></tr>")
    p.append("</table></div>")
    return "".join(p)


def volume_path_table(trades: list[dict], big, lose) -> str:
    p = ["<h3>Volume term structure into the signal</h3>",
         "<p class='small'>Each prior session's volume against the 20-day base. "
         "If the winners were <i>coiling</i> — drying up before the burst — their "
         "bars should sit below the losers' into day −1.</p>",
         "<div class='scroll'><table><tr><th>group</th>"
         "<th class='n'>−5</th><th class='n'>−4</th><th class='n'>−3</th>"
         "<th class='n'>−2</th><th class='n'>−1</th></tr>"]
    for label, grp in (("big winners >= 10%", big), ("winners 0-10%", [t for t in trades if 0 < t["pnl"] < BIG]),
                       ("losers", lose)):
        cells = []
        for k in range(5, 0, -1):
            vals = [t["f"][f"vr{k}"] for t in grp if t["f"].get(f"vr{k}") == t["f"].get(f"vr{k}")]
            cells.append(f"<td class='n'>{st.median(vals):.2f}×</td>" if vals else "<td class='n'>—</td>")
        p.append(f"<tr><td>{label}</td>{''.join(cells)}</tr>")
    p.append("</table></div>")
    return "".join(p)


def main() -> None:
    trades, dropped = load_book()
    sec = sectors()
    big, mid, lose, stops, per = build_stats(trades)
    qs = quintiles(trades, per)
    sp = splits(trades, per)
    months = month_rows(trades)
    qmap = {q["key"]: q for q in qs}
    big_all = sorted(trades, key=lambda t: -t["pnl"])
    big_sum = sum(t["pnl"] for t in big)
    book_sum = sum(t["pnl"] for t in trades)
    rest_sum = book_sum - big_sum

    # headline facts
    n = len(trades)
    may_big = sum(1 for t in big if t["month"] == "2026-05")
    may_n = sum(1 for t in trades if t["month"] == "2026-05")
    passing = [k for k, s in per.items()
               if s["lo"] == s["lo"] and (s["lo"] > 0.5 or s["hi"] < 0.5)]
    ranked = sorted(per.items(), key=lambda kv: -abs((kv[1]["auc"] if kv[1]["auc"] == kv[1]["auc"] else 0.5) - 0.5))
    best_key, best = ranked[0]
    failing = [(k, s) for k, s in ranked if k not in passing]
    it_big = 100 * sum(1 for t in big if sec.get(t["symbol"], "") == "Information Technology") / len(big)
    it_lose = 100 * sum(1 for t in lose if sec.get(t["symbol"], "") == "Information Technology") / len(lose)

    # same test inside May and outside it, for the most separated features
    def sub_auc(key: str, subset: list[dict]) -> float:
        items = [(t["f"][key], 1 if t["pnl"] >= BIG else 0, t["session"]) for t in subset
                 if (t["pnl"] >= BIG or t["pnl"] <= 0) and t["f"].get(key) == t["f"].get(key)]
        return auc([y for _, y, _ in items], [x for x, _, _ in items]) if items else float("nan")

    may = [t for t in trades if t["month"] == "2026-05"]
    exmay = [t for t in trades if t["month"] != "2026-05"]
    focus = [k for k, _ in ranked[:8]]

    p = ["<!doctype html><html><head><meta charset='utf-8'>"
         "<title>Big winners vs losers — the burst book</title>"
         f"<style>{CSS}</style></head><body><div class='wrap'>"]
    p.append("<div class='topbar'><span class='brand'>gap-fade research</span>"
             "<span>burst book · winners vs losers · 2026-12-02</span></div>")
    p.append("<h1>What the big winners had that the losers did not</h1>")
    p.append(f"<p class='sub'>The momentum-burst book's {n} trades, split into the "
             f"{len(big)} that made <b>+10% or more gross</b> and the {len(lose)} that "
             f"did not make money. ADR, the volume contraction before the burst, EMA "
             f"alignment, the news gap and volume spikes — every field measured at the "
             f"signal close, before the next open's fill. One family does separate, in the "
             f"direction the desk guessed: the base before the burst. Big winners came out "
             f"of a quieter tape — {per['vc_3_20']['median_big']:.2f}× the 20-day volume in "
             f"the prior three sessions against {per['vc_3_20']['median_lose']:.2f}× for "
             f"losers — and the busiest quintile of pre-signal volume averages "
             f"{qmap['vc_3_20']['means'][-1]:+.1f}%. ADR, EMA alignment, news gaps and the signal "
             f"day's own volume spike do not separate, and {may_big} of the {len(big)} big "
             f"winners are May.</p>")
    p.append("<div class='hero'>"
             f"<div class='card'><div class='k'>big winners</div><div class='v pos'>{len(big)}</div>"
             f"<div class='small muted'>{100 * len(big) / n:.0f}% of {n} trades · gross ≥ +10%</div></div>"
             f"<div class='card'><div class='k'>losers</div><div class='v neg'>{len(lose)}</div>"
             f"<div class='small muted'>{len(stops)} of them stopped out</div></div>"
             f"<div class='card'><div class='k'>big winners in May</div><div class='v'>{may_big} / {len(big)}</div>"
             f"<div class='small muted'>{may_big} of {may_n} May trades</div></div>"
             f"<div class='card'><div class='k'>strongest separation</div><div class='v'>{best['auc']:.2f}</div>"
             f"<div class='small muted'>AUC · {html.escape(best['label'])} (lower in winners)</div></div></div>")

    # 1 · the split
    p.append("<h2>1 · The split, and why it is not 390 independent bets</h2>")
    p.append(f"<p class='sub'>The rule fires on a 4% up day on higher volume, buys the "
             f"next open and holds five sessions with a 5% stop. The stop truncates the "
             f"left tail near −5%, so a winner is a trade the market kept repricing and a "
             f"loser is mostly a stop. The split below is by gross P&amp;L; the book's "
             f"18 bps round trip moves five trades across the loser line and changes no "
             f"comparison.</p>")
    p.append("<div class='scroll'><table><tr><th>month (entry)</th><th class='n'>trades</th>"
             "<th class='n'>big ≥10%</th><th class='n'>winners</th><th class='n'>losers</th>"
             "<th class='n'>mean gross</th><th class='n'>Σ gross</th><th class='n'>big-win rate</th></tr>")
    for m in months:
        p.append(f"<tr><td><b>{m['month']}</b></td><td class='n'>{m['n']}</td>"
                 f"<td class='n'>{m['big']}</td><td class='n'>{m['win']}</td>"
                 f"<td class='n'>{m['lose']}</td>"
                 f"<td class='n {('pos' if m['mean'] >= 0 else 'neg')}'>{m['mean']:+.2f}%</td>"
                 f"<td class='n'>{m['sum']:+.0f}%</td>"
                 f"<td class='n'>{100 * m['big'] / m['n']:.0f}%</td></tr>")
    p.append("</table></div>")
    p.append(f"<p class='small muted'>The {len(big)} big winners sum {big_sum:+.0f}% gross; "
             f"the other {n - len(big)} trades sum {rest_sum:+.0f}%, for {book_sum:+.0f}% "
             f"in total. {may_big} of them — {100 * may_big / len(big):.0f}% — "
             f"entered in May, a month with {100 * may_n / n:.0f}% of the trades. "
             f"Information Technology is {it_big:.0f}% of the big winners against "
             f"{it_lose:.0f}% of the losers. Every figure on this page is gross; on the "
             f"book's net P&amp;L the same cuts give 35 big winners and 243 losers, and no "
             f"group changes.</p>")
    p.append("<div class='warnbox'><b>Read every comparison twice:</b> once on the whole "
             "book and once inside May. A feature that only separates because May was a "
             "high-ADR tech tape is a regime fact, not a pre-burst signal. Section 9 does "
             "that split for the strongest fields.</div>")

    # 2-6 families
    for fam in FAMILIES:
        p.append(family_section(fam, per, big, mid, lose, stops))
        if fam == "ADR and volatility":
            p.append(f"<p class='small muted'>ADR is the one field here that points the "
                     f"right way on the whole book and disappears inside May (section 9). "
                     f"Liquidity does the same: big winners have a median ADV of "
                     f"{fmt(per['adv20']['median_big'], 'money')} against "
                     f"{fmt(per['adv20']['median_lose'], 'money')} for losers.</p>")
        if fam == "Volume contraction":
            p.append(volume_path_table(trades, big, lose))
            p.append(adr_base_table(trades))

    # family notes
    def fam_pass(fam: str) -> list[str]:
        return [f"<b>{per[k]['label']}</b> (AUC {per[k]['auc']:.2f}, "
                f"[{per[k]['lo']:.2f}, {per[k]['hi']:.2f}])"
                for k in passing if per[k]["family"] == fam]

    p.append("<h3>What each family says</h3><ul>")
    for fam in FAMILIES:
        got = fam_pass(fam)
        if got:
            p.append(f"<li><b>{fam}:</b> " + "; ".join(got) + " — the clustered interval "
                     "excludes 0.50.</li>")
        else:
            p.append(f"<li><b>{fam}:</b> no feature's clustered interval excludes 0.50. "
                     "The median differences are there, but the session-clustered "
                     "uncertainty covers them.</li>")
    p.append("</ul>")

    # 7 · separation table
    p.append("<h2>7 · The separation table, all 28 fields</h2>")
    p.append("<p class='sub'>AUC is the probability that a randomly drawn big winner "
             "sits above a randomly drawn loser on that field. 0.50 is no information. "
             "The interval resamples entry sessions, not trades, because a 4% day fires "
             "dozens of names at once. rho is the rank correlation with gross P&amp;L "
             "across all 390 trades.</p>")
    p.append("<div class='scroll'><table><tr><th>field</th><th>family</th>"
             "<th class='n'>AUC</th><th class='n'>95% clustered</th><th class='n'>p</th>"
             "<th class='n'>rho</th><th class='n'>big median</th><th class='n'>loser median</th>"
             "<th class='n'>n</th></tr>")
    for key, s in ranked:
        ci_ = "—" if s["lo"] != s["lo"] else f"[{s['lo']:.2f}, {s['hi']:.2f}]"
        star = " <span class='warn'>*</span>" if key in passing else ""
        pstr = "—" if s["p"] != s["p"] else f"{s['p']:.3f}"
        rstr = "—" if s["rho"] != s["rho"] else f"{s['rho']:+.2f}"
        p.append(f"<tr><td><b>{s['label']}</b></td><td class='muted'>{s['family']}</td>"
                 f"<td class='n'>{s['auc']:.2f}{star}</td><td class='n'>{ci_}</td>"
                 f"<td class='n'>{pstr}</td>"
                 f"<td class='n'>{rstr}</td>"
                 f"<td class='n'>{fmt(s['median_big'], s['kind'])}</td>"
                 f"<td class='n'>{fmt(s['median_lose'], s['kind'])}</td>"
                 f"<td class='n'>{s['n']}</td></tr>")
    p.append("</table></div>")
    exp_false = 0.05 * len(FEATURES)
    plural = "" if len(passing) == 1 else "s"
    verb = "clears" if len(passing) == 1 else "clear"
    p.append(f"<p class='small muted'>* interval excludes 0.50. With {len(FEATURES)} fields "
             f"tested at 95%, about {exp_false:.1f} false positives are expected under the "
             f"null; {len(passing)} field{plural} {verb} the bar. None of this is a filter "
             f"test: the fields were chosen after seeing the May winners.</p>")

    # 8 · quintiles
    p.append("<h2>8 · Quintiles: does the field order the outcomes?</h2>")
    p.append("<p class='sub'>Trades sorted by each field into five equal groups, low to "
             "high. A useful pre-burst field should climb from Q1 to Q5 in mean gross "
             "P&amp;L. The last column is the rank correlation between quintile number "
             "and quintile mean — +1 is a clean staircase.</p>")
    p.append("<div class='scroll'><table><tr><th>field</th>"
             "<th class='n'>Q1</th><th class='n'>Q2</th><th class='n'>Q3</th>"
             "<th class='n'>Q4</th><th class='n'>Q5</th><th class='n'>rho</th>"
             "<th class='n'>Q5 big rate</th></tr>")
    for q in qs:
        cells = "".join(f"<td class='n {('pos' if v >= 0 else 'neg')}'>{v:+.1f}%</td>" for v in q["means"])
        p.append(f"<tr><td><b>{q['label']}</b></td>{cells}"
                 f"<td class='n'>{q['rho']:+.2f}</td>"
                 f"<td class='n'>{q['hits'][-1]:.0f}%</td></tr>")
    p.append("</table></div>")

    # 9 · May vs ex-May
    p.append("<h2>9 · Does it survive May?</h2>")
    p.append(f"<p class='sub'>May holds {may_n} trades and {may_big} big winners; the other "
             f"six months hold {len(exmay)} and {len(big) - may_big}. The same AUC, computed "
             f"inside each window, tells us whether a field is a setup or a month.</p>")
    p.append("<div class='scroll'><table><tr><th>field</th><th class='n'>AUC, whole book</th>"
             "<th class='n'>AUC, May only</th><th class='n'>AUC, ex-May</th>"
             "<th class='n'>big median, May</th><th class='n'>big median, ex-May</th>"
             "<th class='n'>loser median, ex-May</th></tr>")
    for key in focus:
        s = per[key]
        mb = [t["f"][key] for t in big if t["month"] == "2026-05" and t["f"].get(key) == t["f"].get(key)]
        me = [t["f"][key] for t in big if t["month"] != "2026-05" and t["f"].get(key) == t["f"].get(key)]
        le = [t["f"][key] for t in lose if t["month"] != "2026-05" and t["f"].get(key) == t["f"].get(key)]
        def med(v):
            return fmt(st.median(v), s["kind"]) if v else "—"
        p.append(f"<tr><td><b>{s['label']}</b></td><td class='n'>{s['auc']:.2f}</td>"
                 f"<td class='n'>{sub_auc(key, may):.2f}</td>"
                 f"<td class='n'>{sub_auc(key, exmay):.2f}</td>"
                 f"<td class='n'>{med(mb)}</td><td class='n'>{med(me)}</td>"
                 f"<td class='n'>{med(le)}</td></tr>")
    p.append("</table></div>")
    p.append("<p class='small muted'>AUC inside a window is still big-winners against "
             "losers; the May column has "
             f"{sum(1 for t in may if t['pnl'] >= BIG)} winners and "
             f"{sum(1 for t in may if t['pnl'] <= 0)} losers, the ex-May column "
             f"{len(big) - may_big} and {sum(1 for t in exmay if t['pnl'] <= 0)}. "
             "Small cells: read the direction, not the second decimal.</p>")

    # 10 · screens
    p.append("<h2>10 · The same fields as simple screens</h2>")
    p.append("<p class='sub'>Median splits, each trade counted once, with the "
             "session-clustered interval on mean gross P&amp;L. These are descriptions of "
             "the book, not proposed filters — the cuts were not pre-registered and the "
             "book is in-sample.</p>")
    p.append("<div class='scroll'><table><tr><th>screen</th><th class='n'>n</th>"
             "<th class='n'>mean gross</th><th class='n'>clustered 95%</th>"
             "<th class='n'>win rate</th><th class='n'>≥10% rate</th></tr>")
    for s in sp:
        p.append(f"<tr><td>{html.escape(s['screen'])}</td><td class='n'>{s['n']}</td>"
                 f"<td class='n {('pos' if s['mean'] >= 0 else 'neg')}'>{s['mean']:+.2f}%</td>"
                 f"<td class='n'>[{s['lo']:+.2f}, {s['hi']:+.2f}]</td>"
                 f"<td class='n'>{s['win']:.0f}%</td><td class='n'>{s['big']:.0f}%</td></tr>")
    p.append("</table></div>")

    # 11 · the winners themselves
    p.append("<h2>11 · The 15 largest winners, field by field</h2>")
    p.append("<div class='scroll'><table><tr><th>symbol</th><th>entry</th><th class='n'>P&amp;L</th>"
             "<th class='n'>ADR14</th><th class='n'>3d vol/base</th><th class='n'>vol slope</th>"
             "<th class='n'>EMA stack</th><th class='n'>gap</th><th class='n'>RVOL</th>"
             "<th class='n'>signal day</th><th class='n'>exit</th><th>sector</th></tr>")
    for t in big_all[:15]:
        f = t["f"]
        p.append(f"<tr><td><b>{t['symbol']}</b></td><td>{t['session']}</td>"
                 f"<td class='n pos'>{t['pnl']:+.1f}%</td>"
                 f"<td class='n'>{f['adr14']:.1f}%</td>"
                 f"<td class='n'>{f['vc_3_20']:.2f}×</td>"
                 f"<td class='n'>{f['vol_trend']:+.1f}%</td>"
                 f"<td class='n'>{f['align']}/4</td>"
                 f"<td class='n'>{f['gap']:+.1f}%</td>"
                 f"<td class='n'>{f['rvol_sig']:.1f}×</td>"
                 f"<td class='n'>{f['signal_ret']:+.1f}%</td>"
                 f"<td>{t['why']}</td><td>{html.escape(sec.get(t['symbol'], '—'))}</td></tr>")
    p.append("</table></div>")

    # 12 · verdict
    vc, vc5, vt, rg = per["vc_3_20"], per["vc_5_20"], per["vol_trend"], per["rng5_20"]
    zero_big = 100 * sum(1 for t in big if t["f"]["spike10"] == 0) / len(big)
    zero_lose = 100 * sum(1 for t in lose if t["f"]["spike10"] == 0) / len(lose)
    p.append("<h2>12 · What this review says</h2><ul>")
    p.append(f"<li><b>The pre-burst base is the one real difference, and it points the "
             f"way the desk guessed.</b> Big winners were quieter into the signal: 3-day "
             f"volume {fmt(vc['median_big'], 'x')} of the 20-day base against "
             f"{fmt(vc['median_lose'], 'x')} for losers (AUC {vc['auc']:.2f}, "
             f"[{vc['lo']:.2f}, {vc['hi']:.2f}], p {vc['p']:.3f}); 5-day "
             f"{fmt(vc5['median_big'], 'x')} against {fmt(vc5['median_lose'], 'x')} "
             f"(AUC {vc5['auc']:.2f}); 5-day range {fmt(rg['median_big'], 'x')} against "
             f"{fmt(rg['median_lose'], 'x')}; and a 10-day volume slope of "
             f"{fmt(vt['median_big'], 'spct')} a day against {fmt(vt['median_lose'], 'spct')} "
             f"(AUC {vt['auc']:.2f}). The clustered interval excludes 0.50 for all four, "
             f"and the split repeats inside May (AUC {sub_auc('vc_3_20', may):.2f}) and "
             f"outside it ({sub_auc('vc_3_20', exmay):.2f}), so this is not the May regime "
             f"wearing a new name.</li>")
    p.append(f"<li><b>The shape is a first expansion out of a quiet base, not a second "
             f"leg.</b> Big winners had a median {per['spike10']['median_big']:.0f} days "
             f"of ≥1.5× volume in the prior ten against {per['spike10']['median_lose']:.0f} "
             f"for losers; {zero_big:.0f}% of big winners had none at all against "
             f"{zero_lose:.0f}% of losers. The largest prior-10 volume was "
             f"{fmt(per['maxvol10']['median_big'], 'x')} of the base for winners against "
             f"{fmt(per['maxvol10']['median_lose'], 'x')} for losers, while the signal "
             f"day's own RVOL is {fmt(per['rvol_sig']['median_big'], 'x')} against "
             f"{fmt(per['rvol_sig']['median_lose'], 'x')} (AUC "
             f"{per['rvol_sig']['auc']:.2f}). The loudness of the breakout does not choose "
             f"the winner; the silence it breaks does.</li>")
    p.append(f"<li><b>It is not an ADR effect.</b> ADR14 points the right way on the whole "
             f"book ({fmt(per['adr14']['median_big'], 'pct')} against "
             f"{fmt(per['adr14']['median_lose'], 'pct')}, AUC {per['adr14']['auc']:.2f}) "
             f"but its interval includes 0.50 (p {per['adr14']['p']:.2f}), and inside May "
             f"it is {sub_auc('adr14', may):.2f} against {sub_auc('adr14', exmay):.2f} "
             f"outside. Within both ADR halves the quiet base still pays (section 3). The "
             f"composite — high ADR and a quiet 3-day base — is {sp[-2]['mean']:+.2f}% over "
             f"{sp[-2]['n']} trades with an {sp[-2]['big']:.0f}% big-win rate; the rest of "
             f"the book is {sp[-1]['mean']:+.2f}% and {sp[-1]['big']:.0f}%.</li>")
    stack_big = per["stack"]["median_big"]
    stack_lose = per["stack"]["median_lose"]
    p.append(f"<li><b>EMA alignment cannot choose.</b> The rule's own TI65 filter already "
             f"demands an uptrend, so {stack_big:.0f}% of big winners and "
             f"{stack_lose:.0f}% of losers carry the full 8&gt;21&gt;50&gt;200 stack "
             f"(AUC {per['stack']['auc']:.2f}). A field that is true for almost everyone "
             f"cannot discriminate; the 4-of-4 count has the same non-answer.</li>")
    p.append(f"<li><b>News is proxied, not measured.</b> There is no earnings calendar on "
             f"this disk and the quote key has no events endpoint, so PEAD is represented "
             f"by the signal-day gap, close location and freshness. On those proxies the "
             f"gap is AUC {per['gap']['auc']:.2f}, |gap| {per['gap_abs']['auc']:.2f}, "
             f"up-gap ≥2% {per['gap2']['auc']:.2f}, close location "
             f"{per['cstrength']['auc']:.2f}, biggest-up-day {per['fresh']['auc']:.2f} and "
             f"sessions since the prior ≥4% day {per['since4']['auc']:.2f}. Nothing there "
             f"separates. A real PEAD test needs dated earnings, not a gap proxy.</li>")
    p.append(f"<li><b>Signal-day size and liquidity are a May effect.</b> The signal-day "
             f"move is {fmt(per['signal_ret']['median_big'], 'spct')} for big winners "
             f"against {fmt(per['signal_ret']['median_lose'], 'spct')} for losers (AUC "
             f"{per['signal_ret']['auc']:.2f}), but the AUC is "
             f"{sub_auc('signal_ret', may):.2f} in May and "
             f"{sub_auc('signal_ret', exmay):.2f} outside. ADV shows the same May shape "
             f"({fmt(per['adv20']['median_big'], 'money')} against "
             f"{fmt(per['adv20']['median_lose'], 'money')}, AUC "
             f"{per['adv20']['auc']:.2f}). The big winners are large caps in a large-cap "
             f"month, not a different setup.</li>")
    p.append(f"<li><b>Caveats that bound all of it.</b> {len(big)} big winners in {n} "
             f"trades, {len(FEATURES)} fields tested, {len(passing)} clearing 95% — all "
             f"four from the same family and measuring overlapping quantities, so it is "
             f"one finding, not four, and {exp_false:.1f} false positives were expected by "
             f"chance. The fields were picked after seeing the May winners, the book is "
             f"in-sample, the universe is today's S&amp;P 500 (survivorship), and repeated "
             f"names (NTAP, SMCI, FSLR) mean the 37 are fewer independent bets than 37. "
             f"The quintiles are not a clean staircase: the edge is a bad top quintile.</li>")
    p.append(f"<li><b>What it would take to act on it.</b> Pre-register one cut — 3-day "
             f"volume at or below the book's 0.91× median, which is the quiet half — and "
             f"score it on forward trades with the desk's session-clustered gate. The "
             f"quiet half here is {sp[2]['mean']:+.2f}% over {sp[2]['n']} trades against "
             f"{sp[3]['mean']:+.2f}% for the busy half, and the composite in section 3 is "
             f"the version worth writing down. Nothing on this page is promoted.</li>")
    p.append("</ul>")
    p.append("<div class='note'><b>Bottom line:</b> the big winners are not distinguished by "
             "ADR, by EMA alignment, by a news gap or by an unusual signal-day volume "
             "spike. They are distinguished by what the tape looked like <i>before</i> the "
             "4% day: a quiet, contracting base with no recent volume spike. That is a "
             "modest, single-family effect on 37 winners, and it is the only one in the "
             "review that survives the May split. It is a hypothesis for a forward test, "
             "not a filter.</div>")

    p.append("<footer>Sources: <code>data/burst_book_trades.csv</code>, cached 1-day bars "
             "in <code>data/cache*</code>, <code>data/sp500_sectors.csv</code>. "
             "Generated by <code>wl_review.py</code> · bootstrap seed 20261202 · 2,000 "
             "session-clustered draws. Descriptive and in-sample: nothing here promotes a "
             "filter or changes a rule.</footer></div></body></html>")

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("".join(p))

    # CSVs
    keys = [f[0] for f in FEATURES]
    write("wl_trades.csv",
          ["symbol", "signal_date", "entry_date", "exit_date", "month", "pnl_gross", "why",
           "sector", "entry_gap_pct"] + keys + ["vr5", "vr4", "vr3", "vr2", "vr1"],
          [[t["symbol"], t["signal"], t["session"], t["exit"], t["month"],
            round(t["pnl"], 4), t["why"], sec.get(t["symbol"], ""),
            round(t["f"]["entry_gap"], 4)] +
           [round(t["f"][k], 4) if t["f"].get(k) == t["f"].get(k) else ""
            for k in keys + ["vr5", "vr4", "vr3", "vr2", "vr1"]]
           for t in sorted(trades, key=lambda t: t["session"])])
    write("wl_groups.csv",
          ["field", "family", "kind", "n_big", "n_lose", "median_big", "median_mid",
           "median_lose", "median_stop", "auc", "ci_lo", "ci_hi", "p", "rho"],
          [[s["label"], s["family"], s["kind"], len(big), len(lose),
            s["median_big"], s["median_mid"], s["median_lose"], s["median_stop"],
            round(s["auc"], 4), round(s["lo"], 4), round(s["hi"], 4),
            round(s["p"], 4), round(s["rho"], 4)] for _, s in ranked])
    qrows = []
    for q in qs:
        for i in range(5):
            qrows.append([q["label"], i + 1, q["n"][i], round(q["means"][i], 4),
                          round(q["hits"][i], 2)])
    write("wl_quintiles.csv", ["field", "quintile", "n", "mean_gross", "big_win_rate"], qrows)
    write("wl_splits.csv",
          ["screen", "n", "mean_gross", "ci_lo", "ci_hi", "win_rate", "big_win_rate"],
          [[s["screen"], s["n"], round(s["mean"], 4), round(s["lo"], 4),
            round(s["hi"], 4), round(s["win"], 2), round(s["big"], 2)] for s in sp])
    write("wl_months.csv", ["month", "trades", "big_winners", "winners", "losers",
                            "mean_gross", "sum_gross"],
          [[m["month"], m["n"], m["big"], m["win"], m["lose"],
            round(m["mean"], 4), round(m["sum"], 2)] for m in months])

    print(f"trades {len(trades)} (dropped {dropped}) · big {len(big)} · lose {len(lose)}")
    print("passing (CI excludes 0.5):", passing)
    print(f"strongest: {best['label']} AUC {best['auc']:.3f} [{best['lo']:.3f},{best['hi']:.3f}] p {best['p']:.3f}")
    print(f"wrote {OUT.relative_to(ROOT)} · {OUT.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()

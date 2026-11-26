#!/usr/bin/env python3
"""Pre-market volume for the gap-band trades, from Polygon (Massive) aggregates.

Why: Yahoo returns pre-market OHLC but 0.0 volume on every pre/post bar, so the
55-trade sample has never had a pre-market volume input. Polygon's free
"Stocks Basic" plan includes 5-minute aggregates with 2 years of history and
5 API calls/minute, and its aggregates endpoint returns extended-hours bars
(there is no RTH-only switch on it). One call per symbol covers the whole
window, so the 51 symbols in the population cost ~11 minutes at the free rate.

Caveat to keep in mind when reading the numbers: Polygon builds aggregates
only from "qualifying" trades, and most extended-hours prints carry sale
conditions, so pre-market aggregate volume undercounts true pre-market volume.
It is consistent across symbols and days, but it is not the consolidated tape.

Setup (the key is read from the environment, never from this file):
    export POLYGON_API_KEY=...          # or set it in Freebuff Settings -> Secrets

Usage:
    python premarket_volume.py --selftest     # no network, no key: verifies the math
    python premarket_volume.py --limit 3      # cheap smoke test with a real key
    python premarket_volume.py                # full panel + report
    python premarket_volume.py --refresh      # ignore the cached bars
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from index_kill_check import population, run
from premarket_check import terciles, spearman

DATA_DIR = Path(__file__).resolve().parent / "data"
BAR_DIR = DATA_DIR / "pm_volume"
LOCAL_PM = DATA_DIR / "pm_hist"
LOCAL_RTH = DATA_DIR / "pm_5m"
PANEL = DATA_DIR / "pm_volume_features.csv"
NY = ZoneInfo("America/New_York")
RTH_OPEN = dtime(9, 30)
PM_START = dtime(4, 0)
RTH_CLOSE = dtime(16, 0)
HOSTS = ("https://api.polygon.io", "https://api.massive.com")
UA = {"User-Agent": "Mozilla/5.0 (compatible; premarket-volume/1.0)"}
KEY_VARS = ("POLYGON_API_KEY", "MASSIVE_API_KEY")


# --------------------------------------------------------------------------- #
# Auth
# --------------------------------------------------------------------------- #
def api_key() -> str | None:
    """The bare key, also accepting a copied docs query URL that embeds it."""
    for name in KEY_VARS:
        v = os.environ.get(name, "").strip()
        if not v:
            continue
        if "apiKey=" in v or v.lower().startswith(("http://", "https://")):
            m = re.search(r"[?&]apiKey=([^&\s]+)", v)
            if not m:
                print(f"{name} looks like a URL with no apiKey parameter; "
                      "store just the key string instead")
                continue
            v = urllib.parse.unquote(m.group(1)).strip()
        if v:
            return v
    return None


def explain_setup() -> None:
    print("No API key found in the environment.\n")
    print("  needed : a free Polygon.io (Massive) key — Stocks Basic plan,")
    print("           minute aggregates, 5 calls/minute, 2 years of history")
    print("  env var: POLYGON_API_KEY (the value is never written to disk)")
    print("  where  : Freebuff -> Settings -> Secrets -> POLYGON_API_KEY")
    print("           (local runs: export POLYGON_API_KEY=... in your shell)\n")
    print("Once it is set, run:  python3 premarket_volume.py --limit 3")
    print("to smoke-test the feed, then  python3 premarket_volume.py  for the panel.")


# --------------------------------------------------------------------------- #
# Fetch
# --------------------------------------------------------------------------- #
class RateLimit:
    """Polygon's free tier is 5 requests/minute; stay under it."""

    def __init__(self, rpm: float) -> None:
        self.interval = 60.0 / rpm if rpm > 0 else 0.0
        self.last = 0.0

    def wait(self) -> None:
        if self.interval:
            delta = time.time() - self.last
            if delta < self.interval:
                time.sleep(self.interval - delta + random.uniform(0.0, 0.6))
        self.last = time.time()


def build_url(symbol: str, start_ms: int, end_ms: int, key: str, host: str) -> str:
    return (
        f"{host}/v2/aggs/ticker/{urllib.parse.quote(symbol)}"
        f"/range/5/minute/{start_ms}/{end_ms}"
        f"?adjusted=false&sort=asc&limit=50000&apiKey={urllib.parse.quote(key)}"
    )


def request_json(url: str, retries: int = 4) -> dict:
    for attempt in range(retries):
        try:
            raw = urllib.request.urlopen(
                urllib.request.Request(url, headers=UA), timeout=45).read()
            return json.loads(raw)
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode()[:200]
            except Exception:
                pass
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                wait = 15.0 * (attempt + 1) if exc.code == 429 else 4.0 * (attempt + 1)
                print(f"    HTTP {exc.code}; waiting {wait:.0f}s")
                time.sleep(wait)
                continue
            raise SystemExit(f"HTTP {exc.code} from Polygon: {body or exc.reason}")
        except (urllib.error.URLError, KeyError, IndexError) as exc:
            if attempt == retries - 1:
                raise ConnectionError(str(exc))
            time.sleep(2.0 * (attempt + 1))
    raise ConnectionError("no response after retries")


def fetch_symbol(symbol: str, start_ms: int, end_ms: int, key: str,
                 limiter: RateLimit) -> list[dict]:
    """All 5-minute bars for one symbol, trying each host in turn."""
    last: Exception | None = None
    for host in HOSTS:
        try:
            return _fetch_from(symbol, start_ms, end_ms, key, limiter, host)
        except ConnectionError as exc:
            last = exc
            print(f"    {host} unreachable ({exc}); trying next host")
    raise SystemExit(f"all Polygon hosts failed: {last}")


def _fetch_from(symbol: str, start_ms: int, end_ms: int, key: str,
                limiter: RateLimit, host: str) -> list[dict]:
    """All 5-minute bars from one host over the window, paging next_url."""
    bars: list[dict] = []
    url = build_url(symbol, start_ms, end_ms, key, host)
    pages = 0
    while url and pages < 20:
        limiter.wait()
        payload = request_json(url)
        pages += 1
        for r in payload.get("results") or []:
            bars.append({"t": int(r["t"]), "o": float(r["o"]), "h": float(r["h"]),
                         "l": float(r["l"]), "c": float(r["c"]),
                         "v": float(r.get("v") or 0.0),
                         "vw": float(r.get("vw") or r["c"]),
                         "n": float(r.get("n") or 0)})
        url = payload.get("next_url")
        # Pages carry ~11k bars whatever `limit` asks for, so a multi-month
        # window costs several requests per symbol on the 5/min free plan.
        if url and "apiKey=" not in url:
            url = f"{url}&apiKey={urllib.parse.quote(key)}"
    if not bars:
        print(f"  {symbol}: no bars returned")
    return bars


def window(trades: pd.DataFrame, lookback: int = 60) -> tuple[int, int]:
    """Whole-symbol history: `lookback` calendar days of baseline before the
    first trade session, through the last one. One request covers it all."""
    lo = min(trades.session) - timedelta(days=lookback)
    hi = max(trades.session) + timedelta(days=1)
    start = datetime.combine(lo, PM_START, tzinfo=NY)
    end = datetime.combine(hi, RTH_CLOSE, tzinfo=NY)
    return int(start.timestamp() * 1000), int(end.timestamp() * 1000)


def load_local(symbol: str) -> list[dict] | None:
    """Bars for one symbol from the caches `pm_history.py` writes.

    Pre-market bars (04:00-09:25) come from data/pm_hist, the regular session
    from data/pm_5m; `session_features` needs both to split a session.
    """
    parts: list[dict] = []
    for directory in (LOCAL_PM, LOCAL_RTH):
        path = directory / f"{symbol.replace('^', '_').replace('/', '_')}.json"
        if not path.exists():
            continue
        try:
            parts.extend(json.loads(path.read_text()).get("bars") or [])
        except (json.JSONDecodeError, KeyError):
            return None
    return parts or None


def load_symbol(symbol: str, start_ms: int, end_ms: int, key: str,
                limiter: RateLimit, refresh: bool) -> list[dict]:
    BAR_DIR.mkdir(parents=True, exist_ok=True)
    path = BAR_DIR / f"{symbol.replace('/', '_')}.json"
    if path.exists() and not refresh:
        try:
            cached = json.loads(path.read_text())
            if cached.get("from") == start_ms and cached.get("to") == end_ms:
                return cached["bars"]
        except (json.JSONDecodeError, KeyError):
            pass
    bars = fetch_symbol(symbol, start_ms, end_ms, key, limiter)
    path.write_text(json.dumps({"from": start_ms, "to": end_ms, "bars": bars}))
    return bars


# --------------------------------------------------------------------------- #
# Features
# --------------------------------------------------------------------------- #
def by_date(bars: list[dict]) -> dict[date, list[dict]]:
    out: dict[date, list[dict]] = {}
    for b in bars:
        dt = datetime.fromtimestamp(b["t"] / 1000, NY)
        out.setdefault(dt.date(), []).append({"time": dt.time(), **b})
    for v in out.values():
        v.sort(key=lambda x: x["t"])
    return out


def session_features(days: dict[date, list[dict]], symbol: str, sess: date,
                     side: int) -> dict | None:
    day = days.get(sess)
    if not day:
        return None
    pm = [b for b in day if PM_START <= b["time"] < RTH_OPEN]
    rth = [b for b in day if RTH_OPEN <= b["time"] < RTH_CLOSE]
    if not pm or not rth:
        return None
    pm_vol = sum(b["v"] for b in pm)
    rth_vol = sum(b["v"] for b in rth)
    open_px = rth[0]["o"]
    hi = max(b["h"] for b in pm)
    lo = min(b["l"] for b in pm)
    rng = hi - lo
    pos = (open_px - lo) / rng if rng > 0 else 0.5
    # pm_rvol: today's pre-market volume vs this symbol's median on the other
    # sessions in the window (all of them, not only trade days)
    others = []
    for d, bars in days.items():
        if d == sess:
            continue
        v = sum(b["v"] for b in bars if PM_START <= b["time"] < RTH_OPEN)
        if v > 0:
            others.append(v)
    return {
        "symbol": symbol, "session": sess, "side": side,
        "pm_vol": pm_vol,
        "pm_dollar": sum(b["v"] * b["vw"] for b in pm),
        "pm_trades": sum(b["n"] for b in pm),
        "pm_bars": len(pm),
        "pm_first_t": min(b["time"] for b in pm).strftime("%H:%M"),
        "rth_vol": rth_vol,
        "pm_share": pm_vol / (pm_vol + rth_vol) if pm_vol + rth_vol else np.nan,
        "pm_rvol": pm_vol / float(np.median(others)) if len(others) >= 10 else np.nan,
        "pm_move": (open_px / pm[0]["o"] - 1.0) * 100.0,
        "pm_range": rng / open_px * 100.0,
        "pm_pos": pos,
        "pm_at_edge": pos if side < 0 else 1.0 - pos,
        "n_days_baseline": len(others),
    }


def build_panel(trades: pd.DataFrame, refresh: bool = False,
                limit: int | None = None, lookback: int = 60,
                local: bool = False, out_path: "Path | None" = None) -> pd.DataFrame:
    key = None if local else api_key()
    if not local and not key:
        explain_setup()
        return pd.DataFrame()
    start_ms, end_ms = window(trades, lookback)
    limiter = RateLimit(rpm=5.0)
    symbols = sorted(trades.symbol.unique())
    if limit:
        symbols = symbols[:limit]
    rows = []
    print(f"window {datetime.fromtimestamp(start_ms/1000, NY):%Y-%m-%d} .. "
          f"{datetime.fromtimestamp(end_ms/1000, NY):%Y-%m-%d}, "
          f"{len(symbols)} symbols, 5 req/min")
    for i, sym in enumerate(symbols, 1):
        try:
            bars = (load_local(sym) if local
                    else load_symbol(sym, start_ms, end_ms, key, limiter, refresh))
            if local and bars is None:
                print(f"  {sym}: no local bars (run pm_history.py first)")
                continue
        except SystemExit:
            raise
        except Exception as exc:
            print(f"  {sym}: failed ({exc.__class__.__name__})")
            continue
        days = by_date(bars)
        hit = 0
        for r in trades[trades.symbol == sym].itertuples():
            f = session_features(days, sym, r.session, 1 if r.side == "LONG" else -1)
            if f:
                rows.append(f)
                hit += 1
        print(f"  {i}/{len(symbols)} {sym}: {len(bars)} bars, {len(days)} days, "
              f"{hit} session(s) matched")
    out = pd.DataFrame(rows)
    target = out_path or PANEL
    if len(out):
        out.to_csv(target, index=False)
        print(f"panel: {len(out)} rows -> {target.name}")
    return out


# --------------------------------------------------------------------------- #
# Report
# --------------------------------------------------------------------------- #
FEATS = ["pm_rvol", "pm_share", "pm_dollar", "pm_vol", "pm_trades", "pm_at_edge"]


def cluster_ci(df: pd.DataFrame, stat, n_boot: int = 3000) -> tuple[float, float, float]:
    """Session-clustered bootstrap CI for any statistic of the traded book.

    Resamples whole sessions with replacement. Row positions per session are
    precomputed so each draw is one fancy-index instead of 18 boolean masks.
    """
    rng = np.random.default_rng(7)
    codes, _ = pd.factorize(df.session)
    groups = [np.flatnonzero(codes == k) for k in range(codes.max() + 1)]
    point = stat(df)
    draws = []
    for _ in range(n_boot):
        pick = rng.integers(0, len(groups), len(groups))
        sub = df.iloc[np.concatenate([groups[i] for i in pick])]
        v = stat(sub)
        if np.isfinite(v):
            draws.append(v)
    if not draws:
        return point, np.nan, np.nan
    return point, float(np.percentile(draws, 5)), float(np.percentile(draws, 95))


def ols(df: pd.DataFrame, y: str, xs: list[str]) -> None:
    """Tiny OLS with HC-free t stats, to ask whether a new column adds anything."""
    d = df.dropna(subset=[y] + xs)
    X = np.column_stack([np.ones(len(d))] + [d[c].values for c in xs])
    b, *_ = np.linalg.lstsq(X, d[y].values, rcond=None)
    resid = d[y].values - X @ b
    dof = max(len(d) - X.shape[1], 1)
    s2 = resid @ resid / dof
    try:
        cov = s2 * np.linalg.inv(X.T @ X)
        se = np.sqrt(np.diag(cov))
    except np.linalg.LinAlgError:
        se = np.full(len(b), np.nan)
    print(f"  pnl ~ {' + '.join(xs)}   (n={len(d)}, R2={1 - (resid @ resid) / ((d[y] - d[y].mean()) ** 2).sum():.3f})")
    for name, coef, err in zip(["const"] + xs, b, se):
        t = coef / err if err else np.nan
        print(f"    {name:16} {coef:+9.3f}  se {err:6.3f}  t {t:+5.2f}")


def report(df: pd.DataFrame) -> None:
    """df needs symbol, session, side, pnl and the pm_* columns."""
    if df.pm_vol.notna().sum() == 0:
        raise ValueError("no matched rows: the panel and the trades did not join")
    have = df.dropna(subset=["pm_rvol"])
    if not len(have):
        print("nothing to report")
        return
    print(f"\nmatched {len(have)}/{len(df)} trades "
          f"({have.session.nunique()} sessions, {have.symbol.nunique()} symbols)")

    # positive control: pre-market volume should relate to the size of the move
    print("\n=== positive control: does pm_rvol track activity we already know? ===")
    for c in ("bar_pct", "open_range_pct", "gap_pct", "rvol"):
        if c in have:
            print(f"  pm_rvol vs {c:15} rank corr {spearman(have.pm_rvol, have[c]):+.2f}")

    print("\n=== trade level: winners vs losers ===")
    print(f"{'feature':11} {'winners':>10} {'losers':>10} {'spearman':>9}")
    for f in FEATS:
        w = have[have.pnl > 0][f].mean()
        l = have[have.pnl <= 0][f].mean()
        print(f"{f:11} {w:10.2f} {l:10.2f} {spearman(have[f], have.pnl):+9.2f}")

    for f in ("pm_rvol", "pm_share"):
        t = terciles(have, f)
        if len(t):
            print(f"\n=== fade P&L by {f} tercile ===")
            print(t.to_string())

    print("\n=== session level: losing days vs winning days ===")
    s = have.groupby("session").agg(pm_rvol=("pm_rvol", "median"),
                                    pm_share=("pm_share", "median"),
                                    n=("pnl", "size"), fade=("pnl", "mean"))
    s["kind"] = np.where(s.fade > 0, "win", "loss")
    print(s.groupby("kind")[["pm_rvol", "pm_share", "fade"]].mean().round(2).to_string())
    print(f"\nsession corr, fade P&L vs median pm_rvol: "
          f"{spearman(s.pm_rvol, s.fade):+.2f}")

    # does pre-market volume add anything the existing features miss?
    print("\n=== does pm_share add anything beyond rvol and gap size? ===")
    for xs in (["rvol"], ["rvol", "pm_share"], ["rvol", "gap_pct", "pm_share"],
               ["rvol", "gap_pct", "pm_vol"]):
        if all(x in have for x in xs):
            ols(have, "pnl", xs)

    # would cutting the noisiest pre-market names have helped?
    print("\n=== filters, with session-clustered CIs ===")
    for feat, q, tail, label in (("pm_rvol", 2 / 3, "busy", "busiest pre-market"),
                                 ("pm_share", 1 / 3, "low", "quietest pre-market"),
                                 ("pm_vol", 2 / 3, "busy", "highest pre-market volume")):
        d = have.dropna(subset=[feat]).copy()
        if len(d) < 20:
            continue
        cut = d[feat].quantile(q)
        d["flag"] = d[feat] > cut if tail == "busy" else d[feat] < cut
        keep, gone = d[~d.flag], d[d.flag]
        delta, lo, hi = cluster_ci(d, lambda x: x[~x.flag].pnl.mean() - x.pnl.mean())
        print(f"  cut {label} tercile ({feat} {'>' if tail == 'busy' else '<'} {cut:.2f}):")
        print(f"    cut:  n={len(gone):2d}, mean {gone.pnl.mean():+.2f}%, win {(gone.pnl>0).mean()*100:.0f}%")
        print(f"    kept: n={len(keep):2d}, mean {keep.pnl.mean():+.2f}%, win {(keep.pnl>0).mean()*100:.0f}%")
        print(f"    delta {delta:+.2f}%/trade 90% CI [{lo:+.2f}, {hi:+.2f}]  |  "
              f"total {d.pnl.sum():+.1f} -> {keep.pnl.sum():+.1f}")

    print("\n=== rank correlations with P&L, session-clustered CIs ===")
    for f in FEATS:
        c, lo, hi = cluster_ci(have.dropna(subset=[f]),
                               lambda x, f=f: spearman(x[f], x.pnl))
        print(f"  {f:11} {c:+.2f}  90% CI [{lo:+.2f}, {hi:+.2f}]")

    # pm_vol is a share count, which mostly encodes the share price
    print("\n=== confound check: is pm_vol just the share price? ===")
    d = have.copy()
    d["px"] = d.pm_dollar / d.pm_vol
    print(f"  rank corr pm_vol vs implied price: {spearman(d.pm_vol, d.px):+.2f}")
    print(f"  rank corr pm_vol vs pm_dollar:     {spearman(d.pm_vol, d.pm_dollar):+.2f}")
    c, lo, hi = cluster_ci(d, lambda x: spearman(x.px, x.pnl))
    print(f"  rank corr price vs P&L:            {c:+.2f}  90% CI [{lo:+.2f}, {hi:+.2f}]")
    d["flag"] = d.px < d.px.quantile(1 / 3)
    delta, lo, hi = cluster_ci(d, lambda x: x[~x.flag].pnl.mean() - x.pnl.mean())
    print(f"  cutting the cheapest third of names: {delta:+.2f}%/trade  "
          f"90% CI [{lo:+.2f}, {hi:+.2f}]")
    d["log_vol"] = np.log(d.pm_vol.clip(lower=1))
    d["log_px"] = np.log(d.px.clip(lower=0.01))
    ols(d, "pnl", ["log_vol", "log_px"])

    print("\n=== sessions with a negative mean fade P&L ===")
    cols = [c for c in ("pm_rvol", "pm_share", "pm_vol", "pm_at_edge") if c in have]
    neg = have.groupby("session").filter(lambda g: g.pnl.mean() < 0)
    print(neg.groupby("session").agg(
        n=("pnl", "size"), fade=("pnl", "mean"), **{c: (c, "median") for c in cols}
    ).round(2).to_string())


# --------------------------------------------------------------------------- #
# Self-test (no network, no key)
# --------------------------------------------------------------------------- #
def selftest() -> int:
    """Build synthetic bars with known sums and check every derived field."""
    sess = date(2026, 10, 30)
    other = date(2026, 10, 29)
    bars = []

    def add(day, start, n, volume, price=100.0, step=5):
        for i in range(n):
            dt = datetime.combine(day, start, tzinfo=NY) + timedelta(minutes=step * i)
            bars.append({"t": int(dt.timestamp() * 1000), "o": price, "h": price + 1,
                         "l": price - 1, "c": price, "v": volume, "vw": price, "n": 2})

    add(sess, dtime(4, 0), 66, 100.0)       # 04:00-09:25 pre-market -> 6,600
    add(sess, dtime(9, 30), 78, 1000.0)     # regular session        -> 78,000
    for i in range(12):                     # 12 baseline days at 3,300 each
        d = other - timedelta(days=i)
        add(d, dtime(4, 0), 66, 50.0)
        add(d, dtime(9, 30), 78, 1000.0)
    days = by_date(bars)
    f = session_features(days, "TEST", sess, -1)
    assert f is not None, "features returned None"
    checks = {
        "pm_vol == 6600": (f["pm_vol"], 6600.0),
        "pm_bars == 66": (f["pm_bars"], 66),
        "rth_vol == 78000": (f["rth_vol"], 78000.0),
        "pm_share == 6600/84600": (f["pm_share"], 6600 / 84600),
        "pm_rvol == 6600/3300": (f["pm_rvol"], 2.0),
        "pm_trades == 132": (f["pm_trades"], 132),
        "baseline days == 12": (f["n_days_baseline"], 12),
    }
    bad = {k: v for k, v in checks.items()
           if not np.isclose(v[0], v[1], rtol=1e-6)}
    for k, v in checks.items():
        print(f"  {'ok ' if k not in bad else 'FAIL'} {k}  (got {v[0]:.6g})")
    if bad:
        print(f"\n{len(bad)} feature check(s) failed")
        return 1

    # no pre-market bars for that session -> None, not a silent zero
    empty = by_date([b for b in bars if b["t"] not in
                     {x["t"] for x in days[sess] if x["time"] < RTH_OPEN}])
    assert session_features(empty, "TEST", sess, -1) is None, \
        "a session with no pre-market bars should be skipped"
    print("  ok  session without pre-market bars is skipped")

    # too few baseline days -> pm_rvol is NaN rather than a 2-day median
    thin = by_date([b for b in bars
                    if not (other - timedelta(days=4) <=
                            datetime.fromtimestamp(b["t"] / 1000, NY).date()
                            <= other - timedelta(days=2))])
    f2 = session_features(thin, "TEST", sess, -1)
    assert f2 is not None and np.isnan(f2["pm_rvol"]), \
        "pm_rvol should be NaN with too few baseline days"
    print(f"  ok  few baseline days -> pm_rvol NaN (had {f2['n_days_baseline']})")

    # the report path, on synthetic numbers merged with the real trade list
    trades = population()
    base = run(trades, None, False)
    rng = np.random.default_rng(7)
    fake = base.copy()
    fake["pm_rvol"] = rng.lognormal(0.0, 0.6, len(fake))
    fake["pm_share"] = rng.uniform(0.02, 0.25, len(fake))
    fake["pm_dollar"] = rng.lognormal(18, 1.0, len(fake))
    fake["pm_vol"] = rng.lognormal(13, 1.0, len(fake))
    fake["pm_trades"] = rng.lognormal(9, 1.0, len(fake))
    fake["pm_at_edge"] = rng.uniform(0, 1, len(fake))
    for c in ("rvol", "gap_pct", "bar_pct", "open_range_pct"):
        if c in trades:
            fake[c] = trades.set_index(["symbol", "session"]).loc[
                list(zip(fake.symbol, fake.session)), c].values
    print("\nreport() path on synthetic data:")
    report(fake)
    print("\nself-test passed (features and report path)")
    return 0


# --------------------------------------------------------------------------- #
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true",
                    help="ignore cached bars and re-fetch")
    ap.add_argument("--limit", type=int, default=None,
                    help="only fetch the first N symbols (smoke test)")
    ap.add_argument("--lookback", type=int, default=60,
                    help="baseline calendar days before the first session (default 60)")
    ap.add_argument("--reuse", action="store_true",
                    help="read the cached feature panel instead of fetching")
    ap.add_argument("--local", action="store_true",
                    help="read bars from data/pm_hist + data/pm_5m (no API calls)")
    ap.add_argument("--book", type=str, default=None,
                    help="trade book CSV with symbol, session, side, pnl "
                         "(default: the 21-session book)")
    ap.add_argument("--selftest", action="store_true",
                    help="verify the feature math without network or a key")
    args = ap.parse_args()

    if args.selftest:
        raise SystemExit(selftest())

    if args.book:
        book = pd.read_csv(args.book, parse_dates=["session"])
        book["session"] = book.session.dt.date
        trades = book
        base = book[["symbol", "session", "side", "pnl"]]
        print(f"book: {len(book)} trades over {book.session.nunique()} sessions "
              f"from {args.book}")
    else:
        trades = population()
        base = run(trades, None, False)
    panel_path = PANEL
    if args.book:
        panel_path = PANEL.with_name(PANEL.stem + "_ext.csv")
    if args.reuse and panel_path.exists():
        pm = pd.read_csv(panel_path)
        pm["session"] = pd.to_datetime(pm["session"]).dt.date
        print(f"panel: {len(pm)} rows from {panel_path.name}")
    else:
        pm = build_panel(trades, args.refresh, args.limit, args.lookback,
                         local=args.local, out_path=panel_path)
        if args.book and len(pm):
            print(f"panel saved -> {panel_path.name}")
    if not len(pm):
        raise SystemExit(0 if (args.local or api_key() is None) else 1)
    df = base.merge(pm.drop(columns=["side"]), on=["symbol", "session"], how="left")
    if df.pm_vol.isna().all():
        raise SystemExit("merge matched nothing: symbol/session keys do not line up")
    feat_cols = [c for c in ("rvol", "gap_pct", "bar_pct", "open_range_pct")
                 if c in trades]
    df = df.merge(trades[["symbol", "session"] + feat_cols],
                  on=["symbol", "session"], how="left")
    report(df)


if __name__ == "__main__":
    main()

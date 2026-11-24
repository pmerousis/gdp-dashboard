"""Measured entry VWAP from exchange-traded volume.

Why this file exists
--------------------
`fade_vwap_1m.py` states that `data/pm_1m` carries no volume, so T2's "VWAP" is a
typical-price estimator on five 1-minute bars. That limitation is not the vendor's:
the aggregate endpoints return `v` and `vw` on every bar, and the cache fetchers in
`fade_1min_study.py` / `fade_1m_refresh.py` / `pm_history.py` build their rows from
`o, h, l, c` only, dropping both fields. A 5-minute bar's `vw` is exactly the
trade-weighted average price of its five minutes, so the 09:35 bar's `vw` **is** the
09:35-09:40 entry VWAP. No quotes entitlement is needed for this; it is the same
aggregates endpoint the cache already uses.

What it does
------------
For each of the book's symbols it fetches 5-minute RTH bars over that symbol's book
span into `data/pm_5m_vol/{SYM}.json` (a new cache; `data/pm_5m` is not touched),
resumable and rate-limited, then:

- entry VWAP = `vw` of the 09:35 bar (the five minutes after the recorded print),
- exit VWAP  = `vw` of the 15:55 bar (secondary, exploratory only),
- re-prices every trade at the measured entry VWAP and exits at the book's close.

The T2 decision thresholds are the pre-registered ones and are not edited here:
PASS <= 5 bps, CONDITIONAL 5-15 bps, FAIL >= 15 bps. The signed drag used for the
verdict is the cost of the VWAP fill, `s * (vwap - price) / price`, s = +1 LONG,
-1 SHORT; the unsigned `(price - vwap)` version is reported beside it and labelled,
following the T2 sign correction. Cost is quoted at the measured floor (2.86 bps)
and at the 18 bps stress case; nothing here measures a quoted spread.

Writes data/fade_vwap_volume.csv, data/fade_vwap_volume.txt,
logs/fade_vwap_volume.log. Nothing existing is edited.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE = DATA / "pm_5m_vol"
LOG = ROOT / "logs" / "fade_vwap_volume.log"
OUT_CSV = DATA / "fade_vwap_volume.csv"
OUT_TXT = DATA / "fade_vwap_volume.txt"

NY = ZoneInfo("America/New_York")
HOST = "https://api.polygon.io"
ENTRY_MIN = 9 * 60 + 35      # 09:35 bar start -> 09:35-09:40 window
EXIT_MIN = 15 * 60 + 55      # 15:55 bar start -> 15:55-16:00 window
COST_FLOOR = 0.0286          # percent, measured round-trip floor (2.86 bps)
COST_STRESS = 0.18           # percent, the repo's 18 bps assumption
SEED = 20261123
RESAMPLES = 10_000

_lines: list[str] = []


def say(msg: str = "") -> None:
    print(msg, flush=True)
    _lines.append(msg)


def et(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, NY)


def minute_of_day(ms: int) -> int:
    t = et(ms)
    return t.hour * 60 + t.minute


# --------------------------------------------------------------------------- #
# Fetch / cache
# --------------------------------------------------------------------------- #
def api_key() -> str:
    from premarket_volume import api_key as _k

    k = _k()
    if not k:
        sys.exit("no Polygon key in the environment")
    return k


def fetch(sym: str, start: str, end: str, key: str) -> list[dict]:
    """5-minute aggregates including volume and vw, paginated."""
    url = (f"{HOST}/v2/aggs/ticker/{urllib.parse.quote(sym)}"
           f"/range/5/minute/{start}/{end}"
           f"?adjusted=false&sort=asc&limit=50000"
           f"&apiKey={urllib.parse.quote(key)}")
    bars: dict[int, dict] = {}
    pages = 0
    while url and pages < 12:
        payload = None
        for attempt in range(6):
            try:
                with urllib.request.urlopen(url, timeout=60) as resp:
                    payload = json.loads(resp.read())
                break
            except urllib.error.HTTPError as exc:
                if exc.code == 429:
                    time.sleep(20 * (attempt + 1))
                    continue
                raise
            except (TimeoutError, urllib.error.URLError) as exc:
                if attempt == 5:
                    raise
                time.sleep(5 * (attempt + 1))
        if payload is None:
            raise RuntimeError(f"{sym}: no payload")
        if payload.get("status") == "ERROR":
            raise RuntimeError(str(payload)[:200])
        pages += 1
        for r in payload.get("results") or []:
            if "v" not in r or "vw" not in r:
                raise RuntimeError(f"{sym}: bar without v/vw")
            bars[int(r["t"])] = {
                "t": int(r["t"]), "o": float(r["o"]), "h": float(r["h"]),
                "l": float(r["l"]), "c": float(r["c"]),
                "v": float(r["v"]), "vw": float(r["vw"]),
            }
        url = payload.get("next_url")
        if url and "apiKey=" not in url:
            url = f"{url}&apiKey={urllib.parse.quote(key)}"
    rth = [b for t, b in sorted(bars.items())
           if 9 * 60 + 30 <= minute_of_day(t) <= 16 * 60]
    return rth


def window_for(days: list) -> tuple[str, str]:
    lo = min(days) - timedelta(days=5)
    hi = max(days) + timedelta(days=2)
    return lo.isoformat(), hi.isoformat()


def covered(path: Path, start: str, end: str) -> bool:
    if not path.exists():
        return False
    try:
        head = json.loads(path.read_text())
    except json.JSONDecodeError:
        return False
    want_from = datetime.fromisoformat(start).replace(tzinfo=NY)
    want_to = datetime.fromisoformat(end).replace(tzinfo=NY)
    return (head.get("from", 1 << 62) <= int(want_from.timestamp() * 1000)
            and head.get("to", 0) >= int(want_to.timestamp() * 1000)
            and head.get("resolution") == "5m")


def get_symbol(sym: str, start: str, end: str, key: str) -> tuple[str, int, str]:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{sym}.json"
    if covered(path, start, end):
        return sym, -1, "cached"
    t0 = time.time()
    bars = fetch(sym, start, end, key)
    payload = {
        "symbol": sym, "resolution": "5m",
        "from": int(datetime.fromisoformat(start).replace(tzinfo=NY).timestamp() * 1000),
        "to": int(datetime.fromisoformat(end).replace(tzinfo=NY).timestamp() * 1000),
        "bars": bars,
    }
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload))
    tmp.replace(path)
    return sym, len(bars), f"{time.time() - t0:.1f}s"


# --------------------------------------------------------------------------- #
# Book and bars
# --------------------------------------------------------------------------- #
def read_book() -> pd.DataFrame:
    b = pd.read_csv(DATA / "fade_book_ext.csv", parse_dates=["session"])
    b["session"] = b.session.dt.date
    return b


def bars_for(sym: str) -> dict[int, dict]:
    path = CACHE / f"{sym}.json"
    if not path.exists():
        return {}
    payload = json.loads(path.read_text())
    return {int(b["t"]): b for b in payload["bars"]}


def bar_at(day, minute: int, frames: dict[int, dict]) -> dict | None:
    base = datetime(day.year, day.month, day.day, tzinfo=NY)
    ms = int((base + timedelta(minutes=minute)).timestamp() * 1000)
    return frames.get(ms)


# --------------------------------------------------------------------------- #
# Statistics
# --------------------------------------------------------------------------- #
def clustered_mean(x: pd.Series, session: pd.Series, seed: int = SEED
                   ) -> tuple[float, float, float]:
    d = pd.DataFrame({"x": x, "s": session}).dropna()
    if d.empty:
        return np.nan, np.nan, np.nan
    g = d.groupby("s")["x"].agg(["sum", "count"])
    sums, counts = g["sum"].to_numpy(float), g["count"].to_numpy(float)
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(sums), size=(RESAMPLES, len(sums)))
    means = sums[idx].sum(axis=1) / counts[idx].sum(axis=1)
    return float(sums.sum() / counts.sum()), *np.percentile(means, [2.5, 97.5])


def verdict(drag_bps: float, lo: float, hi: float) -> str:
    if np.isnan(drag_bps):
        return "NO DATA"
    if drag_bps <= 5:
        return "PASS"
    if drag_bps < 15:
        return "CONDITIONAL"
    return "FAIL"


def fmt(mu: float, lo: float, hi: float) -> str:
    return f"{mu:+7.2f} [{lo:+7.2f}, {hi:+7.2f}]"


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--fetch-only", action="store_true")
    args = ap.parse_args()

    book = read_book()
    spans = (book.groupby("symbol").session.agg(["min", "max"])
             .apply(lambda r: window_for([r["min"], r["max"]]), axis=1))
    say(f"fade_vwap_volume  book {len(book)} trades / {book.session.nunique()} "
        f"sessions / {book.symbol.nunique()} symbols")
    say(f"cache {CACHE}")

    key = api_key()
    todo = [(s, *spans[s]) for s in spans.index
            if not covered(CACHE / f"{s}.json", *spans[s])]
    say(f"symbols to fetch: {len(todo)} (cached {len(spans) - len(todo)})")
    if todo:
        t0 = time.time()
        done = 0
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futs = {pool.submit(get_symbol, s, a, z, key): s for s, a, z in todo}
            for fut in as_completed(futs):
                sym = futs[fut]
                try:
                    _, n, note = fut.result()
                    done += 1
                    if n >= 0:
                        say(f"  [{done}/{len(todo)}] {sym:6s} {n:5d} bars  {note}")
                except Exception as exc:  # noqa: BLE001 - reported, not raised
                    say(f"  {sym:6s} FAILED {type(exc).__name__}: {exc}")
        say(f"fetch elapsed {time.time() - t0:.0f}s")
    if args.fetch_only:
        LOG.parent.mkdir(exist_ok=True)
        LOG.write_text("\n".join(_lines) + "\n")
        return 0

    frames = {s: bars_for(s) for s in spans.index}
    rows = []
    for r in book.itertuples():
        f = frames.get(r.symbol, {})
        eb = bar_at(r.session, ENTRY_MIN, f)
        xb = bar_at(r.session, EXIT_MIN, f)
        if eb is None or eb["v"] <= 0:
            rows.append({"symbol": r.symbol, "session": r.session, "side": r.side,
                         "price": r.price, "book_pnl": r.pnl, "gap_pct": r.gap_pct})
            continue
        sign = 1.0 if r.side == "LONG" else -1.0
        vwap = eb["vw"]
        close = xb["c"] if xb is not None else np.nan
        rows.append({
            "symbol": r.symbol, "session": r.session, "side": r.side,
            "gap_pct": r.gap_pct, "price": r.price, "vwap": vwap,
            "entry_vol": eb["v"], "entry_bars_n": eb.get("n", np.nan),
            "exit_vwap": xb["vw"] if xb is not None else np.nan,
            "close": close,
            "err_bps": (r.price - vwap) / r.price * 1e4,
            "drag_bps": sign * (vwap - r.price) / r.price * 1e4,
            "book_pnl": r.pnl,
            "pnl_vwap": sign * (close - vwap) / vwap * 100 if close == close else np.nan,
        })
    d = pd.DataFrame(rows)
    cov = d.vwap.notna()
    say(f"coverage {int(cov.sum())} of {len(d)} trades "
        f"({d.loc[cov, 'session'].nunique()} sessions, "
        f"{d.loc[cov, 'symbol'].nunique()} symbols)")
    if not cov.any():
        say("no entry VWAP available; stopping")
        LOG.parent.mkdir(exist_ok=True)
        LOG.write_text("\n".join(_lines) + "\n")
        return 1
    d["net_floor"] = d.pnl_vwap - COST_FLOOR
    d["net_stress"] = d.pnl_vwap - COST_STRESS
    d["book_net_floor"] = d.book_pnl - COST_FLOOR
    d.to_csv(OUT_CSV, index=False)

    c = d[cov].copy()
    say("")
    say("--- measured entry VWAP (5-minute bar vw, 09:35-09:40) ---")
    mu, lo, hi = clustered_mean(c.drag_bps, c.session)
    say(f"signed drag (cost of the VWAP fill)  {fmt(mu, lo, hi)} bps   "
        f"median {c.drag_bps.median():+.2f}   T2 verdict {verdict(mu, lo, hi)}")
    mu2, lo2, hi2 = clustered_mean(c.err_bps, c.session)
    say(f"unsigned (price - vwap)              {fmt(mu2, lo2, hi2)} bps   "
        f"median {c.err_bps.median():+.2f}   (old convention, labelled)")
    say(f"share of trades where the VWAP is worse than the print: "
        f"{100 * (c.drag_bps > 0).mean():.1f}%")
    for side, sub in c.groupby("side"):
        m, a, b = clustered_mean(sub.drag_bps, sub.session)
        say(f"  {side:5s} n={len(sub):3d}  {fmt(m, a, b)} bps")
    say("")
    say("by gap band (signed drag, bps)")
    c["absg"] = c.gap_pct.abs()
    for lo_g, hi_g, lab in [(3, 5, "3-5%"), (5, 10, "5-10%"), (10, 1e9, ">=10%")]:
        sub = c[(c.absg >= lo_g) & (c.absg < hi_g)]
        if sub.empty:
            continue
        m, a, b = clustered_mean(sub.drag_bps, sub.session)
        say(f"  {lab:6s} n={len(sub):3d}  {fmt(m, a, b)} bps  "
            f"mean entry volume {sub.entry_vol.mean() / 1e3:,.0f}k")
    say("")
    say("--- book re-priced at the measured VWAP ---")
    say(f"{'':28s} {'mean%':>8s} {'95% CI':>22s} {'win%':>6s} {'total$':>10s}")
    for lab, col in [("book (recorded print)", "book_pnl"),
                     ("VWAP entry, close exit", "pnl_vwap")]:
        m, a, b = clustered_mean(c[col], c.session)
        say(f"{lab:28s} {m:+8.3f} [{a:+7.3f}, {b:+7.3f}] "
            f"{100 * (c[col] > 0).mean():6.1f} {c[col].sum() / 100 * 10000:10,.0f}")
    for lab, col in [("VWAP, floor 2.86 bps", "net_floor"),
                     ("VWAP, stress 18 bps", "net_stress")]:
        m, a, b = clustered_mean(c[col], c.session)
        say(f"{lab:28s} {m:+8.3f} [{a:+7.3f}, {b:+7.3f}] "
            f"{100 * (c[col] > 0).mean():6.1f} {c[col].sum() / 100 * 10000:10,.0f}")
    say("")
    say("--- against the T2b typical-price estimator ---")
    try:
        old = pd.read_csv(DATA / "fade_vwap_1m.csv")
        old["session"] = pd.to_datetime(old.session).dt.date
        j = c.merge(old[["symbol", "session", "vwap_5m", "vwap_1m"]],
                    on=["symbol", "session"], how="left")
        both = j.dropna(subset=["vwap_5m"])
        say(f"paired with fade_vwap_1m.csv: {len(both)} of {len(c)}")
        for lab, col in [("5m typical price", "vwap_5m"), ("1m mean", "vwap_1m")]:
            e = (both[col] - both.vwap) / both.vwap * 1e4
            say(f"  {lab:16s} vs measured vw: mean {e.mean():+6.2f} bps, "
                f"median {e.median():+6.2f}, p90 |err| {e.abs().quantile(.9):5.1f}")
    except FileNotFoundError:
        say("fade_vwap_1m.csv absent; estimator comparison skipped")
    say("")
    say("--- exit side (exploratory, not pre-registered) ---")
    ex = c.dropna(subset=["exit_vwap", "close"])
    if len(ex):
        diff = (ex.exit_vwap - ex.close) / ex.close * 1e4
        say(f"15:55-16:00 VWAP vs the 16:00 print: mean {diff.mean():+.2f} bps, "
            f"median {diff.median():+.2f} (n={len(ex)}); a VWAP exit is a different "
            f"fill from the book's close and is not used in any verdict here.")

    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text("\n".join(_lines) + "\n")
    OUT_TXT.write_text("\n".join(_lines) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

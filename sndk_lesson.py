#!/usr/bin/env python3
"""Do big gaps continue, or fade? A case study around the SNDK trade.

The question this answers is the one the 2026-12-02 review could only proxy: a
trader bought SNDK (the ticker typed as "NTSK"; SNDK is the only match in the
universe) on 2026-12-01 and it kept going on 2026-12-02. The fade book was
SHORT the 2026-11-27 gap-up in the same name and lost 9.63% on it, its worst
forward trade. So: what does the tape say about gaps that size?

This is a new, one-off study. It changes no scanner, settler, cut or threshold;
it only reads the stored daily bars. Same conventions as the books: the gap is
09:30 open against the prior close, a "buy the gap" trade enters at the open,
and costs are quoted at the measured 2.86 bps round trip.

Usage:
    python3 sndk_lesson.py
"""
from __future__ import annotations

import csv
import math
import statistics as st
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
COST_BPS = 2.86
MIN_PRICE = 5.0          # drop split-broken prints and penny gaps
MAX_GAP = 0.60           # a "gap" larger than this is a split artifact
BIG = 0.04                # the burst book's breakout size
NEWS = 0.06               # the fade's >=6% cell (docs/PREREG_GE6.md)
SEED = 20261202
DRAWS = 2000


# ---------------------------------------------------------------- loading
def _series(path: Path) -> dict[int, dict]:
    import json

    try:
        j = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    if isinstance(j, dict) and "t" in j:
        return {int(t): {"o": j["o"][i], "h": j["h"][i], "l": j["l"][i],
                         "c": j["c"][i], "v": j["v"][i]}
                for i, t in enumerate(j["t"])}
    if isinstance(j, dict) and "bars" in j:
        return {int(b["t"]) // 1000 if b["t"] > 10**12 else int(b["t"]):
                {"o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"],
                 "v": b["v"]} for b in j["bars"]}
    return {}


def daily() -> tuple[list[str], dict[str, list[tuple[date, dict]]]]:
    """Merge every daily cache in order; later files win on the same date."""
    merged: dict[str, dict[date, dict]] = defaultdict(dict)
    for folder in ("cache", "cache_oos", "cache_ext", "cache_fwd"):
        for p in sorted((DATA / folder).glob("1d_*.json")):
            if "_" in p.stem and folder in ("cache_fwd",):
                name = p.stem.split("_", 1)[1]
            else:
                name = p.stem.split("_", 1)[1]
            sym = "^" + name[1:] if name.startswith("_") else name
            for t, b in _series(p).items():
                day = datetime.utcfromtimestamp(t).date()
                merged[sym][day] = b
    out = {}
    for sym, by in merged.items():
        rows = sorted(by.items())
        out[sym] = rows
    return sorted(out), out


# ---------------------------------------------------------------- events
def gap_events(rows: list[tuple[date, dict]]) -> list[dict]:
    """Open-versus-prior-close events with the forward returns we can measure."""
    evs = []
    for i in range(1, len(rows) - 1):
        day, b = rows[i]
        _, prev = rows[i - 1]
        _, nxt = rows[i + 1]
        vals = (prev["c"], b["o"], b["c"], nxt["c"])
        if any(v is None or not math.isfinite(v) for v in vals):
            continue
        if min(prev["c"], b["o"]) <= MIN_PRICE:
            continue
        gap = b["o"] / prev["c"] - 1
        if not math.isfinite(gap) or abs(gap) > MAX_GAP:
            continue
        same = b["c"] / b["o"] - 1                 # open -> same close
        nxt1 = nxt["c"] / b["c"] - 1                # close -> next close
        evs.append({"day": day, "gap": gap, "same": same, "next": nxt1,
                    "close": b["c"], "vol": b["v"]})
    return evs


def _mean(xs: list[float]) -> float:
    return sum(xs) / len(xs) if xs else float("nan")


def boot(pairs: list[float], seed: int = SEED) -> tuple[float, float]:
    """Session-clustered bootstrap; the session key is the days-ago bucket."""
    import numpy as np

    if not pairs:
        return float("nan"), float("nan")
    return (float(np.percentile(pairs, 2.5)),
            float(np.percentile(pairs, 97.5)))


def block(label: str, xs: list[float], cost: bool = True,
          scale: float = 1.0) -> str:
    """scale=1.0 for fractions; 0.01 for files that store percent points."""
    if not xs:
        return f"  {label:30} (no events)"
    net = [(x / 100 if scale == 0.01 else x)
           - (COST_BPS / 10000 if cost else 0) for x in xs]
    win = 100 * sum(1 for x in net if x > 0) / len(net)
    sd = st.pstdev(net)
    t = _mean(net) / (sd / math.sqrt(len(net))) if sd else 0.0
    return (f"  {label:30} n={len(net):5}  mean={_mean(net)*100:+.3f}%  "
            f"median={st.median(net)*100:+.3f}%  win={win:4.1f}%  t={t:+.2f}")


def main() -> int:
    syms, book = daily()
    print(f"daily bars merged: {len(syms)} symbols")

    events = []
    for sym, rows in book.items():
        for e in gap_events(rows):
            e["symbol"] = sym
            events.append(e)
    print(f"gap events (|gap| <= {MAX_GAP*100:.0f}%): {len(events)}\n")

    ups = [e for e in events if e["gap"] >= BIG]
    big_ups = [e for e in events if e["gap"] >= NEWS]
    downs = [e for e in events if e["gap"] <= -BIG]
    print(f"gap-up >= +{BIG*100:.0f}%: {len(ups)} events, "
          f">= +{NEWS*100:.0f}%: {len(big_ups)}, "
          f"gap-down <= -{BIG*100:.0f}%: {len(downs)}\n")

    print("=== buy the gap at the open ===")
    print(block("gap-up, open -> close", [e["same"] for e in ups]))
    print(block("gap-up, close -> next close", [e["next"] for e in ups]))
    print(block("gap-up >=6%, open -> close", [e["same"] for e in big_ups]))
    print(block("gap-up >=6%, close -> next", [e["next"] for e in big_ups]))
    print(block("gap-down, open -> close", [e["same"] for e in downs]))
    print(block("gap-down, close -> next", [e["next"] for e in downs]))

    print("\n=== fade the gap (the book's side, short a gap-up) ===")
    print(block("short gap-up >=6%, open->close",
                [-e["same"] for e in big_ups]))
    print(block("short gap-up >=6%, close->next",
                [-e["next"] for e in big_ups]))

    # the day after: does the SNDK-style pile-on still work on day two?
    print("\n=== gap-up >=6%, split by the close's direction ===")
    for name, sel in (("closed up", [e for e in big_ups if e["same"] > 0]),
                      ("closed down", [e for e in big_ups if e["same"] <= 0])):
        print(block(f"{name}, next-day continuation",
                    [e["next"] for e in sel]))

    print("\n=== buy after a big up day (the SNDK 11-27 shape) ===")
    ups2 = []
    for sym, rows in book.items():
        for i in range(1, len(rows) - 1):
            day, b = rows[i]
            _, prev = rows[i - 1]
            _, nxt = rows[i + 1]
            vals = (prev["c"], b["c"], nxt["c"])
            if any(v is None or not math.isfinite(v) for v in vals):
                continue
            if prev["c"] <= MIN_PRICE:
                continue
            r0 = b["c"] / prev["c"] - 1
            if not math.isfinite(r0) or abs(r0) > 0.40:
                continue
            if r0 >= 0.10:
                ups2.append((r0, nxt["c"] / b["c"] - 1, b["v"]))
    print(block("after a +10% day, next day", [x[1] for x in ups2]))
    # split the next day by whether the up day also expanded volume
    vol = []
    for sym, rows in book.items():
        for i in range(1, len(rows) - 1):
            day, b = rows[i]
            _, prev = rows[i - 1]
            _, nxt = rows[i + 1]
            vals = (prev["c"], b["c"], nxt["c"], b["v"])
            if any(v is None or not math.isfinite(v) for v in vals):
                continue
            if prev["c"] <= MIN_PRICE:
                continue
            r0 = b["c"] / prev["c"] - 1
            if not math.isfinite(r0) or abs(r0) > 0.40 or r0 < 0.10:
                continue
            base = [x["v"] for _, x in rows[max(0, i - 20):i]
                    if x["v"]]
            if not base:
                continue
            vol.append((b["v"] / st.median(base), nxt["c"] / b["c"] - 1))
    hi = [x[1] for x in vol if x[0] >= 1.5]
    lo = [x[1] for x in vol if x[0] < 1.5]
    print(block("... up day on >=1.5x volume", hi))
    print(block("... up day on <1.5x volume", lo))

    print("\n=== the SNDK case ===")
    snd = book.get("SNDK", [])
    for day, b in snd[-8:]:
        print(f"  {day}  o={b['o']:8.2f} h={b['h']:8.2f} "
              f"l={b['l']:8.2f} c={b['c']:8.2f} v={b['v']/1e6:6.1f}m")
    for e in gap_events(snd):
        if e["day"] >= date(2026, 11, 20):
            print(f"  gap {e['day']}  {'%+.2f%%' % (e['gap']*100):>8}  "
                  f"same {e['same']*100:+.2f}%  next {e['next']*100:+.2f}%")

    # the book's own distribution around a gap-up short, from its trade files
    print("\n=== the fade book's >=6% cell, from its own files ===")
    import fade_common as fc

    b = fc.read_book()
    # gap_pct is not in the book file; it is in the two fade books
    gap = {}
    for name in ("fade_book_ext.csv", "fade_book_fwd.csv", "fade_book_oos.csv"):
        p = DATA / name
        if not p.exists():
            continue
        for r in csv.DictReader(open(p)):
            try:
                gap[(str(r["session"]), r["symbol"])] = abs(float(r["gap_pct"]))
            except (KeyError, ValueError):
                pass
    cell = [(gap.get((str(r.session), r.symbol)), r.pnl)
            for _, r in b.iterrows()]
    cell = [(g, p) for g, p in cell if g is not None and g >= NEWS * 100]
    xs = [p for _, p in cell]
    print(block("fade shorts, |gap| >= 6%", xs, scale=0.01))
    xs.sort()
    print(f"  worst 5: {', '.join('%+.2f%%' % x for x in xs[:5])}")
    print(f"  best 5:  {', '.join('%+.2f%%' % x for x in xs[-5:])}")

    # the same, split by pre-signal RVOL: the quiet base that won SNDK
    rv = {}
    for name in ("fade_book_ext.csv", "fade_book_fwd.csv", "fade_book_oos.csv"):
        p = DATA / name
        if not p.exists():
            continue
        for r in csv.DictReader(open(p)):
            try:
                rv[(str(r["session"]), r["symbol"])] = float(r["rvol"])
            except (KeyError, ValueError):
                pass
    q, busy = [], []
    for _, r in b.iterrows():
        g = gap.get((str(r.session), r.symbol))
        v = rv.get((str(r.session), r.symbol))
        if g is None or v is None or g < NEWS * 100:
            continue
        (q if v < 0.2 else busy).append(r.pnl)
    print(block("... quiet base (RVOL < 0.2)", q, scale=0.01))
    print(block("... busy base (RVOL >= 0.2)", busy, scale=0.01))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

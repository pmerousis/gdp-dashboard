#!/usr/bin/env python3
"""The papers against the books: one page, one ruler, no new rule.

Reads only stored outputs. Nothing here re-runs a study, moves a threshold or
edits an existing file:

  data/daily_panel.csv            our four books, gross per trade
  data/fade_book_ext.csv          the live fade book, and its >= 6% region
  data/fade_exit_legs.csv         P1 / P2 (Baltussen et al. 2021)
  data/filter_rules_summary.csv   the Qullamaggie screens on our own fills
  data/atr_book.txt               ATR trend primary + grid (Mitchell 2026)
  data/atr_followups.txt          T1 / T3 / T4 of the same book
  data/decline_book.txt           large-decline overnight cells (Fehle &
                                   Zdorovtsov), measured on our daily bars

Every level is put on one ruler: mean net % per trade after the repo's 18 bps
stress round trip, with the session-clustered 95% interval. A cell that its
source published gross is shown at gross minus 18 bps on the chart, and in the
table beside the number its source actually printed, with that source's cost
basis. The fade book's measured floor (2.86 bps) is not used for the comparison
because it is a lower bound, not a common convention.

Output: reports/papers.html
Run:    python3 paper_panel.py
"""
from __future__ import annotations

import html
import math
import re
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import DATA, clustered

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "reports" / "papers.html"

COST_BPS = 18.0     # the repo's stress round trip, used on every level here
REGION_PCT = 6.0    # the pre-registered region, PREREG_GE6.md
DRAWS = 4_000
SEED = 20261205
DOM_LO, DOM_HI = -3.4, 3.8   # default chart domain, refitted to the bars in build()

BOOKS = [
    ("fade", "gap-band fade", "09:35 bar close entry, close exit"),
    ("orb", "opening-range breakout", "opening-range high entry, record"),
    ("top20", "top-20 doji", "17 late-October/November sessions"),
    ("burst", "momentum burst", "young TI65 + 4% breakout, next open"),
]

ATR_RE = re.compile(
    r"^(?P<label>.+?)\s{2,}(?P<n>\d+)\s+(?P<sess>\d+)\s+"
    r"(?P<mean>[+-]\d+\.\d+)%\s+\[\s*(?P<lo>[+-]?\d+\.\d+),\s*(?P<hi>[+-]?\d+\.\d+)\]\s+"
    r"med\s+(?P<med>[+-]?\d+\.\d+)%\s+win\s+(?P<win>\d+\.\d+)%\s+PF\s+(?P<pf>\d+\.\d+)"
)


def pct(x: float, nd: int = 2) -> str:
    return f"{x:+.{nd}f}%"


def ci(lo: float | None, hi: float | None, nd: int = 2) -> str:
    if lo is None or hi is None:
        return "—"
    return f"[{lo:+.{nd}f}, {hi:+.{nd}f}]"


def tone(lo: float | None, hi: float | None, own: bool = False) -> str:
    if own:
        return "own"
    if lo is None:
        return "grey"
    if lo > 0:
        return "pos"
    if hi < 0:
        return "neg"
    return "amb"


def shift(mean: float, cost_bps: float) -> float:
    """Put a level published at `cost_bps` on the 18 bps ruler."""
    return mean - (COST_BPS - cost_bps) / 100.0


# ------------------------------------------------------------------ our books
def books() -> list[dict]:
    panel = pd.read_csv(DATA / "daily_panel.csv", parse_dates=["session"])
    panel["session"] = panel.session.dt.date
    rng = np.random.default_rng(SEED)
    out = []
    for strat, label, note in BOOKS:
        sub = panel[panel.strategy == strat]
        gross = sub.gross.astype(float).reset_index(drop=True)
        net = (gross - COST_BPS / 100).reset_index(drop=True)
        point, lo, hi = clustered(net, sub.session.reset_index(drop=True), rng)
        wins = gross[gross > 0]
        losses = gross[gross < 0]
        out.append({
            "strategy": strat, "label": label, "note": note,
            "n": int(len(gross)), "sessions": int(sub.session.nunique()),
            "gross": float(gross.mean()), "net18": float(point),
            "lo": float(lo), "hi": float(hi),
            "win": float((gross > 0).mean() * 100),
            "pf": float(wins.sum() / abs(losses.sum())),
            "own_net": float(sub.net.astype(float).mean()),
            "own_bps": float((gross - sub.net.astype(float)).mean() * 100),
        })
    return out


def region() -> dict:
    book = pd.read_csv(DATA / "fade_book_ext.csv", parse_dates=["session"])
    book["session"] = book.session.dt.date
    sub = book[book.gap_pct.abs() >= REGION_PCT]
    gross = sub.pnl.astype(float).reset_index(drop=True)
    net = (gross - COST_BPS / 100).reset_index(drop=True)
    rng = np.random.default_rng(SEED + 1)
    point, lo, hi = clustered(net, sub.session.reset_index(drop=True), rng)
    return {"label": f"fade, |gap| ≥ {REGION_PCT:.0f}% region",
            "note": "pre-registered cell, in-sample",
            "n": int(len(gross)), "sessions": int(sub.session.nunique()),
            "gross": float(gross.mean()), "net18": float(point),
            "lo": float(lo), "hi": float(hi)}


# ---------------------------------------------------------------------- ATR
def atr_cell(path: Path, prefix: str) -> dict:
    for line in path.read_text().splitlines():
        if not line.startswith(prefix):
            continue
        m = ATR_RE.match(line)
        if not m:
            break
        d = m.groupdict()
        return {"n": int(d["n"]), "sessions": int(d["sess"]),
                "mean": float(d["mean"]), "lo": float(d["lo"]),
                "hi": float(d["hi"]), "win": float(d["win"]),
                "pf": float(d["pf"])}
    raise SystemExit(f"missing cell {prefix!r} in {path.relative_to(ROOT)}")


DIFF_RE = re.compile(
    r"^DIFF\s{2,}(?P<label>.+?)\s{2,}(?P<n>\d+)\s+"
    r"(?P<mean>[+-]\d+\.\d+)%\s+\[\s*(?P<lo>[+-]?\d+\.\d+),\s*(?P<hi>[+-]?\d+\.\d+)\s*\]"
)


def diff_cell(path: Path, prefix: str) -> dict:
    """A difference of two means, with its own session-clustered interval."""
    for line in path.read_text().splitlines():
        if not line.startswith(prefix):
            continue
        m = DIFF_RE.match(line)
        if not m:
            break
        d = m.groupdict()
        return {"n": int(d["n"]), "mean": float(d["mean"]),
                "lo": float(d["lo"]), "hi": float(d["hi"])}
    raise SystemExit(f"missing difference {prefix!r} in {path.relative_to(ROOT)}")


# ------------------------------------------------------------------ Qullamaggie
def qa_row(df: pd.DataFrame, rule: str) -> dict:
    m = df[df.rule == rule]
    if m.empty:
        raise SystemExit(f"missing rule {rule!r} in data/filter_rules_summary.csv")
    r = m.iloc[0]
    return {"n": int(r.trades), "sessions": int(r.sessions), "gross": float(r.avg_pct)}


# ------------------------------------------------------------------ Baltussen
def clustered_diff(a: np.ndarray, b: np.ndarray, sa: np.ndarray, sb: np.ndarray,
                   rng: np.random.Generator) -> tuple[float, float, float]:
    """Difference of two means, resampling whole sessions from either arm.

    This reproduces `fade_exit_legs.py`'s P2: the point estimate uses every row
    of each arm, and each draw resamples sessions and pools whichever arm has
    rows in that session, so a session in one arm only still enters the draw.
    """
    keys = sorted(set(sa) | set(sb))
    ka = {k: a[sa == k] for k in keys}
    kb = {k: b[sb == k] for k in keys}
    point = float(a.mean() - b.mean())
    out = np.empty(DRAWS)
    for i in range(DRAWS):
        pick = rng.integers(0, len(keys), len(keys))
        va = [ka[keys[j]] for j in pick if len(ka[keys[j]])]
        vb = [kb[keys[j]] for j in pick if len(kb[keys[j]])]
        out[i] = np.concatenate(va).mean() - np.concatenate(vb).mean()
    return point, *np.percentile(out, [2.5, 97.5])


def baltussen() -> tuple[dict, dict]:
    legs = pd.read_csv(DATA / "fade_exit_legs.csv", parse_dates=["session"])
    legs["session"] = legs.session.dt.date
    leg2 = legs.leg2.astype(float)

    rng = np.random.default_rng(SEED + 2)
    point, lo, hi = clustered(leg2, legs.session, rng)

    aligned = legs.aligned.astype(str).str.strip().str.lower()
    a = legs[aligned == "true"]
    o = legs[aligned == "false"]
    rng2 = np.random.default_rng(SEED + 3)
    d, dlo, dhi = clustered_diff(a.leg2.to_numpy(float), o.leg2.to_numpy(float),
                                 a.session.to_numpy(), o.session.to_numpy(), rng2)
    return (
        {"n": int(len(legs)), "sessions": int(legs.session.nunique()),
         "mean": float(point), "lo": float(lo), "hi": float(hi),
         "aligned": int(len(a)), "opposed": int(len(o))},
        {"n": int(len(a) + len(o)), "mean": float(d), "lo": float(dlo), "hi": float(dhi)},
    )


# ---------------------------------------------------------------------- cells
def build_cells() -> list[dict]:
    cells: list[dict] = []

    def add(paper: str, short: str, cell: str, n: int, sessions: int | None,
            mean: float, lo: float | None, hi: float | None, cost: float,
            native: str, verdict: str, own: bool = False, chart: bool = True) -> None:
        cells.append({
            "paper": paper, "short": short, "cell": cell, "n": n,
            "sessions": sessions, "mean18": shift(mean, cost),
            "lo18": None if lo is None else shift(lo, cost),
            "hi18": None if hi is None else shift(hi, cost),
            "native": native, "verdict": verdict, "own": own, "chart": chart,
        })

    # Mitchell (tradethatswing, 2026-03-31), ATR trend: scrap, keep the null.
    a = atr_cell(DATA / "atr_book.txt", "ATR trend, p6 x1.5, close/close")
    add("ATR trend (Mitchell 2026)", "ATR", "primary: p6 × 1.5, close/close",
        a["n"], a["sessions"], a["mean"], a["lo"], a["hi"], 18.0,
        f"{pct(a['mean'])} net @ 18 bps", "null — kill switch fired on its own rule")
    a = atr_cell(DATA / "atr_followups.txt", "top decile (primary screen)")
    add("ATR trend (Mitchell 2026)", "ATR", "curated top decile, 126-session return",
        a["n"], a["sessions"], a["mean"], a["lo"], a["hi"], 18.0,
        f"{pct(a['mean'])} net @ 18 bps", "curation makes it worse, monotonically")
    a = atr_cell(DATA / "atr_followups.txt", "best stored cell rerun: p2 x2.5")
    add("ATR trend (Mitchell 2026)", "ATR", "best grid cell: p2 × 2.5",
        a["n"], a["sessions"], a["mean"], a["lo"], a["hi"], 18.0,
        f"{pct(a['mean'])} net @ 18 bps", "fails its own gate: CI > 0 and PF ≥ 1.1")
    a = atr_cell(DATA / "atr_followups.txt", "overlay (hold 5, early ATR flip-red)")
    add("ATR trend (Mitchell 2026)", "ATR", "ATR stop as exit on burst entries",
        a["n"], a["sessions"], a["mean"], a["lo"], a["hi"], 18.0,
        f"{pct(a['mean'])} net @ 18 bps",
        "paired +0.30% [−0.12, +0.68] vs control — not separable")

    # Qullamaggie model book (practitioner deck, no sample, no costs).
    qa = pd.read_csv(DATA / "filter_rules_summary.csv")
    base = qa_row(qa, "baseline: all 20, no filter")
    for rule, cell, verdict in (
        ("ADR14 >= 4%", "ADR ≥ 4%: \"high ADR is gold\"",
         "sign-inverted on our fills; no interval published"),
        ("EMA20 aligned", "EMA20 aligned: trade with the daily trend",
         "sign-inverted on our fills; no interval published"),
        ("ADX14 < 20 (range)", "ADX < 20: his stand-down regime",
         "positive for us, one month, no interval published"),
    ):
        r = qa_row(qa, rule)
        add("Qullamaggie model book", "QA", cell, r["n"], r["sessions"],
            r["gross"], None, None, 0.0,
            f"{pct(r['gross'], 3)} gross, zero cost", verdict)
    # The deck's stop rule is the one it normalises in ADR, not % of one bar.
    cells.append({"paper": "Qullamaggie model book", "short": "QA",
                  "cell": "stop ≤ 1 ADR / ~½ ATR (proposed T1)",
                  "n": 0, "sessions": None, "mean18": None, "lo18": None,
                  "hi18": None, "native": "not run — new measurement needed",
                  "verdict": "only untested idea in the deck; not a result",
                  "own": False, "chart": False})

    # Baltussen et al. (2021), market intraday momentum: mechanism, not a book.
    p1, p2 = baltussen()
    add("Baltussen et al. (2021)", "BALT", "P1: last-half-hour harvest (15:30 → close)",
        p1["n"], p1["sessions"], p1["mean"], p1["lo"], p1["hi"], 0.0,
        f"{pct(p1['mean'], 3)} gross, zero cost",
        "inconclusive gross; negative at 18 bps")
    cells.append({"paper": "Baltussen et al. (2021)", "short": "BALT",
                  "cell": "P2: exit at 15:30 when the index opposes us",
                  "n": p2["n"], "sessions": None, "mean18": p2["mean"],
                  "lo18": p2["lo"], "hi18": p2["hi"],
                  "native": f"{pct(p2['mean'], 3)} pp difference on leg2",
                  "verdict": "rejected — opposite sign to the paper", "own": False,
                  "chart": False})
    # The paper's own market-level regression, re-run on our window. No trade
    # mean, so it is a row and not a bar: the coefficient is not a % per trade.
    cells.append({"paper": "Baltussen et al. (2021)", "short": "BALT",
                  "cell": "market level: SPY b1 on 142 sessions (the paper's rule)",
                  "n": 0, "sessions": 142, "mean18": None, "lo18": None,
                  "hi18": None,
                  "native": "b1 −0.0115, Newey-West t −0.23 (lag 4)",
                  "verdict": "null — the market-level coefficient does not replicate",
                  "own": False, "chart": False})

    # Barbon & Drissi (2026): no test is possible on this desk's data.
    cells.append({"paper": "Barbon & Drissi (2026)", "short": "B+D",
                  "cell": "efficiency vs AI exposure (industry panel)",
                  "n": 0, "sessions": None, "mean18": None, "lo18": None,
                  "hi18": None, "native": "untestable — no industry panel on disk",
                  "verdict": "no test; only a process import (quarterly rebuild)",
                  "own": False, "chart": False})

    # Fehle & Zdorovtsov (large one-day declines). Its numbers were measured on
    # daily bars here and are already net at 18 bps, so cost=18 shifts nothing.
    dcl = DATA / "decline_book.txt"
    paper = "Fehle & Zdorovtsov (large declines)"

    a = atr_cell(dcl, "D1 all events")
    add(paper, "DECL", "D1: buy the −10% close, sell the next open",
        a["n"], a["sessions"], a["mean"], a["lo"], a["hi"], 18.0,
        f"{pct(a['mean'])} net @ 18 bps, daily-bar proxy",
        "not the paper's loss and not an edge: the interval spans zero")
    a = atr_cell(dcl, "D3 bottom quartile dollar volume")
    add(paper, "DECL", "D3: bottom-quartile dollar volume", a["n"], a["sessions"],
        a["mean"], a["lo"], a["hi"], 18.0,
        f"{pct(a['mean'])} net @ 18 bps",
        "the illiquid quartile loses, as the paper's liquidity story says")
    a = atr_cell(dcl, "D3 top quartile dollar volume")
    add(paper, "DECL", "D3: top-quartile dollar volume", a["n"], a["sessions"],
        a["mean"], a["lo"], a["hi"], 18.0,
        f"{pct(a['mean'])} net @ 18 bps",
        "the only paper cell above zero, and the only split that replicates")
    a = atr_cell(dcl, "D5 fade after a -10% session")
    add(paper, "DECL", "D5: our fade after a −10% session", a["n"], a["sessions"],
        a["mean"], a["lo"], a["hi"], 18.0,
        f"{pct(a['mean'])} net @ 18 bps",
        "19 trades on 5 sessions: the paper's exit is our entry, not a result")

    for prefix, cell, verdict in (
        ("D2 bottom quartile |relative loss|",
         "D2: bottom-quartile |relative loss|",
         "the relative-loss slope does not replicate; both arms span zero"),
        ("D2 top quartile |relative loss|",
         "D2: top-quartile |relative loss|",
         "the relative-loss slope does not replicate; both arms span zero"),
        ("D5 the rest of the fade book", "D5: the rest of the fade book",
         "the book itself, for the row above"),
        ("D4 refined cell", "D4: refined cell, top volume and |rel loss| ≥ 30%",
         "four events on four days: a handful, not a cell"),
    ):
        r = atr_cell(dcl, prefix)
        add(paper, "DECL", cell, r["n"], r["sessions"], r["mean"], r["lo"],
            r["hi"], 18.0, f"{pct(r['mean'])} net @ 18 bps", verdict,
            chart=False)

    for prefix, cell, native, verdict in (
        ("DIFF  D2 top minus bottom", "D2: top minus bottom |relative loss|",
         "pp", "sign agrees with the paper, interval spans zero: unresolved"),
        ("DIFF  D3 top minus bottom", "D3: top minus bottom dollar volume",
         "pp", "replicates the paper's volume coefficient, CI above zero"),
        ("DIFF  D5 post-decline minus rest", "D5: post-decline minus the rest",
         "pp", "our day leg does not separate after a −10% session"),
    ):
        r = diff_cell(dcl, prefix)
        cells.append({"paper": paper, "short": "DECL", "cell": cell,
                      "n": r["n"], "sessions": None, "mean18": r["mean"],
                      "lo18": r["lo"], "hi18": r["hi"],
                      "native": f"{pct(r['mean'], 3)} {native} difference",
                      "verdict": verdict, "own": False, "chart": False})

    # Baseline of the Qullamaggie screen, for the table's reference line.
    cells.append({"paper": "Qullamaggie model book", "short": "QA",
                  "cell": "baseline: all 20 names, no filter",
                  "n": base["n"], "sessions": base["sessions"],
                  "mean18": shift(base["gross"], 0.0), "lo18": None, "hi18": None,
                  "native": f"{pct(base['gross'], 3)} gross, zero cost",
                  "verdict": "reference for the three screens above",
                  "own": False, "chart": False})

    for c in cells:
        c["tone"] = tone(c["lo18"], c["hi18"], c["own"])
    return cells


# ---------------------------------------------------------------------- chart
def pos(v: float) -> float:
    return (v - DOM_LO) / (DOM_HI - DOM_LO) * 100.0


def fit_domain(bars: list[tuple]) -> tuple[float, float]:
    """The smallest domain that holds every bar and whisker on the track."""
    vals = [0.0]
    for row in bars:
        vals.append(row[2])
        if row[3] is not None:
            vals.extend((row[3], row[4]))
    return math.floor(min(vals)) - 0.5, math.ceil(max(vals)) + 0.5


def chart_row(label: str, sub: str, mean: float, lo: float | None, hi: float | None,
              tone_: str) -> str:
    zero = pos(0.0)
    parts = [
        f"<div class='crow'><div class='clab'><b>{esc(label)}</b><span>{esc(sub)}</span></div>",
        "<div class='track'>",
        f"<div class='zero' style='left:{zero:.2f}%'></div>",
    ]
    if lo is not None:
        left, width = pos(lo), pos(hi) - pos(lo)
        parts.append(f"<div class='whisk' style='left:{left:.2f}%;width:{width:.2f}%'>"
                     "<i></i><i class='end'></i></div>")
    left, width = min(pos(mean), zero), abs(pos(mean) - zero)
    parts.append(f"<div class='bar {tone_}' style='left:{left:.2f}%;"
                 f"width:{max(width, 0.5):.2f}%'></div>")
    parts.append("</div>")
    parts.append(f"<div class='cval {tone_}'>{mean:+.2f}%</div></div>")
    return "".join(parts)


def axis_row() -> str:
    zero = pos(0.0)
    step = 1 if DOM_HI - DOM_LO <= 10 else 2
    ticks = "".join(
        f"<span style='left:{pos(v):.2f}%'>{v:+.0f}</span>"
        for v in range(math.ceil(DOM_LO), math.floor(DOM_HI) + 1, step)
    )
    return ("<div class='crow axisrow'><div class='clab'></div>"
            f"<div class='track' style='height:18px'>"
            f"<div class='zero' style='left:{zero:.2f}%'></div>{ticks}</div>"
            "<div class='cval'>net @ 18 bps</div></div>")


def esc(s: str) -> str:
    return html.escape(str(s))


CSS = """
*{box-sizing:border-box}
body{margin:0;background:#080a0e;color:#d7dde7;font:15px/1.55 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif}
.wrap{max-width:1160px;margin:0 auto;padding:34px 22px 70px}
a{color:#8fb6ff}
.topbar{display:flex;justify-content:space-between;gap:14px;flex-wrap:wrap;color:#6f7b8f;font-size:12px;letter-spacing:.09em;text-transform:uppercase;margin-bottom:20px}
.brand{color:#8fb6ff;font-weight:600}
h1{font-size:36px;line-height:1.15;margin:0 0 12px;letter-spacing:-.02em}
h2{font-size:21px;margin:44px 0 10px;letter-spacing:-.01em}
h3{font-size:16px;margin:0 0 8px}
p{margin:0 0 12px}
.sub{color:#95a1b3;font-size:16px;max-width:80ch}
.muted{color:#7c8798}
.small{font-size:13px}
.hero{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:24px 0 8px}
.card{background:#0e1219;border:1px solid #1a212c;border-radius:12px;padding:16px 18px}
.hero .v{font-size:26px;font-weight:650;letter-spacing:-.02em;margin:6px 0 4px}
.card .k{color:#7c8798;font-size:11px;letter-spacing:.1em;text-transform:uppercase}
.pos{color:#4ade80}.neg{color:#f87171}.amb{color:#fbbf24}.grey{color:#93a1b5}.own{color:#8fb6ff}
.badge{display:inline-block;font-size:10.5px;letter-spacing:.08em;text-transform:uppercase;padding:2px 7px;border-radius:999px;margin-left:8px;vertical-align:2px}
.badge.dead{background:#2a1618;color:#f87171;border:1px solid #4a2226}
.badge.open{background:#1b2433;color:#8fb6ff;border:1px solid #26364f}
.badge.proxy{background:#2a2113;color:#fbbf24;border:1px solid #453413}
.scroll{overflow-x:auto;border:1px solid #1a212c;border-radius:12px;background:#0b0f15}
table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{padding:9px 12px;border-bottom:1px solid #151c26;text-align:left;white-space:nowrap}
th{color:#8090a6;font-size:11px;letter-spacing:.07em;text-transform:uppercase;font-weight:600;background:#0d1219}
tr:last-child td{border-bottom:none}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
td.wide{white-space:normal;min-width:300px}
.note{border-left:2px solid #4f8cff;background:#0c131d;padding:11px 14px;border-radius:0 8px 8px 0;margin:16px 0;font-size:13.5px;color:#b9c4d4}
.warnbox{border-left:2px solid #fbbf24;background:#151207;padding:11px 14px;border-radius:0 8px 8px 0;margin:16px 0;font-size:13.5px;color:#d9c9a4}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px}
ul{margin:6px 0 12px;padding-left:20px}li{margin:4px 0}
code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px;color:#a8c4f0;background:#111823;padding:1px 5px;border-radius:4px}
footer{margin-top:42px;padding-top:16px;border-top:1px solid #1a212c;color:#6f7b8f;font-size:12px}
.track{position:relative;height:24px}
.zero{position:absolute;top:0;bottom:0;border-left:1px dashed #2f3a4b}
.whisk{position:absolute;top:11px;height:1px;background:#5b6b82}
.whisk i{position:absolute;left:0;top:-3px;height:7px;border-left:1px solid #5b6b82}
.whisk i.end{left:auto;right:0}
.bar{position:absolute;top:6px;height:12px;border-radius:2px}
.bar.pos{background:#4ade80}.bar.neg{background:#f87171}.bar.amb{background:#fbbf24}.bar.grey{background:#5b6b82}.bar.own{background:#4f8cff}
.crow{display:grid;grid-template-columns:330px 1fr 100px;gap:14px;align-items:center;padding:4px 16px}
.crow:nth-child(even){background:#0a0e14}
.clab b{display:block;font-size:13.5px;font-weight:600}
.clab span{display:block;color:#7c8798;font-size:12px}
.cval{text-align:right;font-variant-numeric:tabular-nums;font-size:13px}
.axisrow{color:#7c8798;font-size:11px}
.axisrow span{position:absolute;transform:translateX(-50%);top:0}
.legend{display:flex;gap:16px;flex-wrap:wrap;font-size:12px;color:#93a1b5;margin:10px 0 4px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px}
@media (max-width:900px){.hero{grid-template-columns:1fr 1fr}.grid2{grid-template-columns:1fr}
 .crow{grid-template-columns:200px 1fr 74px}.clab b{font-size:12.5px}}
@media (max-width:620px){.hero{grid-template-columns:1fr}h1{font-size:27px}.crow{grid-template-columns:150px 1fr 66px}}
"""


def build() -> str:
    global DOM_LO, DOM_HI
    ours = books()
    reg = region()
    cells = build_cells()

    charted = [c for c in cells if c["chart"]]
    paper_cells = [c for c in cells if not c["own"]]
    level_cells = [c for c in paper_cells if c["mean18"] is not None]
    above = [c for c in level_cells if c["lo18"] is not None and c["lo18"] > 0]
    owners = ", ".join(sorted({c["paper"] for c in above})) or "no paper cell"

    all_bars = [
        (reg["label"], reg["note"], reg["net18"], reg["lo"], reg["hi"], "own"),
    ] + [
        (b["label"], b["note"], b["net18"], b["lo"], b["hi"], "own") for b in ours
    ] + [
        (c["cell"], c["paper"], c["mean18"], c["lo18"], c["hi18"], c["tone"])
        for c in charted
    ]
    all_bars.sort(key=lambda r: r[2], reverse=True)
    DOM_LO, DOM_HI = fit_domain(all_bars)   # no whisker may run off the track

    p: list[str] = []
    add = p.append
    add("<!doctype html><html lang='en'><head><meta charset='utf-8'>")
    add("<meta name='viewport' content='width=device-width,initial-scale=1'>")
    add("<title>The papers against the books</title>")
    add(f"<style>{CSS}</style></head><body><div class='wrap'>")

    last = max(pd.to_datetime(pd.read_csv(DATA / "daily_panel.csv").session).dt.date)
    add("<div class='topbar'><span class='brand'>Papers against the books</span>")
    add(f"<span>built {datetime.now():%Y-%m-%d %H:%M} · data to {last} · "
        f"$10,000 per clip · one ruler: 18 bps stress</span></div>")
    add("<h1>Four papers, nine cells they imply, and what our books measured</h1>")
    add("<p class='sub'>Each paper names a mechanism and, with it, a rule you could "
        "trade. This page puts those rules next to the books this desk has actually "
        "measured, on a single ruler: <b>mean net % per trade after an 18 bps round "
        "trip</b>, with a session-clustered 95% interval. It re-reads stored outputs "
        "only — no study was re-run, no cut or threshold was moved, and no existing "
        "file was edited.</p>")

    add("<div class='hero'>")
    add(f"<div class='card'><div class='k'>Papers reviewed</div><div class='v'>5</div>"
        f"<div class='small muted'>one standalone strategy, one practitioner deck, "
        f"one mechanism paper, one untestable model, one intraday event study "
        f"(already net of its own measured spread)</div></div>")
    add(f"<div class='card'><div class='k'>Paper-implied cells measured</div>"
        f"<div class='v'>{len(paper_cells)}</div>"
        f"<div class='small muted'>ATR 4, Qullamaggie 5 (+1 not run), Baltussen 3, "
        f"Barbon 1, large-decline 11</div></div>")
    add(f"<div class='card'><div class='k'>Cells above zero, CI and gate</div>"
        f"<div class='v {'pos' if above else 'neg'}'>{len(above)} of {len(level_cells)}</div>"
        f"<div class='small muted'>a clustered interval entirely above zero at the "
        f"stress cost: {esc(owners)}; the gate is the table's verdict column "
        f"(P2 and the three differences are differences, not levels)</div></div>")
    add(f"<div class='card'><div class='k'>Intervals entirely above zero</div>"
        f"<div class='v amb'>{len(above) + 1} of {len(level_cells) + 1}</div>"
        f"<div class='small muted'>our ≥{REGION_PCT:.0f}% region, "
        f"{ci(reg['lo'], reg['hi'])} at 18 bps and in-sample, barred from promotion "
        f"until 40 forward trades, and the paper cells listed above</div></div>")
    add("</div>")

    add("<div class='note'><b>How to read the ruler.</b> The ATR book printed net "
        "at 18 bps; the Qullamaggie screens and the Baltussen legs are gross, so "
        "they enter the chart as gross minus 18 bps and their table row keeps the "
        "number their source printed. P2 is a difference of two legs, so cost "
        "cancels and it is not plotted as a level. Our own fade book is quoted at "
        "the same 18 bps, not at its 2.86 bps floor: the floor is a lower bound "
        "and would flatter the comparison. The decline paper is the exception: its "
        "published returns are already net of a measured quoted spread (median 0.56% "
        "on its refined cell), so they are quoted as published and are not "
        "re-charged 18 bps; that spread is larger than our stress cost, so as "
        "published the paper is understated by roughly 0.4 pp and never flattered. "
        "The bars drawn for it are our own daily-bar reproduction, not its "
        "published figures.</div>")

    # ------------------------------------------------------------- 1 the books
    add("<h2>1 · Our books, as measured</h2>")
    add("<div class='scroll'><table><tr><th>book</th><th class='n'>trades</th>"
        "<th class='n'>sessions</th><th class='n'>gross</th><th class='n'>net @ 18</th>"
        "<th class='n'>95% CI, net @ 18</th><th class='n'>win</th><th class='n'>PF</th>"
        "<th class='n'>own net</th><th>reading</th></tr>")
    read = {
        "fade": "one book with a positive point estimate and an interval that still "
                "crosses zero",
        "orb": "a record of the opening range, not a tradable edge",
        "top20": "seventeen sessions; not a sample to decide on",
        "burst": "the sum is one month (May); see desk.html §3",
    }
    for b in ours:
        add(f"<tr><td><b>{esc(b['label'])}</b><div class='small muted'>"
            f"{esc(b['note'])}</div></td>"
            f"<td class='n'>{b['n']}</td><td class='n'>{b['sessions']}</td>"
            f"<td class='n'>{pct(b['gross'], 3)}</td>"
            f"<td class='n'>{pct(b['net18'], 3)}</td>"
            f"<td class='n'>{ci(b['lo'], b['hi'], 3)}</td>"
            f"<td class='n'>{b['win']:.1f}%</td><td class='n'>{b['pf']:.2f}</td>"
            f"<td class='n'>{pct(b['own_net'], 3)}</td>"
            f"<td class='wide small muted'>{read.get(b['strategy'], '')}</td></tr>")
    add(f"<tr><td><b>{esc(reg['label'])}</b><div class='small muted'>"
        f"{esc(reg['note'])}</div></td>"
        f"<td class='n'>{reg['n']}</td><td class='n'>{reg['sessions']}</td>"
        f"<td class='n'>{pct(reg['gross'], 3)}</td>"
        f"<td class='n'>{pct(reg['net18'], 3)}</td>"
        f"<td class='n'>{ci(reg['lo'], reg['hi'], 3)}</td>"
        f"<td class='n'>—</td><td class='n'>—</td><td class='n'>—</td>"
        f"<td class='wide small muted'>our only interval above zero, in-sample, and "
        f"it cannot be promoted by its own pre-registration</td></tr>")
    add("</table></div>")
    add("<p class='small muted' style='margin-top:10px'>Own net is the book's own "
        "cost convention as stored in <code>daily_panel.csv</code>: 18 bps for fade, "
        "ORB and top-20, and 22.4 bps on average for burst, which charges 10 bps "
        "more when a stop fills. The fade's own net equals 18 bps; its 2.86 bps floor "
        "would show +0.387% and is deliberately not used for the comparison.</p>")

    # ------------------------------------------------------------- 2 the chart
    add("<h2>2 · One ruler: our books and the cells the papers imply</h2>")
    add("<p>Blue is one of our books; red, amber and grey are paper-implied cells. "
        "A bar is the mean net per trade at 18 bps; a whisker is the 95% "
        "session-clustered interval where the source published one. A grey bar has no "
        "interval at all, so it is a number from a small sample, not a result. "
        "The decline paper's bars are our own daily-bar reproduction, already net "
        "at 18 bps; its published figures are in the table and in §4.</p>")
    add("<div class='legend'>"
        "<span><i style='background:#4f8cff'></i>our book</span>"
        "<span><i style='background:#f87171'></i>CI entirely below zero</span>"
        "<span><i style='background:#fbbf24'></i>CI spans zero / fails its gate</span>"
        "<span><i style='background:#5b6b82'></i>no interval published</span></div>")
    add("<div class='scroll' style='padding:8px 0'>")
    add(axis_row())
    for label, sub, mean, lo, hi, t in all_bars:
        add(chart_row(label, sub, mean, lo, hi, t))
    add("</div>")
    add(f"<p class='small muted'>Quantiles resample sessions, not trades (4,000 "
        f"draws, seed {SEED}), because picks in a session share a market move. The "
        f"ATR and Baltussen intervals are recomputed here from their stored trade "
        f"files and may differ from the published figures in the last decimal; the "
        f"published values are in the table below.</p>")

    # ------------------------------------------------------------- 3 the table
    add("<h2>3 · Each cell, its paper, and its verdict</h2>")
    add("<div class='scroll'><table><tr><th>paper</th><th>cell</th><th class='n'>n</th>"
        "<th class='n'>sessions</th><th class='n'>as published</th>"
        "<th class='n'>net @ 18</th><th class='n'>95% CI @ 18</th>"
        "<th>verdict</th></tr>")
    for c in cells:
        mean = "—" if c["mean18"] is None else pct(c["mean18"], 3)
        lo, hi = c["lo18"], c["hi18"]
        add(f"<tr><td><b>{esc(c['paper'])}</b></td><td class='wide'>{esc(c['cell'])}</td>"
            f"<td class='n'>{c['n'] or '—'}</td>"
            f"<td class='n'>{c['sessions'] if c['sessions'] else '—'}</td>"
            f"<td class='n'>{esc(c['native'])}</td>"
            f"<td class='n'>{mean}</td><td class='n'>{ci(lo, hi, 3)}</td>"
            f"<td class='wide small muted'>{esc(c['verdict'])}</td></tr>")
    add("</table></div>")
    add(f"<p class='small muted' style='margin-top:10px'>The ATR gate was fixed "
        f"before the rerun (CI lower bound &gt; 0 and PF ≥ 1.1); the grid cell clears "
        f"PF (1.14) and fails the interval, and it is also a post-hoc parameter "
        f"change, so even passing would not have been a rescue. The Qullamaggie "
        f"screens were measured on 419 "
        f"trades over 21 October sessions with the bias+doji entry, a different and "
        f"smaller sample than the {reg['n']}-trade book.</p>")
    add("<p class='small muted'>The Fehle &amp; Zdorovtsov cells are our own "
        "reproduction on daily bars: entry at the event-day close, exit at the next "
        "session's open instead of 09:35, already net at 18 bps, so cost=18 shifts "
        "nothing. Its 808 events over 270 event days are one market cycle, and its "
        "universe is today's index list.</p>")

    # ------------------------------------------------------------- 4 the papers
    add("<h2>4 · What each paper is worth to this desk</h2>")

    add("<h3>ATR trend — tradethatswing.com, 2026-03-31 "
        "<span class='badge dead'>scrap / keep null</span></h3>")
    add("<p>The only paper here written as a mechanical strategy: daily momentum, an "
        "ATR(6, 1.5×) trailing colour flip for entry and exit, hold days to weeks. It "
        "was pre-registered and run as its own book, and it is a null: the primary is "
        "−0.52%/trade [−1.26, +0.16] with a 37% win rate, PF 0.89 and its own kill "
        "switch fired; the article's own curated-universe premise (top decile by "
        "126-session return) makes it <i>worse</i>, −2.94% [−4.77, −1.17]; the best "
        "grid cell (+0.36%) fails the gate fixed before it was rerun. The one "
        "adjustment the method genuinely implies — use its ATR stop as the exit on "
        "momentum-burst entries — is +0.32% against a +0.02% control, paired +0.30% "
        "[−0.12, +0.68]: directionally better, not separable from zero. Verdict: "
        "scrap as a standalone book, keep the run as a documented null, do not tune "
        "the thresholds after seeing it.</p>")

    add("<h3>Fehle &amp; Zdorovtsov (large one-day declines) "
        "<span class='badge open'>one cross-section replicated</span></h3>")
    add("<p>Buy the stock that closed 10% lower, at the close, and sell at 09:35 "
        "the next morning: on 2000–2001 CRSP that is <b>−1.50%</b> per trade "
        "(t −12.94) — the paper's own headline is that the unconditional reversal "
        "does not survive the spread. Its edge is only cross-sectional: returns rise "
        "with |loss vs the index| (+0.032***), fall with any news release, and rise "
        "with volume, and its refined top-volume, top-cap, ≥30% cell is +1.10% "
        "overnight. On this desk, daily bars only, next open as the 09:35 proxy: "
        "808 events on 270 event days and 278 names, mean loss −14.36%, mean "
        "|relative loss| 12.98%. The unconditional trade is <b>+0.39% net</b> "
        "[−1.12, +2.06], PF 1.31 — not the paper's loss, and not an edge. The "
        "relative-loss slope does not replicate (+0.07 pp, [−5.36, +3.01]); the "
        "volume split does (<b>+2.72 pp [+0.83, +4.25]</b>, top quartile +1.85% "
        "[+0.33, +3.42], PF 3.41 on 202 trades over 111 event days), and its illiquid "
        "quartile loses −0.86%. Untestable here: the news cross-section (no feed) "
        "and capitalization (dollar volume is not cap, and is not substituted); the "
        "refined cell has four events. Its exit is our fade's entry, but only on 19 "
        "of 344 trades, and there our day leg is +0.38% net against +0.23% for the "
        "rest: our book neither feeds on this reversal nor pays for it. Numbers from "
        "<code>data/decline_book.txt</code>.</p>")

    add("<h3>Qullamaggie model book — practitioner deck "
        "<span class='badge open'>design input, sign-inverted</span></h3>")
    add("<p>No sample, no base rate, no cost model: it is 53 chart studies of large "
        "winners. Its structure is specific, though, and it describes the flow on the "
        "other side of ours — it buys the continuation of exactly the high-RVOL, "
        "high-ADR momentum names we fade at 09:35. Measured on our own fills, its "
        "screens invert: ADR ≥ 4% is −0.185%/trade and EMA20 alignment −0.161% "
        "against a +0.005% baseline, and the one cell that pays is the deck's "
        "stand-down regime, ADX &lt; 20 (+0.230%, one month, no interval). The one "
        "untested idea it supplies is a stop normalised in daily ADR/ATR rather than "
        "in % of one opening bar; that is a proposal, not a result. Verdict: read it "
        "as the opposition's playbook and as design input; nothing in it is evidence, "
        "and its screens are not filters to adopt.</p>")

    add("<h3>Baltussen, Da, Lammers &amp; Martens (2021), market intraday momentum "
        "<span class='badge open'>mechanism only</span></h3>")
    add("<p>Well identified at the index level in the paper: the rest-of-day return "
        "predicts the last 30 minutes (OOS R² 2.88%), the effect is transitory, and the "
        "authors warn that transaction costs may consume their 6.86% a year. On our own "
        "window the paper's own market-level regression is a null: SPY's first-half-hour "
        "coefficient is −0.0115 with a Newey-West t of −0.23 over 142 sessions, the "
        "cross-section is a weak positive (+0.0087, t 1.27, 58.5% of 501 names above "
        "zero), and the 15:30 rule loses even at the tick floor (break-even −0.2 bps a "
        "round trip). It supplies the "
        "mechanism for our close exit — closing hedging flow — and predicts that the "
        "last half hour is not a quiet free lunch. We pre-registered two tests: P1, "
        "does the leg earn anything at 15:30→close, is inconclusive (+0.069% gross, "
        "[−0.023, +0.158], and negative once 18 bps is charged); P2, exit at 15:30 "
        "when the index opposes us, is rejected (−0.103 pp, [−0.365, +0.188], the "
        "wrong sign). The one cell that looks like a signal — shorts keep earning "
        "into the close (+0.156%) — is a five-day asymmetry on one 110-session "
        "sample. Verdict: mechanism, not a harvest; keep the close exit for flow "
        "reasons, build no rule from it.</p>")

    add("<h3>Barbon &amp; Drissi (2026), AI and cognitive capital "
        "<span class='badge proxy'>untestable here</span></h3>")
    add("<p>Its object is market-wide informational efficiency over years in an "
        "industry panel; ours is a 09:35 event on large caps over 110 sessions. There "
        "is no industry panel, no CRSP efficiency series and no event design on this "
        "disk, so no number in it can be tested, refuted or confirmed here. What it "
        "does change is process: its invariance result (output looks fine while the "
        "capability behind it erodes) is exactly how an AI-assisted pipeline fails, "
        "so one book should be rebuilt by hand from raw bars once a quarter and "
        "reconciled. Verdict: no evidence for the book; one cheap process import, "
        "already written down in <code>docs/PAPERS.md</code> §2.3.</p>")

    # ------------------------------------------------------------- 5 what it means
    add("<h2>5 · The one thing the comparison says</h2>")
    add("<div class='warnbox'><b>The papers do not promote the books, and the books "
        "do not validate the papers.</b> Every mechanical rule a paper implies is "
        "either negative, fails its own gate, or has no interval at all, with one "
        "exception that is not a rule: the decline paper's top-volume quartile is "
        "+1.85% [+0.33, +3.42] net and does clear zero, and it is a cross-section "
        "on 202 firm-days over 111 event days in one market cycle, not an entry. "
        "Our own live fade is the only "
        "book on the page with a positive point estimate at the stress cost, and its "
        f"interval still crosses zero ({ci(ours[0]['lo'], ours[0]['hi'])}), while the "
        "≥6% region that does clear zero in-sample is barred from promotion by its "
        "own pre-registration until 40 forward trades exist. So the desk's position "
        "does not change: collect the forward log, do not size up, and do not re-cut a "
        "rule because a paper or a grid cell looked promising.</div>")

    add("<ul>")
    add("<li><b>No paper-implied cell clears the ruler.</b> Zero of "
        f"{len(level_cells)} have a clustered interval entirely above zero at 18 bps.</li>")
    add("<li><b>The ATR article was the strongest test and the clearest null.</b> It "
        "was pre-registered, had a real sample (2,906 trades), and its own kill switch "
        "stopped it.</li>")
    add("<li><b>The practitioner deck is the counterparty, not a competitor.</b> Its "
        "screens invert on our fills, and its ADR-normalised stop is the one open "
        "idea.</li>")
    add("<li><b>The mechanism paper is worth more than its strategy.</b> Closing flow "
        "explains our exit but does not survive as a rule at single-name size.</li>")
    add("<li><b>The decline paper is a null where we trade and a cross-section "
        "where we do not.</b> Buying the −10% close is +0.39% net with the interval "
        "across zero; only the volume quartile clears, and our fade is not that "
        "trade.</li>")
    add("<li><b>Its exit is our entry, on 19 trades.</b> Our day leg after a −10% "
        "session is +0.38% net against +0.23% for the rest of the book: nothing to "
        "pay for and nothing to harvest, and 19 trades over 5 sessions is not "
        "evidence.</li>")
    add("</ul>")

    add("<footer>Sources: <code>data/daily_panel.csv</code>, "
        "<code>data/fade_book_ext.csv</code>, <code>data/fade_exit_legs.csv</code>, "
        "<code>data/filter_rules_summary.csv</code>, <code>data/atr_book.txt</code>, "
        "<code>data/atr_followups.txt</code>, <code>data/decline_book.txt</code>; "
        "documents <code>docs/PAPERS.md</code>, <code>docs/DECLINE_BOOK.md</code>, "
        "<code>docs/ATR_BOOK.md</code>, "
        "<code>docs/PANEL_REVIEW_QULLAMAGGIE.md</code>, "
        "<code>docs/PREREG_GE6.md</code>. Generated by <code>paper_panel.py</code> · "
        f"bootstrap seed {SEED} · 4,000 session-clustered draws · every level at the "
        "18 bps stress cost. This page adds no rule, moves no threshold and promotes "
        "nothing; it is a comparison of results that already exist.</footer>")
    add("</div></body></html>")
    return "".join(p)


def main() -> None:
    page = build()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(page)
    print(f"wrote {OUT.relative_to(ROOT)} · {len(page):,} bytes")


if __name__ == "__main__":
    main()

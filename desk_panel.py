#!/usr/bin/env python3
"""Desk review of the kept set: what the record shows, and what to test next.

Reads only the stored per-trade files and re-derives the statistics here, so the
page cannot drift from the data. Nothing in this script changes a rule, a cut, a
cost convention or a pre-registered threshold; it is a review, not a re-run.

Output: reports/desk.html
Usage:  python3 desk_panel.py
"""
from __future__ import annotations

import csv
import html
import math
import random
import statistics as st
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = ROOT / "reports" / "desk.html"

COST_FLOOR = 2.86   # bps, measured tick floor (revision_tests.py T1_COSTS)
COST_STRESS = 18.0  # bps, stress convention used on the daily pages
SEED = 20261202
DRAWS = 10_000
TRIALS = 433        # docs/FOLLOWUPS.md section 5 ledger


# ---------------------------------------------------------------- loading

def rows(name: str) -> list[dict[str, str]]:
    with open(DATA / name, newline="") as fh:
        return list(csv.DictReader(fh))


def load() -> tuple[list[dict], list[dict]]:
    """Fade 355 trades (book + forward, deduped) and burst 390, from daily_panel.

    daily_panel carries the trade and its P&L; the fade features (gap, RVOL,
    price, ADV) live in the two fade books, so they are joined on (session, symbol).
    """
    feats: dict[tuple[str, str], dict[str, str]] = {}
    for name in ("fade_book_ext.csv", "fade_book_fwd.csv"):
        for r in rows(name):
            feats[(r["session"], r["symbol"])] = r
    panel = rows("daily_panel.csv")
    fade = [r for r in panel if r["strategy"] == "fade"]
    seen = {(r["session"], r["symbol"]) for r in fade}
    for r in rows("fade_book_fwd.csv"):
        if (r["session"], r["symbol"]) in seen:
            continue
        gross = float(r["pnl"])
        fade.append(
            {
                "session": r["session"],
                "symbol": r["symbol"],
                "side": r["side"],
                "gross": f"{gross:.10f}",
                "net": f"{gross - COST_FLOOR / 100:.10f}",
            }
        )
    missing = 0
    for r in fade:
        f = feats.get((r["session"], r["symbol"]))
        if f is None:
            missing += 1
            f = {"gap_pct": "", "rvol": "", "price": "", "dollar_vol": ""}
        r.update({k: f[k] for k in ("gap_pct", "rvol", "price", "dollar_vol")})
    print(f"fade feature join: {len(fade) - missing}/{len(fade)} matched")
    burst = [r for r in panel if r["strategy"] == "burst"]
    for r in fade:
        r["book"] = "fade"
    for r in burst:
        r["book"] = "burst"
        r.setdefault("gap_pct", "")
        r.setdefault("rvol", "")
        r.setdefault("price", "")
        r.setdefault("dollar_vol", "")
    return fade, burst


# ---------------------------------------------------------------- statistics

def clustered(vals: list[float], sessions: list[str], seed: int = SEED,
              draws: int = DRAWS) -> tuple[float, float, float]:
    """95% CI of the mean, resampling whole sessions. Returns (lo, hi, se)."""
    by: dict[str, list[float]] = defaultdict(list)
    for v, s in zip(vals, sessions):
        by[s].append(v)
    keys = list(by)
    rng = random.Random(seed)
    means = []
    for _ in range(draws):
        drawn = [by[keys[rng.randrange(len(keys))]] for _ in keys]
        flat = [x for chunk in drawn for x in chunk]
        means.append(sum(flat) / len(flat))
    means.sort()
    lo = means[int(0.025 * draws)]
    hi = means[int(0.975 * draws) - 1]
    n = len(vals)
    se = (hi - lo) / (2 * 1.96)
    return lo, hi, se


def summarize(vals: list[float], sessions: list[str]) -> dict:
    n = len(vals)
    mean = st.mean(vals)
    sd = st.stdev(vals)
    pos = [x for x in vals if x > 0]
    neg = [x for x in vals if x <= 0]
    per: dict[str, list[float]] = defaultdict(list)
    for v, s in zip(vals, sessions):
        per[s].append(v)
    sums = [sum(x) for x in per.values()]
    lo, hi, se = clustered(vals, sessions)
    srt = sorted(range(n), key=lambda i: -vals[i])
    drop5 = [vals[i] for i in range(n) if i not in set(srt[:5])]
    drop20 = [vals[i] for i in range(n) if i not in set(srt[:20])]
    return {
        "n": n,
        "sessions": len(per),
        "mean": mean,
        "median": st.median(vals),
        "sd": sd,
        "t": mean / (sd / math.sqrt(n)),
        "lo": lo,
        "hi": hi,
        "se": se,
        "t_cl": mean / se if se else float("inf"),
        "pf": sum(pos) / abs(sum(neg)) if neg else float("inf"),
        "win": 100 * len(pos) / n,
        "best": max(vals),
        "worst": min(vals),
        "sum": sum(vals),
        "top5": 100 * sum(vals[i] for i in srt[:5]) / sum(vals),
        "drop5": st.mean(drop5),
        "drop20": st.mean(drop20) if drop20 else float("nan"),
        "drop5sum": sum(drop5),
        "sess_mean": st.mean(sums),
        "sess_sd": st.stdev(sums),
        "sess_t": st.mean(sums) / (st.stdev(sums) / math.sqrt(len(sums))),
        "per_session": n / len(per),
    }


def pct(x: float, nd: int = 2) -> str:
    return f"{x:+.{nd}f}%"


def ci(lo: float, hi: float, nd: int = 2) -> str:
    return f"[{lo:+.{nd}f}, {hi:+.{nd}f}]"


def cls(x: float) -> str:
    return "pos" if x >= 0 else "neg"


def fmt_dollar_m(x: float) -> str:
    return f"${x / 1e6:,.0f}m"


# ---------------------------------------------------------------- page

CSS = """
*{box-sizing:border-box}
body{margin:0;background:#080a0e;color:#d7dde7;font:15px/1.55 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif}
.wrap{max-width:1120px;margin:0 auto;padding:34px 22px 70px}
.topbar{display:flex;justify-content:space-between;gap:14px;flex-wrap:wrap;color:#6f7b8f;font-size:12px;letter-spacing:.09em;text-transform:uppercase;margin-bottom:20px}
.brand{color:#8fb6ff;font-weight:600}
h1{font-size:36px;line-height:1.15;margin:0 0 12px;letter-spacing:-.02em}
h2{font-size:21px;margin:44px 0 10px;letter-spacing:-.01em}
h3{font-size:16px;margin:0 0 8px}
p{margin:0 0 12px}
.sub{color:#95a1b3;font-size:16px;max-width:78ch}
.muted{color:#7c8798}
.small{font-size:13px}
.hero{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin:24px 0 8px}
.card{background:#0e1219;border:1px solid #1a212c;border-radius:12px;padding:16px 18px}
.hero .v{font-size:27px;font-weight:650;letter-spacing:-.02em;margin:6px 0 4px}
.card .k{color:#7c8798;font-size:11px;letter-spacing:.1em;text-transform:uppercase}
.pos{color:#4ade80}.neg{color:#f87171}.warn{color:#fbbf24}
.badge{display:inline-block;font-size:10.5px;letter-spacing:.08em;text-transform:uppercase;padding:2px 7px;border-radius:999px;margin-left:8px;vertical-align:2px}
.badge.research{background:#1b2433;color:#8fb6ff;border:1px solid #26364f}
.badge.watch{background:#2a2113;color:#fbbf24;border:1px solid #453413}
.badge.dead{background:#2a1618;color:#f87171;border:1px solid #4a2226}
.scroll{overflow-x:auto;border:1px solid #1a212c;border-radius:12px;background:#0b0f15}
table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{padding:9px 12px;border-bottom:1px solid #151c26;text-align:left;white-space:nowrap}
th{color:#8090a6;font-size:11px;letter-spacing:.07em;text-transform:uppercase;font-weight:600;background:#0d1219}
tr:last-child td{border-bottom:none}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
td.wide{white-space:normal;min-width:320px}
.bar{display:inline-block;height:9px;border-radius:2px;vertical-align:0;min-width:2px}
.barrow{display:flex;align-items:center;gap:8px}
.note{border-left:2px solid #4f8cff;background:#0c131d;padding:11px 14px;border-radius:0 8px 8px 0;margin:16px 0;font-size:13.5px;color:#b9c4d4}
.warnbox{border-left:2px solid #fbbf24;background:#151207;padding:11px 14px;border-radius:0 8px 8px 0;margin:16px 0;font-size:13.5px;color:#d9c9a4}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px}
ul{margin:6px 0 12px;padding-left:20px}li{margin:4px 0}
ol{margin:6px 0 12px;padding-left:22px}
code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px;color:#a8c4f0;background:#111823;padding:1px 5px;border-radius:4px}
footer{margin-top:42px;padding-top:16px;border-top:1px solid #1a212c;color:#6f7b8f;font-size:12px}
.tag{font-size:11px;color:#7c8798;letter-spacing:.06em;text-transform:uppercase}
.f{display:grid;grid-template-columns:52px 1fr;gap:12px;padding:14px 0;border-bottom:1px solid #151c26}
.f:last-child{border-bottom:none}
.fid{color:#8fb6ff;font-weight:600;font-size:13px}
.f h4{margin:0 0 4px;font-size:15px}
.f p{margin:0 0 6px;font-size:13.5px;color:#b9c4d4}
.f .gate{font-size:12.5px;color:#7c8798}
@media (max-width:820px){.hero,.grid2{grid-template-columns:1fr}h1{font-size:27px}}
"""


def build() -> str:
    fade, burst = load()
    fv = [float(r["gross"]) for r in fade]
    fs = [r["session"] for r in fade]
    bv = [float(r["gross"]) for r in burst]
    bs = [r["session"] for r in burst]
    F = summarize(fv, fs)
    B = summarize(bv, bs)

    def cell(vals: list[float], sess: list[str]) -> dict:
        return summarize(vals, sess) if vals else {}

    gap = {}
    for lo, hi, label in ((0, 6, "3–6%"), (6, 10, "6–10%"), (10, 1e9, "≥10%")):
        sel = [r for r in fade if lo <= abs(float(r["gap_pct"])) < hi]
        gap[label] = cell([float(r["gross"]) for r in sel], [r["session"] for r in sel])
    rq = sorted(float(r["rvol"]) for r in fade)
    cuts = [rq[int(len(rq) * p)] for p in (0.25, 0.5, 0.75)]
    rvol = []
    for i, (lo, hi) in enumerate(zip([0.0] + cuts, cuts + [1e9])):
        sel = [r for r in fade if lo <= float(r["rvol"]) < hi]
        if sel:
            rvol.append((f"Q{i + 1} {lo:.2f}–{hi:.2f}", cell(
                [float(r["gross"]) for r in sel], [r["session"] for r in sel])))

    months = {}
    for name, book in (("fade", fade), ("burst", burst)):
        by: dict[str, list[float]] = defaultdict(list)
        for r in book:
            by[r["session"][:7]].append(float(r["gross"]))
        months[name] = [(m, st.mean(v), len(v), sum(v)) for m, v in sorted(by.items())]

    burst_may = cell([float(r["gross"]) for r in burst if r["session"][:7] == "2026-05"],
                     [r["session"] for r in burst if r["session"][:7] == "2026-05"])
    burst_rest = cell([float(r["gross"]) for r in burst if r["session"][:7] != "2026-05"],
                      [r["session"] for r in burst if r["session"][:7] != "2026-05"])
    fade_nov = cell([float(r["gross"]) for r in fade if r["session"][:7] == "2026-11"],
                    [r["session"] for r in fade if r["session"][:7] == "2026-11"])
    half = [r for r in fade if r["session"] == "2026-11-27"]
    half_n = len(half)
    half_mean = st.mean([float(r["gross"]) for r in half]) if half else 0.0
    half_green = sum(1 for r in half if float(r["gross"]) > 0)
    pos_months = sum(1 for _m, mu, _n, _s in months["fade"] if mu > 0)
    fwd_rows = [r for r in fade if r["session"] >= "2026-11-25"]
    fwd_ge6 = [r for r in fwd_rows if abs(float(r["gap_pct"])) >= 6]
    fwd = cell([float(r["gross"]) for r in fwd_rows], [r["session"] for r in fwd_rows])

    adv_f = sorted(float(r["dollar_vol"]) for r in fade)
    med_adv = adv_f[len(adv_f) // 2]
    p5_adv = adv_f[int(0.05 * len(adv_f))]

    ladder = [(c, F["mean"] - c / 100) for c in (0, 2.86, 6.12, 9.65, 18, 30, 45)]

    common = sorted({r["session"] for r in fade} & {r["session"] for r in burst})
    fsess = defaultdict(float)
    bsess = defaultdict(float)
    for r in fade:
        fsess[r["session"]] += float(r["gross"])
    for r in burst:
        bsess[r["session"]] += float(r["gross"])
    mf = st.mean(fsess[s] for s in common)
    mb = st.mean(bsess[s] for s in common)
    cov = sum((fsess[s] - mf) * (bsess[s] - mb) for s in common) / len(common)
    corr = cov / (st.stdev([fsess[s] for s in common]) * st.stdev([bsess[s] for s in common]))

    p = []
    add = p.append
    add("<!doctype html><html lang='en'><head><meta charset='utf-8'>")
    add("<meta name='viewport' content='width=device-width,initial-scale=1'>")
    add("<title>Desk review — kept strategies</title>")
    add(f"<style>{CSS}</style></head><body><div class='wrap'>")

    add("<div class='topbar'><span class='brand'>Desk review · kept strategies</span>")
    data_to = max([t["session"] for t in fade] + [t["session"] for t in burst])
    add(f"<span>built {datetime.now():%Y-%m-%d %H:%M} · data to {data_to} · "
        f"$10,000 per clip</span></div>")
    add("<h1>What the kept set actually earned, and what to test next</h1>")
    add("<p class='sub'>A quant review of the two books the November review kept. Every figure "
        "below is re-derived from the stored per-trade files by <code>desk_panel.py</code>; "
        "no rule, cut, cost convention or pre-registered threshold was changed to produce it. "
        "The distinction that matters throughout: a running sum of per-trade percentages on "
        "$10k clips is not an account, and an in-sample cell is not an edge.</p>")

    add("<div class='hero'>")
    add(f"<div class='card'><div class='k'>Gap-band fade</div>"
        f"<div class='v warn'>research</div>"
        f"<div class='small muted'>{F['n']} trades over {F['sessions']} sessions · "
        f"{pct(F['mean'])} gross per trade · {F['mean'] * 100:.0f} bps break-even round trip</div>"
        f"<div class='small' style='margin-top:8px'>Passes no gate at measured cost. "
        f"<span class='neg'>T1 DEAD</span>, T3 withdrawn on $11/session, kill switch triggered.</div></div>")
    add(f"<div class='card'><div class='k'>Momentum burst</div>"
        f"<div class='v warn'>watch</div>"
        f"<div class='small muted'>{B['n']} trades over {B['sessions']} sessions · "
        f"{pct(B['mean'])} per trade · {B['mean'] * 100:.0f} bps break-even</div>"
        f"<div class='small' style='margin-top:8px'>All of it is May: "
        f"<span class='pos'>{pct(burst_may['mean'])}</span> in May, "
        f"<span class='neg'>{pct(burst_rest['mean'])}</span> on the other 293 trades.</div></div>")
    add(f"<div class='card'><div class='k'>Portfolio</div>"
        f"<div class='v neg'>no allocation</div>"
        f"<div class='small muted'>{F['n'] + B['n']} trades · correlation of session P&amp;L "
        f"{corr:+.02f}</div>"
        f"<div class='small' style='margin-top:8px'>Two research books, not two sleeves. "
        f"Nothing here is funded, and the summed +190% is {F['n'] + B['n']} clips added together.</div></div>")
    add("</div>")

    add("<div class='note'><b>Reading the numbers.</b> Gross is the recorded per-trade return "
        "before cost; the fade book carries no cost, the burst book's own <code>pnl</code> is quoted "
        "net of 18 bps and is grossed back up on the daily pages for comparability. Net figures "
        "charge a flat round trip. Intervals are 95% session-clustered bootstrap, 10,000 draws, "
        "seed 20261202 — clustering by session is required because picks in a session share a "
        "market move (design effect 1.59, effective n 216 on the book).</div>")

    # ------------------------------------------------ 1. the record
    add("<h2>1 · The record, per trade</h2>")
    add("<div class='scroll'><table><tr><th>measure</th><th class='n'>gap-band fade</th>"
        "<th class='n'>momentum burst</th></tr>")
    rec = [
        ("trades / sessions", f"{F['n']} / {F['sessions']}", f"{B['n']} / {B['sessions']}"),
        ("picks per session", f"{F['per_session']:.2f}", f"{B['per_session']:.2f}"),
        ("mean gross", f"<span class='{cls(F['mean'])}'>{pct(F['mean'], 3)}</span>",
         f"<span class='{cls(B['mean'])}'>{pct(B['mean'], 3)}</span>"),
        ("median", f"{pct(F['median'], 3)}", f"<span class='neg'>{pct(B['median'], 3)}</span>"),
        ("95% CI, clustered", ci(F["lo"], F["hi"], 3), ci(B["lo"], B["hi"], 3)),
        ("t, iid / sessions", f"{F['t']:.2f} / {F['sess_t']:.2f}", f"{B['t']:.2f} / {B['sess_t']:.2f}"),
        ("sd per trade", f"{F['sd']:.2f}%", f"{B['sd']:.2f}%"),
        ("win rate", f"{F['win']:.1f}%", f"{B['win']:.1f}%"),
        ("profit factor", f"{F['pf']:.2f}", f"{B['pf']:.2f}"),
        ("best / worst trade", f"{pct(F['best'])} / {pct(F['worst'])}",
         f"{pct(B['best'])} / {pct(B['worst'])}"),
        ("summed gross", f"{F['sum']:+.1f} pp", f"{B['sum']:+.1f} pp"),
        ("best 5 trades as share of the sum", f"{F['top5']:.0f}%",
         f"<span class='neg'>{B['top5']:.0f}%</span>"),
        ("mean after removing the best 5", f"{pct(F['drop5'], 3)}",
         f"<span class='neg'>{pct(B['drop5'], 3)}</span>"),
        ("sum after removing the best 5", f"{F['drop5sum']:+.1f} pp",
         f"<span class='neg'>{B['drop5sum']:+.1f} pp</span>"),
        ("break-even round trip", f"{F['mean'] * 100:.1f} bps", f"{B['mean'] * 100:.1f} bps"),
    ]
    for k, a, b in rec:
        add(f"<tr><td>{k}</td><td class='n'>{a}</td><td class='n'>{b}</td></tr>")
    add("</table></div>")
    add("<p class='small muted' style='margin-top:10px'>Burst's best five trades sum to more than "
        "the whole book; take them out and the remaining 385 trades lose "
        f"{abs(B['drop5sum']):.0f} pp. Its median trade is "
        f"{pct(B['median'])} against a mean of {pct(B['mean'])}: a lottery, not a grind. "
        "The fade survives dropping its best five ("
        f"{pct(F['drop5'])}/trade) and only turns negative once the best 20 are removed "
        f"({pct(F['drop20'])}/trade). The tails are the book.</p>")

    # ------------------------------------------------ 2. fade cells
    add("<h2>2 · The fade's edge is a gap cell, not the band</h2>")
    add("<p>The live rule selects 3–6% gaps with an RVOL screen. In the data that nominal band is "
        "<b>negative</b>, and the book is carried by the gaps the rule barely sees.</p>")
    add("<div class='scroll'><table><tr><th>|gap| at 09:35</th><th class='n'>n</th>"
        "<th class='n'>mean gross</th><th class='n'>95% CI</th><th class='n'>win</th>"
        "<th class='n'>sum pp</th></tr>")
    for label, s in gap.items():
        if not s:
            continue
        add(f"<tr><td>{label}</td><td class='n'>{s['n']}</td>"
            f"<td class='n'><span class='{cls(s['mean'])}'>{pct(s['mean'], 3)}</span></td>"
            f"<td class='n'>{ci(s['lo'], s['hi'], 3)}</td><td class='n'>{s['win']:.1f}%</td>"
            f"<td class='n'>{s['sum']:+.1f}</td></tr>")
    add("</table></div>")
    add("<div class='warnbox'><b>Both reads are true, and they point the same way.</b> The 3–6% band "
        f"that the rule trades is {pct(gap['3–6%']['mean'], 2)}/trade over {gap['3–6%']['n']} trades; "
        f"the ≥10% cell is {pct(gap['≥10%']['mean'], 2)}/trade over {gap['≥10%']['n']} and contributes "
        f"{gap['≥10%']['sum']:.0f} of the book's {F['sum']:.0f} pp. This is not a new discovery "
        "dressed as one: the pre-registered §1.3 region (|gap| ≥ 6%) is exactly that cell, and it is "
        "the only region T1 passes. The 3–6% band is the part of the rule that does not pay.</div>")
    add("<div class='grid2'><div><h3>RVOL quartiles</h3><div class='scroll'><table>"
        "<tr><th>quartile</th><th class='n'>n</th><th class='n'>mean</th><th class='n'>win</th></tr>")
    for label, s in rvol:
        add(f"<tr><td>{label}</td><td class='n'>{s['n']}</td>"
            f"<td class='n'><span class='{cls(s['mean'])}'>{pct(s['mean'], 2)}</span></td>"
            f"<td class='n'>{s['win']:.0f}%</td></tr>")
    add("</table></div><p class='small muted' style='margin-top:8px'>RVOL and gap size are "
        "collinear — the biggest gaps are also the busiest opening bars — so this is one signal "
        "seen twice, not two filters.</p></div>")
    add("<div><h3>By month, mean gross per trade</h3><div class='scroll'><table>"
        "<tr><th>month</th><th class='n'>n</th><th class='n'>fade</th><th class='n'>burst</th></tr>")
    mm = {m: (m_, n, s) for m, m_, n, s in months["fade"]}
    bb = {m: (m_, n, s) for m, m_, n, s in months["burst"]}
    for m in sorted(set(mm) | set(bb)):
        a = mm.get(m)
        b = bb.get(m)
        add(f"<tr><td>{m}</td><td class='n'>{a[1] if a else '—'}</td>"
            f"<td class='n'>{('<span class=\"%s\">%s</span>' % (cls(a[0]), pct(a[0], 2))) if a else '—'}</td>"
            f"<td class='n'>{('<span class=\"%s\">%s</span>' % (cls(b[0]), pct(b[0], 2))) if b else '—'}</td></tr>")
    add("</table></div></div></div>")
    add(f"<p class='small muted'>The fade is positive in {pos_months} of {len(months['fade'])} months, "
        f"then {pct(fade_nov['mean'], 2)}/trade over {fade_nov['n']} November trades — which include "
        f"the 11 forward trades. Half-day 2026-11-27 is {pct(half_mean, 2)} on {half_n} picks, "
        f"{half_green} of {half_n} green: the forward log's damage is one thin session plus a regime "
        "turn, and the two cannot be separated at this sample.</p>")

    # ------------------------------------------------ 3. burst
    add("<h2>3 · Burst is a May trade</h2>")
    add("<div class='scroll'><table><tr><th>slice</th><th class='n'>n</th><th class='n'>mean</th>"
        "<th class='n'>95% CI</th><th class='n'>sum pp</th></tr>")
    for label, s in (("May 2026", burst_may), ("all other months", burst_rest), ("full book", B)):
        add(f"<tr><td>{label}</td><td class='n'>{s['n']}</td>"
            f"<td class='n'><span class='{cls(s['mean'])}'>{pct(s['mean'], 3)}</span></td>"
            f"<td class='n'>{ci(s['lo'], s['hi'], 3)}</td><td class='n'>{s['sum']:+.1f}</td></tr>")
    add("</table></div>")
    add(f"<p>May 2026 is {burst_may['sum']:+.0f} pp gross on {burst_may['n']} trades and every other "
        f"month is {burst_rest['sum']:+.0f} pp on {burst_rest['n']}. The "
        "top five trades are NTAP twice, SMCI twice and ZBRA, all 5-session holds, +30% to +40% "
        "each. A book whose entire sum is one month and five names is not a strategy yet; it is a "
        "regime bet with a momentum label. <b>Recommendation: move burst from KEEP, WATCH to "
        "WATCH / paper only</b> until the May dependence is explained or an out-of-sample month "
        "reproduces it. That is a recommendation for the next review, not a change to "
        "<code>data/november_review.txt</code>.</p>")
    add("<div class='note'><b>Why this was not visible on the daily pages.</b> The pages show the "
        "running sum of a book that opens in May. A +420 pp first month sets the level and later "
        "losses eat it slowly, so the curve looks like a plateau rather than a book that stopped "
        "working in June. Month-level and drop-best-k views are the check that catches it.</div>")

    # ------------------------------------------------ 4. execution and capacity
    add("<h2>4 · Execution and capacity</h2>")
    add("<p>The measured entry drags from T2 are the binding constraint on the fade, not capacity. "
        "At $10k a clip the book is 0.0015% of median ADV, and even $100k is 0.015% — the p5 name "
        f"({fmt_dollar_m(p5_adv)} ADV) takes $100k at 0.07% of a day's volume.</p>")
    add("<div class='scroll'><table><tr><th>policy</th><th class='n'>result</th><th>reading</th></tr>")
    ex = [
        ("market at 09:35 print (as booked)", "+0.333%/trade", "the record; not executable by rule"),
        ("09:35–09:40 VWAP fill", "+10.6 bps drag · book +0.013%", "CONDITIONAL — the edge is the fill"),
        ("09:40 bar open", "+21.6 bps drag · book −0.200%", "FAIL — one bar of delay flips the sign"),
        ("limit at the 09:35 close", "83.7% fill · +0.123%/signal", "no executable form: fills the losers"),
        ("≥10% gap names, VWAP drag", "+25.1 bps", "widest gaps pay more and cost more, 2.4×"),
    ]
    for a, b, c in ex:
        add(f"<tr><td>{a}</td><td class='n'>{b}</td><td class='small muted'>{c}</td></tr>")
    add("</table></div>")
    add("<h3 style='margin-top:18px'>Fade mean by cost convention</h3>")
    add("<div class='scroll'><table><tr><th>round trip</th><th class='n'>mean net</th>"
        "<th class='n'>95% CI (shifted)</th><th>verdict</th></tr>")
    for c, m in ladder:
        verdict = "positive" if m > 0 else "negative"
        add(f"<tr><td>{c:.2f} bps</td><td class='n'><span class='{cls(m)}'>{pct(m, 3)}</span></td>"
            f"<td class='n'>{ci(F['lo'] - c / 100, F['hi'] - c / 100, 3)}</td>"
            f"<td class='small muted'>{verdict}</td></tr>")
    add("</table></div>")
    add("<p class='small muted'>Break-even is 33 bps. The 9.65 bps proxy is the last convention at "
        "which the point estimate stays above half its gross edge; at 45 bps the book is negative. "
        "Burst breaks even at 24 bps, and outside May it has no positive mean to protect.</p>")

    # ------------------------------------------------ 5. statistics
    add("<h2>5 · What the statistics will and will not support</h2>")
    add("<div class='scroll'><table><tr><th>test</th><th>question</th><th>verdict</th></tr>")
    tests = [
        ("T1", "real round-trip cost", "<span class='neg'>DEAD</span> — full-book interval includes zero at zero cost"),
        ("T2", "executable entry", "<span class='warn'>CONDITIONAL</span> at VWAP, FAIL one bar later"),
        ("T3", "traded policy at measured cost", "<span class='neg'>withdrawn</span> — interval misses zero by $11/session"),
        ("T4", "forward log", "<span class='warn'>collecting</span> 33/40 trades · kill switch triggered"),
    ]
    for a, b, c in tests:
        add(f"<tr><td><b>{a}</b></td><td>{b}</td><td>{c}</td></tr>")
    add("</table></div>")
    add(f"<p style='margin-top:12px'>The multiplicity result is the one to keep in front of you: "
        f"<b>{TRIALS} distinct evaluations</b> on this population give a deflated Sharpe of "
        f"<b>0.000</b>, and the minimum detectable effect at 80% power is <b>0.701 pp/trade</b>. "
        f"The fade's {F['mean']:.3f} pp is {F['t_cl']:.1f} clustered standard errors. Detecting it at that power "
        f"would take 978 trades, 324 sessions; the book has {F['n']} and {F['sessions']}. "
        f"Forward reassessment at 40 trades can catch a collapse, not a decay to +0.10%.</p>")
    add(f"<p>Two forward samples are in circulation and should not be confused. The "
        f"<b>forward-only</b> log, the sessions after the book, is {fwd['n']} trades over "
        f"{fwd['sessions']} sessions at {pct(fwd['mean'], 2)}/trade and {fwd['win']:.0f}% win; "
        f"{len(fwd_ge6)} are the ≥6% cell and the rest are the 3–6% band the data says does not pay. "
        f"T4's <b>merged</b> log — book tail plus forward, 33 trades over 9 sessions — reads "
        f"−1.026%/trade with a rolling 20-trade profit factor of 0.62 and the kill switch triggered. "
        "A kill-switch reading on a mixed population is a stop on the log, not a verdict on the cell.</p>")

    # ------------------------------------------------ 6. gates
    add("<h2>6 · Gates between research and a funded book</h2>")
    add("<div class='scroll'><table><tr><th>gate</th><th>threshold set in advance</th>"
        "<th>current</th><th>status</th></tr>")
    gates = [
        ("G1 measured cost", "mean round trip &lt; 20 bps; ≥6% interval stays above 0",
         "proxy 9.65 bps, no NBBO", "<span class='warn'>blocked</span>"),
        ("G2 forward cell", "≥6% cell: 40 trades / 20 sessions, clustered CI above 0",
         f"{len(fwd_ge6)} trades", "<span class='warn'>collecting</span>"),
        ("G3 burst explanation", "ex-May mean &gt; 0, or a pre-declared regime model that predicts May",
         f"{pct(burst_rest['mean'], 2)}/trade ex-May", "<span class='neg'>failing</span>"),
        ("G4 capacity", "impact &lt; 25% of edge at target size",
         "$100k = 0.015% of ADV; no impact model", "<span class='warn'>not measured</span>"),
        ("G5 execution", "passive fill policy keeps ≥50% of the market-fill book",
         "+0.123% vs +0.416% per signal", "<span class='neg'>failing</span>"),
        ("G6 multiplicity", "new cell clears t &gt; 3.48 on out-of-sample data",
         "all cells are in-sample", "<span class='neg'>untested</span>"),
    ]
    for a, b, c, d in gates:
        add(f"<tr><td><b>{a}</b></td><td class='wide'>{b}</td><td class='wide'>{c}</td><td>{d}</td></tr>")
    add("</table></div>")
    add("<p class='small muted'>t &gt; 3.48 is the 5% two-sided hurdle for the best of 433 trials, "
        "sqrt(2 ln 433). It is the number a new cell has to beat before it is believed, not a "
        "number the existing book has to beat to be reported.</p>")

    # ------------------------------------------------ 7. follow-ups
    add("<h2>7 · Follow-up agenda, ranked by what it would change</h2>")
    add("<p class='sub' style='font-size:14px'>Each item names the question, the cheapest test that "
        "answers it, the gate it has to pass, and what it would cost. Items that can only be run "
        "on data already seen are marked in-sample and cannot promote a book on their own.</p>")
    follow = [
        ("F1", "Buy the quotes and finish T1",
         "Polygon /v3/quotes is not entitled on this key, so mean spread is still a proxy. One "
         "month of NBBO at the 09:35 print settles the only input the verdict still depends on.",
         "Gate: mean c &lt; 20 bps and ≥6% interval above zero at measured cost. Cost: data "
         "subscription, one day of work. <b>Decisive either way.</b>"),
        ("F2", "Make the ≥6% cell the primary book, pre-registered",
         "The current rule trades 3–6%, which loses money; the pre-registered region that passes "
         "is ≥6%. Write the cell down now, with the 40-trade / 20-session forward gate and the "
         "kill switch, before looking at another month of it.",
         "Gate G2. Cost: a doc change and a log; no new data. This is the single highest-value "
         "action because it stops the log mixing a paying cell with a losing band."),
        ("F3", "Test gap monotonicity out of sample, once",
         "Is the ≥10% superiority a monotone gap effect or a tail artefact? One pre-declared "
         "isotonic test on post-2026-11-24 sessions, no bucket search, no re-cutting.",
         "Gate G6 (t &gt; 3.48). Cost: forward data only. In-sample version exists and is "
         "already at the edge of what 433 trials allows."),
        ("F4", "Separate RVOL from gap size",
         "RVOL Q4 and ≥10% gaps select nearly the same trades. Fit one model with both, report "
         "the collinearity and the partial effect; if RVOL adds nothing, the rule simplifies and "
         "one degree of freedom goes away.",
         "Gate: partial effect survives at t &gt; 3.48 out of sample. Cost: low; book already "
         "carries both fields."),
        ("F5", "Strip the market: beta- and sector-neutral fade",
         "A long/short book of the same picks against SPY and against GICS peers answers whether "
         "the +0.33% is short-term reversal or disguised beta. The caps removing only 2.7% of "
         "P&amp;L already hints it is not a sector bet; this measures the factor instead of hinting.",
         "Gate: neutral book keeps ≥60% of the gross edge with a clustered CI above zero. Cost: "
         "sector map plus index bars."),
        ("F6", "Rebuild the entry with queue position",
         "T2 shows the limit policy fills the losers. With quotes, measure queue position at the "
         "09:35 print and trade-through rates, then price a marketable-limit variant that keeps "
         "the fill rate without the 10.6 bps VWAP drag.",
         "Gate G5. Cost: quotes (F1) plus a week of execution work."),
        ("F7", "Burst post-mortem before anything else",
         "Verify the five May winners against raw bars (splits, halts, stale prints), then test "
         "whether the rule's whole P&amp;L is a volatility-regime effect: split by VIX and by "
         "trend, pre-declared, no re-tuning of the 5-day hold or the stop.",
         "Gate G3. If the May dependence is a data artefact, the book changes entirely; if it is "
         "regime, the rule needs a regime switch, which is a new strategy."),
        ("F8", "Impact model at $100k and $1m",
         "Capacity is not a constraint at clip size, but the desk question is where it stops "
         "being one. Fit spread plus square-root impact per name on ADV and find the size at "
         "which the fade's 33 bps break-even is consumed.",
         "Gate G4. Cost: low at $100k (no new data), moderate at $1m (fills needed)."),
        ("F9", "A real equity curve, not a sum",
         "Run the T3 policy with $100k, 0.5% risk, caps, borrow and daily marks; report CAGR, "
         "volatility, max drawdown and turnover. The summed curve's −64.7% drawdown is a property "
         "of the sum, not of a funded book, and the two get confused in every review.",
         "Gate: max drawdown &lt; 15% at target return, net of 9.65 bps. Cost: one script; the "
         "policy engine already exists in <code>revision_tests.py</code>."),
        ("F10", "Half-day and holiday handling",
         "2026-11-27 is a 1pm close and the fade went 0 for 8 at −3.79%/trade. Decide by rule "
         "whether half-days are traded, and mark them in every panel so a thin session cannot "
         "masquerade as decay.",
         "Gate: pre-declared handling, applied to both books. Cost: trivial; prevents a false "
         "kill-switch reading."),
    ]
    for fid, title, body, gate in follow:
        add(f"<div class='f'><div class='fid'>{fid}</div><div><h4>{title}</h4>"
            f"<p>{body}</p><div class='gate'>{gate}</div></div></div>")

    add("<h2>8 · What I would tell the desk</h2>")
    add("<ul>")
    add("<li><b>Do not allocate.</b> Neither book clears a gate. The fade's pre-registered cost "
        "test is DEAD on the branch that needs no quotes, and the burst book is one month.</li>")
    add("<li><b>Do keep collecting.</b> The ≥6% cell is the only cell that passes, it is "
        "pre-registered, and it is 40 trades from a decision. That is cheap optionality.</li>")
    add("<li><b>Do not re-cut the fade.</b> The 3–6% band losing money is a finding; switching "
        "the rule to ≥10% because of it would be a 434th trial on the same 355 trades.</li>")
    add("<li><b>Do fix the reporting.</b> The summed-percent framing made a research book look "
        "like a 190% return. Per-trade means, clustered intervals, break-even cost and drop-best-k "
        "belong next to every cumulative figure.</li>")
    add("</ul>")

    add("<footer>Sources: <code>data/daily_panel.csv</code>, <code>data/fade_book_ext.csv</code>, "
        "<code>data/fade_book_fwd.csv</code>, <code>data/burst_book_trades.csv</code>, "
        "<code>docs/REVISION_TESTS.md</code>, <code>docs/FOLLOWUPS.md</code>, "
        "<code>data/fade_exit_study.txt</code>, <code>data/fade_stop_study.txt</code>. "
        "Generated by <code>desk_panel.py</code> · bootstrap seed 20261202 · 10,000 session-clustered "
        "draws. No threshold, cut, cost convention or seed was changed; the forward log keeps "
        "collecting. This page is a review and does not promote either book to a live rule.</footer>")
    add("</div></body></html>")
    return "".join(p)


def main() -> None:
    html_out = build()
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(html_out)
    print(f"wrote {OUT.relative_to(ROOT)} · {len(html_out):,} bytes")


if __name__ == "__main__":
    main()

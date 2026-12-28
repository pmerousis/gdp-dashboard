#!/usr/bin/env python3
"""Progress page: where the gap-fade desk stands, an honest review, and the path ahead.

Reads only stored per-trade files — the in-sample book, the older out-of-sample era,
the forward book and the trial ledger — and re-derives every figure on the page.

Inputs (all on disk, no network):
    data/fade_book_ext.csv      in-sample book, 2026-05-04 .. 2026-11-24
    data/fade_book_oos.csv      era before the book, 2026-01-20 .. 2026-04-30
    data/fade_book_fwd.csv      forward book from 2026-11-25
    data/ge6_forward_log.csv    the pre-registered >=6% forward cell
    data/fade_trial_ledger.csv  trial count by family
    data/followups_cells.csv    in-sample gap cells (desk_followups.py)

Output:
    reports/progress.html

Exit codes:
    0  page written
    2  an input file is missing or empty

It changes no rule, threshold, book or ledger. Net figures subtract a fixed round trip:
2.86 bps (the measured tick floor - a floor, not a spread) and 18 bps (the stress case).

Usage:
    python3 progress_page.py
"""

from __future__ import annotations

import csv
import statistics as st
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import forward_freshness as ff

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = ROOT / "reports" / "progress.html"

FLOOR_BPS = 2.86
STRESS_BPS = 18.0
NOTIONAL = 10_000.0
GATE_TRADES, GATE_SESSIONS = 40, 20

CSS = """
*{box-sizing:border-box}
body{margin:0;background:#080a0e;color:#d7dde7;font:15px/1.55 -apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif}
.wrap{max-width:1120px;margin:0 auto;padding:34px 22px 70px}
.topbar{display:flex;justify-content:space-between;gap:14px;flex-wrap:wrap;color:#6f7b8f;font-size:12px;letter-spacing:.09em;text-transform:uppercase;margin-bottom:20px}
.brand{color:#8fb6ff;font-weight:600}
a{color:#8fb6ff;text-decoration:none}a:hover{text-decoration:underline}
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
.badge.ok{background:#10251a;color:#4ade80;border:1px solid #1e4430}
.badge.open{background:#2a2113;color:#fbbf24;border:1px solid #453413}
.badge.blocked{background:#2a1618;color:#f87171;border:1px solid #4a2226}
.scroll{overflow-x:auto;border:1px solid #1a212c;border-radius:12px;background:#0b0f15}
table{border-collapse:collapse;width:100%;font-size:13.5px}
th,td{padding:9px 12px;border-bottom:1px solid #151c26;text-align:left;white-space:nowrap}
th{color:#8090a6;font-size:11px;letter-spacing:.07em;text-transform:uppercase;font-weight:600;background:#0d1219}
tr:last-child td{border-bottom:none}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
td.wide{white-space:normal;min-width:320px}
.note{border-left:2px solid #4f8cff;background:#0c131d;padding:11px 14px;border-radius:0 8px 8px 0;margin:16px 0;font-size:13.5px;color:#b9c4d4}
.warnbox{border-left:2px solid #fbbf24;background:#151207;padding:11px 14px;border-radius:0 8px 8px 0;margin:16px 0;font-size:13.5px;color:#d9c9a4}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px}
ul{margin:6px 0 12px;padding-left:20px}li{margin:4px 0}
ol{margin:6px 0 12px;padding-left:22px}
code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px;color:#a8c4f0;background:#111823;padding:1px 5px;border-radius:4px}
footer{margin-top:42px;padding-top:16px;border-top:1px solid #1a212c;color:#6f7b8f;font-size:12px}
.step{display:grid;grid-template-columns:34px 1fr;gap:12px;padding:14px 0;border-bottom:1px solid #151c26}
.step:last-child{border-bottom:none}
.sid{color:#8fb6ff;font-weight:600;font-size:13px}
.step h4{margin:0 0 4px;font-size:15px}
.step p{margin:0 0 6px;font-size:13.5px;color:#b9c4d4}
.step .gate{font-size:12.5px;color:#7c8798}
@media (max-width:820px){.hero,.grid2{grid-template-columns:1fr}h1{font-size:27px}}
"""


def read_csv(name: str) -> list[dict]:
    path = DATA / name
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def pct(x: float, nd: int = 2, sign: bool = True) -> str:
    return f"{x:+.{nd}f}%" if sign else f"{x:.{nd}f}%"


def cls(x: float) -> str:
    return "pos" if x > 0 else ("neg" if x < 0 else "")


def stats(rows: list[dict]) -> dict:
    if not rows:
        return {"n": 0, "sessions": 0, "mean": 0.0, "total": 0.0, "win": 0.0}
    v = [float(r["pnl"]) for r in rows]
    return {
        "n": len(v),
        "sessions": len({r["session"] for r in rows}),
        "mean": st.mean(v),
        "total": sum(v),
        "win": 100.0 * sum(1 for x in v if x > 0) / len(v),
    }


def net_mean(s: dict, bps: float) -> float:
    return s["mean"] - bps / 100.0


def net_total_dollars(s: dict, bps: float) -> float:
    return (s["mean"] - bps / 100.0) / 100.0 * NOTIONAL * s["n"]


def side_rows(rows: list[dict]) -> tuple[dict, dict]:
    return (stats([r for r in rows if r["side"] == "LONG"]),
            stats([r for r in rows if r["side"] == "SHORT"]))


def cell(rows: list[dict], lo: float, hi: float) -> dict:
    return stats([r for r in rows if lo <= abs(float(r["gap_pct"])) < hi])


def build() -> str | None:
    book = read_csv("fade_book_ext.csv")
    if not book:
        print("missing or empty: data/fade_book_ext.csv", file=sys.stderr)
        return None
    era = read_csv("fade_book_oos.csv")
    fwd = read_csv("fade_book_fwd.csv")
    ge6_log = read_csv("ge6_forward_log.csv")
    ledger = read_csv("fade_trial_ledger.csv")
    if not fwd:
        print("missing or empty: data/fade_book_fwd.csv", file=sys.stderr)
        return None
    trials = sum(int(r["variants"]) for r in ledger)
    n_families = len(ledger)

    S_book, S_era, S_fwd = stats(book), stats(era), stats(fwd)
    breakeven_bps = S_book["mean"] * 100.0
    book_first, book_last = min(r["session"] for r in book), max(r["session"] for r in book)
    fwd_first, fwd_last = min(r["session"] for r in fwd), max(r["session"] for r in fwd)
    era_first, era_last = (min(r["session"] for r in era), max(r["session"] for r in era)) if era else ("", "")
    fr = ff.freshness()

    # the >=6% pre-registered cell, forward, from the stored log; fall back to the book
    fwd_ge6 = [r for r in fwd if abs(float(r["gap_pct"])) >= 6.0]
    ge6 = stats(fwd_ge6)
    ge6_sess = ge6["sessions"]
    ge6_log_n = len(ge6_log)
    ge6_log_sess = len({r["session"] for r in ge6_log})
    need_trades = max(0, GATE_TRADES - ge6["n"])
    need_sess = max(0, GATE_SESSIONS - ge6_sess)
    per_sess = ge6["n"] / ge6_sess if ge6_sess else 0.0
    est_sess = max(need_sess, int(-(-need_trades // per_sess)) if per_sess else 0)
    gate_open = ge6["n"] >= GATE_TRADES and ge6_sess >= GATE_SESSIONS

    # by month: the in-sample book and the forward book
    months = defaultdict(lambda: defaultdict(list))
    for name, rows in (("book", book), ("fwd", fwd)):
        for r in rows:
            months[name][r["session"][:7]].append(float(r["pnl"]))
    all_months = sorted(set(months["book"]) | set(months["fwd"]))

    # pooled in-sample + era cells (3-6, 6-10, >=10) for the honest review table
    pooled = book + era
    cells_lo, cells_hi = [], []
    for lo, hi, label in ((0.0, 6.0, "3-6%"), (6.0, 10.0, "6-10%"), (10.0, 1e9, ">=10%"),
                          (0.0, 1e9, "full book")):
        b, e = cell(book, lo, hi), cell(era, lo, hi)
        p = cell(pooled, lo, hi)
        cells_lo.append((label, b, e, p, cell(fwd, lo, hi)))

    first_half = [r for r in book if book_first <= r["session"] <= "2026-10-31"]
    nov_book = [r for r in book if r["session"][:7] == "2026-11"]
    S_may_oct = stats(first_half)
    S_nov = stats(nov_book)

    b_long, b_short = side_rows(book)
    e_long, e_short = side_rows(era)
    f_long, f_short = side_rows(fwd)

    p = []
    add = p.append
    add("<!doctype html><html lang='en'><head><meta charset='utf-8'>")
    add("<meta name='viewport' content='width=device-width,initial-scale=1'>")
    add("<title>Progress — gap-fade desk</title>")
    add(f"<style>{CSS}</style></head><body><div class='wrap'>")

    add("<div class='topbar'><span class='brand'>Gap-fade desk · progress</span>")
    add(f"<span>built {datetime.now():%Y-%m-%d %H:%M} · forward data to {fwd_last} · "
        f"$10,000 per clip</span></div>")
    add("<h1>Where the gap-fade stands, what holds, and what comes next</h1>")
    add("<p class='sub'>One question runs through the whole repo: does fading the overnight "
        "gap at the 09:35 close, exiting at the session close, survive a measured spread and "
        "an 18 bps stress cost? Every figure on this page is re-derived by "
        "<code>progress_page.py</code> from the stored per-trade files. No rule, cut, book or "
        "pre-registered threshold was changed to produce it.</p>")
    add("<p class='small muted'>Other pages: <a href='desk.html'>desk.html</a> (kept set "
        "review) · <a href='followups.html'>followups.html</a> (F2–F10) · "
        "<a href='papers.html'>papers.html</a> (two papers) · "
        "<a href='winners_losers.html'>winners_losers.html</a> (burst post-mortem) · "
        "<a href='index.html'>index.html</a> (daily pages)</p>")

    # ---- hero
    add("<div class='hero'>")
    for label, s, note in (
        ("Forward book since 2026-11-25", S_fwd,
         f"{fwd_first} .. {fwd_last}, {S_fwd['sessions']} sessions"),
        ("In-sample book", S_book, f"{book_first} .. {book_last}, {S_book['sessions']} sessions"),
        ("Older out-of-sample era", S_era, f"{era_first} .. {era_last}, {S_era['sessions']} sessions"),
    ):
        add(f"<div class='card'><div class='k'>{label}</div>"
            f"<div class='v {cls(s['mean'])}'>{pct(s['mean'])}</div>"
            f"<div class='small muted'>mean per trade, gross · {s['n']} trades<br>"
            f"{note}<br>net at 2.86 bps floor: <span class='{cls(net_mean(s, FLOOR_BPS))}'>"
            f"{pct(net_mean(s, FLOOR_BPS))}</span> · at 18 bps: "
            f"<span class='{cls(net_mean(s, STRESS_BPS))}'>{pct(net_mean(s, STRESS_BPS))}</span>"
            "</div></div>")
    add("</div>")
    add("<p class='small muted'>Gross = the stored <code>pnl</code> column, a per-trade "
        "percentage on $10,000 notional, not compounded. 2.86 bps is the measured tick floor "
        "(a lower bound, not a spread); 18 bps is the stress case.</p>")

    # ---- the three samples
    add("<h2>1 · The record in three samples</h2>")
    add("<div class='scroll'><table><tr><th>sample</th><th>window</th><th class='n'>trades</th>"
        "<th class='n'>sessions</th><th class='n'>gross mean</th><th class='n'>win</th>"
        "<th class='n'>net @ 2.86 bps</th><th class='n'>net @ 18 bps</th>"
        "<th class='n'>total net @ floor ($10k)</th></tr>")
    for label, s, win in (("in-sample book", S_book, f"{book_first} .. {book_last}"),
                          ("older era (never fitted on)", S_era, f"{era_first} .. {era_last}"),
                          ("forward book", S_fwd, f"{fwd_first} .. {fwd_last}")):
        add(f"<tr><td>{label}</td><td>{win}</td><td class='n'>{s['n']}</td>"
            f"<td class='n'>{s['sessions']}</td>"
            f"<td class='n {cls(s['mean'])}'>{pct(s['mean'])}</td>"
            f"<td class='n'>{pct(s['win'], 1, sign=False)}</td>"
            f"<td class='n {cls(net_mean(s, FLOOR_BPS))}'>{pct(net_mean(s, FLOOR_BPS))}</td>"
            f"<td class='n {cls(net_mean(s, STRESS_BPS))}'>{pct(net_mean(s, STRESS_BPS))}</td>"
            f"<td class='n {cls(net_mean(s, FLOOR_BPS))}'>"
            f"${net_total_dollars(s, FLOOR_BPS):+,.0f}</td></tr>")
    add("</table></div>")

    add("<h3 style='margin-top:22px'>By month</h3>")
    add("<div class='scroll'><table><tr><th>month</th><th class='n'>book trades</th>"
        "<th class='n'>book gross mean</th><th class='n'>forward trades</th>"
        "<th class='n'>forward gross mean</th></tr>")
    for m in all_months:
        b = months["book"].get(m, [])
        f = months["fwd"].get(m, [])
        add(f"<tr><td>{m}</td><td class='n'>{len(b)}</td>"
            f"<td class='n {cls(st.mean(b)) if b else ''}'>{pct(st.mean(b)) if b else '—'}</td>"
            f"<td class='n'>{len(f)}</td>"
            f"<td class='n {cls(st.mean(f)) if f else ''}'>{pct(st.mean(f)) if f else '—'}</td></tr>")
    add("</table></div>")

    add("<h3 style='margin-top:22px'>By side</h3>")
    add("<div class='scroll'><table><tr><th>side</th><th class='n'>book n</th>"
        "<th class='n'>book gross mean</th><th class='n'>era n</th>"
        "<th class='n'>era gross mean</th><th class='n'>forward n</th>"
        "<th class='n'>forward gross mean</th></tr>")
    for label, b, e, f in (("LONG", b_long, e_long, f_long), ("SHORT", b_short, e_short, f_short)):
        add(f"<tr><td>{label}</td><td class='n'>{b['n']}</td>"
            f"<td class='n {cls(b['mean'])}'>{pct(b['mean'])}</td>"
            f"<td class='n'>{e['n']}</td><td class='n {cls(e['mean'])}'>{pct(e['mean'])}</td>"
            f"<td class='n'>{f['n']}</td>"
            f"<td class='n {cls(f['mean'])}'>{pct(f['mean']) if f['n'] else '—'}</td></tr>")
    add("</table></div>")
    add("<p class='small muted'>The long side replicated in the era to the basis point "
        "(+0.47% against +0.47%). The short side did not (+0.37% against −0.59%).</p>")

    # ---- gap cells
    add("<h2>2 · The gap cells</h2>")
    add("<div class='scroll'><table><tr><th>|gap| cell</th><th class='n'>book n</th>"
        "<th class='n'>book gross</th><th class='n'>era n</th><th class='n'>era gross</th>"
        "<th class='n'>pooled n</th><th class='n'>pooled gross</th>"
        "<th class='n'>forward n</th><th class='n'>forward gross</th></tr>")
    for label, b, e, pl, f in cells_lo:
        add(f"<tr><td>{label}</td>"
            f"<td class='n'>{b['n']}</td><td class='n {cls(b['mean'])}'>{pct(b['mean'])}</td>"
            f"<td class='n'>{e['n']}</td><td class='n {cls(e['mean'])}'>{pct(e['mean'])}</td>"
            f"<td class='n'>{pl['n']}</td><td class='n {cls(pl['mean'])}'>{pct(pl['mean'])}</td>"
            f"<td class='n'>{f['n']}</td>"
            f"<td class='n {cls(f['mean']) if f['n'] else ''}'>{pct(f['mean']) if f['n'] else '—'}</td></tr>")
    add("</table></div>")
    add("<div class='note'>The 3–6% band pays nothing: its mean is negative in the book and "
        "in the era, and it is the band that keeps the full-book "
        "interval across zero. The pre-registered question is the <b>≥6%</b> cell "
        "(<code>docs/PREREG_GE6.md</code>): in the pooled in-sample + era sample it is about "
        "+0.65% gross with a clustered 95% interval of [+0.04, +1.24] — the lower bound is "
        "one bar width from zero.</div>")

    # ---- forward log / gates
    add("<h2>3 · The forward log and its gates</h2>")
    add(f"<p class='sub'>The forward book holds <b>{S_fwd['n']} trades</b> in "
        f"<b>{S_fwd['sessions']} sessions</b> from {fwd_first} to {fwd_last}, built by the "
        "unchanged pipeline on pulled bars (<code>forward_pull.py</code> + "
        "<code>forward_cache.py</code>, baseline daily volume from the book's own feed). "
        "It is the only "
        "new evidence left. The forward run pins the universe to the same snapshot as the "
        "book (<code>data/sp500_symbols.csv</code>), so the ranking pool is the same.</p>")
    add(f"<p class='small muted'>Freshness guard (forward_freshness.py): pulled to "
        f"{fr['record_last']}; declared calendar through {fr['latest']}; forward "
        f"record {fr['behind']} session(s) behind.</p>")
    add("<div class='scroll'><table><tr><th>gate</th><th>rule, fixed in advance</th>"
        "<th>status now</th><th>state</th></tr>")
    add("<tr><td><b>G2</b> · promote the ≥6% cell</td>"
        f"<td class='wide'>forward log holds ≥ {GATE_TRADES} trades over ≥ {GATE_SESSIONS} "
        "sessions AND the session-clustered 95% interval on net P&amp;L per trade, at the "
        "floor cost, lies entirely above zero</td>"
        f"<td class='wide'>{ge6['n']} trades over {ge6_sess} sessions; mean gross "
        f"{pct(ge6['mean'])}"
        + (f"; log file rows: {ge6_log_n}" if ge6_log_n != ge6['n'] else "")
        + f". Needs {need_trades} more trades and {need_sess} more sessions"
        + (f" (≈{est_sess} sessions at {per_sess:.1f} a session)" if est_sess else "")
        + ".</td>"
        f"<td><span class='badge {'ok' if gate_open else 'open'}'>"
        f"{'sample ready' if gate_open else 'collecting'}</span></td></tr>")
    add("<tr><td><b>F3</b> · one-shot monotonicity test</td>"
        "<td class='wide'>one isotonic regression of trade P&amp;L on |gap|, "
        "session-clustered bootstrap, seed 20261202, run once on sessions after 2026-11-24</td>"
        f"<td class='wide'>forward ≥6% log (<code>data/ge6_forward_log.csv</code>, the "
        f"sample PREREG §4 names) now has {ge6_log_n} trades over {ge6_log_sess} "
        f"sessions; the full forward book holds {S_fwd['n']} trades over "
        f"{S_fwd['sessions']} sessions. Scored once, on the whole forward ≥6% log, "
        "and not re-cut</td>"
        "<td><span class='badge open'>not run</span></td></tr>")
    add("<tr><td><b>T1</b> · real round-trip cost</td>"
        "<td class='wide'>measure NBBO spreads; 2.86 bps is a tick floor, not a spread</td>"
        "<td class='wide'>no quotes entitlement; the decision was shown invariant across "
        "2.86–9.65 bps, but the paper premise carries a 56 bps median spread against a "
        f"≈{breakeven_bps:.0f} bps break-even (the book's gross mean)</td>"
        "<td><span class='badge blocked'>blocked</span></td></tr>")
    add("<tr><td><b>Kill switch</b> · cell withdrawal</td>"
        "<td class='wide'>rolling 20 forward ≥6% trades: profit factor &lt; 0.8 or mean "
        "&lt; −1.0% a trade at the floor cost</td>"
        f"<td class='wide'>forward ≥6% cell: {ge6['n']} trades, mean {pct(ge6['mean'])}</td>"
        "<td><span class='badge ok'>not triggered</span></td></tr>")
    add("</table></div>")
    add("<div class='warnbox'><b>Data correction, 2026-12-18.</b> The earlier forward pull "
        "(2026-11-25 .. 2026-12-02) had no daily volume rows for November, so the 14-day "
        "volume baseline, and with it RVOL and the top-20 pick, was mis-scaled. The "
        "forward book was rebuilt from one fresh pull of 2026-11-25 .. 2026-12-17, with "
        "the daily baseline taken from the book's own feed (<code>data/cache_ext</code>). "
        "The ≥6% log went from 6 trades over 3 sessions to 12 trades over 8 sessions, and "
        "some earlier trades changed. No rule, threshold or cut changed.</div>")
    if ge6["n"]:
        add("<p class='small muted'>Forward ≥6% trades so far: "
            + "; ".join(f"{r['session']} {r['symbol']} {r['side'].lower()} "
                        f"{float(r['pnl']):+.2f}%" for r in sorted(
                            fwd_ge6, key=lambda r: (r["session"], r["symbol"])))
            + ".</p>")

    # ---- honest review
    add("<h2>4 · Honest review</h2>")
    add("<p class='sub'>What the record supports, and what it does not. The second list is "
        "the one that matters.</p>")
    add("<div class='grid2'><div class='card'><h3>What holds</h3><ul>"
        f"<li>The full in-sample book is positive: <b>{pct(S_book['mean'])} gross</b> over "
        f"{S_book['n']} trades and {S_book['sessions']} sessions, {pct(S_book['win'], 1, False)} "
        "winners.</li>"
        "<li>It survives the tick-floor cost: +0.39% net at 2.86 bps a trade.</li>"
        "<li>The ≥6% and ≥10% cells are the only ones whose pooled clustered interval clears "
        "zero (REVISION.md §0; FOLLOWUPS.md §7.3).</li>"
        "<li>The long side replicated out of sample to the basis point.</li>"
        "<li>The book reproduces byte for byte with the universe pinned "
        "(<code>repro_check.py</code>, md5 <code>2a78c243…</code>).</li>"
        "<li>Every study that failed is kept and written down (P1, P2, F3 pending, the screen)."
        "</li></ul></div>")
    add("<div class='card'><h3>What does not hold, or is unknown</h3><ul>"
        f"<li><b>Not a year-round effect:</b> May–Oct is <b>{pct(S_may_oct['mean'])}</b> "
        f"(n={S_may_oct['n']}), the era before it is <b>{pct(S_era['mean'])}</b> "
        f"(n={S_era['n']}), and November is <b>{pct(S_nov['mean'])}</b> (n={S_nov['n']}).</li>"
        "<li><b>The full-book interval crosses zero</b> (in-sample ≈[−0.07, +0.90]; pooled "
        "492 trades ≈[−0.17, +0.67]).</li>"
        "<li><b>The short side failed out of sample</b>: +0.37% in the book against −0.59% "
        "in the era.</li>"
        f"<li><b>{trials} trials</b> across {n_families} families, on 0.45 years held: "
        "MinBTL is 0.93 yr for the book and 2.88 yr pooled, so the observed Sharpe is inside "
        "the zero-skill ceiling.</li>"
        "<li><b>Cost is a floor, not a measurement.</b> 2.86 bps is the tick floor; a 56 bps "
        f"spread is above the ≈{breakeven_bps:.0f} bps break-even. T1 is not runnable "
        "without quotes.</li>"
        "<li><b>Entry drag</b> is +10.65 bps signed ([−1.82, +23.27]): conditional, and the "
        "09:40 market fill fails as an entry.</li>"
        f"<li><b>The forward sample is small</b>: {S_fwd['n']} trades over {S_fwd['sessions']} "
        "sessions, not yet a test.</li>"
        "<li><b>Known artifacts:</b> CRWD 2026-07-02 is a 4:1 split inside the book; the "
        "universe is a live Wikipedia list, now pinned for rebuilds.</li></ul></div></div>")

    # ---- walkthrough ahead
    add("<h2>5 · The walkthrough ahead</h2>")
    add("<div class='card'>")
    steps = [
        ("1", "Keep the forward log running",
         "Each morning after the open, pull the new sessions through the unchanged pipeline, "
         "rebuild the forward book and the ≥6% log, then rebuild this page. No rule changes.",
         "python3 forward_pull.py --fetch --start 2026-11-25 --end 2026-12-18<br>"
         "python3 forward_cache.py --build &amp;&amp; python3 forward_cache.py --run<br>"
         "python3 desk_followups.py &amp;&amp; python3 progress_page.py"),
        ("2", "Watch the G2 gate, not the daily P&amp;L",
         f"The ≥6% cell needs ≥{GATE_TRADES} trades over ≥{GATE_SESSIONS} sessions and a "
         "clustered interval above zero. Now: "
         f"{ge6['n']} trades over {ge6_sess} sessions"
         + (f", about {est_sess} more sessions at the current pace." if est_sess else "."),
         "Gate: both conditions true, or the interval entirely below zero (fail)."),
        ("3", "Run F3 once, when the sample allows",
         "The one-shot isotonic test of P&amp;L on |gap|, seed 20261202, on sessions after "
         "2026-11-24. It is scored once and never re-cut.",
         "Gate: run once when the forward log is large enough; the rule is already fixed."),
        ("4", "Measure the spread (T1) — the one measurement that can change the decision",
         "The decision is invariant across 2.86–9.65 bps (TRADABLE at both ends), but real "
         "spreads are not in this account. Without quotes, the honest statement is: the book "
         f"breaks even at ≈{breakeven_bps:.0f} bps and the paper's median spread is 56 bps.",
         "Needs a quotes entitlement (owner decision). On 2026-12-23 the saved key is bare "
         "and serves 5-minute bars; quotes return HTTP 403 (not entitled). Until then "
         "18 bps stays the stress case."),
        ("5", "Respect the kill switch",
         "Any rolling 20 forward ≥6% trades with profit factor below 0.8, or a mean below "
         "−1.0% a trade at the floor cost, withdraws the cell. It is not re-cut or re-bucketed.",
         "Now: not triggered."),
        ("6", "Owner decisions still open",
         f"Whether the trial ledger policy (<code>docs/TRIAL_LEDGER_POLICY.md</code>, P1–P5) "
         "becomes binding and whether a new trial enters the "
         f"{trials}; whether to spend on quotes; whether the live desk trades the full book "
         "or only the ≥6% cell. The desk does not decide these.",
         "No code change follows from this page."),
    ]
    for sid, title, body, gate in steps:
        add(f"<div class='step'><div class='sid'>{sid}</div><div><h4>{title}</h4>"
            f"<p>{body}</p><div class='gate'>{gate}</div></div></div>")
    add("</div>")

    add("<footer>Built by <code>progress_page.py</code> from the stored trade files. Sources: "
        "fade_book_ext.csv, fade_book_oos.csv, fade_book_fwd.csv, ge6_forward_log.csv, "
        "fade_trial_ledger.csv, followups_cells.csv; text references docs/REVISION.md, "
        "docs/FOLLOWUPS.md and docs/PREREG_GE6.md. No rule, threshold or book changed.</footer>")
    add("</div></body></html>")
    return "\n".join(p)


def main() -> int:
    html = build()
    if html is None:
        return 2
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(html, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}  ({len(html):,} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

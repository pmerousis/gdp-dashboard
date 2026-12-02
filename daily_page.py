#!/usr/bin/env python3
"""One web page per session for the strategies the November review kept.

`data/november_review.txt` keeps two of the four books and drops the other two
(GAP-BAND FADE and MOMENTUM BURST are KEEP, WATCH; OPENING-RANGE BIAS and
TOP-20 DOJI are DROP). This script renders, for each session, what those two
books picked, why each stock qualified, and the progress they have made to that
session. It computes nothing new: every trade comes from the per-trade files the
engines already write.

    data/daily_panel.csv        fade + burst rows, 18 bps net convention
    data/fade_book_ext.csv      the gap and RVOL behind each fade pick
    data/fade_book_fwd.csv      the forward log from 2026-11-25 (T4)
    data/burst_book_trades.csv  signal date, hold, stop and exit reason

Progress is the sum of the per-trade percentages on a $10,000 notional per
trade, not compounded, so it is comparable across sessions. Net is shown at
both cost conventions the desk quotes: the measured tick floor (2.86 bps round
trip) and the old assumed 18 bps.

Writes:
    reports/<session>.html   the day's page, one per session
    reports/index.html       every page, newest first, with today pinned

Usage:
    python3 daily_page.py --all             every session, plus today
    python3 daily_page.py --session today   the page to regenerate after 09:40 ET
    python3 daily_page.py --session 2026-11-24
    python3 daily_page.py --install-cron     print/install the weekday 09:42 job
"""
from __future__ import annotations

import argparse
import csv
import html
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT = ROOT / "reports"

KEPT = ("fade", "burst")
LABEL = {"fade": "GAP-BAND FADE", "burst": "MOMENTUM BURST"}
VERDICT = {"fade": "KEEP, WATCH", "burst": "KEEP, WATCH"}
COST_FLOOR = 0.0286          # measured tick floor, docs/REVISION.md §0
COST_STRESS = 0.18            # the old assumed round trip, the stress case
NOTIONAL = 10_000.0


def rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def num(x, default=None):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return default
    return v


def money(x: float) -> str:
    return f"{x:+,.0f}"


def pct(x: float) -> str:
    return f"{x:+.2f}%"


def band(gap_abs: float) -> str:
    if gap_abs < 3:
        return "<3%"
    if gap_abs < 6:
        return "3–6%"
    if gap_abs < 10:
        return "6–10%"
    if gap_abs < 15:
        return "10–15%"
    return "≥15%"


def load() -> tuple[list[dict], dict, dict]:
    trades: list[dict] = []
    for r in rows(DATA / "daily_panel.csv"):
        g = num(r.get("gross"))
        n = num(r.get("net"))
        if g is None or n is None or r.get("strategy") not in KEPT:
            continue
        trades.append({"session": r["session"], "strategy": r["strategy"],
                       "symbol": r["symbol"], "side": r.get("side") or "—",
                       "entry": r.get("entry_px", ""), "exit": r.get("exit_px", ""),
                       "gross": g, "net": n})

    fade_note: dict[tuple[str, str], tuple[float, float]] = {}
    for path in ("fade_book_ext.csv", "fade_book_fwd.csv"):
        for r in rows(DATA / path):
            gap, rvol = num(r.get("gap_pct")), num(r.get("rvol"))
            if gap is None:
                continue
            fade_note.setdefault((r["session"], r["symbol"]), (gap, rvol or 0.0))

    burst_note: dict[tuple[str, str], dict] = {}
    for r in rows(DATA / "burst_book_trades.csv"):
        burst_note[(r.get("entry_date", ""), r.get("symbol", ""))] = r

    # the forward log is part of the kept record, not a separate study: fade
    # rows past the book's 2026-11-24 cut come from data/fade_book_fwd.csv.
    seen = {(t["session"], t["symbol"]) for t in trades}
    for r in rows(DATA / "fade_book_fwd.csv"):
        pnl = num(r.get("pnl"))
        if pnl is None or (r["session"], r["symbol"]) in seen:
            continue
        trades.append({"session": r["session"], "strategy": "fade",
                       "symbol": r["symbol"], "side": r.get("side") or "—",
                       "entry": r.get("price", ""), "exit": "",
                       "gross": pnl, "net": pnl - COST_STRESS})

    trades.sort(key=lambda t: (t["session"], t["strategy"], t["symbol"]))
    return trades, fade_note, burst_note


def annotate(t: dict, fade_note: dict, burst_note: dict) -> str:
    if t["strategy"] == "fade":
        gap, rvol = fade_note.get((t["session"], t["symbol"]), (None, 0.0))
        if gap is None:
            return f"gap-opposed 09:35 entry, RVOL rank in the top 20; exit at the close"
        direction = "up" if gap > 0 else "down"
        return (f"gap {gap:+.1f}% {direction}, faded {t['side'].lower()}; "
                f"opening-bar RVOL {rvol:.2f}; {band(abs(gap))} band; "
                f"09:35 close → 15:59 close")
    b = burst_note.get((t["session"], t["symbol"]))
    if not b:
        return "young TI65 +4% breakout, filled at the next open, 5% stop"
    why = (b.get("why") or "time").strip()
    hold = b.get("hold") or "?"
    return (f"signal {b.get('signal_date', t['session'])}, +4% breakout over the "
            f"prior six sessions; entry {b.get('entry_date', '')} at the next open; "
            f"{hold}-session hold, 5% stop; exit {b.get('exit_date', '')} ({why})")


def stats(trades: list[dict], upto: str) -> dict:
    out = {}
    for s in KEPT:
        sub = [t for t in trades if t["strategy"] == s and t["session"] <= upto]
        gross = sum(t["gross"] for t in sub)
        net_floor = sum(t["gross"] - COST_FLOOR for t in sub)
        net_stress = sum(t["gross"] - COST_STRESS for t in sub)
        wins = [t["gross"] - COST_FLOOR for t in sub if t["gross"] - COST_FLOOR > 0]
        losses = [t["gross"] - COST_FLOOR for t in sub if t["gross"] - COST_FLOOR < 0]
        peak, mdd, run = 0.0, 0.0, 0.0
        for t in sub:
            run += t["gross"] - COST_FLOOR
            peak = max(peak, run)
            mdd = min(mdd, run - peak)
        out[s] = {
            "trades": len(sub),
            "sessions": len({t["session"] for t in sub}),
            "gross": gross,
            "net_floor": net_floor,
            "net_stress": net_stress,
            "usd_floor": net_floor / 100 * NOTIONAL,
            "usd_stress": net_stress / 100 * NOTIONAL,
            "win": (100 * len(wins) / len(sub)) if sub else 0.0,
            "pf": (sum(wins) / abs(sum(losses))) if losses else None,
            "mdd": mdd,
        }
    return out


def curve(sessions: list[str], values: list[float], label: str) -> str:
    if len(values) < 2:
        return ""
    w, h, pad = 780, 190, 34
    lo, hi = min(min(values), 0.0), max(max(values), 0.0)
    if hi == lo:
        hi, lo = lo + 1.0, lo - 1.0
    span = hi - lo
    lo -= span * 0.06
    hi += span * 0.06
    def x(i: int) -> float:
        return pad + i * (w - 2 * pad) / (len(values) - 1)
    def y(v: float) -> float:
        return h - pad - (v - lo) * (h - 2 * pad) / (hi - lo)
    pts = [(x(i), y(v)) for i, v in enumerate(values)]
    line = " ".join(f"{a:.1f},{b:.1f}" for a, b in pts)
    uid = "g" + str(abs(hash(label)) % 10 ** 8)
    area = (f"M {pts[0][0]:.1f},{y(0):.1f} L "
            + " L ".join(f"{a:.1f},{b:.1f}" for a, b in pts)
            + f" L {pts[-1][0]:.1f},{y(0):.1f} Z")
    grid = "".join(
        f'<line x1="{pad}" y1="{y(lo + f * (hi - lo)):.1f}" x2="{w-pad}" '
        f'y2="{y(lo + f * (hi - lo)):.1f}" stroke="#1a212c" stroke-width="1"/>'
        for f in (0.0, 0.5, 1.0))
    zero = (f'<line x1="{pad}" y1="{y(0):.1f}" x2="{w-pad}" y2="{y(0):.1f}" '
            'stroke="#3a4452" stroke-dasharray="3 5"/>')
    last = pts[-1]
    return (f'<svg viewBox="0 0 {w} {h}" role="img" '
            f'aria-label="{html.escape(label)} cumulative net">'
            f'<defs><linearGradient id="{uid}" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="#4f8cff" stop-opacity="0.42"/>'
            f'<stop offset="1" stop-color="#4f8cff" stop-opacity="0"/>'
            f'</linearGradient></defs>{grid}{zero}'
            f'<path d="{area}" fill="url(#{uid})"/>'
            f'<polyline fill="none" stroke="#63a4ff" stroke-width="2.2" '
            f'stroke-linejoin="round" points="{line}"/>'
            f'<circle cx="{last[0]:.1f}" cy="{last[1]:.1f}" r="4" fill="#080a0e" '
            f'stroke="#63a4ff" stroke-width="2"/>'
            f'<text x="{pad}" y="{h-10}" font-size="11" fill="#7c8798">'
            f'{html.escape(sessions[0])}</text>'
            f'<text x="{w-pad}" y="{h-10}" font-size="11" fill="#7c8798" '
            f'text-anchor="end">{html.escape(sessions[-1])}</text>'
            f'<text x="{pad+4}" y="{y(hi)-6:.1f}" font-size="11" fill="#7c8798">'
            f'{hi:+.2f}%</text></svg>')


STYLE = """
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:#080a0e;color:#e8ecf3;
  font:13.5px/1.55 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;
  background-image:radial-gradient(900px 520px at 12% -10%,rgba(79,140,255,.17),transparent 62%),
    radial-gradient(760px 420px at 100% 0%,rgba(34,211,238,.10),transparent 58%);
  background-attachment:fixed}
.wrap{max-width:1180px;margin:0 auto;padding:30px 24px 72px}
.topbar{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:6px 16px;
  font-size:10.5px;letter-spacing:.16em;text-transform:uppercase;color:#6f7b8f;margin:0 0 20px}
.brand{color:#8fb6ff;font-weight:700}
h1{font-size:31px;line-height:1.12;letter-spacing:-.02em;font-weight:750;margin:0 0 10px;
  background:linear-gradient(100deg,#ffffff,#a8c8ff 55%,#5be3ff);
  -webkit-background-clip:text;background-clip:text;color:transparent}
h2{font-size:11px;letter-spacing:.16em;text-transform:uppercase;color:#8b97aa;
  margin:36px 0 10px;padding:0;border:0}
.sub{color:#98a3b6;margin:0 0 22px;max-width:80ch}
a{color:#7fb0ff;text-decoration:none} a:hover{text-decoration:underline}
table{border-collapse:separate;border-spacing:0;width:100%;min-width:680px;background:#0f131a;
  border:1px solid #1c2431;border-radius:14px;overflow:hidden;margin:12px 0 6px}
th{background:#111722;color:#8592a6;font-size:10.5px;letter-spacing:.12em;
  text-transform:uppercase;padding:10px 12px;text-align:left;
  border-bottom:1px solid #1c2431;font-weight:600}
td{padding:10px 12px;border-bottom:1px solid #161d27;vertical-align:top;white-space:nowrap}
.scroll{overflow-x:auto;margin:12px 0 6px;border-radius:14px}
tr:last-child td{border-bottom:0}
tr:hover td{background:#131a24}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap;
  font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12.5px}
.pos{color:#37e08b} .neg{color:#ff6b7d}
.card{position:relative;background:linear-gradient(180deg,#10151d,#0c1016);
  border:1px solid #1c2431;border-radius:16px;padding:16px 18px 12px;margin:14px 0;
  box-shadow:0 16px 36px rgba(0,0,0,.42)}
.card:before{content:"";position:absolute;left:0;right:0;top:0;height:2px;border-radius:16px 16px 0 0;
  background:linear-gradient(90deg,#4f8cff,#22d3ee 45%,rgba(34,211,238,0) 88%)}
.card h3{margin:0 0 6px;font-size:15px;letter-spacing:.01em}
.tot{color:#9aa6b8;font-size:12.5px;margin:2px 0 4px}
.badge{display:inline-block;padding:2px 9px;border-radius:999px;font-size:10.5px;
  font-weight:700;letter-spacing:.06em;vertical-align:1px}
.badge.keep{background:linear-gradient(135deg,rgba(55,224,139,.24),rgba(55,224,139,.09));
  color:#5cf0a4;border:1px solid rgba(55,224,139,.34)}
.note{background:#0f141c;border:1px solid #1c2431;border-left:3px solid #4f8cff;
  border-radius:10px;padding:12px 15px;margin:16px 0;color:#aab4c4}
.note b{color:#e8ecf3}
.anno{white-space:normal;color:#a9b4c6;font-size:12px;min-width:260px}
.today{background:#111a26}
.hero{display:grid;grid-template-columns:repeat(auto-fit,minmax(215px,1fr));gap:14px;margin:4px 0 6px}
.hero-cell{background:linear-gradient(180deg,#10151d,#0c1016);border:1px solid #1c2431;
  border-radius:16px;padding:16px 18px;box-shadow:0 14px 30px rgba(0,0,0,.38)}
.hero-cell .k{font-size:10.5px;letter-spacing:.14em;text-transform:uppercase;color:#7b879a}
.hero-cell .v{font-size:31px;font-weight:700;letter-spacing:-.025em;margin:6px 0 2px;
  font-variant-numeric:tabular-nums}
.hero-cell .s{font-size:12px;color:#8b96a8}
svg{display:block;width:100%;height:auto;margin-top:8px}
footer{margin-top:38px;padding-top:16px;border-top:1px solid #1a212c;color:#6f7b8f;font-size:12px}
@media (max-width:760px){.hero{grid-template-columns:1fr}h1{font-size:25px}}
"""



def page_html(session: str, snap: dict, picks: list[dict], prev: str | None,
              nxt: str | None, latest: str, generated: str) -> str:
    no_data = session > latest
    parts = [f'<!doctype html><html><head><meta charset="utf-8">'
             f'<title>{session} — kept strategies</title><style>{STYLE}</style></head><body>'
             f'<div class="wrap">'
             f'<div class="topbar"><span class="brand">Kept strategies · daily</span>'
             f'<span>built {generated} · data to {latest}</span></div>']
    parts.append(f'<h1>{session} — the strategies we kept</h1>')
    parts.append(f'<p class="sub">Every pick of GAP-BAND FADE and MOMENTUM BURST for this '
                 f'session, with why each stock qualified, and their progress to here. '
                 f'Built {generated}; last settled session with data: {latest}.</p>')

    if no_data:
        parts.append(f'<div class="note"><b>No {session} bars on disk yet.</b> Nothing is '
                     f'annotated for today: the post-open pull has not written this '
                     f'session. The page will fill when the 09:42 job runs, and until then '
                     f'it shows progress through {latest} without inventing a pick.</div>')
    elif not picks:
        parts.append(f'<div class="note"><b>No kept-strategy pick for {session}.</b> '
                     f'Either no name passed the screen or the session is a holiday; no '
                     f'row is shown rather than a zero-trade day being read as one.</div>')

    for s in KEPT:
        st = snap[s]
        parts.append('<div class="card">')
        parts.append(f'<h3>{LABEL[s]} <span class="badge keep">{VERDICT[s]}</span></h3>')
        pf = f"{st['pf']:.2f}" if st["pf"] is not None else "—"
        parts.append(
            f'<div class="tot">{st["trades"]} trades on {st["sessions"]} sessions to date · '
            f'gross <span class="pos">{pct(st["gross"])}</span> · '
            f'net at the 2.86 bps floor <span class="{"pos" if st["net_floor"] >= 0 else "neg"}">'
            f'{pct(st["net_floor"])}</span> · '
            f'net at the 18 bps stress cost <span class="{"pos" if st["net_stress"] >= 0 else "neg"}">'
            f'{pct(st["net_stress"])}</span> · '
            f'${money(st["usd_floor"])} on $10k per trade at the floor · '
            f'win {st["win"]:.1f}% · PF {pf} · summed-curve drawdown {pct(st["mdd"])}</div>')
        parts.append(curve(snap["dates"], snap["series"][s], LABEL[s]))
        parts.append("</div>")

    if picks:
        parts.append('<h2>Picks, annotated</h2>')
        parts.append('<div class="scroll"><table><tr><th>strategy</th><th>symbol</th>'
                     '<th class="n">side</th>'
                     '<th class="n">entry</th><th class="n">exit</th><th class="n">gross</th>'
                     '<th class="n">net @2.86</th><th>why this stock</th></tr>')
        for t in picks:
            net = t["gross"] - COST_FLOOR
            cls = "pos" if net >= 0 else "neg"
            yes = f'<span class="{cls}">{pct(net)}</span>'
            gross = f'<span class="{"pos" if t["gross"] >= 0 else "neg"}">{pct(t["gross"])}</span>'
            parts.append(
                f'<tr><td>{LABEL[t["strategy"]]}</td><td><b>{html.escape(t["symbol"])}</b></td>'
                f'<td class="n">{html.escape(t["side"])}</td>'
                f'<td class="n">{html.escape(t["entry"] or "—")}</td>'
                f'<td class="n">{html.escape(t["exit"] or "—")}</td>'
                f'<td class="n">{gross}</td><td class="n">{yes}</td>'
                f'<td class="anno">{html.escape(t["anno"])}</td></tr>')
        parts.append("</table></div>")

    nav = []
    if prev:
        nav.append(f'<a href="{prev}.html">← {prev}</a>')
    nav.append('<a href="index.html">all sessions</a>')
    if nxt:
        nav.append(f'<a href="{nxt}.html">{nxt} →</a>')
    parts.append(f'<footer>{" · ".join(nav)}<br>'
                 f'Kept set from <code>data/november_review.txt</code> (GAP-BAND FADE and '
                 f'MOMENTUM BURST KEEP, WATCH; OPENING-RANGE BIAS and TOP-20 DOJI DROP). '
                 f'Sources: <code>data/daily_panel.csv</code>, <code>data/fade_book_ext.csv</code>, '
                 f'<code>data/fade_book_fwd.csv</code>, <code>data/burst_book_trades.csv</code>. '
                 f'Net is gross less a fixed round trip — 2.86 bps is the measured tick '
                 f'floor, 18 bps the stress case. Progress is the running sum of '
                 f'per-trade percentages on $10,000 notional: it is not an account '
                 f'equity (no compounding, no position sizing), and the summed-curve '
                 f'drawdown is a property of that sum, not of a funded book.</footer>')
    parts.append("</div></body></html>")
    return "".join(parts)


def index_html(sessions: list[str], book: dict, latest: str, today: str,
               generated: str) -> str:
    parts = [f'<!doctype html><html><head><meta charset="utf-8"><title>Kept strategies '
             f'— daily pages</title><style>{STYLE}</style></head><body><div class="wrap">']
    parts.append(f'<div class="topbar"><span class="brand">Kept strategies · daily</span>'
                 f'<span>built {generated} · data to {latest}</span></div>')
    parts.append('<h1>The strategies we kept — a page per session</h1>')
    parts.append(f'<p class="sub">GAP-BAND FADE and MOMENTUM BURST, as the November '
                 f'review kept them. One page per session, written after the New York '
                 f'open. Built {generated}; data runs to {latest}.</p>')

    if today not in sessions:
        parts.append(f'<div class="note"><b>{today} — today.</b> '
                     f'<a href="{today}.html">Open today’s page</a>. It reports that no '
                     f'{today} bars are on disk yet and shows progress through {latest} '
                     f'until the post-open run fills it.</div>')

    end = book[sessions[-1]]
    f, b = end["fade"], end["burst"]
    both = f["net_floor"] + b["net_floor"]
    n_all = f["trades"] + b["trades"]
    fmean = f["net_floor"] / f["trades"] if f["trades"] else 0.0
    bmean = b["net_floor"] / b["trades"] if b["trades"] else 0.0
    tmean = both / n_all if n_all else 0.0
    fstress = f["net_stress"] / f["trades"] if f["trades"] else 0.0
    bstress = b["net_stress"] / b["trades"] if b["trades"] else 0.0
    def cls(v: float) -> str:
        return "pos" if v >= 0 else "neg"
    parts.append(
        '<div class="hero">'
        f'<div class="hero-cell"><div class="k">GAP-BAND FADE · per trade</div>'
        f'<div class="v {cls(fmean)}">{fmean:+.2f}%</div>'
        f'<div class="s">net at the 2.86 bps floor · {f["trades"]} trades · '
        f'{pct(f["net_floor"])} summed</div></div>'
        f'<div class="hero-cell"><div class="k">MOMENTUM BURST · per trade</div>'
        f'<div class="v {cls(bmean)}">{bmean:+.2f}%</div>'
        f'<div class="s">net at the 2.86 bps floor · {b["trades"]} trades · '
        f'{pct(b["net_floor"])} summed</div></div>'
        f'<div class="hero-cell"><div class="k">Both books · per trade</div>'
        f'<div class="v {cls(tmean)}">{tmean:+.2f}%</div>'
        f'<div class="s">{n_all} trades · {pct(both)} summed to {sessions[-1]}</div></div>'
        '</div>')
    parts.append(
        "<div class='note'><b>What the percentages are.</b> Each trade is a $10,000 clip and "
        "the running totals add its return: they are not an account, compound nothing, and "
        "carry no portfolio caps, borrow or gap-through slippage. Per trade at the 2.86 bps "
        f"floor the fade is {fmean:+.2f}% and burst {bmean:+.2f}%; at the 18 bps stress cost "
        f"they are {fstress:+.2f}% and {bstress:+.2f}%. The fade's pre-registered cost test "
        "returns <b>DEAD</b> — on the full book the session-clustered 95% interval includes "
        "zero before any spread is charged (<code>docs/REVISION_TESTS.md</code> T1) — so the "
        "running total records what the trades did, not an edge the book has shown. The burst "
        "book wins 39% of trades and its long book goes negative near a 30 bps round trip."
        "</div>")
    parts.append('<h2>Progress</h2><div class="scroll"><table>')
    parts.append('<tr><th>session</th><th class="n">fade trades to date</th>'
                 '<th class="n">fade net to date @2.86</th>'
                 '<th class="n">burst trades to date</th>'
                 '<th class="n">burst net to date @2.86</th>'
                 '<th class="n">both, to date</th><th>page</th></tr>')
    for s in reversed(sessions):
        st = book[s]
        both = st["fade"]["net_floor"] + st["burst"]["net_floor"]
        cls = "pos" if both >= 0 else "neg"
        parts.append(
            f'<tr{" class=today" if s == today else ""}><td><b>{s}</b></td>'
            f'<td class="n">{st["fade"]["trades"]}</td>'
            f'<td class="n">{pct(st["fade"]["net_floor"])}</td>'
            f'<td class="n">{st["burst"]["trades"]}</td>'
            f'<td class="n">{pct(st["burst"]["net_floor"])}</td>'
            f'<td class="n"><span class="{cls}">{pct(both)}</span></td>'
            f'<td><a href="{s}.html">{s}.html</a></td></tr>')
    parts.append('</table></div>')
    last = book[sessions[-1]]
    parts.append(
        f'<div class="note"><b>To date.</b> Fade {last["fade"]["trades"]} trades, '
        f'net <span class="{"pos" if last["fade"]["net_floor"] >= 0 else "neg"}">'
        f'{pct(last["fade"]["net_floor"])}</span> at the floor '
        f'({pct(last["fade"]["net_stress"])} stress) on {last["fade"]["sessions"]} '
        f'sessions; burst {last["burst"]["trades"]} trades, '
        f'<span class="{"pos" if last["burst"]["net_floor"] >= 0 else "neg"}">'
        f'{pct(last["burst"]["net_floor"])}</span> at the floor '
        f'({pct(last["burst"]["net_stress"])} stress). '
        f'Counts are picks per session, not independent bets.</div>')
    parts.append('<footer>Generated by <code>daily_page.py</code>. The daily job runs '
                 'after the 09:30 open; every number is read from the per-trade files, '
                 'nothing is recomputed here.</footer>')
    parts.append("</div></body></html>")
    return "".join(parts)


def et_today() -> str:
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/New_York")).date().isoformat()
    except Exception:
        return date.today().isoformat()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--session", default=None, help="one session, or 'today'")
    ap.add_argument("--all", action="store_true", help="every session, plus today")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--install-cron", action="store_true",
                    help="print or install the weekday 09:42 ET job")
    a = ap.parse_args(argv)

    if a.install_cron:
        cmd = (f"42 9 * * 1-5 cd {ROOT} && {sys.executable} daily_page.py "
               f"--session today >> logs/daily_page.log 2>&1")
        try:
            old = subprocess.run(["crontab", "-l"], capture_output=True, text=True)
            have = old.stdout if old.returncode == 0 else ""
            if cmd in have:
                print("cron job already installed:")
            else:
                subprocess.run(["crontab", "-"], input=have.rstrip("\n") + "\n" + cmd + "\n",
                               text=True, check=True)
                print("installed cron job:")
            print(cmd)
        except (FileNotFoundError, subprocess.CalledProcessError):
            print("no crontab on this machine; add this line to one that has it:")
            print(cmd)
        return 0

    trades, fade_note, burst_note = load()
    if not trades:
        print("no kept-strategy rows: run daily_panel.py first", file=sys.stderr)
        return 1

    sessions = sorted({t["session"] for t in trades})
    latest = sessions[-1]

    book: dict[str, dict] = {}
    run = {s: 0.0 for s in KEPT}
    series = {s: [] for s in KEPT}
    for s in sessions:
        day = [t for t in trades if t["session"] == s]
        for t in day:
            run[t["strategy"]] += t["gross"] - COST_FLOOR
        series = {k: v + [run[k]] for k, v in series.items()}
        book[s] = {"dates": [x for x in sessions if x <= s], "series": series,
                   "fade": stats(trades, s)["fade"], "burst": stats(trades, s)["burst"]}

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    generated = datetime.now().strftime("%Y-%m-%d %H:%M")
    today = et_today()

    if a.session:
        targets = [today if a.session == "today" else a.session]
    elif a.all:
        targets = list(sessions) + ([today] if today not in sessions else [])
    else:
        targets = [today]

    for s in targets:
        if s <= latest:
            snap = book[s]
            picks = [dict(t, anno=annotate(t, fade_note, burst_note))
                     for t in trades if t["session"] == s]
            i = sessions.index(s)
            prev = sessions[i - 1] if i > 0 else None
            nxt = sessions[i + 1] if i < len(sessions) - 1 else None
        else:
            snap = book[latest]
            picks = [t for t in trades if t["session"] == s]
            prev, nxt = latest, None
        (out / f"{s}.html").write_text(
            page_html(s, snap, picks, prev, nxt, latest, generated), encoding="utf-8")
        print(f"wrote {(out / (s + '.html')).relative_to(ROOT)}  ({len(picks)} picks)")

    if a.all or not a.session:
        (out / "index.html").write_text(
            index_html(sessions, book, latest, today, generated), encoding="utf-8")
        print(f"wrote {(out / 'index.html').relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

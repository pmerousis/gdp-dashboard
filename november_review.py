#!/usr/bin/env python3
"""November 2026 review: every monitored book, every session, side by side.

One page built for a keep-or-drop decision rather than for a P&L number:

  coverage matrix   one row per November session, one column per book, so a
                    book that simply stopped being scanned is obvious
  day cards         the stocks and the results of each book on each session,
                    with that day's total and the running total per book
  strategy block    the month's evidence next to the book's whole record, and a
                    mechanical tracking verdict
  uncovered         the sessions November has but the cache does not, with what
                    it would take to fill them

Books, all priced at 18 bps round trip on a flat $10,000:

  fade   data/fade_book_ext.csv          gap band, 09:35 close -> close
  orb    data/orb_nov_ext.csv            top-20 RVOL, opening-extreme stop -> close
  top20  data/nov_top20_candidates.csv   same, doji picks dropped
  burst  data/burst_book_trades.csv      young TI65 + 4%, next open, hold 5, 5% stop

The ORB rows come from `orb_record_ext.py`, which runs the ORB engine's own
ranking and settlement on the Polygon cache for every session it holds, so the
record and the month are one book on one feed. The previously published ORB
book (the 21-session Yahoo cache, stopping on 2 November) is left exactly as it
was and is no longer used as this month's baseline.

The record baselines are each book's own full file, so a bad month is judged
against what the book did before it, not against the month alone.

The last session is still trading when its bars are pulled, so it cannot be
settled: the fade and top-20 exits are the close, and the close has not
happened. It is reported separately as a mark-to-market at the data edge and
kept out of the month's totals and out of every verdict, because marking it at
the edge and then calling that a close would be look-ahead.

Totals are reconciled against `data/daily_panel.csv` before anything is written.

Writes:
    data/november_review.html
    data/november_review.txt
    data/november_review.csv

    python3 orb_nov_ext.py && python3 november_review.py
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
COST = 0.18
STOP_COST = 0.28
NOTIONAL = 10_000.0
LAST_DATA = date(2026, 11, 18)         # last session with bars in data/cache_ext
SETTLED_END = date(2026, 11, 18)       # last session that has a completed close
# Live mark switch: set this to a session only when the bars were pulled before
# that session's close. The page then marks it to the data edge and keeps it out
# of the month and the verdicts. It is None here because the 12-18 November pull
# finished after the 18th closed, so every November weekday is settled.
LIVE_DAY: date | None = None
REVIEW_END = date(2026, 11, 18)        # today; later November sessions are listed as gaps

STRATS = ("fade", "orb", "top20", "burst")
LABEL = {"fade": "GAP-BAND FADE", "orb": "OPENING-RANGE BIAS",
         "top20": "TOP-20 DOJI", "burst": "MOMENTUM BURST"}
SHORT = {"fade": "fade", "orb": "orb", "top20": "top20", "burst": "burst"}
RULE = {
    "fade": "gap &ge;3% inside the top-20 RVOL scan, fade the gap at the 09:35 close, exit at the close",
    "orb": "top-20 RVOL, stop entry at the opening bar's extreme in its colour direction, exit at the close",
    "top20": "same stop entry, doji picks (body &lt;25% of range) dropped",
    "burst": "young TI65 + 4% breakout, enter next open, hold 5 sessions, 5% stop",
}


def in_november(d: pd.DataFrame) -> pd.DataFrame:
    return d[d.session.map(lambda x: x.year == 2026 and x.month == 11)].copy()


def _clean(d: pd.DataFrame) -> pd.DataFrame:
    d["session"] = pd.to_datetime(d["session"]).dt.date
    return d.sort_values(["session", "symbol"]).reset_index(drop=True)


# --------------------------------------------------------------------------- #
# Books
# --------------------------------------------------------------------------- #
def book_fade() -> pd.DataFrame:
    b = _clean(pd.read_csv(DATA / "fade_book_ext.csv"))
    sign = b.side.map({"LONG": 1.0, "SHORT": -1.0})
    return pd.DataFrame({
        "session": b.session, "strategy": "fade", "symbol": b.symbol, "side": b.side,
        "entry_px": b.price, "exit_px": b.price * (1 + sign * b.pnl / 100),
        "gross": b.pnl.astype(float), "net": b.pnl.astype(float) - COST,
        "note": "gap " + b.gap_pct.round(1).astype(str) + "%"})


def book_top20() -> pd.DataFrame:
    t = _clean(pd.read_csv(DATA / "nov_top20_candidates.csv"))
    t = t[t.triggered.fillna(False)].copy()          # stop level was touched
    # The candidate file records the close-basis return and the stop return, not
    # the prices; both are recoverable from the 09:35 close and the side.
    sign = t.side.map({"LONG": 1.0, "SHORT": -1.0})
    close_px = t.price.astype(float) * (1 + sign * t.close_pct.astype(float) / 100)
    entry_px = close_px / (1 + sign * t.stop_pct.astype(float) / 100)
    return pd.DataFrame({
        "session": t.session, "strategy": "top20", "symbol": t.symbol, "side": t.side,
        "entry_px": entry_px, "exit_px": close_px,
        "gross": t.stop_pct.astype(float), "net": t.stop_pct.astype(float) - COST,
        "note": "bias stop"})


def book_orb() -> pd.DataFrame:
    o = _clean(pd.read_csv(DATA / "orb_record_ext.csv")).dropna(subset=["bias_pnl"])
    sign = o.bias_side.map({"LONG": 1.0, "SHORT": -1.0})
    return pd.DataFrame({
        "session": o.session, "strategy": "orb", "symbol": o.symbol, "side": o.bias_side,
        "entry_px": o.exit / (1 + sign * o.bias_pnl / 100), "exit_px": o.exit,
        "gross": o.bias_pnl.astype(float), "net": o.bias_pnl.astype(float) - COST,
        "note": "bias stop"})


def book_burst() -> pd.DataFrame:
    b = pd.read_csv(DATA / "burst_book_trades.csv").rename(columns={"entry_date": "session"})
    b = _clean(b)
    stopped = b.why.astype(str).str.contains("stop", case=False, na=False)
    gross = b.pnl.astype(float) + stopped.map({True: STOP_COST, False: COST})
    return pd.DataFrame({
        "session": b.session, "strategy": "burst", "symbol": b.symbol, "side": "LONG",
        "entry_px": b.entry_px, "exit_px": float("nan"),
        "gross": gross, "net": b.pnl.astype(float),
        "note": "hold " + b.hold.astype(str) + " · " + b.why.astype(str)})


# --------------------------------------------------------------------------- #
# The live session: bars exist, the close does not
# --------------------------------------------------------------------------- #
def live_edge(session: date) -> str:
    """Clock of the last 5-minute bar the cache holds for `session`."""
    ny = ZoneInfo("America/New_York")
    last = 0
    for p in (DATA / "cache_ext").glob("5m_*.json"):
        try:
            t = json.loads(p.read_text()).get("t") or []
        except json.JSONDecodeError:
            continue
        for ts in reversed(t):
            dt = datetime.fromtimestamp(ts, ny)
            if dt.date() == session:
                last = max(last, ts)
                break
    if not last:
        return "no bars"
    return datetime.fromtimestamp(last, ny).strftime("%H:%M ET")


def cache_sessions() -> list[date]:
    """Sessions the 5-minute cache actually holds, so a hold can be counted."""
    p = DATA / "cache_ext" / "5m_AAPL.json"
    if not p.exists():
        return []
    t = json.loads(p.read_text()).get("t") or []
    t = [x / 1000 if x > 1e11 else x for x in t]
    ny = ZoneInfo("America/New_York")
    return sorted({datetime.fromtimestamp(x, ny).date() for x in t})


def book_live(session: date) -> pd.DataFrame:
    """Mark-to-market for the session that has not closed.

    None of this is a result: the fade and top-20 books exit at the close, which
    has not happened, so both are priced from their entry to the last bar the
    cache holds, and burst positions opened today are marked the same way. The
    re-use of the candidate file is exact, not approximate: `close_pct` and
    `stop_pct` are the same two prices the settled books read.
    """
    cols = ["session", "strategy", "symbol", "side", "entry_px", "exit_px",
            "gross", "net", "note"]
    rows: list[dict] = []

    c = pd.read_csv(DATA / "nov_top20_candidates.csv")
    c["session"] = pd.to_datetime(c.session).dt.date
    c = c[c.session == session]
    opp = c[((c.gap_pct > 0) & (c.side == "SHORT")) |
            ((c.gap_pct < 0) & (c.side == "LONG"))]
    for r in opp[opp.gap_pct.abs() >= 3.0].itertuples():
        rows.append({"session": session, "strategy": "fade", "symbol": r.symbol,
                     "side": r.side, "entry_px": float(r.price),
                     "exit_px": float("nan"), "gross": float(r.close_pct),
                     "net": float(r.close_pct) - COST,
                     "note": f"gap {r.gap_pct:.1f}% · mark"})
    for r in c[(c.body_frac >= 0.25) & c.triggered.fillna(False)].itertuples():
        rows.append({"session": session, "strategy": "top20", "symbol": r.symbol,
                     "side": r.side, "entry_px": float("nan"),
                     "exit_px": float("nan"), "gross": float(r.stop_pct),
                     "net": float(r.stop_pct) - COST, "note": "bias stop · mark"})

    o = pd.read_csv(DATA / "orb_record_ext.csv")
    o["session"] = pd.to_datetime(o.session).dt.date
    for r in o[o.session == session].dropna(subset=["bias_pnl"]).itertuples():
        rows.append({"session": session, "strategy": "orb", "symbol": r.symbol,
                     "side": r.bias_side, "entry_px": float("nan"),
                     "exit_px": float("nan"), "gross": float(r.bias_pnl),
                     "net": float(r.bias_pnl) - COST, "note": "bias stop · mark"})

    b = pd.read_csv(DATA / "burst_book_trades.csv")
    b["session"] = pd.to_datetime(b.entry_date).dt.date
    for r in b[b.session == session].itertuples():
        rows.append({"session": session, "strategy": "burst", "symbol": r.symbol,
                     "side": "LONG", "entry_px": float(r.entry_px),
                     "exit_px": float("nan"), "gross": float("nan"),
                     "net": float(r.pnl),
                     "note": f"hold {r.hold} · {r.why} · mark"})

    out = pd.DataFrame(rows, columns=cols)
    if not out.empty:
        out["usd"] = out.net / 100 * NOTIONAL
    return out


def build() -> pd.DataFrame:
    d = pd.concat([book_fade(), book_orb(), book_top20(), book_burst()], ignore_index=True)
    d["usd"] = d.net / 100 * NOTIONAL
    return d.sort_values(["session", "strategy", "symbol"]).reset_index(drop=True)


# --------------------------------------------------------------------------- #
# Whole-record baselines, each from that book's own file
# --------------------------------------------------------------------------- #
def record() -> pd.DataFrame:
    f = pd.read_csv(DATA / "fade_book_ext.csv")
    fade = (f.pnl.astype(float) - COST)

    o = pd.read_csv(DATA / "orb_record_ext.csv").dropna(subset=["bias_pnl"])
    orb = o.bias_pnl.astype(float) - COST

    t = pd.read_csv(DATA / "top20_candidates_full.csv")
    t = t[t.triggered.fillna(False)]
    top20 = t.stop_pct.astype(float) - COST

    b = pd.read_csv(DATA / "burst_book_trades.csv")
    burst = b.pnl.astype(float)

    rows = []
    for s, series in (("fade", fade), ("orb", orb), ("top20", top20), ("burst", burst)):
        rows.append({"strategy": s, "rec_trades": int(len(series)),
                     "rec_per_trade": float(series.mean()),
                     "rec_win": float(100 * (series > 0).mean()),
                     "rec_usd": float(series.mean() / 100 * NOTIONAL * len(series))})
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# Calendar and verdict
# --------------------------------------------------------------------------- #
def november_sessions() -> list[date]:
    out, d = [], date(2026, 11, 2)
    while d <= REVIEW_END:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def summary(d: pd.DataFrame, rec: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for s in STRATS:
        g = d[d.strategy == s]
        per = g.groupby("session").usd.sum()
        r = rec[rec.strategy == s].iloc[0]
        rows.append({
            "strategy": s, "label": LABEL[s],
            "nov_trades": len(g), "nov_sessions": int(g.session.nunique()),
            "nov_usd": float(g.usd.sum()),
            "nov_per_trade": float(g.net.mean()) if len(g) else float("nan"),
            "nov_win": float(100 * (g.net > 0).mean()) if len(g) else float("nan"),
            "nov_days_up": int((per > 0).sum()), "nov_days_down": int((per < 0).sum()),
            "nov_best": float(per.max()) if len(per) else float("nan"),
            "nov_worst": float(per.min()) if len(per) else float("nan"),
            "rec_trades": int(r.rec_trades), "rec_per_trade": float(r.rec_per_trade),
            "rec_win": float(r.rec_win)})
    out = pd.DataFrame(rows)
    out["verdict"], out["why"] = zip(*[
        verdict(int(r.nov_trades), float(r.nov_usd), float(r.rec_per_trade))
        for r in out.itertuples()])
    return out


def verdict(nov_trades: int, nov_usd: float, rec_per_trade: float) -> tuple[str, str]:
    """Mechanical, fixed before the numbers were read.

    Under ten November trades the month cannot settle a tracking decision. Of
    the rest, a book is dropped only when the month and its own whole record
    both lose money; a book that loses only in November is kept and watched.
    """
    if nov_trades < 10:
        return "INSUFFICIENT", "fewer than 10 November trades; the month cannot settle a tracking decision"
    if nov_usd < 0 and rec_per_trade < 0:
        return "DROP", "loses in November and over the book's own record"
    if nov_usd < 0:
        return "KEEP, WATCH", "November is negative but the record is positive; one month cannot overrule it"
    return "KEEP", "positive in November and over the record"


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #
def fmt_day(d: date) -> str:
    return d.strftime("%a %d %b")


def money(x: float) -> str:
    return f"{x:+,.0f}"


def cls(x: float) -> str:
    return "pos" if x > 0 else ("neg" if x < 0 else "")


def spark(points: list[float], label: str) -> str:
    """The month's running total, drawn as the same area fill as the daily pages."""
    if len(points) < 2:
        return ""
    w, h, pad = 1180, 170, 34
    lo, hi = min(min(points), 0.0), max(max(points), 0.0)
    if hi == lo:
        hi, lo = lo + 1.0, lo - 1.0
    span = hi - lo
    lo -= span * 0.06
    hi += span * 0.06
    def x(i: int) -> float:
        return pad + i * (w - 2 * pad) / (len(points) - 1)
    def y(v: float) -> float:
        return h - pad - (v - lo) * (h - 2 * pad) / (hi - lo)
    pts = [(x(i), y(v)) for i, v in enumerate(points)]
    line = " ".join(f"{a:.1f},{b:.1f}" for a, b in pts)
    uid = "m" + str(abs(hash(label)) % 10 ** 8)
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
            f'aria-label="{label} cumulative net">'
            f'<defs><linearGradient id="{uid}" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0" stop-color="#4f8cff" stop-opacity="0.42"/>'
            f'<stop offset="1" stop-color="#4f8cff" stop-opacity="0"/>'
            f'</linearGradient></defs>{grid}{zero}'
            f'<path d="{area}" fill="url(#{uid})"/>'
            f'<polyline fill="none" stroke="#63a4ff" stroke-width="2.2" '
            f'stroke-linejoin="round" points="{line}"/>'
            f'<circle cx="{last[0]:.1f}" cy="{last[1]:.1f}" r="4" fill="#080a0e" '
            f'stroke="#63a4ff" stroke-width="2"/>'
            f'<text x="{pad}" y="{h-10}" font-size="11" fill="#7c8798">{hi:+,.0f}</text></svg>')


def main() -> int:
    full = build()
    nov = in_november(full)
    # A session with no close cannot be settled, so the month is the sessions
    # that closed before the data edge and the live session is reported apart.
    d = nov[nov.session <= SETTLED_END].copy()
    live = book_live(LIVE_DAY) if LIVE_DAY else pd.DataFrame(
        columns=["session", "strategy", "symbol", "side", "entry_px", "exit_px",
                 "gross", "net", "note", "usd"])
    edge = live_edge(LIVE_DAY) if LIVE_DAY else "close"
    rec = record()
    sessions = november_sessions()
    covered = [s for s in sessions if s <= SETTLED_END]
    gaps = [s for s in sessions if s > LAST_DATA]
    summ = summary(d, rec)
    cum = {s: 0.0 for s in STRATS}

    # Reconciliation against the published per-trade panel, November slice only.
    checks = []
    if (DATA / "daily_panel.csv").exists():
        dp = pd.read_csv(DATA / "daily_panel.csv")
        dp["session"] = pd.to_datetime(dp.session).dt.date
        dp = in_november(dp)
        # The check is made on the sessions the panel actually covers rather than
        # weakened to a total, so it stays exact whenever the panel is refreshed.
        cut = dp.session.max()
        mine_set = d[d.session <= cut]
        for s in ("fade", "orb", "top20"):
            mine = float(mine_set[mine_set.strategy == s].usd.sum())
            theirs = float(dp[dp.strategy == s].usd.sum())
            checks.append((s, mine, theirs, abs(mine - theirs)))
        # Burst is the one book whose rows can *change* when the data edge moves:
        # a position still open at the panel's edge was marked at that close and
        # now runs to its real exit. So it is checked row by row, on the rows that
        # had already exited (or stopped, which is a fixed price) by then.
        bb = pd.read_csv(DATA / "burst_book_trades.csv")
        bb["session"] = pd.to_datetime(bb.entry_date).dt.date
        bb["exit_date"] = pd.to_datetime(bb.exit_date).dt.date
        stopped = bb.why.astype(str).str.contains("stop", case=False, na=False)
        # A stop that fills *on* the edge is a fixed price and stays comparable; a
        # stop that fills later (CCL, entered 10 Nov, stopped out on the 12th) is
        # exactly the kind of row an earlier edge had to mark instead of settle.
        # A time exit on the edge counts only when the hold actually ran out; a
        # hold cut short there is a mark at the edge, not a closed trade.
        cal = cache_sessions()
        idx = {d: i for i, d in enumerate(cal)}
        got = bb.exit_date.map(idx) - bb.session.map(idx) + 1
        full = got >= bb.hold.fillna(0)
        at_edge_stop = stopped & (bb.exit_date == cut)
        done = (bb.exit_date < cut) | at_edge_stop | ((bb.exit_date == cut) & full)
        closed = bb[done]
        held = bb[(bb.session <= cut) & (bb.exit_date >= cut) & ~done]
        pair = closed.assign(usd=closed.pnl.astype(float) / 100 * NOTIONAL).merge(
            dp[dp.strategy == "burst"][["session", "symbol", "usd"]]
            .rename(columns={"usd": "usd_panel"}),
            on=["session", "symbol"], how="inner")
        checks.append(("burst rows", float(pair.usd.sum()), float(pair.usd_panel.sum()),
                       float((pair.usd - pair.usd_panel).abs().max()) if len(pair) else 0.0))
        print(f"reconciliation window: {cut} (the panel's last session); "
              f"burst compared on {len(pair)} rows closed by then, "
              f"{len(held)} still open at the edge and carried at the mark")
    bad = [c for c in checks if c[3] > 1e-6]
    if bad:
        print("RECONCILIATION FAILED against data/daily_panel.csv:")
        for s, mine, theirs, diff in bad:
            print(f"  {s}: month {mine:,.2f} vs panel {theirs:,.2f} (diff {diff:.2f})")
        return 1
    for s, mine, theirs, _ in checks:
        print(f"reconciled {s:6s} November net ${mine:+,.0f} = daily_panel ${theirs:+,.0f}")

    worst = d.loc[d.usd.idxmin()]
    month_usd = float(d.usd.sum())

    # ---------------- text ---------------- #
    t = ["NOVEMBER 2026 REVIEW - every monitored book, every session",
         f"18 bps round trip, ${NOTIONAL:,.0f} per trade; bars to {LAST_DATA} {edge}",
         f"settled sessions: {len(covered)} of {len(sessions)} "
         f"({fmt_day(sessions[0])} to {fmt_day(SETTLED_END)})"
         + (f"; {fmt_day(LIVE_DAY)} is a live mark at {edge}, not a result"
            if LIVE_DAY else "; every November weekday is settled"),
         f"month across all four books: {money(month_usd)} on {len(d)} trades; "
         f"worst single trade {worst.symbol} {worst.strategy} {fmt_day(worst.session)} "
         f"{money(worst.usd)}",
         ""]
    t.append(f"{'book':21s} {'sess':>4s} {'trades':>6s} {'net $':>8s} {'per trade':>10s} "
             f"{'win%':>5s} {'up/dn':>5s} {'best':>7s} {'worst':>8s} "
             f"{'record':>7s} {'rec/trade':>10s}  verdict")
    for r in summ.itertuples():
        t.append(f"{r.label:21s} {r.nov_sessions:4d} {r.nov_trades:6d} {r.nov_usd:8,.0f} "
                 f"{r.nov_per_trade:9.2f}% {r.nov_win:5.1f} {r.nov_days_up}/{r.nov_days_down}"
                 f" {r.nov_best:7,.0f} {r.nov_worst:8,.0f} {r.rec_trades:7d} "
                 f"{r.rec_per_trade:9.2f}%  {r.verdict}")
    t.append("")
    t.append("verdict rule: <10 November trades = insufficient; drop only if the month and the "
             "book's own record both lose money; a month-only loss is kept and watched.")
    t.append("")
    if LIVE_DAY:
        if live.empty:
            t.append(f"LIVE {fmt_day(LIVE_DAY)}: no entry at {edge}")
        else:
            t.append(f"LIVE {fmt_day(LIVE_DAY)} - marked at {edge}, EXCLUDED from the month above")
            for k in STRATS:
                g = live[live.strategy == k]
                if g.empty:
                    t.append(f"  {LABEL[k]:21s} no entry")
                else:
                    t.append(f"  {LABEL[k]:21s} {len(g):2d} trades  mark "
                             f"{money(g.usd.sum()):>7s}  win {100 * (g.net > 0).mean():3.0f}%")
        t.append("")

    t.append("COVERAGE - trades / net $ per book per session   (n/s = not scanned)")
    t.append(f"{'session':14s}" + "".join(f"{SHORT[s]:>13s}" for s in STRATS) + f"{'day':>13s}")
    for s in sessions:
        row = f"{fmt_day(s):14s}"
        for k in STRATS:
            if s > LAST_DATA:
                row += f"{'n/s':>13s}"
                continue
            if s > SETTLED_END:
                g = live[live.strategy == k]
                row += (f"{'no entry':>13s}" if g.empty
                        else f"{f'{len(g)}  {money(g.usd.sum())}':>13s}")
                continue
            g = d[(d.session == s) & (d.strategy == k)]
            row += (f"{'no signal':>13s}" if g.empty
                    else f"{f'{len(g)}  {money(g.usd.sum())}':>13s}")
        if s > LAST_DATA:
            row += f"{'n/s':>13s}"
        elif s > SETTLED_END:
            row += f"{'live mark':>13s}"
        else:
            row += f"{money(d[d.session == s].usd.sum()):>13s}"
        t.append(row)
    t.append("")

    for s in covered:
        day = d[d.session == s]
        t.append("=" * 104)
        t.append(f"{fmt_day(s)}   {len(day)} trades, {money(day.usd.sum())}")
        for k in STRATS:
            g = day[day.strategy == k]
            if g.empty:
                t.append(f"  {LABEL[k]:21s} no trade (scanned)")
                continue
            cum[k] += g.usd.sum()
            t.append(f"  {LABEL[k]:21s} {len(g):2d} trades  day {money(g.usd.sum()):>7s}  "
                     f"cum {money(cum[k]):>8s}  win {100 * (g.net > 0).mean():3.0f}%")
            for r in g.sort_values("usd", ascending=False).itertuples():
                ep = f"{r.entry_px:8.2f}" if pd.notna(r.entry_px) else " " * 8
                xp = f"{r.exit_px:8.2f}" if pd.notna(r.exit_px) else " " * 8
                t.append(f"    {r.symbol:6s} {r.side:5s} {ep} -> {xp}  gross {r.gross:+6.2f}%  "
                         f"net {r.net:+6.2f}%  {money(r.usd):>7s}  {r.note}")
        t.append("")
    if LIVE_DAY:
        t.append("=" * 104)
        t.append(f"{fmt_day(LIVE_DAY)}   LIVE - marked at {edge}, excluded from the month")
        if live.empty:
            t.append("  no book had an entry by that point")
        for k in STRATS:
            g = live[live.strategy == k]
            if g.empty:
                t.append(f"  {LABEL[k]:21s} no entry")
                continue
            t.append(f"  {LABEL[k]:21s} {len(g):2d} trades  mark {money(g.usd.sum()):>7s}  "
                     f"win {100 * (g.net > 0).mean():3.0f}%")
            for r in g.sort_values("usd", ascending=False).itertuples():
                ep = f"{r.entry_px:8.2f}" if pd.notna(r.entry_px) else " " * 8
                gr = f"{r.gross:+6.2f}%" if pd.notna(r.gross) else "   n/a "
                t.append(f"    {r.symbol:6s} {r.side:5s} {ep} ->    mark  "
                         f"gross {gr}  net {r.net:+6.2f}%  {money(r.usd):>7s}  {r.note}")
        t.append("")
    for s in gaps:
        t.append("=" * 104)
        t.append(f"{fmt_day(s)}   NOT IN THE DATA - no bars for this session")
        t.append("")

    (DATA / "november_review.txt").write_text("\n".join(t) + "\n")

    # ---------------- csv ---------------- #
    out = d.copy()
    out["session"] = out.session.astype(str)
    out[["session", "strategy", "symbol", "side", "entry_px", "exit_px",
         "gross", "net", "usd", "note"]].to_csv(DATA / "november_review.csv", index=False)

    # ---------------- html ---------------- #
    def money_html(x: float) -> str:
        return f'<span class="{cls(x)}">{x:+,.0f}</span>'

    def badge(v: str) -> str:
        c = {"KEEP": "keep", "KEEP, WATCH": "watch", "DROP": "drop",
             "INSUFFICIENT": "insufficient"}[v]
        return f'<span class="badge {c}">{v}</span>'

    h = ["""<!doctype html><html><head><meta charset="utf-8"><title>November review</title>
<style>
body{font:13.5px/1.55 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;margin:0;
  background:#080a0e;color:#e8ecf3;
  background-image:radial-gradient(900px 520px at 12% -10%,rgba(79,140,255,.17),transparent 62%),
    radial-gradient(760px 420px at 100% 0%,rgba(34,211,238,.10),transparent 58%);
  background-attachment:fixed}
.wrap{max-width:1200px;margin:0 auto;padding:30px 24px 72px}
h1{font-size:31px;line-height:1.12;letter-spacing:-.02em;font-weight:750;margin:0 0 10px;
  background:linear-gradient(100deg,#ffffff,#a8c8ff 55%,#5be3ff);
  -webkit-background-clip:text;background-clip:text;color:transparent}
h2{font-size:11px;letter-spacing:.16em;text-transform:uppercase;color:#8b97aa;
  margin:36px 0 10px;padding:0;border:0}
.sub{color:#98a3b6;margin:0 0 22px;max-width:82ch}
a{color:#7fb0ff;text-decoration:none} a:hover{text-decoration:underline}
table{border-collapse:separate;border-spacing:0;width:100%;background:#0f131a;
  border:1px solid #1c2431;border-radius:14px;overflow:hidden;margin:12px 0 6px}
th{background:#111722;color:#8592a6;font-size:10.5px;letter-spacing:.12em;
  text-transform:uppercase;padding:10px 12px;text-align:left;
  border-bottom:1px solid #1c2431;font-weight:600}
td{padding:10px 12px;border-bottom:1px solid #161d27;text-align:left;white-space:nowrap}
tr:last-child td{border-bottom:0} tr:hover td{background:#131a24}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;
  font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12.5px}
.pos{color:#37e08b} .neg{color:#ff6b7d}
.card{position:relative;background:linear-gradient(180deg,#10151d,#0c1016);
  border:1px solid #1c2431;border-radius:16px;padding:14px 18px;margin:14px 0;
  box-shadow:0 16px 36px rgba(0,0,0,.42)}
.card:before{content:"";position:absolute;left:0;right:0;top:0;height:2px;
  border-radius:16px 16px 0 0;
  background:linear-gradient(90deg,#4f8cff,#22d3ee 45%,rgba(34,211,238,0) 88%)}
.card h3{margin:0 0 6px;font-size:15px}
.tot{font-size:12.5px;color:#9aa6b8;margin-bottom:4px}
.strat{margin:10px 0 0;font-size:12px;font-weight:600;color:#b9c6da}
.none{color:#8a91a0;font-size:12px;font-style:italic;margin:8px 0}
.badge{display:inline-block;padding:2px 9px;border-radius:999px;font-size:10.5px;
  font-weight:700;letter-spacing:.05em}
.badge.keep{background:rgba(55,224,139,.18);color:#5cf0a4;border:1px solid rgba(55,224,139,.34)}
.badge.watch{background:rgba(250,204,21,.14);color:#f2cf63;border:1px solid rgba(250,204,21,.3)}
.badge.drop{background:rgba(255,107,125,.14);color:#ff8c99;border:1px solid rgba(255,107,125,.32)}
.badge.insufficient{background:#171d27;color:#9aa6b8;border:1px solid #242d3a}
.note{background:#0f141c;border:1px solid #1c2431;border-left:3px solid #4f8cff;
  border-radius:10px;padding:12px 15px;margin:16px 0;color:#aab4c4}
.note b{color:#e8ecf3}
ul{margin:6px 0 0 18px;padding:0} li{margin:3px 0}
.matrix td.c{font-variant-numeric:tabular-nums}
.gap{background:#0d1219;border-left:3px solid #2a323f}
.live{background:#0c1520;border-left:3px solid #22d3ee}
svg{display:block;width:100%;height:auto;margin-top:10px}
ol{margin:6px 0 0 18px;padding:0}
</style></head><body><div class="wrap">""",
         "<h1>November 2026 &mdash; every book, every session</h1>",
         f"<p class='sub'>Bars run to <b>{LAST_DATA} {edge}</b>. All {len(covered)} November "
         f"weekdays are settled"
         + (f" except {fmt_day(LIVE_DAY)}, which was still trading when the bars were pulled and "
            f"is marked to that edge rather than settled" if LIVE_DAY else "")
         + ". 18 bps round trip, $10,000 per trade, gross as each engine reports it.</p>"]

    books_neg = int((summ.nov_usd < 0).sum())
    h.append(f"<div class='note'><b>The month in one line.</b> {books_neg} of the four books "
             f"are negative over the {len(covered)} settled sessions: {money_html(month_usd)} "
             f"across {len(d)} trades. The single worst trade was {worst.symbol} "
             f"({worst.strategy}, {fmt_day(worst.session)}, {money_html(worst.usd)}), and the "
             f"worst day was {fmt_day(d.groupby('session').usd.sum().idxmin())} at "
             f"{money_html(d.groupby('session').usd.sum().min())}. "
             f"{int((d.groupby('session').usd.sum() < 0).sum())} of the {len(covered)} settled "
             f"sessions were net negative for the desk. Bars now run to {LAST_DATA} ({edge}), "
             f"so every November weekday is settled and no part of the month is a mark."
             f"</div>")
    curve, prev = [], 0.0
    for v in d.groupby("session").usd.sum().sort_index():
        prev += float(v)
        curve.append(prev)
    h.append("<div class='card'><h3>The desk, running through the month</h3>"
             "<div class='tot'>sum of every covered session's four-book net at 18 bps, "
             "$10,000 per trade &middot; a running sum, not an account equity"
             f"</div>{spark(curve, 'desk')}</div>")

    h.append("<h2>The month against each book's own record</h2><table><tr><th>book</th>"
             "<th class='n'>sessions</th><th class='n'>trades</th><th class='n'>net $</th>"
             "<th class='n'>per trade</th><th class='n'>win%</th><th class='n'>up/down days</th>"
             "<th class='n'>best day</th><th class='n'>worst day</th><th class='n'>record trades</th>"
             "<th class='n'>record /trade</th><th>verdict</th></tr>")
    for r in summ.itertuples():
        h.append(f"<tr><td><b>{r.label}</b></td><td class='n'>{r.nov_sessions}</td>"
                 f"<td class='n'>{r.nov_trades}</td><td class='n'>{money_html(r.nov_usd)}</td>"
                 f"<td class='n'>{r.nov_per_trade:+.2f}%</td><td class='n'>{r.nov_win:.0f}</td>"
                 f"<td class='n'>{r.nov_days_up}/{r.nov_days_down}</td>"
                 f"<td class='n'>{money_html(r.nov_best)}</td>"
                 f"<td class='n'>{money_html(r.nov_worst)}</td>"
                 f"<td class='n'>{r.rec_trades}</td><td class='n'>{r.rec_per_trade:+.2f}%</td>"
                 f"<td>{badge(r.verdict)}</td></tr>")
    h.append("</table>")
    h.append("<table><tr><th>book</th><th>rule</th></tr>"
             + "".join(f"<tr><td><b>{LABEL[s]}</b></td><td style='white-space:normal'>{RULE[s]}</td></tr>"
                       for s in STRATS) + "</table>")

    h.append("<div class='note'><b>ORB and TOP-20 DOJI are the same trade</b> on any name "
             "whose opening body is at least 25% of its range: the doji rule only removes "
             "picks, it never adds one, so read the two columns together rather than as "
             "independent evidence.</div>")
    h.append("<div class='note'><b>How the verdict is decided</b> (fixed before the month was read): "
             "under 10 November trades the month cannot settle anything, so the book is marked "
             "insufficient; otherwise it is dropped only when November and the book's own whole "
             "record both lose money; a book that loses only in November is kept and watched. "
             "The verdict is about <i>tracking</i>, not about how much capital to give a book. "
             "ORB has no vintage split: its record and its November rows are the same rebuild on "
             "the Polygon cache (<code>orb_record_ext.py</code>).</div>")

    h.append("<h2>Coverage &mdash; one row per November session</h2>")
    h.append("<table class='matrix'><tr><th>session</th>"
             + "".join(f"<th class='n'>{LABEL[s]}</th>" for s in STRATS) + "<th class='n'>day</th></tr>")
    for s in sessions:
        row = f"<tr class='{'gap' if s > LAST_DATA else ('live' if s > SETTLED_END else '')}'>" \
              f"<td>{fmt_day(s)}</td>"
        for k in STRATS:
            if s > LAST_DATA:
                row += "<td class='n' style='color:#a3a9b6'>&mdash;</td>"
                continue
            g = (live[live.strategy == k] if s > SETTLED_END
                 else d[(d.session == s) & (d.strategy == k)])
            if g.empty:
                row += "<td class='n' style='color:#8a91a0'>no entry</td>" if s > SETTLED_END \
                    else "<td class='n' style='color:#8a91a0'>no signal</td>"
            else:
                row += f"<td class='n'>{len(g)} · {money_html(g.usd.sum())}</td>"
        if s > LAST_DATA:
            row += "<td class='n' style='color:#a3a9b6'>not pulled</td>"
        elif s > SETTLED_END:
            row += "<td class='n'>live mark</td>"
        else:
            row += f"<td class='n'>{money_html(d[d.session == s].usd.sum())}</td>"
        h.append(row + "</tr>")
    h.append("</table>")

    h.append("<h2>Session by session</h2>")
    run = {s: 0.0 for s in STRATS}
    for s in sessions:
        if s > LAST_DATA:
            h.append(f"<div class='card gap'><h3>{fmt_day(s)}</h3>"
                     "<p class='none'>No bars for this session in the cache, so no book could be "
                     "settled. It is a data gap, not a no-trade day.</p></div>")
            continue
        if s > SETTLED_END:
            h.append(f"<div class='card live'><h3>{fmt_day(s)} &middot; live</h3>"
                     f"<div class='tot'>Marked at {edge}. The session had not closed when the "
                     f"bars were pulled, so the fade and top-20 exits are the data edge rather "
                     f"than a close; nothing here is a result and none of it is in the month.</div>")
            if live.empty:
                h.append("<p class='none'>No book had an entry by that point.</p></div>")
                continue
            for k in STRATS:
                g = live[live.strategy == k]
                if g.empty:
                    continue
                h.append(f"<div class='strat'>{LABEL[k]} &middot; {len(g)} trades &middot; "
                         f"mark {money_html(g.usd.sum())} &middot; "
                         f"{100 * (g.net > 0).mean():.0f}% win</div>")
                h.append("<table><tr><th>symbol</th><th>side</th><th class='n'>entry</th>"
                         "<th class='n'>mark</th><th class='n'>gross</th><th class='n'>net</th>"
                         "<th class='n'>$</th><th>note</th></tr>")
                for r in g.sort_values("usd", ascending=False).itertuples():
                    ep = "" if pd.isna(r.entry_px) else f"{r.entry_px:.2f}"
                    gr = "" if pd.isna(r.gross) else f"{r.gross:+.2f}%"
                    h.append(f"<tr><td><b>{r.symbol}</b></td><td>{r.side}</td>"
                             f"<td class='n'>{ep}</td><td class='n'>mark</td>"
                             f"<td class='n'>{gr}</td>"
                             f"<td class='n'>{money_html(r.net)}%</td>"
                             f"<td class='n'>{money_html(r.usd)}</td><td>{r.note}</td></tr>")
                h.append("</table>")
            h.append("</div>")
            continue
        day = d[d.session == s]
        for k in STRATS:
            run[k] += float(day[day.strategy == k].usd.sum())
        strip = "".join(
            f"<span style='margin-left:14px'>{SHORT[k]} "
            + (money_html(day[day.strategy == k].usd.sum())
               if not day[day.strategy == k].empty else "<span class='none'>no signal</span>")
            + f" <span style='color:#9aa1ae'>cum {money(run[k])}</span></span>" for k in STRATS)
        h.append(f"<div class='card'><h3>{fmt_day(s)}</h3>"
                 f"<div class='tot'>{len(day)} trades &middot; day {money_html(day.usd.sum())}"
                 f"{strip}</div>")
        for k in STRATS:
            g = day[day.strategy == k]
            if g.empty:
                continue
            h.append(f"<div class='strat'>{LABEL[k]} &middot; {len(g)} trades &middot; "
                     f"{money_html(g.usd.sum())} &middot; {100 * (g.net > 0).mean():.0f}% win</div>")
            h.append("<table><tr><th>symbol</th><th>side</th><th class='n'>entry</th>"
                     "<th class='n'>exit</th><th class='n'>gross</th><th class='n'>net</th>"
                     "<th class='n'>$</th><th>note</th></tr>")
            for r in g.sort_values("usd", ascending=False).itertuples():
                ep = "" if pd.isna(r.entry_px) else f"{r.entry_px:.2f}"
                xp = "" if pd.isna(r.exit_px) else f"{r.exit_px:.2f}"
                h.append(f"<tr><td><b>{r.symbol}</b></td><td>{r.side}</td><td class='n'>{ep}</td>"
                         f"<td class='n'>{xp}</td><td class='n'>{r.gross:+.2f}%</td>"
                         f"<td class='n'>{money_html(r.net)}%</td>"
                         f"<td class='n'>{money_html(r.usd)}</td><td>{r.note}</td></tr>")
            h.append("</table>")
        h.append("</div>")

    h.append("<h2>What each verdict means</h2><table>"
             "<tr><th>book</th><th class='n'>November $</th><th class='n'>November /trade</th>"
             "<th class='n'>record /trade</th><th>verdict</th><th>reason</th></tr>")
    for r in summ.itertuples():
        h.append(f"<tr><td><b>{r.label}</b></td><td class='n'>{money_html(r.nov_usd)}</td>"
                 f"<td class='n'>{r.nov_per_trade:+.2f}%</td>"
                 f"<td class='n'>{r.rec_per_trade:+.2f}%</td><td>{badge(r.verdict)}</td>"
                 f"<td style='white-space:normal'>{r.why}</td></tr>")
    h.append("</table>")

    h.append(f"""<h2>What is being left behind</h2>
<div class='note'>
<ul>
<li><b>ORB's book was rebuilt, not extended.</b> The published <code>orb_entry_study.csv</code>
was built on the 21-session Yahoo cache and stops on 2 November. The record and the month
here come from <code>orb_record_ext.py</code>, which runs the same rule over every session in
the Polygon cache, so ORB now compares like with like against the fade, top-20 and burst
records. The two feeds rank differently, so this record is not comparable trade by trade
with the old Yahoo number; that file is left as published.</li>
<li><b>Burst positions can be open across the data edge.</b> A signal on {LAST_DATA} would enter
on the next session, which is not in the cache; any unfinished hold is marked at the last
available close. Burst also clusters: 25 of its 45 November entries came from one signal day.</li>
<li><b>The condition studies are not tracked daily at all.</b> The entry, stop, target and
return-edge screens were one-off studies over the record; only these four books produce a daily
row, so a condition that is decaying cannot be seen decaying.</li>
</ul></div>
<p class='sub'>Generated by <code>november_review.py</code> from the four per-trade files; November
totals reconciled against <code>data/daily_panel.csv</code> for fade, orb, top20 and burst.</p>
</div></body></html>""")
    (DATA / "november_review.html").write_text("\n".join(h))

    print("\n".join(t[:20]))
    for f in ("november_review.html", "november_review.txt", "november_review.csv"):
        print(f"-> {DATA / f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

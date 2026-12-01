#!/usr/bin/env python3
"""One panel per session: every monitored strategy, its stocks and its results.

Rebuilds the daily reporting surface across the whole record instead of one month,
from the per-trade files each engine already writes:

  fade    the gap-band fade book            data/fade_book_ext.csv      entry 09:35, exit close
  orb     the opening-range bias book       data/orb_record_ext.csv     entry 09:35, bias stop, exit close
          (one feed: orb_record_ext.py ranks and settles every session on data/cache_ext)
  top20   the November top-20 picks         data/nov_top20_candidates.csv  doji rule + bias stop
  burst   the momentum-burst long book      data/burst_book_trades.csv  next open, hold 5, stop 5%

Conventions match the rest of the desk: gross % is the engine's own number, net is
gross minus 18 bps round trip, dollars are on 10,000 notional per trade.

Multi-day books (burst) are attributed to the session the position was opened, with
the exit date and holding period shown beside each row.

Writes:
    data/daily_panel.html   one card per session, readable in a browser
    data/daily_panel.csv    every row, machine-readable
    data/daily_panel.txt    the same panel as plain text

    python3 daily_panel.py
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
COST = 0.18
STOP_COST = 0.28
NOTIONAL = 10_000.0
STRATS = ("fade", "orb", "top20", "burst")
LABEL = {"fade": "GAP-BAND FADE", "orb": "OPENING-RANGE BIAS",
         "top20": "TOP-20 DOJI", "burst": "MOMENTUM BURST"}


def _sessions(s: pd.Series) -> pd.Series:
    return pd.to_datetime(s).dt.date


# Each loader returns gross and net. Cost convention differs by engine and is checked
# against each engine's own published total:
#   fade   pnl is gross                (book_pnl reproduces no-stop close + 18 bps)
#   orb    move_pct is gross           (orb_bias daily files carry no cost)
#   top20  stop_pct is gross           (nov_top20.txt shows net = gross - 0.18)
#   burst  pnl already nets 18 bps     (burst_book.py line: fees = pnl + COST * 100)

def load_fade() -> pd.DataFrame:
    b = pd.read_csv(DATA / "fade_book_ext.csv")
    sign = b.side.map({"LONG": 1.0, "SHORT": -1.0})
    return pd.DataFrame({
        "session": _sessions(b.session), "strategy": "fade", "symbol": b.symbol,
        "side": b.side, "entry_px": b.price,
        "exit_px": b.price * (1 + sign * b.pnl / 100),
        "gross": b.pnl.astype(float), "net": b.pnl.astype(float) - COST,
        "note": b.why.fillna("")})


def load_orb() -> pd.DataFrame:
    """One book, one feed: data/orb_record_ext.csv.

    `orb_nov_ext.py` rebuilt November on the Polygon cache; `orb_record_ext.py`
    runs the same ranking and settlement over every session in that cache, so
    the record, the month and the review all read one file and no session is
    counted twice. Only filled bias stops count. The published Yahoo-vintage
    `orb_entry_study.csv` is left as it is and is not mixed in here.
    """
    o = pd.read_csv(DATA / "orb_record_ext.csv").dropna(subset=["bias_pnl"])
    sign = o.bias_side.map({"LONG": 1.0, "SHORT": -1.0})
    return pd.DataFrame({
        "session": _sessions(o.session), "strategy": "orb", "symbol": o.symbol,
        "side": o.bias_side,
        "entry_px": o.exit.astype(float) / (1 + sign * o.bias_pnl / 100),
        "exit_px": o.exit, "gross": o.bias_pnl.astype(float),
        "net": o.bias_pnl.astype(float) - COST, "note": "bias stop"})


def load_top20() -> pd.DataFrame:
    t = pd.read_csv(DATA / "nov_top20_candidates.csv")
    t = t[t.triggered.fillna(False)]              # stop level was touched
    return pd.DataFrame({
        "session": _sessions(t.session), "strategy": "top20", "symbol": t.symbol,
        "side": t.side, "entry_px": t.price, "exit_px": float("nan"),
        "gross": t.stop_pct.astype(float), "net": t.stop_pct.astype(float) - COST,
        "note": "bias stop"})


def load_burst() -> pd.DataFrame:
    b = pd.read_csv(DATA / "burst_book_trades.csv")
    entry, exit_ = _sessions(b.entry_date), _sessions(b.exit_date)
    # Stops pay the extra 10 bps of gap-through slippage, so the gross add-back
    # is the engine's own cost, not the flat round trip.
    stopped = b.why.astype(str).str.contains("stop", case=False, na=False)
    gross = b.pnl.astype(float) + stopped.map({True: STOP_COST, False: COST})
    # A "time" exit means the hold ran out. If the last session the cache holds
    # cut that hold short, the row is a mark at the data edge, not a closed trade:
    # label it rather than letting the mark pass for a result.
    cal = calendar_sessions()
    mark = pd.Series("", index=b.index)
    if cal:
        idx = {d: i for i, d in enumerate(cal)}
        got = exit_.map(idx) - entry.map(idx) + 1
        edge = (b.why.astype(str) == "time") & (exit_ == cal[-1]) & (got < b.hold.fillna(0))
        lbl = (" \u00b7 edge mark " + got.astype(str) + "/"
               + b.hold.fillna(0).astype(int).astype(str))
        mark = lbl.where(edge, "")
    return pd.DataFrame({
        "session": entry, "strategy": "burst", "symbol": b.symbol,
        "side": "LONG", "entry_px": b.entry_px, "exit_px": float("nan"),
        "gross": gross, "net": b.pnl.astype(float),
        "note": ("hold " + b.hold.astype(str) + " \u00b7 " + b.why.astype(str)
                 + " \u00b7 " + exit_.astype(str)) + mark})


def build() -> pd.DataFrame:
    d = pd.concat([load_fade(), load_orb(), load_top20(), load_burst()], ignore_index=True)
    d = d.dropna(subset=["gross", "net"])   # rows with no trade in that engine
    d["symbol"] = d.symbol.astype(str)
    d["side"] = d.side.fillna("—").astype(str)
    d["usd"] = d.net / 100 * NOTIONAL
    d["session"] = pd.to_datetime(d.session)
    return d.sort_values(["session", "strategy", "symbol"]).reset_index(drop=True)


def coverage(d: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for s in STRATS:
        g = d[d.strategy == s]
        if g.empty:
            continue
        per = g.groupby("session").agg(n=("symbol", "size"), usd=("usd", "sum"))
        rows.append({"strategy": s, "label": LABEL[s], "sessions": int(g.session.nunique()),
                     "trades": len(g), "first": g.session.min().date(),
                     "last": g.session.max().date(), "net_usd": g.usd.sum(),
                     "win": 100 * (g.net > 0).mean(),
                     "day_avg": g.usd.sum() / max(len(per), 1),
                     "best_day": per.usd.max(), "worst_day": per.usd.min()})
    return pd.DataFrame(rows)


def fmt_date(d) -> str:
    return pd.Timestamp(d).strftime("%a %d %b %Y")


def calendar_sessions() -> list:
    """Every session in the price cache, so days with no trades still appear."""
    import json
    p = DATA / "cache_ext" / "5m_AAPL.json"
    if not p.exists():
        return []
    d = json.loads(p.read_text())
    t = d["t"] if isinstance(d, dict) else [b["t"] for b in d]
    t = [x / 1000 if x > 1e11 else x for x in t]
    return sorted({pd.Timestamp(x, unit="s", tz="UTC").tz_convert("America/New_York").date()
                   for x in t})


def main() -> int:
    d = build()
    cov = coverage(d)
    traded = [s.date() for s in d.session.unique()]
    cal = [c for c in calendar_sessions() if min(traded) <= c <= max(traded)]
    sessions = sorted(set(traded) | set(cal))
    cum = {s: 0.0 for s in STRATS}

    # ---------------- text ----------------
    t = ["DAILY PANEL - every monitored strategy, one section per session",
         f"costs: 18 bps round trip, ${NOTIONAL:,.0f} per trade; gross from each engine",
         "orb: whole record on the Polygon cache (orb_record_ext.py); one book, one feed",
         "burst: a hold cut short by the last session is marked there and labelled an edge mark",
         f"sessions covered: {len(sessions)} ({fmt_date(sessions[0])} .. {fmt_date(sessions[-1])})",
         ""]
    t.append(f"{'strategy':22s} {'sessions':>8s} {'trades':>7s} {'first':>12s} {'last':>12s} "
             f"{'win%':>6s} {'net $':>10s} {'best day':>9s} {'worst day':>10s}")
    for r in cov.itertuples():
        t.append(f"{r.label:22s} {r.sessions:8d} {r.trades:7d} {str(r.first):>12s} "
                 f"{str(r.last):>12s} {r.win:6.1f} {r.net_usd:10,.0f} {r.best_day:9,.0f} "
                 f"{r.worst_day:10,.0f}")
    t.append("")

    for sess in sessions:
        day = d[d.session == pd.Timestamp(sess)]
        t.append("=" * 96)
        if day.empty:
            t.append(fmt_date(sess) + "   (no trades in any book)")
            t.append("")
            continue
        t.append(fmt_date(sess) + f"   ({len(day)} trades across "
                 f"{day.strategy.nunique()} strateg{'y' if day.strategy.nunique() == 1 else 'ies'})")
        for s in STRATS:
            g = day[day.strategy == s]
            if g.empty:
                continue
            cum[s] += g.usd.sum()
            wins = (g.net > 0).mean() * 100
            t.append(f"  {LABEL[s]:21s} {len(g):3d} trades  day {g.usd.sum():+7,.0f}  "
                     f"cum {cum[s]:+9,.0f}  win {wins:3.0f}%")
            for r in g.sort_values(["usd"], ascending=False).itertuples():
                px = (f"{r.entry_px:9.2f} -> {r.exit_px:9.2f}" if pd.notna(r.entry_px)
                      and pd.notna(r.exit_px) else f"{r.entry_px:>9.2f}" if pd.notna(r.entry_px)
                      else " " * 21)
                t.append(f"    {r.symbol:6s} {r.side:5s} {px}  gross {r.gross:+6.2f}%  "
                         f"net {r.net:+6.2f}%  {r.usd:+6,.0f}   {r.note}")
        t.append("")
    t.append("=" * 96)
    t.append("totals: " + "   ".join(f"{LABEL[s]} {cum[s]:+,.0f}" for s in STRATS if s in cum))
    (DATA / "daily_panel.txt").write_text("\n".join(t) + "\n")

    # ---------------- csv ----------------
    out = d.copy()
    out["session"] = out.session.dt.date
    out[["session", "strategy", "symbol", "side", "entry_px", "exit_px", "gross", "net",
         "usd", "note"]].to_csv(DATA / "daily_panel.csv", index=False)

    # ---------------- html ----------------
    def money(x: float) -> str:
        cls = "pos" if x > 0 else ("neg" if x < 0 else "")
        return f'<span class="{cls}">{x:+,.0f}</span>'

    h = ["""<!doctype html><html><head><meta charset="utf-8"><title>Daily panel</title>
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
</style></head><body>
<h1>Daily panel &mdash; every monitored strategy</h1>
<div class="sub">18 bps round trip, $10,000 per trade. Multi-day positions are shown on the
session they were opened. Generated from the per-trade files of each engine.
ORB is rebuilt on the same Polygon cache as the other books
(<code>orb_record_ext.py</code>), so its record and its November rows are one book on
one feed. A burst hold cut short by the last session in the cache is marked at that
close and labelled an edge mark.</div>""",
         "<h2>Coverage</h2><table class='cover'><tr><th>strategy</th><th class='n'>sessions</th>"
         "<th class='n'>trades</th><th>first</th><th>last</th><th class='n'>win%</th>"
         "<th class='n'>net $</th><th class='n'>avg day</th><th class='n'>best day</th>"
         "<th class='n'>worst day</th></tr>"]
    for r in cov.itertuples():
        h.append(f"<tr><td>{r.label}</td><td class='n'>{r.sessions}</td><td class='n'>{r.trades}</td>"
                 f"<td>{r.first}</td><td>{r.last}</td><td class='n'>{r.win:.1f}</td>"
                 f"<td class='n'>{money(r.net_usd)}</td><td class='n'>{money(r.day_avg)}</td>"
                 f"<td class='n'>{money(r.best_day)}</td><td class='n'>{money(r.worst_day)}</td></tr>")
    h.append("</table>")

    h.append("<h2>Sessions</h2>")
    for sess in sessions:
        day = d[d.session == pd.Timestamp(sess)]
        if day.empty:
            h.append(f"<div class='card'><h3>{fmt_date(sess)}</h3>"
                     "<div class='daytot'>no trades in any book</div></div>")
            continue
        tot = day.usd.sum()
        h.append(f"<div class='card'><h3>{fmt_date(sess)}</h3>"
                 f"<div class='daytot'>{len(day)} trades &middot; day {money(tot)} &middot; "
                 + " &middot; ".join(f"{LABEL[s]} {money(day[day.strategy == s].usd.sum())}"
                                     for s in STRATS if not day[day.strategy == s].empty)
                 + "</div>")
        for s in STRATS:
            g = day[day.strategy == s]
            if g.empty:
                continue
            h.append(f"<div class='strat'>{LABEL[s]} &middot; {len(g)} trades &middot; "
                     f"{money(g.usd.sum())}</div>")
            h.append("<table><tr><th>symbol</th><th>side</th><th class='n'>entry</th>"
                     "<th class='n'>exit</th><th class='n'>gross</th><th class='n'>net</th>"
                     "<th class='n'>$</th><th>note</th></tr>")
            for r in g.sort_values("usd", ascending=False).itertuples():
                ep = "" if pd.isna(r.entry_px) else f"{r.entry_px:.2f}"
                xp = "" if pd.isna(r.exit_px) else f"{r.exit_px:.2f}"
                h.append(f"<tr><td>{r.symbol}</td><td>{r.side}</td><td class='n'>{ep}</td>"
                         f"<td class='n'>{xp}</td><td class='n'>{r.gross:+.2f}%</td>"
                         f"<td class='n'>{money(r.net)}%</td><td class='n'>{money(r.usd)}</td>"
                         f"<td>{r.note}</td></tr>")
            h.append("</table>")
        h.append("</div>")

    h.append("<h2>Running totals</h2><table><tr><th>strategy</th><th class='n'>net $</th>"
             "<th class='n'>per trade</th><th class='n'>per session</th></tr>")
    for r in cov.itertuples():
        h.append(f"<tr><td>{r.label}</td><td class='n'>{money(r.net_usd)}</td>"
                 f"<td class='n'>{money(r.net_usd / r.trades)}</td>"
                 f"<td class='n'>{money(r.day_avg)}</td></tr>")
    h.append("</table></body></html>")
    (DATA / "daily_panel.html").write_text("\n".join(h))

    print("\n".join(t[:14]))
    print(f"\n-> {DATA/'daily_panel.html'}")
    print(f"-> {DATA/'daily_panel.txt'}")
    print(f"-> {DATA/'daily_panel.csv'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

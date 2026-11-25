#!/usr/bin/env python3
"""Day-by-day November 2026 panels: gap-band fade versus the burst long book.

One card per session, showing every trade the fade took that day and every
burst signal entered that day, with entry price, exit price, the gross move,
the cost charged, the net result and the dollars on a flat $10,000 position.

Costs: 18 bps round trip (8 bps slip + 1 bp commission per side); a trade that
leaves through a stop pays 28 bps because the stop fills pay 10 bps more. The
fade's P&L in the book is gross, so its net here is gross minus 18 bps; the
burst book is already net of its own cost and its gross is recovered from the
recorded exit reason.

Outputs:
    data/november_panels.html   the visual (self-contained, no dependencies)
    data/november_panels.csv    one row per trade
    data/november_panels.txt    plain-text version

    python3 november_panels.py
"""
from __future__ import annotations

import sys
from datetime import date

import numpy as np
import pandas as pd

ROOT = __import__("pathlib").Path(__file__).resolve().parent
FADE = ROOT / "data" / "fade_book_ext.csv"
BURST = ROOT / "data" / "burst_book_trades.csv"
OUT_HTML = ROOT / "data" / "november_panels.html"
OUT_CSV = ROOT / "data" / "november_panels.csv"
OUT_TXT = ROOT / "data" / "november_panels.txt"

COST_BPS, STOP_COST_BPS = 18.0, 28.0
NOTIONAL = 10_000.0
MONTH = (date(2026, 11, 1), date(2026, 11, 30))
DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
       "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# --------------------------------------------------------------------------- #
def load_fade(calendar: list) -> pd.DataFrame:
    f = pd.read_csv(FADE)
    f["session"] = pd.to_datetime(f["session"]).dt.date
    f = f[(f.session >= MONTH[0]) & (f.session <= MONTH[1])].copy()
    f["book"] = "fade"
    f["entry_date"] = f["exit_date"] = f["session"]
    f["entry_px"] = f["price"].astype(float)
    f["gross_pct"] = f["pnl"].astype(float)
    f["cost_bps"] = COST_BPS
    f["net_pct"] = f["gross_pct"] - COST_BPS / 100
    f["exit_px"] = np.where(f.side == "LONG",
                            f.entry_px * (1 + f.gross_pct / 100),
                            f.entry_px * (1 - f.gross_pct / 100))
    f["entry_time"], f["exit_time"] = "09:35", "15:55"
    f["reason"] = "close"
    f["held"], f["hold"] = 1, 1
    f["gap"] = f["gap_pct"]
    return f


def load_burst(calendar: list) -> pd.DataFrame:
    b = pd.read_csv(BURST)
    for c in ("signal_date", "entry_date", "exit_date"):
        b[c] = pd.to_datetime(b[c]).dt.date
    b = b[(b.entry_date >= MONTH[0]) & (b.entry_date <= MONTH[1])].copy()
    idx = {d: i for i, d in enumerate(calendar)}
    b["book"] = "burst"
    b["net_pct"] = b["pnl"].astype(float)
    b["cost_bps"] = np.where(b.why == "time", COST_BPS, STOP_COST_BPS)
    b["gross_pct"] = b["net_pct"] + b["cost_bps"] / 100
    b["entry_px"] = b["entry_px"].astype(float)
    b["exit_px"] = b["entry_px"] * (1 + b["gross_pct"] / 100)
    b["side"] = "LONG"
    b["entry_time"], b["exit_time"] = "next open", "close"
    b["held"] = [idx[e2] - idx[e1] + 1 if e1 in idx and e2 in idx else 0
                 for e1, e2 in zip(b.entry_date, b.exit_date)]
    b["hold"] = b["hold"].astype(int)
    b["gap"] = np.nan
    return b


def attach_usd(df: pd.DataFrame) -> pd.DataFrame:
    df["net_usd"] = df["net_pct"] / 100 * NOTIONAL
    df["cost_usd"] = df["cost_bps"] / 1e4 * NOTIONAL
    return df


# --------------------------------------------------------------------------- #
def px(v: float) -> str:
    if not np.isfinite(v):
        return "-"
    return f"{v:,.3f}" if v < 10 else f"{v:,.2f}"


def pct(v: float, digits: int = 2) -> str:
    return f"{v:+.{digits}f}%"


def usd(v: float) -> str:
    return f"{v:+,.0f}"


def cls(v: float) -> str:
    return "up" if v > 0 else ("down" if v < 0 else "flat")


def fade_row(r) -> str:
    held = "same day"
    return f"""<tr>
      <td class="sym">{r.symbol}</td>
      <td><span class="side {r.side.lower()}">{r.side}</span></td>
      <td class="num">{px(r.entry_px)}</td>
      <td class="num">{px(r.exit_px)}</td>
      <td class="num {cls(r.gross_pct)}">{pct(r.gross_pct)}</td>
      <td class="num muted">{r.cost_bps:.0f} bp</td>
      <td class="num {cls(r.net_pct)}">{pct(r.net_pct)}</td>
      <td class="num {cls(r.net_usd)}">{usd(r.net_usd)}</td>
    </tr>"""


def burst_row(r) -> str:
    held = (f"{r.held}/{r.hold}" if r.held >= r.hold
            else f"{r.held}/{r.hold} <span class='flag'>open</span>")
    why = {"time": "time exit", "stop": "stop", "gap_stop": "gap stop"}.get(r.why, r.why)
    return f"""<tr>
      <td class="sym">{r.symbol}</td>
      <td class="num">{px(r.entry_px)}</td>
      <td class="num">{px(r.exit_px)}</td>
      <td class="num muted">{held}<span class="why">{why}</span></td>
      <td class="num {cls(r.gross_pct)}">{pct(r.gross_pct)}</td>
      <td class="num muted">{r.cost_bps:.0f} bp</td>
      <td class="num {cls(r.net_pct)}">{pct(r.net_pct)}</td>
      <td class="num {cls(r.net_usd)}">{usd(r.net_usd)}</td>
    </tr>"""


def table(head: str, rows: list, total: float, empty: str) -> str:
    if not rows:
        return (f"<div class='book'><h3>{head}</h3>"
                f"<p class='none'>{empty}</p></div>")
    body = "".join(rows)
    return f"""<div class="book"><h3>{head}</h3>
      <table><thead><tr>
        <th>Symbol</th><th>{'Side' if 'Fade' in head else 'Entry'}</th>
        <th>Entry</th><th>Exit</th><th>Gross</th><th>Cost</th><th>Net</th><th>Net $</th>
      </tr></thead><tbody>{body}</tbody>
      <tfoot><tr><td colspan="7">day total</td>
        <td class="num {cls(total)}">{usd(total)}</td></tr></tfoot></table></div>"""


def day_label(d: date) -> str:
    return f"{DOW[d.weekday()]} {d.day} {MON[d.month - 1]} {d.year}"


# --------------------------------------------------------------------------- #
def build():
    fade = pd.read_csv(FADE)
    fade["session"] = pd.to_datetime(fade["session"]).dt.date
    calendar = sorted(fade.session.unique())
    last_data = calendar[-1]
    f = load_fade(calendar)
    b = load_burst(calendar)
    f, b = attach_usd(f), attach_usd(b)

    days = sorted({d for d in list(f.session) + list(b.entry_date)
                   if MONTH[0] <= d <= MONTH[1]})
    cum_f = cum_b = 0.0
    cards, txt = [], []
    txt.append("November 2026 - fade vs burst, per session")
    txt.append(f"costs: {COST_BPS:.0f} bps round trip ({STOP_COST_BPS:.0f} bps when a stop"
               f" fills), $10,000 per trade; data ends {last_data}")
    txt.append("")

    for d in days:
        fd = f[f.session == d].sort_values("net_usd", ascending=False)
        bd = b[b.entry_date == d].sort_values("net_usd", ascending=False)
        tf, tb = float(fd.net_usd.sum()), float(bd.net_usd.sum())
        cum_f, cum_b = cum_f + tf, cum_b + tb

        carried = b[(b.entry_date < d) & (b.exit_date >= d)]
        carry_txt = (f"{len(carried)} carried in: "
                     + ", ".join(carried.symbol.head(10))
                     + (" ..." if len(carried) > 10 else "")) if len(carried) else "no positions carried in"

        cards.append(f"""<section class="day">
      <div class="dayhead">
        <h2>{day_label(d)}<span class="sess">session {days.index(d) + 1}/{len(days)}</span></h2>
        <div class="badges">
          <span class="badge">fade {len(fd)} · <b class="{cls(tf)}">{usd(tf)}</b></span>
          <span class="badge">burst {len(bd)} · <b class="{cls(tb)}">{usd(tb)}</b></span>
        </div>
      </div>
      <p class="carry">{carry_txt}</p>
      <div class="grid">
        {table(f"Fade · 09:35 → close · {len(fd)} trades", [fade_row(r) for r in fd.itertuples()], tf, "no fade candidates this session")}
        {table(f"Burst · next open → 5 sessions · {len(bd)} entries", [burst_row(r) for r in bd.itertuples()], tb, "no burst signals this session")}
      </div>
      <p class="cum">cumulative · fade <b class="{cls(cum_f)}">{usd(cum_f)}</b>
         · burst <b class="{cls(cum_b)}">{usd(cum_b)}</b></p>
    </section>""")

        txt.append(f"{day_label(d)}   ({len(carried)} burst positions carried in)")
        txt.append(f"  FADE  {len(fd):>2d} trades  day {usd(tf):>8s}  cumulative {usd(cum_f):>9s}")
        for r in fd.itertuples():
            txt.append(f"    {r.symbol:<6} {r.side:<5} entry {px(r.entry_px):>9s} "
                       f"exit {px(r.exit_px):>9s}  gross {pct(r.gross_pct):>7s} "
                       f"cost {r.cost_bps:.0f}bp  net {pct(r.net_pct):>7s}  {usd(r.net_usd):>7s}")
        txt.append(f"  BURST {len(bd):>2d} entries day {usd(tb):>8s}  cumulative {usd(cum_b):>9s}")
        for r in bd.itertuples():
            txt.append(f"    {r.symbol:<6} LONG  entry {px(r.entry_px):>9s} "
                       f"exit {px(r.exit_px):>9s}  {r.held}/{r.hold} {r.why:<8s} "
                       f"gross {pct(r.gross_pct):>7s} net {pct(r.net_pct):>7s}  {usd(r.net_usd):>7s}")
        txt.append("")

    txt.append(f"november total: fade {usd(f.net_usd.sum())} on {len(f)} trades, "
               f"burst {usd(b.net_usd.sum())} on {len(b)} trades")
    txt.append(f"cumulative after {len(days)} sessions: fade {usd(cum_f)}, burst {usd(cum_b)}")

    flat = pd.concat([f, b], ignore_index=True)
    cols = ["book", "entry_date", "exit_date", "symbol", "side", "entry_px", "exit_px",
            "entry_time", "exit_time", "held", "hold", "reason", "gross_pct",
            "cost_bps", "net_pct", "net_usd", "gap"]
    flat[cols].sort_values(["entry_date", "book", "net_usd"],
                           ascending=[True, True, False]).to_csv(OUT_CSV, index=False)

    total_f, total_b = float(f.net_usd.sum()), float(b.net_usd.sum())
    win_f = 100 * (f.net_pct > 0).mean() if len(f) else 0
    win_b = 100 * (b.net_pct > 0).mean() if len(b) else 0
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>November 2026 - fade vs burst</title>
<style>
  :root {{ --bg:#0f1115; --card:#171a21; --line:#242a35; --ink:#e7eaf0;
           --muted:#8b93a7; --up:#3ddc97; --down:#ff6b6b; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--ink);
          font:14px/1.45 ui-sans-serif,-apple-system,"Segoe UI",Roboto,sans-serif; }}
  header {{ padding:28px 26px 10px; max-width:1400px; margin:0 auto; }}
  h1 {{ font-size:22px; margin:0 0 6px; letter-spacing:-.2px; }}
  .sub {{ color:var(--muted); max-width:900px; margin:0 0 18px; }}
  .stats {{ display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:12px;
            margin-bottom:8px; }}
  .stat {{ background:var(--card); border:1px solid var(--line); border-radius:10px;
           padding:12px 14px; }}
  .stat .k {{ color:var(--muted); font-size:11px; text-transform:uppercase;
              letter-spacing:.6px; }}
  .stat .v {{ font-size:19px; font-variant-numeric:tabular-nums; margin-top:3px; }}
  main {{ max-width:1400px; margin:0 auto; padding:14px 26px 40px; }}
  .day {{ background:var(--card); border:1px solid var(--line); border-radius:12px;
          padding:16px 18px 12px; margin-bottom:18px; }}
  .dayhead {{ display:flex; justify-content:space-between; align-items:baseline;
              gap:12px; flex-wrap:wrap; }}
  h2 {{ font-size:16px; margin:0; }}
  .sess {{ color:var(--muted); font-size:11px; font-weight:400; margin-left:10px; }}
  .badges {{ display:flex; gap:8px; flex-wrap:wrap; }}
  .badge {{ border:1px solid var(--line); border-radius:999px; padding:3px 10px;
            font-size:12px; color:var(--muted); font-variant-numeric:tabular-nums; }}
  .badge b {{ color:var(--ink); }}
  .carry {{ color:var(--muted); font-size:11.5px; margin:6px 0 12px; }}
  .grid {{ display:grid; grid-template-columns:1fr 1fr; gap:16px; }}
  .book h3 {{ font-size:12px; text-transform:uppercase; letter-spacing:.6px;
              color:var(--muted); margin:0 0 8px; font-weight:600; }}
  table {{ width:100%; border-collapse:collapse;
           font-variant-numeric:tabular-nums; }}
  th {{ text-align:right; font-size:10.5px; text-transform:uppercase;
        letter-spacing:.5px; color:var(--muted); font-weight:600;
        padding:0 6px 6px; border-bottom:1px solid var(--line); }}
  th:first-child, td:first-child {{ text-align:left; }}
  td {{ padding:5px 6px; border-bottom:1px solid #1c212b; }}
  tbody tr:last-child td {{ border-bottom:none; }}
  .num {{ text-align:right; white-space:nowrap; }}
  .sym {{ font-weight:600; }}
  .muted {{ color:var(--muted); }}
  .up {{ color:var(--up); }}
  .down {{ color:var(--down); }}
  .flat {{ color:var(--muted); }}
  .side {{ font-size:10px; padding:1px 6px; border-radius:4px;
           border:1px solid var(--line); }}
  .side.long {{ color:var(--up); }}
  .side.short {{ color:var(--down); }}
  .why {{ color:var(--muted); font-size:10px; margin-left:5px; }}
  .flag {{ color:#ffcf6b; font-size:10px; margin-left:4px; }}
  .none {{ color:var(--muted); font-size:12.5px; font-style:italic;
           padding:8px 0 14px; margin:0; }}
  tfoot td {{ border-top:1px solid var(--line); color:var(--muted);
              font-size:11.5px; padding-top:7px; }}
  .cum {{ color:var(--muted); font-size:11.5px; margin:10px 0 0; }}
  footer {{ max-width:1400px; margin:0 auto; padding:0 26px 40px;
            color:var(--muted); font-size:11.5px; }}
  footer p {{ margin:4px 0; }}
  @media (max-width:980px) {{
    .grid {{ grid-template-columns:1fr; }}
    .stats {{ grid-template-columns:repeat(2,minmax(0,1fr)); }}
  }}
</style></head><body>
<header>
  <h1>November 2026 &mdash; two books, day by day</h1>
  <p class="sub">Every November session the books cover. <b>Fade</b>: gap of 3% or more,
  position against the gap, entered at the 09:35 close, exited at the close.
  <b>Burst</b>: the quoted system's young-TI65 + 4% breakout, entered at the next
  open, held 5 sessions with a 5% stop. $10,000 per trade, {COST_BPS:.0f} bps round-trip
  cost ({STOP_COST_BPS:.0f} bps when a stop fills). Data ends {last_data}; later
  November sessions are not in the dataset.</p>
  <div class="stats">
    <div class="stat"><div class="k">fade net, November</div>
      <div class="v {cls(total_f)}">{usd(total_f)}</div>
      <div class="k">{len(f)} trades &middot; {win_f:.0f}% win</div></div>
    <div class="stat"><div class="k">burst net, November</div>
      <div class="v {cls(total_b)}">{usd(total_b)}</div>
      <div class="k">{len(b)} entries &middot; {win_b:.0f}% win</div></div>
    <div class="stat"><div class="k">sessions covered</div>
      <div class="v">{len(days)}</div>
      <div class="k">{days[0].day} &ndash; {days[-1].day} Nov 2026</div></div>
    <div class="stat"><div class="k">per $10k position</div>
      <div class="v">{usd(total_f / max(len(f), 1))} <span class="muted">fade</span></div>
      <div class="k">{usd(total_b / max(len(b), 1))} burst per trade</div></div>
  </div>
</header>
<main>
{''.join(cards)}
</main>
<footer>
  <p><b>Cost model.</b> Entry and exit each pay 8 bps of slippage plus 1 bp of
  commission; a trade that exits through a stop pays a further 10 bps for the fill
  below the level. The fade's book P&amp;L is gross, so the fade rows subtract the
  18 bps here; the burst book already carries its costs, and its gross move is
  recovered from the exit reason.</p>
  <p><b>Prices.</b> Fade entry is the 09:30&ndash;09:35 bar close; its exit is the
  last bar's close. Burst entry is the next session's open; its exit is the close of
  the holding session, or the stop level when the stop fills (the open, if the
  session gapped through it). Rows marked <span class="flag">open</span> had not
  finished their 5-session hold when the data ends and are valued at that session's
  close.</p>
  <p>Flat $10,000 per trade, no compounding, no position sizing, one trade per
  signal. Symbols are today's S&amp;P 500 members, so the long book's numbers are
  flattered by survivorship. Generated by <code>november_panels.py</code>.</p>
</footer>
</body></html>"""
    OUT_HTML.write_text(html)
    OUT_TXT.write_text("\n".join(txt) + "\n")
    print("\n".join(txt))
    print(f"\nwrote {OUT_HTML.name}, {OUT_CSV.name}, {OUT_TXT.name}")
    print(f"checks: {len(f)} fade + {len(b)} burst rows, "
          f"exit prices positive on {int((flat.exit_px > 0).sum())}/{len(flat)} rows")
    return 0


if __name__ == "__main__":
    sys.exit(build())

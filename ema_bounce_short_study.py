#!/usr/bin/env python3
"""Shorting gap-ups that bounce into a declining 9 or 21 EMA.

PRE-REGISTERED in docs/PREREG_EMA_BOUNCE_SHORT.md before the first run
(2026-12-28). Do not move the rule, sample, cost or decision labels after a
result is seen. This file changes no old book, cache, log, result or ledger.

Simple mechanical version of Martin Luk's short pullback rule on daily EMAs
and 5-minute bars: a broken-down stock (prior close below EMA50) gaps up into a
declining 9 or 21 EMA, touches it intraday, then a 5-minute bar closes back
below the level. Short the next bar's open, stop at the high of the day so far,
cover at the session close if not stopped. One trade per symbol-session per
cell; existing fade-book symbol-sessions are excluded.

Primary scope: gap-up >= 3% (the fade book's gap floor), two cells (9 and 21
EMA), mean net return at 18 bps with a session-clustered bootstrap, 10,000
draws, seed 20261228. Each cell needs a 97.5% interval lower bound > 0
(Bonferroni for two tests). ADDS if at least one cell passes; otherwise NO ADD.
Secondaries, no verdict: all gap-ups > 0%, 2.86 bps cost floor, short-SPY
benchmark, combined-book effect, and descriptive counts.

    python3 ema_bounce_short_study.py
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE = DATA / "cache"
FWD = DATA / "cache_fwd"
EXT = DATA / "cache_ext"
UNIVERSE_CSV = DATA / "sp500_symbols.csv"
BOOK = DATA / "fade_book_ext.csv"
OUT = DATA / "ema_bounce_short_study.txt"
TRADES_OUT = DATA / "ema_bounce_short_trades.csv"

START = pd.Timestamp("2026-05-04")
END = pd.Timestamp("2026-11-24")
LAST_CACHE_DATE = pd.Timestamp("2026-11-02")
TAIL_SPLITS = {"SNDK": (pd.Timestamp("2026-11-20"), 9.5)}
SPANS = (9, 21)
MIN_GAP = 3.0
COST = 0.18                 # 18 bps round trip, in percent
COST_FLOOR = 0.0286         # 2.86 bps round trip, in percent
STOP_SLIP = 0.10            # extra 10 bps on a stop fill, in percent
SEED = 20261228
DRAWS = 10_000
NY = ZoneInfo("America/New_York")


def read_daily(folder: Path, symbol: str) -> pd.DataFrame | None:
    path = folder / f"1d_{symbol}.json"
    if not path.exists():
        return None
    j = json.loads(path.read_text(encoding="utf-8"))
    if not j.get("t"):
        return None
    idx = pd.to_datetime(j["t"], unit="s").normalize()
    df = pd.DataFrame({k: j[k] for k in ("o", "h", "l", "c")}, index=idx)
    return df[~df.index.duplicated(keep="last")]


def snapshot_symbols() -> list[str]:
    with UNIVERSE_CSV.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    return [r[0].strip() for r in rows[1:] if r and r[0].strip()]


def load_daily_panel() -> tuple[pd.DatetimeIndex, list[str],
                                pd.DataFrame, pd.DataFrame, pd.DataFrame,
                                pd.DataFrame]:
    """Daily OHLC panel through END, with the frozen paper_engine adaptation."""
    names = snapshot_symbols()
    all_names = names + ["SPY"]
    spy_c = read_daily(CACHE, "SPY")
    spy_f = read_daily(FWD, "SPY")
    if spy_c is None or spy_f is None:
        raise FileNotFoundError("SPY daily cache is missing")
    cache_cal = spy_c.index
    cal = spy_f.index[spy_f.index <= END]
    if not cache_cal.isin(cal).all():
        raise ValueError("data/cache dates are not a subset of data/cache_fwd dates")
    fields: dict[str, dict[str, pd.Series]] = {k: {} for k in "ohlc"}
    missing: list[str] = []
    for sym in all_names:
        base = read_daily(CACHE, sym)
        fwd = read_daily(FWD, sym)
        if base is None or fwd is None:
            missing.append(sym)
            continue
        base = base.reindex(cache_cal)
        fwd = fwd.reindex(cal)
        overlap = cache_cal[
            (cache_cal <= LAST_CACHE_DATE)
            & base["c"].notna().to_numpy()
            & fwd["c"].reindex(cache_cal).notna().to_numpy()
        ]
        if overlap.empty:
            missing.append(sym)
            continue
        last_sym = overlap.max()
        scale = float(base.loc[last_sym, "c"] / fwd.loc[last_sym, "c"])
        tail = fwd.index > last_sym
        for col in "ohlc":
            b = base.loc[base.index <= last_sym, col]
            t = fwd.loc[tail, col] * scale
            fields[col][sym] = pd.concat([b, t]).reindex(cal)
    if missing:
        raise ValueError(f"daily files missing for: {', '.join(missing)}")
    frames = {
        col: pd.DataFrame(fields[col]).reindex(index=cal, columns=all_names)
        for col in "ohlc"
    }
    if "SNDK" in all_names:
        split_date, factor = TAIL_SPLITS["SNDK"]
        pre = cal < split_date
        for col in "ohlc":
            frames[col].loc[pre, "SNDK"] = frames[col].loc[pre, "SNDK"] / factor
    return cal, names, frames["o"], frames["h"], frames["l"], frames["c"]


def load_5m(symbol: str) -> pd.DataFrame | None:
    path = EXT / f"5m_{symbol.replace('^', '_')}.json"
    if not path.exists():
        return None
    j = json.loads(path.read_text(encoding="utf-8"))
    if not j.get("t"):
        return None
    ts = np.asarray(j["t"], dtype=float)
    unit = "s" if float(ts.max()) < 1e11 else "ms"
    # Labelled parser fault (2026-12-28): the first run called .dt on a
    # DatetimeIndex in this loader. Wrap it as a Series; rule unchanged.
    # First-run log: logs/ema_bounce_short_20261228_firstrun.log.
    t = pd.Series(pd.to_datetime(ts, unit=unit, utc=True).tz_convert(NY))
    df = pd.DataFrame({"t": t, "o": j["o"], "h": j["h"], "l": j["l"],
                       "c": j["c"]}).dropna()
    df = df.sort_values("t").reset_index(drop=True)
    df["day"] = df.t.dt.date
    df["clock"] = df.t.dt.strftime("%H:%M")
    return df


def cluster_boot(vals: pd.Series, groups: pd.Series, draws: int = DRAWS,
                 seed: int = SEED) -> dict:
    """Mean with 95% and 97.5% bootstrap intervals, resampling sessions."""
    v = np.asarray(vals, dtype=float)
    g = np.asarray(groups)
    ok = np.isfinite(v)
    v, g = v[ok], g[ok]
    if len(v) == 0:
        return {"point": float("nan"), "lo95": float("nan"),
                "hi95": float("nan"), "lo975": float("nan"),
                "hi975": float("nan")}
    uniq, inv = np.unique(g, return_inverse=True)
    sums = np.bincount(inv, weights=v)
    cnts = np.bincount(inv)
    point = float(sums.sum() / cnts.sum())
    rng = np.random.default_rng(seed)
    out = np.empty(draws)
    k = len(uniq)
    for i in range(draws):
        pick = rng.integers(0, k, k)
        out[i] = sums[pick].sum() / cnts[pick].sum()
    p = np.percentile(out, [1.25, 2.5, 97.5, 98.75])
    return {"point": point, "lo95": float(p[1]), "hi95": float(p[2]),
            "lo975": float(p[0]), "hi975": float(p[3])}


def simulate(dates: pd.DatetimeIndex, names: list[str],
             O: pd.DataFrame, H: pd.DataFrame, L: pd.DataFrame,
             C: pd.DataFrame, spy_map: dict, book_pairs: set[tuple[str, str]],
             counts: Counter) -> pd.DataFrame:
    sessions = [d for d in dates if START <= d <= END]
    date_pos = {d: i for i, d in enumerate(dates)}
    rows: list[dict] = []

    for sym in names:
        close_series = C[sym]
        c_s = close_series.to_numpy(float)
        o_s = O[sym].to_numpy(float)
        if not np.isfinite(c_s).any():
            counts["missing_daily_names"] += 1
            continue
        e50 = close_series.ewm(span=50, adjust=False, min_periods=50
                               ).mean().to_numpy(float)
        emas = {span: close_series.ewm(span=span, adjust=False, min_periods=span
                                       ).mean().to_numpy(float)
                for span in SPANS}
        m5 = load_5m(sym)
        if m5 is None:
            counts["missing_5m_names"] += 1
            continue
        by_day = {d: g.reset_index(drop=True) for d, g in m5.groupby("day")}

        for day_ts in sessions:
            day = day_ts.date()
            g = by_day.get(day)
            if g is None:
                counts["no_5m_session"] += 1
                continue
            if (len(g) < 2 or g.clock.iloc[0] != "09:30"
                    or g.clock.iloc[-1] != "15:55"):
                counts["incomplete_5m_session"] += 1
                continue
            pos = date_pos[day_ts]
            if pos < 60:
                counts["warmup"] += 1
                continue
            adj_open = float(o_s[pos])
            pc = float(c_s[pos - 1])
            if not (np.isfinite(adj_open) and np.isfinite(pc) and adj_open > 0):
                counts["missing_daily"] += 1
                continue
            raw_open = float(g.o.iloc[0])
            if not (np.isfinite(raw_open) and raw_open > 0):
                counts["bad_open"] += 1
                continue
            k = adj_open / raw_open
            bo = g.o.to_numpy(float) * k
            bh = g.h.to_numpy(float) * k
            bc = g.c.to_numpy(float) * k
            gap_pct = (adj_open / pc - 1.0) * 100.0
            if not (gap_pct > 0.0):
                continue
            day_str = str(day)

            for span in SPANS:
                level = float(emas[span][pos - 1])
                level5 = float(emas[span][pos - 6])
                lvl50 = float(e50[pos - 1])
                if not np.isfinite([pc, level, level5, lvl50]).all():
                    continue
                if not (pc < lvl50 and level < level5):
                    continue
                if not (adj_open < level):
                    continue
                touch = None
                for i in range(len(bh)):
                    if bh[i] >= level:
                        touch = i
                        break
                if touch is None:
                    continue
                trig = None
                for i in range(touch, len(bc)):
                    if bc[i] < level:
                        trig = i
                        break
                if trig is None or trig + 1 >= len(bc):
                    continue

                if (sym, day_str) in book_pairs:
                    counts[f"excluded_book_{span}"] += 1
                    if gap_pct >= MIN_GAP:
                        counts[f"excluded_book_ge3_{span}"] += 1
                    continue

                e = trig + 1
                entry = float(bo[e])
                stop = float(bh[:trig + 1].max())
                if not (np.isfinite(entry) and np.isfinite(stop)) or entry >= stop:
                    counts[f"skip_entry_{span}"] += 1
                    if gap_pct >= MIN_GAP:
                        counts[f"skip_entry_ge3_{span}"] += 1
                    continue

                exit_idx = None
                exit_px = float("nan")
                reason = None
                for x in range(e, len(bc)):
                    if bo[x] >= stop:
                        exit_idx, exit_px, reason = x, float(bo[x]), "stop"
                        break
                    if bh[x] >= stop:
                        exit_idx, exit_px, reason = x, float(stop), "stop"
                        break
                if exit_idx is None:
                    exit_idx, exit_px, reason = len(bc) - 1, float(bc[-1]), "close"

                gross = (entry - exit_px) / entry * 100.0
                stop_extra = STOP_SLIP if reason == "stop" else 0.0
                net = gross - COST - stop_extra
                net_floor = gross - COST_FLOOR - stop_extra

                entry_ts = g.t.iloc[e]
                exit_ts = g.t.iloc[exit_idx]
                spy_short = float("nan")
                sm = spy_map.get(day)
                if sm is not None and entry_ts in sm and exit_ts in sm:
                    sp_o, _ = sm[entry_ts]
                    _, sp_c = sm[exit_ts]
                    if np.isfinite(sp_o) and sp_o > 0 and np.isfinite(sp_c):
                        spy_short = (sp_o - sp_c) / sp_o * 100.0 - COST
                excess = net - spy_short

                rows.append({
                    "span": span,
                    "symbol": sym,
                    "session": day_str,
                    "gap_pct": gap_pct,
                    "gap_ge_3": bool(gap_pct >= MIN_GAP),
                    "prior_close": pc,
                    "level": level,
                    "trigger_time": g.t.iloc[trig].strftime("%H:%M"),
                    "entry_time": entry_ts.strftime("%H:%M"),
                    "exit_time": exit_ts.strftime("%H:%M"),
                    "entry": entry,
                    "stop": stop,
                    "exit": exit_px,
                    "reason": reason,
                    "bars_held": int(exit_idx - e + 1),
                    "gross_pct": float(gross),
                    "net_pct": float(net),
                    "net_floor_pct": float(net_floor),
                    "spy_short_net_pct": float(spy_short),
                    "excess_pct": float(excess),
                })
                counts[f"trades_{span}"] += 1
                if gap_pct >= MIN_GAP:
                    counts[f"trades_ge3_{span}"] += 1

    df = pd.DataFrame(rows)
    if not df.empty:
        df = df.sort_values(["session", "symbol", "span"]).reset_index(drop=True)
    return df


def stats(trades: pd.DataFrame) -> dict:
    if trades.empty:
        return {"n": 0, "sessions": 0}
    b = cluster_boot(trades.net_pct, trades.session)
    fl = cluster_boot(trades.net_floor_pct, trades.session)
    ex = cluster_boot(trades.excess_pct, trades.session)
    gains = trades.net_pct[trades.net_pct > 0].sum()
    losses = -trades.net_pct[trades.net_pct < 0].sum()
    return {
        "n": len(trades),
        "sessions": trades.session.nunique(),
        "mean": b["point"], "lo95": b["lo95"], "hi95": b["hi95"],
        "lo975": b["lo975"], "hi975": b["hi975"],
        "floor_mean": fl["point"], "floor_lo": fl["lo95"], "floor_hi": fl["hi95"],
        "excess_mean": ex["point"], "excess_lo": ex["lo95"],
        "excess_hi": ex["hi95"],
        "win": 100.0 * (trades.net_pct > 0).mean(),
        "median": float(trades.net_pct.median()),
        "pf": float(gains / losses) if losses > 0 else float("inf"),
        "stop": 100.0 * (trades.reason == "stop").mean(),
        "mean_bars": float(trades.bars_held.mean()),
        "median_bars": float(trades.bars_held.median()),
        "total": float(trades.net_pct.sum()),
    }


def fmt_row(label: str, s: dict) -> str:
    if s["n"] == 0:
        return f"  {label:26s} n=0"
    return (f"  {label:26s} n={s['n']:4d} sess={s['sessions']:3d} "
            f"net {s['mean']:+.3f}% 95% [{s['lo95']:+.3f}, {s['hi95']:+.3f}] "
            f"97.5% [{s['lo975']:+.3f}, {s['hi975']:+.3f}] "
            f"win {s['win']:4.1f}% med {s['median']:+.2f}% PF {s['pf']:.2f}")


def combined_book(trades: pd.DataFrame, book: pd.DataFrame,
                  all_days: list[str], label: str) -> list[str]:
    """Equal $10k notional per trade; fade net = pnl - 18 bps."""
    out: list[str] = []
    b = book.copy()
    b["net_pct"] = b["pnl"] - COST
    b["usd"] = b["net_pct"] * 100.0
    book_daily = b.groupby("session")["usd"].sum().reindex(all_days, fill_value=0.0)
    new_daily = (trades.groupby("session")["net_pct"].sum() * 100.0
                 ).reindex(all_days, fill_value=0.0) if len(trades) else pd.Series(0.0, index=all_days)
    comb = book_daily + new_daily
    both_active = sorted(set(trades.session) & set(b.session))
    corr = float("nan")
    if len(both_active) >= 3:
        x = new_daily.loc[both_active]
        y = book_daily.loc[both_active]
        if x.std() > 0 and y.std() > 0:
            corr = float(x.corr(y))
    book_sessions = sorted(b.session.unique())
    out.append(f"  {label}:")
    out.append(f"    new trades n={len(trades)} | active sessions "
               f"{trades.session.nunique() if len(trades) else 0} | "
               f"new trades per active session "
               f"{len(trades) / max(trades.session.nunique(), 1):.2f}")
    out.append(f"    all {len(all_days)} sessions: fade ${book_daily.sum():+,.0f} "
               f"(mean ${book_daily.mean():+,.0f}/day) | new "
               f"${new_daily.sum():+,.0f} (mean ${new_daily.mean():+,.0f}/day) | "
               f"combined ${comb.sum():+,.0f} "
               f"(mean ${comb.mean():+,.0f}/day)")
    out.append(f"    combined positive days {int((comb > 0).sum())}/{len(comb)} | "
               f"worst day ${comb.min():+,.0f} | best day ${comb.max():+,.0f}")
    out.append(f"    {len(book_sessions)} fade-book sessions: fade "
               f"${book_daily.loc[book_sessions].sum():+,.0f} | new "
               f"${new_daily.loc[book_sessions].sum():+,.0f} | combined "
               f"${comb.loc[book_sessions].sum():+,.0f}")
    out.append(f"    shared active sessions {len(both_active)} | daily dollar "
               f"corr (new vs fade) {corr:+.2f}" if np.isfinite(corr)
               else f"    shared active sessions {len(both_active)} | daily dollar "
               f"corr (new vs fade) n/a")
    return out


def main() -> int:
    lines: list[str] = []

    def say(line: str = "") -> None:
        lines.append(line)
        print(line, flush=True)

    dates, names, O, H, L, C = load_daily_panel()
    sessions_ts = [d for d in dates if START <= d <= END]
    all_days = [str(d.date()) for d in sessions_ts]
    book = pd.read_csv(BOOK)
    book_pairs = set(zip(book.symbol.astype(str), book.session.astype(str)))

    spy5 = load_5m("SPY")
    if spy5 is None:
        raise FileNotFoundError("SPY 5-minute cache is missing")
    spy_map: dict = {}
    for d, g in spy5.groupby("day"):
        spy_map[d] = {ts: (float(o), float(c))
                      for ts, o, c in zip(g.t, g.o, g.c)}
    spy_sessions = set(spy5.day.unique())
    missing_spy = set(d.date() for d in sessions_ts) - spy_sessions
    if missing_spy:
        raise ValueError(f"SPY 5-minute missing sessions: {sorted(missing_spy)[:5]}")

    missing_5m = [s for s in names if not (EXT / f"5m_{s}.json").exists()]
    usable = [s for s in names if s not in missing_5m]

    say("Shorting gap-ups that bounce into a declining 9 or 21 EMA")
    say("=" * 78)
    say("PRE-REGISTERED in docs/PREREG_EMA_BOUNCE_SHORT.md before the first run.")
    say("No threshold or label is moved after the result is seen.")
    say("")
    say(f"sample: {len(all_days)} sessions, {all_days[0]} .. {all_days[-1]}")
    say(f"universe: {len(names)} S&P names; {len(usable)} with a 5-minute cache; "
        f"missing: {', '.join(missing_5m) if missing_5m else 'none'}")
    say(f"existing fade book: {len(book)} trades, {book.session.nunique()} sessions")
    say(f"cost {COST * 100:g} bps round trip, stop slip {STOP_SLIP * 100:g} bps, "
        f"floor {COST_FLOOR * 100:g} bps; seed {SEED}, {DRAWS} draws")
    say("daily EMAs from data/cache + data/cache_fwd; 5m bars scaled to the "
        "daily open of the same session")
    say("")

    counts: Counter = Counter()
    trades = simulate(dates, usable, O, H, L, C, spy_map, book_pairs, counts)
    say("Data and signal counts")
    say(f"  skipped incomplete 5m sessions: {counts['incomplete_5m_session']} | "
        f"missing daily: {counts['missing_daily']} | no 5m session: "
        f"{counts['no_5m_session']} | warm-up: {counts['warmup']}")
    say(f"  excluded (already in fade book): 9 EMA {counts['excluded_book_9']} "
        f"(gap>=3%: {counts['excluded_book_ge3_9']}); 21 EMA "
        f"{counts['excluded_book_21']} (gap>=3%: {counts['excluded_book_ge3_21']})")
    say(f"  skipped entry/stop already breached: 9 EMA {counts['skip_entry_9']} "
        f"(gap>=3%: {counts['skip_entry_ge3_9']}); 21 EMA {counts['skip_entry_21']} "
        f"(gap>=3%: {counts['skip_entry_ge3_21']})")
    if trades.empty:
        say("No new trades: no verdict.")
        OUT.write_text("\n".join(lines) + "\n")
        return 1
    say("")

    results: dict[tuple[int, bool], dict] = {}
    for span in SPANS:
        for ge3 in (True, False):
            sub = trades[(trades.span == span) & (trades.gap_ge_3 == ge3)]
            results[(span, ge3)] = stats(sub)

    say("PRIMARY (gap-up >= 3%, same gap floor as the fade book; existing "
        "fade-book pairs excluded)")
    for span in SPANS:
        say(fmt_row(f"declining {span} EMA", results[(span, True)]))
    primary_span = [span for span in SPANS
                    if results[(span, True)]["n"] > 0
                    and results[(span, True)]["mean"] > 0
                    and results[(span, True)]["lo975"] > 0]
    if primary_span:
        verdict = ("ADDS (in-sample): declining "
                   + " and ".join(str(s) for s in primary_span)
                   + " EMA cell clears the 97.5% lower bound")
    else:
        verdict = "NO ADD (in-sample): no cell clears mean > 0 with 97.5% lower bound > 0"
    say(f"VERDICT: {verdict}")
    for span in SPANS:
        s = results[(span, True)]
        if s["n"] and s["mean"] > 0 and s["lo95"] > 0 and s["lo975"] <= 0:
            say(f"  note: declining {span} EMA clears the 95% bound but not the "
                f"two-test 97.5% bound; not established.")
    say("")

    # Labelled post-run correction (2026-12-29): the initial run printed the
    # rows with gap_ge_3 == False (gap < 3%) under "all gap-ups" in both the
    # secondary row and the broad combined-book block. The pre-registered
    # secondary is all gap-ups > 0%, so both now select every trade for the
    # span. Primary cells, rule and trade file are unchanged. Old output:
    # data/ema_bounce_short_study_20261228_initial.txt; old log:
    # logs/ema_bounce_short_20261228.log.
    all_gap = {span: stats(trades[trades.span == span]) for span in SPANS}
    say("SECONDARIES (pre-declared, no separate verdict)")
    say("  no gap floor (all gap-ups > 0%, same rule):")
    for span in SPANS:
        say(fmt_row(f"all gap-ups, {span} EMA", all_gap[span]))
    say("  primary cells at 2.86 bps cost floor and vs short SPY:")
    for span in SPANS:
        s = results[(span, True)]
        if s["n"] == 0:
            continue
        say(f"    {span:2d} EMA: floor net {s['floor_mean']:+.3f}% "
            f"[{s['floor_lo']:+.3f}, {s['floor_hi']:+.3f}] | short-SPY excess "
            f"{s['excess_mean']:+.3f}% [{s['excess_lo']:+.3f}, "
            f"{s['excess_hi']:+.3f}]")
    say("  exits and timing (primary cells):")
    for span in SPANS:
        s = results[(span, True)]
        if s["n"] == 0:
            continue
        g = trades[(trades.span == span) & trades.gap_ge_3]
        trig_min = g.trigger_time.str.slice(0, 2).astype(int) * 60 + \
            g.trigger_time.str.slice(3, 5).astype(int)
        med = int(trig_min.median())
        say(f"    {span:2d} EMA: stop {s['stop']:.1f}% | close exits "
            f"{100 - s['stop']:.1f}% | median trigger {med // 60:02d}:{med % 60:02d} "
            f"| median bars held {s['median_bars']:.0f} | mean bars "
            f"{s['mean_bars']:.1f} | sum net {s['total']:+.1f}pp")
    # overlap between the two primary cells
    c9 = trades[(trades.span == 9) & trades.gap_ge_3][["symbol", "session"]]
    c21 = trades[(trades.span == 21) & trades.gap_ge_3][["symbol", "session"]]
    overlap = c9.merge(c21, on=["symbol", "session"], how="inner")
    say(f"  primary cell symbol-session overlap (9 EMA and 21 EMA): {len(overlap)}")
    say("")

    say("COMBINED-BOOK EFFECT (primary scope; equal $10,000 notional per trade; "
        "fade net = pnl - 18 bps)")
    for span in SPANS:
        g = trades[(trades.span == span) & trades.gap_ge_3]
        for line in combined_book(g, book, all_days, f"declining {span} EMA"):
            say(line)
    say("  (broad all-gap scope, information only):")
    for span in SPANS:
        g = trades[trades.span == span]  # labelled correction 2026-12-29: was gap<3%
        for line in combined_book(g, book, all_days, f"all gap-ups, {span} EMA"):
            say(line)
    say("")

    say("Reading and limits")
    say("  * All 143 sessions are in-sample; no out-of-sample claim.")
    say("  * Daily EMAs and the gap use adjusted daily prices; 5-minute bars are")
    say("    scaled to the daily open of the same session.")
    say("  * Long-only market drift can make a short-only rule lose; the short-SPY")
    say("    line separates market direction from stock selection as far as this")
    say("    data allows. No borrow or short-locate cost is included.")
    say("  * Primary scope uses the fade book's 3% gap floor and excludes existing")
    say("    fade-book pairs. The all-gap version is a broader, separate rule.")
    say("  * The daily EMA and 5-minute entry are proxies for Luk's discretionary")
    say("    short pullback; sector weakness, VWAP, 50 EMA resistance, 1-minute")
    say("    breakdowns and scale-outs are not tested.")
    say("  * One pre-registered family with two cells. Owner decision #4 is open,")
    say("    so N=433 is unchanged and the trial ledger is not edited.")
    say("")

    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    trades.to_csv(TRADES_OUT, index=False)
    print(f"\n-> {OUT}")
    print(f"-> {TRADES_OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

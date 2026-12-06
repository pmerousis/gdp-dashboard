#!/usr/bin/env python3
"""Shared plumbing for the fade studies: bars, session slicing, exits, intervals.

The exit, stop, target and 1-minute studies each rebuilt these by hand and drifted
apart once -- one of them measured MFE/MAE from the bar after the entry while the
others included it. Everything they need lives here now, so a convention can only
change in one place:

  load_5m / load_1m     cached bars, seconds or milliseconds, New York time
  session               one session's bars, optionally from a clock time
  mfe_mae               signed excursions, with the entry-bar convention explicit
  clock_exit            exit at the close of the last bar before a clock time
  stop_exit             protective stop at a distance, optional clock exit
  target_exit           fixed profit limit or trailing exit, optional clock exit
  rolling_profit_factor profit factor of every trailing window, in log order
  clustered             mean and 95% interval resampling sessions, not trades

Every price series is 5-minute unless the caller says otherwise; the 1-minute
study passes its own cache directory and `bar_minutes=1`.

Nothing here decides a strategy, and nothing here owns a random seed: callers
pass their own `numpy.random.Generator` so each study's published intervals stay
reproducible.
"""
from __future__ import annotations

import json
from datetime import time as dtime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE_5M = DATA / "cache_ext"
CACHE_1M = DATA / "pm_1m"
BOOK = DATA / "fade_book_ext.csv"
NY = ZoneInfo("America/New_York")
COST_PCT = 0.18            # 18 bps round trip
STOP_SLIP = 0.10           # extra 10 bps when a stop fills
NOTIONAL = 10_000.0
DRAWS = 4000


# --------------------------------------------------------------------------- #
# Bars
# --------------------------------------------------------------------------- #
def _frame(rows) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    unit = "s" if float(df["t"].max()) < 1e11 else "ms"
    df["t"] = pd.to_datetime(df["t"], unit=unit, utc=True).dt.tz_convert(NY)
    return df.sort_values("t").reset_index(drop=True)


def _cached(path: Path) -> pd.DataFrame:
    d = json.loads(path.read_text())
    rows = d["bars"] if isinstance(d, dict) and "bars" in d else d
    return _frame(rows)


def load_5m(symbol: str) -> pd.DataFrame:
    """The 5-minute RTH cache fade_book_ext writes (columnar, epoch seconds)."""
    return _cached(CACHE_5M / f"5m_{symbol.replace('^', '_')}.json")


def load_1m(symbol: str) -> pd.DataFrame:
    """1-minute RTH bars from fade_1min_study.py's cache."""
    return _cached(CACHE_1M / f"{symbol.replace('^', '_')}.json")


def read_book(path: Path = BOOK) -> pd.DataFrame:
    """A trade book, session parsed to a date; the extended book by default."""
    b = pd.read_csv(path)
    b["session"] = pd.to_datetime(b.session).dt.date
    return b


def session(df: pd.DataFrame, day, start: dtime | None = None) -> pd.DataFrame:
    """One session's bars, optionally only those at or after `start`."""
    out = df[df.t.dt.date == day]
    if start is not None:
        out = out[out.t.dt.time >= start]
    return out.reset_index(drop=True)


# --------------------------------------------------------------------------- #
# Excursions
# --------------------------------------------------------------------------- #
def mfe_mae(day: pd.DataFrame, entry: float, sign: float,
            skip_first: bool = False, legacy_short: bool = False) -> dict:
    """Signed excursions from the entry price, favourable positive.

    `skip_first=False` includes the 09:35 bar, which is part of the trade; the
    exit study historically excluded it and keeps doing so on purpose.

    `legacy_short=True` reproduces the exit study's original short-side formula
    (`sign * (entry - low)`), which is not the favourable excursion. It is kept
    only so that study's published numbers stay unchanged; new work must leave
    it False.
    """
    bars = day.iloc[1:] if skip_first and len(day) > 1 else day
    if legacy_short and sign < 0:
        fav = sign * (entry - bars.l) / entry * 100
        adv = sign * (entry - bars.h) / entry * 100
    else:
        fav = ((bars.h / entry - 1) * 100 if sign > 0
               else (1 - bars.l / entry) * 100)
        adv = (-(1 - bars.l / entry) * 100 if sign > 0
               else -(bars.h / entry - 1) * 100)
    i_f = int(fav.to_numpy().argmax())
    return {"mfe": float(fav.iloc[i_f]), "mae": float(adv.min()),
            "t_mfe": bars.t.iloc[i_f], "t_mae": bars.t.iloc[int(adv.to_numpy().argmin())],
            "i_mfe": i_f, "i_mae": int(adv.to_numpy().argmin())}


# --------------------------------------------------------------------------- #
# Exits
# --------------------------------------------------------------------------- #
def clock_exit(day: pd.DataFrame, entry: float, sign: float,
               cutoff: dtime) -> float:
    """Gross % from exiting at the close of the last bar before `cutoff`."""
    sel = day[day.t.dt.time < cutoff]
    if sel.empty:
        return float("nan")
    return sign * (float(sel.c.iloc[-1]) / entry - 1) * 100


def stop_exit(day: pd.DataFrame, entry: float, sign: float,
              stop_pct: float | None, time_stop: dtime | None,
              close_px: float) -> tuple[float, str]:
    """Net % and reason for a protective stop, with an optional clock exit."""
    for b in day.itertuples():
        if stop_pct is not None:
            level = entry * (1 - sign * stop_pct / 100)
            hit = (b.l <= level) if sign > 0 else (b.h >= level)
            if hit:
                fill = min(b.o, level) if sign > 0 else max(b.o, level)
                return sign * (fill / entry - 1) * 100 - COST_PCT - STOP_SLIP, "stop"
        if time_stop is not None and b.t.time() >= time_stop:
            break
    last = day[day.t.dt.time < time_stop] if time_stop else day
    px = float(last.c.iloc[-1]) if len(last) else close_px
    return sign * (px / entry - 1) * 100 - COST_PCT, "time" if time_stop else "close"


def target_exit(day: pd.DataFrame, entry: float, sign: float,
                target: float | None, trail: float | None,
                time_stop: dtime | None, close_px: float,
                bar_minutes: float = 5.0) -> tuple[float, str, float]:
    """Net %, reason and minutes held for a profit limit or a trailing exit."""
    peak = entry
    armed = False
    prev_c = entry
    tgt = entry * (1 + sign * target / 100) if target else None
    for i, b in enumerate(day.itertuples()):
        if tgt is not None:
            reached = (b.h >= tgt) if sign > 0 else (b.l <= tgt)
            if reached:
                fill = b.o if ((b.o >= tgt) if sign > 0 else (b.o <= tgt)) else tgt
                return (sign * (fill / entry - 1) * 100 - COST_PCT, "target",
                        i * bar_minutes)
        if trail is not None:
            ext = b.h if sign > 0 else b.l
            if sign * (ext - entry) > 0:
                armed = True
                peak = max(peak, ext) if sign > 0 else min(peak, ext)
            if armed:
                level = peak * (1 - sign * trail / 100)
                hit = (b.l <= level) if sign > 0 else (b.h >= level)
                if hit and sign * (peak - entry) > 0:
                    beyond = (b.o <= level) if sign > 0 else (b.o >= level)
                    fill = b.o if beyond else level
                    return (sign * (fill / entry - 1) * 100 - COST_PCT, "trail",
                            i * bar_minutes)
        if time_stop is not None and b.t.time() >= time_stop:
            # Close of the last completed bar, matching the exit study.
            return (sign * (prev_c / entry - 1) * 100 - COST_PCT, "clock",
                    i * bar_minutes)
        prev_c = b.c
    return (sign * (close_px / entry - 1) * 100 - COST_PCT, "close",
            len(day) * bar_minutes)


# --------------------------------------------------------------------------- #
# Statistics and inference
# --------------------------------------------------------------------------- #
PF_KILL_SWITCH = 1.0   # REVISION.md §T4: below 1.0 in any 20-trade window stops the fade


def rolling_profit_factor(pnl, window: int = 20) -> np.ndarray:
    """Profit factor of every trailing `window` trades, in log order.

    Gains over gross losses; `inf` when a window holds no losing trade, and an
    empty array when there are fewer trades than the window. This is the one
    definition of the pre-registered kill switch (`REVISION.md` §T4): the
    switch is triggered when any value here is below `PF_KILL_SWITCH`, and the
    lowest value is the number reported.
    """
    vals = np.asarray(pnl, dtype=float)
    out = []
    for i in range(window, len(vals) + 1):
        w = vals[i - window:i]
        losses = -w[w < 0].sum()
        out.append(w[w > 0].sum() / losses if losses > 0 else np.inf)
    return np.array(out)


def clustered(vals: pd.Series, sessions: pd.Series, rng: np.random.Generator,
              draws: int = DRAWS) -> tuple[float, float, float]:
    """Mean and 2.5/97.5 percentiles from resampling sessions with replacement."""
    groups = [g.to_numpy(float) for _, g in vals.groupby(sessions)]
    point = float(np.concatenate(groups).mean())
    out = np.empty(draws)
    for i in range(draws):
        pick = rng.integers(0, len(groups), len(groups))
        out[i] = np.concatenate([groups[j] for j in pick]).mean()
    return point, *np.percentile(out, [2.5, 97.5])

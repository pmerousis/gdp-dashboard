#!/usr/bin/env python3
"""Baltussen et al. (2021): the paper's own rule on the whole universe.

PRE-REGISTERED before the run. Do not edit the specification, the cost or a
decision rule after a result is seen.

`paper_panel.py` holds two BALT cells, and both are *legs of our own fade
trades* (entry -> 15:30, 15:30 -> close). The paper's rule is not that: it is a
market-level intraday momentum prediction, the first half-hour return predicts
the last half-hour return on the same asset. This file runs that rule as
published, on data the repo already holds for the whole universe:
`data/cache_ext/5m_*.json`, 503 symbols, full regular-hours 5-minute bars,
2026-05-04 .. 2026-11-25 (78 bars a session).

Definitions, on bar-start timestamps in New York time:

    r_first = close(09:55 bar) / open(09:30 bar) - 1     first half hour
    r_last  = close(15:55 bar) / open(15:30 bar) - 1     last half hour
    r_prev  = the previous session's r_last
    overnight = open(09:30) / close(previous session) - 1

A session is kept only if all four timestamps exist; nothing is interpolated.

Pre-registered tests, in this order:

  P  (the paper, as published, market level)
     OLS on SPY's 143 sessions: r_last = a + b1*r_first + b2*r_prev + b3*overnight.
     REPLICATES if b1 > 0 and its Newey-West t (Bartlett, lag 4) exceeds 2.
  S  (scale: does the same relation exist across the universe?)
     Pooled OLS over every symbol-session, session-clustered SE by session, plus
     the per-name b1 distribution. Reported for scale; it carries no separate
     verdict, because a pooled cross-section is not the paper's market claim.
  T  (would the paper's rule have traded?)
     Rule: at 15:30 take the paper's sign (long if r_first > 0, short if < 0),
     exit at the close. Cost 18 bps round trip, floor 2.86 bps for sensitivity.
     On SPY, 143 sessions, day bootstrap 10,000 draws, seed 20261205.

Decision rule, on P and T together:

  REPLICATES AND TRADABLE   P replicates AND T's 18 bps net mean > 0 with its
                            interval off zero.
  MECHANISM ONLY            P replicates but T's net mean <= 0 or its interval
                            includes zero -- the relation is in the data and not
                            in a tradable rule at this cost.
  NO REPLICATION            b1 <= 0 or its t <= 2.

Secondary, pre-registered, no verdict: the same T statistic on the pooled
cross-section (long the sign of r_first in every name, exit at the close, 18 bps
per trade), and the break-even cost of the SPY rule. This is one trial in the
ledger; it is not folded into the 433 already booked.

    python3 momentum_universe.py [--out data/momentum_universe.txt]
"""
from __future__ import annotations

import argparse
import glob
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from fade_common import DATA, NY

SEED = 20261205
DRAWS = 10_000
COST = 0.18                    # 18 bps round trip, in pp
COST_FLOOR = 0.0286            # measured tick-floor round trip, in pp
T_FIRST = "09:30"
C_FIRST = "09:55"
C_LAST_OPEN = "15:30"
C_LAST = "15:55"


def say(s: str = "") -> None:
    print(s)


def sessions_from(path: Path) -> pd.DataFrame:
    """Per-session r_first / r_last / overnight for one cached 5-minute file."""
    raw = json.loads(path.read_text())
    # The same detection fade_common._frame uses: a cache may hold seconds or
    # milliseconds, and reading milliseconds as seconds would move every session
    # into the far future and silently drop it.
    stamp = pd.Series(raw["t"], dtype="float")
    unit = "s" if float(stamp.max()) < 1e11 else "ms"
    t = pd.to_datetime(stamp, unit=unit, utc=True).dt.tz_convert(NY)
    df = pd.DataFrame({"t": t, "o": raw["o"], "c": raw["c"]})
    df = df.dropna(subset=["o", "c"])
    df["day"] = df.t.dt.date
    df["clock"] = df.t.dt.strftime("%H:%M")
    keep = df[df.clock.isin([T_FIRST, C_FIRST, C_LAST_OPEN, C_LAST])]
    wide = keep.pivot_table(index="day", columns="clock",
                            values=["o", "c"], aggfunc="first")
    wide.columns = [f"{a}_{b}" for a, b in wide.columns]
    need = ["o_09:30", "c_09:30", "c_09:55", "o_15:30", "c_15:30", "c_15:55"]
    if not all(c in wide.columns for c in need):
        return pd.DataFrame()
    wide = wide.dropna(subset=need)
    out = pd.DataFrame({
        "r_first": (wide["c_09:55"] / wide["o_09:30"] - 1) * 100,
        "r_last": (wide["c_15:55"] / wide["o_15:30"] - 1) * 100,
        "close": wide["c_15:55"],
        "open": wide["o_09:30"],
    }).sort_index()
    if out.empty:
        return out
    out["prev_close"] = out["close"].shift(1)
    out["r_prev"] = out["r_last"].shift(1)
    out["overnight"] = (out["open"] / out["prev_close"] - 1) * 100
    out = out.dropna(subset=["prev_close", "r_prev", "overnight"])
    out.index.name = "session"
    return out.reset_index()


def ols(y: np.ndarray, cols: list[np.ndarray], groups: np.ndarray | None = None):
    """OLS with (optionally) cluster-robust SEs; returns beta, se, n, G."""
    X = np.column_stack([np.ones(len(y))] + cols)
    xtx_inv = np.linalg.inv(X.T @ X)
    beta = xtx_inv @ X.T @ y
    resid = y - X @ beta
    if groups is None:
        dof = len(y) - X.shape[1]
        sigma2 = float(resid @ resid) / dof
        se = np.sqrt(np.diag(xtx_inv) * sigma2)
        return beta, se, len(y), 0
    meat = np.zeros((X.shape[1], X.shape[1]))
    uniq = np.unique(groups)
    for g in uniq:
        m = groups == g
        xg, eg = X[m], resid[m]
        meat += np.outer(xg.T @ eg, xg.T @ eg)
    G = len(uniq)
    scale = G / (G - 1) * (len(y) - 1) / (len(y) - X.shape[1])
    cov = xtx_inv @ meat @ xtx_inv * scale
    return beta, np.sqrt(np.diag(cov)), len(y), G


def nw_t(y: np.ndarray, cols: list[np.ndarray], band: int = 4) -> dict:
    """OLS with Newey-West (Bartlett) SEs at the given lag."""
    beta, _, n, _ = ols(y, cols)
    X = np.column_stack([np.ones(n)] + cols)
    xtx_inv = np.linalg.inv(X.T @ X)
    resid = y - X @ beta
    xe = X * resid[:, None]
    meat = xe.T @ xe
    for k in range(1, band + 1):
        w = 1 - k / (band + 1)
        a = xe[k:].T @ xe[:-k]
        meat += w * (a + a.T)
    cov = xtx_inv @ meat @ xtx_inv
    se = np.sqrt(np.diag(cov))
    return {"beta": beta, "se": se, "n": n, "band": band}


def boot_ci(vals: np.ndarray, sessions: np.ndarray,
            rng: np.random.Generator) -> tuple[float, float, float]:
    groups = [g.to_numpy(float) for _, g in pd.Series(vals).groupby(sessions)]
    point = float(np.concatenate(groups).mean())
    out = np.empty(DRAWS)
    for i in range(DRAWS):
        pick = rng.integers(0, len(groups), len(groups))
        out[i] = np.concatenate([groups[j] for j in pick]).mean()
    lo, hi = np.percentile(out, [2.5, 97.5])
    return point, float(lo), float(hi)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=DATA / "momentum_universe.txt")
    args = ap.parse_args(argv)

    rng = np.random.default_rng(SEED)
    lines: list[str] = []
    add = lines.append
    add("Baltussen et al. (2021): the paper's rule on the universe we own")
    add("=" * 78)
    add("Rule: first half hour (09:30-10:00) predicts last half hour "
        "(15:30-16:00).")
    add("Pooled and per-name series from data/cache_ext 5-minute bars; SPY is the")
    add(f"paper's market level. Bootstrap {DRAWS} draws, seed {SEED}, cost 18 bps.")
    add("Rules were written before the run; no threshold was moved afterwards.")
    add("")

    files = sorted(glob.glob(str(DATA / "cache_ext" / "5m_*.json")))
    frames: list[pd.DataFrame] = []
    spy: pd.DataFrame | None = None
    for f in files:
        sym = Path(f).stem[3:]
        if sym.startswith("^") or sym in ("", "_"):
            continue
        try:
            s = sessions_from(Path(f))
        except Exception as exc:  # noqa: BLE001 - a broken cache file is a count
            add(f"  skip {sym}: {exc.__class__.__name__}")
            continue
        if s.empty:
            continue
        s["symbol"] = sym
        frames.append(s)
        if sym == "SPY":
            spy = s
    if not frames:
        add("No usable 5-minute sessions: stop, no verdict.")
        text = "\n".join(lines)
        print(text)
        args.out.write_text(text + "\n")
        return 1
    panel = pd.concat(frames, ignore_index=True)
    panel["session"] = pd.to_datetime(panel.session).dt.date
    sessions = panel.session.nunique()
    add(f"panel: {len(panel)} symbol-sessions, {panel.symbol.nunique()} symbols, "
        f"{sessions} sessions")
    add(f"  mean r_first {panel.r_first.mean():+.4f}% | "
        f"mean r_last {panel.r_last.mean():+.4f}% | "
        f"corr {panel[['r_first', 'r_last']].corr().iloc[0, 1]:+.4f}")
    add("")

    # P -- the paper at market level.
    add("P -- the paper, as published (SPY, session level)")
    if spy is None or len(spy) < 50:
        add("  SPY 5-minute cache missing or too short: P not tested.")
        p_ok = False
    else:
        y = spy.r_last.to_numpy(float)
        fit = nw_t(y, [spy.r_first.to_numpy(float),
                       spy.r_prev.to_numpy(float),
                       spy.overnight.to_numpy(float)])
        b1, t1 = fit["beta"][1], fit["beta"][1] / fit["se"][1]
        add(f"  n {fit['n']} sessions | b1 (r_first) {b1:+.4f} "
            f"SE {fit['se'][1]:.4f} NW t (lag {fit['band']}) {t1:+.2f}")
        add(f"  b2 (r_prev) {fit['beta'][2]:+.4f} t {fit['beta'][2]/fit['se'][2]:+.2f} | "
            f"b3 (overnight) {fit['beta'][3]:+.4f} "
            f"t {fit['beta'][3]/fit['se'][3]:+.2f}")
        p_ok = bool(b1 > 0 and t1 > 2)

        # T -- would the paper's rule have traded?
        signed = np.sign(spy.r_first.to_numpy(float)) * spy.r_last.to_numpy(float)
        g, glo, ghi = boot_ci(signed, spy.session.to_numpy(), rng)
        n18, nlo, nhi = boot_ci(signed - COST, spy.session.to_numpy(), rng)
        fl, flo, fhi = boot_ci(signed - COST_FLOOR, spy.session.to_numpy(), rng)
        add(f"  T rule: gross {g:+.4f}% [{glo:+.4f}, {ghi:+.4f}] | "
            f"hit {100*np.mean(signed > 0):.1f}%")
        add(f"  T rule: net 18 bps {n18:+.4f}% [{nlo:+.4f}, {nhi:+.4f}] | "
            f"floor {fl:+.4f}% [{flo:+.4f}, {fhi:+.4f}]")
        add(f"  break-even cost {g*100:.1f} bps round trip")

    add("")
    add("S -- scale: the same relation across the universe (no separate verdict)")
    y = panel.r_last.to_numpy(float)
    beta, se, n, G = ols(y, [panel.r_first.to_numpy(float),
                             panel.r_prev.to_numpy(float),
                             panel.overnight.to_numpy(float)],
                         panel.session.to_numpy())
    add(f"  pooled {n} symbol-sessions, {G} session clusters | "
        f"b1 {beta[1]:+.4f} SE {se[1]:.4f} t {beta[1]/se[1]:+.2f}")
    per_name = []
    for sym, g in panel.groupby("symbol"):
        if len(g) < 60:
            continue
        b, s, _, _ = ols(g.r_last.to_numpy(float), [g.r_first.to_numpy(float)])
        per_name.append((b[1], b[1] / s[1]))
    if per_name:
        arr = np.array(per_name)
        add(f"  per-name b1: {len(arr)} names, median {np.median(arr[:,0]):+.4f}, "
            f"{100*np.mean(arr[:,0] > 0):.1f}% positive, "
            f"{int((arr[:,1] > 2).sum())} with t > 2")

    add("")
    add("Secondary, pre-registered, no verdict: the same rule per name.")
    cs = np.sign(panel.r_first.to_numpy(float)) * panel.r_last.to_numpy(float)
    m, lo, hi = boot_ci(cs - COST, panel.session.to_numpy(), rng)
    add(f"  pooled, 18 bps: {m:+.4f}% [{lo:+.4f}, {hi:+.4f}]")
    add("")
    add("VERDICT:")
    if spy is None or not p_ok:
        add("  NO REPLICATION -- b1 is not positive with a NW t above 2 on SPY.")
    elif nlo > 0:
        add("  REPLICATES AND IS TRADABLE -- the market relation replicates and")
        add("  the 15:30 rule keeps a positive mean after 18 bps.")
    else:
        add("  MECHANISM ONLY -- the relation is in the market data and not in a")
        add("  tradable rule at this cost, which is the amount this desk pays.")
    add("  One trial in the ledger; not folded into the 433 already booked.")

    text = "\n".join(lines)
    print(text)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(text + "\n")
    print(f"\nWrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

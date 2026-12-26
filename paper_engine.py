#!/usr/bin/env python3
"""Paper backtest engine: residual reversal, OU screening, TSI, fade cross-check.

Methods implemented from four papers:

  * Blitz, Huij, Lansdorp & Verbeek (2012), "Short-Term Residual Reversal".
    Residual stock returns from a rolling factor regression, standardised by
    residual volatility, sorted into reversal portfolios and compared with a
    conventional total-return reversal strategy on return, risk and cost.
  * Huij & Lansdorp (2017), "Residual Momentum and Reversal Strategies
    Revisited". The same residual-vs-conventional comparison; its central claim
    is lower time-varying factor exposure for the residual strategy.
  * Fargaly (2026), "Screening for Mean Reversion in Statistical Arbitrage".
    The conventional Ornstein-Uhlenbeck screen on a 60-day cumulative residual
    is a Dickey-Fuller test on a Brownian bridge; simulated here, together with
    a test of whether the screen helps a residual reversal book.
  * Requejo (2023), "Efficacy of a Mean Reversion Trading Strategy Using True
    Strength Index (TSI)". Long-only TSI/RSI mean-reversion timing on SPY/QQQ,
    signal at the close, entry at the next open.

This file is a library. The pre-registered hypotheses and decision rules are in
paper_backtests.py. No existing script, book, rule or ledger is touched.

Data adaptation (fixed before any test was run)

  * Daily prices come from data/cache (split-adjusted; 2024-11-04..2026-11-02)
    plus a tail from data/cache_fwd (2026-11-03..2026-12-18) scaled to the last
    data/cache close for each symbol.
    Panel calendar freeze (labelled correction, 2026-12-26): the forward refresh
    of 2026-12-25 added 2026-12-21..2026-12-23 to data/cache_fwd, which grew the
    engine panel from 533 to 536 sessions and made paper_data_check.py fail
    (first failing log: logs/refresh_forward_20261225.log). load_panel() now cuts
    the calendar at PANEL_END = 2026-12-18, so later forward refreshes do not
    change the paper-study sample. The 533-session results are unchanged. The reason: the raw data/cache_ext and
    data/cache_fwd daily bars differ from data/cache by near-constant factors
    (ratio 0.10 to 3.00) over multi-day segments in 2026-05-04..2026-09-03 for
    nine names: APH, CRWD, CVNA, DD, FDX, HON, KLAC, MNST, SPGI. The cause is
    not established; the pattern looks like an adjustment applied to only part
    of the series. This engine never reads those segments. Check with
    paper_data_check.py.
  * SNDK's 9.5:1 split on 2026-11-20 is adjusted by dividing its pre-split
    prices by 9.5 (data/cache ends before the split). CRWD's 4:1 split on
    2026-07-02 is already adjusted in data/cache.
  * Universe: the 503 names in the pinned data/sp500_symbols.csv, plus SPY and
    QQQ. It is a current index list: survivorship bias is not corrected.
  * Factor model: one market factor (SPY daily return), OLS with intercept over
    a trailing 60-session window. Fama-French factors, book equity and a
    36-month history do not exist in this repo; this is a stated deviation
    from the papers.
  * Returns: close-to-close, split-continuous. A name enters a signal date only
    if every return in its 60-day window is present. A held name with a missing
    return that day is treated as zero return.

Cost convention: round-trip cost in bps; one-way traded notional (sum of
absolute weight changes) is charged round_trip / 2. The repo's two reference
costs are 2.86 bps (tick-floor lower bound) and 18 bps (stress case).

Usage:
    python3 paper_engine.py --selfcheck
"""

from __future__ import annotations

import argparse
import csv
import json
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CACHE = DATA / "cache"
FWD = DATA / "cache_fwd"
UNIVERSE_CSV = DATA / "sp500_symbols.csv"
BOOK = DATA / "fade_book_ext.csv"

LAST_CACHE_DATE = pd.Timestamp("2026-11-02")
PANEL_END = pd.Timestamp("2026-12-18")   # fixed paper-panel end (2026-12-26)
TAIL_SPLITS = {"SNDK": (pd.Timestamp("2026-11-20"), 9.5)}
SCREEN_KAPPA = 252.0 / 30.0          # 8.4, Avellaneda-Lee convention
SCREEN_B_CUTOFF = math.exp(-SCREEN_KAPPA / 252.0)   # 0.9672
LOOKBACK = 60
DRAWS = 10_000
SEED = 20261220


# --------------------------------------------------------------------------- #
# Data panel
# --------------------------------------------------------------------------- #
@dataclass
class Panel:
    close: pd.DataFrame
    open: pd.DataFrame
    returns: pd.DataFrame
    dates: pd.DatetimeIndex
    symbols: list[str]

    @property
    def factor(self) -> pd.Series:
        return self.returns["SPY"]


def _read_json_bars(folder: Path, symbol: str) -> pd.DataFrame | None:
    path = folder / f"1d_{symbol}.json"
    if not path.exists():
        return None
    j = json.loads(path.read_text(encoding="utf-8"))
    if not j.get("t"):
        return None
    idx = pd.to_datetime(j["t"], unit="s").normalize()
    df = pd.DataFrame({"o": j["o"], "c": j["c"]}, index=idx)
    return df[~df.index.duplicated(keep="last")]


def _snapshot_symbols() -> list[str]:
    with UNIVERSE_CSV.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    return [r[0].strip() for r in rows[1:] if r and r[0].strip()]


def load_panel() -> Panel:
    """Build the clean daily open/close panel (503 S&P names + SPY + QQQ)."""
    spy_c = _read_json_bars(CACHE, "SPY")
    spy_f = _read_json_bars(FWD, "SPY")
    if spy_c is None or spy_f is None:
        raise FileNotFoundError("SPY daily cache is missing")
    cache_cal = spy_c.index
    cal = spy_f.index[spy_f.index <= PANEL_END]
    if not cache_cal.isin(cal).all():
        raise ValueError("data/cache dates are not a subset of data/cache_fwd dates")
    last = min(LAST_CACHE_DATE, cache_cal.max())
    symbols = _snapshot_symbols() + ["SPY", "QQQ"]

    open_cols, close_cols = {}, {}
    for sym in symbols:
        base = _read_json_bars(CACHE, sym)
        fwd = _read_json_bars(FWD, sym)
        if base is None or fwd is None:
            raise FileNotFoundError(f"daily cache missing for {sym}")
        base = base.reindex(cache_cal)
        fwd = fwd.reindex(cal)
        overlap = cache_cal[(cache_cal <= last) & base["c"].notna().to_numpy()
                            & fwd["c"].reindex(cache_cal).notna().to_numpy()]
        if len(overlap) == 0:
            raise ValueError(f"no overlapping cache/fwd date for {sym}")
        last_sym = overlap.max()
        scale = base.loc[last_sym, "c"] / fwd.loc[last_sym, "c"]
        tail_mask = cal > last_sym
        o = pd.concat([base.loc[base.index <= last_sym, "o"],
                       fwd.loc[tail_mask, "o"] * scale]).reindex(cal)
        c = pd.concat([base.loc[base.index <= last_sym, "c"],
                       fwd.loc[tail_mask, "c"] * scale]).reindex(cal)
        if sym in TAIL_SPLITS:
            split_date, factor = TAIL_SPLITS[sym]
            pre = c.index < split_date
            o.loc[pre] = o.loc[pre] / factor
            c.loc[pre] = c.loc[pre] / factor
        open_cols[sym] = o
        close_cols[sym] = c

    close = pd.DataFrame(close_cols).reindex(cal)
    open_ = pd.DataFrame(open_cols).reindex(cal)
    returns = close.pct_change(fill_method=None)
    return Panel(close=close, open=open_, returns=returns, dates=cal, symbols=symbols)


# --------------------------------------------------------------------------- #
# Linear algebra helpers
# --------------------------------------------------------------------------- #
def _ols(y: np.ndarray, X: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """OLS coefficients, residuals and standard errors for y (n,) on X (n,k)."""
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    resid = y - X @ beta
    n, k = X.shape
    dof = max(n - k, 1)
    s2 = float(resid @ resid) / dof
    xtx_inv = np.linalg.pinv(X.T @ X)
    se = np.sqrt(np.maximum(np.diag(xtx_inv) * s2, 0.0))
    return beta, resid, se


def fit_window(Y: np.ndarray, f: np.ndarray) -> dict:
    """Cross-sectional OLS of each column of Y (L x N) on [1, f] (L,)."""
    L, N = Y.shape
    valid = np.isfinite(Y).all(axis=0) & bool(np.isfinite(f).all())
    beta = np.full(N, np.nan)
    alpha = np.full(N, np.nan)
    resid = np.full((L, N), np.nan)
    resid_sd = np.full(N, np.nan)
    if valid.any():
        orig = np.flatnonzero(valid)
        Yv = Y[:, orig]
        fm = float(np.mean(f))
        ym = Yv.mean(axis=0)
        vf = float(np.sum((f - fm) ** 2))
        cov = ((Yv - ym) * (f - fm)[:, None]).sum(axis=0)
        b = cov / vf
        a = ym - b * fm
        e = Yv - a[None, :] - b[None, :] * f[:, None]
        sd = np.sqrt((e ** 2).sum(axis=0) / max(L - 2, 1))
        ok = (sd > 0) & np.isfinite(b)
        good = orig[ok]
        beta[good] = b[ok]
        alpha[good] = a[ok]
        resid[:, good] = e[:, ok]
        resid_sd[good] = sd[ok]
        valid = np.zeros(N, dtype=bool)
        valid[good] = True
    return {"beta": beta, "alpha": alpha, "resid": resid, "resid_sd": resid_sd,
            "valid": valid}


def ar1_screen_stats(resid: np.ndarray) -> dict:
    """AR(1) fit to the cumulative residual (L x P); OU screen statistics."""
    L = resid.shape[0]
    X = np.cumsum(resid, axis=0)
    x0, x1 = X[:-1], X[1:]
    x0m, x1m = x0.mean(axis=0), x1.mean(axis=0)
    den = ((x0 - x0m) ** 2).sum(axis=0)
    num = ((x0 - x0m) * (x1 - x1m)).sum(axis=0)
    good = den > 0
    b = np.full(den.shape, np.nan)
    b[good] = num[good] / den[good]
    a = x1m - b * x0m
    u = x1 - a[None, :] - b[None, :] * x0
    s2 = (u ** 2).sum(axis=0) / max(L - 3, 1)
    se = np.full(den.shape, np.nan)
    se[good] = np.sqrt(s2[good] / den[good])
    tau = np.full(den.shape, np.nan)
    ok = good & (se > 0)
    tau[ok] = (b[ok] - 1.0) / se[ok]
    kappa = np.full(den.shape, np.nan)
    pos = ok & (b > 0)
    kappa[pos] = -np.log(b[pos]) * 252.0
    keep = ok & (b < SCREEN_B_CUTOFF)
    return {"b": b, "tau": tau, "kappa": kappa, "keep": keep, "valid": ok}


def signal_at(panel: Panel, t: int, lookback: int, formation: int,
              mode: str = "residual", screen: bool = False,
              factor: np.ndarray | pd.Series | None = None) -> dict:
    """Signal and betas at close of index t, using returns through t only."""
    R = panel.returns.to_numpy(float)
    f = (panel.factor.to_numpy(float) if factor is None
         else np.asarray(factor, dtype=float))
    Y = R[t - lookback + 1:t + 1, :]
    fw = f[t - lookback + 1:t + 1]
    fit = fit_window(Y, fw)
    valid = fit["valid"].copy()
    extra = {}
    if screen:
        keep = np.zeros(len(valid), dtype=bool)
        if valid.any():
            st = ar1_screen_stats(fit["resid"][:, valid])
            keep[valid] = st["keep"]
            extra["kappa"] = np.full(len(valid), np.nan)
            extra["kappa"][valid] = st["kappa"]
        valid &= keep
        extra["keep"] = keep
    if mode == "residual":
        sig = fit["resid"][-formation:, :].sum(axis=0) / fit["resid_sd"]
    elif mode == "conventional":
        sig = Y[-formation:, :].sum(axis=0)
    elif mode == "systematic":
        sig = fit["beta"] * fw[-formation:].sum()
    else:
        raise ValueError(f"unknown mode {mode}")
    sig = np.where(valid, sig, np.nan)
    prior_formation_factor_return = float(fw[-formation:].sum())
    return {"signal": sig, "beta": fit["beta"], "valid": valid,
            "prior_formation_factor_return": prior_formation_factor_return, **extra}


# --------------------------------------------------------------------------- #
# Statistics
# --------------------------------------------------------------------------- #
def boot_mean_ci(x: np.ndarray, draws: int = DRAWS, seed: int = SEED
                 ) -> tuple[float, float, float]:
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    if len(x) == 0:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    means = rng.choice(x, size=(draws, len(x)), replace=True).mean(axis=1)
    return float(x.mean()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def block_boot_mean_ci(x: np.ndarray, block: int = 60, draws: int = 2000,
                       seed: int = SEED) -> tuple[float, float, float]:
    x = np.asarray(x, float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n == 0:
        return float("nan"), float("nan"), float("nan")
    rng = np.random.default_rng(seed)
    nblocks = int(math.ceil(n / block))
    starts = rng.integers(0, n, size=(draws, nblocks))
    offsets = np.arange(block)[None, None, :]
    idx = ((starts[:, :, None] + offsets) % n).reshape(draws, -1)[:, :n]
    means = x[idx].mean(axis=1)
    return float(x.mean()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


def perf_metrics(daily: pd.Series) -> dict:
    d = pd.Series(daily, dtype=float).dropna()
    if len(d) == 0:
        return {}
    eq = (1.0 + d).cumprod()
    peak = eq.cummax()
    dd = eq / peak - 1.0
    mean = float(d.mean())
    sd = float(d.std(ddof=1))
    down = d[d < 0]
    ds = float(down.std(ddof=1)) if len(down) > 1 else float("nan")
    n = len(d)
    ann_ret = float((1.0 + d).prod() ** (252.0 / n) - 1.0)
    ann_vol = sd * math.sqrt(252.0)
    return {
        "days": n,
        "total_return": float(eq.iloc[-1] - 1.0),
        "ann_return": ann_ret,
        "ann_vol": ann_vol,
        "sharpe": mean / sd * math.sqrt(252.0) if sd > 0 else float("nan"),
        "sortino": mean / ds * math.sqrt(252.0) if ds and ds > 0 else float("nan"),
        "max_drawdown": float(dd.min()),
        "daily_mean": mean,
    }


def beta_on_factor(daily: pd.Series, factor: pd.Series) -> dict:
    a = pd.concat([daily.rename("y"), factor.rename("f")], axis=1, sort=False).dropna()
    if len(a) < 10:
        return {}
    y = a["y"].to_numpy(float)
    f = a["f"].to_numpy(float)
    X = np.column_stack([np.ones(len(a)), f])
    beta, resid, se = _ols(y, X)
    ss_tot = float(((y - y.mean()) ** 2).sum())
    r2 = 1.0 - float((resid ** 2).sum()) / ss_tot if ss_tot > 0 else float("nan")
    return {"beta": float(beta[1]), "se": float(se[1]),
            "t": float(beta[1] / se[1]) if se[1] > 0 else float("nan"),
            "r2": r2, "n": len(a)}


# --------------------------------------------------------------------------- #
# Residual / conventional reversal backtest
# --------------------------------------------------------------------------- #
def backtest_reversal(panel: Panel, mode: str = "residual", formation: int = 21,
                      hold: int = 21, lookback: int = LOOKBACK, cost_bps: float = 18.0,
                      weight: str = "decile", screen: bool = False,
                      top_frac: float = 0.10, min_names: int = 50,
                      start: int | None = None,
                      factor: np.ndarray | pd.Series | None = None) -> dict:
    R = panel.returns.to_numpy(float)
    f = (panel.factor.to_numpy(float) if factor is None
         else np.asarray(factor, dtype=float))
    T, N = R.shape
    dates = panel.dates
    t_start = lookback if start is None else max(start, lookback)
    prev_w = np.zeros(N)
    daily = pd.Series(np.nan, index=dates, dtype=float)
    rows = []
    for t in range(t_start, T - hold, hold):
        s = signal_at(panel, t, lookback, formation, mode=mode, screen=screen, factor=f)
        sig = s["signal"]
        beta = s["beta"]
        elig = np.isfinite(sig) & np.isfinite(beta)
        n = int(elig.sum())
        if n < min_names:
            continue
        idx = np.flatnonzero(elig)
        s_el = sig[idx]
        w = np.zeros(N)
        if weight == "decile":
            k = max(int(n * top_frac), 1)
            order = np.argsort(s_el, kind="mergesort")
            long_i = idx[order[:k]]
            short_i = idx[order[-k:]]
            w[long_i] = 0.5 / k
            w[short_i] = -0.5 / k
        elif weight == "linear":
            lo, hi = np.percentile(s_el, [1, 99])
            sc = np.clip(s_el, lo, hi)
            d = sc - sc.mean()
            den = np.abs(d).sum()
            if den <= 0:
                continue
            w[idx] = -d / den
        else:
            raise ValueError(f"unknown weight {weight}")
        turnover = float(np.abs(w - prev_w).sum())
        cost = turnover * (cost_bps / 2.0) / 1e4
        rets = np.nansum(R[t + 1:t + hold + 1, :] * w[None, :], axis=1)
        dnet = rets.copy()
        dnet[0] -= cost
        d_dates = dates[t + 1:t + hold + 1]
        daily.loc[d_dates] = dnet
        period_gross = float(np.prod(1.0 + rets) - 1.0)
        period_net = float(np.prod(1.0 + dnet) - 1.0)
        net_beta = float(np.sum(w * np.nan_to_num(beta, nan=0.0)))
        rows.append({
            "rebalance": dates[t], "exit": dates[t + hold],
            "gross": period_gross, "net": period_net,
            "turnover": turnover, "cost": cost, "net_beta": net_beta,
            "n_names": n,
            "prior_formation_factor_return": s["prior_formation_factor_return"],
        })
        prev_w = w
    periods = pd.DataFrame(rows)
    if periods.empty:
        return {"periods": periods, "daily": daily.dropna(), "summary": {}}
    daily_net = daily.loc[periods["rebalance"].iloc[0] + pd.Timedelta(days=1):
                          periods["exit"].iloc[-1]].dropna()
    m = perf_metrics(daily_net)
    fb = beta_on_factor(daily_net, pd.Series(f, index=dates))
    net_beta = periods["net_beta"].to_numpy(float)
    prior_f = periods["prior_formation_factor_return"].to_numpy(float)
    corr_beta = float(np.corrcoef(net_beta, prior_f)[0, 1]) if len(periods) > 2 else float("nan")
    summary = {
        "mode": mode, "formation": formation, "hold": hold, "weight": weight,
        "screen": screen, "cost_bps": cost_bps, "periods": len(periods),
        "mean_gross_pct": float(periods["gross"].mean() * 100),
        "mean_net_pct": float(periods["net"].mean() * 100),
        "median_net_pct": float(periods["net"].median() * 100),
        "win_rate": float((periods["net"] > 0).mean()),
        "mean_turnover": float(periods["turnover"].mean()),
        "total_cost_pct": float(periods["cost"].sum() * 100),
        "mean_net_beta": float(net_beta.mean()),
        "mean_abs_net_beta": float(np.abs(net_beta).mean()),
        "sd_net_beta": float(net_beta.std(ddof=1)) if len(net_beta) > 1 else float("nan"),
        "corr_net_beta_prior_factor": corr_beta,
        **{f"perf_{k}": v for k, v in m.items()},
        **{f"factor_{k}": v for k, v in fb.items()},
    }
    return {"periods": periods, "daily": daily_net, "summary": summary}


# --------------------------------------------------------------------------- #
# Fargaly OU-screen panel and null simulation
# --------------------------------------------------------------------------- #
def screen_panel(panel: Panel, window: int = LOOKBACK) -> dict:
    R = panel.returns.to_numpy(float)
    f = panel.factor.to_numpy(float)
    T = len(panel.dates)
    daily_rows = []
    tau_all, kappa_all = [], []
    tot_n = tot_keep = 0
    for t in range(window, T):
        Y = R[t - window + 1:t + 1, :]
        fw = f[t - window + 1:t + 1]
        fit = fit_window(Y, fw)
        ok = fit["valid"]
        n = int(ok.sum())
        if n == 0:
            continue
        st = ar1_screen_stats(fit["resid"][:, ok])
        keep = st["keep"]
        tau = st["tau"][st["valid"]]
        kappa = st["kappa"][st["valid"]]
        tau_all.append(tau)
        kappa_all.append(kappa)
        tot_n += int(st["valid"].sum())
        tot_keep += int(keep.sum())
        daily_rows.append({
            "date": panel.dates[t], "n": int(st["valid"].sum()),
            "kept": int(keep.sum()),
            "keep_rate": float(keep.sum() / max(st["valid"].sum(), 1)),
            "mean_tau": float(np.nanmean(tau)),
            "mean_kappa": float(np.nanmean(kappa)),
            "median_kappa": float(np.nanmedian(kappa)),
        })
    daily = pd.DataFrame(daily_rows)
    tau_flat = np.concatenate(tau_all) if tau_all else np.array([])
    kappa_flat = np.concatenate(kappa_all) if kappa_all else np.array([])
    kept_total = tot_keep / max(tot_n, 1)
    day_equal = float(daily["keep_rate"].mean()) if len(daily) else float("nan")
    mean_tau_day, lo, hi = block_boot_mean_ci(daily["mean_tau"].to_numpy(float),
                                              block=60, draws=2000)
    return {
        "daily": daily, "pooled_keep_rate": kept_total,
        "day_equal_keep_rate": day_equal,
        "mean_tau": float(np.mean(tau_flat)) if len(tau_flat) else float("nan"),
        "median_tau": float(np.median(tau_flat)) if len(tau_flat) else float("nan"),
        "median_kappa": float(np.nanmedian(kappa_flat)) if len(kappa_flat) else float("nan"),
        "mean_tau_day": mean_tau_day, "mean_tau_day_ci": (lo, hi),
        "n_stock_days": tot_n, "n_days": len(daily),
    }


def simulate_screen(L: int = LOOKBACK, n_paths: int = 500, n_draws: int = 200,
                    seed: int = SEED) -> dict:
    """Null simulation: in-sample regression residual (bridge) vs random walk."""
    rng = np.random.default_rng(seed)
    keep_c = keep_rw = 0
    tot_c = tot_rw = 0
    tau_c, tau_rw, kappa_c, kappa_rw = [], [], [], []
    for _ in range(n_draws):
        f = rng.standard_normal(L)
        beta = np.clip(rng.normal(1.0, 0.3, size=n_paths), 0.1, None)
        eps = rng.standard_normal((L, n_paths))
        Rsim = beta[None, :] * f[:, None] + eps
        fit = fit_window(Rsim, f)
        st_c = ar1_screen_stats(fit["resid"])
        st_rw = ar1_screen_stats(eps)
        keep_c += int(st_c["keep"].sum())
        keep_rw += int(st_rw["keep"].sum())
        tot_c += int(st_c["valid"].sum())
        tot_rw += int(st_rw["valid"].sum())
        tau_c.append(st_c["tau"][st_c["valid"]])
        tau_rw.append(st_rw["tau"][st_rw["valid"]])
        kappa_c.append(st_c["kappa"][st_c["valid"]])
        kappa_rw.append(st_rw["kappa"][st_rw["valid"]])
    tc = np.concatenate(tau_c)
    tr = np.concatenate(tau_rw)
    kc = np.concatenate(kappa_c)
    kr = np.concatenate(kappa_rw)
    return {
        "paths": tot_c, "keep_rate_bridge": keep_c / max(tot_c, 1),
        "keep_rate_rw": keep_rw / max(tot_rw, 1),
        "mean_tau_bridge": float(tc.mean()), "mean_tau_rw": float(tr.mean()),
        "median_tau_bridge": float(np.median(tc)),
        "median_kappa_bridge": float(np.nanmedian(kc)),
        "median_kappa_rw": float(np.nanmedian(kr)),
        "se_bridge_pp": 100.0 * math.sqrt((keep_c / tot_c) * (1 - keep_c / tot_c) / tot_c),
        "se_rw_pp": 100.0 * math.sqrt((keep_rw / tot_rw) * (1 - keep_rw / tot_rw) / tot_rw),
    }


# --------------------------------------------------------------------------- #
# TSI mean-reversion timing (Requejo 2023)
# --------------------------------------------------------------------------- #
def tsi(close: pd.Series, long: int = 25, short: int = 13) -> pd.Series:
    m = close.diff()
    num = m.ewm(span=long, adjust=False).mean().ewm(span=short, adjust=False).mean()
    den = m.abs().ewm(span=long, adjust=False).mean().ewm(span=short, adjust=False).mean()
    return 100.0 * num / den.replace(0.0, np.nan)


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    delta = close.diff()
    up = delta.clip(lower=0.0)
    down = (-delta).clip(lower=0.0)
    ru = up.ewm(alpha=1.0 / period, adjust=False).mean()
    rd = down.ewm(alpha=1.0 / period, adjust=False).mean()
    return 100.0 - 100.0 / (1.0 + ru / rd.replace(0.0, np.nan))


def tsi_backtest(panel: Panel, symbol: str = "SPY", threshold: float = -25.0,
                 rsi_threshold: float | None = 30.0, hold: int = 5,
                 cost_bps: float = 18.0, warmup: int = 60,
                 tsi_long: int = 25, tsi_short: int = 13,
                 rsi_period: int = 14) -> dict:
    close = panel.close[symbol]
    open_ = panel.open[symbol]
    signal = tsi(close, tsi_long, tsi_short) < threshold
    if rsi_threshold is not None:
        signal &= rsi(close, rsi_period) < rsi_threshold
    sig = signal.to_numpy(bool)
    T = len(close)
    daily = pd.Series(0.0, index=panel.dates, dtype=float)
    trades = []
    i = max(warmup, 1)
    while i < T - 1:
        if not sig[i]:
            i += 1
            continue
        e = i + 1
        x = e + hold - 1
        if x >= T:
            break
        gross = float(close.iloc[x] / open_.iloc[e] - 1.0)
        net = gross - cost_bps / 1e4
        half = (cost_bps / 2.0) / 1e4
        daily.iloc[e] = float(close.iloc[e] / open_.iloc[e] - 1.0) - half
        for d in range(e + 1, x + 1):
            daily.iloc[d] = float(close.iloc[d] / close.iloc[d - 1] - 1.0)
        daily.iloc[x] -= half
        trades.append({
            "signal_date": panel.dates[i], "entry_date": panel.dates[e],
            "exit_date": panel.dates[x], "entry": float(open_.iloc[e]),
            "exit": float(close.iloc[x]), "gross_pct": gross * 100.0,
            "net_pct": net * 100.0, "days": hold,
        })
        i = x + 1
    test_daily = daily.iloc[warmup:]
    bh_daily = close.pct_change(fill_method=None).iloc[warmup:]
    return {
        "symbol": symbol, "threshold": threshold, "rsi_threshold": rsi_threshold,
        "hold": hold, "cost_bps": cost_bps,
        "trades": pd.DataFrame(trades),
        "daily": test_daily,
        "metrics": perf_metrics(test_daily),
        "buy_hold": perf_metrics(bh_daily),
    }


# --------------------------------------------------------------------------- #
# Fade book cross-check (descriptive)
# --------------------------------------------------------------------------- #
def _rank_corr(a: np.ndarray, b: np.ndarray) -> float:
    a = pd.Series(a, dtype=float)
    b = pd.Series(b, dtype=float)
    ok = a.notna() & b.notna()
    if ok.sum() < 3:
        return float("nan")
    return float(a[ok].rank().corr(b[ok].rank()))


def _rolling_beta(panel: Panel, symbol: str, t: int, lookback: int = LOOKBACK) -> float:
    if symbol not in panel.returns.columns or t - lookback < 1:
        return float("nan")
    R = panel.returns
    y = R[symbol].iloc[t - lookback:t].to_numpy(float)
    f = panel.factor.iloc[t - lookback:t].to_numpy(float)
    ok = np.isfinite(y) & np.isfinite(f)
    if ok.sum() < lookback - 5 or np.std(f[ok]) == 0:
        return float("nan")
    yv, fv = y[ok], f[ok]
    return float(np.cov(yv, fv, ddof=1)[0, 1] / np.var(fv, ddof=1))


def fade_crosscheck(panel: Panel, book_path: Path = BOOK,
                    lookback: int = LOOKBACK) -> dict:
    book = pd.read_csv(book_path)
    book["session"] = pd.to_datetime(book["session"]).dt.normalize()
    date_pos = {d: i for i, d in enumerate(panel.dates)}
    spy_gap = (panel.open["SPY"] / panel.close["SPY"].shift(1) - 1.0).to_numpy(float)
    spy_ret = panel.returns["SPY"].to_numpy(float)
    rows = []
    for r in book.itertuples(index=False):
        t = date_pos.get(r.session)
        beta = _rolling_beta(panel, r.symbol, t, lookback) if t is not None else float("nan")
        sg = float(spy_gap[t] * 100.0) if t is not None and np.isfinite(spy_gap[t]) else float("nan")
        factor_gap = beta * sg if np.isfinite(beta) and np.isfinite(sg) else float("nan")
        resid_gap = float(r.gap_pct) - factor_gap if np.isfinite(factor_gap) else float("nan")
        share = (abs(factor_gap) / abs(r.gap_pct)
                 if np.isfinite(factor_gap) and abs(r.gap_pct) > 1e-12 else float("nan"))
        rows.append({
            "session": r.session, "symbol": r.symbol, "side": r.side,
            "pnl": float(r.pnl), "gap_pct": float(r.gap_pct),
            "beta": beta, "spy_gap_pct": sg, "factor_gap_pct": factor_gap,
            "resid_gap_pct": resid_gap, "factor_share": share,
            "side_sign": 1.0 if r.side == "LONG" else -1.0,
        })
    tr = pd.DataFrame(rows)
    tr["net_beta"] = tr["side_sign"] * tr["beta"]

    # (a) book daily mean pnl vs SPY same-day return
    sess = tr.groupby("session").agg(pnl=("pnl", "mean"), n=("pnl", "size")).reset_index()
    sess["spy_ret_pct"] = [float(spy_ret[date_pos[d]] * 100.0)
                           if d in date_pos and np.isfinite(spy_ret[date_pos[d]]) else np.nan
                           for d in sess["session"]]
    a = sess.dropna(subset=["pnl", "spy_ret_pct"])
    reg_a = {}
    if len(a) >= 10:
        X = np.column_stack([np.ones(len(a)), a["spy_ret_pct"].to_numpy(float)])
        b, _, se = _ols(a["pnl"].to_numpy(float), X)
        reg_a = {"beta_pct_per_spy_pct": float(b[1]), "se": float(se[1]),
                 "t": float(b[1] / se[1]) if se[1] > 0 else float("nan"),
                 "n_sessions": len(a)}

    # (b) book net beta vs SPY gap and prior-day SPY return
    sess_b = tr.groupby("session").agg(net_beta=("net_beta", "mean")).reset_index()
    sess_b["spy_gap_pct"] = [float(spy_gap[date_pos[d]] * 100.0)
                             if d in date_pos and np.isfinite(spy_gap[date_pos[d]]) else np.nan
                             for d in sess_b["session"]]
    sess_b["prev_spy_ret_pct"] = [
        float(spy_ret[date_pos[d] - 1] * 100.0)
        if d in date_pos and date_pos[d] - 1 >= 0 and np.isfinite(spy_ret[date_pos[d] - 1]) else np.nan
        for d in sess_b["session"]]
    b2 = sess_b.dropna(subset=["net_beta", "spy_gap_pct", "prev_spy_ret_pct"])
    reg_b = {}
    if len(b2) >= 10:
        X = np.column_stack([np.ones(len(b2)),
                             b2["spy_gap_pct"].to_numpy(float),
                             b2["prev_spy_ret_pct"].to_numpy(float)])
        coef, _, se = _ols(b2["net_beta"].to_numpy(float), X)
        reg_b = {"slope_gap": float(coef[1]), "se_gap": float(se[1]),
                 "slope_prev": float(coef[2]), "se_prev": float(se[2]),
                 "corr_gap": float(np.corrcoef(b2["net_beta"], b2["spy_gap_pct"])[0, 1]),
                 "corr_prev": float(np.corrcoef(b2["net_beta"], b2["prev_spy_ret_pct"])[0, 1]),
                 "mean_net_beta": float(b2["net_beta"].mean()),
                 "sd_net_beta": float(b2["net_beta"].std(ddof=1)),
                 "n_sessions": len(b2)}

    # (c) gap decomposition
    valid = tr.dropna(subset=["gap_pct", "resid_gap_pct", "pnl"])
    factor_share = valid["factor_share"].dropna()
    hi = valid[valid["factor_share"] >= 0.5]
    lo = valid[valid["factor_share"] < 0.5]
    delta = float(hi["pnl"].mean() - lo["pnl"].mean()) if len(hi) and len(lo) else float("nan")
    # session bootstrap for the difference
    rng = np.random.default_rng(SEED)
    sessions = valid["session"].unique()
    diffs = []
    for _ in range(3000):
        pick = rng.choice(sessions, size=len(sessions), replace=True)
        sub = valid[valid["session"].isin(pick)]
        h = sub[sub["factor_share"] >= 0.5]["pnl"]
        l = sub[sub["factor_share"] < 0.5]["pnl"]
        if len(h) and len(l):
            diffs.append(float(h.mean() - l.mean()))
    ci = (float(np.percentile(diffs, 2.5)), float(np.percentile(diffs, 97.5))) if diffs else (float("nan"), float("nan"))
    decomp = {
        "n_trades": len(valid),
        "median_factor_share": float(factor_share.median()),
        "share_factor_ge_half": float((valid["factor_share"] >= 0.5).mean()),
        "spearman_pnl_abs_gap": _rank_corr(valid["pnl"], valid["gap_pct"].abs()),
        "spearman_pnl_abs_resid_gap": _rank_corr(valid["pnl"], valid["resid_gap_pct"].abs()),
        "n_hi": len(hi), "mean_pnl_hi": float(hi["pnl"].mean()) if len(hi) else float("nan"),
        "n_lo": len(lo), "mean_pnl_lo": float(lo["pnl"].mean()) if len(lo) else float("nan"),
        "delta_hi_minus_lo": delta, "delta_ci": ci,
        "mean_abs_gap": float(valid["gap_pct"].abs().mean()),
        "mean_abs_resid_gap": float(valid["resid_gap_pct"].abs().mean()),
    }
    return {"trades": tr, "sessions": sess, "reg_a": reg_a, "reg_b": reg_b,
            "decomp": decomp}


# --------------------------------------------------------------------------- #
# Self-check on synthetic data
# --------------------------------------------------------------------------- #
def selfcheck() -> int:
    rng = np.random.default_rng(7)
    ok = True

    # OU construction: an in-sample regression residual must end at zero and
    # be retained by the conventional screen far more often than a random walk.
    L, P = 60, 500
    f = rng.standard_normal(L)
    Rsim = rng.standard_normal((L, P)) + f[:, None]
    fit = fit_window(Rsim, f)
    end = np.cumsum(fit["resid"], axis=0)[-1]
    if np.max(np.abs(end)) > 1e-8:
        print("FAIL: cumulative residual does not end at zero")
        ok = False
    st = ar1_screen_stats(fit["resid"])
    sr = ar1_screen_stats(rng.standard_normal((L, P)))
    if not (st["keep"].mean() > 0.95 and 0.6 < sr["keep"].mean() < 0.95):
        print(f"FAIL: screen rates bridge={st['keep'].mean():.3f} rw={sr['keep'].mean():.3f}")
        ok = False

    # TSI / RSI ranges
    s = pd.Series(100 + np.cumsum(rng.standard_normal(300)))
    t = tsi(s)
    r = rsi(s)
    if not (t.dropna().between(-100, 100).all() and r.dropna().between(0, 100).all()):
        print("FAIL: TSI/RSI out of range")
        ok = False

    # Reversal engine runs on a small synthetic Panel (SPY + 30 names, 200 days)
    idx = pd.bdate_range("2025-01-01", periods=220)
    Rm = rng.normal(0.0003, 0.01, size=(len(idx), 31))
    C = pd.DataFrame(100 * np.cumprod(1 + Rm, axis=0), index=idx,
                     columns=[f"N{i}" for i in range(30)] + ["SPY"])
    O = C.shift(1) * (1 + rng.normal(0, 0.002, size=C.shape))
    O.iloc[0] = C.iloc[0]
    syn = Panel(close=C, open=O, returns=C.pct_change(fill_method=None),
                dates=idx, symbols=list(C.columns))
    res = backtest_reversal(syn, mode="residual", formation=5, hold=5,
                            lookback=60, cost_bps=18.0, min_names=20)
    if res["periods"].empty or not np.isfinite(res["summary"]["mean_net_pct"]):
        print("FAIL: synthetic reversal backtest produced no result")
        ok = False
    ts = tsi_backtest(syn, symbol="SPY", threshold=-25, rsi_threshold=None, hold=5)
    if not isinstance(ts["metrics"], dict):
        print("FAIL: synthetic TSI backtest")
        ok = False
    print("selfcheck:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--selfcheck", action="store_true")
    a = ap.parse_args(argv)
    if a.selfcheck:
        return selfcheck()
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Pre-registered backtests for the four mean-reversion papers.

PRE-REGISTRATION (written 2026-12-20, before any result of this script was seen)

Engine: paper_engine.py. Data: clean daily panel (data/cache split-adjusted
2024-11-04..2026-11-02 plus scaled data/cache_fwd tail to 2026-12-18), 503
pinned S&P 500 names + SPY + QQQ. Factor: SPY daily return, OLS with intercept,
trailing 60-session window. Costs: 2.86 bps floor and 18 bps stress round trip.
The sample is 533 sessions, the universe is current-index (survivorship bias),
and the factor model is market-only: all three are deviations from the papers.

H1 - Residual reversal vs conventional reversal (BHLV 2012; Huij-Lansdorp 2017).
  Primary: monthly, formation 21 sessions, hold 21 sessions, non-overlapping,
  equal-weight bottom/top decile long-short (gross 1 = 0.5 long + 0.5 short),
  cost 18 bps. Statistic: paired period bootstrap (10,000 draws, seed 20261220)
  95% CI of residual minus conventional net period return.
  SUPPORTED if (a) the paired CI lies above zero AND (b) residual mean net
  return is > 0 at 18 bps.
  Secondary (reported, not part of the verdict): the same at 2.86 bps, weekly
  formation 5 / hold 5, and BHLV linear weights (1/99-winsorised signal).
  With ~22 monthly periods power is low; that is stated in advance.

H2 - Factor neutrality (BHLV central claim).
  At each rebalance the book net beta is sum_i w_i * beta_i. Compare mean
  absolute net beta of residual vs conventional over the same monthly periods.
  SUPPORTED if residual mean |net beta| < conventional mean |net beta| AND the
  conventional mean net beta is > 0.10 in absolute value.

H3 - OU screen (Fargaly 2026).
  Null simulation: 200 factor draws x 500 names (100,000 paths), L=60,
  1 market factor, in-sample OLS with intercept; conventional screen kappa>8.4.
  Replication check: bridge-construction retention > 95% and random-walk
  retention in 65-90%.
  Real panel: 503 names x every 60-session window; pooled and day-equal
  retention, mean tau vs simulated null (block bootstrap, block 60, 2,000
  draws, seed 20261220).
  Screen effect on the weekly residual reversal book (18 bps): ADOPT the screen
  only if screened net mean AND net Sharpe are both higher than unscreened AND
  the paired bootstrap 95% CI of the net difference lies above zero.

H4 - TSI mean reversion (Requejo 2023).
  Base: SPY and QQQ, TSI(25,13) < -25 AND RSI(14) < 30, signal at close,
  next-open entry, close exit after 5 sessions, long-only, non-overlapping,
  60-session warm-up, round-trip cost 18 bps.
  SUPPORTED only if, on BOTH SPY and QQQ: net annualised return > buy-and-hold
  AND net Sharpe > buy-and-hold Sharpe AND at least 10 trades each.
  Also reported (not used for the verdict): gross, 2.86 bps floor, thresholds
  -10/-25/-40, holds 1/5/10, with and without RSI.

H5 - Cross-check with our gap-fade book (descriptive, no rule change).
  344-trade book, rolling 60-day beta of each name on SPY. Report:
  (a) daily mean pnl on SPY same-day return;
  (b) book net beta = mean(side * beta) vs SPY overnight gap and prior-day SPY
      return;
  (c) gap decomposition stock gap - beta * SPY gap: median factor share,
      Spearman rank correlation of pnl with |gap| and |residual gap|, mean pnl
      split at factor share 0.5 with a session bootstrap CI.
  No verdict and no book, rule, threshold or ledger change.

Exit code: 0 all sections completed; 2 missing input.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

import paper_engine as pe

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT_TXT = DATA / "paper_backtests.txt"
OUT_LOG = ROOT / "logs" / "paper_backtests.log"
DRAWS = 10_000
SEED = 20261220

_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def paired_ci(a: np.ndarray, b: np.ndarray, draws: int = DRAWS,
              seed: int = SEED) -> tuple[float, float, float, float]:
    a = np.asarray(a, float)
    b = np.asarray(b, float)
    n = min(len(a), len(b))
    d = a[:n] - b[:n]
    rng = np.random.default_rng(seed)
    means = rng.choice(d, size=(draws, n), replace=True).mean(axis=1)
    return float(d.mean()), float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5)), float(d.std(ddof=1))


def pct(x: float, nd: int = 3) -> str:
    return f"{x:+.{nd}f}%"


def fmt_metrics(m: dict) -> str:
    def g(k: str) -> float:
        return m.get(k, m.get(f"perf_{k}", float("nan")))
    return (f"ann {g('ann_return') * 100:+.2f}%  "
            f"vol {g('ann_vol') * 100:.2f}%  "
            f"Sharpe {g('sharpe'):+.2f}  "
            f"maxDD {g('max_drawdown') * 100:.2f}%")


def h1_h2(panel: pe.Panel) -> tuple[dict, dict]:
    say("=" * 78)
    say("H1 / H2  RESIDUAL vs CONVENTIONAL REVERSAL")
    say("=" * 78)
    runs = {}
    specs = [
        ("monthly", 21, 21, "decile"),
        ("weekly", 5, 5, "decile"),
        ("monthly_linear", 21, 21, "linear"),
        ("weekly_linear", 5, 5, "linear"),
    ]
    all_periods = []
    for name, form, hold, weight in specs:
        for cost in (18.0, 2.86):
            r = pe.backtest_reversal(panel, mode="residual", formation=form, hold=hold,
                                     weight=weight, cost_bps=cost)
            c = pe.backtest_reversal(panel, mode="conventional", formation=form, hold=hold,
                                     weight=weight, cost_bps=cost)
            runs[(name, cost, "residual")] = r
            runs[(name, cost, "conventional")] = c
            tag = f"{name}|{cost:g}bps"
            for kind, obj in (("residual", r), ("conventional", c)):
                p = obj["periods"].copy()
                p["strategy"] = kind
                p["spec"] = tag
                all_periods.append(p)
            diff, lo, hi, sd = paired_ci(
                r["periods"]["net"].to_numpy(float),
                c["periods"]["net"].to_numpy(float))
            say(f"\n[{name} | {weight} | cost {cost:g} bps] periods {len(r['periods'])}")
            for kind, obj in (("residual", r), ("conventional", c)):
                s = obj["summary"]
                say(f"  {kind:12} gross {pct(s['mean_gross_pct'])} net {pct(s['mean_net_pct'])} "
                    f"median {pct(s['median_net_pct'])} win {s['win_rate'] * 100:.1f}% "
                    f"turn {s['mean_turnover']:.2f}  {fmt_metrics(s)}")
                say(f"               net beta mean {s['mean_net_beta']:+.3f} mean|.| "
                    f"{s['mean_abs_net_beta']:.3f} sd {s['sd_net_beta']:.3f} "
                    f"corr(prior factor) {s['corr_net_beta_prior_factor']:+.3f}; "
                    f"daily beta {s['factor_beta']:+.3f} t {s['factor_t']:+.2f} R2 {s['factor_r2']:.3f}")
            say(f"  paired residual - conventional: {pct(diff * 100)} "
                f"95% CI [{pct(lo * 100)}, {pct(hi * 100)}] sd {sd * 100:.3f}pp")
            if cost == 18.0 and weight == "decile":
                say(f"  base base check: periods {len(r['periods'])}")

    pd.concat(all_periods, ignore_index=True).to_csv(
        DATA / "paper_backtests_periods.csv", index=False)

    # verdicts use the primary monthly decile 18 bps run
    r = runs[("monthly", 18.0, "residual")]
    c = runs[("monthly", 18.0, "conventional")]
    diff, lo, hi, _ = paired_ci(r["periods"]["net"].to_numpy(float),
                                c["periods"]["net"].to_numpy(float))
    resid_net = r["summary"]["mean_net_pct"]
    h1_pass = bool(lo > 0 and resid_net > 0)
    say("\nH1 primary (monthly decile, 18 bps): "
        f"residual {pct(resid_net)} vs conventional {pct(c['summary']['mean_net_pct'])}; "
        f"diff {pct(diff * 100)} CI [{pct(lo * 100)}, {pct(hi * 100)}]")
    say(f"H1 VERDICT: {'SUPPORTED' if h1_pass else 'NOT SUPPORTED'} "
        f"(needs CI > 0 and residual net > 0)")
    h2_pass = bool(r["summary"]["mean_abs_net_beta"] < c["summary"]["mean_abs_net_beta"]
                   and abs(c["summary"]["mean_net_beta"]) > 0.10)
    say(f"H2 primary: mean |net beta| residual {r['summary']['mean_abs_net_beta']:.3f} vs "
        f"conventional {c['summary']['mean_abs_net_beta']:.3f}; conventional mean "
        f"{c['summary']['mean_net_beta']:+.3f}")
    say(f"H2 VERDICT: {'SUPPORTED' if h2_pass else 'NOT SUPPORTED'}")

    # extra context: residual vs conventional at other horizons and 2.86 bps
    say("\nSecondary summary (net mean per period):")
    for name, form, hold, weight in specs:
        for cost in (18.0, 2.86):
            r2 = runs[(name, cost, "residual")]["summary"]
            c2 = runs[(name, cost, "conventional")]["summary"]
            d, lo2, hi2, _ = paired_ci(
                runs[(name, cost, "residual")]["periods"]["net"].to_numpy(float),
                runs[(name, cost, "conventional")]["periods"]["net"].to_numpy(float))
            say(f"  {name:14} {cost:5.2f} bps  residual {pct(r2['mean_net_pct'])} "
                f"conventional {pct(c2['mean_net_pct'])} diff {pct(d * 100)} "
                f"[{pct(lo2 * 100)}, {pct(hi2 * 100)}] "
                f"volR {r2['perf_ann_vol'] * 100:.2f}% volC {c2['perf_ann_vol'] * 100:.2f}%")
    return {"runs": runs, "h1_pass": h1_pass, "h2_pass": h2_pass,
            "diff": diff, "ci": (lo, hi)}


def h3(panel: pe.Panel) -> dict:
    say("\n" + "=" * 78)
    say("H3  OU SCREEN (Fargaly 2026)")
    say("=" * 78)
    sim = pe.simulate_screen()
    say(f"null simulation: {sim['paths']:,} paths per process, L=60, 1 factor, "
        f"200 factor draws x 500 names, seed {SEED}")
    say(f"  in-sample residual (bridge): retain {sim['keep_rate_bridge'] * 100:.2f}% "
        f"(se {sim['se_bridge_pp']:.3f} pp), mean tau {sim['mean_tau_bridge']:.3f}, "
        f"median tau {sim['median_tau_bridge']:.3f}, median kappa "
        f"{sim['median_kappa_bridge']:.2f}")
    say(f"  unconstrained random walk:   retain {sim['keep_rate_rw'] * 100:.2f}% "
        f"(se {sim['se_rw_pp']:.3f} pp), mean tau {sim['mean_tau_rw']:.3f}, "
        f"median kappa {sim['median_kappa_rw']:.2f}")
    rep_ok = bool(sim["keep_rate_bridge"] > 0.95 and 0.65 < sim["keep_rate_rw"] < 0.90)
    say(f"  simulation replication: {'PASS' if rep_ok else 'FAIL'} "
        f"(bridge > 95% and random walk 65-90%)")

    real = pe.screen_panel(panel)
    real["daily"].to_csv(DATA / "paper_backtests_ou_daily.csv", index=False)
    say(f"\nreal panel: {real['n_stock_days']:,} stock-days over {real['n_days']} days")
    say(f"  pooled retention {real['pooled_keep_rate'] * 100:.2f}%  "
        f"day-equal {real['day_equal_keep_rate'] * 100:.2f}%  "
        f"(old null {sim['keep_rate_bridge'] * 100:.2f}%)")
    say(f"  mean tau {real['mean_tau']:.3f}, median tau {real['median_tau']:.3f}, "
        f"median kappa {real['median_kappa']:.2f}")
    lo, hi = real["mean_tau_day_ci"]
    say(f"  day-mean tau {real['mean_tau_day']:.3f} block-bootstrap 95% CI [{lo:.3f}, {hi:.3f}] "
        f"(null mean tau {sim['mean_tau_bridge']:.3f})")

    uns = pe.backtest_reversal(panel, mode="residual", formation=5, hold=5,
                               weight="decile", cost_bps=18.0, screen=False)
    scr = pe.backtest_reversal(panel, mode="residual", formation=5, hold=5,
                               weight="decile", cost_bps=18.0, screen=True)
    diff, lo2, hi2, _ = paired_ci(scr["periods"]["net"].to_numpy(float),
                                  uns["periods"]["net"].to_numpy(float))
    su, ss = uns["summary"], scr["summary"]
    say(f"\nscreen effect on weekly residual reversal (18 bps): periods "
        f"{len(uns['periods'])} vs {len(scr['periods'])}")
    say(f"  no screen: net {pct(su['mean_net_pct'])} Sharpe {su['perf_sharpe']:+.2f} "
        f"turn {su['mean_turnover']:.2f} names {uns['periods']['n_names'].mean():.1f}")
    say(f"  screened:  net {pct(ss['mean_net_pct'])} Sharpe {ss['perf_sharpe']:+.2f} "
        f"turn {ss['mean_turnover']:.2f} names {scr['periods']['n_names'].mean():.1f}")
    say(f"  paired screened - unscreened: {pct(diff * 100)} "
        f"95% CI [{pct(lo2 * 100)}, {pct(hi2 * 100)}]")
    adopt = bool(ss["mean_net_pct"] > su["mean_net_pct"]
                 and ss["perf_sharpe"] > su["perf_sharpe"] and lo2 > 0)
    say(f"H3 VERDICT: {'ADOPT SCREEN' if adopt else 'DO NOT ADOPT SCREEN'} "
        f"(needs net mean and Sharpe higher and CI > 0)")
    return {"sim": sim, "real": real, "rep_ok": rep_ok, "adopt": adopt,
            "screen_periods": scr["periods"]}


def h4(panel: pe.Panel) -> dict:
    say("\n" + "=" * 78)
    say("H4  TSI MEAN REVERSION (Requejo 2023)")
    say("=" * 78)
    base = {}
    for sym in ("SPY", "QQQ"):
        run = pe.tsi_backtest(panel, symbol=sym, threshold=-25.0, rsi_threshold=30.0,
                              hold=5, cost_bps=18.0)
        base[sym] = run
        m, bh = run["metrics"], run["buy_hold"]
        ntr = len(run["trades"])
        say(f"\n{sym} base: TSI(25,13)<-25 & RSI(14)<30, next-open, hold 5, 18 bps")
        say(f"  trades {ntr}  gross mean {run['trades']['gross_pct'].mean() if ntr else float('nan'):+.3f}%  "
            f"net mean {run['trades']['net_pct'].mean() if ntr else float('nan'):+.3f}%  "
            f"win {(run['trades']['net_pct'] > 0).mean() * 100 if ntr else float('nan'):.1f}%")
        say(f"  strategy: {fmt_metrics(m)}")
        say(f"  buy-hold: {fmt_metrics(bh)}")
    verdicts = {}
    for sym in ("SPY", "QQQ"):
        m = base[sym]["metrics"]
        bh = base[sym]["buy_hold"]
        ntr = len(base[sym]["trades"])
        verdicts[sym] = bool(ntr >= 10
                             and m.get("ann_return", -9) > bh.get("ann_return", 9)
                             and m.get("sharpe", -9) > bh.get("sharpe", 9))
    say("\nSensitivity grid (net annual return %, net Sharpe; n trades):")
    rows = []
    for sym in ("SPY", "QQQ"):
        for thr in (-10.0, -25.0, -40.0):
            for hold in (1, 5, 10):
                for rs in (None, 30.0):
                    run = pe.tsi_backtest(panel, symbol=sym, threshold=thr,
                                          rsi_threshold=rs, hold=hold, cost_bps=18.0)
                    m = run["metrics"]
                    ntr = len(run["trades"])
                    rows.append({"symbol": sym, "threshold": thr, "rsi": rs,
                                 "hold": hold, "trades": ntr,
                                 "ann_return": m.get("ann_return"),
                                 "sharpe": m.get("sharpe"),
                                 "max_drawdown": m.get("max_drawdown"),
                                 "gross_mean": run["trades"]["gross_pct"].mean() if ntr else np.nan})
                    say(f"  {sym} TSI<{thr:.0f} RSI<{rs if rs else '-':>2} hold {hold:2d}: "
                        f"n {ntr:3d}  ann {m.get('ann_return', float('nan')) * 100:+6.2f}%  "
                        f"Sharpe {m.get('sharpe', float('nan')):+5.2f}  "
                        f"maxDD {m.get('max_drawdown', float('nan')) * 100:+6.2f}%")
    pd.DataFrame(rows).to_csv(DATA / "paper_backtests_tsi_grid.csv", index=False)
    # floor cost on base
    say("\nBase cost comparison:")
    for sym in ("SPY", "QQQ"):
        for cost in (0.0, 2.86, 18.0):
            run = pe.tsi_backtest(panel, symbol=sym, threshold=-25.0, rsi_threshold=30.0,
                                  hold=5, cost_bps=cost)
            m = run["metrics"]
            say(f"  {sym} cost {cost:5.2f} bps: ann {m.get('ann_return', float('nan')) * 100:+6.2f}%  "
                f"Sharpe {m.get('sharpe', float('nan')):+5.2f}  n {len(run['trades'])}")
    h4_pass = bool(verdicts["SPY"] and verdicts["QQQ"])
    say(f"H4 VERDICT: {'SUPPORTED' if h4_pass else 'NOT SUPPORTED'} "
        f"(needs both SPY and QQQ net return and net Sharpe above buy-and-hold, >=10 trades)")
    return {"base": base, "verdicts": verdicts, "pass": h4_pass}


def h5(panel: pe.Panel) -> dict:
    say("\n" + "=" * 78)
    say("H5  CROSS-CHECK WITH OUR GAP-FADE BOOK (descriptive)")
    say("=" * 78)
    cc = pe.fade_crosscheck(panel)
    cc["trades"].to_csv(DATA / "paper_backtests_fade_decomp.csv", index=False)
    say(f"trades {len(cc['trades'])}, sessions {cc['trades']['session'].nunique()}")
    a = cc["reg_a"]
    say(f"(a) session mean pnl (%) on SPY same-day return (%): slope "
        f"{a.get('beta_pct_per_spy_pct', float('nan')):+.3f} (se {a.get('se', float('nan')):.3f}, "
        f"t {a.get('t', float('nan')):+.2f}, n {a.get('n_sessions', 0)})")
    b = cc["reg_b"]
    say("(b) book net beta = mean(side * 60d beta):")
    say(f"    mean {b.get('mean_net_beta', float('nan')):+.3f} sd {b.get('sd_net_beta', float('nan')):.3f}; "
        f"vs SPY gap slope {b.get('slope_gap', float('nan')):+.3f} (se {b.get('se_gap', float('nan')):.3f}), "
        f"corr {b.get('corr_gap', float('nan')):+.3f}")
    say(f"    vs prior-day SPY slope {b.get('slope_prev', float('nan')):+.3f} "
        f"(se {b.get('se_prev', float('nan')):.3f}), corr {b.get('corr_prev', float('nan')):+.3f}, "
        f"n {b.get('n_sessions', 0)}")
    d = cc["decomp"]
    say("(c) gap decomposition gap = beta * SPY gap + residual gap:")
    say(f"    n {d['n_trades']}, median factor share {d['median_factor_share']:.3f}, "
        f"share with factor share >= 0.5: {d['share_factor_ge_half'] * 100:.1f}%")
    say(f"    mean |gap| {d['mean_abs_gap']:.3f}pp, mean |residual gap| "
        f"{d['mean_abs_resid_gap']:.3f}pp")
    say(f"    Spearman pnl vs |gap| {d['spearman_pnl_abs_gap']:+.3f}; "
        f"vs |residual gap| {d['spearman_pnl_abs_resid_gap']:+.3f}")
    say(f"    pnl factor share >=0.5: n {d['n_hi']} mean {pct(d['mean_pnl_hi'])}; "
        f"<0.5: n {d['n_lo']} mean {pct(d['mean_pnl_lo'])}; "
        f"diff {pct(d['delta_hi_minus_lo'])} 95% CI "
        f"[{pct(d['delta_ci'][0])}, {pct(d['delta_ci'][1])}]")
    say("H5: descriptive only, no verdict and no rule/book change")

    # forward state from the stored files
    fwd = pd.read_csv(DATA / "fade_book_fwd.csv")
    ge6 = pd.read_csv(DATA / "ge6_forward_log.csv")
    say("\nStored forward state at this run:")
    say(f"  fade_book_fwd.csv: {len(fwd)} trades / {fwd['session'].nunique()} sessions, "
        f"mean pnl {fwd['pnl'].mean():+.3f}% (gross)")
    say(f"  ge6_forward_log.csv: {len(ge6)} trades / {ge6['session'].nunique()} sessions, "
        f"mean gross {ge6['gross'].mean():+.3f}%, mean net {ge6['net'].mean():+.3f}%")
    return cc


def main() -> int:
    for p in (pe.UNIVERSE_CSV, pe.CACHE, pe.FWD, pe.BOOK):
        if not p.exists():
            print(f"missing input: {p}")
            return 2
    panel = pe.load_panel()
    say("PAPER BACKTESTS - four mean-reversion papers on the local daily panel")
    say(f"dates {panel.dates[0].date()} .. {panel.dates[-1].date()}  sessions {len(panel.dates)}  "
        f"symbols {len(panel.symbols)} (503 S&P snapshot + SPY + QQQ)")
    R = panel.returns
    big = []
    for s in panel.symbols:
        if s in ("SPY", "QQQ"):
            continue
        rr = R[s].dropna()
        for dte, val in rr[rr.abs() > 0.45].items():
            big.append((str(dte.date()), s, round(float(val) * 100, 1)))
    say(f"daily moves >45% after cleaning: {sorted(big)}")
    say("data: data/cache (split-adjusted) + scaled data/cache_fwd tail; SNDK 9.5:1 "
        "split adjusted; current-index universe = survivorship bias; factor = SPY only; "
        "lookback 60 sessions; costs 18 bps stress / 2.86 bps floor")
    say("pre-registration is the docstring of paper_backtests.py, written before this run")

    h1_h2(panel)
    h3(panel)
    h4(panel)
    h5(panel)

    OUT_TXT.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    OUT_LOG.parent.mkdir(exist_ok=True)
    OUT_LOG.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    print(f"\nwrote {OUT_TXT.relative_to(ROOT)} and {OUT_LOG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

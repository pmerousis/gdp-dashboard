# Four mean-reversion papers: analysis, backtest engine and cross-check

**Date:** 2026-12-20.
**Status:** study only. No rule, threshold, book, forward log or trial-ledger row
was changed. The engine and tests are in new files (`paper_engine.py`,
`paper_backtests.py`, `paper_data_check.py`); nothing existing was edited except
a README pointer and the data note below.

Papers read:

1. Blitz, Huij, Lansdorp & Verbeek (2012), "Short-Term Residual Reversal".
2. Huij & Lansdorp (2017), "Residual Momentum and Reversal Strategies Revisited".
3. Fargaly (2026), "Screening for Mean Reversion in Statistical Arbitrage: Size,
   Power, and the Limits of Per-Name Identification".
4. Requejo (2023), "Efficacy of a Mean Reversion Trading Strategy Using True
   Strength Index (TSI)".

---

## 1. What each paper says

| paper | claim | evidence | caveats that matter here |
|---|---|---|---|
| **Short-Term Residual Reversal** (BHLV 2012) | Conventional short-term reversal has dynamic Fama-French exposures; ranking on residual returns removes them and roughly doubles risk-adjusted return. | US stocks 1929-2010. Residual reversal 90 bps/month vs conventional 69 bps; Sharpe 1.20 vs 0.57. 1990-2010: conventional gross 25 bps/month, residual gross 102 bps, net 66 bps after Keim-Madhavan costs; break-even 56 bps round trip. Largest 500/100 stocks: residual net 60/73 bps. | 36-month rolling FF3 regression, residual standardised by 36-month volatility, monthly rebalance. Costs are a model, not NBBO quotes. The edge is a diversified monthly cross-section, not an event trade. |
| **Residual Momentum and Reversal Strategies Revisited** (Huij & Lansdorp 2017) | The BHLV findings hold across regions and after publication (2009-2015). | 1986-2008 US: conventional reversal 4.4%/yr, vol 19.9%; residual reversal 11.1%/yr, vol 9.4%. Residual momentum 13.1%/yr vs conventional 16.1%, but vol 10.3% vs 21.6% (return-to-risk 1.28 vs 0.74). Lower time-varying factor exposure is the mechanism. | The note is stronger on risk reduction than on raw return: residual momentum earns less than conventional momentum in trending years (2010-2015). No single-name intraday evidence. |
| **Screening for Mean Reversion in Statistical Arbitrage** (Fargaly 2026) | The common OU screen on a 60-day cumulative residual is an unlabelled Dickey-Fuller test on a Brownian bridge; it retains almost everything, and a correctly sized test has almost no power at 60 days. Pooled reversion is real (half-life ~22 business days) but not identified name by name. | Simulation: 98.65% retention under the in-sample residual construction (78.11% under an unconstrained random walk). At a 15-day half-life a 5% test rejects 6.1% of the time; 80% power needs 500-750 observations. 11.0m US stock-days 1999-2026: 98.85% retained vs 98.65% null; pooled tau mean -2.0036 vs null -1.959; half-life 22 days (20-26). Economic: net Sharpe 1.08 with no screen, 1.05 with the conventional screen, 0.12 with a 5% test; annual turnover 122, 129, 564. | The screen is mechanical bias, not evidence of reversion. The paper's point about multiple testing after selection matches our ledger discipline. It is about residual stat-arb, not gap events. |
| **Efficacy of a Mean Reversion Trading Strategy Using TSI** (Requejo 2023) | A TSI + RSI long-only mean-reversion rule on SPY/QQQ earns high risk-adjusted returns. | SPY/QQQ 1996-2022; in-sample 2000-2018, out-of-sample 1996-1999 and 2019-2022, paper trading 2023. Reported SPY 1996-2023: 17.36%/yr, Sharpe 1.43, max drawdown -14.87%, vol 11.8%, vs buy-and-hold 7.55%/yr, Sharpe 0.55, drawdown -56.47%. Signals at the close, execution at the next open, average hold about 5 days. | **The exact rules are not in the paper**: TSI/RSI thresholds, exit rule, extra indicators and costs are not stated. The walk-forward table labels most overlapping 3-year windows "In Sample". No transaction costs. Not reproducible exactly. |

---

## 2. What was built

### 2.1 Engine (`paper_engine.py`)

A standalone library. No old script, scanner, settler, book or ledger is
imported or modified.

- **Data panel.** `load_panel()` builds daily open/close for the 503 names in
  the pinned `data/sp500_symbols.csv` plus SPY and QQQ, 533 sessions
  (2024-11-04..2026-12-18). `data/cache` (split-adjusted) is used through
  2026-11-02; the `data/cache_fwd` tail is scaled to the last `data/cache`
  close. SNDK's 9.5:1 split on 2026-11-20 is adjusted by dividing pre-split
  prices by 9.5. The CRWD 4:1 split is already adjusted in `data/cache`.
- **Factor residuals.** `fit_window()`: cross-sectional OLS with intercept of
  each stock's daily return on SPY over the trailing 60 sessions.
  `signal_at()`: residual signal is the sum of the last `formation` residual
  days divided by the residual standard deviation over the window (BHLV
  standardisation); conventional signal is the raw formation return; systematic
  signal is beta times the factor's formation return. All signals use data up
  to the close of the signal date only.
- **Reversal backtest.** `backtest_reversal()`: non-overlapping formation/hold
  periods, equal-weight bottom/top decile (0.5 long + 0.5 short) or BHLV linear
  weights (1/99-winsorised signal, weights proportional to minus the demeaned
  signal). Cost = one-way traded notional times half the round-trip bps.
  Reports gross/net per period, turnover, net beta `sum(w * beta)` at
  formation, and a daily return series for Sharpe, drawdown and factor beta.
- **OU screen.** `ar1_screen_stats()`: AR(1) on the cumulative residual;
  `kappa = -ln(b) * 252`, conventional threshold `kappa > 8.4` (b < 0.9672).
  `screen_panel()` runs this for every 60-day window and every stock.
  `simulate_screen()` runs the Fargaly null (200 factor draws x 500 names =
  100,000 paths) for both the in-sample residual construction and an
  unconstrained random walk.
- **TSI rule.** `tsi()` (double-smoothed momentum, EMA spans 25 and 13),
  `rsi()` (Wilder 14), `tsi_backtest()`: long only when TSI < threshold (and
  RSI < threshold if used), signal at close, next-open entry, close exit after
  `hold` sessions, non-overlapping, round-trip cost.
- **Fade cross-check.** `fade_crosscheck()`: rolling 60-day beta of each fade
  trade's name on SPY, book net beta per session, gap decomposition
  `gap = beta * SPY gap + residual gap`, and a factor-share split.
- `python3 paper_engine.py --selfcheck` passes: the synthetic cumulative
  residual ends at zero, the screen keeps >95% of bridges and 60-95% of random
  walks, TSI/RSI stay in range, and the synthetic backtests return finite
  results.

### 2.2 Pre-registered tests (`paper_backtests.py`)

The docstring holds the hypotheses and decision rules, written before the
first run. Summary:

- **H1** residual reversal beats conventional reversal, monthly decile at
  18 bps: supported if the paired bootstrap 95% CI of the difference is above
  zero and residual net > 0.
- **H2** residual reversal has lower `mean |net beta|` than conventional, and
  conventional `|mean net beta| > 0.10`.
- **H3** OU screen: replicate bridge/random-walk retention; measure real panel
  retention and tau; adopt the screen for the weekly residual book only if net
  mean and Sharpe are both higher and the paired CI is above zero.
- **H4** TSI: on both SPY and QQQ, net annual return and net Sharpe above
  buy-and-hold and at least 10 trades.
- **H5** fade cross-check: descriptive only, no threshold, no verdict.

### 2.3 Data adaptation and limits (stated before the run)

- Local daily history is **533 sessions**, not 1929-2010; monthly tests have
  22 non-overlapping periods. This has little power.
- The factor model is **SPY only** (no FF3/SMB/HML, no book equity, no 36-month
  history). The papers use FF3 and 36-month regressions.
- The universe is the current S&P 500 snapshot: **survivorship bias** remains.
- Costs are flat 18 bps (stress) and 2.86 bps (tick-floor lower bound); no
  short borrow, no market impact.
- The TSI rules are a **paper-style implementation**: the paper does not give
  thresholds, exits or costs.
- **Data issue found while building the panel.** `data/cache_ext` and
  `data/cache_fwd` daily bars differ from `data/cache` by near-constant factors
  over multi-day segments in 2026-05-04..2026-09-03 for nine names. The
  cache/reference ratios are APH 0.500, CRWD 0.250, CVNA 0.200, DD 3.000,
  FDX 0.806, HON 1.049, KLAC 0.100, MNST 0.500, SPGI 0.946. Six other names
  (AEE, AMD, DELL, HONA, KEYS, ORCL) have one day over 1% each. The cause is
  not established. The new engine never uses those segments, and
  `python3 paper_data_check.py` now guards the fault (exit 0 on the documented
  state, exit 1 on a new or changed fault). Existing books were **not**
  changed.
- **The 5-minute feed carries the same fault (checked 2026-12-20).**
  `paper_5m_check.py` shows the last 5-minute bar close equals the
  `cache_ext` daily close on every fault date for all nine names (78 bars per
  date). The fade book touches four rows of these names: boundary rows FDX
  2026-05-04 and CRWD 2026-07-02 have wrong overnight returns (CRWD 2026-07-02
  is the already-disclosed 4:1 split); interior CRWD rows 2026-05-27 and
  2026-06-04 sit in a constant-factor segment, so their percentage gaps and P&L
  are unchanged. The forward book has zero rows on the nine names. No book was
  edited; see §3.6.

---

## 3. Results

Raw output: `data/paper_backtests.txt` and `logs/paper_backtests.log`.

### 3.1 H1 and H2: residual vs conventional reversal

Primary test: monthly (21-session formation, 21-session hold), equal-weight
deciles, 18 bps, 22 periods.

| strategy | gross/period | net/period | vol | Sharpe | max DD | turnover | mean net beta | mean \|net beta\| |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| residual | -0.152% | **-0.319%** | 12.24% | -0.31 | -19.91% | 1.85 | +0.003 | 0.245 |
| conventional | -0.149% | **-0.298%** | 16.36% | -0.23 | -32.97% | 1.66 | -0.092 | 0.370 |

Paired residual minus conventional: **-0.021%/month, 95% CI [-1.341%, +1.235%]**.

- **H1 VERDICT: NOT SUPPORTED.** Residual net return is not above zero at
  18 bps and the difference CI includes zero. Both strategies lose gross in
  this 2025-2026 sample; the 18 bps cost takes about 0.17%/month off residual
  and 0.15%/month off conventional because turnover is ~1.7-1.9 gross per
  month. At the 2.86 bps floor: residual -0.179%, conventional -0.173%, CI
  [-1.327%, +1.251%]. Weekly and linear-weight variants are also negative for
  residual; weekly conventional at the floor is +0.049% but the difference CI
  [-0.333%, +0.147%] includes zero. This does not overturn BHLV's long-run
  result; it is a short local sample with a weaker factor model and no
  evidence for the return claim here.
- **H2 VERDICT: NOT SUPPORTED by the rule, but the risk direction matches
  BHLV.** Residual `mean |net beta|` is 0.245 vs 0.370 (34% lower), vol is
  12.24% vs 16.36%, and daily market beta is 0.142 vs 0.228. The conventional
  book's net beta correlates -0.752 with the prior formation factor return; the
  residual book's correlation is -0.197. The formal rule also required
  conventional `|mean net beta| > 0.10`; it is -0.092, so the rule fails on
  that clause. The direction (less dynamic factor exposure, lower risk) is
  exactly what the paper predicts.

### 3.2 H3: OU screen

Null simulation (100,000 paths, L=60, one factor):

| process | retention | mean tau | median tau | median kappa |
|---|---:|---:|---:|---:|
| in-sample residual (bridge) | **98.68%** (se 0.036 pp) | -1.960 | -1.880 | 31.18 |
| unconstrained random walk | **77.97%** (se 0.131 pp) | -1.525 | - | 18.68 |

Replication **PASS**: the construction retains almost everything (98.68% vs
Fargaly's 98.65%) while a random walk retains 77.97% (paper: 78.11%).

Real panel: **236,251 stock-days over 473 days**. Pooled retention **99.01%**
(day-equal 99.01%) against the 98.68% null. Mean tau **-1.977** (day-mean
block-bootstrap 95% CI [-2.045, -1.902]) vs null mean -1.960; median kappa
31.50, i.e. an implied median half-life of about 5.5 business days, matching
the paper's null median of 5.6 days. The CI includes the null mean: no
significant pooled shift on this short sample.

Screen effect on the weekly residual reversal book at 18 bps (94 periods):

| book | net/period | Sharpe | turnover | mean names |
|---|---:|---:|---:|---:|
| no screen | -0.176% | -0.81 | 1.81 | 499.5 |
| screened (kappa > 8.4) | -0.156% | -0.71 | 1.81 | 494.6 |

Paired screened minus unscreened: **+0.020%/week, 95% CI [+0.001%, +0.040%]**.

**H3 VERDICT: ADOPT SCREEN for this engine variant** (all three pre-registered
conditions are met: net mean higher, Sharpe higher, CI above zero). Read this
carefully:

- Both books lose money at 18 bps. The screen improves a losing strategy by
  about 2 bps per week; it does not create an edge.
- The screen keeps 99.01% of stock-days, so it is close to a no-op; a 0.5-name
  average reduction with the same turnover. This is not evidence against
  Fargaly: his main points (98.65% retention on noise, no per-name power)
  replicated almost exactly.
- The pre-registered rule did not require the book to be profitable, which is
  a weakness of that rule. No live rule, fade book, or ledger is changed by
  this verdict.

### 3.3 H4: TSI mean reversion

Base rule: TSI(25,13) < -25 and RSI(14) < 30, next-open entry, close exit after
5 sessions, 18 bps round trip, 60-session warm-up.

| ETF | trades | net mean/trade | net annual return | net vol | net Sharpe | net max DD | buy-hold annual | buy-hold Sharpe | buy-hold max DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| SPY | 4 | +3.06% | +6.49% | 9.46% | +0.71 | -4.38% | +10.62% | +0.65 | -19.00% |
| QQQ | 5 | +4.33% | +11.75% | 11.05% | +1.06 | -4.25% | +14.89% | +0.69 | -22.88% |

- **H4 VERDICT: NOT SUPPORTED.** Neither ETF beats buy-and-hold on annual
  return, and each has only 4-5 trades vs the required 10. Net Sharpe is
  higher and drawdown much lower (the rule is in cash most of the time), but
  the pre-registered rule needs both return and Sharpe above buy-and-hold.
- Costs barely matter here because there are so few trades: at 0 bps SPY is
  +6.90% / Sharpe +0.75; at 2.86 bps +6.83% / +0.74; at 18 bps +6.49% / +0.71.
  QQQ: +12.29% / +1.10 gross, +11.75% / +1.06 net at 18 bps.
- Sensitivity is unstable and thin: SPY with no RSI filter, threshold -10,
  hold 1 has 44 trades and -8.91%/yr (Sharpe -1.30), while the same with
  RSI < 30 has 7 trades and +6.08%/yr; threshold -40 gives zero trades. This is
  a short sample and the paper's exact rules are missing, so this is not a
  replication. It cannot support the paper's 17.36% CAGR / 1.43 Sharpe claim,
  and it does not reject it either.

### 3.4 H5: cross-check with our gap-fade book

On the 344-trade / 114-session fade book, rolling 60-day beta on SPY:

- **(a) Book P&L vs SPY same-day return.** Session mean pnl on SPY same-day
  return: slope **+0.118** per 1% SPY move (se 0.240, t +0.49, n 114). Not
  separable from zero: the book's realized same-day P&L is not simply a market
  beta in this sample.
- **(b) Holdings' net beta is dynamic.** Book net beta = mean(side x beta):
  mean **-0.351**, sd 1.413. On SPY overnight gap: slope **-0.888** per 1% gap
  (se 0.186), correlation **-0.424**. On prior-day SPY return: slope -0.047
  (se 0.122), correlation +0.116. The book is more net short beta when the
  index gaps up (and more net long when it gaps down). That is the kind of
  conditional factor exposure BHLV describe; the mean net beta is also
  negative, i.e. the shorted gap-up names have higher average beta than the
  bought gap-down names. It does not show up in same-day P&L here, but the
  holdings are not factor-neutral.
- **(c) The gaps are almost entirely idiosyncratic.** Median factor share
  `|beta * SPY gap| / |gap|` is **5.5%**; only **5.2%** of trades have factor
  share >= 0.5. Mean |gap| 8.160pp vs mean |residual gap| 7.287pp. Spearman
  rank correlation of pnl with |gap| is +0.131; with |residual gap| +0.148.
  Factor-driven trades (share >= 0.5): n = 18, mean +0.161%; residual-driven:
  n = 325, mean +0.440%; difference -0.279%, 95% session-bootstrap CI
  [-3.836%, +0.766%]. The sign is in the residual-reversal direction, but the
  factor-driven bucket is too small to conclude.

**H5 is descriptive; no verdict, no rule change.** The gap fade is a
short-horizon individual-stock reversal of mostly idiosyncratic overnight
moves, and its holdings carry a dynamic market-beta tilt even though the
same-day P&L beta is not significant.

Forward state at the same run (from the stored files):

- `data/fade_book_fwd.csv`: 36 trades / 15 sessions, mean gross +0.069%.
- `data/ge6_forward_log.csv`: 13 trades / 9 sessions, mean gross -0.468%,
  mean net -0.497%.
- The F3 gate (40 trades / 20 sessions) is not reached; T1 (real NBBO cost) is
  still blocked; the trial ledger stays at N = 433.

### 3.5 H1/H2 robustness: lookback and factor choice

Pre-registered 2026-12-20 (`paper_robustness.py`; raw output
`data/paper_robustness.txt`; log `logs/paper_robustness_1220.log`). Same panel,
monthly 21/21 decile, 18 bps, paired bootstrap seed 20261220. The equal-weight
market factor is the daily mean return of the 503 stocks (SPY/QQQ excluded).

| run | periods | strategy | net/period | gross/period | vol | Sharpe | mean \|net beta\| |
|---|---:|---|---:|---:|---:|---:|---:|
| A: 120-session lookback, SPY factor | 19 | residual | -0.131% | +0.032% | 12.48% | -0.13 | 0.309 |
| | | conventional | -1.196% | -1.051% | 15.85% | -0.91 | 0.404 |
| B: 60-session equal-weight factor | 22 | residual | -0.571% | -0.404% | 12.59% | -0.52 | 0.180 |
| | | conventional | -0.293% | -0.143% | 16.33% | -0.22 | 0.271 |

Paired residual minus conventional: A **+1.065%/month, 95% CI [+0.437%, +1.731%]**;
B **-0.279%, 95% CI [-1.713%, +1.063%]**.

- **H2 risk robustness: PASS.** Residual `mean |net beta|` and annualised vol
  are lower than conventional in both alternatives (A 0.309 vs 0.404 and
  12.48% vs 15.85%; B 0.180 vs 0.271 and 12.59% vs 16.33%). The direction of
  the risk result does not depend on the 60-session window or SPY vs
  equal-weight factor in these two runs.
- **H1 robustness: CHANGED (pre-registered label).** The 120-session lookback
  gives a paired difference CI above zero (+1.065%; residual loses much less
  than conventional, -0.131% vs -1.196%). The 60-session equal-weight factor
  gives a CI that includes zero (-0.279%). Residual still loses net at 18 bps
  in both runs (-0.131% and -0.571%), so the primary H1 verdict (NOT SUPPORTED,
  needs residual net > 0 and CI > 0) is unchanged. With 19-22 monthly periods
  this is a window-sensitivity note, not support for H1.

### 3.6 5-minute feed and fade-book exposure

`paper_5m_check.py` (decision rule in its docstring; PASS, exit 0; log
`logs/paper_5m_check_1220.log`):

- **The 5-minute feed has the same fault.** For all nine names, the last
  5-minute regular-hours bar close equals the `cache_ext` daily close on every
  fault date (max |ratio - 1| = 0.00000; 78 bars per date). The earlier §4.4
  statement that the 5-minute book feeds were unaffected was wrong and is
  corrected here.
- **Fade book touches four rows (not edited).** Boundary rows: FDX 2026-05-04
  (SHORT, gap +19.63%, pnl +3.804%) and CRWD 2026-07-02 (already-disclosed
  4:1 split, gap -75.24%, pnl +0.519%) have corrupt overnight returns; their
  gross sum is +4.323% ($+432 on $10k). Interior rows: CRWD 2026-05-27
  (LONG, gap -4.57%, pnl -1.953%) and CRWD 2026-06-04 (LONG, gap -9.79%, pnl
  +4.785%) are inside a constant-factor segment, so percentage gaps and P&L
  are valid.
- **Forward book touches none.** Zero rows on the nine names; its window
  starts 2026-11-25, after every fault window.

### 3.7 H3 robustness: the screen verdict does not hold across alternatives

Pre-registered 2026-12-21 (`paper_h3_robustness.py`; raw output
`data/paper_h3_robustness.txt`; log `logs/paper_h3_robustness_1221.log`). H3
was the only paper-engine verdict labelled ADOPT, and it rested on a paired
screened-minus-unscreened gain of +0.020%/week with a CI lower bound of
+0.001% while both books lost money. The same weekly 5/5 decile residual
reversal is run with the screen on and off in three alternatives, paired
10,000-draw bootstrap seed 20261221:

| run | periods | unscreened net / Sharpe | screened net / Sharpe | paired diff, 95% CI |
|---|---:|---|---|---|
| A: floor cost 2.86 bps, SPY factor | 94 | -0.039% / -0.17 | -0.019% / -0.08 | **+0.020% [+0.002%, +0.040%]** |
| B: 120-session lookback, SPY factor | 82 | -0.082% / -0.38 | -0.096% / -0.43 | -0.014% [-0.072%, +0.043%] |
| C: 60-session equal-weight factor | 94 | -0.136% / -0.66 | -0.132% / -0.64 | +0.004% [-0.013%, +0.022%] |

- **H3 screen robustness: NOT ROBUST.** The pre-registered rule needs screened
  net mean and Sharpe higher and the paired CI above zero in all three
  alternatives; only A meets it. Under a 120-session lookback the screen
  removes more names (499 to 430) and lowers net mean and Sharpe; under the
  equal-weight factor the difference (+0.004%) has a CI spanning zero. The
  primary H3 verdict (ADOPT SCREEN for the engine variant, 60-session SPY
  factor, 18 bps) is unchanged; this is a robustness label on it.
- **Profitability: LOSING IN ALL THREE.** The screened book's net mean is
  below zero in A (-0.019%), B (-0.096%) and C (-0.132%). The primary H3 rule
  had no profitability clause; the gain was never a profitable strategy.

---

## 4. How the papers relate to and oppose our work

### 4.1 Where they agree with what we already found

- **Residual reversal and our gap fade.** Our book fades overnight gaps, and
  94.8% of the trades have less than half of their gap explained by SPY; the
  median factor share is 5.5%. It is therefore much closer to BHLV's residual
  reversal than to a factor bet. The paper's risk mechanism still appears in
  our holdings: net beta becomes more negative as the index gaps up
  (corr -0.424), and the mean net beta is -0.35. That is a concrete, tested
  way the book is not factor-neutral, and it fits the known losing days when
  the index trends against the gaps (`STRATEGY.md` §9 item 6).
- **Cost is the binding constraint, as in BHLV.** In the engine, residual
  reversal's monthly turnover (1.85 gross) costs 0.17%/month at 18 bps, which
  turns a small gross loss into a larger net loss; BHLV report that the
  conventional strategy dies after costs while the residual one survives at a
  56 bps break-even. Our desk's unresolved T1 is exactly this question for the
  fade: the book's break-even is about 45 bps and the 2.86 bps is a lower
  bound, not a measured spread.
- **Fargaly agrees with our no-more-cuts discipline.** The OU screen retains
  98.68% of pure-noise bridges in simulation and 99.01% of real stock-days
  here; its apparent signal is the construction, not reversion. Our repo
  already closed the cut question after four passes, keeps the severity screen
  only as a region (>=6%), and treats the forward log as the only new
  evidence. Fargaly's multiple-testing warning (DSR after selection) matches
  our 433-trial ledger and `deflated_sharpe.py`; it strengthens the case for
  not adding another gap cut or per-name filter.

### 4.2 Where they oppose or warn

- **Fargaly opposes any per-name reversion-speed filter.** A 60-day per-name
  screen cannot identify a 15-day half-life; an 80% power test needs 500-750
  days. If someone proposes filtering gap names by an estimated OU speed or
  "mean-reversion score", this is the evidence against it. Our severity region
  is an event-size condition, not a reversion-speed estimate, so it is not
  the same object; the warning is to keep it simple and not add such a filter.
- **BHLV/Huij-Lansdorp are monthly diversified portfolio results, not an
  intraday event edge.** Our local engine did not reproduce their return
  claim (both strategies lost gross in this 2-year sample, and the difference
  CI spans zero). The risk claim did reproduce in direction (lower vol, lower
  mean |net beta|). Importing the monthly strategy would be a new strategy
  family with 21-day holds and high turnover, not a fix for the fade.
- **The TSI paper is not reproducible as written.** It omits the exact TSI/RSI
  thresholds, exits, extra indicators and costs, and its 1996-2022 sample is
  not available locally (only 533 sessions). Our base rule made 4-5 trades and
  underperformed buy-and-hold on annual return. It also sits on index ETFs,
  not single-name gaps, and our own index tests (SPY first five minutes, index
  kill switch) were null or rejected. Treat it as an unverified claim, not a
  signal to add.
- **All four papers assume cost models or omit costs.** None of them solves
  our measured-cost problem (T1 is owner-blocked by the quotes entitlement).
  None changes the conclusion that the next decision for the desk is cost and
  forward evidence, not another indicator.

### 4.3 What does not change

- No change to `data/fade_book_ext.csv`, `data/fade_book_fwd.csv`,
  `data/ge6_forward_log.csv`, `data/fade_trial_ledger.csv`, `docs/STRATEGY.md`,
  `docs/REVISION.md` or any old study.
- No new trial-ledger row: H1-H4 are evaluated on a different population (the
  daily S&P 500 cross-section and SPY/QQQ), not the gap-fade book; H5 is
  descriptive and creates no trading rule. If any engine result is ever
  promoted to a live strategy, the owner must decide how to book it under
  `docs/TRIAL_LEDGER_POLICY.md`.
- The forward gates (T4 / G2, F3 one-shot at 40 trades over 20 sessions) are
  unchanged.

### 4.4 Possible next steps (not done here)

1. Keep the engine as a study tool. If the owner wants a paper strategy trial,
   pre-register it and add the ledger row **before** running it.
2. T1 (real NBBO spread) remains the decision-changing measurement and needs
   the quotes entitlement from the owner.
3. If a longer daily S&P history is ever added (more than 2 years), rerun
   H1/H2; the current 22 monthly periods cannot settle the residual reversal
   claim. The data issue in `cache_ext`/`cache_fwd` daily bars should be fixed
   at the source before extending the panel; `corporate_action_audit.py`
   (2026-12-21) shows the steps are corporate actions that `data/cache` adjusts
   and `cache_ext` does not. `paper_long_history_check.py` reports NOT
   RUNNABLE (exit 3) on the 533-session local panel, and
   `docs/LONGER_HISTORY_PLAN.md` fixes the data need and the pre-registered
   rerun rule (≥ 120 monthly periods). It affects the 5-minute feed too
   (§3.6): the fade book has 2 boundary rows with corrupt overnight returns and
   2 interior rows with valid percentage returns; the forward book has none.
   Guard done 2026-12-20: `python3 paper_data_check.py` exits 0 on the
   documented nine-name state or on a clean cache and exits 1 on a new or
   changed fault; `python3 paper_5m_check.py` checks the 5-minute/book side.
4. Do not add a per-name reversion-speed filter. If a TSI-like index rule is
   ever pursued, get the exact rules from the author first; our paper-style
   version does not support the claim.

**Promotion gate for a paper strategy.** No paper strategy is registered now
(H1/H2/H4 not supported; H3 is only a tiny gain in a losing book; H5 creates no
rule). Before any paper-engine rule can become a desk trial: (a) the decision
rule, thresholds and costs are written in a new file's docstring before the
first run; (b) the owner approves a ledger row under
`docs/TRIAL_LEDGER_POLICY.md`, naming that study file as the source; (c) the
row is added to `deflated_sharpe.py` (which writes
`data/fade_trial_ledger.csv`) and `docs/FOLLOWUPS.md`, and `ledger_check.py`
passes; (d) the test uses data the engine has not seen. None of (a)-(d) has
been done for any paper result.

---

## 5. Files and reproduce

```bash
python3 paper_engine.py --selfcheck       # PASS, exit 0
python3 paper_backtests.py                # ~15 s, exit 0
python3 paper_robustness.py               # ~10 s, exit 0
python3 paper_h3_robustness.py            # ~8 s, exit 0
python3 paper_data_check.py               # PASS, exit 0
python3 paper_5m_check.py                 # PASS, exit 0
```

Outputs:

| path | what |
|---|---|
| `paper_engine.py` | engine library and selfcheck |
| `paper_backtests.py` | pre-registered tests and decision rules in the docstring |
| `paper_robustness.py` | pre-registered H1/H2 robustness to 120-session lookback and equal-weight factor |
| `paper_h3_robustness.py` | pre-registered H3 screen robustness under floor cost, 120-session lookback and equal-weight factor |
| `paper_5m_check.py` | audit of the 5-minute cache and fade-book rows against the nine-name fault |
| `data/paper_backtests.txt`, `logs/paper_backtests.log` | full result text |
| `data/paper_robustness.txt`, `logs/paper_robustness_1220.log` | robustness result text |
| `data/paper_h3_robustness.txt`, `logs/paper_h3_robustness_1221.log` | H3 screen robustness result text |
| `logs/paper_5m_check_1220.log` | 5-minute/book fault audit log |
| `data/paper_backtests_periods.csv` | every monthly/weekly period for residual and conventional, decile and linear, 18 and 2.86 bps |
| `data/paper_backtests_ou_daily.csv` | daily OU screen retention and tau panel |
| `data/paper_backtests_tsi_grid.csv` | TSI threshold/hold/RSI sensitivity grid |
| `data/paper_backtests_fade_decomp.csv` | 344 fade trades with beta, SPY gap, factor gap, residual gap |

Verdicts: H1 NOT SUPPORTED; H2 NOT SUPPORTED by the rule (risk direction
matches); H3 ADOPT SCREEN for the engine variant (tiny gain in a losing book;
no live change); H4 NOT SUPPORTED; H5 descriptive only. Robustness: H2 risk
result PASS in both alternatives; H1 robustness label CHANGED (120-session
lookback CI > 0, equal-weight CI includes zero; residual net still negative);
H3 screen robustness NOT ROBUST (only the floor-cost run keeps the gain;
screened book loses net in all three alternatives).

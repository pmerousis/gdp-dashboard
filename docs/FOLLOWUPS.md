# Five follow-ups on the fade book

**Date:** 2026-11-28
**Book:** `data/fade_book_ext.csv` — 344 trades, 114 sessions, 196 symbols,
2026-05-04 .. 2026-11-24, $10,000 notional, gross **+0.416%/trade**. Pooled with the
out-of-sample era (§6): **+0.249%/trade**, t=1.47, 492 trades over 174 sessions.
**Status:** new work in new files. No scanner, settler, filter or study was edited,
`data/fade_book_ext.csv` was not touched, and no pre-registered threshold in
`REVISION.md` §4 was changed. Every study below states its decision rule in its own
docstring *before* the run, and the result is reported against that rule.

| # | question | verdict in one line |
|---|---|---|
| 1 | does the top-20 RVOL screen do any work? | no separable work: the book's +0.373 pp pairs with −0.640 pp on the era, pooled +0.045 pp [−0.765, +0.835] |
| 2 | what spread does the book actually face? | bar-based proxies say 7–11 bps round trip (reproduced on the era at 6.7–10.2), all inside T1's TRADABLE band — but the proxies fail their own validity checks |
| 3 | how much cost does each trade survive? | the mean dies at 41.6 bps, and the full book's interval already includes zero at 0 bps; the era is negative before any cost |
| 4 | does the rule work on data it never saw? | no replication, no refutation: −0.138% [−0.874, +0.674]; the long side replicates, the short side flips |
| 5 | what is the Sharpe worth after 433 trials? | DSR ≈ 0.00; two-sample t=1.47, DSR 0.000 even at N=1 |

Files: `rvol_screen_validation.py`, `spread_estimator.py`, `cost_survival.py`,
`fade_oos_pull.py`, `deflated_sharpe.py`, `gap_closure.py` (§7); outputs in `data/fade_rvol_ranks.csv`,
`data/fade_spread_proxy.csv`, `data/fade_cost_curve.csv`,
`data/fade_cost_survival.csv`, `data/fade_book_oos.csv`, `data/fade_trial_ledger.csv`,
plus the era's second-sample outputs `data/fade_rvol_ranks_oos.csv`,
`data/fade_spread_proxy_oos.csv`, `data/fade_cost_curve_oos.csv`,
`data/fade_cost_survival_oos.csv` (§6); logs in `logs/`.

---

## 1. Does the RVOL top-20 screen do any work?

**Script:** `rvol_screen_validation.py` · **log:** `logs/rvol_screen.log` ·
**output:** `data/fade_rvol_ranks.csv` (1,281 ranked candidates)

The screen had never been tested: every study in this repo varies the *fade*, none
asks what happened to the names that missed the volume list. `symbol_panel` already
computes RVOL for the whole universe, so the counterfactual is free — rank the panel,
then apply the identical filters (body ≥ 0.25, gap opposed, |gap| ≥ 3%) to ranks
21–40, 41–80 and 81+.

**Fidelity first, and it passes exactly:** the reconstruction reproduces all 344 book
trades, with a mean P&L difference of 0.0000 pp and correlation 1.0000. Nothing below
is measured on a different rule.

| bucket | n | sessions | mean | 95% CI (clustered) | win | total |
|---|---|---|---|---|---|---|
| 1–20 (the book) | 344 | 114 | **+0.416%** | [−0.078, +0.902] | 54.1% | +$14,306 |
| 21–40 | 179 | 78 | +0.129% | [−0.454, +0.718] | 49.7% | +$2,308 |
| 41–80 | 221 | 77 | −0.146% | [−0.671, +0.360] | 48.0% | −$3,218 |
| 81+ | 537 | 99 | −0.198% | [−0.534, +0.181] | 47.5% | −$10,613 |
| every gap-opposed name, no screen | 1,281 | 136 | +0.022% | [−0.262, +0.316] | 49.6% | +$2,784 |

Paired by session (the mean of the kept names minus the mean of the dropped ones that
same morning): **+0.373 pp** [−0.652, +1.312] against 21–40 over 69 shared sessions,
+0.489 against 41–80, +0.535 against 81+, and **+0.614 pp** [−0.074, +1.288] against
all dropped ranks over 103 sessions. Every one of those intervals touches zero.

**Pre-registered verdict: INCONCLUSIVE.** The ordering is monotone in all four
buckets and in the right direction, the pooled dropped set is −0.123% [−0.456, +0.225],
and the within-session rank correlation is −0.075 [−0.157, +0.005] (better rank, better
trade, just short of significance). The screen is a real cut — a median 6 gap-opposed
names exist per session and the screen keeps a median 2 — but on 114 sessions it is
not separable from the gap rule alone.

**The part that is new and usable:** the screen's value is not uniform across gap
sizes.

| gap band | 1–20 | 21–40 | 41–80 |
|---|---|---|---|
| 3–6% | −0.17% (n=165) | +0.00% (n=120) | −0.07% (n=168) |
| 6–10% | **+0.41%** (n=104) | −0.04% (n=46) | −0.79% (n=44) |
| 10–15% | +1.92% (n=43) | +1.94% (n=9) | +2.57% (n=6) |
| ≥15% | +1.42% (n=32) | +1.75% (n=4) | −0.38% (n=3) |

In 6–10% gaps the volume rank is worth about 1.2 pp per trade (the only cell where it
is); above 10% the fade pays ~+1.9% whether or not the name was in the top 20. Read
together with `REVISION.md` §2 (the cut level is not identifiable), this says the
screen is doing the work that a tighter cut was supposed to do, in the band where the
fade is weakest. It is a hypothesis for the forward log, not a change to the rule.

---

## 2. What spread does the book actually face?

**Script:** `spread_estimator.py` · **log:** `logs/spread_estimator.log` ·
**output:** `data/fade_spread_proxy.csv`

The cost input was a tick-floor lower bound (median 0.47 bps per leg). This adds the
two standard bar-based estimators, applied on **5-minute bars inside each session**.
That resolution is not cosmetic: run on *daily* highs and lows the Corwin–Schultz
estimate goes **negative**, below the exact tick floor where no true spread can sit,
because these are gap names and an overnight gap inflates the daily range without any
bid–ask bounce. The gap is the signal; it cannot also be the ruler.

| per leg, bps | p10 | median | p90 |
|---|---|---|---|
| tick floor (exact lower bound) | 0.16 | 0.47 | 2.04 |
| Corwin–Schultz, 5m bars | 1.91 | **6.92** | 14.83 |
| Abdi–Ranaldo, 5m bars | 0.00 | 3.49 | 27.09 |

Round trip (`0.5 s_entry + 0.5 s_exit + 2 bps`): floor **2.86 bps**, CS **9.65 bps**,
AR **11.23 bps**.

| cost convention | net %/trade | 95% CI | total | T1 verdict |
|---|---|---|---|---|
| tick floor + 2 bps | +0.387% | [−0.107, +0.873] | +$13,323 | TRADABLE |
| Corwin–Schultz + 2 bps | +0.319% | [−0.180, +0.801] | +$10,988 | TRADABLE |
| Abdi–Ranaldo + 2 bps | +0.304% | [−0.193, +0.790] | +$10,443 | TRADABLE |
| fixed 18 bps | +0.236% | [−0.269, +0.716] | +$8,114 | TRADABLE |
| fixed 56 bps | −0.144% | [−0.642, +0.349] | −$4,958 | DEAD |

**Verdict: TRADABLE at all three defensible costs, DEAD only at the paper's 56 bps.**
The book's decision does not turn on which of the three is right — 2.9, 9.7 and 11.2
bps are all inside T1's 20 bps line. That is the most useful sentence this study
produces.

**T1's interval half is not met (carried 2026-12-06).** The decision rule in
`REVISION.md` §4 T1 requires *both* a mean round trip ≤ 20 bps **and** the full
book's session-clustered 95% interval to exclude zero at the measured cost. The book's
interval at the floor is [−0.107, +0.873] and includes zero, so the TRADABLE labels
above are the cost-band half of the rule, not the whole rule. No size follows from
them; the interval fix was first recorded in `NEXT_THREE.md` §2 and is only now
written back here.

**What it does not prove.** Neither proxy passes a validity check cleanly: 7% of CS
estimates sit below the hard tick floor, the Abdi–Ranaldo term clamps to zero on 49%
of the book (it cannot go negative by construction), and CS rises with dollar volume
(rank corr **+0.18**, the wrong sign for a liquidity measure) because on 5-minute bars
the estimator reads bar-range variance as much as spread. Both are proxies whose error
is a range, not a point. **18 bps remains an assumption, 56 bps remains unexplained,
and T1 still needs quotes.** The one thing the proxies rule out is a cost near the
paper's number: nothing bar-based is anywhere near 45 bps.

---

## 3. How much cost does each trade survive?

**Script:** `cost_survival.py` · **log:** terminal · **outputs:**
`data/fade_cost_curve.csv`, `data/fade_cost_survival.csv`

Per-trade break-even `c* = gross P&L in bps`: p10 −416, p25 −181, **median +47**,
p75 +271, p90 +476, mean +41.6. Half the book (172 trades, 50%) survives 45 bps and
carries 390% of the gross points — the losers are what the cost line eats.

| cost | mean net | 95% CI | trades positive | total | sessions + |
|---|---|---|---|---|---|
| 0 | +0.416% | [−0.065, +0.898] | 54.1% | +$14,306 | 65/114 |
| 10 | +0.316% | [−0.175, +0.800] | 52.9% | +$10,866 | 64/114 |
| 20 | +0.216% | [−0.276, +0.698] | 51.5% | +$7,426 | 61/114 |
| 30 | +0.116% | [−0.386, +0.605] | 50.9% | +$3,986 | 60/114 |
| **41.6** | **0.000%** | [−0.500, +0.485] | 50.3% | $0 | — |
| 56 | −0.144% | [−0.628, +0.332] | 49.7% | −$4,958 | 55/114 |

The mean dies at **41.6 bps** — the ≈45 bps break-even in `REVISION.md`, now computed
on the 344-trade book. **The clustered interval's lower bound is already, and only,
negative at zero cost (−7.8 bps means "crossed at zero"):** the full book's 95%
interval includes zero before any cost is applied.

The crossing, by pre-registered cell (cost at which the mean / the interval's lower
bound reaches zero):

| cell | n | gross | mean zero at | interval zero at |
|---|---|---|---|---|
| full book | 344 | +0.416% | 41.6 bps | crossed at 0 |
| ≥6% | 179 | +0.954% | 95.4 bps | 28.4 bps |
| ≥10% | 75 | +1.705% | 170.5 bps | 56.6 bps |
| 6–15% | 147 | +0.852% | 85.2 bps | 13.3 bps |
| ≥15% | 32 | +1.423% | 142.3 bps | crossed at 0 |
| LONG | 167 | +0.467% | 46.7 bps | crossed at 0 |
| SHORT | 177 | +0.367% | 36.7 bps | crossed at 0 |

Only **≥6%** and **≥10%** keep an interval above zero at a cost the proxies actually
measure (9.7 bps), and ≥10% survives even 56 bps. The liquidity split, stated before
the numbers, does not help: the top dollar-volume tercile is +0.616% (61.6 bps) but the
bottom tercile is +0.534% (53.4 bps) and the middle one is +0.099% (9.9 bps) — cost and
gap, not size, are what the trade depends on.

---

## 4. Does the rule work on data it never saw?

**Script:** `fade_oos_pull.py` (`--build`, `--run`, `--report`) · **logs:**
`logs/oos_pull.log`, `logs/oos_book.log`, `logs/oos_report.log` · **book:**
`data/fade_book_oos.csv` (148 trades, 60 sessions, 110 symbols)

The era is 2026-01-20 .. 2026-04-30: the newest window Polygon's free plan serves in
one page per symbol (~13k bars). A wider window costs a second request for each of 507
symbols and roughly doubles a 100-minute pull. It ends four days before the book's first
session and no study in this repo has ever read it. The pull took 3 h 20 m (it lost ~88
minutes to a paused session), returned 498 of 507 symbols and failed none; nine returned
no bars — BRK-B, BF-B, ECHO, FDXF, HONA, SKYD, VMRK, VYLR and ^VIX, which are renamed,
dual-class or index tickers this pull could not resolve. The era therefore ranks RVOL
across 495 stocks instead of the book's 503.

| | in-sample book | out-of-sample era |
|---|---|---|
| trades / sessions | 344 / 114 | 148 / 60 |
| mean gross | +0.416% | **−0.138%** |
| 95% CI (session-clustered) | [−0.078, +0.902] | [−0.874, +0.674] |
| win | 54.1% | 52.0% |
| total on $10k notional | +$14,306 | −$2,043 |
| 5% trimmed mean | +0.420% | −0.095% |
| at measured cost (2.86 book / 2.87 era bps) | +0.387% | −0.167% |
| at 18 bps | +0.236% | −0.318% |
| LONG | +0.467% (n=167) | **+0.469%** (n=63) |
| SHORT | +0.367% (n=177) | **−0.588%** (n=85) |

The era interval quoted here is the one `cost_survival.py` writes to
`data/fade_cost_curve_oos.csv` (seed 20261128). `logs/oos_report.log` prints the same
quantity as [−0.864, +0.658] from that script's own bootstrap — same trades, different
draw sequence — which is where the older interval in circulation came from.

Era minus book: **−0.554 pp, 95% CI [−1.442, +0.389]** — not separable. Dropping the
era's first 15 sessions, where the 14-day volume baseline is still partly Yahoo daily
volume, gives −0.301% [−1.159, +0.716]: the baseline hand-over is not the cause. The era
book itself is structurally sound — all 148 trades `why=close`, `bar=77`, median RVOL
0.151 against the book's 0.137, median dollar volume $701M against $686M.

Where the era differs:

| slice | n | mean |
|---|---|---|
| gap 3–6% | 78 | −0.140% |
| gap 6–10% | 49 | +0.271% |
| gap 10–15% | 15 | **−2.532%** |
| gap ≥15% | 6 | +2.529% |
| excluding the 10–15% band | 133 | **+0.132%** |
| SHORT excluding the 10–15% band | 74 | −0.183% |

The 10–15% band is the whole negative: DECK −5.6, GPN −5.0, NFLX −6.1, BE −9.4,
GPN/GNRC −5.8, QCOM −7.7 — six gap-up shorts in five months that ran. In the book that
same band is the *best* cell (+1.92%, n=43). Month by month the era is flat to slightly
negative (Jan −0.02, Feb −0.16, Mar −0.02, Apr −0.27) and its own top 10 trades are
+75.9 points against a −20.4 total, so it has the same right tail as the book without
the middle.

**Verdict: no replication, no refutation.** The point estimate is negative and its
interval covers both zero and the book's mean, so the era cannot separate "the fade
decayed" from "four months of noise". What it does establish is asymmetric: the **long
side replicates to the basis point** (+0.469% against +0.467%) while the **short side
flips** (+0.367% → −0.588%). November shows the same failure mode (LONG −0.244%,
SHORT −0.749%), so the two adjacent samples agree on where the fragility is: shorting
gap-ups into a rising tape, not fading gaps in general.

**Consequence for the pack.** The +0.42% headline is a **May–October** statement: those
six months are +0.644% (n=275) while the era before them is −0.138% and November after
them is −0.493% (n=69). That does not overturn the book's interval, but it means the
next sample should be expected to say something the May–October one did not, and the
rolling-20-trade profit-factor kill switch is the mechanism that catches it.

**Post-script, 2026-12-22 (see §8.3).** The era cache carries two unadjusted
corporate actions inside its window, and the era book holds two rows on them:
BDX 2026-02-10 (gap −19.97%, pnl +2.77%) and BKNG 2026-04-06 (gap −96.04%, pnl
+4.28%). Without those two rows the era is 146 trades / 59 sessions, mean
−0.188% (not −0.138%), total −27.49pp; pooled book+era is 490 trades, mean
+0.236%. The verdict (no replication, no refutation) does not change; old books
and numbers were not edited.

---

## 5. What is the Sharpe worth after 433 trials?

**Script:** `deflated_sharpe.py` · **log:** terminal · **output:**
`data/fade_trial_ledger.csv`

**Trial ledger (lower bound on distinct evaluations on this population): 433.**

| family | variants | source |
|---|---|---|
| severity cut ladder | 9 | `data/fade_severity_ladder.csv` |
| cut/band policies R0–R3 | 4 | `data/fade_band_vs_cut_rules.csv` |
| ≥12% rule | 1 | `data/fade_cut12_rules.csv` |
| severity bands | 10 | `data/fade_severity_bands.csv` |
| subset combinations | 345 | `data/subset_study_combos.csv` |
| entry variants A–J | 7 | `data/variant_comparison_summary.csv` |
| exit clocks | 4 | `data/fade_exit_study.txt` |
| stop ladder | 5 | `data/fade_stop_study.txt` |
| pre-market cells | 12 | `STRATEGY.md` §9.7 |
| burst overlay features | 10 | `data/burst_report.txt` |
| kill-switch settings | 8 | `STRATEGY.md` §9.6 |
| entry timing / fill rules | 5 | `gap_go_check.py` |
| VWAP exit and stop variants | 8 | `fade_vwap_*.py` |
| gap-floor scans | 2 | `data/gap_floor_*.txt` |
| adaptive cut selection | 3 | `fade_severity_screen.py` (S7), `fade_band_vs_cut.py` |

Book statistics: n=344, sd 3.68%, skew +0.10, kurtosis 4.21, per-trade Sharpe
**0.113** (annualised 3.12 at 760 trades/yr), nominal **t = 2.10**, naive p = 0.036.

| trial count | SR0 | DSR | reading |
|---|---|---|---|
| 1 (no multiplicity) | 0.000 | 0.982 | stands |
| 88 (book-only ledger) | 0.256 | **0.004** | not significant |
| 433 (full ledger) | 0.310 | **0.000** | not significant |

V[SR] is taken from the dispersion of the eight cut-ladder Sharpes on this same book
(0.0106, spread +0.113 to +0.390) — the 3–20% ladder minus the 20% cut, which has 18
trades and falls below the script's >20 filter — and is the larger of that and 1/(n−1) — a
knob-sensitivity estimate, stated as such, because genuinely independent trials from
this population do not exist. It is also conservative in the obvious direction: the
tighter cuts have high Sharpe on few trades, which inflates V[SR] and therefore SR0.

**Power.** Session clustering is real: clustered SE 0.2503 pp against an iid 0.1983 pp,
design effect **1.59** (effective n 216). At 80% power and a two-sided 5% test the
minimum detectable effect is **0.701 pp/trade** — the book's 1.66 clustered SEs. To
detect the observed +0.416% at 80% power would take **978 trades (324 sessions)**.

The number this changes is T4. The pre-registered forward reassessment at 40 trades or
20 sessions has an MDE of **2.06 pp** and 8% power to separate +0.42% from zero; it
would declare decay only if the forward mean fell below **−1.34%/trade**. It can catch
a collapse, not a decay to +0.10%. Detecting a fall from +0.42% to +0.10% at 80% power
needs **1,695 trades (562 sessions)**.

**No rule was changed.** T4 stands as written; this measures what a 40-trade window can
carry, which is a fact about the data, not a re-parameterisation.

---

## 6. The same questions on the second sample

Every question above that only needed *another sample of bars* was asked again of the
era book (`data/fade_book_oos.csv`, 148 trades, 60 sessions, 495 ranked stocks), with
the same filters, the same `TOP=20`, the same seed and the same settlement — only the
cache changes (`--era`, `--pool`, `--cache/--book/--out`, `--tag oos`). Logs:
`logs/rvol_era.log`, `logs/spread_estimator_oos.log`, `logs/cost_survival_oos.log`,
`logs/deflated_sharpe_pool.log`.

### 6.1 The screen (§1): the ordering reverses

The era's reconstruction passes its own fidelity gate first — 148 of 148 trades
reproduced, mean P&L difference 0.0000 pp, correlation 1.0000 — then:

| rank bucket | book | era |
|---|---|---|
| 1–20 (kept) | +0.416% (344) | **−0.138%** (148) |
| 21–40 | +0.129% (179) | **+0.405%** (75) |
| 41–80 | −0.146% (221) | −0.096% (72) |
| 81+ | −0.198% (537) | +0.164% (178) |

Paired by session, the book's +0.373 pp advantage over the near miss becomes **−0.640 pp
[−1.971, +0.637]** on the era. Pooled (492 top-20 trades, 174 sessions, `--pool`):

| | book | era | pooled |
|---|---|---|---|
| 1–20 | +0.416% | −0.138% | +0.249% [−0.169, +0.668] |
| 21–40 | +0.129% | +0.405% | +0.210% |
| 41–80 | −0.146% | −0.096% | −0.133% |
| 81+ | −0.198% | +0.164% | −0.108% |
| paired, kept − 21–40 | +0.373 pp | −0.640 pp | **+0.045 pp [−0.765, +0.835]** |
| within-session rank corr | −0.075 | +0.013 | −0.048 [−0.120, +0.022] |

The pre-registered rule still returns INCONCLUSIVE, but the reason has hardened: the
ranking's advantage appears in one window and reverses in the other, and the pooled
paired difference is a hair above zero. What replicates is the *gap*: in the pooled
top-20, 3–6% gaps pay −0.16%, 6–10% +0.37%, 10–15% +0.77%, ≥15% +1.60%. Twenty names is
an attention budget, not a source of edge.

### 6.2 The spread proxy (§2): reproduces, still not a measurement

| | book | era |
|---|---|---|
| CS median, per leg | 6.92 bps | 6.65 bps |
| AR median, per leg | 3.49 bps | 0.00 bps (clamps on 52%) |
| round trip: floor / CS / AR | 2.86 / 9.65 / 11.23 | 2.87 / 9.22 / 10.18 |
| CS below the exact floor | 7% | 7% |
| CS vs dollar volume (expected negative) | +0.18 | +0.21 |

The estimator's level and its three failure modes are stable across two independent
windows, which raises confidence in the *level* — a 7–10 bps round trip — and does
nothing for its biases. T1 was re-attempted today: `fade_spread_measure.py --nbbo`
still reports "spread not measured — no quotes on this key", so the blocker is the
market-data entitlement, not the code.

### 6.3 The cost curve (§3): the era dies before any cost

| round-trip cost | book | era |
|---|---|---|
| 0 bps | +0.416% [−0.065, +0.898] | **−0.138%** [−0.874, +0.674] |
| 20 bps | +0.216% [−0.276, +0.698] | −0.338% [−1.056, +0.413] |
| 45 bps | −0.034% [−0.537, +0.457] | −0.588% [−1.310, +0.231] |
| 56 bps | −0.144% [−0.628, +0.332] | −0.698% [−1.430, +0.096] |

The era's mean reaches zero at **−13.8 bps** — there is no cost at which it is
profitable — while its cells repeat the book's pattern: LONG +0.469% (zeroes at 46.9
bps), SHORT −0.588% (already crossed at 0), ≥6% −0.136%, ≥10% −1.086%. The share that
survives 45 bps is 48% against the book's 50%: the *distribution* of per-trade
break-even costs is stable even when the mean is not. Cost was never the binding
constraint on this book; the short side is.

### 6.4 The pooled headline (§5): +0.249%, t=1.47

| | book | pooled with the era |
|---|---|---|
| trades / sessions | 344 / 114 | 492 / 174 |
| mean | +0.416% | **+0.249%** |
| sd / skew / kurtosis | 3.68 / +0.10 / 4.21 | 3.75 / −0.01 / 4.17 |
| per-trade Sharpe | 0.113 | 0.0665 |
| nominal t | 2.10 | **1.47** (p=0.14) |
| clustered SE / design effect | 0.250 / 1.59 | 0.214 / 1.61 |
| DSR, N=1 | 0.982 | **0.929** |
| DSR, N=88 / N=433 | 0.004 / 0.000 | 0.000 / 0.000 |
| MDE at 80% power | 0.70 pp | **0.60 pp** |

Both clustered SEs are the standard deviation of 10,000 session-resampling draws
(`deflated_sharpe.py` §3), not an output of `cost_survival.py`: that script reports
bootstrap percentile intervals, which is why the cost table's bounds are not ±1.96 SE.
Recomputing the book's draws gives 0.2503 pp against an iid 0.1983 pp, design effect
1.59; this row previously carried 0.210, which implies a design effect of 1.12 and
does not come out of `data/fade_book_ext.csv`.

About 2,851 pooled trades would be needed for 80% power at the pooled effect. The
honest statement after six sections is that the two-sample estimate of the rule's
expectancy is **+0.25%/trade at t=1.47**, that its Sharpe is not distinguishable from
the maximum of a handful of noise draws even with no multiplicity correction, and that
the May–October window is the only stretch in which it cleared its own interval.

---

## 7. Closing the five gaps

**Script:** `gap_closure.py` · **log:** `logs/gap_closure.log`. Nothing here changes a
rule: it reads the two settled books, the two rank files and `data/pm_1m`.

### 7.1 No quote was measured → the decision is width-invariant (PARTIAL)

`data/pm_1m` holds 1-minute bars for **326 of the book's 344 trades** (95%, 110 sessions,
every month), so the estimator can run at the finest resolution the data contains.

| estimator (per leg, bps, on the 326 trades with 1m bars) | p10 | median | p90 | max |
|---|---|---|---|---|
| tick floor (exact lower bound) | 0.15 | 0.46 | 2.04 | 7.47 |
| Corwin-Schultz, 5m | 2.02 | 6.76 | 14.86 | 31.98 |
| Corwin-Schultz, 1m | 0.02 | **2.07** | 4.61 | 9.51 |
| Abdi-Ranaldo, 1m | 0.00 | 3.82 | 11.69 | 31.72 |

Round trip (means over the trades each estimator covers): floor 2.86, CS 5m 9.65,
CS 1m **4.30**, AR 1m 6.74. The T1 label is
**TRADABLE at all four widths**, and no trade in the book has a 1-minute proxy round
trip above 20 bps (the widest is 11.5) — so the cost status does not flip depending on
which bar width you believe. Finer bars do *not* buy a better estimate, though, and the
numbers say why: at 1-minute resolution 28% of estimates fall below the exact floor (7%
at 5m) and 49% fall below 2 bps, because a high-low estimator loses accuracy when the
bar range is small relative to the tick. The 1m figure is therefore a lower bound in
disguise, not a better measurement; the honest bracket remains [2.86, ~10] bps and a
quote is still the only measurement. What this closes is the possibility that the
decision is an artifact of the smoothing width.

*(Bars are stamped in UTC — 13:30 is 09:30 ET. The first version of this section
filtered on the raw clock and so estimated the spread over 09:30–12:00 ET only; the
numbers above are the corrected full-session run.)*

**Re-test 2026-12-13 (`gap_inputs_probe.py`, `logs/gap_inputs_probe.log`).** Both external
inputs were asked again. Run 7 (`--allow-url-key`, seven candidate sessions) is the current
build: `/v3/quotes` returned HTTP 404 *"Unknown API Key"* and `/v2/aggs` returned HTTP 401
on all seven dates, so the run exits 1 (BLOCKED). Run 8 is the same secret refused before
any request, and it exits 3 (KEY); run 9, with `POLYGON_API_KEY` unset, exits 2; run 10
(2026-12-20) recorded the saved secret as 142 characters, link-shaped, and sent nothing.
Runs 1–6 come from earlier builds.

**Re-test 2026-12-23 (runs 11–12), bare key saved.** The saved secret is now a bare
32-character key. Run 11 recorded HTTP 200 for 5-minute AAPL bars on 2025-03-03 (186
bars, 78 in RTH) and HTTP 403 `NOT_AUTHORIZED` ("You are not entitled to this data.
Please upgrade your plan") for quotes and for 2023-12-01, 2024-06-03 and 2024-12-16. The
key works for price bars. Quotes are not on the plan, so T1 stays blocked on the
entitlement, not on the key. The oldest candidate session served is 2025-03-03, 14.0
months before the book, short of 21 months by 7.0. Under the original rule a 403 was
labelled KEY; **labelled post-run correction (2026-12-23)**: a 403 whose body says
"not entitled" / `NOT_AUTHORIZED` is BLOCKED (the plan lacks the endpoint), not KEY;
401 stays KEY; the era scan treats a 403 date as not served. Run 11 was made under the
old rule (exit 3) and is kept in the log; run 12 is the corrected probe and exits 1.

This makes the older era pull runnable (Block A is inside the served range; Block B
starts at the served date, about 2025-03-03). Two years of 5-minute history is still
short of the 21-month target, and a multi-year daily feed for the paper H1/H2 rerun
still needs a paid plan.

The exit codes are the caller's contract: **0** every probe answered (quotes UNBLOCKED,
era REACHES or SHORT), **1** a probe recorded BLOCKED, **2** no key, **3** a probe
recorded KEY or the secret is URL-shaped, **64** a bad argument. A run with both a
BLOCKED and a KEY result returns 3. The candidate dates now reach back to 2023-12-01: with the old four the oldest
session was 2024-12-16, only 16.6 months before the book's 2026-05-04 start, so the
REACHES branch could never fire. `gap_inputs_probe_selfcheck.py` runs the probe against a
local stub and checks seven cases without touching this log: all dates serve (era start
2023-12-01, REACHES, exit 0), only 2025-06-02 and later serve (stops there, SHORT by
10.0 m, exit 0), bars 401 with quotes 404 (exit 1), quotes 403 not entitled with bars
served (BLOCKED, exit 1, added 2026-12-23), a URL-shaped key (exit 3), no key
(exit 2) and a bad argument (exit 64).

Every probe run appends its own header (`# run N`, UTC stamp, argv) and output to that
log, and the secret is replaced by `<redacted>` before the write, so the file holds what
this paragraph cites without holding the value.

### 7.2 The screen is not separable → it is, inside 6–10% gaps (CLOSED)

The bucket comparison confounded rank with gap size (the top 20 holds the biggest gaps).
Holding the band fixed, on both samples pooled (1,754 ranked candidates, 203 sessions):

| band | 1–20 | 21–40 | 41–80 | 81+ | paired, kept − rest |
|---|---|---|---|---|---|
| 3–6% | −0.16% (243) | +0.10% (178) | −0.09% (233) | −0.05% (633) | **−0.015 pp** [−0.574, +0.547] |
| 6–10% | +0.37% (153) | +0.09% (62) | −0.67% (50) | −0.86% (61) | **+0.945 pp** [−0.201, +2.123] |
| 10–15% | +0.77% (58) | +2.30% (10) | — | −0.65% (10) | too thin (6 sessions) |
| ≥15% | +1.60% (38) | — | — | +1.18% (11) | too thin (3 sessions) |

Within-session rank slope, session fixed effects, 203 clusters: **−0.140 pp per 100
ranks**, cluster-robust SE 0.074, **t = −1.89**. So the pooled monotone ordering in §6.1
was largely a composition effect: holding gap size fixed the screen is worth nothing in
3–6% bands — two thirds of the book — and about +0.95 pp inside 6–10%, where the ranked
population is thin enough that the near-misses really are worse names. §1's interaction
finding survives an unconfounded test; the headline bucket means did not.

### 7.3 The interval includes zero → for the book, not for the cells (PARTIAL)

Pooled (492 trades, 174 sessions, design effect 1.62):

| cell | n | mean | 95% CI | MDE | n to reach MDE |
|---|---|---|---|---|---|
| full book | 492 | +0.249% | [−0.169, +0.668] | 0.598 | 2,835 (1,002 sessions) |
| ≥6% | 249 | **+0.648%** | **[+0.044, +1.240]** | 0.855 | 434 (216 sessions) |
| ≥10% | 96 | **+1.095%** | **[+0.079, +2.050]** | 1.408 | 159 (106 sessions) |
| 6–15% | 211 | +0.476% | [−0.153, +1.114] | 0.905 | 762 (397 sessions) |
| LONG | 230 | +0.468% | [−0.106, +1.021] | 0.805 | 681 (347 sessions) |
| SHORT | 262 | +0.057% | [−0.501, +0.647] | 0.820 | — |

At each cost convention (the interval shifts by the cost):

| cell | gross | floor + 2 (2.86) | CS 5m + 2 (9.65) | assumed 18 |
|---|---|---|---|---|
| ≥6% | +0.648 [+0.044, +1.240] | +0.619 [+0.015, +1.211] | +0.551 [−0.053, +1.144] | +0.468 [−0.136, +1.060] |
| ≥10% | +1.095 [+0.079, +2.050] | +1.066 [+0.051, +2.021] | +0.998 [−0.017, +1.953] | +0.915 [−0.101, +1.870] |

So the book-level interval crosses zero because the *full* book is being averaged over a
3–6% population that pays nothing; the ≥6% and ≥10% cells clear zero gross and at the
tick floor (+0.619 [+0.015, +1.211] and +1.066 [+0.051, +2.021]), and stop clearing at
the CS proxy. That is the
sharpest statement the data supports: **the book is only a positive-expectancy object
above a 6% gap**, and even there the lower bound is one bar width away from zero.

### 7.4 433 trials, one sample → the sample is a quarter of what the search implies (QUANTIFIED)

Minimum Backtest Length (Bailey–Borwein–López de Prado–Zhu): the years a search of N
trials needs before an observed annualised Sharpe exceeds the best of N zero-skill draws.

| sample | years | annualised SR | E[max SR], N=433 | MinBTL | have/MinBTL | zero-skill ceiling |
|---|---|---|---|---|---|---|
| book | 0.45 | 3.12 | 3.01 | 0.93 yr | **0.49** | 4.47 |
| pooled | 0.69 | 1.77 | 3.01 | 2.88 yr | **0.24** | 3.62 |

With 0.45 years and 433 trials, a search with *no* skill would be expected to show an
annualised Sharpe near 4.47; the book shows 3.12, and the pooled sample shows 1.77
against a ceiling of 3.62. The DSR's 0.000 and this are the same fact stated twice: the
sample is too short for the number of looks taken at it, so the Sharpe cannot be told
from the best of 433 coin flips — a statement about the search, not the market.

### 7.5 Era length and survivorship → both bounded, neither fixable cheaply (BOUNDED)

The era's half-width shrinks only as the square root of its length:

| trades | sessions | months | half-width | MDE |
|---|---|---|---|---|
| 148 | 60 | 2.9 | 0.761 pp | 1.088 |
| 296 | 120 | 5.7 | 0.538 pp | 0.769 |
| 592 | 240 | 11.4 | 0.380 pp | 0.544 |
| 1,184 | 480 | 22.9 | 0.269 pp | 0.385 |

To put a 0.42 pp effect at the detection floor the era needs **1,111 trades, 450
sessions, ~21 months** — i.e. the free plan's two years of 5-minute bars would *just*
reach it, at two requests per symbol (roughly twice the 3 h 20 m this pull cost).

Survivorship is bounded instead of corrected, because no point-in-time membership exists
offline: about 3.5% of the index turns over in ten months, and if every name that left
had traded at the worst observed decile (−5.1%) the era's mean would fall 0.17 pp (to
−0.31%); at the single worst trade (−11.4%) it would fall 0.39 pp. For scale, one extra
month of era data moves the point estimate by ~0.76 pp — **missing names matter less
than a month of sampling noise.**

### 7.6 The 344-trade book reproduces once the universe is pinned (CLOSED)

`python3 repro_check.py` (added 2026-12-13) rebuilds `data/fade_book_ext.csv` with
`fade_book_ext.py` from `data/cache_ext`, no network, about 8 minutes, and compares the
two files byte for byte.

First run: DIFFERS, exit 1. The rebuild had 345 trades (md5
`41bf65e1d1e063e1626182224b86d7e0`, mean +0.4152%, win 54.20%) against 344 in the
committed book; the extra row was GS 2026-11-23, SHORT, gap 5.070%, gross +0.165%, net
−0.71% at 18 bps. No trade was missing and no `data/cache_ext` file was newer than the
book, so the split was in the top-20 pick.

**Cause: the universe is fetched live.** `entry_cost.build_candidates` calls
`load_universe(None)`, which scrapes the S&P 500 list from Wikipedia on every run. The
list has changed since the book was built: on 2026-12-13 the live list has **OKTA, RKT,
SN** where the bundled snapshot `data/sp500_symbols.csv` (2026-11-01) has **AES, KVUE,
TECH**. The two builds differ only by that list: the live list puts GS into the
top-20 pick for 2026-11-23 (it was not in the harvest's 2026-11-23 list), the snapshot
does not. Which changed name frees the slot is not traced further.

**Fix: pin the universe to the snapshot.** The same rebuild with
`load_universe` returning `data/sp500_symbols.csv` gives 344 trades and md5
`2a78c24339dcf52e3653b13451e69a7e` — the committed book, byte for byte.
`repro_check.py` now pins it, and its second run is REPRODUCES, exit 0.

**Which name frees the slot (2026-12-13).** Ranks on 2026-11-23 from
`data/cache_ext` (`rvol` = relative volume of the 09:30 bar):

| rank | snapshot universe | rvol | live universe | rvol |
|---|---|---|---|---|
| 5 | TECH | 0.1748 | — | — |
| 19 | TXN | 0.0946 | TXN | 0.0946 |
| 20 | KO | 0.0932 | GS | 0.0927 |
| 21 | GS | 0.0927 | TSLA | 0.0918 |

TECH left the live list after the book was built (the live list has OKTA, RKT, SN
instead of AES, KVUE, TECH; none of the three is in the top 24 that day). TECH was in
the harvest's 2026-11-23 candidate list, so the harvest universe still had it. With TECH
gone, every name below it moves up one place. GS moves from 21 to 20, enters the top-20
pick, has a gap of +5.070% (over the 3% floor), is not a doji, and so becomes the 345th
trade. TECH itself had a gap of +0.144% and does not trade in either build.

**Consequence for any other rebuild:** without the pin the pick list is not
reproducible, because the input list is live. The book was built on the snapshot and
is unchanged and correct; a future rebuild compared with it must pass the snapshot, not
`None`.

**Other committed outputs that call `load_universe(None)`.** They share the same
unpinned input and were built on the live list of their build day. The logs record only
"Universe: 503 S&P 500 constituents (Wikipedia)", not the names, so their exact universe
cannot be recovered:

| script | committed output | built |
|---|---|---|
| `entry_cost.py` | `data/entry_cost_trades.csv` | 2026-11-30 17:32 |
| `filter_research.py` | `data/filter_nov2_detail.csv`, `data/filter_rules_summary.csv` | 2026-11-03 06:13 |
| `orb_entry_study.py` | `data/orb_entry_study.csv` | 2026-11-03 16:45 |
| `orb_record_ext.py` | `data/orb_record_ext.csv` | 2026-11-25 21:34 |
| `orb_nov_ext.py` | `data/orb_nov_ext.csv` | 2026-11-25 21:32 |
| `vwap_stop_study.py` | `data/vwap_stop_study.csv` | 2026-11-06 17:19 |
| `subset_study.py` | `data/subset_study_trades.csv` | 2026-11-07 08:23 |

All were built between 2026-11-03 and 2026-11-30, before the December list change. None
of them was re-run for this note, and none of the old files was changed. A rebuild of
any of them that must match the committed file needs the same pin.

---

## Status of the five gaps after §7

1. **Quotes (T1)** — still blocked by the market-data entitlement; the *decision* is now
   shown invariant across every bar width the data holds (2.86–9.65 bps, all TRADABLE).
   Note 2026-12-23: `gap_inputs_probe.py` runs 11–12 with the bare key return HTTP 200
   for 5-minute price bars and HTTP 403 `NOT_AUTHORIZED` for quotes. T1 stays blocked
   on the quotes entitlement, not on the key.
2. **Screen separability** — closed: no effect in 3–6%, +0.95 pp inside 6–10%, rank
   slope −0.14 pp/100 at t=−1.89.
3. **Zero-crossing interval** — closed for the ≥6% and ≥10% cells, open for the full
   book, with the sample size each would need now stated. Carried into `REVISION.md` §0,
   §1 and §6 on 2026-12-11, with no rule changed.
4. **Trials vs sample** — quantified: MinBTL 0.93 yr (book) and 2.88 yr (pooled) against
   0.45 and 0.69 years held; the observed Sharpe sits inside the zero-skill ceiling.
5. **Era length and survivorship** — bounded: 21 months for a 0.42 pp effect; missing
   names worth at most −0.39 pp, less than one month of noise.

---

## 8. The short side on SPY gap-up days, and what gate G2 can decide (2026-12-21)

Two pre-registered checks, no rule, book, threshold or ledger changed. Scripts:
`fade_spy_gap_split.py` (`data/fade_spy_gap_split.txt`, `data/fade_spy_gap_split.csv`,
`logs/fade_spy_gap_split_1221.log`) and `g2_power.py` (`data/g2_power.txt`,
`logs/g2_power_1221.log`).

### 8.1 Does the short side fail when SPY gaps up? NOT SUPPORTED

SPY overnight gap from the clean engine panel. Primary split: SPY gap > 0 vs ≤ 0;
SHORT trades only; session-clustered bootstrap, 10,000 draws, seed 20261221.

| sample | SHORT, SPY gap > 0 | SHORT, SPY gap ≤ 0 | diff, 95% CI |
|---|---|---|---|
| book | −0.082% (n=127, 57 sess) | +1.508% (n=50, 24 sess) | −1.590% [−3.556%, +0.234%] |
| era | −0.783% (n=54, 27 sess) | −0.248% (n=31, 16 sess) | −0.535% [−1.951%, +1.229%] |
| pooled | −0.291% (n=181, 84 sess) | +0.836% (n=81, 40 sess) | **−1.127% [−2.499%, +0.192%]** |

**Verdict: NOT SUPPORTED.** The direction holds in both samples (SHORT trades are
lower on SPY gap-up sessions), but the pooled CI includes zero, so the rule fails.
Secondary, no verdict: pooled LONG diff −0.910% [−1.957%, +0.178%]; pooled ALL
trades diff −1.059% [−1.861%, −0.221%], CI below zero — the book earns less on SPY
gap-up days overall. Excluding the two disclosed corrupt boundary rows (FDX
2026-05-04, CRWD 2026-07-02) leaves the SHORT diff at −1.090% [−2.467%, +0.233%].
The |SPY gap| ≥ 0.5% split reverses sign across samples (book −0.417%, era +1.845%)
and has no verdict. This is a hypothesis for the forward log, not a change to any rule.

### 8.2 What gate G2 and the kill switch can decide at 40 trades / 20 sessions

Simulation on the pooled ≥6% trades (249 trades, 124 sessions; net of the 2.86 bps
floor; pooled net mean +0.619%; current forward log mean −0.497%). One simulated log:
resample 20 sessions, add sessions until ≥40 trades (mean 43.8 trades / 21.7
sessions); G2 = session-clustered 95% bootstrap CI above zero (400 draws); kill switch
= any rolling 20-trade PF < 0.8 or mean < −1.0%. 2,000 logs per scenario, seed 20261221.

| true net mean | P(G2 PASS) | P(G2 FAIL) | P(collect) | P(kill switch) |
|---|---:|---:|---:|---:|
| S0 null (0.000%) | **3.8%** | 5.1% | 91.1% | 79.8% |
| S1 pooled ≥6% effect (+0.619%) | **15.3%** | 0.7% | 84.0% | 54.8% |
| S2 decay (+0.100%) | 4.9% | 4.0% | 91.2% | 76.5% |
| S3 current forward mean (−0.497%) | 1.1% | 15.1% | 83.9% | 91.5% |

**MDE at 80% power for G2: +1.934% net per trade.** The gate's false-promotion rate
under the null is 3.8%. Even if the pooled ≥6% effect (+0.619% net at the floor) is
true, the 40-trade / 20-session gate promotes it only 15.3% of the time; it would
need about +1.93%/trade net for 80% power.

**Which kill-switch clause fires (`g2_power_clauses.py`, pre-registered 2026-12-21;
`data/g2_power_clauses.txt`, `logs/g2_power_clauses_1221.log`).** Same simulation and
same draws (all scenario union rates reconcile exactly with `g2_power.py`):

| scenario | combined (union) | PF < 0.8 ever | mean < −1.0% ever | PF only | mean only | both (any window) | earliest: PF / both / never |
|---|---:|---:|---:|---:|---:|---:|---|
| S0 null (0.000%) | 79.8% | **79.8%** | 52.2% | 27.6% | **0.0%** | 52.2% | 62.5% / 17.3% / 20.2% |
| S1 pooled (+0.619%) | 54.8% | **54.8%** | 26.1% | 28.7% | **0.0%** | 26.1% | 48.3% / 6.5% / 45.2% |
| S2 decay (+0.100%) | 76.5% | **76.5%** | 47.9% | 28.5% | **0.0%** | 47.9% | 61.4% / 15.2% / 23.5% |
| S3 forward mean (−0.497%) | 91.5% | **91.5%** | 73.6% | 17.9% | **0.0%** | 73.6% | 58.2% / 33.2% / 8.6% |

The combined rate is driven entirely by the **profit-factor clause**: in every
scenario the PF clause ever rate equals the union rate, and the mean clause alone
fires in 0.0% of logs. Whenever the mean clause fires, the PF clause also fires (on
the same or another window). The median worst window PF is 0.47 under the null and
0.33 at the current forward mean; the median worst window mean is −1.05% and −1.55%.
So the kill switch is noisy because of PF < 0.8 in this skewed distribution: it is a
stop on the log, not a verdict on the cell. The rules in `docs/PREREG_GE6.md` §3 and §5
are unchanged.

**Owner options (`g2_kill_options.py`, pre-registered 2026-12-21; `data/g2_kill_options.txt`).**
Same simulation and draws, 2,000 logs per scenario. Trigger rate under the null (S0),
with the mean clause at −1.0%: **79.8%** at PF < 0.8 (current), **63.0%** at PF < 0.6,
**55.6%** at PF < 0.5, **52.8%** at PF < 0.4. At PF < 0.4 with mean < −2.0% the null
rate is 40.6%. Single clauses under the null: PF < 0.8 only 79.8%, PF < 0.5 only
53.2%, mean < −1.0% only 52.2%, mean < −2.0% only 14.2%. Under the pooled ≥6% effect
(S1) the current rule still fires 54.8% of the time. No threshold is selected; §5 stands
until the owner decides, and any change is a new trial.

### 8.3 The era cache carries corporate actions, and the era book holds two rows (2026-12-22)

**Script:** `era_cache_audit.py` (pre-registered 2026-12-22; first run FAIL on
the step-date rule, corrected and labelled in the file; first-run output kept in
`logs/era_cache_audit_1222_firstrun.log`; **PASS**, exit 0). **Outputs:**
`data/era_cache_audit.txt`, `logs/era_cache_audit_1222.log`.

`corporate_action_audit.py` checked `cache` against `cache_ext` and the forward
tail, not `data/cache_oos` (the era cache: Yahoo daily history from
`data/cache` before 2026-01-20, then daily rows from the era's Polygon 5m bars).
The audit finds two layers:

1. **Merge boundary (2026-01-20).** 12 names have a constant scale difference
   between `cache_oos` and `data/cache` over the era: APH 2.0, BKNG 25.0, BNY
   1/11.8, CRWD 4.0, CVNA 5.0, DD 1/3, KLAC 10.0, MNST 2.0 (split-consistent)
   and BDX 1.272, FDX 1.241, HON 0.954, SPGI 1.057 (distribution/other). The
   reference is adjusted for actions after the era; the raw feed is not. Only the
   **prior close of the first era session** is affected for these names. None of
   the 12 was selected on 2026-01-20 (the five rows are AMAT, APP, EQT, MMM,
   TPL), so no booked row has a merge-boundary gap. The unselected ranking pool
   that day is not reconstructed here; §8.4 closes that gap.
2. **In-era steps.** Two corporate actions fall inside the era window:
   **BDX 2026-02-10** (factor 1.272, distribution/other) and **BKNG 2026-04-06**
   (factor 25.0, split-consistent, 25:1). The raw 5m bars are unadjusted, so
   both days show a false overnight gap.

**Era-book exposure (disclosed, not edited).**

| session | symbol | side | gap % | gross pnl % | cause |
|---|---|---|---:|---:|---|
| 2026-02-10 | BDX | LONG | −19.97 | +2.77 | BDX corporate action that morning |
| 2026-04-06 | BKNG | LONG | −96.04 | +4.28 | BKNG 25:1 split that morning |

Both rows were selected only because the unadjusted action manufactured a
negative gap, and both happen to be winners. The other 16 raw daily moves over
20% inside the era are real price moves (the same move appears in `data/cache`).

**Sensitivity (descriptive, no re-quote).** Era excluding the two rows: 146
trades / 59 sessions, mean −0.188% (from −0.138%), win 51.4% (from 52.0%),
total −27.49pp (from −20.43pp). Pooled book+era excluding them: 490 trades,
mean +0.236% (from +0.249%). The era verdict (no replication, no refutation)
does not move; the two rows are two winners removed from a losing sample, so the
era is slightly weaker without them. Old books, pages and results are not
rewritten; `era_cache_audit.py` fails if a new mismatch name, step or exposed row
appears. Guarding new era-style pulls is covered by the same rules: a new cache
must pass `corporate_action_audit.py` and this audit, and `python3
fade_oos_pull.py --guard` runs both after any pull or build (exit 0 both PASS).

### 8.4 The first-session ranking pool is reconstructed: no boundary trade (2026-12-22)

**Script:** `era_boundary_pool.py` (pre-registered 2026-12-22, before the first
run; **PASS**, exit 0). **Outputs:** `data/era_boundary_pool.txt`,
`logs/era_boundary_pool_1222.log`. It closes the open pool limitation of §8.3
and changes no cache, book, rule, threshold or ledger.

Reading `data/cache_oos` with the pipeline's own `filter_research.symbol_panel`
and the pinned snapshot universe (503 stocks, 493 panel rows on 2026-01-20) gives
the top-20 RVOL pick: APP, MS, TPL, EQT, MMM, EXE, SMCI, MU, LITE, NSC, DPZ,
INCY, NFLX, MTD, GEV, AMAT, NOW, AMCR, ZTS, FAST. The fade filter (non-doji bar,
body >= 0.25, gap opposed, |gap| >= 3%) on that pick reproduces the five booked
rows exactly: **AMAT, APP, EQT, MMM, TPL**. The top-20 is ranked by RVOL only
(volume, not price), so the boundary correction cannot change membership; it can
only change whether a mismatch name already in the top 20 passes the gap filter.
No mismatch name is close to the top 20:

| name | RVOL rank | raw gap % | factor | corrected gap % | raw / corrected gap filter |
|---|---:|---:|---:|---:|---|
| APH | 303 | +95.09 | 2.000 | −2.45 | no / no |
| BDX | 405 | +25.77 | 1.272 | −1.13 | yes / no |
| BKNG | 489 | +2349.26 | 25.000 | −2.03 | no / no |
| BNY | 493 | −91.62 | 0.085 | −1.18 | no / no |
| CRWD | 470 | +290.43 | 4.000 | −2.39 | no / no |
| CVNA | 487 | +389.51 | 5.000 | −2.10 | no / no |
| DD | 98 | −67.12 | 0.333 | −1.34 | no / no |
| FDX | 307 | +22.89 | 1.241 | −0.97 | no / no |
| HON | 136 | −5.82 | 0.953 | −1.23 | no / no |
| KLAC | 488 | +872.94 | 10.000 | −2.71 | no / no |
| MNST | 461 | +100.56 | 2.000 | +0.28 | yes / no |
| SPGI | 231 | +4.15 | 1.057 | −1.47 | no / no |

Corrected prior close = Yahoo prior close × factor. The correction changes the
gap filter for two names outside the top 20 (BDX, MNST; neither was a trade)
and changes no booked row. **The 2026-01-20 merge boundary is clean for the era
book: it touches neither the top-20 pick nor any booked trade.** The 12 names'
corrected gaps are all between −2.7% and +0.3%, which is what the raw tape says
once the adjustment is removed.

### 8.5 A clean adjusted era cache and era book (2026-12-22)

**Scripts:** `era_clean_rebuild.py` (pre-registered 2026-12-22; first run FAIL
on a summary helper, kept in `logs/era_clean_rebuild_1222_firstrun.log`;
corrected run **PASS**, exit 0) and `era_repro_check.py` (**REPRODUCES**, exit
0; about 2.5 min; a `run_checks.py --heavy` step). **Outputs:**
`data/cache_oos_adj/`, `data/fade_book_oos_clean.csv`,
`data/era_clean_rebuild.txt`, `logs/era_clean_rebuild_1222.log`,
`logs/era_clean_rebuild_1222_secondrun.log`, `logs/era_repro_check_1222.log`.
No old cache, book, rule, threshold or ledger is edited.

`fade_oos_pull.py --run` now pins the universe to `data/sp500_symbols.csv`, as
`forward_cache.py` already did. With that pin the committed era book reproduces
byte for byte (148 trades, md5 `1f5198605c071a1a0f34e62bc96045f1`).

`era_clean_rebuild.py` applies the adjustment found by the audit: for the 12
mismatch names, each era date's raw OHLC is multiplied by `data/cache close /
cache_oos close` on the 1d row and on every 5m bar of that date; other files
are copied byte for byte. On the adjusted cache the clean book has 146 trades
/ 59 sessions, mean −0.188% gross (95% CI
[−0.912, +0.603], win 51.4%, total −27.49pp), LONG 61 at +0.369%, SHORT 85 at
−0.588%. The two exposed rows disappear (only in old: BDX 2026-02-10, BKNG
2026-04-06; none enters); four shared rows change their gap by ≤0.11 pp (FDX
2026-03-20, HON 2026-04-23, APH 2026-04-29, BKNG 2026-04-29) with no side, pnl
or RVOL change. Clean pooled book+era: 490 trades / 173 sessions, +0.236%
[−0.181, +0.654]. This matches the §8.3 sensitivity to the third decimal; the
era verdict (no replication, no refutation) does not change. The clean book is
a new file; the old era book stays the record.

**Review correction (2026-12-22).** The second run's clean-cache check read only
the 12 adjusted names, so the all-symbol clause was not tested; that output is
kept in `logs/era_clean_rebuild_1222_secondrun.log`. The check now reads all
502 symbols with `data/cache` history: the 12 adjusted names have max deviation
0.00000; among copied names the largest single-era-date difference is DOW
2026-03-30 at 1.48% (IBM 2026-03-20 at 1.07% is next), no copied name has ≥ 2
era dates over 1%, and no symbol has a persistent >5% ratio step. The script
labels the corrected check; the expected sets, the adjustment, the clean book
(md5 `7193dbb3c34d62d6d30d1045245e4096`) and the verdict are unchanged.

### 8.6 Gate-day runbook (2026-12-22)

`docs/GATE_DAY_RUNBOOK.md` is the day-by-day procedure for one forward session:
the refresh order, the G2 / kill-switch / F3 commands and exit codes, the two
lock files (`data/g2_gate.txt`, `data/f3_isotonic.txt`) and the no-second-look
rules, the early-close guard for 2026-12-24, and the data-stall rules (no key
preflight exit 3, an in-progress session never pulled, no hand edits). It
changes no rule, threshold, book, log or ledger; it only puts the existing
rules of `docs/PREREG_GE6.md` §§3, 4, 5, 7 in one place.

### 8.7 Conditional operating characteristic of G2 from the stored log (2026-12-22)

**Script:** `g2_conditional.py` (pre-registered 2026-12-22; exit 0; 6 s).
**Outputs:** `data/g2_conditional.txt`, `logs/g2_conditional_1222.log` (first
run kept in `logs/g2_conditional_1222_firstrun.log`). A labelled review
correction makes the clause split scan every window of every simulated log
instead of stopping at the first firing window; the rule, seeds, draws and the
four probabilities are unchanged. No rule, threshold, book, log, lock or
ledger is changed; this is an operating characteristic of the existing rule,
not a trial.

Question: starting from the stored forward ≥6% log as it stands (13 trades /
9 sessions), what does the existing G2 gate and kill switch do if later sessions
arrive from the same session distribution as the stored log? Future sessions
are drawn with replacement from the sample's own stored sessions; the stored
trades stay in place; draws stop when the log reaches ≥ 40 trades and ≥ 20
sessions. The kill switch is checked over every rolling 20-trade window in log
order (PF < 0.8 or mean < −1.0% net → WITHDRAWN, taking precedence); otherwise
the gate uses the 2.5% / 97.5% session-clustered bootstrap interval (10,000
draws, seed 20261222) at the floor. 2,000 paths per sample, outer seed
20261222.

| sample | P(PASS) | P(FAIL) | P(COLLECTING) | P(WITHDRAWN) | MC se (max) | mean trades | mean sessions |
|---|---|---|---|---|---|---|---|
| primary: full log 13 trades / 9 sessions (net mean −0.497%) | 0.1% | 0.0% | 13.4% | 86.5% | 0.77 pp | 40.4 | 27.9 |
| secondary: without 2026-11-27, 11 trades / 8 sessions (net mean +0.583%) | 11.6% | 0.0% | 51.4% | 37.0% | 1.12 pp | 40.4 | 29.3 |

Withdrawal clauses (share of all simulated logs, over all windows): primary PF
clause only 22.8%, mean clause only 0.0%, both 63.7%; secondary 26.6%, 0.0%,
10.4%. Mean net per trade at the floor of passing logs: primary +1.440%,
secondary +1.376%. Reading: conditional on the full log's own weak distribution, the
kill switch withdraws most paths before or at the floor (the PF clause drives
it); without the two disclosed 2026-11-27 rows the gate has an 11.6% chance to
pass. The stored log itself is still COLLECTING at 13/9; nothing here is a
verdict on the ≥6% cell or a change to any rule.

### 8.8 Second older era block plan (2026-12-22)

`docs/SECOND_ERA_PLAN.md` fixes, before any older data exists, a second
evidence sample from the two years of 5-minute history the plan serves. Blocks:
A 2025-07-01 .. 2026-01-19 (~139 sessions, adjacent to the first era),
then B 2024-12-16 .. 2025-06-30 (~133 sessions), each with new raw and clean
caches (`data/cache_era2`, `data/cache_era2_adj`), a new pull script, audit,
boundary-pool, clean-rebuild and reproduction check. Declared 1 pm early closes
(2025-07-03, 2025-11-28, 2025-12-24 in A; 2024-12-24 in B) are excluded from
the primary sample as §7 declares, with an all-rows sensitivity. The
pre-registered primary label comes from Block A's clean eligible sample with
the same session-clustered interval (10,000 draws, seed 20261128): above zero
REPLICATES, entirely below zero REFUTES, otherwise NO REPLICATION, NO
REFUTATION; Block B and pooled A+B are reported beside. Nothing is fetched yet:
on 2026-12-23 the key is bare and serves 5-minute bars back to 2025-03-03
(2024-12-16 returns HTTP 403), so Block B is the served part (about 83 sessions).
Each block costs about 3.5–5 hours of fetching at 5 requests/minute (2–3 pages
per symbol, resumable), then under an hour of local work. No rule, book, forward
log, lock or ledger changes.

### 8.9 LONG-only forward ≥6% diagnostic pre-registered (2026-12-22)

`docs/PREREG_LONG_FORWARD.md` fixes a separate diagnostic on the LONG rows of
`data/ge6_forward_log.csv` (sessions after 2026-11-24, net = gross − 2.86 bps):
floor ≥ 40 LONG trades over ≥ 20 sessions; session-clustered 95% interval
(10,000 draws, seed 20261222) entirely above zero → PASS, entirely below zero →
FAIL, otherwise COLLECTING; rolling 20 LONG trades with PF < 0.8 or mean <
−1.0% net → WITHDRAWN, taking precedence. Declared early-close rows are
excluded from the primary sample (none is LONG on 2026-11-27 today). At writing
the log holds 5 LONG trades over 5 sessions (+0.671% gross, +0.642% net) against
8 SHORT at −1.180% gross; the floor is not reached and nothing is scored. The
runner `long_gate.py` (written 2026-12-23, pre-registered rule in its docstring,
`--selfcheck` PASS) reads only `data/ge6_forward_log.csv`, prints counts only
before the floor, and locks the first PASS, FAIL or WITHDRAWN to
`data/long_gate.txt` (`--overwrite` only for a labelled data correction). On
2026-12-23 it returns COLLECTING (exit 3): 5/40 LONG trades, 5/20 sessions,
kill switch not evaluable; nothing is locked and `logs/long_gate_1223.log`
holds the status. It adds a fast-suite selfcheck
(check count now 17 fast / 3 heavy). It changes neither G2 nor F3, no
PREREG_GE6 rule, book, log or lock, and no ledger row (the owner decides any
count under `docs/TRIAL_ACCOUNTING_PROPOSAL.md`).

### 8.10 Key state, probe correction, frozen manifest and owner page (2026-12-23)

**Probe (`gap_inputs_probe.py` runs 11–12, `logs/gap_inputs_probe.log`).** The
saved `POLYGON_API_KEY` is now a bare 32-character key. Run 11 recorded HTTP
200 for 5-minute AAPL bars on 2025-03-03 (186 bars, 78 in RTH) and HTTP 403
`NOT_AUTHORIZED` ("You are not entitled to this data") for quotes and for
2023-12-01, 2024-06-03 and 2024-12-16. The key works; quotes are not on the
plan and the served history starts at 2025-03-03, 14.0 months before the book
(short of 21 months by 7.0). Labelled post-run correction: a 403 with an
entitlement message is now BLOCKED, not KEY (401 stays KEY); run 11 used the
old rule (exit 3), run 12 uses the new one (exit 1). The selfcheck now runs
seven cases (all pass), including quotes 403 not entitled.

**Frozen-record manifest (`frozen_manifest.py`).** Checks md5, size of the
frozen files in `data/frozen_manifest.csv`: `fade_book_ext.csv`,
`fade_book_oos.csv`, `fade_book_oos_clean.csv`, `sp500_symbols.csv` and
`fade_trial_ledger.csv`. MATCH (exit 0); a mismatch exits 1; `--write`
refreshes the manifest only for a labelled, documented change. Output
`data/frozen_manifest.txt`, `logs/frozen_manifest_1223.log`. Added to the
fast suite (17 fast / 3 heavy = 20 checks).

**Owner decision page (`docs/OWNER_DECISIONS.md`).** One page with the open
owner calls and deadlines: early-close entries before 2026-12-24 data arrives,
kill-switch thresholds before the 20th ≥6% trade, the LONG diagnostic ledger
count, trial accounting after N = 433 (P5 and the uncounted studies), the
quotes entitlement, the older era pull, the longer daily history and live desk
scope. No rule, book, log, lock or ledger changed.

### 8.11 Second-era pull and audit scripts (2026-12-23)

Written before any full second-era pull, under `docs/SECOND_ERA_PLAN.md`'s
fixed blocks and evaluation rule; no rule, threshold, book, forward log, lock
or ledger is changed and no old file is edited. New files:

- `era2_pull.py` (**pre-registered 2026-12-23**): pulls, builds and runs
  Block A or B (`--block a|b`, windows fixed in the file; `--start/--end`
  override). Universe pinned to `data/sp500_symbols.csv` plus index tickers
  with a Yahoo daily file (504 symbols). Key preflight rejects a missing or
  link-shaped key with exit 3 and prints no value. Paths are per block
  (`data/pm_era2/{block}/5m`, `data/cache_era2/{block}`,
  `data/fade_book_era2_{block}.csv`); `--shape` prints the §4.1 pull-shape
  report; `--guard` runs the block cache audit and the daily-cache guard.
  Smoke test 2026-12-23 (`--fetch --block a --limit 3`): 3 symbols, 0 failed,
  139 sessions each; the three declared early closes carry 44–48 RTH bars.
  Log: `logs/era2_pull_smoke_1223.log`. The full pull is the owner's decision
  (6 in `docs/OWNER_DECISIONS.md`).
- `era2_cache_audit.py` (**pre-registered 2026-12-23**): the same A/B/C/D
  corporate-action audit as `era_cache_audit.py`, on one block cache
  (`--cache`, `--book`, `--tag`), with a pre-registered PASS rule instead of
  a fixed expected set: every mismatch name must be a constant factor (within
  5%), every step the only persistent step for its symbol with a stable
  post-step ratio and a split- or distribution-consistent factor, and every
  exposed row a first-session mismatch name or a step row; otherwise exit 1.
  `--selfcheck` on the first-era cache reproduces the known state (12
  mismatch names, 2 steps BDX 2026-02-10 and BKNG 2026-04-06, 2 exposed rows,
  pooled book+era 492 at +0.249%, without exposed 490 at +0.236%) and exits
  0. The first selfcheck run failed on BNY's 3.27% ratio spread against a 3%
  constant-factor tolerance; that output is kept in
  `logs/era2_cache_audit_selfcheck_1223_firstrun.log`, the labelled tolerance
  correction to 5% is in the file, and the second run is
  `logs/era2_cache_audit_selfcheck_20261223.log`.
- `era2_boundary_pool.py` (**pre-registered 2026-12-23**): the first-session
  top-20 RVOL pick reconstruction on a block cache with the pinned universe,
  the mismatch factors, raw and corrected gaps and the fade filter for each
  mismatch name. PASS (exit 0) when the reconstruction reproduces the block
  book's first-session rows, the mismatch names are constant factors (within
  5%) and the corrected prior close changes no first-session fade trade; exit
  1 otherwise. `--selfcheck` on the first era reproduces `era_boundary_pool.py`
  (12 mismatch names, booked AMAT, APP, EQT, MMM, TPL, the same 20-name pick,
  only BDX and MNST change filter status outside the top 20, no boundary
  trade), PASS in about 38 s; log
  `logs/era2_boundary_pool_selfcheck_20261223.log`.
- `era2_clean_rebuild.py` (**pre-registered 2026-12-23**): the §4.4 clean
  rebuild of one block cache and book into new files
  (`data/cache_era2_adj/{block}`, `data/fade_book_era2_{block}_clean.csv`);
  the raw cache and raw book are not edited. Its `--selfcheck` on the first
  era reproduces the reviewed clean rebuild byte for byte (`fade_book_oos_clean.csv`,
  146 trades, md5 `7193dbb3c34d62d6d30d1045245e4096`), the two removed exposed
  rows, the four shared rows whose gap moves by <=0.11 pp, the copied-name
  worst single day (DOW 2026-03-30 1.48%), and the published summaries (clean
  era −0.188% [−0.912, +0.603], LONG +0.369%, SHORT −0.588%, clean pooled
  490 at +0.236% [−0.181, +0.654]), PASS (exit 0, about 2 minutes); log
  `logs/era2_clean_rebuild_selfcheck_20261223.log`.
- `era2_repro_check.py` (**pre-registered 2026-12-23**): the pinned rebuild
  guard for a raw block book (byte-identical = REPRODUCES, exit 0; DIFFERS
  exit 1; missing input or failed rebuild exit 2). Its `--selfcheck` on the
  first era reproduces the committed era book byte for byte (148 trades, md5
  `1f5198605c071a1a0f34e62bc96045f1`), REPRODUCES (exit 0, about 2 minutes);
  log `logs/era2_repro_check_selfcheck_20261223.log`.
- `era2_report.py` (**pre-registered 2026-12-23**): executes the
  `docs/SECOND_ERA_PLAN.md` §5 evaluation report on a clean block (`--block
  a|b|ab`): eligible sessions (reference symbol full session, no declared
  early close, excluded rows listed), primary sample and all-rows
  sensitivity, nets at 2.86 and 18 bps, LONG/SHORT, difference versus the
  in-sample book (4,000 draws, seed 20261128), gap bands, months, top 10
  trades, exposed rows, and the pre-registered label (lower bound > 0
  REPLICATES, upper bound < 0 REFUTES, else NO REPLICATION, NO REFUTATION).
  Its `--selfcheck` on the first-era clean book reproduces every checked
  value (146 trades, −0.188% [−0.912, +0.603], LONG +0.369%, SHORT −0.588%,
  pooled 490 at +0.236%, no exposed row left), PASS (exit 0, about 14 s); log
  `logs/era2_report_selfcheck_20261223.log`.

### 8.12 Second-era Block A/B and the 2026-12-25 forward refresh (2026-12-24..26)

**Block A (2026-12-24/25, committed at `c0cc48b`).** Pulled 494 of 504 symbols
for 139 sessions (2025-07-01 .. 2026-01-16); the BNY vendor ticker was a
different issuer and is fetched under `BK` (labelled correction in
`era2_pull.py`). Raw book 254 trades / 112 sessions, md5
`c66c331ca954b9111172403ed522b1c3`. Cache audit PASS (17 mismatch names, 7
steps, 4 exposed rows; rules A and C corrected and labelled in the file, first
failing log `logs/era2_cache_audit_a_20261224_firstrun.log`). Boundary pool
FAIL as a true finding (AMCR 2025-07-01, raw gap −79.93%, corrected gap
+0.33%, no trade; rule not changed). Clean rebuild PASS: 252 trades / 111
sessions, 2 rows removed (AMCR 2025-07-01, TPL 2025-12-23). Reproduction:
REPRODUCES. Report: primary clean eligible 250 trades / 109 sessions, mean
+0.489% [+0.132, +0.845], net 2.86 bps +0.461% [+0.104, +0.816], net 18 bps
+0.309% [−0.048, +0.665]; verdict **REPLICATES**. Outputs
`data/era2_*_a.txt`, full write-up in `docs/SECOND_ERA_PLAN.md` §7.

**Forward refresh (2026-12-25).** `refresh_forward.py --end 2026-12-24` (window
stops at 2026-12-23) fetched 507/511 symbols, 0 failed; book 38 trades / 16
sessions / 35 symbols, last session 2026-12-21, mean +0.047% gross, win 44.7%,
md5 `a9dc7d93e9e35d83a2bf8971b582f452`; ≥6% log unchanged at 13 trades / 9
sessions (last 2026-12-18). All checks passed except `paper_data_check.py`
(rc=1, panel 536 vs 533); the full transcript is kept in
`logs/refresh_forward_20261225.log`.

**Paper panel freeze (labelled correction, 2026-12-26).** The new forward
sessions (2026-12-21..23) extended `data/cache_fwd`, and
`paper_engine.load_panel()` used its full calendar, growing the paper panel
from 533 to 536 sessions and failing `paper_data_check.py` (first failing log
`logs/refresh_forward_20261225.log`, kept). `paper_engine.load_panel()` now
cuts the calendar at `PANEL_END = 2026-12-18`, so later forward refreshes do
not change the paper-study sample. The expected shape stays 533 x 505; no
check was weakened. `paper_long_history_check.py` reports 533 sessions / 22
periods again (NOT RUNNABLE, unchanged).

**Owner decision 1 (2026-12-26): no trades after 1 pm on declared early
closes.** Forward rows on a declared 1 pm early close from 2026-12-24 onward
are dropped by `forward_cache.py --run` (and by the `forward_repro_check.py`
rebuild); the disclosed 2026-11-27 rows stay in the book and log, not edited.
`early_close_check.py` stays the guard and must return CLEAR. The rule in
`docs/PREREG_GE6.md` §7, the gate and the kill-switch thresholds do not change.

**Block B (2026-12-26/27).** Pulled 491 of 504 symbols for 83 sessions
(2025-03-03 .. 2025-06-30); 13 pinned symbols had no bars (BF-B, BRK-B, ECHO,
FDXF, FISV, HONA, MRSH, P, Q, SKYD, VMRK, VYLR, `_VIX`). Raw book 182 trades /
59 sessions / 142 symbols, md5 `532d7cb272aa5c0fbc7b6339e012bfc5`. Cache audit
PASS: 21 mismatch names, 4 in-block steps (FAST 2025-05-22, IBKR 2025-06-18,
ORLY 2025-06-10, FTV 2025-06-30), 1 exposed row: AMCR 2025-03-03 LONG, raw gap
−79.88%, gross −1.22%. Boundary pool FAIL as a true finding: AMCR rank 1 on
2025-03-03, raw gap −79.88% makes a spurious LONG row; corrected gap +0.59%
(no trade); rule not changed, raw row kept. Clean rebuild PASS: 180 trades / 59
sessions, 2 rows removed (AMCR 2025-03-03, BKNG 2025-04-04), md5
`1e9782b576be98b64a57bd4bcea8a946`. Reproduction: REPRODUCES. Report: clean
eligible 180 trades / 59 sessions, mean +0.589% [−0.028, +1.190], net 2.86 bps
+0.561% [−0.056, +1.162], net 18 bps +0.409% [−0.208, +1.010], LONG 85 +0.310%
[−0.554, +1.223], SHORT 95 +0.839% [−0.071, +1.735]; verdict **NO REPLICATION,
NO REFUTATION**. Pooled A+B (information only): 430 trades / 168 sessions,
+0.531% [+0.199, +0.862], win 56.7%, minus book +0.115 pp [−0.483, +0.710],
**REPLICATES** (information only). Outputs `data/era2_*_b.txt`,
`data/fade_book_era2_b*.csv`, `data/era2_report_ab.txt`; details in
`docs/SECOND_ERA_PLAN.md` §7.

### 8.13 Three follow-up commitments (2026-12-27): #6, #8, #10

**#10 numeric doc claims.** `doc_check.py` extended (labelled) with claims
7-12: README book line (trades/sessions/dates/md5), fade state-table row
(trades/sessions/net at 18 bps/total), the nine-name fault list and six
single-day names against `paper_data_check.EXPECTED_SEGMENTS` /
`EXPECTED_SINGLE_DAY`, 5-minute fault row counts/names against
`paper_5m_check.EXPECTED_BOUNDARY` / `EXPECTED_INTERIOR`, and the era audit
summary against `data/era_cache_audit.txt`. Extension first run failed only on
the word form "twelve" vs "12 names" (kept in
`logs/doc_check_1227_firstrun.log`); `word()` now uses digits above nine; PASS.

**#8 forward freshness guard.** `forward_freshness.py` (new) holds the declared
NYSE calendar 2026-11-25..2027-12-31 (12 closures; early closes 2026-11-27,
2026-12-24, 2027-11-26) and a session complete at 22:00 UTC on its day.
`record_last` = max date in `data/cache_fwd/1d_SPY.json`; behind = declared
sessions in `(record_last, latest_completed]`. Exit 0 FRESH / 1 BEHIND n /
2 missing input / 4 CALENDAR ENDED; `--asof ISO` reproduces a past check. It is
a fast check (18 fast, 21 total) and a refresh check (11 in `refresh_forward.py`),
and the progress page shows a freshness line. It failed BEHIND 1 (missing
2026-12-24) before the 2026-12-27 refresh and passes FRESH after it.

**#6 clean rebuild for the nine-name fault.** `fault_clean_rebuild.py` (new)
builds `data/cache_ext_adj` (copy of `cache_ext`; the nine names' 5m and 1d
o/h/l/c on fault dates scaled by data/cache close / cache_ext close; factors
constant within 0.40%; adjusted close equals data/cache to 2.2e-16) and
rebuilds beside the old files:
- ATR: old 2906 trades at -0.518% / -1506.1pp, clean 2915 at -0.488% /
  -1422.1pp (`data/atr_book_trades_clean.csv`, md5
  `fdbae54cdd61a8a84bbcfa24460fd74d`); nine-name boundary exposure 5 rows /
  -83.58pp becomes 1 row / +3.58pp; 8 trades old-only, 17 clean-only, 10
  shared date-symbol groups changed. The fault moves the ATR totals.
- ORB: same 2860 picks and 2075 filled bias stops, mean +0.119% gross, net
  -0.061%, $-12,631 (`data/orb_record_ext_clean.csv`, md5
  `6bc2041425c67baf0d484b02468ea587`); only the stored exit price on 20 rows on
  the nine names changes. ORB P&L is not affected.
- Daily panel: same 3009 rows and net dollars (fade +$8,114, ORB -$12,631,
  top-20 -$1,305, burst +$588); 14 nine-name price rows rescaled
  (`data/daily_panel_clean.csv`). P&L not affected.
The ORB rebuild pins the universe to the frozen `data/sp500_symbols.csv`
without KVUE to match the old 2026-11-25 run (502 panelled symbols); earlier
runs kept in `logs/fault_clean_rebuild_1227_firstrun.log`,
`..._run2_universe.log`, `..._run3_frozen_universe.log`. Old books, cache,
verdicts and ledger are unchanged.

### 8.14 Two doc suggestions (2026-12-28): refresh-state sync and forward doc claims

**Refresh-state sync.** After the 2026-12-27 refresh to 2026-12-24, README,
`docs/GATE_DAY_RUNBOOK.md` and `docs/OWNER_DECISIONS.md` still named
2026-12-23 as the forward data end. They now state the refreshed record:
forward data to 2026-12-24, `forward_freshness.py` FRESH (exit 0), forward book
38 trades / 16 sessions (last trade 2026-12-21), ≥6% log 13 trades / 9 sessions
(last 2026-12-18), LONG 5 trades / 5 sessions at +0.642% net. Runbook §4 names
2027-11-26 as the next early close and records the 2026-12-28 CLEAR reading
(no row on 2026-12-24). No rule, book, log or ledger changed.

**Forward doc claims.** `doc_check.py` extended (labelled) with claims 13-15:
the three README forward pulled-to dates vs `data/cache_fwd/1d_SPY.json`; the
LONG diagnostic trades/sessions/net vs `data/ge6_forward_log.csv`; the forward
rebuild line (trades, md5, log rows) vs `data/fade_book_fwd.csv` and the log.
The extension first run failed only on a parser fault (claim 14 regex read
"+0.642" without the % sign); the output is kept in
`logs/doc_check_1228_firstrun.log`. The matcher was fixed, the claim was not
changed; PASS (18 fast / 3 heavy / 11 refresh / 7 not in refresh; numeric
claims 7-15 pass). No check was weakened.

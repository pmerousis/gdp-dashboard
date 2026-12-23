# Longer-history plan for the paper H1/H2 rerun (blocked locally)

**Written:** 2026-12-21.
**Status: blocked on data.** No local daily history is long enough. This file
records what is needed and the rule for the rerun, so no decision waits on it.
No rule, book, threshold or ledger is changed.

## Why

`docs/PAPER_ENGINE.md` §2.3 states the limit before the run: the daily panel
has **533 sessions** (2024-11-04 .. 2026-12-18), only **22 non-overlapping
monthly periods**, so the residual-reversal return claim (H1) and the factor
neutrality claim (H2) cannot be settled. H1 came back NOT SUPPORTED with a
paired difference CI of [−1.341%, +1.235%]; that interval is wide because of
the sample, not only because of the market. H2's risk direction matched the
paper but failed its formal rule on the `|mean net beta| > 0.10` clause.

## What is needed

1. **At least 120 non-overlapping 21-session monthly periods** — 60-session
   lookback plus 120 × 21 = 2,580 sessions, roughly 10 calendar years of daily bars.
2. Daily split-adjusted bars for the 503 pinned snapshot names plus SPY and
   QQQ, in the existing `1d_{SYM}.json` format
   (`t` epoch seconds, `o`, `h`, `l`, `c`, `v`).
3. A **new cache directory** (for example `data/cache_long`), not an edit of
   `data/cache`, `data/cache_ext`, `data/cache_fwd`, any book, forward log or
   ledger.
4. A **data plan** that serves more than two years of daily history. The local
   caches all start 2024-11-04; `data/pm_hist` starts 2026-05 and holds
   intraday bars (about 15-minute spacing), not daily history. On 2026-12-23
   the saved `POLYGON_API_KEY` is bare and serves price bars, but the free plan
   serves only about two years of history (see `docs/FOLLOWUPS.md` §7.1), so
   the ten-year daily feed still needs a paid plan.

## Guards before the rerun

Run, and require exit 0:

```bash
python3 paper_data_check.py          # nine-name segment state of the panel
python3 corporate_action_audit.py    # corporate-action steps in the daily feed
python3 paper_long_history_check.py  # >= 2,580 clean sessions (exit 0 RUNNABLE)
```

The longer cache must pass the same corporate-action check as the current
one: no unexplained near-constant ratio segments, and every split or spin-off
adjusted consistently. The 2026-12-21 audit (`corporate_action_audit.py`) found
that `data/cache_ext` carries the unadjusted corporate-action steps while
`data/cache` is continuous; the longer feed must be adjusted the way
`data/cache` is.

## Pre-registered rerun rule (fixed 2026-12-21, before any longer data exists)

- Rerun `paper_backtests.py` H1 and H2 on the long clean panel with **the same
  definitions**: monthly 21-session formation / 21-session hold, equal-weight
  deciles, 18 bps stress cost; 60-session SPY-factor cross-sectional OLS with
  intercept; paired bootstrap 10,000 draws, seed 20261220.
- **H1** is SUPPORTED only if the paired residual-minus-conventional 95% CI is
  above zero **and** residual net mean > 0 at 18 bps. **H2** is SUPPORTED only
  if residual mean |net beta| < conventional mean |net beta| **and**
  |conventional mean net beta| > 0.10.
- Report `paper_robustness.py` alternatives A (120-session lookback) and B
  (equal-weight factor) beside the primary result, and rerun H3/H4 only as
  descriptive context (they are separate rules).
- **No new rule, cell, threshold or cost convention is added by the rerun.**
  If the longer sample changes an H1/H2 verdict, that belongs in
  `docs/PAPER_ENGINE.md` with the sample stated; it does not change
  `docs/PREREG_GE6.md`, the fade book, the forward log or the trial ledger.

## Stated limits that do not go away

- The universe is the current S&P 500 snapshot: **survivorship bias** remains
  (a point-in-time membership history would be a separate data need).
- The factor model stays **market-only (SPY)**: no FF3/SMB/HML, no book equity,
  no 36-month regression, unlike the papers.
- Costs stay flat (18 bps stress, 2.86 bps tick floor): no short borrow, no
  market impact.

## When the data arrives

1. Put the adjusted daily files in a new cache directory and run the three
   guards above.
2. Rebuild the panel for the long cache (a new loader or a `--cache` option;
   do not overwrite the existing panel outputs).
3. Rerun H1/H2 (and the A/B alternatives) with the pre-registered rule; record
   the result under a new dated section in `docs/PAPER_ENGINE.md`, and let the
   owner decide whether any new result enters the trial ledger under
   `docs/TRIAL_ACCOUNTING_PROPOSAL.md`.

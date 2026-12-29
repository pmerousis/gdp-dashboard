# Pre-registration — shorting gap-ups into a declining 9 or 21 EMA

**Written:** 2026-12-28 (UTC), before the first run of
`ema_bounce_short_study.py`.
**Status:** new pre-registered study. It changes no old book, cache, log, result,
lock or trial ledger.
**Question:** does adding short entries for gap-ups that bounce into a declining
9 or 21 EMA add anything to the fade book?

## 1. Source rule and what is simplified

Martin Luk's short pullback rule says: the stock has already broken down (for
example, lost the 50 EMA); it bounces into declining resistance at the 9, 21 or
50 EMA; ideally it gaps up into that level; wait for intraday weakness (a 1- or
5-minute breakdown); stop at the high of the day.

This study is a simple mechanical version on daily EMAs and 5-minute bars. It
keeps: a broken-down stock, a declining 9 or 21 EMA, a gap-up into that level,
a touch of the level, a 5-minute close back below it, a stop at the high of the
day so far, and an exit at the close. It does **not** test sector weakness,
anchored VWAP, old swing lows, the 50 EMA as a separate resistance level,
1-minute breakdowns, scale-outs or re-entries after a stop.

## 2. Data (fixed before the run)

- **Universe:** the 503 names in the pinned `data/sp500_symbols.csv`, plus SPY
  for the benchmark. BRK-B and BF-B have no 5-minute cache file; they are
  skipped. 501 names remain. This is a current index list: survivorship bias is
  not corrected.
- **Sessions:** the 143 sessions 2026-05-04..2026-11-24, the same window as
  `data/fade_book_ext.csv`.
- **Daily prices:** `data/cache` (through 2026-11-02) plus the
  `data/cache_fwd` tail through 2026-11-24, scaled at the last overlapping
  close, with SNDK pre-split prices divided by 9.5 (the same adaptation as
  `paper_engine.py`). `data/cache_ext` daily bars are not used for EMAs.
- **Intraday prices:** `data/cache_ext/5m_*.json`, regular-hours 5-minute bars.
  Each session's 5-minute OHLC is multiplied by one factor:
  `daily open / first 5-minute open`. This maps the raw 5-minute bars into the
  adjusted daily price space, using only the open (known at 09:30). Returns are
  unchanged by the factor.
- **EMA timing:** daily EMAs use closes through the prior session only. For
  session t, the level is `EMA_N[t-1]`, where N is 9 or 21. No same-day close is
  used to set the level.
- **Bar quality:** a symbol-session is used only if its first 5-minute bar is
  09:30 and its last bar is 15:55. Partial or missing sessions are skipped and
  counted. Daily prices must be finite at the prior close and at the current
  open.
- **Existing fade book:** `data/fade_book_ext.csv` has 344 trades over 114
  sessions. A new signal on a symbol-session that is already in that book is
  excluded, so the new set is strictly additional.

## 3. The rule (one short trade per symbol-session per cell)

For each cell N in {9, 21}, at the prior close t-1:

1. **Broken down:** `C[t-1] < EMA50[t-1]`.
2. **Declining resistance:** `EMA_N[t-1] < EMA_N[t-6]` (the level is lower than
   it was five sessions earlier). Let `L = EMA_N[t-1]`.

On session t:

3. **Gap-up into the level:** `open[t] > C[t-1]` and `open[t] < L`. A gap that
   opens at or above L has gone through resistance, not into it, and is skipped.
4. **Bounce:** at least one 5-minute bar's high reaches or exceeds L.
5. **Weakness:** from the first touching bar onward, the first 5-minute bar
   whose close is below L. That bar is the trigger bar.
6. **Entry:** short at the open of the next 5-minute bar. Skip if there is no
   next bar, or if that open is at or above the stop.
7. **Stop:** the highest 5-minute high from 09:30 through the trigger bar (the
   high of the day so far), fixed at entry. Checked from the entry bar onward:
   if a bar opens at or above the stop, cover at that open; if its high reaches
   the stop, cover at the stop. The stop is checked before the close exit.
8. **Exit:** if not stopped, cover at the close of the last 5-minute bar of the
   session (15:55 bar). No target, no trailing exit, no overnight hold.
9. **One trade per cell per symbol-session:** only the first trigger is used.
10. **Cost:** 18 bps round trip per trade; a stop fill pays an extra 10 bps.
    The cost-floor sensitivity replaces 18 bps with 2.86 bps and leaves the stop
    slip unchanged. Borrow cost and short-locate fees are not included.

## 4. Primary tests and decision rule

The primary scope is **gap-up at least 3.0%**, the same gap floor as
`fade_book_ext.csv`. There are two pre-registered cells: declining 9 EMA and
declining 21 EMA. Each cell is tested on its incremental trades only (existing
fade-book symbol-sessions excluded).

- **Statistic:** mean net return per trade at 18 bps, with a bootstrap interval
  clustered by session (10,000 draws, seed 20261228).
- **Multiplicity:** two cells are one family. Each cell needs a **97.5%**
  interval lower bound above zero (Bonferroni for two tests; the 95% interval is
  also reported for the repo convention).
- **Decision:**
  - **ADDS:** at least one primary cell has mean net > 0 and its 97.5% interval
    lower bound > 0.
  - **NO ADD:** anything else.
- A cell with mean net > 0 and a 95% lower bound above zero but a 97.5% lower
  bound at or below zero is reported as not established after the two-test
  adjustment.

## 5. Pre-declared secondary output (no separate verdict)

1. **No gap floor:** the same two cells on all gap-ups (`gap > 0%`), still
   excluding existing fade-book symbol-sessions. Reported with 95% and 97.5%
   intervals; it is the broader rule the question literally asks about, not the
   gap-band addition.
2. **Cost floor:** primary cells at 2.86 bps instead of 18 bps.
3. **Short-SPY benchmark:** same-timestamp short SPY return, charged 18 bps,
   from the entry bar open to the close of the exit bar. Excess is the trade's
   net return minus that short-SPY net return.
4. **Combined-book effect (primary scope):** equal $10,000 notional per trade.
   Existing fade book net = `pnl - 18 bps`; new trades = their net returns.
   Report for each primary cell, over all 143 sessions and over the 114
   fade-book sessions: new total dollars, mean dollars per session, positive
   sessions, worst day, combined total versus fade-book-only total, and the
   correlation of new-trade daily dollars with fade-book daily dollars on
   sessions where both are active. The verdict does not depend on this block.
5. **Descriptive:** excluded fade-book overlaps, skipped entry cases, exit
   reasons, stop rate, bars held, entry clock, trades per active session, and
   symbol-session overlap between the 9 EMA and 21 EMA cells.

## 6. Limits stated in advance

- All 143 sessions are in-sample for this rule. No out-of-sample claim.
- The S&P 500 list is today's list; survivorship bias remains.
- The 5-minute entry is a proxy for Luk's discretionary 1- or 5-minute
  breakdown and the high-of-day stop is wide compared with his usual risk.
- Both cells trade short only. A rising market can make a short-only rule lose
  even when it has cross-sectional edge; the short-SPY benchmark separates
  market direction from stock selection as much as this data allows.
- Trades can overlap across symbols and are not a portfolio equity curve.
- Equal $10,000 notional per new trade would make the new set much larger than
  the fade book; the combined-book block is arithmetic, not a sizing plan.
- No borrow cost is included. Shorting small gap-up names at 18 bps may be
  optimistic; the 2.86 bps floor is the other reference point, not a promise.

## 7. Trial accounting

This is one pre-registered family with two cells (9 EMA and 21 EMA). Owner
decision #4 (whether studies after the ledger closed enter the count) is open.
By its default, N = 433 is unchanged and `data/fade_trial_ledger.csv` is not
edited.

## 8. Outputs

- Script: `ema_bounce_short_study.py`
- Result: `data/ema_bounce_short_study.txt`
- Trades: `data/ema_bounce_short_trades.csv`
- First-run log: `logs/ema_bounce_short_20261228_firstrun.log` (kept)
- Rerun log after loader fix: `logs/ema_bounce_short_20261228.log`

**Post-run parser correction (2026-12-28):** the first run failed before
reading any data because the 5-minute loader called `.dt` on a `DatetimeIndex`.
The loader now wraps it as a `Series`. The rule, sample, costs and decision
labels were not changed. The first-run log is kept.

**Post-run reporting correction (2026-12-29):** the 2026-12-28 run printed the
`gap_ge_3 == False` rows (gap below 3%) under the label "all gap-ups" in the
no-floor secondary and in the broad combined-book block. The pre-registered
no-floor secondary is all gap-ups above 0%. Both now select every trade for
the span. Primary cells, rule, sample, costs and decision labels are unchanged;
the trade CSV is byte-identical. Old output is kept in
`data/ema_bounce_short_study_20261228_initial.txt`, old log in
`logs/ema_bounce_short_20261228.log`, and corrected log in
`logs/ema_bounce_short_20261229.log`. The corrected all-gap counts are 2,748
for 9 EMA and 2,082 for 21 EMA (the old run printed 2,637 and 1,977).

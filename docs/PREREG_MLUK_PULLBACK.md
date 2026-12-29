# Pre-registration — mechanical Martin Luk long pullback rule

**Written:** 2026-12-28 (UTC), before the first run of `mluk_pullback_study.py`.
**Status:** new pre-registered study. It changes no old book, cache, log, result,
lock or trial ledger.
**Source rule:** the 20-page summary of the TraderLion podcast with Martin Luk
(Ch. 2 p5, Ch. 4 p7, Ch. 5 p8, Ch. 9 p12). This is a simple daily-bar
approximation, not a test of his discretionary trading.

## 1. What is imported and what is simplified

The source long pullback rule has five parts: a strong stock in a strong sector;
a pullback to a rising 9 or 21 EMA; the index near support; an intraday
undercut and reclaim of the level; buy the reversal with a stop under the
intraday low. He sells into strength or on loss of the 9 EMA.

This study keeps the mechanical core and fixes every choice before the run:

- **Kept:** leading stock (above the 50 and 150 EMA), rising 21 EMA, daily
  undercut and reclaim of the 21 EMA, entry after the signal, stop under the
  signal-day low, exit on loss of the 9 EMA.
- **Not tested (simplified away):** sector strength, index-at-support filter,
  recent high-volume gap, anchored VWAP, old swing highs, intraday 15-minute
  entry, scale-outs, and the short version. Those need data or judgement that
  this simple daily test does not have.

Because every choice is a daily-bar proxy, a positive result is a result for
this mechanical version only. It is not proof that Luk's discretionary rule
works.

## 2. Data (fixed before the run)

- Universe: the 503 names in the pinned `data/sp500_symbols.csv`, plus SPY for
  the benchmark. This is a current index list: survivorship bias is not
  corrected.
- Daily bars: `data/cache` (2024-11-04..2026-11-02) plus `data/cache_fwd`
  (..2026-12-18), cut at `PANEL_END = 2026-12-18` so later forward refreshes
  cannot change the study. The tail is scaled at the last overlapping close,
  and SNDK pre-split prices are divided by 9.5 (2026-11-20 split), the same
  adaptation as `paper_engine.py`. `data/cache_ext` daily bars are not used
  (the nine-name fault).
- Sample: 533 sessions, 2024-11-04..2026-12-18. Signals are taken only from
  index 160 onward, so all EMAs have warmed up and the study has a fixed start.
- Data QA done before this rule was written: all 503 names and SPY have both
  daily files; 10 names have some missing OHLC days (AES, BF-B, BRK-B, FDXF,
  HONA, KVUE, Q, SNDK, TECH, VYLR). No outcome or signal count was computed
  before this rule was written.
- Missing prices: a signal needs finite prices at t-5, t-1 and t, and a finite
  next open. If a held name has a missing day, the trade exits at its last
  valid close and is labelled `data_gap`.

## 3. The rule

`EMA_N[t]` is the daily close EMA with span N (`pandas ewm`, `adjust=False`,
`min_periods=N`), using closes through session t only. `O, H, L, C` are the
daily open, high, low and close.

At the close of session t (t >= 160), a LONG signal exists when all of these
hold:

1. **Leading:** `C[t] > EMA50[t]` and `C[t] > EMA150[t]`.
2. **Rising level:** `EMA21[t] > EMA21[t-5]`.
3. **Pullback from above:** `C[t-1] > EMA21[t-1]`.
4. **Undercut and reclaim:** `L[t] <= EMA21[t]` and `C[t] >= EMA21[t]`.

Entry and exit:

- **Entry:** at the next session's open, `O[t+1]`. If the next open is missing
  or `O[t+1] <= L[t]` (the stop is already breached), skip the signal.
- **Stop:** `L[t]`, the signal day's low. From the entry day onward: if a
  later session opens at or below the stop, fill at that open; if its low
  reaches the stop, fill at the stop. The stop is checked before the EMA9 exit
  on the same day.
- **Exit:** at the close of the first session whose close is below `EMA9`
  (`C[d] < EMA9[d]`). If neither stop nor EMA9 exit occurs by 2026-12-18, exit
  at the last valid close (reason `end` or `data_gap`).
- **One position per symbol:** skip a new signal in a symbol if an earlier
  trade in that symbol is still open on the signal day. A signal on the exit
  day is allowed (the old trade leaves at the close, the new one enters at the
  next open).
- **Cost:** 18 bps round trip per trade; a stop fill pays an extra 10 bps.
  The cost-floor sensitivity replaces 18 bps with 2.86 bps and leaves the stop
  slip unchanged. No other costs or borrow are added (long only).

## 4. Primary test and decision rule

The primary unit is one trade's net return in percent. There is one primary
cell; no threshold or alternative exit is used to decide the verdict.

- **Estimate:** mean net return per trade at 18 bps, with a 95% interval from
  10,000 bootstrap draws clustered by entry session (seed 20261228).
- **Benchmark:** SPY bought at the same entry-day open and sold at the same
  exit-day close, charged the same 18 bps. `excess_pct` is the trade's net
  return minus that SPY net return.
- **Decision labels:**
  - **BEATS CASH AND SPY:** raw net interval lower bound > 0 AND excess net
    interval lower bound > 0.
  - **MARKET BETA ONLY:** raw net interval lower bound > 0, but excess net
    interval lower bound <= 0.
  - **NEGATIVE:** raw net interval upper bound < 0.
  - **NO DISTINGUISHABLE EDGE:** anything else.

## 5. Pre-declared secondary output (no separate verdict)

- Net result at the 2.86 bps cost floor, and its excess over SPY at that floor.
- The same raw and excess intervals clustered by entry calendar week (the
  primary interval clusters by entry session, which does not fully handle
  overlapping multi-day holds).
- Entry-year split (2025 and 2026), exit-reason counts, holding days, win rate,
  profit factor, worst trade, and trade concentration (sum of the best 10
  trades / sum of all trades).
- SPY buy-and-hold over the full 533-session sample.

These are reported as shape and robustness only. They do not change the
primary label.

## 6. Limits stated in advance

- All 533 sessions are in-sample for this rule. No out-of-sample claim is
  possible from this test.
- The S&P 500 list is today's list; names that left the index are absent and
  delisted names are not added.
- The rule holds only long positions and can take several at once; trades
  overlap and are not a portfolio return series. The study reports trade-level
  means, not an account equity curve.
- The daily-bar proxy can enter a day after the pullback low is already known
  and can stop at the signal-day low, which is wider than a 15-minute low.
- The source document itself is an auto-subtitle summary; the rule above was
  read from its pages, not from the video.

## 7. Trial accounting

This is one pre-registered family and one primary cell. Owner decision #4
(whether studies after the ledger closed enter the count) is open. By its
default, N = 433 is unchanged and `data/fade_trial_ledger.csv` is not edited.

## 8. Outputs

- Script: `mluk_pullback_study.py`
- Result: `data/mluk_pullback_study.txt`
- Trades: `data/mluk_pullback_study_trades.csv`
- First-run log: `logs/mluk_pullback_20261228_firstrun.log` (kept)
- Corrected-display rerun log: `logs/mluk_pullback_20261228.log`

**Post-run display correction (2026-12-28):** the first run printed the two
percent constants as `0.18 bps` and `0.10 bps`. They were always 18 bps and
10 bps; only the label changed. The rule, sample, costs, intervals and verdict
were not changed. The first-run log is kept.

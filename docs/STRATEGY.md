# Gap-Band Opening-Range Strategy — spec v1

**Status:** paper-trade only. Every number below comes from 21 sessions
(2026-10-05 → 2026-11-02, 420 picks / 320 candidates / 55 trades) and no part of
it has been tested on data it was not discovered on. Section 9 lists what that
costs you.

**Provenance:** `entry_cost.py` (sections 1–8) and `data/entry_cost_report.txt`.
The scanner, settler and earlier studies (`relative_volume.py`, `orb_stop.py`,
`orb_pnl.py`, `filter_research.py`) are unmodified.

---

## 0. What this is, in one paragraph

Rank the S&P 500 by how explosive the first five minutes were, keep the top 20,
and then trade **only** the ones whose first bar moves *against* a ≥3% overnight
gap. Enter at the 09:35 close (not on a breakout), stop at the opening bar's
opposite extreme, exit at the close. The volume ranking is what puts the name on
the list; the gap direction is what decides whether the first bar means anything.

## 1. Universe and data

| | |
|---|---|
| Universe | the full S&P 500 list. **No dollar-volume or liquidity pre-filter** (see below) |
| Bars | Yahoo 5-minute regular-hours bars, 09:30–16:00 ET |
| Daily | Yahoo daily bars — prior close and the 14-day volume baseline |
| Session | NYSE cash session only. No pre/post-market data is used anywhere |

The 14-day volume baseline must be **total daily volume from the daily chart**,
not the sum of 5-minute bars: summed intraday misses 14–30% of the printed
volume (off-exchange and closing auction) and would flatter every reading.

**Do not shorten the universe to the most liquid names.** The signal is volume
relative to the name's *own* history, so it points away from the mega-caps. Of the
55 gap trades, only 31 are inside the top 150 by 14-day dollar volume — the three
best (CCI, AMT, SBAC) are all outside it, and pre-filtering would have removed 20
of the 51 distinct names. Scan all 500.

## 2. The 09:35 decision (all inputs known at 09:35:00)

Let `B` be the 09:30–09:35 bar and `P` the previous session's official close.

```
gap     = B.open / P - 1
range   = B.high - B.low
body    = |B.close - B.open|
body_frac = body / range                (0 if range == 0)
close_pos = (B.close - B.low) / range   for a bullish bar
          = (B.high - B.close) / range  for a bearish bar
side    = LONG if B.close > B.open, SHORT if B.close < B.open, else no trade
```

Rules, applied in this order. Fail any one and the name is dropped — there is no
partial trade, no scaling in, no "almost".

| # | Rule | Why |
|---|---|---|
| R1 | `B` exists and is a complete 09:30 bar | halts and partial histories are not tradable |
| R2 | `body_frac >= 0.25` | 100 of 420 picks were dojis; a doji has no direction to trade |
| R3 | `sign(gap) != sign(side)` — the gap points **against** the bar | this is the entire edge; the same bar *with* the gap is −0.39%/trade |
| R4 | `abs(gap) >= 3.0%` | gap-opposed, close entry, by band: <1% n=40 +0.04% (45% win) · 1–3% n=41 −0.43% (49%) · ≥3% n=55 +1.07% (65%). The edge steps up only above 3% |
| R5 | `risk_pct` (section 4) between 0.2% and 8% | below 0.2% the stop is inside the noise and sizing explodes; above 8% the loss is not worth the trade |

There is **no upper gap limit**. ≥8% gaps paid +0.92% on 12 trades — not worse
than 3–5%, just rarer and wider.

Quality tier (does not change the decision, only what you expect):

- **Tier A** — `close_pos <= 0.70`: the bar gave back at least 30% of its range
  from the extreme it would have had to break. 15 trades, 60% win, +1.56%,
  worst −2.15%.
- **Tier B** — everything else that passes R1–R5. 40 trades, 60% win, +0.73%,
  worst −6.92%.

Trade both at the same size. Tier A is better per trade but 15 trades is far too
thin to size up on.

## 3. Entry

- **Price:** the close of the 09:30–09:35 bar, i.e. the print at 09:35:00 ET.
- **Order:** market (or marketable limit 5 bp through), sent 09:35:05–09:35:30.
- **Late entry:** every 5 minutes of delay cost 0.22% in this sample (09:40 entry
  +0.84%/trade, 09:45 +0.73%, 09:50 +0.57%). **If your order list is not ready by
  09:45, skip the session** — do not enter late to catch up.
- **Never** wait for the bar's high to break. That is the original rule and it
  cost +0.42%/trade in fill drag while selecting the worst candidates in the
  population (names within 0.05% of breaking returned −1.32%, 18% win).
- Measured again on the live 55 (`gap_go_check.py`): a stop at the extreme the
  gap points to fills only 14 times, because on our population the gap-up high
  is taken out on 28% of the short trades and the gap-down low on 24% of the
  longs. Those fills return −0.46%/trade, 29% win, 2 of 11 sessions positive.
  Even restricted to the days the level *does* break it loses — −1.10% on the
  short side (n=5), −0.11% on the long side (n=9). The break is what we fade;
  a session like 2026-11-09, where all three gap-up shorts broke and ran, is the
  28% case, not the base case.

## 4. Stop-loss

- **Level:** the opposite extreme of the 09:30–09:35 bar — `B.low` for a long,
  `B.high` for a short. Fixed at entry, never moved.
- **Type:** hard stop, live from the moment the position is on. No mental stops.
- **Risk:** `risk_pct = |entry - stop| / entry`. In the sample: median 2.44%,
  mean 2.65%, 90th percentile 4.63%, max 6.92%, min 0.48%.
- **Hit rate:** 14 of 55 trades (25%) stopped before the close. When it fires you
  take the full `risk_pct` loss and you are done with that name for the day.
- **No re-entry** after a stop-out, ever.

## 5. Exit

- **Target:** none. There is no measured target; every variant tested worse than
  holding.
- **Trailing:** none.
- **Exit:** market order at 15:55–16:00 ET, held to that point unless stopped.
- Exit timing was measured directly on the 55 trades (stop applied): exit at
  15:30 = +0.79%, at 15:55 = +0.94%, at 16:00 = +0.95%. The last half-hour is
  worth +0.16%/trade and helped only 45% of trades, so no reliable drift is being
  given up by leaving at 15:55 — the official-close alternative is worth 1 bp.
  (That +0.16 is the 55-trade sample with the stop applied, not the 326-trade
  no-stop book, which measures +0.069 on the same window; see `PAPERS.md` §1.3.)
- No overnight holds, including names that are still working at 15:59.

## 6. Position sizing

Risk a fixed fraction of equity per trade, never a fixed share count:

```
risk_dollars = equity * risk_per_trade          # risk_per_trade = 0.5% recommended
shares       = floor(risk_dollars / |entry - stop|)
notional     = shares * entry
```

Because the median stop is 2.44% away, 1% risk per trade implies a notional of
~41% of equity per position. With up to 5 open, that is ~2× gross. Use **0.5%
risk per trade** unless you deliberately want that leverage; then the median
position is ~20% of equity and 5 open is ~1× gross.

Portfolio caps (risk control, not edge — they are not in the backtest):

| Cap | Value | Reason |
|---|---|---|
| Open positions | 5 | the sample averaged 3 trades/session, max 7 |
| Trades per session | 6 | if more qualify, take the largest `abs(gap)` first |
| Names per GICS sector per session | 2 | 10 of 18 sessions had a same-sector pair; the two worst losses (FLEX −6.92%, VRT −4.51%, both 2026-10-28, both semis shorts) were the same bet |
| Total open risk | 3% of equity | 6 × 0.5% |

A same-sector cluster is one news event, not N trades: CCI/AMT/SBAC on 2026-10-23
were a single Bloomberg story about SpaceX leasing cell sites. Three winners that
day, one decision.

## 7. Expected performance (in-sample, n=55)

| | |
|---|---|
| Trades / sessions | 55 / 18 |
| Win rate | 65.5% |
| Mean | **+1.08%** per trade (median +1.20%) |
| Profit factor | 2.51 |
| Worst trade | −9.85% (with the stop-loss: −6.92%) |
| Sessions positive | 15 of 18 |
| Bootstrap 95% CI (session-clustered) | [+0.19%, +1.86%] |
| Halves | +1.74% then +0.52% |
| With the stop-loss | +0.96%, PF 2.37, 12/18 sessions |
| Gap + faded (Tier A) with stop-loss | +1.56%, n=15, 11 sessions |

At 0.5% risk per trade the average stop is 2.65% away, so the average position is
~19% of equity and **+1.08% of notional is ~+0.20% of equity per trade**. At ~3
trades a session that is roughly **+0.6% of equity per session** before costs,
with a quarter of the trades taking the full −0.5% stop. Costs (commission,
spread, borrow on shorts) are **not** in any of these figures, and the 0.6% is an
in-sample number, not a forecast.

## 8. Runbook (times ET)

```
09:31  nothing to do — the strategy needs the full 09:30-09:35 bar
09:35:05  python relative_volume.py --workers 12
          -> data/relative_volume_today.csv  (top 20 by opening-bar RVOL)
09:35:55  python gap_band_scan.py --equity <your equity> --risk 0.5 --workers 6
          -> data/orders_<session>.csv  (entry, stop, shares, tier)
09:36-09:45  send the orders; skip any name you cannot fill by 09:45
15:55  exit everything at market
16:10  append the day to data/trade_log.csv (one row per fill, planned vs actual)
```

Measured: one symbol costs 0.41 s of fetching, 0.11 s with 6 workers, so the
500-name scan is ~55 s and the order list is ready around 09:36:15. Entries land
at 09:36–09:37, about 0.1% worse than the 09:35 print on the measured delay curve
(0.22% per 5 minutes); at 09:40 the rule still made +0.84%/trade. Pre-warming the
daily bars at 09:25 would halve the requests, since only the 5-minute series
changes after the open.

`gap_band_scan.py` re-derives the gap from the daily chart and the bar's
high/low from the 5-minute data, so it enforces R1–R5 itself rather than trusting
the scanner's tags. `--offline` replays a session from `data/cache/`, which is how
it was tested.

## 9. What would make this wrong

1. **It was found in this sample.** The 3%, 0.70 and 0.25 thresholds were all
   chosen after seeing these 21 sessions. The halves (+1.74% then +0.52%) are the
   honest warning: the second half is a third of the first.
2. **The sample is smaller than it looks.** 55 trades are ~42 independent
   (session, sector) events. Remove the tower day (2026-10-23) and it is +0.96%;
   remove the memory day (2026-10-13) and +0.87%; remove both and +0.72%; remove
   the three best sessions and +0.55%.
3. **One month, one regime.** No earnings-season control, no VIX control, no
   rate-regime split. `^VIX` was unavailable in the data pull.
4. **It is an event strategy with no event feed.** Gaps are the only proxy for
   news. There is no way here to veto a name whose catalyst is a pending legal
   ruling or an FDA decision at 14:00.
5. **Costs are absent.** 0.22%/5 minutes of delay, plus spread, commission and
   short locate. The +1.08% gross is not the same as +1.08% net.

6. **The losses are index-trend days, and they are not visible at 09:35.** The
   fade made money in 15 of the 18 sessions and lost in 3; the three losers are
   days when the index trended in the same direction as the gaps (2026-10-30:
   all three gap-down, SPY −0.74%, fade −2.21%/trade; 2026-11-09: three gap-up
   shorts into a SPY +1.27% morning, −1.80%/trade at midday). Split on whether
   the index closed with the gaps: 9 sessions, 9 winners, +1.50% versus 9
   sessions, 6 winners, +0.58%. That is hindsight only — spy's first-5-minute
   move has no predictive value here (+0.04% vs +0.05% headwind on
   winners/losers), and no other 09:35 input separates the groups: fade by gap
   tercile +1.00/+1.39/+0.84%, by opening-bar tercile +1.92/+0.15/+1.10% (no
   monotone relation, all three positive). Treat a one-directional book as a
   correlation bet, and size it as one, rather than as a filter.
   The intraday version was tested anyway (`index_kill_check.py`: cut a
   position once SPY is 0.30-1.00% from its 09:30 open against it, checked
   from 09:50, filled on the next bar). The best setting (0.50%, no stop)
   adds +0.086%/trade over the fade — 90% CI [−0.018, +0.277], 8 trades
   improved and 7 hurt — and it is not a reliable trend detector: it rescued
   2026-10-30 (−2.21% → −0.49%) and today, but missed 2026-10-28 entirely
   because SPY never moved 0.5% against the book that day. It is a disaster
   brake worth ~+1.7 points on the worst sessions and ~−0.2 on the winners,
   not an edge; requiring 2-3 bars of confirmation changes nothing.
7. **No pre-market input, and none would help.** Every fetch in the project
   (`relative_volume.py`, `orb_pnl.py`, `build_cache.py`) sets
   `includePrePost=false`; `rvol` is the 09:30-09:35 bar against the 14-day
   average *daily* volume, so nothing here has ever seen the 04:00-09:30 tape.
   Pre-market *volume* cannot be obtained from this feed - Yahoo returns
   pre-market OHLC but 0.0 volume on every pre/post bar at 1m, 5m, 30m and 1h,
   live included - so it is pulled from Polygon instead
   (`premarket_volume.py`, free Stocks Basic plan: 5-minute aggregates,
   2 years of history, 5 requests/minute, one call per symbol covers the whole
   window; 63 sessions of per-symbol baseline behind each `pm_rvol`). Polygon
   aggregates exclude extended-hours prints carrying sale conditions, so their
   pre-market volume undercounts the consolidated tape.
   Pre-market *volume* was then tested on all 55 trades and there is nothing
   usable in it. Volume relative to the name's own pre-market norm does not
   separate winners from losers (rank corr +0.05, 90% CI [−0.24, +0.36]);
   cutting the busiest pre-market third gains +0.07%/trade, CI [−0.54, +0.59],
   and takes total P&L from +58.7% to +42.0% on 37 trades - it discards trades
   without improving the average. Pre-market volume as a share of the whole
   session is −0.15, CI [−0.37, +0.05]. The one cell that excludes zero is
   absolute pre-market *share count* (rank corr −0.21, CI [−0.38, −0.02]; drop
   the top third and the book gains +0.49%/trade, CI [+0.08, +0.84] - those 18
   names returned +0.05%/trade at 44% win against +1.56% at 76%). It does not
   survive a control: the dollar-volume version of the same measurement is
   −0.09, CI [−0.32, +0.16], and in `pnl ~ log(share volume) + log(price)`
   neither term clears |t| = 1.2 (R2 0.03). So it is a share-count artefact,
   not an edge - and one borderline cell out of ten is what 55 trades of noise
   looks like. The feed itself is sound: pre-market relative volume correlates
   +0.57 with the 09:30 `rvol` and +0.38 with the opening range (full output:
   `data/pm_volume_report.txt`, panel in `data/pm_volume_features.csv`).
   Pre-market *price* structure was tested (`premarket_check.py`,
   51 symbols, all 55 trades): where the open sits in the pre-market range
   (rank corr −0.01, 90% CI [−0.18, +0.12]), how far pre-market drifted
   (+0.12, [−0.17, +0.42]), pre-market range (−0.08), last-30-minute direction
   (+0.05) - none of it predicts the fade. A wide pre-market range (>5.6% of
   price) is the only suggestive cell (18 trades, −0.03%/trade, 50% win, vs
   +1.60% and 73% for the rest; delta −1.63, CI [−3.57, +0.52]) and it does not
   separate the losing sessions, so it is not a filter. 39 of the 55 gaps kept
   drifting in the gap's direction through the pre-market: those fades returned
   +0.96% vs +1.33% otherwise, delta −0.37, CI [−1.66, +0.62].

8. **The sample is now 104 sessions, and the edge is smaller than the 55-trade
   book said.** Yahoo's intraday limit, not the strategy, capped every earlier
   measurement at 18 sessions. `pm_history.py` pulls 5-minute bars with
   extended hours from Polygon (two years are available; 2026-05-04..2026-11-09
   is what is cached) and `fade_book_ext.py` replays the identical rule on it
   (panel in `data/fade_book_ext.csv`). The rebuild is faithful: restricted to
   2026-10-05..2026-11-02 it returns 55 trades over 18 sessions, 46 of them the
   same symbol/session pairs, P&L correlation 1.000 on the overlap and a mean
   difference of −0.3 bp; the other 9 are top-20 rvol boundary swaps caused by
   Polygon reporting 0.51-0.74x Yahoo's volume. Over the full window the fade
   is 300 trades in 104 sessions at **+0.512%/trade, 90% CI [+0.02, +1.01]**, 55%
   win, 2.88 trades/session - positive, but with an interval that stops just
   short of zero, and the top 10 trades carry 62% of the total.

   Split at the start of the old window (`fade_period_compare.py`): the months
   Polygon opened up (81 sessions, 222 trades) returned **+0.462% [−0.14, +1.06]**
   against **+0.652% [−0.12, +1.46]** for 2026-10-05 onwards (23 sessions, 78
   trades); the difference is −0.19, CI [−1.25, +0.85]. The October edge is not a
   different regime, it is the same trade measured on a lucky 18 sessions - the
   Yahoo book's +1.067% sits above the full-window mean and inside its upper
   half. The pre-market work in item 7 was re-run on all 300 trades and none of
   it survives: `pm_vol` moves from −0.21 [−0.38, −0.02] to +0.05 [−0.04, +0.14],
   `pm_rvol` +0.09 [−0.03, +0.20], `pm_share` +0.09 [−0.00, +0.18], `pm_dollar`
   +0.07, `pm_trades` +0.04 (full output: `data/pm_ext_report.txt`, panel in
   `data/pm_volume_features_ext.csv`). The one feature whose interval excludes
   zero, `pm_at_edge` (−0.15, [−0.27, −0.03]), is an artefact: it is 1.0 for
   every trade but one (99th percentile 1.2, max 3647). No pre-market filter.

9. **The mean is buy-hold-of-the-middle, not a lottery ticket - but it will not
   survive losing its top 19 trades.** `fade_stress.py` (output:
   `data/fade_stress.txt`) bootstraps whole sessions. Dropping the best trade
   takes the mean from +0.512% to +0.459%, the best 5 to +0.327%, the best 10 to
   +0.202% and the best 19 to zero; the best 10 trades are 62% of the +153.5%
   sum and the best 20 are 104% of it. Yet a symmetric 5% trim leaves
   **+0.487%, 95% CI [+0.10, +0.85], t = 2.53** - tighter than the untrimmed
   t = 1.99 - because the losses are as fat as the wins (profit factor 1.44,
   +498.8% gross wins against −345.3% gross losses, worst trade −10.25%). So the
   edge lives in the middle of the distribution (median +0.60%, 55% win, a
   positive mean in 5 of 7 months) and the tails are two-sided noise that the
   mean has to pay for. Size it off the trimmed expectation, not the headline:
   at +0.10%/trade of extra cost it is still +0.41%, but the interval spans zero.

   Month by month the mean is May −0.32%, Jun +0.53%, Jul +0.85%, Aug +0.49%,
   Sep +0.66%, Oct +1.52%, Nov −0.95%; leave-one-month-out spans +0.28% to
   +0.67% and stays positive, the first and second halves of the sample are
   +0.42% and +0.61% (no decay), but the across-month sd of the monthly mean is
   0.80% - monthly results are noise around a mid-single-digit-per-trade-per-year
   edge. By side the book is symmetric: LONG +0.49% [−0.16, +1.11] (144 trades),
   SHORT +0.53% [−0.19, +1.30] (156), difference +0.04, CI [−0.94, +1.01]. Both
   sides clear zero only weakly, neither carries the other, and in May the LONG
   side alone was −1.44% on 11 trades while SHORT was flat - consistent with
   item 6 (buying gap-downs into a rising tape is the failure mode), and too
   thin to act on. One name, MRVL, is 6 trades and 17% of the total P&L; without
   it the book is +0.433% [−0.07, +0.93].

10. **The momentum-burst scans do not filter this book, and the one place they
   seemed to help does not survive its own error bar.** The burst/EP system
   (TI65 = avgC7/avgC65 >= 1.05, 4% up day on higher volume, dollar breakout,
   9M-share day, range expansion) was mapped onto the 300 fades with every
   feature computed from bars closed before the 09:35 entry (`burst_panel.py`,
   panel in `data/burst_features_ext.csv`, report `data/burst_report.txt`).
   The book is not systematically shorting uptrends: only 35% of the shorted
   gap-ups had TI65 >= 1.05, and those shorts returned **+0.67% against +0.46%**
   for the rest (difference +0.21, CI [-1.24, +1.64]); shorts with a 4% day in
   the prior 10 sessions returned +0.63% against +0.34% (+0.30, [-1.13, +1.72]).
   "Do not short a burst" would therefore have removed the *better* half of the
   short book. No feature correlates with fade P&L beyond |rho| = 0.24, and the
   one coherent cell - LONG fades in an uptrend +0.83% vs +0.30% otherwise -
   has a difference of +0.34% with CI [-1.01, +1.64]. No filter is adopted.

   Run as a long signal instead (`burst_scan.py`, 231,720 S&P 500 symbol-days
   over 465 sessions, decided at the close, entered next open), the scans do
   select something, but only in the subset the source calls "young TI65":
   5-day excess return +0.85%, CI [+0.17, +1.51], 826 signals, 277 dates, and
   positive in both 2025 (+0.68) and 2026 (+0.30). The plain 4% breakout is
   worth -0.07% excess, adding TI65 +0.20 [-0.44, +0.84], the EP 9M-share version
   +0.13, the dollar breakout -0.01 on 67k events, close strength >= 0.70 -0.37,
   ANTS +0.02 on 120 events. The "3-5 days, +8-20%" claim is the upper tail, not
   the path: median 5-day return +0.57%, 27% touch +8%, 4% touch +20%, and 41%
   hit -5% first. The "up to 40% for lower-priced names" claim does not hold
   either: under $20 there are 19 signals at -0.06% excess, while $20-50 is the
   best bucket at +1.62%. That is one viable long-side hypothesis on a different
   strategy, not a fix for this one, and it still owes costs and a survivorship
   control before it means anything.

11. **The burst book, built properly, is a lottery ticket that ties up four times
   the capital for a tenth of the return.** `burst_book.py` turns the one cell
   from item 10 that cleared zero into a long book on the fade's own sessions
   (output `data/burst_book.txt`, trades `data/burst_book_trades.csv`): signal
   at the close, entry at the next open, $10k flat, 18 bps round trip (8 bps
   slip + 1 bp commission per side), 5-session hold, 5% stop. Over 2026-05-04..
   2026-11-09 it makes 373 trades at **+0.11%/trade net, CI [-1.13, +1.49],
   median -2.51%, win 38.9%**, PF 1.11, +$4,135 total on $108k of average
   capital (+3.8% over the window, max drawdown -$35.6k, daily risk-adjusted
   -1.32). The fade over the identical 104 sessions and the same 18 bps returns
   **+0.33%/trade net, PF 1.44, +$9,945 on $25k (+40%)**. Per-trade difference
   -0.22% [-1.48, +1.22]; on capital there is no contest.

   Every stop level makes it worse (no stop +0.39%, 3% +0.20%, 5% +0.11%, 8%
   +0.26%): 44-62% of trades are stopped before a burst resolves. At zero cost it
   is +0.29%/trade and it goes negative at roughly 30 bps round trip. The tail
   carries it: the 10 best trades are 680% of the total, dropping them leaves
   **-0.66%** over 363 trades, only 40% of sessions are positive, and the worst
   session is -71.6%. Dropping the young filter (plain 4% + TI65) gives -0.51%
   and PF 0.89, so the young filter is the whole effect - and inside this window
   it delivers about half the raw 5-day return the full-sample scan measured.
   Verdict: the scan's excess return does not survive the next open, costs and a
   stop. No allocation; the fade remains the only book with a positive,
   cost-surviving expectancy.

**Correction, 12 Nov: the 300-trade book was built on a partial universe.**
174 of the 503 names ended their 5-minute cache on 6 November, so the original
pull never saw their 9 November bars and the book's last two sessions were
selected from two-thirds of the universe. Pulling 6-10 November for all 507
names (`nov_pull.py`, which fetches into `data/pm_new/` and merges by timestamp
so a restarted pull cannot corrupt the six-month cache) fixed that and added
10 November. The book is now **312 trades in 106 sessions at +0.390%/trade,
95% CI [-0.13, +0.92]**, median +0.41%, win 53.8%, total +121.5%
(`data/fade_stress.txt`). The 11 November session added five more gap-up shorts
(AMD, COHR, LRCX, MRVL, MU) and every one of them lost, which is why November
now stands at -$6,219 over 37 trades. The 300 old rows reproduce exactly; the 7 new
ones are 3 extra candidates on 9 November that the partial pull could not see
(AMD and CEG shorts among them) plus 4 on 10 November. 9 November is therefore
**5 trades and -$2,311 net, not the 2 trades and -$389 reported earlier**, and
the interval that previously excluded zero no longer does. The single-session
numbers in items 9 and 11 shift for the same reason, and the same correction
changes the burst book's last days (VTRS 9 November went from +1.73% to +3.52%
once its holding path was complete). Everything qualitative - the tail
dependence, the dead pre-market filters, the failed burst book - is unchanged;
the headline expectation is weaker than item 8 states and should be quoted as
+0.39% with an interval that includes zero.

**Kill switch:** if the rolling 20-trade profit factor drops below 1.0, stop and
re-run `entry_cost.py` on the new sessions before trading it again. Do not
re-tune thresholds on 20 trades — that is how the 0.70 came to exist in the first
place.

**Revision, 21 Nov 2026 — the research programme is re-scoped in
[`REVISION.md`](REVISION.md).** Nothing above is retracted, re-numbered or re-derived:
those figures stand on the samples they were measured on, and no study script, log or
CSV was changed to write that file. What the revision does:

- **Keeps** the fade (326 trades / 110 sessions, +0.421%/trade at measured cost, break-even
  ≈45 bps), the gap screen as a *region* (≈6–15%, 6% being the only cell with
  multiplicity evidence), the close exit, and the stop as tail control only.
- **Withdraws** ≥10% as a rule, the 6–12% band, the ≥12% cut, adaptive cut selection,
  pre-market inputs, the burst overlay and the burst long book, and the 21-session
  discovery figures (retained solely as provenance).
- **Records what is still unknown**: the cost input is a tick-floor lower bound, not a
  measured spread — 18 bps was never evidence, and the paper's 56 bps sits *above* the
  book's ≈45 bps break-even. Executable entry, the stopped-and-capped policy, borrow and
  survivorship are likewise unmeasured.
- **Fixes the next four tests and their decision rules in advance:** NBBO cost (decides
  tradability), executable entry, the traded policy at measured cost, and the forward log
  from 2026-11-19. See `REVISION.md` §4; the rules are not to be edited after a result.

## 10. One-line summary for a trading journal

> Long the green 09:30 bar in a name that gapped down ≥3%, or short the red bar in
> one that gapped up ≥3%, from the top-20 opening-volume list, entered at the
> 09:35 close, stop at the bar's opposite extreme, flat at the close.

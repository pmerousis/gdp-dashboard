# Data manifest — everything collected

> **Status 2026-11-26 — this file is a 2026-11-15 snapshot, left as written.** It was
> generated when the fade book held 312 trades / 106 sessions; the book today is 344 trades
> / 114 sessions through 2026-11-24, and every count below is that older moment. Two
> sentences have since stopped being true and are corrected here rather than in the body:
> the raw caches **are** in the current archive (they are no longer machine-local only), and
> `DATA_BUNDLE.zip` was deleted on 2026-11-26 as fully superseded — every one of its 130
> entries existed on disk at deletion time. `data/gdp_data.csv` (the unrelated macro pull at
> §"derived") was removed with the leftover template app. Current layout and state: root
> `README.md`.

Generated 2026-11-15. Total on disk: **1.2G** across 4410 files.

The raw price caches are large and machine-local; they are **not** in the bundled archive. Everything derived — the book, every per-trade study file, every report — is in `DATA_BUNDLE.zip` alongside this file.

## 1. Raw caches (re-fetchable, not bundled)

| directory | size | files | what it holds | schema |
|---|---|---|---|---|
| `data/backups/` | 344K | 12 | Pre-refactor copies of the four study reports, used to prove the refactor changed nothing. | text |
| `data/cache/` | 100M | 1012 | Older combined cache (5m/1d) from the first study generation. | 5m columnar |
| `data/cache_ext/` | 314M | 1009 | 5-minute RTH bars 09:35-16:00 and daily bars, per symbol. Starts 2026-05-04. | 5m: {t,o,h,l,c,v} columnar, epoch seconds; 1d: same, ~507 sessions back to 2024-11-04 |
| `data/panel/` | 48K | 1 | November daily panels. | CSV/JSON |
| `data/pm_1m/` | 130M | 190 | 1-minute RTH bars for 190 symbols, 390 bars/day. | rows: {t,o,h,l,c,v}, tagged resolution 1m |
| `data/pm_5m/` | 468M | 504 | 5-minute RTH bars **including the 09:30 bar** — the only cache with the opening bar. | rows: t,o,h,l,c,v,vw,n |
| `data/pm_hist/` | 95M | 504 | Pre-market 5-minute bars 04:00-09:25, used for pre-market volume features. | rows: t,o,h,l,c,v,vw,n |
| `data/pm_new/` | 6.3M | 1006 |  |  |
| `data/pm_volume/` | 44M | 51 | Pre-market volume extracts. | JSON |

## 2. The book and every derived dataset

| file | size | rows | columns / first line | what it is |
|---|---|---|---|---|
| `burst_book_trades.csv` | 28 KB | 382 | symbol, signal_date, entry_date, exit_date, entry_px, pnl, why, hold … |  |
| `burst_features_ext.csv` | 119 KB | 300 | symbol, session, side, ti65, ti65_25, ret1, ret5, ret20 … |  |
| `entry_cost_trades.csv` | 133 KB | 320 | symbol, session, side, rvol, gap_pct, bar_pct, adx14, adr14_pct … | Per-trade entry-cost decomposition. |
| `entry_study_trades.csv` | 109 KB | 312 | symbol, session, side, sign, price, prior_close, close_px, book_pnl … |  |
| `extreme_close_study_trades.csv` | 56 KB | 312 | symbol, session, side, sign, entry, ob_h, ob_l, e … |  |
| `fade_book_21.csv` | 6 KB | 55 | symbol, session, side, pnl, why, bar, gap_pct, rvol … | Earlier 21-session version of the book (Oct 2026) used by the filter/subsets studies. |
| `fade_book_check.csv` | 8 KB | 55 | symbol, session, side, pnl, why, bar, gap_pct, rvol … | Reconciliation copy of the book. |
| `fade_book_ext.csv` | 45 KB | 312 | symbol, session, side, pnl, why, bar, gap_pct, rvol … | THE BOOK. 312 gap-fade trades, 106 sessions, 190 S&P 500 symbols, 2026-05-04..2026-11-11. Columns: symbol, session, side, pnl (gross %), why, bar, gap_pct, rvol, open_range_pct, bar_pct, price (the 09:30-09:35 bar's closing print), dollar_vol. Everything downstream is built on this. |
| `fade_book_ext_new.csv` | 45 KB | 312 | symbol, session, side, pnl, why, bar, gap_pct, rvol … | Regenerated variant of the book used to check reproducibility. |
| `fade_book_smoke.csv` | 10 KB | 71 | symbol, session, side, pnl, why, bar, gap_pct, rvol … | Small smoke-test book. |
| `filter_nov2_detail.csv` | 0 KB | 20 | symbol, side, move_pct, rvol, bar_pct, gap_pct, ema20_dist_pct, adr14_pct … |  |
| `filter_nov2_verdicts.csv` | 1 KB | 20 | symbol, side, move_pct, ADX14 < 20 (range), ADX14 >= 25, ADR14 >= 3%, EMA20 aligned, breadth 55% aligned … |  |
| `filter_rules_summary.csv` | 2 KB | 26 | rule, trades, sessions, win_pct, avg_pct, median_pct, total_10k | 24 general filters scored on the 419-trade opening-range sample (Oct 2026). |
| `gapfill_study_trades.csv` | 128 KB | 312 | symbol, session, side, entry, prior_close, gap_pct, bar_from_gap, bar_pct_book … |  |
| `gdp_data.csv` | 263 KB | 267 | Country Name, Country Code, Indicator Name, Indicator Code, 1960, 1961, 1962, 1963 … | Unrelated macro pull; not used by the fade engine. |
| `nov_top20_candidates.csv` | 49 KB | 126 | symbol, session, side, rvol, gap_pct, bar_pct, adx14, adr14_pct … |  |
| `november_panels.csv` | 11 KB | 82 | book, entry_date, exit_date, symbol, side, entry_px, exit_px, entry_time … |  |
| `orb_bias_2026-11-02.csv` | 1 KB | 15 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_bias_2026-11-03.csv` | 1 KB | 12 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, minutes_after_open … |  |
| `orb_bias_2026-11-04.csv` | 1 KB | 11 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, minutes_after_open … |  |
| `orb_bias_2026-11-05.csv` | 1 KB | 13 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, minutes_after_open … |  |
| `orb_bias_2026-11-06.csv` | 1 KB | 9 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, minutes_after_open … |  |
| `orb_bias_nodoji_2026-11-05.csv` | 1 KB | 16 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, minutes_after_open … |  |
| `orb_entry_study.csv` | 57 KB | 419 | symbol, session, rvol, bar_pct, exit, close_side, close_pnl, oco_side … |  |
| `orb_entry_study_by_session.csv` | 0 KB | 21 | session, close_pnl, oco_pnl, bias_pnl, sessions_better |  |
| `orb_pnl.csv` | 1 KB | 20 | symbol, session, side, entry_0935, exit_close, move_pct, dollars_per_share, pnl_on_notional … |  |
| `orb_pnl_2026-11-03.csv` | 1 KB | 20 | symbol, session, side, entry_0935, exit_close, move_pct, dollars_per_share, pnl_on_notional … |  |
| `orb_pnl_2026-11-04.csv` | 1 KB | 20 | symbol, session, side, entry_0935, exit_close, move_pct, dollars_per_share, pnl_on_notional … |  |
| `orb_pnl_2026-11-05.csv` | 1 KB | 20 | symbol, session, side, entry_0935, exit_close, move_pct, dollars_per_share, pnl_on_notional … |  |
| `orb_pnl_2026-11-06.csv` | 1 KB | 20 | symbol, session, side, entry_0935, exit_close, move_pct, dollars_per_share, pnl_on_notional … |  |
| `orb_sl_2026-11-02.csv` | 2 KB | 15 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_sl_2026-11-03.csv` | 1 KB | 12 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_sl_2026-11-04.csv` | 1 KB | 11 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_sl_2026-11-05.csv` | 1 KB | 13 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_sl_2026-11-06.csv` | 1 KB | 9 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_stop_2026-11-02.csv` | 2 KB | 20 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, minutes_after_open … |  |
| `orb_stop_2026-11-03.csv` | 2 KB | 20 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, minutes_after_open … |  |
| `orb_stop_2026-11-04.csv` | 2 KB | 16 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_stop_2026-11-05.csv` | 2 KB | 16 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_stop_2026-11-06.csv` | 1 KB | 13 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_stop_bias_2026-11-02.csv` | 2 KB | 18 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, minutes_after_open … |  |
| `orb_stop_bias_2026-11-03.csv` | 1 KB | 12 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, minutes_after_open … |  |
| `orb_vwap2_2026-11-02.csv` | 2 KB | 15 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwap2_2026-11-03.csv` | 1 KB | 12 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwap2_2026-11-04.csv` | 1 KB | 11 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwap2_2026-11-05.csv` | 1 KB | 13 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwap2_2026-11-06.csv` | 1 KB | 9 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwap3_2026-11-02.csv` | 2 KB | 15 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwap3_2026-11-03.csv` | 1 KB | 12 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwap3_2026-11-04.csv` | 1 KB | 11 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwap3_2026-11-05.csv` | 1 KB | 13 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwap3_2026-11-06.csv` | 1 KB | 9 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwap_2026-11-02.csv` | 2 KB | 15 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwap_2026-11-03.csv` | 1 KB | 12 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwap_2026-11-04.csv` | 1 KB | 11 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwap_2026-11-05.csv` | 1 KB | 13 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwap_2026-11-06.csv` | 1 KB | 9 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwapf05_2026-11-02.csv` | 2 KB | 15 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwapf05_2026-11-03.csv` | 1 KB | 12 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwapf05_2026-11-04.csv` | 1 KB | 11 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwapf05_2026-11-05.csv` | 1 KB | 13 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwapf05_2026-11-06.csv` | 1 KB | 9 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwapf10_2026-11-02.csv` | 2 KB | 15 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwapf10_2026-11-03.csv` | 1 KB | 12 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwapf10_2026-11-04.csv` | 1 KB | 11 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwapf10_2026-11-05.csv` | 1 KB | 13 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwapf10_2026-11-06.csv` | 1 KB | 9 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwaptrail_2026-11-02.csv` | 2 KB | 15 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwaptrail_2026-11-03.csv` | 1 KB | 12 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwaptrail_2026-11-04.csv` | 1 KB | 11 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwaptrail_2026-11-05.csv` | 1 KB | 13 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orb_vwaptrail_2026-11-06.csv` | 1 KB | 9 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `orders_2026-10-13.csv` | 0 KB | 3 | session, symbol, side, tier, gap_pct, entry, stop, risk_pct … |  |
| `orders_2026-10-23.csv` | 0 KB | 3 | session, symbol, side, tier, gap_pct, entry, stop, risk_pct … |  |
| `orders_2026-11-09.csv` | 0 KB | 4 | session, symbol, side, tier, gap_pct, entry, stop, risk_pct … |  |
| `pm_volume_features.csv` | 10 KB | 55 | symbol, session, side, pm_vol, pm_dollar, pm_trades, pm_bars, pm_first_t … |  |
| `pm_volume_features_ext.csv` | 58 KB | 300 | symbol, session, side, pm_vol, pm_dollar, pm_trades, pm_bars, pm_first_t … |  |
| `premarket_features.csv` | 7 KB | 55 | symbol, session, side, pm_bars, pm_first_t, pm_move, pm_range, pm_pos … |  |
| `relative_volume_2026-11-03.csv` | 2 KB | 20 | symbol, name, session, first_bar_volume, avg_14d_daily_volume, rvol, pct_above_avg, opening_share_pct … |  |
| `relative_volume_today.csv` | 2 KB | 20 | symbol, name, session, first_bar_volume, avg_14d_daily_volume, rvol, pct_above_avg, opening_share_pct … |  |
| `rvol_opening_bar_2026-11-03.csv` | 2 KB | 20 | symbol, name, session, first_bar_volume, avg_14d_daily_volume, rvol, pct_above_avg, opening_share_pct … |  |
| `rvol_opening_bar_2026-11-04.csv` | 2 KB | 20 | symbol, name, session, first_bar_volume, avg_14d_daily_volume, rvol, pct_above_avg, opening_share_pct … |  |
| `rvol_opening_bar_2026-11-05.csv` | 2 KB | 20 | symbol, name, session, first_bar_volume, avg_14d_daily_volume, rvol, pct_above_avg, opening_share_pct … |  |
| `rvol_opening_bar_2026-11-06.csv` | 2 KB | 20 | symbol, name, session, first_bar_volume, avg_14d_daily_volume, rvol, pct_above_avg, opening_share_pct … |  |
| `rvol_opening_bar_vs_daily.csv` | 2 KB | 20 | symbol, name, session, first_bar_volume, avg_14d_daily_volume, rvol, pct_above_avg, opening_share_pct … |  |
| `sp500_sectors.csv` | 9 KB | 503 | , sector |  |
| `sp500_symbols.csv` | 9 KB | 503 | symbol, name |  |
| `stop_adr_study_trades.csv` | 154 KB | 312 | symbol, session, side, entry, adr14, range_pct, ratio, book_pnl … |  |
| `subset_study_buckets.csv` | 3 KB | 40 | feature, range, n, sessions, win%, avg%, median%, avg_win … |  |
| `subset_study_combos.csv` | 16 KB | 345 | subset, n, win%, avg%, close_avg%, P&L$ |  |
| `subset_study_trades.csv` | 96 KB | 258 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `top20_candidates_full.csv` | 805 KB | 2067 | symbol, session, side, rvol, gap_pct, bar_pct, adx14, adr14_pct … | Full candidate list behind the top-20 rvol selection. |
| `top_volume_last_week.csv` | 1 KB | 20 | rank, symbol, name, total_volume, avg_daily_volume, sessions, last_close, dollar_volume … |  |
| `variant_comparison.csv` | 58 KB | 485 | symbol, session, side, entry_0935, exit_close, move_pct, dollars_per_share, pnl_on_notional … |  |
| `variant_comparison_summary.csv` | 0 KB | 7 | variant, trades, win%, avg%, median%, avg_win%, avg_loss%, profit_factor … |  |
| `vwap_stop_study.csv` | 296 KB | 1806 | symbol, session, side, opening_high, opening_low, trigger_level, trigger_time, stop_level … |  |
| `vwap_stop_study_by_session.csv` | 1 KB | 21 | session, C  no stop, C0 no doji filter, D  bar-extreme stop, H  VWAP profit exit, I  VWAP 1s, floor 0.5x, J  VWAP 1s, floor 1.0x, J0 floor 1.0x, no doji |  |
| `vwap_stop_study_summary.csv` | 0 KB | 7 | variant, trades, win%, avg%, median%, avg_win, avg_loss, PF … |  |
| `burst_book.txt` | 3 KB | 49 lines | window 2026-05-04..2026-11-11 (signal session and entry must both fall |  |
| `burst_report.txt` | 7 KB | 102 lines | panel: 300 of 300 fades carry burst features (104 sessions) |  |
| `burst_scan.txt` | 3 KB | 45 lines | daily panel: 231,720 symbol-days, 502 symbols, 2025-01-02..2026-11-09, |  |
| `entry_cost_report.txt` | 8 KB | 133 lines | Universe: 503 S&P 500 constituents (Wikipedia) |  |
| `entry_study.txt` | 3 KB | 60 lines | book: 312 trades, 106 sessions, 2026-05-04..2026-11-11 | Audit of the `price` column, then 09:40-close and opening-range-stop entries. |
| `extreme_close_study.txt` | 3 KB | 60 lines | book: 312 trades, 106 sessions (0 dropped) | Opening-bar extreme-closure filters, both directions, plus proxies and the path-condition proof. |
| `fade_1min_study.txt` | 1 KB | 30 lines | 1-minute sequencing on 312 of 312 trades (0 without 1-minute bars) | The same sequencing and ladder on 1-minute bars (resolution check). |
| `fade_exit_study.txt` | 1 KB | 40 lines |  | Exit-ladder report: 10:00/11:00/12:00/14:00/close, MFE/MAE, peak timing, by side. |
| `fade_stop_study.txt` | 1 KB | 32 lines | trades sequenced: 312 | Sequencing report (MAE vs MFE order) and the opening-range stop ladder. |
| `fade_stress.txt` | 4 KB | 74 lines | book: data/fade_book_ext.csv  312 trades  106 sessions  190 symbols  2 | Tail dependence (drop-best-N), cost sensitivity, session-level splits. |
| `fade_target_study.txt` | 2 KB | 39 lines | trades: 312 | Fixed profit-target and trailing-stop ladder vs holding. |
| `gap_floor_holdout.txt` | 1 KB | 20 lines | 802 gap-opposed picks over 134 sessions (2026-05-04..2026-11-11), net  |  |
| `gap_floor_scan.txt` | 2 KB | 43 lines | gap-opposed picks in the pool: 802 over 134 sessions (2026-05-04..2026 |  |
| `gapfill_study.txt` | 4 KB | 64 lines | book: 312 trades, 190 symbols, 2026-05-04..2026-11-11, 106 sessions | Prior-close (full gap fill) and 50%-gap targets vs holding, plus the gap-fill distribution. |
| `nov_top20.txt` | 1 KB | 19 lines | November picks after the doji rule: 126 over 8 sessions |  |
| `november_panels.txt` | 9 KB | 119 lines | November 2026 - fade vs burst, per session |  |
| `nvda_play_2026-11-12.txt` | 0 KB | 18 lines | NVDA  2026-11-12   prev close 173.85 (2026-11-11)  open 151.00  close  |  |
| `pm_ext_report.txt` | 6 KB | 135 lines | matched 300/300 trades (104 sessions, 190 symbols) |  |
| `pm_volume_report.txt` | 3 KB | 96 lines | panel: 55 rows from pm_volume_features.csv |  |
| `stop_adr_study.txt` | 3 KB | 67 lines | book: 312 trades, 190 symbols, 2026-05-04..2026-11-11 | Stop ladder normalised by daily ADR14 at 0.5/0.75/1.0/1.5x, plus units diagnostics. |
| `subset_study_report.txt` | 10 KB | 140 lines | Universe: 503 S&P 500 constituents (Wikipedia) | Single-feature quartiles, discrete cuts and an exhaustive two-condition search with a permutation null. |
| `top20_vs_fade.txt` | 2 KB | 42 lines | pool: 2067 picks, 134 sessions, 2026-05-04..2026-11-11 |  |
| `november_panels.html` | 42 KB | - | - |  |

## 3. Regenerating the raw caches

All price data comes from Polygon aggregates and is cached as JSON per symbol.

```bash
# 5-minute and daily bars for the S&P 500 universe (the fade engine's input)
python3 fade_book_ext.py          # rebuilds data/fade_book_ext.csv from cached bars

# 1-minute bars for the sequencing study
python3 fade_1min_study.py        # pulls into data/pm_1m/ on first run

# pre-market volume / history
python3 premarket_volume.py
python3 pm_history.py
```

The API key is read from the environment (`POLYGON_API_KEY`) and is never written to
disk or into any file in this bundle. Rate limit is ~5 requests/minute, so a full cache
rebuild is a multi-hour background job.

## 4. Provenance notes

* `data/fade_book_ext.csv` is the population for every study in `STRATEGIES_AND_CODE.md`
  group C. 312 fills, 106 sessions, 2026-05-04..2026-11-11.
* `data/fade_book_21.csv` is the earlier 21-session population used by the filter and
  subset studies (group D). Different entry rule — do not mix the two samples.
* Every study writes a `*_trades.csv` next to its report; those per-trade files are the
  audit trail for the report's numbers.

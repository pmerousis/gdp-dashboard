# Gap-fade research book

One question, measured: **does fading the overnight gap — enter at the 09:35 close of the
opening 5-minute bar, exit at the close — survive a measured spread and an 18 bps stress
cost?** Every number here is per trade on **$10,000 notional**, net of the stated cost.

This repository is the whole desk: the scanners, the book builders, every study that was
run, the documents that register what was and was not established, and the raw Polygon
caches the numbers were built from.

## State at the last complete session (2026-11-24)

| book | trades | sessions | net @ 18 bps | total on $10k/trade |
|---|---|---|---|---|
| **fade** — gap-opposed 09:35 entry, close exit | 344 | 114 | **+0.236%** | **+$8,114** |
| ORB — opening-range breakout record | 2,075 | 143 | −0.061% | −$12,631 |
| top-20 doji — 17 late-October/November sessions | 200 | 17 | −0.065% | −$1,305 |
| burst — volume/range burst book | 390 | — | +0.015% | +$588 |

The fade book is **+0.416% gross** and **+0.387% at the 2.86 bps measured floor**. November
is the losing month for every book: fade −0.673% (−$4,643), ORB −0.131%, burst −3.011%.

Read `PAPERS.md` first for what is actually established. Two numbers govern the rest:

- **2.86 bps is a floor, not a spread.** Real NBBO spreads are not measurable in this
  account (no quotes entitlement), so T1 of `REVISION.md` §4 is **not runnable** and no
  proxy for it may be read as a measured spread. 18 bps is the stress case used throughout.
- **T2 is CONDITIONAL.** The measured 09:35 entry drag is +10.65 bps signed
  ([−1.82, +23.27]); the 09:40 market fill fails as an entry.

## The book

`data/fade_book_ext.csv` — 344 trades, 114 sessions, 2026-05-04 .. 2026-11-24,
md5 `2a78c24339dcf52e3653b13451e69a7e`. Everything downstream is built on it.

**Never edit it by hand.** Rebuild it with `fade_book_ext.py` and install only through the
`nov_after*.sh` contract: rebuild every shared session, refuse to install unless every old
trade reproduces to the last digit. The current runbook is `nov_after25.sh`.

## Layout

| path | what |
|---|---|
| `*.py` | The pipeline, studies, audits and checks. `fade_common.py` = shared data access; `fade_book_ext.py` = the book builder; `daily_panel.py` / `november_panels.py` = the panels; `streamlit_app.py` = the dashboard. |
| `*.sh` | The harvest-then-verify-then-rebuild runbooks (`nov_after.sh` … `nov_after25.sh`). |
| `docs/` | The design, study, pre-registration and check documents: `PAPERS.md`, `STRATEGY.md`, `REVISION.md`, `FOLLOWUPS.md`, `PAPER_ENGINE.md`, `PREREG_GE6.md`, `LOGIC_AND_FINDINGS.md`, `STRATEGIES_AND_CODE.md`, `DATA_MANIFEST.md`, `PANEL_REVIEW_QULLAMAGGIE.md`, `GATE_DAY_RUNBOOK.md`, `SECOND_ERA_PLAN.md`, `PREREG_LONG_FORWARD.md`, `OWNER_DECISIONS.md`. |
| `data/` | The book, the other three books, every study output and report, the panels, `data/backups/` (timestamped pre-change copies) and the raw Polygon caches (`cache_ext/`, `pm_5m/`, `pm_hist/`, `pm_1m/`, …). |
| `logs/` | Run logs for every harvest, rebuild and panel. |

## Running it

```bash
pip install -r requirements.txt            # streamlit, pandas, numpy
streamlit run streamlit_app.py              # the dashboard over data/daily_panel.csv
export POLYGON_API_KEY=...                  # only needed to re-harvest
python fade_book_ext.py --window 2026-05-03:2026-11-24 --out /tmp/fade_check.csv
diff <(cut -d, -f1- /tmp/fade_check.csv) <(cut -d, -f1- data/fade_book_ext.csv)
```

The rebuild check must reproduce all 344 trades column for column (max abs difference
~9e-16 — floating-point summation order, not a logic difference). `nov_after25.sh` ran it
before this snapshot and passed.

**Rebuild check:** `python3 repro_check.py` rebuilds the book from the working tree
(pinned to the bundled `data/sp500_symbols.csv`, no network, ~8 min) and compares it
with the committed file byte for byte. It reproduces: 344 trades, md5
`2a78c24339dcf52e3653b13451e69a7e`, exit 0.

**Pin the universe.** `entry_cost.build_candidates` calls `load_universe(None)`, which
fetches the S&P 500 list live from Wikipedia when no path is given. That list changes:
on 2026-12-13 it held OKTA, RKT and SN where the snapshot has AES, KVUE and TECH, which
moved one 2026-11-23 pick and added a 345th trade (GS). TECH, rank 5 with rvol 0.1748
that day, is gone from the live list, so GS (rvol 0.0927) moves from rank 21 to rank 20
and enters the pick. Any rebuild compared against the committed book must use the
snapshot. See `docs/FOLLOWUPS.md` §7.6.

**Progress page.** `python3 progress_page.py` writes `reports/progress.html`: the
record in three samples (book, era, forward record to 2026-12-31), the gap cells, the
forward gates, an honest review and the walkthrough ahead. The forward book is
pulled with `forward_pull.py --fetch` (window 2026-11-25 .. 2026-12-31) and built
with `forward_cache.py --build/--run`, which takes the daily volume baseline from
the book's own feed so RVOL matches the book. See `reports/README.md`.

**G2 gate and kill-switch runner.** `g2_gate.py` executes `docs/PREREG_GE6.md`
§3 and §5 on `data/ge6_forward_log.csv`: rolling 20-trade kill switch (PF < 0.8
or mean < −1.0% net at the floor), then the 40-trade / 20-session gate with a
session-clustered 95% interval (10,000 draws, seed 20261222, fixed before the
floor). On 2026-12-22: 13 trades over 9 sessions, kill switch not evaluable,
gate COLLECTING (exit 3). The first PASS, FAIL or WITHDRAWN is locked to
`data/g2_gate.txt`; `--selfcheck` passes. The day-by-day procedure, exit codes,
lock files, early-close guard and data-stall rules are in
[docs/GATE_DAY_RUNBOOK.md](docs/GATE_DAY_RUNBOOK.md). A separate LONG-only
forward ≥6% diagnostic is pre-registered in
[docs/PREREG_LONG_FORWARD.md](docs/PREREG_LONG_FORWARD.md): ≥ 40 LONG trades /
≥ 20 sessions, floor cost, clustered 95% interval (10,000 draws, seed
20261222) above zero PASS, below zero FAIL, else COLLECTING; rolling 20 LONG
trades with PF < 0.8 or mean < −1.0% net WITHDRAWN. `long_gate.py` executes
that rule on `data/ge6_forward_log.csv`: on 2026-12-28 it holds 5 LONG trades /
5 sessions (+0.642% net), kill switch not evaluable, COLLECTING (exit 3, 5/40
trades, 5/20 sessions); the first PASS, FAIL or WITHDRAWN locks
`data/long_gate.txt`; `--selfcheck` passes. It changes neither G2 nor F3 and
adds no ledger row.

**Frozen-record manifest and owner decisions.** `frozen_manifest.py` checks
the md5 of the frozen books (`fade_book_ext.csv`, `fade_book_oos.csv`,
`fade_book_oos_clean.csv`), the pinned universe and the trial ledger against
`data/frozen_manifest.csv` (MATCH, exit 0). Open owner calls and their
deadlines are collected in
[docs/OWNER_DECISIONS.md](docs/OWNER_DECISIONS.md).

**Daily panel is the in-sample snapshot.** `data/daily_panel.csv` (and its
HTML/TXT) ends 2026-11-24 because `daily_panel.py` reads the in-sample books
only (fade, ORB, doji, burst); there is no forward ORB, doji or burst book to
mix in. Forward data to 2026-12-31 lives in the forward record (the forward
book's last trade is 2026-12-28; no fade trade qualified on 2026-12-29 .. 2026-12-31),
the ≥6% log and `reports/progress.html`; the
freshness guard `forward_freshness.py` is FRESH (exit 0). `panel_date_check.py` guards the split (SNAPSHOT,
exit 0) and is a `refresh_forward.py` step.

**Second era (both older blocks done, 2026-12-26/27).** `docs/SECOND_ERA_PLAN.md`
fixes the older 5-minute blocks before 2026-01-20 (Block A 2025-07-01..2026-01-16,
139 sessions; Block B 2025-03-03..2025-06-30, 83 sessions; the served history
starts 2025-03-03, 2024-12-16 returns HTTP 403), the new caches and scripts, the
audits before any book is read, and the pre-registered evaluation (same rule;
primary label from the block's clean eligible sample; declared early closes
excluded). `era2_pull.py`, `era2_cache_audit.py`, `era2_boundary_pool.py`,
`era2_clean_rebuild.py`, `era2_repro_check.py` and `era2_report.py` are the new
scripts; each `--selfcheck` reproduces the first-era state. Block A: 250 clean
eligible trades / 109 sessions, +0.489% [+0.132, +0.845], verdict REPLICATES.
Block B: 180 clean eligible trades / 59 sessions, +0.589% [−0.028, +1.190],
verdict NO REPLICATION, NO REFUTATION. Pooled A+B (information only): 430 trades
/ 168 sessions, +0.531% [+0.199, +0.862], REPLICATES. The BNY vendor ticker
fault and the audit rule corrections are labelled in the files; see
`docs/SECOND_ERA_PLAN.md` §7 and `docs/FOLLOWUPS.md` §8.12. No rule, book or
ledger changes.

**Longer daily history (blocked).** `docs/LONGER_HISTORY_PLAN.md` records what
the paper H1/H2 rerun needs (≥ 120 monthly periods, ~2,580 sessions, in a new
split-adjusted cache) and the pre-registered rerun rule. `paper_long_history_check.py`
reports NOT RUNNABLE (exit 3) while the clean panel holds 533 sessions / 22
periods; it needs a paid daily feed and a bare key.

**Trial accounting proposal.** `docs/TRIAL_ACCOUNTING_PROPOSAL.md` lists the
studies run after the 433-row ledger closed (the paper-engine H1–H4, the SPY-gap
split, P3) and proposes a count for the owner; it also names P5
(`momentum_universe.py`) as the open decision. It changes no ledger row.

**Checks on the record.** `python3 progress_check.py` compares the figures on
`reports/progress.html` with the stored CSVs and exits 1 if any figure is stale.
`python3 ledger_check.py` checks the trial ledger against the prose that quotes its
total (P4 of `docs/TRIAL_LEDGER_POLICY.md`) and traces each ledger row's source file.
`python3 run_checks.py` runs the fast check suite (18 checks: data guards,
cache faults, era audit, forward rebuild, early-close and forward-freshness
checks, frozen-record manifest, P3 monitor, page, ledger, doc-claim check and
the runners' selfchecks) and prints one PASS/FAIL line each; `--heavy` adds
`repro_check.py`, `era_repro_check.py` and `gap_inputs_probe_selfcheck.py`.
`refresh_forward.py` runs 11 of those 18 checks at the end (all except
`paper_5m_check.py`, `doc_check.py`, `frozen_manifest.py`, `paper_engine.py`,
`f3_isotonic.py`, `g2_gate.py` and `long_gate.py`). `python3 run_checks.py
--list` prints all 21 checks, and
`--only NAME` (a script name or check label) runs only the named checks, so
the slow checks can run inside the command time limit. `doc_check.py`
verifies these counts and lists against the code, and the README numeric claims
(including the forward record date, LONG diagnostic count and forward rebuild
line) against the stored files.
`python3 f3_isotonic.py` runs the one-shot F3 test of `docs/PREREG_GE6.md` §4 once
the forward ≥6% log (`data/ge6_forward_log.csv`, the sample §4/§6 name) reaches the
G2 sample floor (40 trades over 20 sessions); before that it prints NOT RUNNABLE and
exits 3. It writes `data/f3_isotonic.txt` once and locks
that file against a second look. None of the three changes a rule, book or ledger.

**Forward rebuild check and one-command refresh.** `python3 forward_repro_check.py`
rebuilds `data/fade_book_fwd.csv` from `data/cache_fwd` with the pinned universe
(~20 s) and checks that `data/ge6_forward_log.csv` holds exactly the ≥6% rows of
the forward book. It reproduces: 43 trades, md5 `0e3fb9be3f80b8593bfdde4edd96e810`,
13 log rows, exit 0. `python3 refresh_forward.py` runs the daily refresh in one
command — fetch (unless `--no-fetch`), cache build, book, follow-ups, progress
page, then 11 checks: `corporate_action_audit.py --guard`, `paper_data_check.py`,
`fwd_log_check.py`, `early_close_check.py`, `panel_date_check.py`,
`era_cache_audit.py`, `forward_repro_check.py`, `gap_breadth_monitor.py`,
`progress_check.py`, `ledger_check.py` and `forward_freshness.py`. On 2026-12-19
the `--no-fetch` run passed every step and changed no data file. On 2026-12-22
it passed every step and all 10 checks in 141 s, rewriting only the
`reports/progress.html` timestamp. `desk_followups.py`
now caches each symbol's 5-minute bars per process: all its outputs are
byte-identical (md5 checked) and the run took 62 s against 101 s on 2026-12-22.
If a fetch is
requested, a preflight checks the key's shape before any request and exits 3
with nothing fetched when the key is missing or link-shaped (it never prints the
key). On 2026-12-23 the saved secret is a bare 32-character key and
`gap_inputs_probe.py` serves 5-minute bars (HTTP 200) while quotes return HTTP
403 `NOT_AUTHORIZED` (no quotes entitlement). `early_close_check.py`
applies the declared early-close rule to the forward data: the 2026-11-27 rows
are disclosed and not edited, and any row on a declared early close from
2026-12-24 onward returns exit 1 (FLAGGED). Owner decision 1 (2026-12-26): no
trades after 1 pm on declared early closes, so `forward_cache.py --run` drops
such rows from 2026-12-24 onward. It is part of `refresh_forward.py`.

**Paper backtest engine.** `paper_engine.py` (library + `--selfcheck`) and
`paper_backtests.py` (pre-registered tests) apply four mean-reversion papers
to the local daily panel and cross-check them with the fade book; full
analysis in [docs/PAPER_ENGINE.md](docs/PAPER_ENGINE.md). The run is a study
only: no rule, book, forward log or ledger row changes. `python3
paper_data_check.py` guards the daily-cache fault below (exit 0 on the
documented nine-name state or a clean cache; exit 1 on a new or changed fault),
and `paper_5m_check.py` audits the 5-minute feed and fade-book rows against the
same fault (PASS). `paper_robustness.py` runs the pre-registered lookback/factor
robustness check (H2 risk PASS in both; H1 robustness label CHANGED: 120-session
lookback paired CI > 0 but residual net still negative; equal-weight CI includes
zero). `paper_h3_robustness.py` checks the H3 screen verdict under floor cost,
120-session lookback and equal-weight factor: NOT ROBUST (only the floor-cost
run keeps the gain; the screened book loses net in all three alternatives).
Two desk checks added 2026-12-21: `fade_spy_gap_split.py` tests whether the
short side fails on SPY gap-up sessions (direction holds in book and era, pooled
SHORT CI includes zero: NOT SUPPORTED), and `g2_power.py` simulates gate G2 at
40 trades / 20 sessions (3.8% false promotion, 15.3% power at the pooled ≥6%
effect, MDE +1.934%/trade; kill switch fires in 79.8% of null logs).
`g2_power_clauses.py` splits that kill-switch rate by clause: the profit-factor
clause (< 0.8) alone equals the combined rate in every scenario, and the mean
clause (< −1.0%) alone fires in 0.0% of logs. `g2_kill_options.py` gives the
owner threshold options on the same simulation (null trigger 79.8% at PF < 0.8,
63.0% at PF < 0.6, 55.6% at PF < 0.5, 52.8% at PF < 0.4; no threshold selected).
`g2_conditional.py` (pre-registered 2026-12-22) simulates the existing G2 gate
and kill switch from the stored forward log to the 40/20 floor by resampling
the log's own sessions (2,000 paths, gate bootstrap 10,000 draws, seed
20261222): primary on the full 13/9 log P(PASS) 0.1%, P(FAIL) 0.0%,
P(COLLECTING) 13.4%, P(WITHDRAWN) 86.5%; secondary without the disclosed
2026-11-27 rows (11/8) P(PASS) 11.6%, P(FAIL) 0.0%, P(COLLECTING) 51.4%,
P(WITHDRAWN) 37.0%. It is an operating characteristic, not a trial, and changes
no rule, book, log, lock or ledger; see `data/g2_conditional.txt`.
`gap_breadth_p3.py` executes the
P3 sizing test from `docs/PAPERS.md` §2.4: NO SIZING RULE (book top-breadth
tercile +0.451% vs rest +0.313%, Spearman rho +0.058). `gap_breadth_monitor.py`
stores P3's 60-session decay monitor as a per-session series
(`data/gap_breadth_monitor.csv`): trailing values reproduce the published ones
(book 0.682, era 0.764, forward 0.773 over 15 sessions, top-20 0.550 / 6.52pp);
no threshold and no trigger. It is a step in `refresh_forward.py` and
`run_checks.py`; the forward comparison applies while the forward book holds
15 sessions and becomes an extended reading when the book grows (labelled rule
amendment in the script). Headline results:
residual vs conventional reversal not supported (22 monthly periods, both
negative net), risk direction matches (vol 12.24% vs 16.36%, mean |net beta|
0.245 vs 0.370), OU screen replication passes (98.68% bridge vs 77.97% random
walk; real 99.01%), TSI base rule not supported (4-5 trades), and most of the
fade book's gaps are idiosyncratic with a dynamic beta tilt on SPY gaps.

## Known artifacts in the data

- **Era cache `data/cache_oos` carries corporate actions (found 2026-12-22).** `era_cache_audit.py` (PASS; first run FAIL on its step-date rule, corrected and kept in `logs/era_cache_audit_1222_firstrun.log`) finds a merge boundary at 2026-01-20 for 12 names (Yahoo-adjusted history vs raw Polygon era bars; none selected on the first era session) and two corporate actions inside the era window: BDX 2026-02-10 (factor 1.272) and BKNG 2026-04-06 (25:1 split). The era book holds two exposed rows, both LONG and both winners: BDX 2026-02-10 gap −19.97%, pnl +2.77%; BKNG 2026-04-06 gap −96.04%, pnl +4.28%. Without them the era is 146 trades / 59 sessions at −0.188% gross (from −0.138%) and pooled book+era is 490 trades at +0.236% (from +0.249%). `python3 fade_oos_pull.py --guard` runs that audit and the daily-cache guard after any era pull or build (exit 0 both PASS). The open pool limitation is closed: `era_boundary_pool.py` (PASS) reconstructs the 2026-01-20 top-20 RVOL pick (APP, MS, TPL, EQT, MMM, EXE, SMCI, MU, LITE, NSC, DPZ, INCY, NFLX, MTD, GEV, AMAT, NOW, AMCR, ZTS, FAST), reproduces the five booked rows (AMAT, APP, EQT, MMM, TPL), and shows all 12 mismatch names rank 98th or lower by RVOL, so corrected prior closes change no trade. Old books and results are not edited; see `docs/FOLLOWUPS.md` §8.3–§8.5 and `data/era_cache_audit.txt`, `data/era_boundary_pool.txt`. `era_repro_check.py` (REPRODUCES, 143 s, in `run_checks.py --heavy`) rebuilds the committed era book from `data/cache_oos` with the pinned universe byte for byte (148 trades, md5 `1f5198605c071a1a0f34e62bc96045f1`); `fade_oos_pull.py --run` now pins that universe too. `era_clean_rebuild.py` (PASS; first run FAIL on a summary helper, kept in `logs/era_clean_rebuild_1222_firstrun.log`) writes an adjusted cache `data/cache_oos_adj` and a clean era book `data/fade_book_oos_clean.csv`: the 12 mismatch names are scaled to the `data/cache` basis per era date (adjusted names max deviation 0.00000 over 502 symbols compared with `data/cache`; two copied names differ on one era date each, DOW 2026-03-30 1.48% and IBM 2026-03-20 1.07%, neither with ≥2 dates over 1%), era ratio steps drop to 0, the two exposed rows disappear (BDX 2026-02-10, BKNG 2026-04-06), four shared rows change gap by ≤0.11 pp with no side or pnl change, and the clean book holds 146 trades / 59 sessions at −0.188% gross (95% CI [−0.912, +0.603]; clean pooled book+era 490 trades at +0.236% [−0.181, +0.654]). Old cache and books are unchanged. A review correction to the all-symbol check is labelled in the script; the earlier run is kept in `logs/era_clean_rebuild_1222_secondrun.log`.

- **Daily `cache_ext`/`cache_fwd` price segments (found 2026-12-20).** For nine
  names (APH, CRWD, CVNA, DD, FDX, HON, KLAC, MNST, SPGI) the raw daily bars
  differ from `data/cache` by near-constant factors (cache/reference ratios
  0.10 to 3.00) over multi-day segments in 2026-05-04..2026-09-03; six more
  names (AEE, AMD, DELL, HONA, KEYS, ORCL) have one day over 1% each.
  `paper_engine.load_panel` avoids those segments (it uses `data/cache` plus a
  scaled tail) and `paper_data_check.py` guards the fault; old books, caches
  and logs were not edited. `corporate_action_audit.py` (2026-12-21, PASS)
  shows each segment ends just before a step in `cache_ext` while `data/cache`
  stays continuous: split-consistent factors for APH, CRWD, CVNA, DD, KLAC and
  MNST, distribution-consistent for FDX, HON and SPGI (HONA's single day
  2026-06-29 at 2.12% is the HON spin-off boundary). No other name deviates by
  more than 2% and the   forward tail has no >25% jump; `--guard` is a
  `refresh_forward.py` step. `fault_exposure_audit.py` (2026-12-21) sweeps every
  stored CSV: 29 files hold rows on the nine names inside the windows (53
  distinct session-symbol-class rows: 13 boundary, 40 interior). Boundary
  exposure: ATR book 5 rows summing −83.6 pp, ORB 5 rows, daily panel 7 rows;
  interior rows have valid percentage returns. Old outputs are not edited.
  `fault_clean_rebuild.py` (2026-12-27, PASS; earlier runs kept in
  `logs/fault_clean_rebuild_1227_firstrun.log`, `..._run2_universe.log` and
  `..._run3_frozen_universe.log`) builds a corrected cache `data/cache_ext_adj`
  (a copy of `cache_ext`; the nine names' 5-minute and daily o/h/l/c on fault
  dates are scaled to the `data/cache` close, factors constant within 0.40%,
  max relative deviation 0.00000) and rebuilds the ATR book, ORB book and
  daily panel beside the old files. ATR: old 2906 trades at −0.518% /
  −1506.1pp, clean 2915 trades at −0.488% / −1422.1pp
  (`data/atr_book_trades_clean.csv`, md5 `fdbae54cdd61a8a84bbcfa24460fd74d`);
  the nine-name boundary exposure of 5 rows / −83.58pp becomes 1 row /
  +3.58pp, with 8 trades old-only, 17 clean-only and 10 shared date-symbol
  groups changed. ORB: the same 2860 picks and 2075 filled bias stops, mean
  +0.119% gross, net −0.061%, $−12,631 (`data/orb_record_ext_clean.csv`, md5
  `6bc2041425c67baf0d484b02468ea587`); only the stored exit price on 20 rows
  on the nine names changes. Daily panel: the same 3009 rows and net dollars
  (fade $+8,114, ORB $−12,631, top-20 $−1,305, burst $+588), 14 nine-name
  price rows rescaled (`data/daily_panel_clean.csv`). The fault therefore
  moves the ATR book's totals and leaves the ORB and daily-panel P&L
  unchanged. No rule, verdict or ledger changes.
- **The 5-minute feed carries the same nine-name fault (checked 2026-12-20).**
  `paper_5m_check.py` confirms 5-minute last-bar closes equal the `cache_ext`
  daily closes on all fault dates. The fade book touches 4 rows on these names:
  2 boundary rows have corrupt overnight returns (FDX 2026-05-04 +19.63% gap,
  +3.80% pnl; CRWD 2026-07-02 already disclosed split, -75.24% gap, +0.52%
  pnl; gross sum +4.32% / +$432 on $10k) and 2 interior CRWD rows
  (2026-05-27, 2026-06-04) sit in a constant-factor segment, so percentage
  returns are valid. The forward book touches none. Books are not edited.

- **CRWD 2026-07-02 is a 4:1 split**, not a −75% gap — the only split-signature trade in
  the book (2,860 ORB rows are affected the same way). It is left in place and disclosed;
  the book is not edited after the fact.
- **SNDK split ~9.5:1 on 2026-11-20**, which distorts its RVOL baseline. It is not a book
  trade.

## History

Branch `freebuff/7d785f54fd1d983928886389`, pushed to the `pmerousis/gdp-dashboard` remote.
`POLYGON_API_KEY` is read from the environment and is not present in any file here.

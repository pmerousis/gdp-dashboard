# Second era plan: an older 5-minute block before 2026-01-20 (blocked on key)

**Written:** 2026-12-22, before any older data exists.
**Status (2026-12-27): both blocks pulled, audited, cleaned and evaluated.**
Block A (2025-07-01..2026-01-16): 250 clean eligible trades / 109 sessions,
+0.489% [+0.132, +0.845], verdict **REPLICATES**. Block B
(2025-03-03..2025-06-30): 180 clean eligible trades / 59 sessions, +0.589%
[−0.028, +1.190], verdict **NO REPLICATION, NO REFUTATION**. Pooled A+B
(information only): 430 trades / 168 sessions, +0.531% [+0.199, +0.862],
**REPLICATES**. Details in §7. Earlier state, kept for the record: on
2026-12-23 the saved `POLYGON_API_KEY` served 5-minute bars back to 2025-03-03
(2024-12-16 returns HTTP 403), and `era2_pull.py` passed a 3-symbol smoke test
(Block A, 139 sessions per symbol). This file fixes the block
boundaries, the new caches, the audits and the evaluation rule now, so no choice
is made after seeing the older data. It changes no rule, threshold, book, forward
log, lock or ledger.

## 1. Why a second era

The first era is 2026-01-20 .. 2026-04-30 (71 sessions): 148 trades over 60
sessions, mean −0.138% gross; on the clean adjusted cache (`era_clean_rebuild.py`)
146 trades over 59 sessions at −0.188% (95% CI [−0.912, +0.603]). Its verdict is
**no replication, no refutation**: the interval covers both zero and the book's
+0.416%. What it does show is a split: LONG +0.469% (n=63) against the book's
+0.467%, SHORT −0.588% against +0.367%.

Polygon's free plan serves two years of 5-minute aggregates. At 2026-12-22 that
reaches back to about **2024-12-16**. The window 2024-12-16 .. 2026-01-19 (about
272 sessions) is older than the era and has never been read by any study here.
A second block roughly triples the out-of-sample sample, adds a different tape
and tests whether the LONG / SHORT split repeats.

## 2. Blocks, in order

| block | sessions (exclusive end) | sessions (approx.) | declared 1 pm early closes |
|---|---|---|---|
| **A (first)** | 2025-07-01 .. 2026-01-19 (end 2026-01-20) | 139 | 2025-07-03, 2025-11-28, 2025-12-24 |
| **B (second, only after A is audited and built)** | 2025-03-03 .. 2025-06-30 (end 2025-07-01) | 83 | none (2024-12-24 is before the served start) |

**Table correction (2026-12-23, labelled).** The original table gave Block B as
2024-12-16 .. 2025-06-30 (~133 sessions) with declared early close 2024-12-24.
The probe on 2026-12-23 (`gap_inputs_probe.py` run 12) returned HTTP 200 for
2025-03-03 and HTTP 403 for 2024-12-16, and §6 already says Block B starts at
the first date that serves. The row is corrected to the served start and its
session count and early closes; the rule, the thresholds and the evaluation
rule are unchanged. `era2_report.py` keeps `2024-12-24` in its Block B early-close
list; it falls outside the window and excludes nothing.

- Block A ends the session before the first era starts (2026-01-20), so the two
  are adjacent. Block B ends the session before Block A starts (2025-07-01).
- The earliest date the plan serves is not assumed. `gap_inputs_probe.py` E1
  checks candidate sessions oldest-first; if 2024-12-16 does not serve, Block B
  starts at the first date that does, and the date is recorded. Dates that do
  not serve are not filled or borrowed from another feed.
- Do not fetch Block B until Block A is pulled, audited, cleaned, built and its
  report is on disk. This keeps each step's faults separate.
- Full closures (for example 2025-01-09, the day of mourning) are expected to
  have no bars. A missing closure is not a fault; a missing ordinary session is
  reported as a gap.

## 3. New files and caches (old ones stay untouched)

| path | what |
|---|---|
| `era2_pull.py` | new pull/build/run script for the older blocks (**written 2026-12-23**); `fade_oos_pull.py` is not edited |
| `data/pm_era2/{block}/5m/{SYM}.json` | raw RTH Polygon bars per symbol and block (`{"from","to","bars":[...]}`), resumable |
| `data/cache_era2/{block}/5m_{SYM}.json` | flat columnar cache (`t` seconds, `o`, `h`, `l`, `c`, `v`) |
| `data/cache_era2/{block}/1d_{SYM}.json` | `data/cache` Yahoo daily before the block's first bar, plus daily rows summed from the block's own 5m bars |
| `data/fade_book_era2_{block}.csv` | raw-block era book from the unchanged pipeline |
| `era2_cache_audit.py` | audit of `data/cache_era2` (same rules A and B as `era_cache_audit.py`) |
| `era2_boundary_pool.py` | first-session top-20 pool reconstruction (same as `era_boundary_pool.py`) |
| `era2_clean_rebuild.py` | adjusted cache `data/cache_era2_adj/{block}/` and clean book `data/fade_book_era2_{block}_clean.csv` |
| `era2_repro_check.py` | pinned rebuild of the raw book from `data/cache_era2`, md5 compare |
| `data/era2_*.txt`, `logs/era2_*` | outputs and logs |

- **Universe:** pinned `data/sp500_symbols.csv` (503 stocks), as in the era and
  forward rebuilds. `era2_pull.py --run` must pin the universe. Symbols with no
  bars in the block are listed (the first era lost 9 of 507 this way); the
  ranking pool size is reported, not patched. Survivorship bias is unchanged
  and is stated in the result.
- **RVOL baseline:** the 14-day daily volume baseline for RVOL comes from the
  block's own 5m daily rows inside the block and from `data/cache` before it,
  exactly as in `cache_oos`; daily volume must come from the same feed as the
  bars. The first ~14 sessions of each block therefore mix Yahoo and Polygon
  daily volume; as in the first era, the report includes the result without
  the first 15 sessions as a descriptive sensitivity, not as the primary.
- **No old edits:** `data/cache`, `data/cache_oos`, `data/cache_oos_adj`,
  `data/fade_book_ext.csv`, `data/fade_book_oos.csv`,
  `data/fade_book_oos_clean.csv`, `data/fade_book_fwd.csv`,
  `data/ge6_forward_log.csv` and the ledger are not edited. New raw caches are
  gitignored (rebuildable raw feeds, not evidence); the books, audit outputs and
  logs are committed.
- **Pull conventions:** same request settings and 5 requests/minute limiter as
  `fade_oos_pull.py`; the endpoint returns extended-hours 5-minute bars
  (~192 a session), filtered to 78 RTH bars 09:30–15:55. A page carries about
  11–13k bars, so a ~139-session block costs **2–3 pages per symbol**: roughly
  1,000–1,500 requests, **3.5–5 hours** at 5/min per block, 7–10 hours for both.
  Raw files are written per symbol and skipped when `covered`; the pull is
  resumable, and a smoke test runs `--limit 3` first. The first-era pull (71
  sessions, one page) took 100 minutes ideal and 3 h 20 m with one paused
  session.

## 4. Audits before any book is read

Run in this order for each block; a nonzero exit is a stop, not something to
work around.

1. **Pull shape:** key preflight (never prints the key), symbol count, sessions
   and bars per session, symbols without bars, sessions with fewer than 78 RTH
   bars (list them).
2. **`era2_cache_audit.py`** (new; rules pre-registered in its docstring, same
   as `era_cache_audit.py`):
   - rule A: merge-boundary mismatch names — ratios `cache_era2 close /
     data/cache close` over the block's shared dates; a name is a mismatch when
     ≥ 2 dates have |ratio − 1| > 1%. Expect more names than the first era's
     12, because the older window spans more splits and distributions. List
     every name and factor.
   - rule B: persistent ratio steps inside the block — split or distribution
     actions not adjusted in the raw feed. List every name, date and factor.
   - expected exit 0 only when every mismatch and step is disclosed; any
     unexplained ratio pattern fails.
3. **`era2_boundary_pool.py`** (new): rebuild the first session's top-20 RVOL
   pick with the pinned universe and show whether any mismatch name is in it
   and whether the corrected prior close changes any first-session fade trade
   (the first era's PASS: 12 names rank 98th or lower; none in the top 20).
4. **`era2_clean_rebuild.py`** (new, same rule as `era_clean_rebuild.py`): for
   each mismatch name, factor_t = `data/cache` close / raw close on each block
   date; multiply the 1d row and every 5m bar of that date by factor_t (volume
   unchanged); copy other symbol files byte for byte. In-block steps are
   adjusted the same way because the reference close is continuous through
   them. Checks over every symbol with `data/cache` history: adjusted names max
   |adjusted close / `data/cache` close − 1| ≤ 1%; copied names stay below rule
   A's threshold (no copied name with ≥ 2 block dates > 1%); no symbol has a
   persistent >5% ratio step; single-day copied-name differences are printed
   (the first era had two: DOW 1.48%, IBM 1.07%). Outputs the adjusted cache
   and the clean book. The old raw cache and raw book stay as pulled and
   built.
5. **`era2_repro_check.py`** (new): rebuild the raw book from `data/cache_era2`
   with the pinned universe into a temporary file and compare md5 with
   `data/fade_book_era2.csv` (byte-identical = REPRODUCES, exit 0). This is the
   same guard as `era_repro_check.py`.
6. **Unchanged guards:** `corporate_action_audit.py --guard`,
   `paper_data_check.py`, `era_cache_audit.py` (old era untouched), and
   `python3 run_checks.py` must still pass. Add the new audit scripts to the
   check suite only after they exist and pass; update `doc_check.py` counts in
   the same commit that adds them.

## 5. Pre-registered evaluation rule (fixed 2026-12-22)

The rule, filters, thresholds, top-20 RVOL screen, 09:35 entry, close exit,
$10,000 notional, 2.86 bps floor and 18 bps stress cost are the book's,
unchanged. No bucket, band, side filter or outlier rule is added. The book is
built with `fade_book_ext.build` on the clean adjusted cache.

**Eligible sessions.** A session is in the primary sample only when (a) the
reference symbol has 78 RTH bars (a full session) and (b) it is not a declared
1 pm early close. Declared early closes in the blocks (Section 2) are marked and
excluded from new entries, as `docs/PREREG_GE6.md` §7 declares; the 5-minute
tape may carry 78 bars on an early close, so the exchange calendar, not a bar
count, marks them. Every excluded session and its row count is listed. A
sensitivity with all rows (including early closes and any short-bar session) is
printed beside the primary, labelled descriptive.

**Primary verdict (Block A clean, eligible):** session-clustered 95% interval
on mean gross P&L per trade, 10,000 draws, seed 20261128 (the same interval and
seed as the first era report):

- lower bound > 0 → **REPLICATES**;
- upper bound < 0 → **REFUTES**;
- otherwise → **NO REPLICATION, NO REFUTATION**.

**Extension (Block B clean, eligible):** the same rule, reported separately as
an independent older block. The pooled A+B sample is reported beside with its
own interval and the same labels, for information only: if A and B disagree,
both stand and the pooled label does not replace them. No block is dropped
after its result is seen.

**Reported with each sample:** trades, sessions, mean gross, 95% CI, win, total
on $10k, net at 2.86 bps and at 18 bps, LONG and SHORT split with the same
statistics, mean minus the in-sample book with a clustered difference CI, gap
bands (3–6, 6–10, 10–15, ≥15%) and monthly breakdown as description only, top
10 trades, and the event rows exposed to any corporate action or boundary name.
The LONG / SHORT split is the pre-registered diagnostic question (does LONG
replicate while SHORT stays negative?) and is secondary; it does not flip the
primary label.

**What is not done:** no re-cut after seeing a block; no combining with the
forward log into one gate; no change to `docs/PREREG_GE6.md`, G2, F3, the
forward log, the era book or the ledger. Same rule on a new older sample is not
a new rule; if the owner counts a new sample under the trial-accounting
proposal, that is the owner's decision — this plan edits no ledger row.

## 6. Blocker and timing

- **Blocker now:** none for Block A. On 2026-12-23 the key is bare and serves
  5-minute bars from 2025-03-03 onward (2024-12-16 returns HTTP 403); quotes
  stay blocked separately (HTTP 403, no quotes entitlement) and are not needed
  here.
- **After the key is saved:** smoke test 3 symbols (about 1 minute), then Block A
  in the background with a log (3.5–5 hours at 5/min, resumable); audit, clean,
  build and report (under an hour of local work: audits seconds, clean rebuild
  and book ~3 minutes each). Only then Block B (another 3.5–5 hours) and the
  same steps. The earliest result for Block A is the same day the key works;
  both blocks need about one day of fetching.
- **If the plan serves less than two years:** the probe date becomes the Block B
  start and the plan records the shorter window; nothing is inferred beyond
  the served dates. Observed 2026-12-23: the oldest candidate served is
  2025-03-03 (2024-12-16 returns HTTP 403), so Block B is about 83 sessions, not
  133. The pull day re-probes the start date before Block B.

## 7. Implementation status (2026-12-23, before any full pull)

**Path detail (labelled, 2026-12-23).** The two blocks have separate raw, cache
and book paths (`{block}` = `a` or `b`) so that the samples stay separate; the
table in §3 is updated to match. The `a`/`b` names, the windows and the
evaluation rules are unchanged.

- `era2_pull.py` (**written and pre-registered 2026-12-23**): pinned universe
  (`data/sp500_symbols.csv` plus any index ticker with a Yahoo daily file, 504
  symbols); key preflight (exit 3, never prints the key); resumable pull at
  5 requests/minute; `--status`, `--shape` (pull-shape report of §4.1),
  `--build`, `--run`, `--guard`. A 3-symbol smoke test on Block A returned 139
  sessions per symbol (2025-07-01 .. 2026-01-16, median 78 bars a session); the
  three declared early closes carry 48, 47 and 44 bars. Log:
  `logs/era2_pull_smoke_1223.log`. No full block pull has been run.
- `era2_cache_audit.py` (**pre-registered 2026-12-23**): runs the §4.2
  A/B/C/D rules on one block (`--cache`, `--book`, `--tag`). A finding is
  disclosed when a mismatch name's ratio is a constant factor (within 5%), a
  step is the only persistent step for that name, the ratio stays within 3%
  after it and the factor is split- or distribution-consistent, and every
  exposed row is a first-session mismatch name or a step row. Any other
  finding is unexplained and exits 1. `--selfcheck` runs the same rules on the
  first-era cache and requires its known state: 12 mismatch names, 2 steps
  (BDX 2026-02-10, BKNG 2026-04-06), 2 exposed rows, PASS (exit 0); the first
  selfcheck failed on BNY's 3.27% ratio spread and is kept in
  `logs/era2_cache_audit_selfcheck_1223_firstrun.log`; the constant-factor
  tolerance was widened to 5% (labelled correction in the file) and the second
  run is `logs/era2_cache_audit_selfcheck_20261223.log`.
- `era2_boundary_pool.py` (**pre-registered 2026-12-23**): rebuilds the block
  book's first-session top-20 RVOL pick with the pinned universe, prints every
  mismatch name's rank, raw and corrected gap and fade-filter status, and
  passes only when the reconstruction reproduces the booked first-session rows,
  every mismatch name is a constant factor (within 5%) and the corrected prior
  close changes no first-session fade trade (exit 1 otherwise). `--selfcheck`
  on the first-era cache reproduces `era_boundary_pool.py`: 12 mismatch names,
  booked rows AMAT, APP, EQT, MMM, TPL, same 20-name pick, no boundary trade,
  PASS (exit 0, about 38 s); log
  `logs/era2_boundary_pool_selfcheck_20261223.log`.
- `era2_clean_rebuild.py` (**pre-registered 2026-12-23**): the §4.4 clean
  rebuild for one block (`--block a|b`). Mismatch names follow rule A of
  `era2_cache_audit.py` and must be constant factors (within 5%); the per-date
  factor is `data/cache` close / block cache close; non-mismatch files are
  copied byte for byte; the clean-cache check runs over every symbol with
  `data/cache` history (adjusted names <= 1% deviation, no copied name with
  >= 2 block dates over 1%, no persistent >5% step); the clean book is built
  with the pinned universe into `data/fade_book_era2_{block}_clean.csv`; the
  difference report and summaries are printed. `--selfcheck` on the first era
  reproduces the committed clean book byte for byte (146 trades, md5
  `7193dbb3c34d62d6d30d1045245e4096`), the same two removed rows (BDX
  2026-02-10, BKNG 2026-04-06), four gap changes and the published summaries
  (clean era −0.188% [−0.912, +0.603], LONG +0.369%, SHORT −0.588%, clean
  pooled 490 at +0.236% [−0.181, +0.654]), PASS in about 2 minutes; log
  `logs/era2_clean_rebuild_selfcheck_20261223.log`.
- `era2_repro_check.py` (**pre-registered 2026-12-23**): rebuilds a raw block
  book from its block cache with the pinned universe into a temporary file and
  compares md5 with `data/fade_book_era2_{block}.csv` (REPRODUCES exit 0,
  DIFFERS exit 1, missing input or failed rebuild exit 2). `--selfcheck` on the
  first era reproduces `data/fade_book_oos.csv` byte for byte (148 trades, md5
  `1f5198605c071a1a0f34e62bc96045f1`), REPRODUCES in about 2 minutes; log
  `logs/era2_repro_check_selfcheck_20261223.log`.
- `era2_report.py` (**pre-registered 2026-12-23**): executes the §5
  evaluation rule on a clean block (`--block a|b|ab`). Prints eligibility
  (reference symbol, short-bar sessions, declared early closes, excluded
  rows), the primary clean eligible sample, the all-rows sensitivity, net at
  2.86 and 18 bps, LONG/SHORT, mean minus the in-sample book with its
  difference CI, gap bands, months, top 10 trades, the exposed rows left in
  the raw and clean books, and the verdict label. `--block ab` adds the
  pooled A+B sample, information only. Exit 0 report written, 2 missing
  input. `--selfcheck` on the first era clean book reproduces every checked
  value (146 trades / 59 sessions, −0.188% [−0.912, +0.603], win 51.4%, total
  −27.49pp, LONG 61 at +0.369%, SHORT 85 at −0.588%, pooled 490 at +0.236%
  [−0.181, +0.654], NO REPLICATION, NO REFUTATION, 0 exposed rows left), PASS
  in about 14 s; log `logs/era2_report_selfcheck_20261223.log`.

### Block A run (2026-12-24/25): pulled, audited, cleaned, evaluated

- **Pull:** started 2026-12-23 07:53 UTC, finished 2026-12-24 10:10 UTC (paused
  twice by session/runner stops and resumed from the cached symbols). 494 of
  504 pinned symbols returned bars for 139 sessions (2025-07-01 .. 2026-01-16);
  10 returned no bars: BF-B, BRK-B, ECHO, FDXF, HONA, P, SKYD, VMRK, VYLR and
  `_VIX`. Shape report `data/era2_pull_shape_a.txt`, log
  `logs/era2_pull_a_20261223.log`. The reference symbol had 78 RTH bars on every
  session: liquid symbols carry 78 bars on the three declared early closes too
  (AVGO does; thin symbols carry 44-48), so the declared calendar, not a bar
  count, marks early closes as §5 says.
- **BNY ticker fault (data correction, labelled):** Polygon's BNY aggregates
  for the block are a different issuer (`data/era2_bny_ticker_fault.txt`);
  `era2_pull.py` now fetches BNY under vendor ticker BK for blocks a and b and
  stores it as BNY. The first audit failed on this (kept in
  `logs/era2_cache_audit_a_20261224_firstrun.log`); the cache and raw book were
  rebuilt from the corrected pull (254 trades; 8 more candidates, same 254 fade
  trades, BNY not traded).
- **Cache audit (corrected rules, labelled in the file):** PASS: 17 mismatch
  names (AMCR, APH, BDX, BKNG, CMCSA, CRWD, CTAS, CVNA, DD, FDX, HON, KLAC,
  MNST, NFLX, NOW, SPGI, TPL), 7 in-block steps (AMCR 2026-01-15, CMCSA
  2026-01-05, DD 2025-11-03, HON 2025-10-30, NFLX 2025-11-17, NOW 2025-12-18,
  TPL 2025-12-23) and 4 exposed rows: AMCR 2025-07-01 (boundary name, gap
  −79.93%) and TPL 2025-12-23 (step, gap −66.40%) are corporate-action rows;
  INTC 2025-09-18 (+27.68%) and AMD 2025-10-06 (+37.54%) are two-feed confirmed
  large gaps. Output `data/era2_cache_audit_a.txt`.
- **Boundary pool:** FAIL as a true finding (`data/era2_boundary_pool_a.txt`):
  AMCR ranked 4th by RVOL on 2025-07-01 and its raw gap (−79.93%, the 1:5
  reverse split of 2026-01-15 in the reference series) makes a spurious SHORT
  row; the corrected gap is +0.33% (no trade). The pinned-universe
  reconstruction reproduces the booked rows (AMCR, DXCM) and the clean rebuild
  removes the AMCR row. The pre-registered PASS rule required no change to the
  first-session trade set; it is not changed, and the raw row stays in the raw
  book as built.
- **Clean rebuild:** PASS, 252 trades over 111 sessions; 2 rows removed (AMCR
  2025-07-01, TPL 2025-12-23); 0 persistent ratio steps; max single-day copied
  difference 3.44% (ZBRA 2025-07-03); clean cache `data/cache_era2_adj/a`,
  clean book `data/fade_book_era2_a_clean.csv`, output
  `data/era2_clean_rebuild_a.txt`.
- **Reproduction check:** REPRODUCES, raw book md5
  `c66c331ca954b9111172403ed522b1c3` (254 trades); output
  `data/era2_repro_check_a.txt`.
- **Evaluation report (pre-registered §5 rule):** clean eligible sample 250
  trades over 109 sessions (139 sessions less 3 declared early closes; 2
  excluded rows: 2025-11-28 COIN, 2025-12-24 INTC), mean +0.489% gross, 95% CI
  [+0.132, +0.845], win 56.0%, total +122.37pp ($+12,237 on $10,000 notional);
  net at 2.86 bps +0.461% [+0.104, +0.816], net at 18 bps +0.309% [−0.048,
  +0.665]; LONG 99 trades +0.564% [−0.176, +1.240], SHORT 151 trades +0.441%
  [−0.036, +0.910]; minus in-sample book +0.074 pp [−0.513, +0.678]. Primary
  verdict: **REPLICATES**. Output `data/era2_report_a.txt`.

### Block B and pooled A+B run (2026-12-26/27): pulled, audited, cleaned, evaluated

- **Pull:** started 2026-12-26 09:05 UTC, paused once by a runner stop at
  205/504 and resumed from the saved files, done 10:57 UTC. 491 of 504 pinned
  symbols returned bars for 83 sessions (2025-03-03 .. 2025-06-30); 13
  returned no bars: BF-B, BRK-B, ECHO, FDXF, FISV, HONA, MRSH, P, Q, SKYD,
  VMRK, VYLR and `_VIX`. Reference symbol A had 78 RTH bars on every session;
  0 failed. Shape report `data/era2_pull_shape_b.txt`, logs
  `logs/era2_pull_b_20261226.log`, `logs/era2_pull_shape_b_20261226.log`,
  `logs/era2_build_b_20261226.log`, `logs/era2_run_b_20261226.log`.
- **Raw book:** 182 trades / 59 sessions / 142 symbols (candidates 1268),
  gross mean +0.568%, win 57.1%, LONG 87 +0.27%, SHORT 95 +0.84%; md5
  `532d7cb272aa5c0fbc7b6339e012bfc5`. Output `data/fade_book_era2_b.csv`.
- **Cache audit (rules as now stand; no new rule change):** PASS: 21 mismatch
  names (AMCR, APH, BDX, BKNG, CMCSA, CRWD, CVNA, DD, FAST, FDX, FTV, HON,
  IBKR, J, KLAC, MNST, NFLX, NOW, ORLY, SPGI, TPL), 4 in-block steps (FAST
  2025-05-22, IBKR 2025-06-18, ORLY 2025-06-10, FTV 2025-06-30) and 1 exposed
  row: AMCR 2025-03-03 LONG, gap −79.88%, gross −1.22% (boundary name, rank 1).
  Output `data/era2_cache_audit_b.txt`.
- **Boundary pool:** FAIL as a true finding (`data/era2_boundary_pool_b.txt`):
  AMCR ranked 1st by RVOL on 2025-03-03 and its raw gap (−79.88%, the 0.200
  merge-boundary ratio in the block cache) makes a spurious LONG row; the
  corrected gap is +0.59% (no trade). Six boundary names change gap-filter
  status (AMCR, APH, BDX, FDX, KLAC, ORLY); only AMCR is in the top 20, so only
  its trade status changes. The pinned-universe reconstruction reproduces the
  booked 2025-03-03 rows (AES, AMCR, COIN, HOOD, KR, MCHP). The pre-registered
  PASS rule is not changed; the raw row stays in the raw book as built.
- **Clean rebuild:** PASS, 180 trades / 59 sessions / 142 symbols; 2 rows
  removed (AMCR 2025-03-03, BKNG 2025-04-04); 0 persistent ratio steps; max
  copied single-day difference 1.49% (CRL 2025-04-10); clean cache
  `data/cache_era2_adj/b`, clean book `data/fade_book_era2_b_clean.csv` (md5
  `1e9782b576be98b64a57bd4bcea8a946`), output `data/era2_clean_rebuild_b.txt`.
- **Reproduction check:** REPRODUCES, raw book md5
  `532d7cb272aa5c0fbc7b6339e012bfc5` (182 trades); output
  `data/era2_repro_check_b.txt`.
- **Evaluation report (pre-registered §5 rule):** reference symbol ZTS; 83
  sessions, no short-bar sessions, no declared early close in the window, 0
  excluded rows. Primary clean eligible sample 180 trades / 59 sessions, mean
  +0.589% gross, 95% CI [−0.028, +1.190], win 57.8%, total +106.07pp
  ($+10,607); net at 2.86 bps +0.561% [−0.056, +1.162], net at 18 bps +0.409%
  [−0.208, +1.010]; LONG 85 +0.310% [−0.554, +1.223], SHORT 95 +0.839%
  [−0.071, +1.735]; minus in-sample book +0.173 pp [−0.638, +0.954]. Top 10
  trades +75.19pp of the total. Primary verdict: **NO REPLICATION, NO
  REFUTATION**. Output `data/era2_report_b.txt`.
- **Pooled A+B (information only; does not replace either block's label):**
  clean eligible 430 trades / 168 sessions, mean +0.531% [+0.199, +0.862], win
  56.7%, total +228.44pp ($+22,844); LONG 184 +0.446% [−0.131, +1.002], SHORT
  246 +0.595% [+0.137, +1.060]; minus in-sample book +0.115 pp [−0.483,
  +0.710]. Pooled verdict: **REPLICATES** (information only). Output
  `data/era2_report_ab.txt`.

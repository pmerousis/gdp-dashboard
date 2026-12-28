# Handoff: gdp-dashboard, second-era data work and forward record

**Written:** 2026-12-28 (UTC) for a fresh AI coding session.
**Repo:** `pmerousis/gdp-dashboard` (GitHub), local clone at `/workspace/chats/7d785f54fd1d983928886389`.
**Branch:** `freebuff/7d785f54fd1d983928886389`. HEAD before this handoff commit: `395319f` (pushed to `origin`).
**State:** the two-day second-era task is **finished**. Block A and Block B are pulled, audited, cleaned and evaluated; the forward record is refreshed to 2026-12-24 (pulled 2026-12-27, see §2); the owner early-close decision is applied. All three follow-up suggestions are committed: #10 numeric doc claims (`98b6d9e`), #6 clean rebuild (`ada04ff`), and #8 forward freshness guard (`0b8d170`). New 2026-12-28: the docs are synced to the 2026-12-24 refresh state (`395319f`), and `doc_check.py` now guards the README forward-record claims (this commit). **Standing rule from the owner (2026-12-27): update `HANDOFF.md` on every commit and every refresh.**

This file is self-contained. Read it fully before you run anything. Deeper
project docs are in `docs/` (start with `docs/SECOND_ERA_PLAN.md` §7,
`docs/FOLLOWUPS.md` §8.12, `docs/GATE_DAY_RUNBOOK.md`, `docs/OWNER_DECISIONS.md`).

---

## 1. What this project is

A gap-fade research desk for US stocks, written in plain Python 3 (no test
framework; checks are scripts that exit 0/1). Each study or check has a
**pre-registered rule written in its docstring before the first run**. Outputs
go to `data/*.txt`, `data/*.csv`, `logs/*.log`, `reports/*.html`.

Key vocabulary (needed for the code):

- **Book**: a CSV of simulated trades (`data/fade_book_*.csv`). Columns include
  `session`, `symbol`, `side`, `gap_pct`, `rvol`, `price`, `pnl`, etc. built
  by `fade_book_ext.build` / `forward_cache.py --run`.
- **In-sample book** (`data/fade_book_ext.csv`, 344 trades, 2024-11-04..2026-11-24,
  md5 `2a78c24339dcf52e3653b13451e69a7e`) — never edit.
- **First era** (`data/fade_book_oos.csv` raw 148 trades / clean
  `data/fade_book_oos_clean.csv` 146 trades, 2026-01-20..2026-04-30) — never edit.
- **Second era**: two older 5-minute blocks before 2026-01-20:
  **Block A** (2025-07-01..2026-01-16, 139 sessions, done) and **Block B**
  (2025-03-03..2025-06-30, 83 sessions, done).
- **Forward record** (`data/fade_book_fwd.csv`, `data/ge6_forward_log.csv`):
  trades recorded live since 2026-11-25, rebuilt by `forward_cache.py --run`.
  Refreshed by `refresh_forward.py`.
- **Clean cache** (`data/cache_era2_adj/{block}/`, built by
  `era2_clean_rebuild.py`): corporate-action-corrected cache used for the
  primary block evaluation.
- **Pre-registered verdict labels**: REPLICATES (CI lower bound > 0), REFUTES
  (CI upper < 0), otherwise NO REPLICATION, NO REFUTATION. Session-clustered
  95% interval, 10,000 draws, seed 20261128.

---

## 2. What is finished (all committed and pushed unless noted)

### Block A (2025-07-01 .. 2026-01-16) — verdict **REPLICATES**

| step | result | evidence |
|---|---|---|
| Pull | 494/504 symbols with bars; 139 sessions; 10 no-bar symbols (BF-B, BRK-B, ECHO, FDXF, HONA, P, SKYD, VMRK, VYLR, `_VIX`) | `data/era2_pull_shape_a.txt`, `logs/era2_pull_a_20261223.log` |
| Raw book | 254 trades / 112 sessions / 167 symbols; md5 `c66c331ca954b9111172403ed522b1c3` | `data/fade_book_era2_a.csv`, `data/era2_repro_check_a.txt` |
| Cache audit | PASS: 17 mismatch names, 7 steps, 4 exposed rows | `data/era2_cache_audit_a.txt` |
| Boundary pool | FAIL as a true finding: AMCR 2025-07-01, raw gap −79.93%, corrected gap +0.33% (no trade); rule not changed | `data/era2_boundary_pool_a.txt` |
| Clean rebuild | PASS: 252 trades / 111 sessions; 2 rows removed (AMCR 2025-07-01, TPL 2025-12-23) | `data/fade_book_era2_a_clean.csv`, `data/era2_clean_rebuild_a.txt` |
| Reproduction | REPRODUCES | `data/era2_repro_check_a.txt` |
| Report | clean eligible 250 trades / 109 sessions, mean +0.489%, CI [+0.132, +0.845], win 56.0%, total +122.37pp; net 2.86 bps +0.461% [+0.104, +0.816]; net 18 bps +0.309% [−0.048, +0.665]; LONG 99 +0.564% [−0.176, +1.240]; SHORT 151 +0.441% [−0.036, +0.910]; minus book +0.074pp [−0.513, +0.678] | `data/era2_report_a.txt` |

### Block B (2025-03-03 .. 2025-06-30) — verdict **NO REPLICATION, NO REFUTATION**

| step | result | evidence |
|---|---|---|
| Pull | 491/504 symbols with bars; 83 sessions; 13 no-bar symbols (BF-B, BRK-B, ECHO, FDXF, FISV, HONA, MRSH, P, Q, SKYD, VMRK, VYLR, `_VIX`); 0 failed | `data/era2_pull_shape_b.txt`, `logs/era2_pull_b_20261226.log` |
| Raw book | 182 trades / 59 sessions / 142 symbols; gross +0.568%; md5 `532d7cb272aa5c0fbc7b6339e012bfc5` | `data/fade_book_era2_b.csv` |
| Cache audit | PASS: 21 mismatch names, 4 in-block steps (FAST 2025-05-22, IBKR 2025-06-18, ORLY 2025-06-10, FTV 2025-06-30), 1 exposed row (AMCR 2025-03-03 LONG, gap −79.88%, gross −1.22%) | `data/era2_cache_audit_b.txt` |
| Boundary pool | FAIL as a true finding: AMCR rank 1 on 2025-03-03, raw gap −79.88%, corrected gap +0.59% (no trade); rule not changed | `data/era2_boundary_pool_b.txt` |
| Clean rebuild | PASS: 180 trades / 59 sessions / 142 symbols; 2 rows removed (AMCR 2025-03-03, BKNG 2025-04-04); md5 `1e9782b576be98b64a57bd4bcea8a946`; max copied single-day diff 1.49% (CRL 2025-04-10) | `data/fade_book_era2_b_clean.csv`, `data/era2_clean_rebuild_b.txt` |
| Reproduction | REPRODUCES | `data/era2_repro_check_b.txt` |
| Report | clean eligible 180 trades / 59 sessions, mean +0.589%, CI [−0.028, +1.190], win 57.8%, total +106.07pp; net 2.86 bps +0.561% [−0.056, +1.162]; net 18 bps +0.409% [−0.208, +1.010]; LONG 85 +0.310% [−0.554, +1.223]; SHORT 95 +0.839% [−0.071, +1.735]; minus book +0.173pp [−0.638, +0.954] | `data/era2_report_b.txt` |

**Pooled A+B (information only, does not replace either label):** clean eligible
430 trades / 168 sessions, mean +0.531% [+0.199, +0.862], win 56.7%, total
+228.44pp; LONG 184 +0.446% [−0.131, +1.002]; SHORT 246 +0.595% [+0.137,
+1.060]; minus book +0.115pp [−0.483, +0.710]. Pooled label **REPLICATES**
(information only). Output `data/era2_report_ab.txt`.

### Forward refresh (2026-12-25; committed at `fea0ccf`)

Command that ran (background, log kept): `setsid nohup python3 -u refresh_forward.py --end 2026-12-24 > logs/refresh_forward_20261225.log 2>&1 &`
(`--end` is exclusive, so the window stops at 2026-12-23.)

- Fetch: 507/511 cached, 4 without RTH bars (BRK-B, BF-B, KVUE, `^VIX`), 0 failed.
- Book: 38 trades / 16 sessions / 35 symbols, last session 2026-12-21, mean
  +0.047% gross, win 44.7%; LONG 14 +1.46%, SHORT 24 −0.78%; md5
  `a9dc7d93e9e35d83a2bf8971b582f452`.
- `data/ge6_forward_log.csv`: 13 rows / 9 sessions (last 2026-12-18), unchanged.
- First run: all steps and 14 of 15 checks passed; only `paper_data_check.py`
  failed (rc=1, panel shape 536 vs 533). Kept in
  `logs/refresh_forward_20261225.log`.

### Forward refresh to 2026-12-24 (ran 2026-12-27, committed at `da2faf7`)

Command (background): `setsid nohup python3 -u refresh_forward.py --end 2026-12-25 > logs/refresh_forward_20261227.log 2>&1 &`
(started 09:32 UTC 2026-12-27; 511 symbols at 5/min; log `logs/refresh_forward_20261227.log`).
`--end 2026-12-25` is exclusive, so the window includes 2026-12-24, a declared
1 pm early close.

- Fetch: 507/511 cached, 4 without RTH bars (BRK-B, BF-B, KVUE, `^VIX`), 0 failed.
- Book run: candidates 327 -> 39 fade trades / 17 sessions before the early-close
  filter; owner decision 1 removed 1 row on 2026-12-24. Final book unchanged:
  38 trades / 16 sessions / 35 symbols, last session 2026-12-21, md5
  `a9dc7d93e9e35d83a2bf8971b582f452`. `data/ge6_forward_log.csv` unchanged:
  13 rows / 9 sessions (last 2026-12-18).
- Checks: the refresh process was started before the freshness guard existed, so
  it ran the old 10-check list; all 10 passed in the log (`early_close_check`
  CLEAR, `paper_data_check` PASS at 533 x 505, `forward_repro_check`
  REPRODUCES, `progress_check` MATCH, `ledger_check` PASS).
- Freshness (11th refresh check, run after the refresh):
  `python3 forward_freshness.py` FRESH - record pulled to 2026-12-24, declared
  calendar through 2026-12-24, 0 sessions behind (`data/forward_freshness.txt`,
  `logs/forward_freshness_1227.log`).
- `reports/progress.html` rebuilt: forward data to 2026-12-21, freshness line
  added (committed with #8).

### Fixes made on 2026-12-26/27 (all labelled in the files)

1. **Paper panel freeze (labelled correction, 2026-12-26).** The new forward
   sessions (2026-12-21..23) extended `data/cache_fwd`, and
   `paper_engine.load_panel()` used the full calendar, growing the paper panel
   from 533 to 536 dates and failing `paper_data_check.py`.
   `paper_engine.load_panel()` now cuts the calendar at
   `PANEL_END = 2026-12-18`. The expected shape stays 533 x 505; no check was
   weakened. `paper_long_history_check.py` reports 533 sessions / 22 periods
   again (NOT RUNNABLE, unchanged).
2. **Owner decision 1 (2026-12-26): no trades after 1 pm on declared early
   closes.** `forward_cache.py --run` drops forward rows on a declared early
   close from 2026-12-24 onward (and `forward_repro_check.py` applies the same
   filter to its rebuild); the disclosed 2026-11-27 rows stay in the book and
   log, not edited. `early_close_check.py` stays the guard and must return
   CLEAR. Recorded in `docs/OWNER_DECISIONS.md` #1, `docs/PREREG_GE6.md` §7
   and `docs/GATE_DAY_RUNBOOK.md` §4.
3. **Suggestion #10 (2026-12-27): `doc_check.py` numeric claims.** Claims 7–12
   added (labelled extension, original rule unchanged): README book line
   (trades/sessions/dates/md5), fade state-table row (trades/sessions/net at
   18 bps/total), the nine-name fault list and the six single-day names
   against `paper_data_check.EXPECTED_SEGMENTS` / `EXPECTED_SINGLE_DAY`, the
   5-minute fault row counts/names against `paper_5m_check.EXPECTED_BOUNDARY` /
   `EXPECTED_INTERIOR`, and the era audit summary against
   `data/era_cache_audit.txt`. Extension first run failed only on the word
   form "twelve" vs "12 names" (kept in `logs/doc_check_1227_firstrun.log`);
   `word()` now uses digits above nine; now PASS (18 fast / 3 heavy / 11
   refresh / 7 not in refresh). Committed at `98b6d9e`.
4. **Suggestion #6 (2026-12-27): clean rebuild for the nine-name fault.**
   `fault_clean_rebuild.py` PASS; details in §8 and §9. Old books and cache
   unchanged; no rule, verdict or ledger changed. Committed at `ada04ff`.
5. **Suggestion #8 (2026-12-27): forward freshness guard.** `forward_freshness.py`
   (new), the progress page line and check, `run_checks.py` fast suite (18
   checks), `refresh_forward.py` checks (11), README and `docs/GATE_DAY_RUNBOOK.md`.
   Before the 2026-12-27 refresh it returned BEHIND 1 (missing 2026-12-24);
   after the refresh it returns FRESH. `logs/refresh_forward_20261227.log` ran
   the old 10-check list because the refresh process started before this code
   was added; the guard passes as the 11th check.
6. **Doc sync after the 2026-12-24 refresh (2026-12-28).** README,
   `docs/GATE_DAY_RUNBOOK.md` and `docs/OWNER_DECISIONS.md` now state the
   refreshed record: forward data to 2026-12-24, freshness FRESH, forward
   book 38 trades / 16 sessions (last trade 2026-12-21), ≥6% log 13 trades /
   9 sessions, LONG 5 trades / 5 sessions at +0.642% net. Runbook §4 names
   2027-11-26 as the next early close and records the 2026-12-28 CLEAR
   reading. No rule, book, log or ledger changed. Committed at `395319f`.
7. **Forward-state doc claims (2026-12-28).** `doc_check.py` extended
   (labelled) with claims 13–15: the three README forward pulled-to dates
   against `data/cache_fwd/1d_SPY.json`; the LONG diagnostic trades, sessions
   and net against `data/ge6_forward_log.csv`; the forward rebuild line
   (trades, md5, log rows) against `data/fade_book_fwd.csv` and the log.
   First run FAILED only on a parser fault (the LONG regex took the % sign
   outside the captured group: "+0.642" vs "+0.642%"); kept in
   `logs/doc_check_1228_firstrun.log`. The matcher was fixed, the claim was
   not changed; now PASS (18 fast / 3 heavy / 11 refresh / 7 not in refresh;
   numeric claims 7–15 pass). No rule, book, log or ledger changed.

### Docs updated

- `docs/SECOND_ERA_PLAN.md` top status + §7 (Block A, Block B, pooled A+B).
- `docs/FOLLOWUPS.md` §8.12 (Block A/B, forward refresh, panel freeze, owner decision).
- `docs/OWNER_DECISIONS.md` top state, #1 decided, #6 done.
- `docs/GATE_DAY_RUNBOOK.md` update paragraph, forward rebuild md5, check counts (11 refresh / 18 fast / 21 list) and freshness row.
- `README.md` second-era paragraph, forward numbers, early-close paragraph, check counts (18 fast / 11 refresh / 21 list) and forward-freshness mention.

---

## 3. What is left to do

The task is complete. What remains is routine and owner-gated:

1. **Normal forward refresh.** The 2026-12-27 refresh to 2026-12-24 is done
   (see §2) and `forward_freshness.py` is FRESH. Each refresh must end with
   `forward_freshness.py` FRESH (exit 0): the record must hold the latest
   completed declared session. Check the log; all 11 refresh checks must pass.
   The next normal session to pull is 2026-12-28 (complete at 22:00 UTC).
2. **Open owner decisions** (`docs/OWNER_DECISIONS.md`): #2 kill-switch
   thresholds (before the 20th ≥6% trade; 13 now), #3 LONG diagnostic trial
   count, #4 trial ledger after N=433, #5 quotes entitlement (HTTP 403), #7
   longer daily history (paid feed; paper H1/H2 stay NOT RUNNABLE at 533
   sessions / 22 periods), #8 live desk scope.
3. No second-era work is left: both blocks are built, audited, cleaned,
   reproduced and reported, and the pooled report is on disk.

---

## 4. Exact commands

Run from the repo root; `python3` only.

```bash
# Checks (fast suite: 18 checks; 21 with --heavy)
python3 run_checks.py
python3 doc_check.py
python3 progress_check.py
python3 frozen_manifest.py
python3 forward_freshness.py            # FRESH 0 / BEHIND 1 / missing 2 / calendar ended 4

# Forward refresh (background; --end is exclusive; log file kept)
setsid nohup python3 -u refresh_forward.py --end YYYY-MM-DD > logs/refresh_forward_<date>.log 2>&1 &
#   progress: tail -2 logs/refresh_forward_<date>.log

# Re-run one block pipeline (not needed now; kept for the record)
python3 era2_pull.py --shape --block b
python3 era2_pull.py --build --block b
python3 era2_pull.py --run   --block b
python3 era2_cache_audit.py   --cache data/cache_era2/b --book data/fade_book_era2_b.csv --tag b
python3 era2_boundary_pool.py --cache data/cache_era2/b --book data/fade_book_era2_b.csv --tag b
python3 era2_clean_rebuild.py --block b
python3 era2_repro_check.py   --block b
python3 era2_report.py        --block b
python3 era2_report.py        --block ab
```

Note: `era2_boundary_pool.py` exits 1 on a true finding (AMCR in both blocks).
That is expected and recorded; the clean rebuild removes the row; the raw row
stays in the raw book. Do not change the rule or drop the block.

---

## 5. Secrets and environment

- `POLYGON_API_KEY` comes from the environment only. In Freebuff: **Settings →
  Project settings → Secrets**, name `POLYGON_API_KEY`, value = the bare
  32-character key. It is never in a file; never print it or echo it; never
  pass it on a command line. `refresh_forward.py` also accepts
  `MASSIVE_API_KEY` as a fallback name.
- Do not run `npx convex` or any deploy/login flow; this project has none.
- Python packages: `streamlit`, `pandas`, `numpy` (`requirements.txt`); `python3`
  only (no `python`).
- Terminal commands are synchronous with a hard cap of ~295 s. Use background
  + log files for long runs (pulls take 1–3.4 h). Long `sleep` polls of ~280 s
  are fine.
- Runner restarts can kill background processes (Block B stopped once at
  205/504 and was resumed). On resume: check `date -u`, the log tail,
  `ps -eo pid,etime,args | grep -E '[e]ra2_pull|[r]efresh_forward|[f]orward_pull|[f]ault_clean_rebuild'`,
  then **rerun the same resumable command** if it stopped. Never use `pgrep -f`
  or `pkill -f`; kill by exact PID only.

---

## 6. Git state and commit rules

Commit rules (from the owner):
- Stage **exact files** per commit (`git add <file> ...`), never `git add -A`
  or `git add .`. Check `git status --short` first.
- Commit message: 1–2 sentences, imperative, and this footer exactly:
  ```
  🤖 Generated with Freebuff
  Co-Authored-By: Freebuff <noreply@freebuff.com>
  ```
- Push only through the `cloud_git` tool (`operation: "push"`, branch
  `freebuff/7d785f54fd1d983928886389`). Never use plain `git push`.
- **Update `HANDOFF.md` in every commit and after every refresh** (owner rule,
  2026-12-27).
- Never force-push, never rewrite history.
- Never edit old books, caches, logs, results or the trial ledger by hand. A
  rule change is allowed only if labelled (date, what, why) and the first-run
  output/log is kept.

Frozen md5s (must not change; `python3 frozen_manifest.py` checks them):
- `data/fade_book_ext.csv` `2a78c24339dcf52e3653b13451e69a7e`
- `data/fade_book_oos.csv` `1f5198605c071a1a0f34e62bc96045f1`
- `data/fade_book_oos_clean.csv` `7193dbb3c34d62d6d30d1045245e4096`
- `data/sp500_symbols.csv` `54e3a1fae79130a019ba12a95d06030d`
- `data/fade_trial_ledger.csv` `c0813b3975bfd8d9e3e448700952156c`

Do-not-edit list also includes `data/cache`, `data/cache_oos`,
`data/cache_oos_adj`, `data/cache_ext`, lock files (`data/g2_gate.txt`,
`data/f3_isotonic.txt`, `data/long_gate.txt`), `data/ge6_forward_log.csv` by
hand (it is regenerated by the pipeline), and any first-era file.
`data/backups/` is gitignored and holds the removed wrong-issuer BNY files and
the first Block A raw book. `data/cache_ext_adj/` (fault clean rebuild) is
gitignored and rebuilt by `fault_clean_rebuild.py`.

---

## 7. Faults found and labelled corrections (do not undo)

1. **BNY ticker fault (data correction, 2026-12-24).** Polygon ticker `BNY`
   for 2025-03..2026-02 is a different issuer; Polygon `BK` is Bank of New
   York Mellon and matches `data/cache/1d_BNY.json`. Blocks a/b end before
   the switch → `era2_pull.py` has `BLOCK_TICKER_ALIAS` mapping BNY→BK for
   blocks a and b, stores as BNY. Forward window uses BNY directly. Evidence:
   `data/era2_bny_ticker_fault.txt`. First Block A audit fail log kept:
   `logs/era2_cache_audit_a_20261224_firstrun.log`.
2. **Audit rule A (2026-12-24, labelled).** Tests ratio constancy within each
   level separated by a disclosed in-block step (same 5% tolerance).
3. **Audit rule C (2026-12-24, labelled).** Discloses a |gap|>25% row when
   block cache and `data/cache` agree within 1% on prior close, gap-date open
   and gap-date close.
4. **Level-aware mismatch factor.** `era2_boundary_pool.py` uses the median of
   the level containing the first block date; `era2_clean_rebuild.py` mismatch
   disclosure is level-aware; `era2_report.py` prints exposed rows separately.
5. **Boundary pool FAIL in both blocks** is a true finding: AMCR
   (2025-07-01 in A, 2025-03-03 in B) is a merge-boundary split row with a raw
   gap near −80%, corrected to about +0.5% (no trade). The pre-registered PASS
   rule is not changed; the clean rebuild removes the row; the raw row stays
   in the raw book.
6. **Paper panel freeze (2026-12-26, labelled).** `paper_engine.load_panel()`
   cuts the calendar at `PANEL_END = 2026-12-18`; `paper_data_check.py` still
   expects 533 x 505. First failing log: `logs/refresh_forward_20261225.log`.
7. **Owner decision 1 (2026-12-26).** No trades after 1 pm on declared early
   closes; forward rows on a declared early close from 2026-12-24 onward are
   dropped by `forward_cache.py --run` and by `forward_repro_check.py`.
8. **Freshness guard calendar (2026-12-27).** `forward_freshness.py` holds the
   declared NYSE calendar 2026-11-25..2027-12-31 (12 closures, early closes
   2026-11-27, 2026-12-24, 2027-11-26); a session counts as complete at 22:00
   UTC on its day. `--asof ISO` reproduces a past check.
9. **Earlier first-era corrections** — history in `docs/FOLLOWUPS.md` §8.10–8.12.

When in doubt: read the docstring at the top of the script you are about to
change. Each one states its pre-registered rule and any labelled correction.

---

## 8. File map

Second-era scripts (new, in repo root):
- `era2_pull.py` — Pull/build/run Block A or B. `--block a|b`, `--fetch`,
  `--shape`, `--build`, `--run`, `--guard`, `--preflight`, `--status`,
  `--limit N`, `--start/--end` override. Uses `fade_oos_pull.py` code unchanged.
  Paths: `data/pm_era2/{block}/5m/{SYM}.json` (raw, gitignored),
  `data/cache_era2/{block}/` (`5m_*.json`, `1d_*.json`),
  `data/fade_book_era2_{block}.csv`.
- `era2_cache_audit.py` — §4.2 audit on a block cache; `--selfcheck`.
- `era2_boundary_pool.py` — §4.3 first-session top-20 RVOL pool reconstruction;
  `--selfcheck`.
- `era2_clean_rebuild.py` — §4.4 adjusted cache `data/cache_era2_adj/{block}/`
  + clean book `data/fade_book_era2_{block}_clean.csv`; `--selfcheck`.
- `era2_repro_check.py` — rebuild raw book from block cache, md5 compare.
- `era2_report.py` — §5 evaluation report; `--block a|b|ab`; `--selfcheck`;
  writes `data/era2_report_{block}.txt`, `logs/era2_report_{block}_YYYYMMDD.log`.

Fault clean rebuild (suggestion #6, new, not in `run_checks.py`, about 7 min):
- `fault_clean_rebuild.py` — PASS (2026-12-27). Builds `data/cache_ext_adj`
  (copy of `cache_ext`; the nine names' 5m and 1d o/h/l/c on fault dates scaled
  by data/cache close / cache_ext close; max deviation 2.2e-16) and rebuilds
  ATR (`data/atr_book_trades_clean.csv`, `data/atr_book_clean.txt`), ORB
  (`data/orb_record_ext_clean.csv`) and the daily panel
  (`data/daily_panel_clean.{csv,txt,html}`). Output `data/fault_clean_rebuild.txt`,
  log `logs/fault_clean_rebuild_1227.log`; per-step `logs/fault_clean_rebuild_{atr,orb,panel}_1227.log`;
  earlier runs kept: `logs/fault_clean_rebuild_1227_firstrun.log` (comparison
  helper bug), `..._run2_universe.log` and `..._run3_frozen_universe.log`
  (ORB universe drift: live Wikipedia list vs frozen `data/sp500_symbols.csv`).

Forward freshness guard (suggestion #8):
- `forward_freshness.py` — declared NYSE calendar 2026-11-25..2027-12-31;
  `record_last` = max date in `data/cache_fwd/1d_SPY.json`; behind = declared
  sessions in `(record_last, latest_completed]`; exit 0 FRESH / 1 BEHIND n /
  2 missing input / 4 CALENDAR ENDED; `--asof ISO` for reproduction.
  Output `data/forward_freshness.txt`, log `logs/forward_freshness_1227.log`.
  Shown on progress page (`progress_page.py`, checked by `progress_check.py`),
  in `run_checks.py` fast suite and in `refresh_forward.py` checks.

Second-era outputs now on disk:
- `data/era2_pull_shape_{a,b}.txt`, `data/era2_cache_audit_{a,b}.txt`,
  `data/era2_boundary_pool_{a,b}.txt`, `data/era2_clean_rebuild_{a,b}.txt`,
  `data/era2_repro_check_{a,b}.txt`, `data/era2_report_{a,b,ab}.txt`,
  `data/fade_book_era2_{a,b}.csv`, `data/fade_book_era2_{a,b}_clean.csv`.
- Logs: `logs/era2_pull_{a,b}_*.log`, `logs/era2_{build,run,shape,cache_audit,
  boundary_pool,clean_rebuild,repro_check,report}_{a,b}_*.log`,
  `logs/era2_report_ab_*.log`. Block B pipeline steps that write their own log
  are dated `20261227`; the redirect logs for the earlier steps are dated
  `20261226`.

Forward pipeline: `refresh_forward.py` (one command: optional fetch →
`forward_cache.py --build` → `forward_cache.py --run` → `desk_followups.py` →
`progress_page.py` → 11 checks), `forward_pull.py`, `forward_cache.py`,
`forward_repro_check.py`, `fwd_log_check.py`, `early_close_check.py`,
`panel_date_check.py`, `gap_breadth_monitor.py`, `progress_check.py`,
`progress_page.py`, `corporate_action_audit.py`, `paper_data_check.py`,
`paper_engine.py`, `paper_5m_check.py`, `ledger_check.py`, `doc_check.py`,
`frozen_manifest.py`, `forward_freshness.py`, `run_checks.py`.

Check suites:
- `python3 run_checks.py` — fast suite 18 checks: corporate_action_audit
  --guard, paper_data_check, paper_5m_check, era_cache_audit, fwd_log_check,
  early_close_check, panel_date_check, progress_check, ledger_check,
  forward_repro_check, gap_breadth_monitor, doc_check, paper_engine
  --selfcheck, f3_isotonic --selfcheck, g2_gate --selfcheck, long_gate
  --selfcheck, frozen_manifest, forward_freshness.
- `--heavy` adds 3 slow: `repro_check.py` (~8 min), `era_repro_check.py`
  (~2.5 min), `gap_inputs_probe_selfcheck.py` (~160 s).
- `--only NAMES` runs selected checks (for the 295 s cap). `--list` prints the 21.
- `doc_check.py` parses exact count/list sentences in README, `run_checks.py`
  docstring, and `refresh_forward.py` docstring: 18 fast, 3 heavy, 11 refresh
  checks, 7 fast not in refresh, plus numeric claims 7–12 in README.
  Update those sentences in the same commit if you change the check list.
- `refresh_forward.py` check list (11): corporate_action_guard,
  paper_data_check, fwd_log_check, early_close_check, panel_date_check,
  era_cache_audit, forward_repro_check, gap_breadth_monitor, progress_check,
  ledger_check, forward_freshness.

---

## 9. Checks run and what was not checked

On 2026-12-27 for the numeric doc check: `python3 doc_check.py` PASS (18 fast,
3 heavy, 11 refresh, 7 not in refresh; numeric claims 7–12 pass).

On 2026-12-27 for the freshness guard: `forward_freshness.py --asof 2026-12-27T09:30`
BEHIND 1 (missing 2026-12-24, exit 1) and the `--asof` boundary cases
(2026-12-24T21:59 -> latest 2026-12-23; 2026-12-24T22:00 -> latest 2026-12-24)
were correct before the refresh; after the refresh it is FRESH (exit 0).

On 2026-12-27 for the fault clean rebuild: `python3 fault_clean_rebuild.py`
PASS (adjusted cache matches `data/cache` on every fault date, max deviation
2.2e-16; clean ATR 2915 trades at −0.488% / −1422.1pp vs old 2906 at −0.518%
/ −1506.1pp, md5 `fdbae54cdd61a8a84bbcfa24460fd74d`; clean ORB 2075 filled
stops, mean +0.119% gross, net −0.061%, $−12,631, same picks as old, only 20
stored exit prices change, md5 `6bc2041425c67baf0d484b02468ea587`; clean
daily panel 3009 rows with the same net dollars per strategy; old files
byte-identical before and after).

On 2026-12-28 UTC after the 2026-12-27 forward refresh finished:
`python3 run_checks.py` PASS 18/18, `python3 doc_check.py` PASS,
`python3 progress_check.py` MATCH, `python3 frozen_manifest.py` MATCH,
`python3 forward_freshness.py` FRESH (record_last 2026-12-24, 0 sessions
behind; exit 0). The refresh transcript `logs/refresh_forward_20261227.log`
ends with `refresh_forward: all checks passed`.

Not checked or not possible: the heavy checks (`--heavy`) were not re-run this
session; quotes remain HTTP 403 (owner decision 5); a longer daily history
needs a paid feed (owner decision 7); `paper_long_history_check.py` is NOT
RUNNABLE at 533 sessions / 22 periods, as intended.

---

## 10. Quick start for the next session (copy-paste checklist)

```bash
date -u; git status --short; git log --oneline -3
python3 run_checks.py
python3 doc_check.py
python3 progress_check.py
python3 frozen_manifest.py
python3 forward_freshness.py
tail -2 logs/refresh_forward_20261227.log   # last refresh transcript
```

1. If you are refreshing the forward record: check `date -u`, then run
   `setsid nohup python3 -u refresh_forward.py --end YYYY-MM-DD > logs/refresh_forward_<date>.log 2>&1 &`
   and poll the log every ~280 s. All 11 checks must pass; `early_close_check`
   must stay CLEAR and `forward_freshness` must say FRESH. Update `HANDOFF.md`
   after every refresh and every commit.
2. Read `docs/OWNER_DECISIONS.md` before touching any threshold, lock, ledger
   or live-scope question; those are the owner's calls.
3. If anything fails, fix only code or parser faults with a labelled
   correction, keep the first-run output, and report in simple English: what
   was checked, what failed, what was fixed, and what was not checked.

Do not: edit old books/caches/logs; drop Block A or B after seeing results;
change thresholds or add filters; weaken a failing check; print the API key;
use plain `git push`; use `pgrep -f`/`pkill -f`; run more than 5 API
requests/minute.

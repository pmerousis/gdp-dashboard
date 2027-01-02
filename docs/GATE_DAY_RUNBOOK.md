# Gate-day runbook

**Written:** 2026-12-22 (documentation only; it changes no rule, threshold, book,
log or ledger). **Binding rules:** `docs/PREREG_GE6.md` §3 (G2 gate), §4 (F3
one-shot test), §5 (kill switch), §7 (session calendar). **State at writing:**
forward data to 2026-12-18; forward book 36 trades / 15 sessions; ≥6% forward
log 13 trades / 9 sessions at −0.497% net; G2 `COLLECTING` (exit 3, 13/40
trades, 9/20 sessions); kill switch not evaluable (13 < 20 trades); F3 NOT
RUNNABLE (guard needs 40 trades / 20 sessions); neither lock file
(`data/g2_gate.txt`, `data/f3_isotonic.txt`) exists.

**Update, 2026-12-26.** Forward data now runs to 2026-12-23; the forward book
holds 38 trades / 16 sessions (last session 2026-12-21), the ≥6% log 13 trades /
9 sessions (last 2026-12-18, −0.497% net). G2 COLLECTING (13/40 trades, 9/20
sessions), kill switch not evaluable, F3 NOT RUNNABLE. Owner decision 1 is
made: no trades after 1 pm on declared early closes; forward rows on a
declared early close from 2026-12-24 onward are dropped by
`forward_cache.py --run`. The paper panel is frozen at 2026-12-18 (533
sessions). Second-era Block A result: REPLICATES; Block B is pulled and
processed (see `docs/SECOND_ERA_PLAN.md` §7). Details in
`docs/FOLLOWUPS.md` §8.12.

**Update, 2026-12-28.** The forward record is refreshed to 2026-12-24 and
`forward_freshness.py` is FRESH (exit 0, 0 sessions behind). The forward book
still holds 38 trades / 16 sessions (last trade session 2026-12-21); the ≥6%
log still holds 13 trades / 9 sessions (last 2026-12-18, −0.497% net). G2
COLLECTING (13/40 trades, 9/20 sessions), kill switch not evaluable, F3 NOT
RUNNABLE. The 2026-12-24 pull added no row to either file (owner decision 1;
`early_close_check.py` CLEAR). Open owner decisions: #2, #3, #4, #5, #7, #8.
Details in `docs/FOLLOWUPS.md` §8.13 and `HANDOFF.md` §2.

**Update, 2026-12-29.** The forward record is refreshed to 2026-12-28 (pulled
2026-12-29) and `forward_freshness.py` is FRESH (exit 0, 0 sessions behind).
The forward book holds 43 trades / 17 sessions (last trade session
2026-12-28; mean gross +0.153%, win 46.5%); the ≥6% log still holds 13 trades
/ 9 sessions (last 2026-12-18, −0.497% net). G2 COLLECTING (13/40 trades,
9/20 sessions), kill switch not evaluable, F3 NOT RUNNABLE. The refresh wrote
6 new forward-book rows (1 on 2026-12-24, 5 on 2026-12-28) and none to the
≥6% log; the decision 1 filter removed the 2026-12-24 row, so the book went
from 38 to 43 trades (`early_close_check.py` CLEAR). Open owner decisions:
#2, #3, #4, #5, #7, #8. Details in `HANDOFF.md` §2.

**Update, 2027-01-01.** The forward record is refreshed to 2026-12-31 (pulled
2026-12-31 for 2026-12-29 and 2026-12-30, and 2027-01-01 for 2026-12-31) and
`forward_freshness.py` is FRESH (exit 0, 0 sessions behind). The forward book
still holds 43 trades / 17 sessions (last trade session 2026-12-28; no fade
trade qualified on 2026-12-29 .. 2026-12-31); the ≥6% log still holds 13
trades / 9 sessions (last 2026-12-18, −0.497% net). G2 COLLECTING (13/40
trades, 9/20 sessions), kill switch not evaluable, F3 NOT RUNNABLE. Every
refresh built one candidate row on 2026-12-24 and the decision 1 filter
removed it (`early_close_check.py` CLEAR). The 2026-12-31 pull was interrupted
twice by the machine going down and resumed cleanly; the fetch is resumable.
Open owner decisions: #2, #3, #4, #5, #7, #8. Details in `HANDOFF.md` §2.

The runbook is the day-by-day procedure for one forward session. The rules are
not changed here, and the runbook does not add a new way to score them.

## 1. Normal day, in order

Run all commands from the repository root.

1. **Refresh the forward record.**
   - Key usable (current state on 2026-12-23: bare key, price bars served):
     `python3 refresh_forward.py --end YYYY-MM-DD`
   - Key missing or link-shaped: `python3 refresh_forward.py --no-fetch`
   - The fetch window always starts 2026-11-25; the end date is exclusive.
   - Without `--end`, the end date is today (UTC) plus one day only when the
     UTC hour is 22 or later, otherwise today. So an in-progress session is
     never pulled. On 2026-12-23 the saved secret is a bare key: `gap_inputs_probe.py`
     run 12 serves 5-minute bars (HTTP 200) and quotes return HTTP 403. A fetch
     rebuilds the record; `--no-fetch` rebuilds from the cache and runs the
     checks only. The preflight never prints the key.
   - This one command does fetch (if requested) → `forward_cache.py --build` →
     `forward_cache.py --run` → `desk_followups.py` → `progress_page.py` →
     11 checks: `corporate_action_audit.py --guard`, `paper_data_check.py`,
     `fwd_log_check.py`, `early_close_check.py`, `panel_date_check.py`,
     `era_cache_audit.py`, `forward_repro_check.py`,
     `gap_breadth_monitor.py`, `progress_check.py`, `ledger_check.py`,
     `forward_freshness.py`.
   - It stops at the first failed step and returns that step's exit code. If
     the fetch preflight fails, it returns 3 and starts nothing.

2. **Run the G2 gate and kill switch.**
   `python3 g2_gate.py`
   It reads `data/ge6_forward_log.csv`, checks net = gross − 2.86 bps, then
   evaluates the §5 kill switch and the §3 gate, in that order. The kill
   switch takes precedence over the gate.

3. **Run the F3 test.**
   `python3 f3_isotonic.py`
   Before the guard (40 trades over 20 sessions) it prints NOT RUNNABLE and
   exits 3. It computes and locks nothing before the guard.

4. **Optional full check suite.** `python3 run_checks.py` runs the 18 fast
   checks (about 60 s). `--only NAME` runs one check; `--list` prints all 21
   (18 fast plus 3 slow: `repro_check.py`, `era_repro_check.py`,
   `gap_inputs_probe_selfcheck.py`). The fast suite does not run the live gate
   or F3; it runs their `--selfcheck` only.

5. **Record.** Report the last session in `data/fade_book_fwd.csv` and
   `data/ge6_forward_log.csv`, the G2 verdict and progress, the kill-switch
   reading, the F3 state, and any failed check with its exit code and log.

## 2. G2 gate, kill switch and F3: decisions and exit codes

| script | state | exit | file written | meaning |
|---|---|---|---|---|
| `g2_gate.py` | PASS | 0 | `data/g2_gate.txt` (locked) | ≥ 40 trades and ≥ 20 sessions, session-clustered 95% interval on net per trade entirely above zero → promote the ≥6% cell to the primary forward book |
| | FAIL or WITHDRAWN | 1 | `data/g2_gate.txt` (locked) | interval entirely below zero, or a §5 kill-switch window fired |
| | input missing | 2 | none | `data/ge6_forward_log.csv` missing |
| | COLLECTING | 3 | `logs/g2_gate_1222.log` only | floor not met, or interval spans zero; nothing locked, no interval computed before the floor |
| | lock exists | 3 | none | a decision is already locked |
| `f3_isotonic.py` | scored PASS | 0 | `data/f3_isotonic.txt` (locked) | both cells' p-values < 0.05 (two-sided 5%) |
| | scored FAIL or INCONCLUSIVE | 1 | `data/f3_isotonic.txt` (locked) | FAIL: either cell interval entirely below zero; INCONCLUSIVE otherwise |
| | input missing | 2 | none | log missing |
| | NOT RUNNABLE or locked | 3 | none | guard not met (fewer than 40 trades or 20 sessions), or `data/f3_isotonic.txt` exists |

- **G2 seed and draws (fixed before the floor):** session-clustered bootstrap,
  sessions resampled with replacement, 10,000 draws, seed 20261222; each draw
  is the mean net per trade over the drawn sessions' trades; 95% interval =
  2.5% and 97.5% percentiles.
- **Kill-switch timing:** the switch is evaluated on every rolling window of
  20 consecutive trades in log order (session, then symbol as in the file),
  and it becomes evaluable at the 20th row of the ≥6% log. It does not need
  the 40/20 gate floor. It is checked on every `g2_gate.py` run, after each
  refresh, before the gate. Trigger: any window with profit factor < 0.8 OR
  mean < −1.0% per trade at the floor cost (net) → WITHDRAWN. It fires once
  and locks `data/g2_gate.txt`.
- **F3 seed and draws:** session-clustered bootstrap, 10,000 draws, seed
  20261202, alpha 0.05; scored once on the ≥6% forward log after the 40/20
  guard, at ≥6% and ≥10% without re-cutting.
- **Do not** compute the G2 interval or the F3 score by hand before the gate
  or guard is met, or with a different seed, draw count, net definition or
  sample; do not filter the log for a gate reading. `early_close_check.py`
  prints a sensitivity without the disclosed 2026-11-27 rows; that is a
  disclosed reading, not the gate and not a filter.

## 3. No second look

- Lock files: `data/g2_gate.txt` (the first G2 PASS, FAIL or WITHDRAWN) and
  `data/f3_isotonic.txt` (the first scored F3 result). A later run of
  `g2_gate.py` or `f3_isotonic.py` exits 3 and does not overwrite the file.
- Do not delete, edit or move a lock file. Do not pass `--overwrite` to get a
  different reading. `--overwrite` exists only for a labelled data correction;
  if a data correction happens, keep the old file and the old output, label
  the correction and say what changed.
- A COLLECTING run writes only `logs/g2_gate_1222.log` and locks nothing. Its
  output is a status, not a result. Do not re-run the bootstrap with another
  seed or more draws to seek a verdict.
- A failed check is not cleared by changing a rule, threshold, seed, book,
  log, rank or ledger. Fix only a code or parser fault, label the fix and keep
  the first-run output; then rerun the same check.
- Every result is reported against the rule as pre-registered, including a
  FAIL, WITHDRAWN or INCONCLUSIVE.

## 4. Declared early close: 2026-12-24

- Declared 1 pm early closes: 2026-11-27 (disclosed inside the forward data),
  **2026-12-24** (Christmas Eve, now inside the forward record) and next
  2027-11-26. 2026-07-03 was a full closure.
- Rule §7: on a declared early close **no new entries for either book**, and
  the session is marked on the panels.
- `early_close_check.py` is the guard and a `refresh_forward.py` step. It exits
  1 (FLAGGED) if a declared early-close date on or after 2026-12-24 holds any
  row in `data/fade_book_fwd.csv` or `data/ge6_forward_log.csv`; it exits 0
  (CLEAR) otherwise. Latest reading (2027-01-01): CLEAR: the record runs through
  2026-12-31 and holds no forward row on any declared early close from
  2026-12-24 onward (each refresh builds one candidate row on 2026-12-24 and
  the decision 1 filter removes it); 2026-11-27 holds 7 forward-book rows and
  2 ≥6% log rows, which are disclosed and never edited.
- The 5-minute tape carries a full 78 bars on the early-close dates, so a bar
  count cannot detect an early close. The exchange calendar in
  `early_close_check.py` is the guard.
- **Owner decision 1 (2026-12-26): no trades after 1 pm on declared early
  closes.** Forward rows on a declared 1 pm early close from 2026-12-24 onward
  are filtered by `forward_cache.py --run` (and by `forward_repro_check.py`).
  If the check still returns FLAGGED on such a date: stop; do not promote, log
  or edit those rows; report the rows.
- A pull through 2026-12-24 still returns the short session's bars. If the
  pipeline writes rows there, `early_close_check.py` returns FLAGGED; stop, do
  not promote those rows, and leave them disclosed pending the owner's
  decision.

## 5. Data stall and missing data

A stall is when the latest session does not reach the stored record. A stall is
not a reason to change a rule or to type data in by hand.

- **In-progress session:** the default fetch end excludes today until the UTC
  hour is 22 or later (the US session is closed). Before that, the newest
  session is absent by design. Do not pass a future `--end`; wait, or run with
  `--no-fetch`, which rebuilds from the cache and checks only.
- **Key missing or link-shaped:** preflight exits 3 and fetches nothing. The
  last good record stays. Use `--no-fetch`. Do not substitute another feed,
  another symbol source or hand-written rows.
- **Key valid, endpoint not entitled:** quotes return HTTP 403 `NOT_AUTHORIZED`
  with the bare key (probe runs 11–12). That is a plan limit, not a key
  failure: T1 stays blocked; price-bar pulls are unaffected.
- **Fetch or a pipeline step fails:** `refresh_forward.py` stops at that step
  and returns its exit code. Do not install a partial session, do not edit
  `data/fade_book_fwd.csv` or `data/ge6_forward_log.csv` by hand, and do not
  run the gate on a half-written book. Rerun the same command when the
  service is back; the pull rewrites each symbol file from 2026-11-25.
- **No ≥6% trade in a session:** that session adds no row to the ≥6% log. A
  ge6 log whose last date is older than the forward book's last date is
  normal. Freshness is checked by mtime: `fwd_log_check.py` exits 1 (STALE) if
  `data/ge6_forward_log.csv` is older than `data/fade_book_fwd.csv`, and 0
  (REBUILT) if not. A STALE log means `desk_followups.py` was not re-run after
  the last pull: rerun the refresh, do not read the gate off stale rows.
- **Missing input to a check or runner:** exit 2. Report it; do not create the
  file by hand.
- **Extra zero-trade or holiday sessions:** if no session traded, no new rows
  appear; the state does not change. The gate progress counter stays where it
  was.

## 6. Exit codes at a glance

| command | 0 | 1 | 2 | 3 |
|---|---|---|---|---|
| `refresh_forward.py` | all steps and checks passed | — (first failing step's code is returned) | — | fetch requested but key missing or link-shaped; nothing fetched |
| `g2_gate.py` | PASS or selfcheck | FAIL, WITHDRAWN or selfcheck fail | log missing | COLLECTING or decision locked |
| `f3_isotonic.py` | scored PASS or selfcheck | scored FAIL or INCONCLUSIVE, or selfcheck fail | log missing | NOT RUNNABLE (guard) or locked |
| `early_close_check.py` | CLEAR | FLAGGED (rows from 2026-12-24 onward) | input missing | — |
| `forward_freshness.py` | FRESH | BEHIND n (lists missing sessions) | input missing | — (exit 4: declared calendar ended; extend it) |
| `fwd_log_check.py` | REBUILT | STALE | input missing | — |
| `panel_date_check.py` | SNAPSHOT | STALE | input missing | — |
| `forward_repro_check.py` | reproduces (43 trades, md5 `0e3fb9be3f80b8593bfdde4edd96e810`, 13 log rows) | differs | rebuild failed | — |
| `progress_check.py` | figures match | stale figure | input or page missing | — |
| `ledger_check.py` | ledger matches prose and sources | mismatch or missing source | — | — |
| `run_checks.py` | all selected checks pass | at least one check failed | script missing or unknown `--only` name | — |

## 7. Files and what must not be touched

- **Locks (one-shot):** `data/g2_gate.txt`, `data/f3_isotonic.txt`.
- **Status outputs (rewritten by checks):** `data/early_close_check.txt`,
  `data/panel_date_check.txt`, `data/gap_breadth_monitor.csv`,
  `data/doc_check.txt`, logs under `logs/`, `reports/progress.html`.
- **Never edited by hand:** `data/fade_book_ext.csv` (rebuild only through the
  `nov_after*.sh` contract), `data/fade_book_oos.csv`,
  `data/fade_book_oos_clean.csv`, `data/fade_book_fwd.csv`,
  `data/ge6_forward_log.csv`, `data/fade_trial_ledger.csv`, old logs and old
  results. The forward book and log are written by `forward_cache.py` and
  `desk_followups.py` only.
- **Scanner and cost code is frozen:** `relative_volume.py`, `orb_pnl.py`,
  `filter_research.py`, `entry_cost.py`, `orb_stop.py`, `gap_band_scan.py`.
- **Ledger edits are the owner's decision;** `ledger_check.py` only checks.

## 8. Day checklist

1. Confirm the date and whether it is a declared early close (2026-12-24 is).
2. Run `python3 refresh_forward.py --no-fetch` (or with a usable key and
   `--end`), and read its exit code.
3. Read the last session and counts of the forward book and ≥6% log.
4. Run `python3 g2_gate.py` and `python3 f3_isotonic.py`; record state and
   exit codes. Do not use `--overwrite`.
5. If any check failed, report it with its log; do not change a rule.
6. If a lock file was just written, say so and quote the verdict and its rule.
7. Report in simple words: what was checked, what failed, what was not
   checked.

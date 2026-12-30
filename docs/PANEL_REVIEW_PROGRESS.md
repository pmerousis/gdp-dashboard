# Panel review — the project progress so far

**Reviewed:** the whole stored record at 2026-12-30, as the progress page presents
it (`reports/progress.html`, built 2026-12-29 18:32 UTC, forward data to
2026-12-28): the in-sample fade book, the older era, the two second-era blocks,
the forward record and its gates, the cost and data checks, the two new null
studies, the open owner decisions and the operating rules.

**Panel:** Head of Research, Strategy, Statistics/Risk, Execution, Operations.
Chair's verdict in §7.
**Status:** paper-trade. This review changes no rule, threshold, book, cache,
log, lock or trial ledger; it reads the stored files and the committed docs.

---

## 0. What was reviewed

This is a review of the desk's progress as a body of evidence, not of a single
study. It asks three questions:

1. **What does the record now establish, and with what grade of evidence?**
2. **Where is the edge, where is it not, and what is still unknown?**
3. **Is the process that produced the record sound enough to trust the next
   step — or is it a machine for producing plausible stories?**

The record in one table (gross = stored `pnl`; net at the 2.86 bps tick floor
and at the 18 bps stress case):

| sample | window | trades / sessions | gross mean | win | net @ 2.86 bps | net @ 18 bps | verdict |
|---|---|---:|---:|---:|---:|---:|---|
| in-sample book | 2026-05-04 .. 2026-11-24 | 344 / 114 | +0.42% | 54.1% | +0.39% | +0.24% | primary sample (fitted) |
| older era (raw) | 2026-01-20 .. 2026-04-30 | 148 / 60 | −0.14% | 52.0% | −0.17% | −0.32% | never fitted on |
| older era (clean) | 2026-01-20 .. 2026-04-30 | 146 / 59 | −0.188% | — | — | — | corporate-action-corrected copy |
| Block A (clean eligible) | 2025-07-01 .. 2026-01-16, 109 sessions | 250 / 109 | +0.489% | 56.0% | +0.461% | +0.309% | **REPLICATES** |
| Block B (clean eligible) | 2025-03-03 .. 2025-06-30, 83 sessions | 180 / 59 | +0.589% | 57.8% | +0.561% | +0.409% | **NO REPLICATION, NO REFUTATION** |
| pooled A+B (information only) | — | 430 / 168 | +0.531% | 56.7% | — | — | REPLICATES, does not replace either label |
| forward record | 2026-11-25 .. 2026-12-28 | 43 / 17 | +0.15% | 46.5% | +0.12% | −0.03% | live, small, not yet a test |

The pre-registered forward question is the **≥6% gap cell**
(`docs/PREREG_GE6.md`): forward log **13 trades / 9 sessions**, gross −0.47%,
net at floor −0.497%; LONG rows 5 trades / 5 sessions at +0.642% net. G2 gate:
COLLECTING (needs 40 trades over 20 sessions, 13/9 now). F3: NOT RUNNABLE (13
trades). T1: BLOCKED (no quotes entitlement). Kill switch: not evaluable (13 <
20 trades). `forward_freshness.py`: FRESH, record pulled to 2026-12-28, 0
sessions behind.

---

## 1. Head of Research — the evidence chain and its grade

**Grade of the record as evidence: the discipline is strong (4.5 / 5); the
result is weak and unfinished (2 / 5).**

What the process gets right:

- **Pre-registration before every run.** Each study or check has a rule written in
  its docstring before the first run, with fixed samples, costs, seeds and
  decision labels. The two new studies (`mluk_pullback_study.py`,
  `ema_bounce_short_study.py`) and the forward gates follow the same rule.
- **The failed work is kept and written down.** Old books, caches, logs, first
  runs and results are never edited. Corrections are labelled and the earlier
  output stays on disk. Examples: the 2026-12-18 forward pull lacked November
  daily volume rows and was rebuilt from one fresh pull (the ≥6% log went from
  6 trades / 3 sessions to 12 / 8, then 13 / 9); the 2026-12-20 nine-name
  daily price-segment fault in `cache_ext`/`cache_fwd` was found by
  `paper_data_check.py`, guarded, and rebuilt into a new `cache_ext_adj`;
  the 2026-12-22 era cache carried corporate actions (BDX, BKNG) and a merge
  boundary (12 names) and was rebuilt into `cache_oos_adj` and a clean era
  book; the two second-era blocks exposed the same AMCR boundary on their first
  session and the clean rebuild removed the rows; the EMA study's first
  "all gap-ups" rows used gaps below 3%, the selector was fixed and the old
  output kept.
- **Verdicts go both ways.** Block A REPLICATES; Block B does not; the older
  era is negative; the Martin Luk long pullback proxy is NEGATIVE; the gap-up
  short into a declining 9/21 EMA is NO ADD; the fade studies and the two
  paper reviews are recorded as nulls rather than re-cut.
- **The record is reproducible.** The in-sample book rebuilds byte for byte
  with the pinned universe (`repro_check.py`, md5 `2a78c243…`); the forward
  book rebuilds at 43 trades, md5 `0e3fb9be3f80b8593bfdde4edd96e810`; the era
  and block books have their own reproduction checks; `frozen_manifest.py` is
  MATCH; the fast suite is 18 checks, 3 heavy, 11 refresh checks.

What the evidence does not reach:

- **The full in-sample book is not proven.** Its interval crosses zero
  (in-sample ≈ [−0.07, +0.90]; pooled 492 trades ≈ [−0.17, +0.67]). The
  positive mean is carried by the tail cells, not by the whole book.
- **It is not a year-round effect.** May–Oct is +0.64% (n=275), the era before
  it is −0.14% (n=148), November is −0.49% (n=69).
- **The short side did not hold out of sample:** +0.37% in the book against
  −0.59% in the era. The long side replicated to the basis point (+0.47%
  against +0.47%).
- **The trial count is large for the years held.** 433 trials across 15
  families on 0.45 years of data; the deflated-Sharpe ceiling is 0.93 yr for
  the book and 2.88 yr pooled, so the observed Sharpe sits inside the
  zero-skill range. This is the single heaviest discount on every in-sample
  claim in the repo.

**Head of Research reading:** the record is honest. It is a well-run search
that has found one narrow, plausible cell (|gap| ≥ 6%) and has not yet earned
the right to call it real. The forward log exists for exactly that reason.

---

## 2. Strategy — where the edge is and where it is not

### 2.1 The gap cells

| |gap| cell | book n / gross | era n / gross | pooled n / gross | forward n / gross |
|---|---:|---:|---:|---:|---:|
| 3–6% | 165 / −0.17% | 78 / −0.14% | 243 / −0.16% | 30 / +0.42% |
| 6–10% | 104 / +0.41% | 49 / +0.27% | 153 / +0.37% | 11 / −0.41% |
| ≥10% | 75 / +1.71% | 21 / −1.09% | 96 / +1.09% | 2 / −0.80% |
| full book | 344 / +0.42% | 148 / −0.14% | 492 / +0.25% | 43 / +0.15% |

- The **3–6% band pays nothing**: negative in the book and in the era, and it is
  what keeps the full-book interval across zero. It is the band the live rule
  trades; the pre-registered question is the ≥6% cell.
- The **≥6% cell** pooled is about +0.65% gross with a clustered 95% interval
  of [+0.04, +1.24] — the lower bound is one bar width from zero.
- The **≥10% tail** is where the in-sample mean lives (+1.71%), but the era is
  negative there (−1.09%, n=21) and the forward cell has 2 trades. Do not lean
  on the tail as if it were replicated.
- **Forward cells warn against an early story:** the 3–6% band is +0.42% (n=30)
  while 6–10% is −0.41% (n=11) and ≥10% is −0.80% (n=2). These samples are too
  small to be evidence, and they are exactly why the pre-registered gates are
  the only allowed reading.

### 2.2 The new nulls

Both mechanical Martin Luk proxies failed on our data: the daily long pullback
is NEGATIVE (6,086 trades, net −0.197% at 18 bps, [−0.357, −0.033]) and the
gap-up short into a declining 9/21 EMA is NO ADD (111 trades, net −0.180%;
105 trades, net −0.631% [−0.931, −0.250]). The panel review of that playbook
stands: the fade is the other side of momentum flow, and a discretionary
momentum playbook does not hand us a mechanical overlay that pays after cost.
Two source playbooks reviewed (Qullamaggie, Martin Luk); neither changed the
book.

### 2.3 What the strategy section would say to a desk asking "what do we trade?"

Nothing live. The full book is the default paper record and is reported in
full; the ≥6% cell is the pre-registered candidate and gates nothing until G2.
Owner decision #8 (trade the full book or only the ≥6% cell) is still open and
belongs to the owner.

---

## 3. Statistics / Risk — what the numbers can carry

- **Sample size.** 344 book trades over 114 sessions is a small sample for a
  strategy whose per-trade edge is near the cost. The older era is 60 sessions
  and negative; Block A 109 sessions and positive; Block B 59 sessions and
  neutral; forward 17 sessions. Pooled A+B (430 trades / 168 sessions) is
  information only and does not replace either label.
- **Clustering.** Trades overlap across symbols and sessions; the session-
  clustered interval is the right ruler and is used throughout. A per-trade
  interval would overstate the precision.
- **Costs are a floor or a stress case, not a measurement.** 2.86 bps is a
  tick floor; 18 bps is the stress case. The book breaks even at ≈42 bps and
  the paper's median spread is 56 bps. The decision was shown invariant across
  2.86–9.65 bps, but T1 (real NBBO spreads) is blocked; quotes return HTTP 403
  (owner decision #5).
- **Entry drag** is +10.65 bps signed ([−1.82, +23.27]) — conditional, and the
  09:40 market fill fails as an entry.
- **Multiplicity.** 433 trials across 15 families on 0.45 years held; MinBTL is
  0.93 yr for the book and 2.88 yr pooled. Every unregistered re-cut would make
  this worse; the new studies are recorded but not counted in N=433 (owner
  decision #4 open).
- **The forward log is the only new evidence left.** 43 trades over 17 sessions
  and 13 ≥6% trades over 9 sessions is not yet a test. G2 needs 40 trades and
  20 sessions; at about 1.4 trades a session that is about 19 more sessions
  (27 more trades and 11 more sessions). The kill switch cannot fire before the
  20th ≥6% trade (owner decision #2 still open on its thresholds).
- **F3 stays one-shot.** The isotonic monotonicity test is fixed in advance,
  seed 20261202, on sessions after 2026-11-24, scored once on the whole forward
  ≥6% log and never re-cut. Running it early, or on a slice, would burn it.
- **Faults in the data are real and were found by checks, not by luck.** The
  nine-name daily price-segment fault in `cache_ext`/`cache_fwd`, the era
  corporate actions and the AMCR boundary in both second-era blocks each moved
  a small number of rows. Old books were not edited; corrected copies and
  labelled rebuilds carry the conclusions. The guard scripts now stay in the
  suites.

**Statistics/Risk reading:** the record is under-powered for any promotion
claim. The one thing that could still change the decision by measurement (T1)
is blocked on a purchase. The one thing that could change it by evidence (the
forward log) needs roughly 19 more sessions.

---

## 4. Execution — measured, assumed, and what the record cannot see

- **Entry.** The book enters at the 09:35 bar close; measured entry VWAP from
  `data/pm_5m_vol` shows a signed entry drag of +10.65 bps
  ([−1.82, +23.27]); the alternative 09:40 fill fails as an entry. The live
  runbook still specifies the 09:35-09:40 window and says T1 needs quotes.
- **Costs.** Round-trip cost is charged at 2.86 bps (floor) and 18 bps
  (stress); a stop fill pays 10 bps extra in the stop studies. Short borrow and
  locate costs are not included in the short overlay studies.
- **Early close.** Owner decision 1 (2026-12-26) is applied: no trades after
  1 pm on declared early closes; forward rows on a declared early close from
  2026-12-24 onward are filtered by `forward_cache.py --run`; the 2026-11-27
  rows are disclosed (7 forward-book rows, 2 ≥6% log rows) and not edited; the
  2026-12-24 session added a row under the refresh that the filter removed
  (`early_close_check.py` CLEAR on 2026-12-29).
- **Universe and price basis.** The S&P 500 list is a live Wikipedia snapshot,
  now pinned for rebuilds (`data/sp500_symbols.csv`); the forward and block
  builds pin it. Split and distribution effects are handled by the clean
  rebuilds for the era and the blocks and by the fault guard for the book
  cache; CRWD 2026-07-02 remains a known 4:1 split artifact in the old book.
- **What cannot be seen.** Real spreads, queue position, intra-bar order (the
  stop-first convention), and borrow availability. `data/nbbo/` is empty;
  quote probes return HTTP 403.

---

## 5. Operations — why the record can be trusted to keep improving

- **One command per day.** `refresh_forward.py` runs fetch → cache → book →
  follow-ups → progress page → 11 checks and stops at the first failure with
  its exit code. `forward_freshness.py` (added 2026-12-27) makes a stale record
  a hard failure; the 2026-12-28 refresh ended FRESH with 0 sessions behind.
- **Checks guard claims, not only data.** `doc_check.py` verifies the README
  forward figures and counts against the stored files (numeric claims 7–15);
  `progress_check.py` verifies the page; `ledger_check.py` verifies the trial
  ledger prose; `frozen_manifest.py` verifies the frozen record.
- **Handoff and docs are current.** `HANDOFF.md` records each refresh and
  commit; `docs/DOWNLOAD_INPUTS.md` records every pull in the project (source,
  window, universe, result, repeat command) so the record can be rebuilt or
  moved; the runbook and owner-decisions pages carry dated updates.
- **The record can move.** `gdp_data.tar.gz` (1008 MB, md5
  `167e38d10ea83daa4d0d92d38ce68c71`) holds the whole `data/` directory; the
  caches are gitignored and re-fetchable from the documented inputs.
- **One operational gap this week:** the refresh scheduled for 22:02 UTC on
  2026-12-29 to pull 2026-12-29 did not run — the VM went down and the
  background job was lost. Nothing in the record changed. The next refresh must
  cover 2026-12-29 (and any later completed session) and end with
  `forward_freshness.py` FRESH; do not read the forward state as current until
  it does.

---

## 6. What the panel would add — and would not

### Added (ranked)

1. **Keep collecting the forward log; promote nothing.** G2 and F3 are the
   only pre-registered decisions left, and both need the sample to grow (about
   19 more sessions for G2 at the current pace). No rule change, no re-cut.
2. **Fix the missed refresh first.** Run the refresh for 2026-12-29 and any
   later completed session as soon as the machine is back, then confirm
   freshness and re-run the fast suite. This is the only open operational item.
3. **Resolve the owner decisions that gate the next step:** #2 kill-switch
   thresholds before the 20th ≥6% trade (13 now); #4 trial ledger after N=433
   before any new study is counted; #5 quotes entitlement, the only measurement
   that can move the decision; #8 live desk scope. #3 (LONG diagnostic count) is
   small but open. #7 (longer daily history) stays blocked on a paid feed.
4. **Keep the two house rules in front of every new study:** pre-register
   before the first run; assert row counts against each selector mask (the EMA
   "all gap-ups" fault).
5. **Leave the two new nulls where they are.** Do not re-cut the MLuk proxies
   on the same sample; a future test of Luk's discretion needs a new rule and
   new data, not a re-run.

### Not added (explicitly rejected)

- **Treating the in-sample +0.42% or the ≥6% pooled +0.65% as a proven edge.**
  The full-book interval crosses zero; the trial count discounts the rest; the
  tail cell is inconsistent across samples.
- **Promoting the ≥6% cell on 13 forward trades or calling the kill switch on
  less than 20.** Both gates are fixed in advance.
- **Sizing, live trading, ledger edits or new studies on the current sample.**
- **Re-running F3 early or on a subset.** It is a one-shot test.

---

## 7. What the panel would say to the desk in one minute

The desk has done the hard part of research correctly: it wrote the rules
before the runs, it kept every failure, it found its own data faults and fixed
them in new files, and it built a forward record that cannot be re-cut. That
is why its negative results — the older era, Block B, both new playbooks, the
doomed papers — can be believed.

What it has not done is earn a live edge. The full book is positive in one
sample and negative in the next; the one cell that survives pooled is the
≥6% gap cell, with a lower interval bound one bar width from zero and a
multiplicity discount that swallows the observed Sharpe. The forward record
is 43 trades; the ≥6% cell is 13 trades at −0.47% gross. Neither is a test
yet.

So: run the missed refresh, keep the forward log running, keep the gates
unchanged, buy the quotes if the owner wants the one measurement that can
change the answer, and settle the ledger policy before counting anything new.
The progress is real, and so is the distance still to travel.

---

## 8. Scorecard

| dimension | score | note |
|---|---:|---|
| Pre-registration and record-keeping | 5 / 5 | rules before runs; labelled corrections; old files kept; reproductions and manifest MATCH |
| In-sample evidence | 2 / 5 | full-book interval crosses zero; 433 trials / 15 families; MinBTL 0.93 yr |
| Out-of-sample evidence (older era) | 2 / 5 | −0.14% gross; short side failed; long side replicated |
| Second-era evidence (Blocks A+B) | 3 / 5 | A REPLICATES, B neutral, pooled +0.531% [+0.199, +0.862]; clean rebuilds; AMCR boundary found |
| Forward evidence | 1 / 5 | 43 trades / 17 sessions; ≥6% log 13 / 9; G2 collecting, F3 not run |
| Cost and execution measurement | 1 / 5 | tick floor and stress case only; entry drag estimated; T1 blocked on quotes |
| Data quality controls | 4 / 5 | fault guard, audits, clean rebuilds, freshness guard; known CRWD artifact |
| Operations and handoff | 4 / 5 | one-command refresh, 11 checks, docs current; one missed refresh (2026-12-29) |
| **Overall as a live strategy** | **1 / 5** | paper only; nothing promoted |
| **Overall as a research process** | **4 / 5** | honest, reproducible, self-correcting; needs the forward sample to finish |

### The gates, at a glance

| gate | rule, fixed in advance | status now |
|---|---|---|
| G2 | ≥40 ≥6% forward trades over ≥20 sessions and clustered 95% interval on net above zero | COLLECTING: 13 trades / 9 sessions |
| F3 | one-shot isotonic test of P&L on \|gap\|, seed 20261202, sessions after 2026-11-24 | NOT RUN; 13 trades / 9 sessions |
| T1 | measure real NBBO spreads | BLOCKED: quotes HTTP 403 |
| Kill switch | rolling 20 ≥6% trades: PF < 0.8 or mean < −1.0% at floor | not evaluable (13 < 20) |

---

## 9. Limits and what was not checked

- This review re-reads the stored outputs and docs; it ran no new study and no
  price pull. The fast and heavy suites (`run_checks.py`, `run_checks.py
  --heavy`) were not re-run for this review; the latest full logs remain
  `logs/run_checks_20261229_final.log` (18/18 PASS) and `doc_check.py` PASS.
- No refresh has been run for 2026-12-29 or 2026-12-30; the forward figures
  here are those of the 2026-12-28 record. `forward_freshness.py` will report
  BEHIND once the declared calendar passes a session the record does not hold.
- Quotes remain HTTP 403 (owner decision #5); T1 cannot be run. A longer daily
  history needs a paid feed (owner decision #7); `paper_long_history_check.py`
  is NOT RUNNABLE at 533 sessions / 22 periods.
- The universe is today's S&P 500 list, pinned for rebuilds; point-in-time index
  membership is not available.
- The forward cells (3–6% n=30, 6–10% n=11, ≥10% n=2) and the LONG diagnostic
  (5 trades / 5 sessions) are quoted as descriptions only; they are too small
  to carry a verdict.

---

## 10. Sources

- Progress page: `reports/progress.html` (built 2026-12-29 18:32 UTC, forward
  data to 2026-12-28); built by `progress_page.py`.
- Stored books and logs: `data/fade_book_ext.csv`, `data/fade_book_oos.csv`,
  `data/fade_book_oos_clean.csv`, `data/fade_book_era2_a_clean.csv`,
  `data/fade_book_era2_b_clean.csv`, `data/fade_book_fwd.csv`,
  `data/ge6_forward_log.csv`, `data/fade_trial_ledger.csv`,
  `data/followups_cells.csv`, `data/forward_freshness.txt`,
  `data/g2_gate.txt` / `data/f3_isotonic.txt` (not present).
- Reports and checks: `data/era2_report_a.txt`, `data/era2_report_b.txt`,
  `data/era2_report_ab.txt`, `data/era2_repro_check_a.txt`,
  `data/era2_repro_check_b.txt`, `data/era_cache_audit.txt`,
  `data/era_clean_rebuild.txt`, `data/era_boundary_pool.txt`,
  `data/era2_cache_audit_a.txt`, `data/era2_cache_audit_b.txt`,
  `data/era2_clean_rebuild_a.txt`, `data/era2_clean_rebuild_b.txt`,
  `data/era2_boundary_pool_a.txt`, `data/era2_boundary_pool_b.txt`,
  `data/early_close_check.txt`, `data/forward_freshness.txt`,
  `data/gap_breadth_monitor.txt`.
- Studies and reviews: `docs/PREREG_GE6.md`, `docs/PREREG_LONG_FORWARD.md`,
  `docs/PANEL_REVIEW_MLUK.md`, `docs/PANEL_REVIEW_QULLAMAGGIE.md`,
  `docs/PREREG_MLUK_PULLBACK.md`, `docs/PREREG_EMA_BOUNCE_SHORT.md`,
  `docs/REVISION.md`, `docs/FOLLOWUPS.md`, `docs/SECOND_ERA_PLAN.md`,
  `docs/GATE_DAY_RUNBOOK.md`, `docs/OWNER_DECISIONS.md`,
  `docs/DOWNLOAD_INPUTS.md`, `HANDOFF.md`.
- Checks: `logs/run_checks_20261229_final.log` (18/18 PASS),
  `logs/refresh_forward_20261229.log` (11/11 refresh checks),
  `logs/forward_freshness_1227.log`; `python3 doc_check.py` PASS.
- Journal papers referenced by the desk: Baltussen, Da, Lammers & Martens
  (2021) intraday momentum; Deflated Sharpe Ratio (`docs/PAPERS.md`).
- Archive for transfer: `gdp_data.tar.gz` (1008 MB, md5
  `167e38d10ea83daa4d0d92d38ce68c71`).

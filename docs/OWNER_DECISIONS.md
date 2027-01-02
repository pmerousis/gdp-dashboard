# Owner decisions and deadlines

**Written:** 2026-12-23 (documentation only; it changes no rule, threshold, book,
forward log, lock or ledger). One page for every open call that belongs to the
owner, with the deadline that makes it urgent. **Updated 2026-12-26:** decision
1 is made (no trades after 1 pm on declared early closes from 2026-12-24; rows
from that date are filtered, 2026-11-27 rows disclosed and not edited). State
at that update: forward data to 2026-12-23; forward book 38 trades / 16
sessions; ≥6% forward log 13 trades / 9 sessions at −0.497% net; LONG rows 5
trades / 5 sessions at +0.642% net; the key is bare and serves 5-minute bars
back to 2025-03-03; quotes return HTTP 403 (no quotes entitlement); trial
ledger N = 433. Block A is done (verdict REPLICATES); Block B is done (verdict
NO REPLICATION, NO REFUTATION); pooled A+B REPLICATES (information only); see
`docs/SECOND_ERA_PLAN.md` §7.

**Updated 2026-12-28:** the forward record is refreshed to 2026-12-24 (pulled
2026-12-27) and `forward_freshness.py` is FRESH (exit 0). Forward data to
2026-12-24; forward book 38 trades / 16 sessions (last trade 2026-12-21);
≥6% forward log 13 trades / 9 sessions at −0.497% net; LONG rows 5 trades /
5 sessions at +0.642% net; quotes still HTTP 403 (no quotes entitlement);
trial ledger N = 433. Open decisions: #2, #3, #4, #5, #7, #8.

**Updated 2026-12-29:** the forward record is refreshed to 2026-12-28 (pulled
2026-12-29) and `forward_freshness.py` is FRESH (exit 0). Forward data to
2026-12-28; forward book 43 trades / 17 sessions (last trade 2026-12-28);
≥6% forward log 13 trades / 9 sessions at −0.497% net; LONG rows 5 trades /
5 sessions at +0.642% net; quotes still HTTP 403 (no quotes entitlement);
trial ledger N = 433. Open decisions: #2, #3, #4, #5, #7, #8.

**Updated 2027-01-01:** the forward record is refreshed through 2026-12-31
(pulled 2026-12-31 and 2027-01-01) and `forward_freshness.py` is FRESH (exit
0, 0 sessions behind). Forward data to 2026-12-31; forward book 43 trades /
17 sessions (last trade 2026-12-28; no fade trade qualified on 2026-12-29 ..
2026-12-31); ≥6% forward log 13 trades / 9 sessions at −0.497% net; LONG rows
5 trades / 5 sessions at +0.642% net; quotes still HTTP 403 (no quotes
entitlement); trial ledger N = 433. G2 COLLECTING (13/40 trades, 9/20
sessions). Open decisions: #2, #3, #4, #5, #7, #8.

The desk does not decide these. Each row gives the default if the owner says
nothing: the pre-registered rule as written.

## 1. Decisions with a date or a sample trigger

| # | decision | deadline | default if silent | where |
|---|---|---|---|---|
| 1 | **Early-close entries — DECIDED 2026-12-26:** no trades after 1 pm on declared early closes. Forward rows on a declared 1 pm early close are not allowed from 2026-12-24 onward; `forward_cache.py --run` drops them and `early_close_check.py` stays the guard. The disclosed 2026-11-27 rows are not edited | done | decided | `docs/PREREG_GE6.md` §7, `docs/GATE_DAY_RUNBOOK.md` §4 |
| 2 | **Kill-switch thresholds:** keep PF < 0.8 or mean < −1.0% net on a rolling 20-trade window, or change before the 20th ≥6% trade | before the ≥6% log reaches 20 trades (13 now, 7 to go) | §5 unchanged; any later change is a new trial | `docs/PREREG_GE6.md` §5, `data/g2_conditional.txt` |
| 3 | **LONG-only diagnostic trial count:** add 1 to the trial ledger for the LONG ≥6% diagnostic or record it as uncounted | before the LONG floor (5/40 trades) or the first lock `data/long_gate.txt` | N = 433 unchanged; the diagnostic locks its own verdict only | `docs/PREREG_LONG_FORWARD.md` §4 |
| 4 | **Trial ledger after N = 433:** make policy P5 (`momentum_universe.py`) binding, and whether the studies run after the ledger closed enter the count | before the next study is counted (no fixed date) | N = 433 unchanged; `ledger_check.py` warns only | `docs/TRIAL_ACCOUNTING_PROPOSAL.md`, `docs/TRIAL_LEDGER_POLICY.md` |

## 2. Decisions that unlock data or scope

| # | decision | cost / effect | default if silent | where |
|---|---|---|---|---|
| 5 | **Quotes entitlement (T1):** buy real NBBO quotes | needed for T1; the key is now bare and works for price bars, but `/v3/quotes` returns HTTP 403 `NOT_AUTHORIZED` | 18 bps stays the stress case; 2.86 bps stays a floor | `docs/REVISION.md` T1, `logs/gap_inputs_probe.log` runs 11–12 |
| 6 | **Older era pull — DONE (both blocks, 2026-12-26/27):** Block A and Block B pulled, audited, cleaned and evaluated | Block A REPLICATES (250 trades, +0.489%); Block B NO REPLICATION, NO REFUTATION (180 trades, +0.589%); pooled A+B REPLICATES (information only, 430 trades, +0.531%) | done | `docs/SECOND_ERA_PLAN.md` |
| 7 | **Longer daily history:** buy a multi-year daily feed for the paper H1/H2 rerun | needs ≥ 120 monthly periods (~2,580 sessions); free plan serves about two years and no fetch can reach it | H1/H2 stay NOT RUNNABLE on 533 sessions / 22 periods | `docs/LONGER_HISTORY_PLAN.md` |
| 8 | **Live desk scope:** trade the full fade book or only the ≥6% cell | changes what the desk does, not the record | both are reported; no live sizing | `reports/progress.html` step 6 |

## 3. Rules that do not change with any of these

- Never edit `data/fade_book_ext.csv`, `data/fade_book_oos.csv`,
  `data/fade_book_oos_clean.csv`, `data/fade_book_fwd.csv`,
  `data/ge6_forward_log.csv`, `data/fade_trial_ledger.csv` or the lock files
  (`data/g2_gate.txt`, `data/f3_isotonic.txt`, `data/long_gate.txt`) by hand.
- A ledger edit is an owner decision; the desk writes the decision into the
  document that names it and commits the change in the same place.
- `data/ge6_forward_log.csv` and `data/fade_book_fwd.csv` are rebuilt only by
  `forward_cache.py` and `desk_followups.py` through `refresh_forward.py`.
- `docs/PREREG_GE6.md` §3, §4 and §5, and `docs/PREREG_LONG_FORWARD.md`, keep
  their seeds, floors and locks unless the owner records a new trial.

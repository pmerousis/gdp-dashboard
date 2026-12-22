# Trial accounting after the 433 ledger: proposal for the owner

**Written:** 2026-12-21.
**Status: proposal only, not binding.** It changes no threshold, book, forward
log or ledger row. `data/fade_trial_ledger.csv` is untouched. It answers
suggestion 7 of the 2026-12-21 follow-up list: the ledger (sum of `variants`
= N from `data/fade_trial_ledger.csv`, last edited 2026-12-20) is still at its
2026-11-28 state, while studies have been run since then. Policy P5 of
`docs/TRIAL_LEDGER_POLICY.md` (whether `momentum_universe.py` enters the count)
is also open and is the owner's call.

## 1. What was run after the ledger closed

| study | date | population | pre-registered? | proposed under P1-P4 |
|---|---|---|---|---|
| `paper_backtests.py` H1 (residual vs conventional reversal) | 2026-12-20 | daily S&P 500 cross-section | yes, docstring | **count 1** |
| `paper_backtests.py` H2 (factor neutrality) | 2026-12-20 | daily S&P 500 cross-section | yes, docstring | **count 1** |
| `paper_backtests.py` H3 (OU screen replication and book effect) | 2026-12-20 | daily S&P 500 cross-section | yes, docstring | **count 1** |
| `paper_backtests.py` H4 (TSI on SPY/QQQ) | 2026-12-20 | SPY and QQQ only | yes, docstring | **count 1** |
| `paper_backtests.py` H5 (fade cross-check) | 2026-12-20 | fade book (descriptive) | yes, docstring | 0 (descriptive, no rule) |
| `paper_robustness.py` A/B (H1/H2 lookback, factor) | 2026-12-20 | daily S&P 500 cross-section | yes, docstring | 0 recommended (same decision rules) |
| `paper_h3_robustness.py` A/B/C (H3 cost, lookback, factor) | 2026-12-21 | daily S&P 500 cross-section | yes, docstring | 0 recommended (same decision rule) |
| `fade_spy_gap_split.py` (short side by SPY gap sign) | 2026-12-21 | fade book + era | yes, docstring | **count 1** (primary; secondaries descriptive) |
| `gap_breadth_p3.py` (P3 breadth sizing test) | 2026-12-21 | fade book | yes, `docs/PAPERS.md` §2.4 | **count 1** |
| `early_close_check.py` (sensitivity without 2026-11-27) | 2026-12-21 | forward book + log | rule already in PREREG_GE6 §7 | 0 (data-rule application) |
| `g2_power.py`, `g2_power_clauses.py`, `g2_kill_options.py` | 2026-12-21 | simulated forward ≥6% log | yes, docstrings | 0 (operating-characteristics of an existing rule) |
| `g2_conditional.py` (conditional from the stored log to the floor) | 2026-12-22 | stored forward ≥6% log + simulated future sessions | yes, docstring | 0 (operating-characteristic of an existing rule) |
| `corporate_action_audit.py`, `fault_exposure_audit.py`, `paper_data_check.py`, `paper_5m_check.py`, `f3_isotonic.py` fix, checks | 2026-12-20/21 | stored data | checks | 0 (data audits and checks) |
| `momentum_universe.py` (Baltussen market-level rule) | 2026-12-05 | SPY and 503 names | yes, `docs/NEXT_THREE.md` §3 | 1, **already policy P5** |

Six new candidate additions come from the 2026-12-20/21 studies (H1-H4 of the
paper engine, the SPY-gap split primary rule, and P3). Policy P5 is the seventh
open question.

## 2. Why the proposed split

- **Count what can change a decision.** The paper-engine H1-H4 are primary
  decision rules on a new population; the SPY-gap split has a pre-registered
  decision rule on the fade population; P3 has a sizing decision rule written
  in `docs/PAPERS.md` before it ran. Each is one evaluation that could change
  a live choice.
- **Do not count robustness of an already-counted rule.** `paper_robustness.py`
  and `paper_h3_robustness.py` rerun the same decision rule with a different
  lookback, factor or cost. They change a robustness label, not the rule. If
  the owner reads P3 strictly ("a new cost convention counts"), the two H1/H2
  alternatives would add 4 and the three H3 alternatives 3; this proposal
  recommends against that because none creates a new decision rule and all
  three H3 alternatives were run only to test whether the H3 ADOPT label
  survived.
- **Audits and simulations are not trials.** The data checks, the corporate
  action and fault-exposure audits, and the G2 power/clause/option simulations
  evaluate no trading rule on market data; they measure a known gate or data
  quality. They add 0.
- **The secondaries stay reported, not counted.** Secondary splits (LONG,
  magnitude bands, boundary-row exclusion in `fade_spy_gap_split.py`; tercile
  tables in P3) are printed, have no verdict, and are not counted.

## 3. What the owner would decide

1. Accept the six candidate additions (paper-engine H1-H4 = 4, SPY-gap split
   primary = 1, P3 = 1), or accept a subset.
2. Decide P5 (`momentum_universe.py` = 1). If both are accepted, the ledger's
   sum would move by 7 (from its current state). Any DSR or MinBTL quoted after
   that must be read from the new ledger file, per P4.
3. If accepted, the edits are mechanical and must be made in one commit:
   append rows to `data/fade_trial_ledger.csv` (family, variants, source naming
   the study file), then run `python3 ledger_check.py` and re-read the prose
   counts.
4. If declined for now, the ledger keeps its current state, and the six studies
   stay recorded here as uncounted; the same question will return at the next
   study.
5. Separately, when the LONG-only forward ≥6% diagnostic pre-registered in
   `docs/PREREG_LONG_FORWARD.md` reaches its floor (40 LONG trades over 20
   sessions; 5 LONG trades / 5 sessions at writing, not scored), decide
   whether it counts as 1. It is not scored yet, so it adds no row here and
   the ledger stays at its current state.

## 4. What this document does not do

- It does not edit `data/fade_trial_ledger.csv`, `docs/REVISION.md`,
  `docs/FOLLOWUPS.md` or any study output.
- It does not decide P5 or any count for the owner; it only names the choices
  and their consequences.
- It does not re-open any pre-registered rule or change a verdict.

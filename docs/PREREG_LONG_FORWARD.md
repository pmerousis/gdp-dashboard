# Pre-registration: LONG-only forward ≥6% diagnostic

**Written:** 2026-12-22, before any LONG-only forward score exists.
**Status: binding as a separate diagnostic.** It does not change G2, F3, the
kill switch or any rule in `docs/PREREG_GE6.md`, the forward log, the forward
book, the era books, the panels or the trial ledger. Nothing is scored yet.

## 1. Why this diagnostic

G2 and F3 score the whole forward ≥6% cell. Every stored sample splits by side,
and the split has been consistent:

| sample (|gap| ≥ 6%) | LONG | SHORT |
|---|---|---|
| in-sample book | 86 trades / 49 sessions, +1.176% gross | 93 trades, +0.748% |
| first era, raw book | 29 / 20, +1.309% | 41, −1.158% |
| first era, clean book | 27 / 18, +1.145% | 41, −1.158% |
| forward ≥6% log (2026-11-25 .. 2026-12-18) | 5 trades / 5 sessions, +0.671% gross (+0.642% net) | 8 / 6, −1.180% gross (−1.208% net) |

All-gap clean era shows the same split: LONG 61 trades at +0.369%, SHORT 85 at
−0.588%. The hypothesis is that the LONG side holds while the SHORT side fails.
This file fixes how a LONG-only forward diagnostic is scored once it has a
sample, so the rule is not chosen after the answer is seen.

## 2. Sample

- Source: `data/ge6_forward_log.csv` (one row per forward ≥6% trade, written by
  `desk_followups.py` from `data/fade_book_fwd.csv`), sessions after
  2026-11-24, in file order; rows with `side == "LONG"`.
- Net per trade: the `net` column (gross minus the 2.86 bps tick-floor cost),
  checked to equal `gross − 2.86 bps` within 1e-3 on every row.
- Declared early closes (`docs/PREREG_GE6.md` §7): a row on a declared 1 pm
  early close is excluded from the primary sample. On 2026-12-22 no LONG ≥6%
  row is on 2026-11-27 (both rows on that date are SHORT) and there are none
  from 2026-12-24 onward. An all-rows sensitivity is printed beside the
  primary and does not set the label.
- **Sample floor: ≥ 40 LONG trades over ≥ 20 sessions.** Counts are stored
  rows after the early-close exclusion. Before the floor the state is
  COLLECTING: print counts only. Do not compute an interim interval, p-value
  or label on a thinner LONG sample.
- Nothing else is excluded or re-cut: no gap band, sector, market-state or
  outlier rule. Existing SHORT rows never enter this sample, and G2's all-side
  sample is not filtered.

At writing the log holds 5 LONG trades over 5 sessions (HPE 2026-11-25 +4.564%
net, NTAP 2026-12-02 −2.858%, VEEV 2026-12-04 +4.630%, VRT 2026-12-07
−2.474%, LEN 2026-12-17 −0.653%); 5/40 trades and 5/20 sessions. At about one
LONG ≥6% trade per session so far, the floor is roughly 35 sessions away; that
is an estimate, not a rule.

## 3. Decision rule (fixed 2026-12-22)

- **PASS:** at the floor, the session-clustered 95% interval on mean net P&L per
  trade lies entirely above zero.
- **FAIL:** the interval lies entirely below zero.
- **COLLECTING:** otherwise, including after the floor when the interval spans
  zero; the gate stays open until a verdict.
- **WITHDRAWN (kill switch):** over every rolling window of 20 consecutive LONG
  trades in log order, profit factor = sum(positive net) / |sum(negative net)|
  (infinite when there is no loss) and mean net. Any window with PF < 0.8 OR
  mean < −1.0% per trade at the floor cost withdraws the diagnostic.
  WITHDRAWN takes precedence over the gate and is evaluable from the 20th LONG
  trade, before the 40/20 floor.
- **Interval method:** resample sessions with replacement, 10,000 draws, seed
  20261222; each draw is the mean net per trade over the drawn sessions'
  trades; 95% interval = the 2.5% and 97.5% sample percentiles. This is the G2
  runner's interval setting (`g2_gate.py`), fixed here before the LONG floor is
  reached.

## 4. Relation to G2, F3 and the ledger

- **No change to G2 or F3.** G2 still scores all forward ≥6% trades, F3 still
  scores the same log once at its guard, and both keep their seeds, floors and
  lock files. The LONG diagnostic is separate and is not used to promote the
  ≥6% cell or the fade, to stop the G2 log, or to change any book.
- **No SHORT rule is added.** The SHORT side stays reported inside G2 and the
  era; it is not given its own diagnostic here.
- **Lock when a runner exists.** The scoring script is not written yet. When it
  is written (a new file, for example `long_gate.py`, with its own
  pre-registered docstring), its first PASS, FAIL or WITHDRAWN must lock to
  `data/long_gate.txt`; later runs must refuse to overwrite it without an
  explicit data-correction flag, the lock is never deleted, and `--overwrite`
  is only for a labelled data correction. COLLECTING runs lock nothing and
  write a status log only. The runner must read only `data/ge6_forward_log.csv`,
  print counts alone before the floor, and must not write `data/g2_gate.txt` or
  `data/f3_isotonic.txt`.
- **Trial accounting.** This is one new diagnostic evaluation. Whether it adds
  1 to the trial count is the owner's decision under
  `docs/TRIAL_ACCOUNTING_PROPOSAL.md` and `docs/TRIAL_LEDGER_POLICY.md`; this
  file edits no ledger row (N = 433 is unchanged). Side and band sensitivities
  printed with the result are descriptive, not separate trials.

## 5. What this document does not do

- It does not compute a LONG-only score, interval, p-value or kill-switch
  reading today; the floor is 5/40 trades and 5/20 sessions.
- It does not edit `data/ge6_forward_log.csv`, `data/fade_book_fwd.csv`,
  `docs/PREREG_GE6.md`, `data/g2_gate.txt`, `data/f3_isotonic.txt`, any old
  book or result, or the trial ledger.
- It does not make the LONG side a live rule or a new forward book.

# Trial-count policy: how a new test enters the 433

**Written:** 2026-12-13.
**Status: proposed, not binding.** It changes no threshold, no book and no
existing result. It becomes binding only if the desk owner says so. Nothing in
`data/fade_trial_ledger.csv`, `docs/REVISION.md` or `docs/FOLLOWUPS.md` was edited.

## Why this document exists

The desk quotes two numbers that depend on a trial count: the deflated Sharpe
(DSR ≈ 0.00 at N = 433) and MinBTL (434 trials, `docs/FOLLOWUPS.md` §7.4). That
count is fixed, but there is no written rule for adding to it. Two things have
already happened because of the gap:

1. `momentum_universe.py` found a null on the paper's own rule and was **kept out**
   of the ledger on purpose, because folding it in after the fact would change the
   multiple-testing accounting without a pre-registered count
   (`docs/NEXT_THREE.md` §3).
2. `adaptive cut selection` was booked in the ledger with a source that pointed at
   a log rather than a study file (`logs/fade_severity_screen.log`). On 2026-12-20
   the row was changed to cite `fade_severity_screen.py` (S7) and
   `fade_band_vs_cut.py`, so its 3 trials now trace to code. The count did not
   change.

Both are honest choices taken one at a time. The risk is that the next study faces
the same choice again, after its result is known, and that the direction of the
choice starts to follow the result.

## The proposed rules

**P1 — Book before you run.** A new trial exists when its decision rule is written
down before the run, in its own file's docstring or in a pre-registration document.
One ledger row per family: `family, variants, source`, where `source` names the
study file or the pre-registration, not a log.

**P2 — The count is fixed at the time of the run.** Adding a family later does not
re-number earlier families. If a family is added after its result is known, it is
booked anyway and marked `post hoc` in the source field, and the DSR is reported at
**both** counts: the pre-registered one and the post-hoc one.

**P3 — What counts as a new trial.** A new decision rule, cell, threshold, exit
variant or cost convention counts. Re-running an existing family on new data,
re-quoting an interval after a bootstrap change, or fixing a mislabelled row does
not.

**P4 — Quote the count from the file.** Any prose that cites N reads it from
`data/fade_trial_ledger.csv` (sum of `variants`) at the time of writing, and says
which ledger state it used. A number copied forward without that check is how 433
will drift.

**P5 — The one open item needs a decision, not a default.** Whether to book
`momentum_universe.py` as 1 trial (making it 434, and changing a published DSR) is
the owner's call. Both answers are defensible; doing nothing leaves the ledger
unable to say why one null is inside the count and another is outside it.

## What this document does not do

- It does not change the 433, the DSR, MinBTL or any interval.
- It does not edit `data/fade_trial_ledger.csv`.
- It does not decide P5. It records that P5 is a decision someone has to make.

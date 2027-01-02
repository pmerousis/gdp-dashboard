# Panel review — every strategy tested, with the heavy re-run of 2026-12-31

**Reviewed:** every strategy, book, overlay, filter and paper test in this record,
re-read and cross-checked on 2026-12-31 after the full check suite (fast and
heavy) was run again and after the forward refresh of the missed 2026-12-29
session. This covers the in-sample fade book, the older era, the two older
5-minute blocks, the forward record and its gates, the fade-rule studies and
variants, the four other books (ORB, top-20 doji, burst, ATR trend), the decline
book, the paper-engine tests, the metric and regime studies, and the two
playbook studies.

**Panel:** Head of Research, Strategy, Statistics/Risk, Execution, Operations.
Chair's verdict in §6.
**Status:** paper-trade. This review changes no rule, threshold, book, cache,
log, lock or trial ledger; it reads the stored files and the committed docs.

---

## 0. What was run again on 2026-12-31

| run | command | result |
|---|---|---|
| heavy suite | `python3 run_checks.py --heavy` (log `logs/run_checks_20261231_heavy.log`, 19:42–19:57 UTC) | **19 of 21 PASS, 2 FAIL** |
| fast + heavy rebuilds | `repro_check.py` (438 s), `era_repro_check.py` (127 s), `gap_inputs_probe_selfcheck.py` (100 s) | **PASS**: the in-sample book rebuilds byte-identical (344 trades, md5 `2a78c24339dcf52e3653b13451e69a7e`); the era book rebuilds byte-identical (148 trades, md5 `1f5198605c071a1a0f34e62bc96045f1`); input probe selfcheck passes |
| forward rebuild | `forward_repro_check.py` inside the suite (31 s) | **REPRODUCES**: forward book byte-identical (43 trades, md5 `0e3fb9be3f80b8593bfdde4edd96e810`), ≥6% log matches it (13 rows) |
| independent numbers | recomputed from the stored books with `fade_common.clustered`, seed 20261128, 10,000 draws (log `logs/panel_audit_20261231.log`) | **every headline figure matched** the stored reports and docs to the printed digit (see §2) |
| forward refresh | `python3 refresh_forward.py` started 19:43 UTC on 2026-12-31 for the missed 2026-12-29, 2026-12-30 and 2026-12-31 sessions (logs `logs/refresh_forward_20261231.log`, `logs/refresh_forward_20270101_2.log`) | **all 11 checks passed**; record pulled to **2026-12-31**, FRESH (0 sessions behind) |

**The two failures, and why they matter:**

1. **`progress_check.py` — STALE.** The page still said the forward record was
   FRESH; the calendar had passed two sessions the record did not hold.
2. **`forward_freshness.py` — BEHIND 2.** Missing sessions: 2026-12-29 and
   2026-12-30.

Both failures are the same fact: the forward record was two sessions stale. The
check suite caught it, as designed. Nothing in the books was wrong; the record
was only out of date.

The refresh closed it. The first pull finished 21:31 UTC on 2026-12-31: 507 of
511 symbols cached (4 without RTH bars: BRK-B, BF-B, KVUE, ^VIX), 0 failed;
record pulled to 2026-12-30; book unchanged at 43 trades / 17 sessions (the
candidate build made 44 rows over 18 sessions and the owner-decision-1 filter
removed 1 row on 2026-12-24, as before); ≥6% log unchanged at 13 rows / 9
sessions; all 11 refresh checks passed. When the 2026-12-31 session completed
at 22:00 UTC the record was 1 session behind again. The pull for 2026-12-31
started at 22:01 UTC, was interrupted twice when the machine went down, resumed
at 09:51 UTC on 2027-01-01 (the pull is resumable: 271 symbols were left to
fetch) and finished at 10:50 UTC: all 11 checks passed, record pulled to
2026-12-31, book unchanged (no fade trade qualified on 2026-12-29 ..
2026-12-31), FRESH, 0 sessions behind. The README forward dates were synced to
2026-12-31 and `doc_check.py` passes. Two further heavy-suite runs were made:
the run after the first pull passed 20 of 21 (only the stale README dates
failed); the final run after the pull to 2026-12-31 is quoted in §7.

What was **not** run again: the individual study scripts. They are frozen
outputs; re-running them would overwrite stored results, which the house rule
forbids. Their stored outputs and reports were read and their headline numbers
were re-derived from the stored books where the code allows it. No price pull
was made except the forward refresh. Quotes are still HTTP 403, so T1 was not
run.

---

## 1. Every strategy tested — the results

Verdict style follows the pre-registered labels in the files. "Gross" is the
stored `pnl`; nets are at the 2.86 bps tick floor and the 18 bps stress case
unless the study names its own cost.

### 1.1 The gap fade — one family, six samples

| sample | window | trades / sessions | gross mean | win | net @ 2.86 bps | net @ 18 bps | verdict |
|---|---|---:|---:|---:|---:|---:|---|
| in-sample book | 2026-05-04 .. 2026-11-24 | 344 / 114 | +0.416% [−0.078, +0.902] | 54.1% | +0.387% | +0.236% | primary sample (fitted) |
| older era (raw) | 2026-01-20 .. 2026-04-30 | 148 / 60 | −0.138% [−0.864, +0.658] | 52.0% | −0.167% | −0.318% | never fitted on |
| older era (clean) | 2026-01-20 .. 2026-04-30 | 146 / 59 | −0.188% [−0.912, +0.603] | 51.4% | −0.217% | −0.368% | corporate-action-corrected copy |
| Block A (clean eligible) | 2025-07-01 .. 2026-01-16, 109 sessions | 250 / 109 | +0.489% [+0.132, +0.845] | 56.0% | +0.461% | +0.309% | **REPLICATES** |
| Block B (clean eligible) | 2025-03-03 .. 2025-06-30, 83 sessions | 180 / 59 | +0.589% [−0.028, +1.190] | 57.8% | +0.561% | +0.409% | **NO REPLICATION, NO REFUTATION** |
| pooled A+B (information only) | — | 430 / 168 | +0.531% [+0.199, +0.862] | 56.7% | — | — | REPLICATES, does not replace either label |
| forward record | 2026-11-25 .. 2026-12-28 (pulled to 2026-12-31) | 43 / 17 | +0.153% [−1.207, +1.507] | 46.5% | +0.125% | −0.027% | live, small, not yet a test |

The in-sample book and the older era are different samples, not duplicates:
zero overlapping sessions, zero duplicated (session, symbol) rows in any book.
The forward book starts the session after the book ends. Pooled book + era
(clean) is 490 trades, +0.236% [−0.181, +0.654]; pooled book + era (raw) is 492
trades, +0.249% [−0.169, +0.668]. Both include zero.

### 1.2 The gap cells and the sides

| \|gap\| cell | book n / gross | era raw n / gross | forward n / gross |
|---|---:|---:|---:|
| 3–6% | 165 / −0.17% | 78 / −0.15% | 30 / +0.42% |
| 6–10% | 104 / +0.41% | 49 / +0.27% | 11 / −0.41% |
| ≥10% | 75 / +1.71% | 21 / −1.09% | 2 / −0.80% |
| full book | 344 / +0.416% | 148 / −0.138% | 43 / +0.153% |

**The ≥6% cell is the only candidate, and its out-of-sample record is mixed.**
This is the single most important table in this review, and the one the earlier
progress panel did not draw in full:

| ≥6% sample | n / sessions | gross mean | 95% CI (gross) |
|---|---:|---:|---|
| in-sample book | 179 / 86 | +0.954% | [+0.284, +1.629] |
| older era (raw) | 70 / 38 | −0.136% | [−1.248, +1.060] |
| older era (clean) | 68 / 36 | −0.244% | [−1.361, +0.977] |
| Block A (clean eligible) | 94 / 62 | +0.411% | [−0.153, +0.986] |
| Block B (clean eligible) | 76 / 35 | +1.096% | [+0.089, +2.115] |
| book + era (raw), the "pooled ≥6%" headline | 249 / 124 | +0.648% | [+0.044, +1.240] |
| **out-of-sample only: era clean + A + B** | **238 / 133** | **+0.442%** | **[−0.102, +0.994]** |
| out-of-sample incl. forward | 251 / 142 | +0.395% | [−0.113, +0.911] |
| forward ≥6% log | 13 / 9 | −0.468% gross; −0.497% net at floor | [−3.422, +2.033] gross |

Read plainly: the "+0.65% [+0.04, +1.24]" pooled ≥6% cell is the in-sample book
plus the older era, and both its sign and its interval are carried by the
in-sample book. On the three samples that were never fitted on, the ≥6% cell is
positive on average but its pooled interval includes zero, because the older
era's ≥6% cell is negative. The ≥6% cell has **not** replicated cleanly out of
sample; it is a candidate still on trial, not an established edge.

**Sides (gross):**

| sample | LONG n / mean / CI | SHORT n / mean / CI |
|---|---|---|
| book | 167 / +0.467% [−0.177, +1.058] | 177 / +0.367% [−0.374, +1.130] |
| era raw | 63 / +0.469% [−0.704, +1.726] | 85 / −0.588% [−1.404, +0.276] |
| Block A | 99 / +0.564% [−0.176, +1.240] | 151 / +0.441% [−0.036, +0.910] |
| Block B | 85 / +0.310% [−0.554, +1.223] | 95 / +0.839% [−0.071, +1.735] |
| forward | 19 / +1.333% [+0.206, +2.555] | 24 / −0.780% [−2.474, +1.355] |

The SHORT side changed sign between the book and the era, and is negative again
in the forward record. The LONG side is positive in every sample; its pooled
out-of-sample mean is +0.427% [−0.112, +0.961] on 245 trades (era clean + A + B)
and +0.492% [−0.002, +1.000] with the forward record added. No interval clears
zero. The pre-registered LONG-only forward ≥6% diagnostic is COLLECTING: 5
LONG trades / 5 sessions, +0.642% net (needs 40 trades / 20 sessions).

### 1.3 Fade-rule studies, variants, filters and overlays

| family | what was tested | result (stored output) | verdict |
|---|---|---|---|
| entries A/B/C | 09:35 close (book), 09:40 close, stop through the opening range | A +0.21%, B +0.06% (B−A −0.15pp), C +0.20% on 264 of 312; C−A −0.67pp | B fails as an entry; C's selection is a path condition, not a 09:35 filter (`LOGIC_AND_FINDINGS.md` §4.8–4.9) |
| variants A–J | 7 live-session variants (close 09:35, OCO stops, direction stop + doji, VWAP exit/stop variants) | 100-trade discovery sample: A +0.66%, C +1.34%, H −0.18%, J +1.37% | discovery only; superseded by the 344-trade book, no verdict |
| exit clocks | 10:00, 11:00, 12:00, 14:00 vs close | 10:00 −0.02pp, 11:00 −0.12, 12:00 −0.19, 14:00 −0.14 vs hold | **close stays** |
| profit targets | +1.0/+1.5/+2.0% close, +2.0% 10:00, trailing 1.0× range | every target loses to holding (−0.04 to −0.33pp) | **targets lose** |
| gap-fill targets | exit at prior close (100%) or 50% of gap | +0.21% / +0.22% vs hold +0.21%; 50% improves shape only | **no edge; the book is not a gap-fill book** |
| opening-range stops | 1.0× range, 1.5× range | +0.19% / +0.19% vs +0.21% hold; fires 84 / 43 | **flat; keep as drawdown insurance only** |
| ADR stops | 0.5 / 0.75 / 1.0 / 1.5× ADR14 | +0.07 / +0.27 / +0.24 / +0.20%; 0.5× costs −43.9pp | **flat; never tighter than ~0.75× ADR** |
| entry fills | 09:35–09:40 VWAP, next-bar open, limit fills | signed entry drag +10.65 bps [−1.82, +23.27]; 09:40 open fails | **CONDITIONAL** (T2); marketable limit is the live requirement |
| VWAP exit/stop variants | 1-minute VWAP entry and VWAP-band exits | drag 1m vs 5m −0.02pp [−0.05, +0.02]; variant H loses | no change |
| pre-market overlay | pm volume, rvol, share, dollar, trades, at-edge | all ≈0 (best cell an artefact); 55-trade "drop busiest third" did not replicate | **discard** |
| burst overlay | 10 burst features on the fade book | no feature beyond an absolute rank correlation of 0.24; no cell clears zero | **discard** |
| index kill-switch | 8 SPY/index settings | best +0.086%/trade, 90% CI [−0.018, +0.277], missed 2026-10-28 | **disaster brake only** |
| SPY gap split | SHORT side on SPY gap-up vs gap-down sessions | NOT SUPPORTED (pooled CI includes zero; direction holds in book and era) | **NOT SUPPORTED** |
| RVOL top-20 screen | ranks 21–40, 41–80, 81+ vs the book | +0.129% / −0.146% / −0.198%; paired +0.373pp [−0.652, +1.312] | **INCONCLUSIVE** |
| gap floor | 3 / 5 / 8 / 12% floors; 5% holdout | 5% +0.53% vs 3% +0.21%; 5% beat 3% in 93% of splits and both halves | not separable from the cut mining; **cut level not identifiable** |
| cut policies R0–R3, ≥12%, severity bands | 8 rules, 9-cut ladder, 10 bands | ≥6% only cell with multiplicity evidence; ≥10% and ≥12% fail adjusted tests; 6–10% band pays nothing | **6% region kept; no tighter cut** |
| adaptive cut | pick the cut from history | adaptive +1.861% vs fixed 10% +2.025% | **discard** |
| subset combinations | 345 combinations on the old 21-session sample | best cell ADX<20 +0.88%; regime is the only real variable | provenance only; no live filter |
| return-edge study | enter on return to the range edge (e ≥ 0.2/0.3, delta, 10:00) | primary e≥0.2 +0.27% [−0.49, +1.02], t=+0.71; 4 tests, absolute t bar 2.50 | **fail** |
| airlock | 09:30→09:35 leg vs our 09:35→close leg | airlock +2.243% vs rest +0.416%; aggregate reversal share 84.4% [71.2, 103.6], median trade 43.2% | **descriptive: AUCTION-ONLY IN AGGREGATE** |
| P1 / P2 (paper 1) | last-30-min leg; exit 15:30 on index-opposed day | P1 INCONCLUSIVE (+0.069pp, CI includes zero); P2 REJECTED (sign opposite to paper) | no rule change |
| P3 / P3 monitor | breadth terciles as a sizing rule; 60-session decay monitor | NO SIZING RULE (rho +0.058); monitor series PASS, no trigger | **no sizing rule** |

Study vintage note: the exit, target, stop, entry, VWAP and severity studies
were run on the 312-trade / 106-session book (to 2026-11-11) or the 326-trade /
110-session book (to 2026-11-18 or 11-24), not on the 344-trade / 114-session
book that exists today. Their samples are labelled in their outputs; read their
counts as the older slice, not as the current book.

### 1.4 The four other books and the decline study

| book | window | trades / sessions | net mean | total on $10k/trade | verdict |
|---|---|---:|---:|---:|---|
| ORB — opening-range momentum (bias stop) | 2026-05-04 .. 2026-11-24 | 2,075 / 143 | −0.061% | −$12,631 | **DROP / null** |
| top-20 doji — bias stop, Nov 2026 | 17 sessions | 200 / 17 | −0.065% | −$1,305 | **DROP / null** |
| momentum burst — young TI65 + 4%, hold 5, stop 5% | 2026-05-04 .. 2026-11-24 | 390 / 104 | +0.015% | +$588 | **NULL** (CI [−1.15, +1.32] gross; kill switch fired; loses near 30 bps) |
| ATR trend — p6 × 1.5, close entry/exit | 2026-05-04 .. 2026-11-24 | 2,906 / 141 | −0.518% | −$150,614 | **SCRAP as a standalone book / null** (clean rebuild 2,915 / −0.488% / −$142,213) |
| decline / reversal (Fehle & Zdorovtsov) | 2024-11-04 .. 2026-11-24, daily | 808 events / 270 days | +0.39% [−1.12, +2.06] | — | **gate FAIL** (CI includes zero); top dollar-volume quartile +1.85% [+0.33, +3.42] is in-sample and descriptive only |

The daily-panel totals match the README exactly: fade 344 / +0.236% / +$8,114,
ORB 2,075 / −0.061% / −$12,631, top-20 doji 200 / −0.065% / −$1,305, burst 390 /
+0.015% / +$588.

### 1.5 Paper and playbook tests (new populations, not the fade book)

| test | population | result | verdict |
|---|---|---|---|
| Paper engine H1 — residual vs conventional reversal | daily panel, 22 monthly periods | residual −0.319% vs conventional −0.298%, diff −0.021% [−1.341, +1.235] | **NOT SUPPORTED** |
| Paper engine H2 — factor neutrality | daily panel | mean absolute net beta 0.245 vs 0.370; vol 12.24% vs 16.36%; residual minus conventional +1.065% [+0.437, +1.731] | **NOT SUPPORTED** as a return rule; the risk direction holds and robustness is PASS on risk |
| Paper engine H3 — OU screen | daily panel, weekly 5/5 | screened −0.156% vs unscreened −0.176%, paired CI [+0.001, +0.040] | **ADOPT SCREEN** at first run; **NOT ROBUST** on re-test (survives floor cost only; losing in all three alternatives) |
| Paper engine H4 — TSI on SPY/QQQ | SPY, QQQ | below buy-and-hold | **NOT SUPPORTED** |
| Paper engine H5 — fade cross-check | fade book | descriptive only | no verdict |
| H1/H2 robustness | 120-session lookback, equal weight | H2 risk PASS in both; H1 label CHANGED (CI includes zero; residual net still negative) | no promotion |
| Baltussen et al. (2021) rule — daily SPY intraday momentum | SPY, 503 names, 142 sessions | b1 on r_first −0.0115, Newey-West t −0.23; rule net −0.182% loses before cost | **NO REPLICATION** |
| Martin Luk long pullback — daily proxy | 503 names + SPY, 533 sessions, 2024-11-04 .. 2026-12-18 | 7,607 signals, 6,086 trades, net −0.197% [−0.357, −0.033], win 24.3%, PF 0.83 | **NEGATIVE** (in-sample) |
| Martin Luk gap-up short into declining 9/21 EMA | 501 names, 143 sessions | 9 EMA 111 trades net −0.180% [−0.604, +0.436]; 21 EMA 105 trades −0.631% [−0.931, −0.250]; combined book lowers dollars | **NO ADD** (in-sample) |

Source playbooks Qullamaggie and Martin Luk were reviewed as priors only; both
are 1/5 as evidence and neither changed a rule.

### 1.6 Forward gates and operating rules (as of 2027-01-01)

| gate | rule, fixed in advance | status |
|---|---|---|
| G2 | ≥40 ≥6% forward trades over ≥20 sessions and clustered 95% interval on net above zero | COLLECTING: 13 trades / 9 sessions (needs 40 / 20) |
| F3 | one-shot isotonic test of P&L on \|gap\|, seed 20261202, sessions after 2026-11-24 | NOT RUNNABLE: 13 trades / 9 sessions; not run |
| LONG diagnostic | ≥40 LONG ≥6% forward trades / ≥20 sessions, same interval rule | COLLECTING: 5 LONG trades / 5 sessions, +0.642% net |
| kill switch | rolling 20 ≥6% trades: PF < 0.8 or mean < −1.0% net at floor | not evaluable (13 < 20 trades) |
| T1 | measure real NBBO spreads | **BLOCKED**: quotes return HTTP 403 (owner decision #5) |
| freshness | record holds the latest completed declared session | **FRESH**: pulled to 2026-12-31, 0 sessions behind |

The record was pulled to 2026-12-31 with no new fade trade: candidates were built
for 2026-12-29 .. 2026-12-31 and none qualified. The ≥6% log holds 13 trades / 9
sessions, last 2026-12-18; two of those rows are the disclosed 2026-11-27 rows.

---

## 2. What matched on re-run

Every headline number was recomputed from the stored books with the code's own
`fade_common.clustered` (seed 20261128, 10,000 draws, sessions resampled):

- book 344 / 114, +0.416% [−0.078, +0.902]; era raw 148 / 60, −0.138% [−0.864,
  +0.658]; era clean 146 / 59, −0.188% [−0.912, +0.603];
- Block A clean eligible 250 / 109, +0.489% [+0.132, +0.845]; Block B 180 / 59,
  +0.589% [−0.028, +1.190]; pooled A+B 430 / 168, +0.531% [+0.199, +0.862];
- ≥6%: book 179, +0.954%; era raw 70, −0.136%; book+era 249, +0.648% [+0.044,
  +1.240]; forward 13, −0.468% gross;
- book + era 492, +0.249% [−0.169, +0.668]; book + era clean 490, +0.236%
  [−0.181, +0.654];
- win rates, side splits, gap-band counts and the daily-panel totals all match
  the stored reports and the README.

Reproductions: the in-sample book rebuilds byte-identical (344 trades, md5
`2a78c24339dcf52e3653b13451e69a7e`), the era book byte-identical (148 trades,
md5 `1f5198605c071a1a0f34e62bc96045f1`), the forward book byte-identical
(43 trades, md5 `0e3fb9be3f80b8593bfdde4edd96e810`, 13 log rows), the frozen
manifest is MATCH, and the trial ledger holds
15 families summing to N = 433.

---

## 3. Blind spots and mistakes found

1. **The forward record was two sessions behind.** The heavy suite failed
   `forward_freshness` (BEHIND 2: missing 2026-12-29, 2026-12-30) and
   `progress_check` (STALE). The earlier progress panel named the missed
   2026-12-29 refresh; the record had also not been refreshed since. The
   refresh runs of 2026-12-31 and 2027-01-01 closed it: record pulled to
   2026-12-31, 0 sessions behind, FRESH. The pull for 2026-12-31 was interrupted
   twice by the machine going down and resumed cleanly; the pull is resumable.

2. **HANDOFF had the wrong start date for the in-sample book.** It said
   `2024-11-04..2026-11-24`; the book starts **2026-05-04**. (`2024-11-04` is
   the start of the daily cache, not of the 5-minute book.) No check caught it
   because `doc_check.py` verifies the README claims, not HANDOFF. Fixed in
   HANDOFF on 2026-12-31 (doc only).

3. **The "pooled ≥6% +0.65% [+0.04, +1.24]" headline includes the in-sample
   book.** Pooled out-of-sample only (era clean + Block A + Block B), the ≥6%
   cell is +0.442% [−0.102, +0.994] on 238 trades; the older era's ≥6% cell is
   negative (−0.244%). The candidate cell is weaker out of sample than the
   pooled sentence suggests. No verdict changes; this is a reading the earlier
   panel did not state.

4. **Two study vintages live side by side.** The exit, target, stop, entry,
   VWAP and severity studies are computed on the 312-trade (to 2026-11-11) or
   326-trade slice, not the 344-trade / 114-session book. Their counts
   (e.g. ≥6% n=165 in the ladder vs 179 now) are the older slice. The outputs
   label their samples, but any comparison across the inventory must carry
   the vintage with the number.

5. **The trial count is lower than the number of tests run.** The ledger holds
   N = 433 across 15 families; after it closed the desk ran the paper engine
   H1–H4, the SPY-gap split, P3, the Baltussen rule, the two Martin Luk studies
   and pre-registered the LONG ≥6% diagnostic — none counted yet (owner
   decisions #3 and #4). `ledger_check.py` passes because it checks the
   published N = 433; it cannot see uncounted trials. Every in-sample claim in
   this review carries the 433 discount, which understates the real search.

6. **The LONG side is the only consistent direction, and it is not the tested
   one.** LONG is positive in all five samples (book, era, A, B, forward) with
   pooled out-of-sample +0.427% [−0.112, +0.961]; SHORT flips sign by sample.
   The only pre-registered forward question on LONG is the ≥6% LONG diagnostic
   (5 LONG trades / 5 sessions, +0.642% net). Observation only, not a new rule.

7. **The forward ≥6% log is negative, and two disclosed 2026-11-27 rows carry
   it.** All 13 rows: net −0.497%; excluding the two disclosed 2026-11-27 rows:
   11 trades / 8 sessions, +0.583% net (gross +0.611%). The gate reads the full
   log (owner decision 1 leaves the disclosed rows in place); the sensitivity
   is printed beside it and is not the pre-registered reading.

8. **Known data limits remain unchanged and are not re-litigated here:** the
   CRWD 2026-07-02 4:1 split row in the old book, the nine-name daily fault and
   its two boundary rows in the book, the era's two exposed corporate-action rows
   (kept in the raw era, removed only in the clean copy), the AMCR boundary in
   both second-era blocks (removed in the clean copies), the current-S&P-500
   universe (survivorship), no short-borrow cost, no intra-bar ordering, and
   T1 blocked on quotes. The checks that guard them all passed.

9. **Sizing and portfolio rules are not modelled** (5-open limit, per-sector
   caps, ADV participation), so dollar totals are per-trade sums, not an equity
   curve.

---

## 4. Panel judgement by strategy

| strategy | evidence grade | verdict | what would change it |
|---|---|---|---|
| Gap fade, full book (3% floor) | positive in-sample and in the older blocks; negative in the older era; small forward record; CI includes zero on every pool and under the 433-trial discount | **KEEP AS PAPER RECORD — NOT PROVEN** | forward sample; T1 quotes |
| Gap fade, ≥6% cell | in-sample +0.954%; OOS pool +0.442% [−0.102, +0.994]; forward log 13 trades, −0.497% net | **CANDIDATE ON TRIAL** | G2 gate at 40 trades / 20 sessions; F3 one-shot |
| Gap fade, LONG side | positive in all five samples, no interval clears zero | **DESCRIPTIVE ONLY** | LONG diagnostic at 40 trades / 20 sessions |
| Exit at close | beats or ties every clock exit and every target | **KEEP** | — |
| Stops | flat in range and ADR units; tail insurance only | **KEEP AS INSURANCE** | — |
| Entries A/B/C, limit fills | 09:35 print is the rule; 09:40 fails; limit is the live requirement | **KEEP RULE; EXECUTION OPEN (T2)** | T1 quotes |
| Pre-market, burst overlay, index kill-switch | no cell clears zero; kill-switch adds nothing | **DISCARD (brake only)** | — |
| RVOL screen, gap floors, cuts | screen inconclusive; cut level not identifiable | **NO RULE CHANGE** | — |
| Return-edge entry, VWAP variants | fail | **DISCARD** | — |
| ORB book | negative after cost | **DROP** | — |
| Top-20 doji book | negative after cost | **DROP** | — |
| Momentum burst book | null, kill switch fired | **NULL** | — |
| ATR trend book | negative, kill switch fired | **SCRAP** | — |
| Decline / reversal book | gate FAIL in-sample; top-volume quartile descriptive | **NULL** | — |
| Paper engine H1, H2, H4 | not supported | **NULL** | — |
| Paper engine H3 (OU screen) | adopt at first run, NOT ROBUST on re-test, losing book | **NULL** | — |
| Baltussen intraday-momentum rule | NO REPLICATION | **NULL** | — |
| Martin Luk long pullback | NEGATIVE | **NULL** | — |
| Martin Luk EMA-bounce short | NO ADD | **NULL** | — |
| P1, P2, P3 sizing | inconclusive / rejected / no sizing rule | **NO RULE** | — |
| T1 quotes | blocked | **OPEN (owner #5)** | purchase |

### Scorecard

| dimension | score | note |
|---|---:|---|
| Pre-registration and record-keeping | 5 / 5 | rules before runs; labelled corrections; old files kept; three reproductions pass |
| In-sample evidence | 2 / 5 | full-book CI includes zero; 433 trials / 15 families; MinBTL 0.93 yr |
| Out-of-sample evidence | 3 / 5 | era −0.14%, Block A REPLICATES, Block B neutral; pooled OOS +0.349% [+0.033, +0.671]; ≥6% OOS CI includes zero |
| Forward evidence | 1 / 5 | 43 trades / 17 sessions; ≥6% log 13 / 9; G2 collecting, F3 not run |
| Cost and execution | 1 / 5 | tick floor and stress only; T1 blocked on quotes |
| Data quality controls | 4 / 5 | guards, audits, clean rebuilds, freshness guard; known CRWD artifact |
| Operations and handoff | 4 / 5 | one-command refresh, 21 checks; the record went two sessions stale (and one more while the machine was down) before the suite and the refresh caught it |
| **Overall as a live strategy** | **1 / 5** | paper only; nothing promoted |
| **Overall as a research process** | **4 / 5** | honest, reproducible, self-correcting; the suite caught the stale record |

---

## 5. What the panel would add — and would not

### Added (ranked)

1. **Keep the gates unchanged and keep collecting.** G2 and F3 are the only
   pre-registered forward decisions left. No re-cut, no new rule on the current
   samples.
2. **Run the refresh on time.** The suite caught a two-session stale record;
   a missed refresh costs two hours of catch-up and makes the page STALE.
3. **Resolve the owner decisions that gate the next step:** #2 kill-switch
   thresholds before the 20th ≥6% trade; #4 trial ledger after N = 433 before
   any new study is counted; #5 quotes (the only measurement that can move the
   decision); #8 live desk scope; #7 longer daily history stays blocked.
4. **Quote out-of-sample ≥6% with the OOS-only interval**, not only the
   book+era pooled one; and quote the study vintage beside any older-slice figure.
5. **Keep doc claims guarded where they live.** HANDOFF had a wrong date that no
   check sees; if HANDOFF is to be trusted like the README, give it the same
   kind of check.

### Not added (explicitly rejected)

- Promoting the ≥6% cell or the LONG side on current evidence; calling the
  kill switch before 20 trades; running F3 early or on a slice.
- Re-cutting the nulls (ORB, doji, burst, ATR, decline, H3, H1/H2/H4, Luk,
  Baltussen) on the same samples.
- Sizing, live trading, or editing the ledger without the owner.

---

## 6. What the panel would say to the desk in one minute

The heavy re-run did its job. Every stored book rebuilt byte for byte, every
headline number re-derived, the manifest matched — and the suite caught the
one thing that was wrong: the forward record was two sessions stale, and the
refresh then pulled it through 2026-12-31. The book did not change — no fade
trade qualified on 2026-12-29 .. 2026-12-31 — and the record now ends FRESH, 0
sessions behind.

On the strategies themselves the answer has not changed and is now clearer.
The gap fade is the only family with a positive record, and only above a 6%
gap; but the out-of-sample ≥6% cell is positive on average with an interval
that includes zero, and the ≥10% tail that carries the in-sample mean is
negative in the older era. The LONG side is the steadiest piece and it is not
yet the pre-registered question. Everything else tested — ORB, doji, burst,
ATR trend, decline, the paper rules, the two playbooks — is a null, and the
record says so plainly. Keep the gates, keep the forward log running, buy the
quotes if the owner wants the one measurement that can change the answer, and
settle the ledger count before anything new is counted.

---

## 7. Limits and what was not checked

- The heavy suite was first run on the record as it stood before the forward
  refresh; its two failures were the stale-record checks. A second run after the
  first pull passed 20 of 21 (only the README forward dates were stale, as
  expected). The final heavy run, after the pull to 2026-12-31 and the README
  sync, is in `logs/run_checks_20270101_heavy_final.log`: started 10:52 UTC and
  finished 11:05 UTC on 2027-01-01, **all 21 checks passed** (18 fast, 3 heavy:
  `repro_check.py` 477.9 s REPRODUCES, `era_repro_check.py` 151.5 s REPRODUCES,
  `gap_inputs_probe_selfcheck.py` 100.6 s PASS), with `doc_check.py` PASS,
  `progress_check.py` MATCH and `forward_freshness.py` FRESH (pulled to
  2026-12-31, 0 sessions behind).
- The individual studies were not re-run (frozen outputs); their numbers were
  read from stored reports, and cross-book figures were recomputed from the
  stored books. Quoted numbers from study reports that the recomputation did
  not cover (variants, targets, stops, H-series, playbooks) are as published.
- Quotes remain HTTP 403 (owner #5); T1 cannot be run. A longer daily history
  needs a paid feed (owner #7).
- The out-of-sample pools in §1.2 and §1.3 are descriptive sums across disjoint
  samples; they are not a new pre-registered verdict and carry no label.
- The forward cells and the LONG diagnostic are quoted as descriptions; they
  are too small to carry a verdict.

---

## 8. Sources

- Re-run logs: `logs/run_checks_20261231_heavy.log` (heavy suite, 21 checks),
  `logs/panel_audit_20261231.log` (independent recomputation),
  `logs/refresh_forward_20261231.log` and `logs/chain_after_refresh_20261231.log`
  (refresh and follow-up), `logs/refresh_forward_20270101_2.log` (final pull to
  2026-12-31), `logs/run_checks_20270101_heavy_final.log` (final heavy run)
- Books: `data/fade_book_ext.csv`, `data/fade_book_oos.csv`,
  `data/fade_book_oos_clean.csv`, `data/fade_book_era2_a_clean.csv`,
  `data/fade_book_era2_b_clean.csv`, `data/fade_book_fwd.csv`,
  `data/ge6_forward_log.csv`, `data/fade_trial_ledger.csv`,
  `data/daily_panel.csv`, `data/forward_freshness.txt`.
- Reports: `data/era2_report_a.txt`, `data/era2_report_b.txt`,
  `data/era2_report_ab.txt`, `data/fade_stress.txt`, `data/fade_exit_study.txt`,
  `data/fade_target_study.txt`, `data/fade_stop_study.txt`,
  `data/stop_adr_study.txt`, `data/gapfill_study.txt`, `data/entry_study.txt`,
  `data/fade_entry_fills_summary.csv`, `data/fade_vwap_1m_summary.csv`,
  `data/variant_comparison_summary.csv`, `data/fade_severity_ladder.csv`,
  `data/fade_band_vs_cut_rules.csv`, `data/fade_cut12_rules.csv`,
  `data/subset_study_combos.csv`, `data/return_edge_study.txt`,
  `data/gap_floor_scan.txt`, `data/gap_floor_holdout.txt`,
  `data/fade_spy_gap_split.txt`, `data/fade_airlock.txt`,
  `data/fade_concentration.txt`, `data/gap_breadth_p3.txt`,
  `data/gap_breadth_monitor.txt`, `data/momentum_universe.txt`,
  `data/g2_conditional.txt`, `data/g2_power.txt`, `data/early_close_check.txt`,
  `data/atr_book.txt`, `data/atr_book_clean.txt`, `data/atr_followups.txt`,
  `data/burst_book.txt`, `data/burst_report.txt`, `data/decline_book.txt`,
  `data/paper_backtests.txt`, `data/paper_robustness.txt`,
  `data/paper_h3_robustness.txt`, `data/mluk_pullback_study.txt`,
  `data/ema_bounce_short_study.txt`, `data/top20_vs_fade.txt`,
  `data/nov_top20.txt`, `data/november_review.txt`.
- Docs: `docs/PANEL_REVIEW_PROGRESS.md`, `docs/PANEL_REVIEW_MLUK.md`,
  `docs/PANEL_REVIEW_QULLAMAGGIE.md`, `docs/REVISION.md`, `docs/FOLLOWUPS.md`,
  `docs/LOGIC_AND_FINDINGS.md`, `docs/PAPERS.md`, `docs/NEXT_THREE.md`,
  `docs/SECOND_ERA_PLAN.md`, `docs/OWNER_DECISIONS.md`,
  `docs/TRIAL_ACCOUNTING_PROPOSAL.md`, `docs/TRIAL_LEDGER_POLICY.md`,
  `docs/GATE_DAY_RUNBOOK.md`, `docs/DOWNLOAD_INPUTS.md`, `HANDOFF.md`.

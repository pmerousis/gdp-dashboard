# Logic and findings — the reasoning layer

Companion to `STRATEGIES_AND_CODE.md` (every strategy's source) and `DATA_MANIFEST.md`
(every dataset). This file is the layer in between: what the engine assumes, the exact
formulas, the audit chain that established what the inputs really are, every measured
result, and every correction — including the ones that reversed an earlier conclusion.

Nothing here is a live strategy. The book is paper-trade, one sample, one regime.

---

## 1. The engine's contract

These are the invariants every study in group C obeys. They are the reason numbers from
different reports can be compared at all.

| invariant | statement |
|---|---|
| Entry | The `price` column: the **closing print of the 09:30–09:35 bar**. Equivalent to buying at 09:35:00. Proven in §3, not assumed. |
| No look-ahead | Everything is measured from data observable at or after 09:35 on the trade day. Prior-day aggregates are shifted one session (`adr14_prior`, `filter_research`'s `.shift(1)`). |
| Direction | Always the fade of the gap: gap up → short, gap down → long. Verified 312/312. |
| Cost | 18 bps round trip on 10,000 notional; plus 10 bps when a stop fills. No commission. |
| Exit default | The session close, i.e. the last bar's close. |
| Intervals | Bootstrap resampling **sessions**, 4,000 draws, 2.5/97.5 percentiles. Sessions are the independent unit, not trades: ~3 trades/day, all in the same factor. |
| Seeds | exit 31, stop 41, target 53, 1-minute 61, ADR-stop 71, gap-fill 73, entry 79, extreme-close 83. Fixed per study so published intervals reproduce. |
| Sanity gate | Before reporting, each engine must reproduce the book: no-stop close entry minus 18 bps equals `book_pnl` on **312/312** at 0.00pp. A failure here invalidates the run. |
| Frozen legacy | `relative_volume.py`, `orb_pnl.py`, `filter_research.py`, `entry_cost.py`, `orb_stop.py`, `gap_band_scan.py` are never edited. New work goes in new files and new flags. |

## 2. Definitions, exactly as coded

Let `entry` = `price`, `sign` = +1 for a long fade, −1 for a short fade.

- **gap_pct** = (09:30 open / prior daily close − 1) × 100. Prior close = the daily bar of
  the last session strictly before the trade day.
- **bar_pct** = (entry / 09:30 open − 1) × 100 — the opening bar's own move.
- **open_range_pct** = (09:30 bar high − low) / **09:30 bar open** × 100.
- **gap_room** = sign × (prior_close − entry) / entry × 100 — the distance still open to a
  full gap fill at the entry. ≤ 0 means the gap is already filled before we trade.
- **filled_by_close** = (entry − close) / (entry − prior_close) — fraction of the gap
  realised, unbounded below (adverse moves give large negatives).
- **e** = (entry − low)/(high − low) for a short, (high − entry)/(high − low) for a long —
  distance from the fade-side extreme, as a fraction of the opening bar's range. e = 0
  means the bar closed at the extreme the fade is betting against.
- **MFE / MAE** (`fade_common.mfe_mae`): favourable-positive excursions in % of entry.
  `skip_first=True` excludes the entry bar (the exit study's historical convention);
  `skip_first=False` includes it (all other studies). `legacy_short=True` reproduces the
  original short-side sign error and is kept only so the old numbers can be regenerated.
- **Stop fill** (`stop_exit`): fill at the level; if the bar opens through it, fill at the
  bar's open; −18 bps and −10 bps.
- **Target fill** (`target_exit`): fill at the level unless the bar opens beyond it, then
  at the open. Trailing variant arms only after a favourable excursion.
- **ADR14** = mean over the previous 14 sessions of (high − low)/close × 100, taken from
  daily bars and shifted one session — identical to `filter_research.py`'s `adr14_pct`.
- **Clustered CI** (`clustered`): group returns by session, resample session-groups with
  replacement 4,000 times, take the mean each draw, report 2.5/97.5 percentiles.

## 3. The audit chain — what the inputs actually are

Five findings, each one an inconsistency chased to ground. This is the part of the work
most likely to matter later, because every result above depends on these five facts.

1. **`gap_pct` is quoted at the 09:30 open, not at our entry.** Discovered while testing
   gap-fill targets: reconstructing the gap from the 09:35 bar's open failed on 312/312.
   Using the opening bar's open instead makes it exact.
2. **`price` is the 09:30–09:35 bar's closing print.** Against `data/pm_5m` (the only cache
   carrying the 09:30 bar): max diff **0.0000**, exact on **312/312**. It is *not* the 09:35
   bar's open — those differ on 224/312, by up to 7.06, because the next trade after
   09:35:00 can print far away. An earlier claim of mine that it was "the 09:35 print" was
   an approximation that happened to hold on three spot-checked symbols; it is corrected here.
3. **`open_range_pct` = (h − l)/open of the opening bar**, exact 312/312. The close
   denominator matches only 8/312, the midpoint 70/312.
4. **No look-ahead in the range.** `open_range_pct` describes the pre-entry bar, not the
   post-entry one: median 3.18% vs 0.67% for the 09:35 bar's own move, corr 0.23, identical
   on 1/312. The whole stop ladder and the ADR study therefore rest on pre-entry
   information. This was tested specifically because a contamination here would have
   invalidated every stop result.
5. **A median 29% of the gap is already given back before we enter** (quartiles 16% / 45%),
   and 11 trades (4%) are already through the prior close at 09:35 — the fade is complete
   before the trade is opened. We fade a gap that has partly faded itself.

## 4. Results, study by study

### 4.1 Baseline and tail structure (`fade_stress`)
312 trades, 106 sessions, gross +0.390%, net **+0.21%**, CI [−0.30, +0.74], win 51.9%,
PF 1.32, gross wins +501.9% vs gross losses −380.4%.
Top 1 trade = **13.4%** of gross P&L; top 5 = **47.0%**; top 10 = **77.9%**; top 20 = 131.6%.
Drop best 20 → **−0.132%**. The mean goes non-positive at drop-best-14.
Best trade +16.24% (CDW, 2026-08-05); worst −10.25% (KLAC, 2026-07-29).
**Reading: this is a five-trade book with 307 witnesses.**

### 4.2 Exit ladder, excursions and peak timing (`fade_exit_study`)

| exit | gross% | net% | 95% CI (net) | win% | med% | share of close exit |
|---|---|---|---|---|---|---|
| 10:00 | 0.37 | 0.19 | [−0.13, +0.54] | 55.8 | 0.19 | 96.1% |
| 11:00 | 0.27 | 0.09 | [−0.39, +0.55] | 52.6 | 0.22 | 68.6% |
| 12:00 | 0.20 | 0.02 | [−0.45, +0.51] | 51.6 | 0.11 | 51.9% |
| 14:00 | 0.25 | 0.07 | [−0.45, +0.58] | 53.8 | 0.41 | 63.5% |
| close | 0.39 | 0.21 | [−0.30, +0.74] | 51.9 | 0.23 | 100% |

Paired against holding: 10:00 −0.02pp, 11:00 −0.12pp, 12:00 −0.19pp, 14:00 −0.14pp.
**No clock exit improves on the close, and 10:00 captures 96% of the move with the best
win rate — an exit for comfort, not for edge.**

Excursions (corrected, §5.1): MFE median +2.49 / mean +3.00 / p90 +6.05 / max +19.07;
MAE median −2.02 / mean −2.56 / worst −10.63. Realised at the close: median +0.41,
mean +0.39. **Give-back from peak to close: +2.13pp median, +2.61pp mean.**

Peak timing: 37.2% of peaks before 10:00, 51.3% before 10:30, 57.4% before 11:00, 65.1%
before 12:00, 78.8% before 14:00; median peak 10:20.
Peaked before 11:00: n=179, mean MFE +2.04%, **mean close −1.48%**.
Peaked after 11:00: n=133, mean MFE +4.30%, **mean close +2.91%**.
By side: LONG n=149 +0.30% [−0.31, +0.88], MFE +2.92, MAE −2.31; SHORT n=163 +0.13%
[−0.62, +0.95], MFE +3.08, MAE −2.79.

### 4.3 Sequencing and the opening-range stop ladder (`fade_stop_study`)
MAE is reached before MFE on **54.5%** of trades; median MAE clock 10:07, MFE 10:20, median
gap between them 20 minutes.

| MAE depth | n | MAE first | closed green | mean close |
|---|---|---|---|---|
| 0–1% | 91 | 91% | 95% | +2.94% |
| 1–2% | 62 | 73% | 76% | +1.85% |
| 2–3% | 59 | 36% | 39% | +0.18% |
| 3–5% | 53 | 34% | 21% | −0.75% |
| 5%+ | 47 | 6% | 2% | −4.92% |

**This is the strongest signal anywhere in the work** — and it is ex-post: MAE depth is only
known after the fact. Converting it into a rule is what §7 item 2 is for.

Stop ladder in opening-range units: no stop/close +0.21%; 1.0× range fires on 84 (27%),
+0.19%, net effect of stopping **−5.3pp (−$528)**; 1.5× range fires on 43, +0.19%, **−6.1pp
(−$608)**, helped 23 / hurt 20 / untouched 269. **Flat.**

### 4.4 Targets (`fade_target_study`)

| rule | net% | CI | win% | hit | paired vs hold |
|---|---|---|---|---|---|
| hold close | 0.21 | [−0.31, +0.74] | 51.9 | — | — |
| +1.0% close | 0.01 | [−0.28, +0.25] | 80.4 | 80% | −0.20pp |
| +1.5% close | 0.07 | [−0.24, +0.37] | 72.4 | 71% | −0.14pp |
| +2.0% close | 0.13 | [−0.22, +0.48] | 64.7 | 60% | −0.08pp |
| +2.0% 10:00 | 0.16 | [−0.10, +0.42] | 59.9 | 38% | −0.04pp |
| trail 1.0× range close | −0.13 | [−0.50, +0.27] | 40.1 | 0% | −0.33pp |

**Every target loses to holding. The tightest trails lose outright.** Consistent with §4.1:
the money is in the tail, and a target amputates exactly the tail.

### 4.5 Resolution check (`fade_1min_study`)
On 1-minute bars: MAE-first 54.5% (identical), median MAE 10:10 (vs 10:07), median MFE 10:22
(vs 10:20), MFE mean +3.00 / median +2.49, MAE −2.56 / −2.02 — all matching the corrected
5-minute study. **Resolution changes intra-bar ordering, not conclusions.** (The 1-minute
report still prints a hard-coded note quoting the pre-correction 5-minute figures; stale.)

### 4.6 ADR-normalised stops (`stop_adr_study`)
Units: ADR14 median 3.74% (IQR 2.69–5.02); opening range median 3.18%; opening range /
ADR14 median **0.90×** (IQR 0.57–1.35); **corr(opening range, ADR14) = 0.11.**

| stop | stops fired | net% | paired vs hold |
|---|---|---|---|
| 0.5× ADR | 154 (49%) | +0.07 | −0.14pp [−0.39, +0.13] |
| 0.75× ADR | 93 (30%) | +0.27 | +0.06pp [−0.11, +0.23] |
| 1.0× ADR | 70 (22%) | +0.24 | +0.03pp [−0.09, +0.14] |
| 1.5× ADR | 31 (10%) | +0.20 | −0.01pp [−0.10, +0.07] |

Ladder spread: **ADR 0.20pp vs range 0.00pp** — un-flattens slightly, no rung separable from
holding, non-monotone. Distance-matched (0.75× ADR vs 1.0× range, similar widths): +0.07pp
[−0.09, +0.24], agreement 62% — **the unit is worth almost nothing; the distance is what matters.**
The one real effect: 0.5× ADR costs **−43.9pp (−$4,386)**; 0.75× saves +17.9pp, 1.0× +8.6pp.
**Never stop tighter than ~0.75× ADR14.**

### 4.7 Gap-fill targets and the thesis measured (`gapfill_study`)
Gap at the 09:30 open: median 6.10% (IQR 4.31–9.21). Remaining at entry: 4.39%.
Retraced before entry: 29%. Already through the prior close: 11 trades.

| rule | hit | net% | CI | win% | med% | paired vs hold |
|---|---|---|---|---|---|---|
| gap 100% (prior close) | 23% | +0.21 | [−0.29, +0.70] | 52.9 | 0.38 | −0.00pp |
| gap 50% | 49% | +0.22 | [−0.20, +0.63] | **60.9** | **0.66** | +0.01pp |

**The economically-motivated targets also fail to beat holding** — so "targets lose" was not
an artefact of round numbers. Gap-50% is an improvement in *shape* (win rate, median, tighter
CI) at identical expectancy; that is a drawdown/comfort tool, not alpha.

How much of the gap actually fills by the close: **median 6%**, quartiles −37% / +52%;
**46% of trades never trade through their entry at all** (mean close −2.40%); **13% fill
completely**; 13% overshoot. By side: LONG median 2%, mean −24%, 7% complete; SHORT median
8%, mean −3%, 19% complete. By gap size: 0–4% gap → 32% filled, 26% complete, +0.11%;
4–8% → 0%, 15%, +0.10%; 8%+ → 5%, 3%, **+0.99%**.
By remaining distance: 0–2% left → 42% complete but **−0.40%**; 8%+ left → 2% complete but
**+1.49%**. **The gaps that fill don't pay and the ones that pay don't fill: this is not a
gap-fill strategy, it is a tail-capture strategy wearing that name.**

### 4.8 Entry variants (`entry_study`)

| entry | n | net% | CI | win% | med% |
|---|---|---|---|---|---|
| A 09:35 print (book) | 312 | +0.21 | [−0.30, +0.74] | 51.9 | 0.23 |
| B 09:40 close | 312 | +0.06 | [−0.39, +0.52] | 51.9 | 0.21 |
| C stop through the opening range | 264 | +0.20 | [−0.26, +0.64] | 50.8 | 0.02 |

- **B − A = −0.15pp [−0.35, +0.04].** Five minutes of patience: the delay moved against the
  fade on 152 trades and for it on 158 (a coin flip) but the *mean* move against is −0.153%
  against a median of −0.008% — the losers of the delay lose more. By side: LONG −0.02pp
  (harmless), SHORT **−0.28pp**.
- **C − A on the same 264 trades = −0.67pp [−0.77, −0.58]** — a worse fill by construction
  (0.675% worse on average, identical on both sides: −0.68 long, −0.67 short).
- **Selection: +0.53pp per book trade.** The 48 trades C never fills average **−3.45%** with
  a **6% win rate**.
- The two cancel to the second decimal: A +0.21% on all trades, C +0.20% on its subset.
- Trigger diagnostics: median at **09:35** (quartiles 09:35/09:40), median distance from the
  entry price **0.00%** (quartiles −0.46/+0.46) — the opening bar already closed at the far
  edge about half the time, so this is less "confirmation" and more "a relabelled entry".

### 4.9 Can the selection be had for free? (`extreme_close_study`)
Filter as asked — skip trades whose opening bar closed at the fade-side extreme:

| rule | kept | net% | CI | skipped mean |
|---|---|---|---|---|
| skip e ≤ 0.00 | 299 | +0.21 | [−0.31, +0.75] | +0.23 |
| skip e ≤ 0.10 | 212 | +0.33 | [−0.30, +1.01] | −0.05 |
| skip e ≤ 0.20 | 145 | +0.33 | [−0.53, +1.19] | +0.11 |
| skip e ≤ 0.30 | 85 | +0.53 | [−0.53, +1.64] | +0.09 |

Complement — keep only extreme-closers: e ≤ 0.05 → **−0.09%**, e ≤ 0.10 → **−0.05%**. So the
intuition is backwards; extreme-closers are marginally worse, not better.
Proxies (skip |move against| ≥ 2/3/4%: +0.33/+0.28/+0.24; skip wide ranges: +0.28) add
nothing beyond that band.

**Why: the cross-tab.** C's skipped trades sit higher on e (median 0.30 vs 0.15; 92% above
0.10), but inside *every* e bucket they are catastrophic while C's kept trades are fine:

| e bucket | C traded | C skipped |
|---|---|---|
| 0.00–0.10 | +0.21% (n=83) | −6.46% (n=4) |
| 0.10–0.20 | +0.86% (n=59) | −3.40% (n=8) |
| 0.20–0.30 | +0.96% (n=48) | −3.68% (n=12) |
| 0.30–1.01 | +1.87% (n=61) | −2.85% (n=24) |

**Conclusion: C's selection is a path condition, not a snapshot.** It is "price never
returned to the opening range's edge" — knowable only hours later, which is exactly why it
cost 0.67pp of fill to acquire. There is no 09:35 filter that harvests it. My earlier framing
("selection worth +0.53pp, price cost 0.67pp") implied the first could be bought without the
second; it cannot.

Side observation with more in it than the filters: among trades C took, P&L rises
monotonically with e (+0.21 → +0.86 → +0.96 → +1.87). The promising cell is
**e high *and* price came back to the edge** — an entry on the return, not on the break.
Untested.

### 4.10 Filters and subsets on the earlier sample
Different population (419 trades / 21 sessions, bias+doji opening-range entry, baseline
+0.005%/trade). Directions, not magnitudes, transfer:

| rule | avg %/trade | vs baseline |
|---|---|---|
| **ADX14 < 20 (range regime)** | **+0.230** | **+0.225** |
| ADR14 ≥ 3% | −0.140 | −0.145 |
| ADR14 ≥ 4% | −0.185 | −0.190 |
| EMA20 aligned (with the daily trend) | −0.161 | −0.166 |
| breadth 55% aligned | −0.093 | −0.098 |
| EMA20 + ADR ≥ 3% | −0.475 | −0.480 |

On 258 trades / 21 sessions (baseline −0.11%): the small-down-gap bucket (−3.25..−0.11%) is
**−0.83% at PF 0.38**; `range_vs_adr` 0.65–1.09× is the worst bucket at −0.52% (PF 0.64);
ADR quartiles are non-monotone.
**The only variable that reads as real is regime — and our profitable regime is the inverse
of a breakout book's.**

---

## 5. Decisions, corrections and reversals

1. **The short-side MFE/MAE sign bug.** `fav = sign × (entry − low)` measures the *adverse*
   excursion for a short. Preserved behind `legacy_short=True` during the refactor so the
   published numbers did not move, then switched off once the correction was accepted.
   Effect: short MFE/MAE went from a mirror pair (+1.78/−2.14) to a coherent one
   (+3.08/−2.79); median peak moved 11:02 → **10:20**; the give-back rose 1.74 → 2.13pp.
   **It inverted a conclusion**: the old read was "big movers peak late and hand it back,
   early-peakers keep theirs"; the corrected data says the opposite — trades peaking before
   11:00 close at **−1.48%**, after 11:00 at **+2.91%**. The corrected version *strengthens*
   the target finding, because winners aren't the late-faders, they're the late-peakers.
2. **Refactor invariance proved, not asserted.** All four study reports were reproduced
   byte-identically against `data/backups/pre_refactor/` over three consecutive full reruns
   before the sign flip was attempted.
3. **The stop ladder is flat in two different units.** Opening-range multiples gave exactly
   +0.19/+0.19; ADR multiples gave +0.07/+0.27/+0.24/+0.20 with the shape non-monotone and no
   interval excluding zero. Hypothesis (units were wrong) was right; the payoff was nil.
   Stops are a risk device here, not an alpha device.
4. **"Targets lose" survived its strongest challenge.** It was tested with arbitrary levels,
   then with the economically-motivated prior-close target. Same answer both times.
5. **The book is not a gap-fill book.** Median 6% of the gap fills; 46% of trades never trade
   through entry; the paying trades are the ones that don't fill.
6. **Five minutes of patience costs, and it costs for a reason** — not a coin flip in
   expectation, because the adverse move of those five minutes is larger than the favourable one.
7. **Variant C's apparent free lunch was an accounting illusion**, resolved in §4.9. This one
   is written down as a warning: the "+0.53pp selection" figure was itself a hindsight
   decomposition of the same path condition that cost 0.67pp.
8. **The audit corrected me twice.** I first claimed `price` was the 09:35 bar's open
   (three-symbol spot check, wrong); it is the opening bar's closing print. And I initially
   reconstructed the gap from the wrong bar, which failed 312/312 and is what exposed the
   09:30-vs-09:35 distinction in the first place.
9. **Panel review of the Qullamaggie playbook** (`PANEL_REVIEW_QULLAMAGGIE.md`): graded 1/5 as
   evidence (53 survivorship-selected studies, no sample, no costs, no out-of-sample), 4/5 as
   design input. It generated the ADR-stop test (§4.6) and the regime-gate idea (§7 item 4);
   its ADR screen was already measured as negative for us and was rejected.

## 6. Standing verdict

- The book's expectancy is **+0.21% net per trade with a 1pp-wide interval that contains zero**,
  on 106 sessions in a single volatility regime.
- Its gross P&L is **five trades**. Removing 20 of 312 turns the mean negative.
- Its named thesis (gap reversion) is **not** realised in the median trade; the P&L comes from
  a small minority that keeps moving.
- No exit rule tested beats holding to the close; the flat stop ladder and the failed targets
  are the same finding seen from two sides.
- Nothing in this pipeline yet justifies size. The honest next move is more independent
  sessions, not more filters on 106 of them.

## 7. Open questions, ranked

1. **State-conditional rules at a fixed decision time** (cut at 10:15 if running adverse >
   0.5–1.0× ADR14; exit at 10:30 if running MFE < 0.5× ADR14). The only way to use the
   §4.3 gradient, which is currently ex-post only.
2. **The two-condition entry**: opening bar closed away from the fade-side extreme **and**
   price returned to the range edge → enter on the return. This is the one cell with a real
   spread (§4.9).
3. **True cost measurement.** 18 bps is assumed, never measured, on names whose 09:35 prints
   can be 7 points apart. `fade_stress` gives the slope (mean +0.19% at +0.20%/trade extra);
   the actual figure is unknown.
4. **Session-level regime gate** and **book beta to SPY** (SPY/QQQ 5m are already cached).
   Is this an edge, or short intraday beta?
5. **Symbol concentration** — leave-one-symbol-out: 190 symbols, 312 trades. How many bets?
6. **Sample extension backwards** for regime variety. The 5m cache starts 2026-05-04 and the
   scan must be re-run; at ~5 req/min that is a multi-day pull. Do this after the
   specification is frozen, not before.

## 8. Reproducing every number

```bash
python3 fade_exit_study.py       # §4.2   -> data/fade_exit_study.txt
python3 fade_stop_study.py       # §4.3   -> data/fade_stop_study.txt
python3 fade_target_study.py     # §4.4   -> data/fade_target_study.txt
python3 fade_1min_study.py       # §4.5   -> data/fade_1min_study.txt
python3 stop_adr_study.py        # §4.6   -> data/stop_adr_study.txt
python3 gapfill_study.py         # §4.7   -> data/gapfill_study.txt
python3 entry_study.py           # §4.8   -> data/entry_study.txt   (needs pm_5m)
python3 extreme_close_study.py   # §4.9   -> data/extreme_close_study.txt (needs entry_study first)
python3 fade_stress.py           # §4.1   -> data/fade_stress.txt
```

All are CPU-bound on cached bars: the four original studies take ~2 minutes together, the
newer ones seconds each. Every one prints its sanity line first; if that line is not
`312/312`, the report is not usable.

## 9. Caveats that apply to everything above

- One sample, one regime: May–November 2026, no momentum tape in it.
- 106 sessions means ~106 independent observations at best, and they are not independent if
  volatility clusters.
- Intervals are bootstrap estimates on small clusters; they are honest but not exact.
- 5-minute bars cannot resolve intra-bar sequence; the 1-minute check says that does not
  matter for these conclusions.
- Every study that conditioned on a variable searched multiple cells. `filter_research`
  tested 24 rules; `subset_study` searched two-condition combinations against a permutation
  null; the stop ladder and the extreme-close filters each searched 6–19 cells. Treat any
  best-looking cell as noise unless it survives a max-t style threshold — none of the
  headline results above depend on a single cell, which is why they are reported as nulls.

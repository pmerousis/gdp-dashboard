# Research revision — what survives, what does not, and what has to be measured next

**Date:** 2026-11-21
**Status:** revision of the research programme, not of any study. No study script, log or
CSV was touched to produce this file. Every figure below is quoted from an existing output,
named in the sources table in §6. Where the first draft of this file misquoted one, the
value the output actually carries is restored and the line is marked *(corrected
2026-12-01)*.
**Book:** `data/fade_book_ext.csv` cut at `session <= 2026-11-18` — 326 trades, 110
sessions, 193 symbols, 2026-05-04 .. 2026-11-18, $10,000 notional, exit at the close
(326/326 `why=close`, `bar=77`). *(Corrected 2026-12-01: the file now holds 344 trades /
114 sessions / 196 symbols through 2026-11-24. Every figure below is the 326-trade slice
this revision was written on; the later 18 trades appear only in the T1–T3 reruns noted in
§4.)*
**Scope:** the gap-fade book only. The burst/momentum work is out of scope except where
it was proposed as a filter or overlay for this book.

---

## 0. The revised headline

| | gross | net @ 18 bps (assumed) | net @ measured floor (2.86 bps) |
|---|---|---|---|
| full book (326 trades / 110 sessions) | +0.450% | +0.270% · $8,804 | **+0.421%** · ≈$13.7k |
| walk-forward test window (235 trades / 80 sessions) | — | — | **+0.654%** [+0.04, +1.25] |

The largest revision is not a filter, it is the cost line. 18 bps was never measured:
`data/` holds bars only, no quotes and no prints. The defensible number is the tick-floor
lower bound plus 2 bps commission, **2.86 bps round trip** (p10 2.15, p90 4.04). Every
18 bps figure in this repo — including every dollar total in `STRATEGY.md` — is therefore
about 15 bps too pessimistic, and the book's **break-even round-trip cost is ≈45 bps**
(its gross mean). That is the number the live decision turns on, and it is the number we
cannot yet measure. The paper premise this desk is testing carries a 56 bps median
spread, which is *above* break-even.

Read the headline as: **the fade is a real, small, cost-surviving effect on 110 sessions;
the screen on gap severity is real in direction and not separable into a specific cut;
and the only remaining question that can change the decision is execution cost.**

**Where the interval clears zero, carried 2026-12-11.** On the pooled book (492 trades,
174 sessions — this book plus the era of `FOLLOWUPS.md` §4) the full-book mean is
+0.249% with a session-clustered 95% interval of [−0.169, +0.668], which includes zero.
The only pre-registered cells whose interval clears zero are **≥6%** and **≥10%**:

| cell | n | gross | at the tick floor (2.86 bps) | at the CS 5m proxy (9.65 bps) |
|---|---|---|---|---|
| full book | 492 | +0.249% [−0.169, +0.668] | — | — |
| ≥6% | 249 | **+0.648% [+0.044, +1.240]** | +0.619% [+0.015, +1.211] | +0.551% [−0.053, +1.144] |
| ≥10% | 96 | **+1.095% [+0.079, +2.050]** | +1.066% [+0.051, +2.021] | +0.998% [−0.017, +1.953] |

So the book is a positive-expectancy object only above a 6% gap, and even there the
lower bound is one bar width from zero. The full-book interval crosses zero because it
averages in a 3–6% population that pays nothing. Source: `FOLLOWUPS.md` §7.3. No rule,
threshold or book was changed to write this paragraph; it states the §7.3 result in the
file the decision is read from.

---

## 1. What we keep

1. **The fade as direction and entry.** Gap-opposed 09:35 bar, close entry, close exit,
   top-20 RVOL. It is the only book here with positive expectancy that survives cost, a
   5% trim (+0.442%, 95% CI [+0.13, +0.75], t = 2.80 on the 326-trade book), both sides
   positive (LONG +0.587 [0.05, +1.13] on 161 trades, SHORT +0.316 [−0.26, +0.89] on 165,
   difference +0.271 [−0.52, +1.06]), and leave-one-month-out (+0.232% to +0.644%).
   *(Corrected 2026-12-01: every figure in the first draft of this item was the 300-trade
   book quoted in `STRATEGY.md` §9.9, not the 326 the rest of this file uses. On the 326
   trades the two sides keep the same sign but neither is separable from zero once sessions
   are clustered: LONG [−0.04, +1.16], SHORT [−0.45, +1.11], difference [−0.73, +1.20].)*
   *(Carried 2026-12-11: on the pooled sample the full-book interval includes zero; see
   the ≥6% / ≥10% cells in §0. The direction and entry are kept; the size claim is not.)*
2. **The measured-cost correction.** Keep permanently and quote both numbers: the floor
   as the base case, 18 bps as the stress case. Do **not** present the floor as a measured
   spread — it is an exact lower bound and nothing more.
3. **Severity as a region, not a point: "≥6%".** The ladder direction is positive at every
   cut from 6% up; 6% is the only cell with multiplicity evidence (+0.885%,
   [+0.38, +2.13], 165 trades, adjusted p 0.040, on the 18 bps book). The honest statement
   is *the screen lives in roughly 6–15%, do not go tighter than 6%, and do not claim a
   specific cut.* The clean evidence for the segment is the **within-session** rank
   correlation (ρ +0.246, [+0.091, +0.391]); the between-session ρ is −0.002
   ([−0.190, +0.186]), so the screen is not just "busy sessions with big gaps".
   *(Carried 2026-12-11: this is also the only region whose pooled interval clears zero
   gross and at the tick floor — see §0 and `FOLLOWUPS.md` §7.3.)*
4. **Close exit.** 10:00 captures 96% of the move but is −0.02 pp against holding; 11:00
   −0.12, 12:00 −0.19, 14:00 −0.14. Nothing beats the close on this book. Stop testing
   exit clocks.
5. **The stop, as tail control only.** The 1.0×-range stop fires on 84 of 312 trades (27%)
   and costs 0.02 pp (+0.19% vs +0.21% no-stop). Keep it because the worst trade is
   −10.25% and the desk needs the drawdown bound, but record it as insurance, not edge.
6. **The audit chain** (`LOGIC_AND_FINDINGS.md` §3): gap quoted at the 09:30 open, `price`
   is the 09:30–09:35 bar's closing print (exact 326/326), range denominator is the bar's
   open (exact 326/326), and the range describes the pre-entry bar only. This is the part
   of the work that will still be right in a year.

---

## 2. What we discard

| discard | evidence |
|---|---|
| **10% as "the cut"** | Fails the multiplicity test: adjusted p 0.128 across the nine-cut grid. 65 trades over 45 sessions; 51% of kept dollars from five trades and 25% from one session (2026-08-05). It is the top-quintile boundary of this sample. |
| **The 6–12% band** | R2 − R1 = −1.232 pp [−2.65, +0.19], p 0.091, and the sign flips across test halves (−2.237 / −0.097). Wrong shape, not merely wider: it drops the ≥12% tail (+2.258% in the test window) and buys 6–10% (+0.635%). |
| **The ≥12% cut** | DR1 +0.083 pp [−1.01, +1.26], p 0.893; DR2 −0.394 / +0.593; DR3 walk-forward +1.870% vs fixed 10% +2.175%. 30 trades and $6,775 against 50 trades and $10,875. Nominated from a slice of the test window after the fact. |
| **Adaptive cut selection / threshold walk-forward as a policy** | The chooser picks 10% on 56 of 80 sessions and 12% on 7; adaptive +1.861% is worse than simply fixing 10% (+2.025%). The level of the cut does the work; re-selecting it on history adds nothing. |
| **All pre-market inputs** | On the extended book: `pm_vol` +0.05, `pm_rvol` +0.09, `pm_share` +0.09, `pm_dollar` +0.07, `pm_trades` +0.04. The one cell excluding zero (`pm_at_edge`, −0.15) is an artefact — it is 1.0 for all but one trade. The 55-trade "drop the busiest third" result (+0.49 pp) does not replicate. |
| **Burst/momentum overlay on the fade, and the burst long book** | No fade feature correlates beyond an absolute rank correlation of 0.24 and no cell clears zero; the long book is +0.11%/trade for ~4× the capital, PF 1.11, and goes negative near 30 bps round trip. |
| **SPY/index kill-switch as edge** | Best setting adds +0.086%/trade, 90% CI [−0.018, +0.277], 8 trades improved and 7 hurt; it missed 2026-10-28 entirely. Keep only as a stated disaster brake. |
| **The 21-session discovery numbers** (Tier A +1.56%, 60% win, n=15; PF 2.51 and 65.5% win, which are the 55-trade table in `STRATEGY.md` §7; the 0.70 and 0.25 thresholds as "findings") | Superseded by the 110-session book. *(Corrected 2026-12-01: the first draft fused two cells — Tier A is 15 trades at +1.56% and 60% win, while PF 2.51 and 65.5% win belong to the 55-trade sample.)* Keep solely as provenance for why those thresholds exist. |
| **Any further refinement of the cut** | 10%, 6%, 12% and the 6–12% band are four passes over one 110-session book. A fifth is mining. The cut question is closed in the negative: no screen tighter than roughly 6–10% is separable from the rest. |

---

## 3. What is missing

**Missing and currently unobtainable**

1. **Real quoted spreads.** `POLYGON_API_KEY` has no quotes entitlement: the tracked run
   (`fade_spread_measure.py --nbbo`) returns `HTTP 404: quotes are not on this key's plan`
   for `/v3/quotes` — one 404, with no 401 and no "unknown key" message — and `data/`
   contains no quotes. The cost input is a lower bound, and the paper's premise is a spread
   we cannot check. *(Corrected 2026-12-01: the draft's "Unknown API Key, 401/404" is not
   what the log says.)*
2. **A second, forward sample.** This 326-trade book ends 2026-11-18; November in it is
   −0.60% and −$3,036 on 51 trades. *(Corrected 2026-12-01: the draft's −0.95% and −$6,219
   are the 300-trade book's November, and $6,219 appears in no output; the 326 slice's
   November is 51 trades, mean −0.5953%, total −$3,036.)* The file has since grown to
   2026-11-24 and T4's forward log holds 29 trades over six sessions, but neither is the
   independent out-of-sample evidence the screen still lacks.

**Missing and obtainable from data already on disk**

3. **Executable entry.** Every result is priced at the 09:35:00 print. The 0.22% per five
   minutes delay curve is a model; the 09:35–09:40 VWAP, the next-bar open, and the
   marketable-limit-5bp fill have never been measured.
4. **The traded policy, as opposed to the studied one.** The book is 326/326
   `why=close` — no stop. The stated stop is the opening bar's *opposite extreme*, which
   is a per-trade distance, not a range multiple: it was measured only on the 55-trade
   sample (`gap_go_check`: 14 fills, −0.46%/trade, 29% win) and never on the 326-trade
   book at measured cost. The 312-trade ladder that exists is in range multiples, which is
   a different rule.
5. **Portfolio reality.** Book dollars assume every qualifying trade fills at $10,000 with
   no caps. The 5-open / 6-per-session / 2-per-sector / 3%-open-risk rules, borrow on the
   short side, and ADV participation are all absent, so `$/window` overstates what the
   rule would actually have made. Short borrow is not modelled anywhere in the repo.
6. **Universe integrity.** The scan uses the current S&P 500 list, so names that left the
   index during the window are absent — a survivorship bias of unknown size, never
   quantified.
7. **Independence.** On the 65-trade ≥10% cell the clustered SE is 0.678 against an iid
   0.552: the ratio of the two standard errors is 1.23, so the design effect — the variance
   ratio — is (0.678 / 0.552)² = 1.51, and 65 / 1.51 ≈ 43 is the effective n. Every interval
   quoted on a screen is already corrected for this; nothing else in the book is.
   *(Corrected 2026-12-01: the run log prints "design effect 1.23", but 1.23 is the SE
   ratio; the design effect is 1.51.)*

---

## 4. Crucial for testing — pre-registered

Ordered by what can change the decision. Each test states its data, its statistic, and a
decision rule written before the result is seen. **The rules below are fixed; do not edit
them after a result.** Any test that returns "inconclusive" is reported as inconclusive and
is not re-run with a different seed, window or threshold.

*Run note (2026-12-01):* the tracked reruns in `logs/revision_tests_full.log` use the
344-trade book as it stood on 2026-11-24, while the sample sizes written into T1–T3 are the
ones fixed when the rules were set. The statistics, thresholds and decision rules are
unchanged; where a rerun's count differs from the pre-registered count it is noted under
that test.

### T1 — Real round-trip cost (NBBO). *Blocking; decides tradability.*

- **Data:** Polygon `/v3/quotes` at 09:35:00 and 15:59:00 ET for the 326 (symbol, session)
  pairs — 652 requests, cached per pair under `data/nbbo/`, resumable. Run as
  `python3 fade_spread_measure.py --nbbo`.
  *(Run note: `logs/fade_spread_measure.log` reports `344 trades x 2 timestamps, 688
  requests`, because the book had grown to 344 by the time the run was made. The 326 pairs
  above are the pre-registered sample; the request count does not enter T1's decision,
  which fails on the interval at every cost.)*
- **Statistic:** per trade `c = 0.5·(s_entry + s_exit) + 2 bps`, where `s` is the quoted
  spread in bps at that timestamp; replace `net_floor` with `c` and re-run the full book
  and the ≥6% region with the session-clustered bootstrap (10,000 draws, seed 20261123,
  95%).
- **Decision rule:**
  - **TRADABLE** — mean `c` ≤ 20 bps **and** the full book's clustered 95% interval still
    excludes zero: keep the book, size per `STRATEGY.md` §6.
  - **CONDITIONAL** — mean `c` in (20, 45] bps with the interval still excluding zero: the
    book is only tradable with passive entry (limit at or inside the 09:35 close), and
    that fill study becomes the next required piece of work. No size until it exists.
  - **DEAD** — mean `c` > 45 bps, **or** the full book's interval includes zero at
    measured cost: the fade is not tradable at $10,000 in these names as specified. Stop;
    do not search for a cost-friendly subset.
- **Secondary, pre-registered:** if `c` > 60 bps on more than 10% of trades, those names
  are removed by a **liquidity screen stated in advance** (not by their P&L), and the book
  is reported both ways.
- *Note carried 2026-12-06:* the interval half of the rule above is **not met** at measured
  cost. The full book's session-clustered 95% interval at the floor is [−0.107, +0.873]; it
  includes zero at every cost convention, so the TRADABLE labels in `FOLLOWUPS.md` §2 are
  the cost-band half of this rule only. The rule itself is unchanged.

### T2 — Executable entry. *Can halve the edge without touching the signal.*

- **Data:** the 326 trades, from `data/pm_5m` (the 09:30 bar is there). Compare the
  recorded `price` (09:35 bar close, exact 326/326) against (a) the 09:35–09:40 VWAP and
  (b) the 09:40 bar's open.
- **Statistic:** per-trade drag in percentage points,
  `(fill − price) / price × 100 × sign` with `sign` = +1 LONG / −1 SHORT, so a positive drag
  is an adverse fill; session-clustered 95% interval on the mean; then the book re-run at
  each fill. *(Corrected 2026-12-01: the draft's `(price − fill)/price × 100` had the sign
  reversed against `revision_tests.py` and omitted the side sign.)*
- **Decision rule:**
  - **PASS** — mean drag ≤ 5 bps: keep market orders at 09:35:05–09:35:30 as written.
  - **CONDITIONAL** — drag in (5, 15] bps: entries must be limit orders at or better than
    the 09:35 close; the live runbook changes and the limit-fill rate becomes the new
    measurement.
  - **FAIL** — drag ≥ 15 bps: no market entry; the strategy is not implementable at the
    size and time it is specified for.
- **Secondary, pre-registered:** report the same drag for the 50 ≥10% test-window trades
  separately. If the drag on that subset is more than 2× the book's, the screen's
  advantage is partly an artefact of entering the widest-spread names.
  *(Run note: the tracked log reports the full-book ≥10% cell instead — n = 65, drag +25.1
  bps against the book's +10.6, ratio 2.36, so the 2× trigger fires. The 50-trade
  test-window figure is in no tracked output.)*

### T3 — The traded policy at measured cost. *Turns the book into a rule.*

- **Data:** the 326 trades with intraday paths from `data/pm_5m`.
- **Specification:** stop at the opening bar's opposite extreme, hard from entry, filled at
  the level or at the bar's open if it gaps through; no re-entry; exit at the close; the
  portfolio caps from `STRATEGY.md` §6 (5 open, 6/session, 2/sector, 3% open risk at 0.5%
  risk per trade); measured per-trade cost from T1; short borrow charged at 0, 50 and 200
  bps annualised as a sensitivity, never as a single assumed value.
- **Statistic:** dollars per session and per traded session, session-clustered 95%
  interval, maximum drawdown, and the P&L removed by each cap.
- **Decision rule:** acceptable only if **all three** hold —
  1. the clustered 95% interval on dollars per session excludes zero;
  2. the caps together remove less than 25% of total P&L (if they remove more, the book is
     a sector or single-day bet and must be described and sized as one);
  3. the book's net mean is still positive with 200 bps annualised borrow on the short
     half.
  Failing (1) or (3) withdraws the strategy; failing (2) does not withdraw it but forces
  the concentration statement into the headline.

### T4 — Forward log. *The only new evidence left.*

- **Data:** every session from 2026-11-19 onward, logged whether or not it is traded:
  signal, planned fill, actual fill, stop, exit, measured cost.
- **Decision rule:** the kill switch is unchanged (rolling 20-trade profit factor < 1.0 →
  stop and re-run `entry_cost.py`). Formal reassessment at **40 forward trades or 20
  sessions, whichever comes first**, with the same session-clustered interval.
  "Decay" is declared if the forward 95% interval lies entirely below +0.10%/trade; the
  book is then suspended pending a new sample, not re-tuned. **No threshold, cut or filter
  may be changed before that reassessment.**

---

## 5. What is not on the list, and why

- **More features** (pre-market, momentum, relative volume variants, sector, float). Two
  feature families have already been tested on this book and both died on the extended
  sample. The remaining risk is execution and cost, not signal.
- **More cuts or bands.** Four passes, one sample; the direction is supported and the
  level is not identifiable. Further refinement is sample mining.
- **More exits.** Tested and negative; the close wins.
- **A different entry time.** 09:40 costs 0.22%/5 min by the delay curve; T2 measures
  whether that curve is real before anything is moved.

---

## 6. Sources for every number quoted above

| claim | source |
|---|---|
| 326 trades / 110 sessions / 193 symbols, `why=close` | `data/fade_book_ext.csv` |
| gross +0.450%, net18 +0.270%, $8,804 | `logs/fade_severity_screen.log` (S1, "the book itself") |
| measured cost 2.86 bps (p10 2.15, p90 4.04), net +0.421%, ≈$13.7k | `logs/fade_band_vs_cut.log` (full book, R0) |
| test window +0.654% [+0.04, +1.25] | `logs/fade_band_vs_cut.log` (test window, R0) |
| cut ladder, 6% p_adj 0.040, 10% p_adj 0.128, 12% p_adj 0.454 | `logs/fade_severity_screen.log` (S1) |
| within/between-session ρ | `logs/fade_severity_screen.log` (S3) |
| SE ratio 1.23, design effect 1.51, effective n 43, top-5 = 51%, one session = 25% | `logs/fade_severity_screen.log` (S5); the `design` column of `data/fade_severity_ladder.csv` also holds the SE ratio (1.2282), not the design effect |
| halves +1.774 / +1.272 | `logs/fade_severity_screen.log` (S6) |
| adaptive +1.861% vs fixed 10% +2.025% | `logs/fade_severity_screen.log` (S7) |
| band R2 − R1 −1.232 pp, halves −2.237 / −0.097, ≥12% slice +2.258% | `logs/fade_band_vs_cut.log` |
| ≥12% DR1–DR3, $6,775 vs $10,875 | `logs/fade_cut12_vs_cut10.log` |
| 10% x56, 12% x7, 6% x17 in 80 chooser sessions | `logs/fade_band_vs_cut.log` (P4) / `logs/fade_cut12_vs_cut10.log` (P8) |
| exit ladder, peak timing, give-back | `data/fade_exit_study.txt` |
| stop ladder 1.0× vs 1.5×, 84 stops (27%) | `data/fade_stop_study.txt` |
| trim +0.442% t=2.80, both sides, leave-one-month-out, November | recomputed from `data/fade_book_ext.csv` at `session <= 2026-11-18` (symmetric 5% trim = 16 dropped from each tail, n = 294); iid t intervals, session-clustered where stated |
| drop-best-20 −0.132%, worst −10.25%, MRVL concentration | `data/fade_stress.txt` (312-trade run; its trim is +0.374%, t=1.95) |
| pre-market nulls, `pm_at_edge` artefact | `data/pm_ext_report.txt` |
| burst nulls, long book +0.11% | `data/burst_report.txt`, `data/burst_book.txt` |
| SPY kill-switch +0.086% [−0.018, +0.277] | `STRATEGY.md` §9 item 6 |
| stop-at-extreme on 55 trades: 14 fills, −0.46% | `STRATEGY.md` §3 (`gap_go_check.py`) |
| quotes entitlement failure, `HTTP 404: quotes are not on this key's plan` | `logs/fade_spread_measure.log` |
| pooled full book +0.249% [−0.169, +0.668]; ≥6% +0.648% [+0.044, +1.240]; ≥10% +1.095% [+0.079, +2.050]; cell intervals at 2.86 / 9.65 bps | `docs/FOLLOWUPS.md` §7.3 and `logs/gap_closure.log` |

Scripts that would be run, unchanged in logic: `fade_spread_measure.py --nbbo` (T1),
`fade_severity_screen.py` / `fade_cut12_vs_cut10.py` (reported, not re-fitted). T2 and T3
require new files under the repo's convention — no existing script is edited.

# Two papers, and what they do to this book

**Date:** 2026-11-21
**Status:** reading note plus the results of the two tests the reading produced. Nothing in
`STRATEGY.md`, `REVISION.md` or any study script changes. The pre-registered tests here are
**P1** and **P2**, and they are separate from the **T1–T4** in `REVISION.md` §4 — they do not
replace them, and clearing them would not change the tradability question, which is still
cost (T1).

Papers:

1. Baltussen, Da, Lammers & Martens (2021), "Hedging demand and market intraday momentum",
   *Journal of Financial Economics* 142, 377–403.
2. Barbon & Drissi (November 2026, preliminary), "Traders on GPT: AI and cognitive capital
   in financial markets".

---

## 1. Paper 1 — market intraday momentum

### 1.1 What it shows

Across 60+ futures on equity indices, bonds, commodities and currencies, 1974–2020, the
return from the previous close to 30 minutes before the close (`rROD`) predicts the last 30
minutes (`rLH`). Equity index futures: coefficient 4.18, t = 7.29, adjusted R² 2.45%, **OOS
R² 2.88%** — where the first-half-hour version that Gao et al. (2018) used has an OOS R² of
−1.71%.

The mechanism is short-gamma hedging demand, and the paper is unusually direct about it:

- Option market makers are on average net short gamma. On days their net gamma exposure
  (NGE) is negative, `rLH` on `rROD` is 6.63 (t = 4.78, R² 3.58%); on NGE ≥ 0 days it is
  0.82 (t = 1.03, R² 0.05%). The interaction `NGE × rROD` enters at −123.04 (t = −3.42).
- Leveraged-ETF rebalancing is 16.8% of market-on-close volume on a 1% day and 50.2% on a
  5% day (Cheng & Madhavan, cited); the LETF market share interacted with `rROD` adds
  predictive power (1.79, t = 2.20).
- The effect is **transitory**: `rLH` predicts the next three days at −27.98 (t = −2.61), and
  yesterday's last half hour enters today's regression at −6.68 (t = −2.66). Price pressure,
  not news.
- After a 30-minute jump, the index continues into the close in the jump's direction
  (5.16, t = 7.51, R² 4.96%): hedging after a jump is incomplete.
- It stops at the 16:00 cash settlement: the last-15-minute return is predicted in the cash
  index (2.83, t = 3.99) but not in the 16:15 futures (−0.37, t = −0.97).
- Economic size, and the caveat that matters: the `rROD` timing strategy earns 6.86% a year
  at 3.96% vol, **Sharpe 1.73, 55% daily success**, against 0.11 for always-long — but the
  authors state plainly that **transaction costs are not included** and that the strategy
  "might not be exploitable to many investors after accounting for transaction costs". A
  tick-cost version on S&P futures is still positive.

### 1.2 What it changes for us

**It supplies the mechanism for two things we measured and could not explain.**

- Our close exit was justified only by "the close tested best". The paper says the last 30
  minutes is a mechanical flow, which is a reason to expect it, not a coincidence.
- Our losing sessions are index-trend days (`STRATEGY.md` §9 item 6). We tested SPY's first
  five minutes and found nothing (+0.04% vs +0.05%). The paper says the informative variable
  is not the first five minutes but the **cumulative rest-of-day** move — a different
  variable, which we had never tested.

**It also warns that part of our P&L may not be alpha.** We hold 09:35→16:00, straight
through the window the paper says is dominated by delta hedging. That is a factor harvest
until proven otherwise.

### 1.3 What we tested, and what came back

`fade_exit_legs.py` (new file; no existing script touched). 326/326 trades have a full path
in `data/pm_5m`; the leg identity `total = leg1 + leg2 + cross` is asserted against the book's
`pnl` on every trade and holds; cross term mean −0.0009 pp, max |cross| 0.390 pp. Bootstrap
resamples sessions, 10,000 draws, seed 20261124.

| group | n | sess | leg1 (entry→15:30) | leg2 (15:30→close) | total |
|---|---|---|---|---|---|
| full book | 326 | 110 | +0.382 [−0.13, +0.89] | **+0.069 [−0.023, +0.158]** | +0.450 |
| LONG | 161 | 77 | +0.608 [−0.04, +1.22] | **−0.020 [−0.18, +0.14]** | +0.587 |
| SHORT | 165 | 80 | +0.162 [−0.59, +0.92] | **+0.156 [+0.01, +0.32]** | +0.316 |
| first half | 167 | 55 | +0.521 [−0.23, +1.27] | +0.028 [−0.10, +0.15] | +0.545 |
| second half | 159 | 55 | +0.235 [−0.43, +0.91] | +0.112 [−0.02, +0.24] | +0.350 |

**P1 — is the last half hour earning anything? INCONCLUSIVE**, so the runbook is unchanged
and the close stays, but it is not the structural harvest the paper suggests. Mean +0.069 pp
sits inside the dead zone (+0.05 to +0.10) and its interval includes zero. Details that argue
against a flow story: leg2 is positive on 56.4% of trades, is +0.247 in October and negative
in June (−0.159) and August (−0.019), and survives a 5-per-side trim at +0.065. It is +0.0585
through 2026-11-09 and +0.207 on the 23 trades after.

**Correction to what I said earlier, and to a line in `STRATEGY.md`.** The "+0.16%/trade for
the last half hour" is from §5 and was measured on the **55 trades with the stop applied**,
not on the 312- or 326-trade book. On the 326-trade no-stop book the same window is +0.069.
Both are correct on their own samples; the 55-trade number should not be quoted as the
book's closing-flow harvest.

The split by side is the most interesting number here, and it is not in the paper's
cross-section: **shorts keep earning into the close (+0.156, interval off zero), longs give
back (−0.020)**. Read mechanically: our gap-up shorts keep falling in the last 30 minutes
while our gap-down longs keep sliding. That is the paper's mechanism showing up at the
single-name level — the day's direction continuing into the close — and it happens to be
*against the gap* for shorts and *with the gap* for longs. It is also 5 days of asymmetry on
one 110-session sample; treat it as a hypothesis, not a finding.

**P2 — exit 15:30 when the index's day opposes the position? REJECTED.**

| group | n | sess | leg2 | total | median \|SPY ROD\| |
|---|---|---|---|---|---|
| aligned | 128 | 68 | +0.003 [−0.20, +0.22] | +1.093 | 0.45% |
| opposed | 195 | 88 | +0.106 [−0.03, +0.23] | −0.002 | 0.61% |

Aligned minus opposed on leg2: **−0.103 pp [−0.365, +0.188]**; halves +0.003 / −0.215. All
three criteria fail, and the point estimate has the **opposite sign** to the paper's
prediction. The market-level conditioning does not transfer to single-name 09:35 fades. We
keep exiting at the close and we do not build a rule from this.

**The trap in that table, stated explicitly.** The total column — aligned +1.09% versus
opposed −0.00% — looks like a signal and is not one. SPY's rest-of-day through 15:30 is
contemporaneous with our holding period, so it is a description of the P&L, not a predictor
of it. It is the same fact as §9 item 6 (we lose when the index trends against the book),
now measured on 326 trades instead of 18 sessions. Any rule built on it would be look-ahead.
Only the leg2 use was pre-registered, and it failed.

### 1.4 What we cannot take

- **NGE.** Needs OptionMetrics or SqueezeMetrics; we have neither. Any gamma conditioning we
  build is a proxy and will be weaker than theirs.
- **LETF market share.** Needs fund NAV history; not in this repo.
- **Their strategy.** ES/other futures, competing for the same closing liquidity, and their
  own cost caveat. Importing it would also be a different book competing for capital with a
  book that is not yet shown to be tradable.
- **Single-stock gamma evidence.** They cite Barbon & Buraschi (2020) for the individual-stock
  version; reproducing it needs option data we do not have. **This is the citation that
  matters most for us and the one we cannot follow.**

---

## 2. Paper 2 — AI, expertise and hidden fragility

### 2.1 What it shows

A two-round rational-expectations model. Traders produce private-signal precision from AI
tokens, priced linearly at `c`, and from cognitive effort, which is quadratic in effort and
cheaper with expertise `k`. Expertise depreciates at `δ` and is built by practice at rate
`λ`: `k₂ = (1−δ)k₁ + λuᴴ₁`. Because traders anticipate the second round, they use some
cognitive effort even when AI is cheap — but below a threshold
`ĉ = (√(1+2δ) − 1)/λ` expertise still declines. Two consequences:

- **Invariance.** Private-signal precision and price informativeness are identical across
  rounds even as AI's share of information production rises. An observer watching price
  efficiency cannot see the erosion.
- **Fragility.** After an unanticipated AI outage, prices are *less* informative than in an
  economy that never used AI, because the human processing that would have substituted for
  it has depreciated.

Empirics: industry-level efficiency `E = 1 − median(daily return autocorrelation)`, AI
exposure from the November 2022 – March 2023 efficiency trend, eight geopolitical and
technological events, ±6-month windows, 2,886 stacked observations, 32 industries. The
DiD interaction is −0.0089 to −0.0083, event-clustered t −3.42 to −2.95. The authors state
that it does not identify cognitive decay, that exposure is inferred from prior realisations
of the outcome (mean reversion), and that eight clusters is thin.

### 2.2 What it does to our findings: nothing

No number in it touches ours. Its object is market-wide informational efficiency over years;
ours is a 09:35 event edge on 193 large caps over 110 sessions. It has no test we can borrow
(we have no industry panel, no 2010–2025 CRSP, no event design with power), and its
identification is weaker than anything we would accept for a trading decision.

### 2.3 What it changes about how we work — two things

1. **Invariance is a failure mode of our own pipeline.** "Output looks fine while the
   capability behind it erodes" is exactly how an AI-assisted research process fails: a
   number appears, an interval is computed, and nobody would notice a broken input unaided.
   Our defences already exist — the audit chain, the 312/312 sanity gate, frozen legacy
   files, byte-identical refactor checks. The paper's contribution is to make one of them
   **periodic and unaided**: once a quarter, rebuild one book by hand from raw bars, with no
   pipeline, and reconcile. A mismatch stops everything. That is cheap, and it is the only
   directly actionable item in the paper for this desk.
2. **A multi-year risk to the edge, labelled as our extrapolation, not their result.** If
   AI-assisted processing homogenises interpretation, gaps become more correlated and the
   idiosyncratic reversal we trade gets scarcer. Their mechanism is about *news*, not gap
   formation, so this is a leap — but it points at an exposure we have never measured.

### 2.4 The exposure both papers point at

We are, without ever having said so, **long gap dispersion and short systematic gap flow.**

- Paper 1 gives the intraday mechanism for the short leg: when the gaps are one-directional
  the index-level hedging flow runs against us into the close.
- Paper 2 gives a plausible multi-year erosion path for the long leg: homogenisation
  compresses the dispersion our edge feeds on.

**P3, pre-registered design (written 2026-11-21; executed 2026-12-21 — result below).** Per session compute gap breadth — the
signed net gap of the top-20 list, or the share gapping the same way — and test whether the
book's per-session P&L is monotone in it. Decision rule: use for **sizing only**. If the top
breadth tercile's mean is ≤ 0 while the rest is positive, cap total open risk at half in that
tercile. Never change which names are traded. A separate 60-session rolling correlation of
the top-20 gaps is a **monitor**, not a signal: it says whether the long-dispersion leg is
decaying, and it cannot trigger a trade.

**P3 executed 2026-12-21 (`gap_breadth_p3.py`): NO SIZING RULE.** Operational
formulas fixed before the run: directional breadth B = |Σ sign(gap)| / n per
session on the traded fade rows; sessions sorted by (B, date) and split into equal
terciles; session P&L = mean trade pnl; session bootstrap 10,000 draws, seed
20261221. Book (114 sessions): low B mean +0.166%, mid B +0.461%, top B (B = 1)
+0.451%; Spearman rho +0.058 [−0.127, +0.242]; top minus rest +0.137%
[−1.031%, +1.245%]. Era (60 sessions): top B −0.624%, rest −0.399%, rho −0.035
[−0.289, +0.213]. Forward (15 sessions): top +0.015%, rest +0.588%, rho −0.355
[−0.748, +0.184]. The pre-registered condition (top tercile ≤ 0 and rest > 0) is
not met, so no sizing rule follows. Monitor (no trigger): trailing 60-session mean
breadth 0.682 (book), 0.764 (era); top-20 candidate directional share 0.550, gap
SD 6.52pp at the book end. No rule, book, threshold or ledger changed. Sources:
`data/gap_breadth_p3.txt`, `data/gap_breadth_p3.csv`, `logs/gap_breadth_p3_1221.log`.

**P3 monitor series, 2026-12-22 (`gap_breadth_monitor.py`).** The design's
60-session monitor is now a stored per-session series (`data/gap_breadth_monitor.csv`,
`data/gap_breadth_monitor.txt`) with P3's own formulas: traded-row breadth and
signed share for book, era and forward, and the top-20 candidate directional
share and gap SD where the ranks file covers the session (85 book sessions; no
ranks file for era or forward). It is a step in `refresh_forward.py` and
`run_checks.py`; the forward cross-check applies while the forward book holds
15 sessions and is printed as an extended reading when the book grows (labelled
amendment in the script, no threshold or trigger). The last trailing values match the published
P3 monitor to the printed decimal: book 0.682 / −0.109, era 0.764 / +0.146,
forward (15 sessions) 0.773 / +0.062, top-20 candidates 0.550 / 6.52pp. It has
no threshold and no trigger; it cannot change a trade.

---

## 3. Discipline for using either paper

1. **No entry-rule changes.** The gap cut has had four passes over this book; a fifth would
   be mining, and the papers do not give us a new entry variable anyway.
2. **Exit and sizing only, and pre-registered.** P1 and P2 were written down before the first
   run and their thresholds were not moved afterwards. P2 was rejected and stays rejected.
3. **Do not quote a contemporaneous split as a signal.** The aligned/opposed total column is
   the clearest example in this repo of a number that looks like alpha and is a description.
4. **Do not let our no-decay halves (+0.42% / +0.61%) stand against paper 2.** Six and a half
   months says nothing about a mechanism that operates over years.
5. **Label the provenance.** Where a claim is the paper's, cite it; where it is our
   extrapolation (the dispersion story), say so.

---

## 4. Sources

| claim | source |
|---|---|
| leg decomposition, P1/P2 results | `logs/fade_exit_legs.log`, `data/fade_exit_legs.csv`, `data/fade_exit_legs_summary.csv` |
| leg identity and the 5-minute cache | asserted in `fade_exit_legs.py`; `data/pm_5m/` (identical to `data/cache_ext/`, paired diff 0.0000, entry price exact 326/326) |
| 55-trade exit timing (+0.79 / +0.94 / +0.95) | `STRATEGY.md` §5, measured with the stop applied |
| index-trend loss sessions | `STRATEGY.md` §9 item 6 |
| paper 1 figures | Baltussen et al. (2021), Tables 2–12 and §3–4 |
| paper 2 figures | Barbon & Drissi (2026), §2–5, Tables 1–2 |

Scripts: `fade_exit_legs.py` is new and edits nothing existing. It imports only
`fade_common.clustered` and `read_book`. Runtime ~14 s.

---

## 5. Correction (2026-11-24) — the ≥10% "2× drag" secondary is withdrawn

**This is a labelled retraction of a secondary result, not of any T2 number.** The claim
being withdrawn is the one recorded in commit `ffe98c4` and implied by the band table of
`data/fade_vwap_volume.txt`: that trades gapping ≥10% pay **2.36× the book's signed entry
drag** (+25.09 bps vs +10.65 bps). The measurement behind it is unchanged and
reproducible; what fails is the claim built on top of it.

`fade_vwap_severity_check.py` wrote its pass rule into the docstring before the run: the
ratio stands only if (a) the 10%-trimmed ratio is ≥ 2.0, (b) the leave-one-out minimum is
≥ 1.75, and (c) the bootstrap 5th percentile of the ratio of means is ≥ 1.25.

| leg | result | threshold | verdict |
|---|---|---|---|
| (a) 10%-trimmed ratio | 2.86× | ≥ 2.0 | PASS |
| (b) LOO min ratio (both means recomputed) | 2.16× | ≥ 1.75 | PASS |
| (c) bootstrap 5th pct of the ratio | **0.26×** | ≥ 1.25 | **FAIL** |

It is not a single-outlier artifact: the median ratio is 3.23×, the 20% trim is 2.86×,
and no one trade takes the ratio below 2.16× (tightest case, dropping CDW 2026-08-05).
What kills it is **precision**. The group's signed drag has sd 105.2 bps against a mean of
25.1 on n=65; the 95% interval for the ratio is [−0.21×, +11.31×] and P(ratio < 1) =
0.152. The five largest trades hold 73% of the group's signed total — drop them and the
remaining 60 average +7.42 bps, 0.70× the book.

There is also **no monotone severity gradient**, so "≥10%" is a pooling artifact rather
than a threshold:

| band | n | mean drag (bps) | ratio to book |
|---|---|---|---|
| 10–12% | 25 | +30.29 | 2.84× |
| 12–15% | 16 | −25.39 | −2.38× |
| 15–25% | 16 | +1.09 | 0.10× |
| >25% | 8 | +157.76 | 14.81× |

Spearman ρ(\|gap\|, drag) ≈ 0 over the whole book (+0.017; ≈+0.03 with ties handled
explicitly). Two adjacent bands carry opposite signs, and the whole ratio is carried by
eight trades above 25%.

**What stands.** T2's measured entry cost — +10.65 bps signed, [−1.82, +23.27] — and the
re-priced book at the floor (+0.316%) and at stress (+0.164%) are untouched. **What does
not stand.** Any use of "≥10% trades pay 2× the drag" as a rule, as a severity story, or
as a reason to size up wide gaps. Severity stays a region (≈6–15%), not a monotone
quantity, and the 6% cut remains the only multiplicity survivor.

Sources: `fade_vwap_severity_check.py`, `data/fade_vwap_severity_check.txt`,
`logs/fade_vwap_severity_check.log`. Bootstrap 20,000 independent resamples of each mean,
seed 20261124. Nothing in `STRATEGY.md`, `REVISION.md` or any legacy script changes.

### 5.1 Band battery (2026-11-24) — the ≥6% cut carries no drag premium either

The same pre-registered battery from §5, run on the ≥6% cut and on the 3–5%, 5–10% and
6–10% bands (`fade_band_robustness.py`; report `data/fade_band_robustness.txt`). The ≥10%
row reproduces §5 exactly (2.36×, 10% trim 2.86×, LOO min 2.16×, FAIL), so this is the
same harness, not a looser one. Bands overlap by construction and are separate
populations; their counts are not additive.

| band | n | mean drag | ratio to book | 10% trim | LOO min | boot 5th | premium |
|---|---|---|---|---|---|---|---|
| 3–5% | 117 | +7.84 | 0.74× | 0.87× | 0.62× | −0.29× | FAIL |
| 5–10% | 144 | +6.41 | 0.60× | 0.37× | 0.50× | −0.43× | FAIL |
| 6–10% | 100 | +3.94 | 0.37× | −0.00× | 0.19× | −0.93× | FAIL |
| ≥6% | 165 | +12.27 | 1.15× | 1.06× | 1.09× | 0.06× | FAIL |
| ≥10% (control) | 65 | +25.09 | 2.36× | 2.86× | 2.16× | 0.23× | FAIL |

The 6–10% band is where the ≥6% figure comes from, and it does not pay the book's drag:
mean +3.94 bps against +10.65, median +0.54 against +5.04, ratio 0.37× the book (0.29×
the rest of the book), 10% trimmed mean −0.01 bps (ratio −0.00×), 20% trim −0.21, LOO
0.19–0.48×, bootstrap 95% [−1.42×, 3.13×], P(ratio < 1) = 0.789. It is worse than the
print on 51 of 100 trades — a coin flip — and its total drag is +394.0 bps, of which one
trade (top 1) is 52.5%; drop the top five and the remaining 95 average −5.17 bps. Drag in
this band is ~0 with the sign undetermined.

The ≥6% aggregate is the ≥10% tail in disguise. Its +2024.6 bps of signed drag is
**+1630.6 bps (80.5%) from the ≥10% trades**, which are 39.4% of the bucket; the whole
6–10% part contributes +394.0 (19.5%). The ≥6% bucket fails the premium test on
precision as well: ratio 1.15×, 10% trim 1.06×, LOO 1.09–1.22×, bootstrap 95%
[−0.18×, 5.37×], 5th percentile 0.06×, P(ratio < 1) = 0.425. So **+12.27 bps is the
≥6% aggregate, not the cost of a 6%-and-up entry, and must never be quoted as one.**
Equivalently: entry cost does not penalise the 6–10% entry, it slightly favours it; the
penalty that makes ≥6% look expensive belongs to the ≥10% tail.

Drag is not monotone across bands. Band means run 3–5% +7.84, 5–6% +12.03, 6–8% +6.40,
8–10% +0.39, 10–12% +30.29, 12–15% −25.39, 15–25% +1.09, >25% +157.76; 3 of the 7
adjacent steps are negative. Spearman ρ(|gap|, drag) = +0.031 (session-clustered 95%
[−0.100, +0.161]) over ≥3% and +0.092 [−0.100, +0.165] over ≥6%; the OLS slope over ≥6%
is +2.51 bps per gap point, [−0.05, +4.32]. Gaps do not price a drag gradient, so no band
cut can be justified by one.

The 6% cut itself is unchanged and still rests on the net-edge multiplicity result. What
this removes is the last drag-based reason to keep it, and the licence to describe the
≥6% bucket's entry cost with the ≥10% number. Sources: `fade_band_robustness.py`,
`data/fade_band_robustness.txt`, `logs/fade_band_robustness.log`; bootstrap 20,000 draws
for ratios, 10,000 session-clustered draws for ρ and the slope, seed 20261124.

**Note (2026-11-27) — one corporate action sits inside the wide-gap bands.** Every table and
verdict above is left exactly as published; this records where a split, not a gap, is what the
band boundary read. Two splits fall inside this book's 2026-05-04..2026-11-24 window.

CRWD split 4:1 for the 2026-07-02 session. The book's own row that day carries `gap_pct`
−75.24%: the prior close is unadjusted at 772.45 and the 09:30 print is 191.255, a ratio of
4.04, so the row is a split signature and nothing else. It is the widest |gap| in the
344-trade book by a factor of 2.1 (next is PTC 2026-10-05 at 35.94%), and it is one of the
eight trades behind the `>25%` row of the table above, with drag +77.02 bps. That row's FAIL
survives the trade's removal rather than depending on it: +77.02 bps is 6.1% of the band's
+1,262.1 bps of signed drag, and dropping it moves the band mean from +157.76 to +169.29 bps
and the ratio from 14.81× to 15.90×.

SNDK split roughly 9.5:1 effective 2026-11-20 (prior close 754.99, that day's close 79.28,
9.52×). The split session is not a fade-book trade. The book's next SNDK row, 2026-11-23, is
computed wholly inside the post-split series (79.28 → 98.585, +24.35%), so its gap is real and
it sits in the 15–25% band of the current book; what the split does distort is SNDK's RVOL
baseline across 2026-11-20, which feeds the scanner, not this band table.

What this does not license: reading CRWD's −75.24% as a severity observation, or comparing
any SNDK price statistic that spans 2026-11-20 without adjusting. The fix, if these bands are
ever re-run for publication, is a split adjustment on the daily bars applied to the whole book
at once before `gap_pct` is computed, not a patch to this one row; it is not made here,
because it would move figures that are already published. The counts quoted above (`n=65` for
≥10%, `n=8` for `>25%`) come from the 326-trade `data/fade_vwap_volume.csv` source behind that
run, not from the 344-row book on disk today.

Sources: `data/fade_book_ext.csv`, `data/fade_vwap_volume.csv`, `data/cache_ext/1d_CRWD.json`,
`data/cache_ext/1d_SNDK.json`. The same 4:1 step appears in the ORB record (`CRWD` 2026-07-02
exits at 193.67 against 772.45 the session before), and no ORB statistic here is split-adjusted
either.

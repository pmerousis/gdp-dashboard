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

**P3, still open, pre-registered design (not run).** Per session compute gap breadth — the
signed net gap of the top-20 list, or the share gapping the same way — and test whether the
book's per-session P&L is monotone in it. Decision rule: use for **sizing only**. If the top
breadth tercile's mean is ≤ 0 while the rest is positive, cap total open risk at half in that
tercile. Never change which names are traded. A separate 60-session rolling correlation of
the top-20 gaps is a **monitor**, not a signal: it says whether the long-dispersion leg is
decaying, and it cannot trigger a trade.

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

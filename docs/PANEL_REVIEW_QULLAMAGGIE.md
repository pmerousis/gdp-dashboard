# Panel review — Qullamaggie "Model Book" (momentum playbook)

**Reviewed:** *Qullamaggi Model Book* — 130 pp, ~5 pp of rules and quotes, 53 annotated chart
case studies, 0 tables, 0 statistics.
**Against:** our gap-band fade book (312 trades / 106 sessions / 190 symbols, 2026-05-04 .. 2026-11-11;
gross +0.390%, net +0.21%, CI [-0.30, +0.74], win 51.9%, PF 1.32) and the four fade studies.
**Panel:** Head of Research, Strategy, Statistics/Risk, Execution. Chair's verdict in §9.
**Status:** paper-trade. Nothing here is a licence to size up.

---

## 0. What the document actually is

A slide deck, not a paper. Its evidentiary content is ~5 pages: a momentum screen
(1/3/6-month gainers, ADR ≥ 4%, dollar volume ≥ $5–10M, ≤ 50–60 names), a market-regime gate
(index 10-day above 20-day and both rising → trade; 10 below 20 → stand down), a long-only
breakout entry (high-tight-flag / VCP, buy the opening-range high), and a scale-out exit
(initial stop at the entry day's low, sell ⅓–½ after 3–5 days, move stop to breakeven, trail the
first close below the 10-day MA). The other 125 pages are 53 chart studies, eight of them BTC/ETH.

There is no sample, no base rate, no win/loss count, no cost model, no out-of-sample period and no
failed-setup ledger. Every quantitative claim in it ("ADR 4%", "10-day MA") is a practitioner
convention asserted from experience, not a measured distribution.

**This matters for how we read it:** it is a *hypothesis generator of unusually high quality* —
someone with a real, long, observed track record describing a coherent mechanism — wrapped in
evidence that would not clear our own bar for a single filter. It should enter our process as
design input, never as a result.

---

## 1. Head of Research — evidentiary value

**Grade: unusable as evidence, useful as priors.** Specific defects:

1. **Selection on the dependent variable.** 53 studies, essentially all large winners (APPS, CELH,
   CVNA, NVAX, TSLA, AMD, SHOP, ZM, PTON…). Failures appear only as captions ("Didn't go when it
   should have"; "Doesn't go anywhere but its a good setup"; "More failure prone"), never counted.
   A playbook that teaches pattern recognition from winners cannot tell you the base rate of the
   pattern, and the base rate is the entire question.
2. **Era and venue.** Nearly all studies are 2016–2020 US momentum names, with 2020
   (COVID liquidity, retail-flow, retail-option era) heavily over-represented, plus crypto.
   That is one regime, and not the regime of our sample.
3. **Survivorship inside the setups.** The names were selected *because* they ran several hundred
   percent. Any 20-day MA rule looks brilliant when applied retrospectively to a stock known to
   have quadrupled.
4. **Costs and capacity absent.** No spread, borrow, slippage or size limits. Sizing guidance
   (25% of account in one name, up to 50% in one trade) is inconsistent with our 10k-notional,
   20-name, high-correlation setup.
5. **Unfalsifiable phrasing.** "almost like cheating", "guaranteed", "you will make millions".
   Anything that cannot lose is not a hypothesis.

None of this is a criticism of the trader — a discretionary practitioner has no obligation to
publish base rates. It is a statement about what we can *import*: the structure of the idea, not
its parameters.

---

## 2. Strategy — the uncomfortable finding: this is our counterparty's book

We fade the day's most active gap extensions in the S&P 500 at 09:35. He buys the continuation of
momentum out of tight bases, on exactly the kind of high-ADR, high-dollar-volume, high-relative-volume
names our scanner surfaces. Our SHORT leg (n=163, net +0.13%) is, mechanically, selling to the
buyers his system describes.

That reframes the deck's value. It is not a competing edge — it is a **description of the flow on
the other side of ours**, and it makes three of our own results legible:

| our result | deck's implied reading |
|---|---|
| Give-back from MFE to close: mean 2.61pp, median 2.13pp | "The first part of the breakout is the most predictable — sell into it." Consistent. Intraday extension decays. |
| MFE median clock 10:20; MAE median clock 10:07; MAE-first 54.5% | The morning is a fight over the opening range. Our book is paid for absorbing the first 45 minutes of that fight. |
| Fixed profit targets lose (−0.04 to −0.20pp vs holding); 10:00 exit ≈ close (−0.02pp) | Partially at odds with "sell into the first part". He sells into strength *after 3–5 days* on a multi-day hold; we hold 6.5 hours. Different horizon, no direct contradiction — but it does say our targets are truncating a tail we have measured: top-5 trades = 47.0% of gross P&L, top-10 = 77.9%. |

And one point of genuine agreement that we should not dismiss: **both books are tail-driven.**
His "catch a few of these and they grow your account exponentially" and our
"drop the best 20 of 312 and the mean goes to −0.13%" are the same statement about the same
underlying process. He states it as a feature; we should read it as our primary risk.

---

## 3. Statistics / Risk — what the deck can and cannot settle

It cannot settle anything for us, and neither can our own sample settle anything for it:

- Our mean is +0.390% gross with a session-clustered CI of [−0.13, +0.92] and t = 1.45.
  We cannot distinguish our book from zero, let alone rank two exit rules.
- The deck's central claim (momentum continuation out of contraction) requires a trend regime.
  Our 106 sessions contain no 2020-style momentum tape. **The deck's main claim is
  structurally untestable in our sample** — that is the single most important line in this review.
- Our regime exposure: 106 sessions in one volatility cluster. Any regime-gate conclusion we draw
  is a statement about May–November 2026.

Where the deck is useful to risk is qualitative and specific: it says the failure rate of
breakouts rises *before* the index tops, i.e. regime state is observable in real time in the
setup flow rather than in the index itself. That is a falsifiable, cheap idea (see §5, T3).

---

## 4. Already tested on our own data — the deck's screens, measured

We have run ADR, EMA alignment, ADX and breadth against our own trades. Two samples, both
smaller than the fade book, but the signs are consistent and all of them point the wrong way for
a fade:

**`filter_research.py`** — 419 trades / 21 sessions (Oct 2026), baseline +0.005%/trade:

| rule | avg %/trade | vs baseline |
|---|---|---|
| ADX14 < 20 (range regime) | **+0.230** | **+0.225** |
| ADR14 ≥ 3% | −0.140 | −0.145 |
| ADR14 ≥ 4% | −0.185 | −0.190 |
| EMA20 aligned (trade with daily trend) | −0.161 | −0.166 |
| EMA20 + ADR ≥ 3% | −0.475 | −0.480 |
| breadth 55% aligned | −0.093 | −0.098 |

**`subset_study.py`** — 258 trades / 21 sessions, baseline −0.11%/trade:
`range_vs_adr` 0.65–1.09×ADR is the worst bucket (−0.52%, PF 0.64); the extremes (≤0.47× and
≥1.09×) are the least bad. ADR quartiles are non-monotone.

Two conclusions the panel is confident in:

1. **"High ADR is gold" is sign-dependent and, for us, false.** Every ADR cut we have measured is
   negative for the fade. The economic reason is clean: ADR is a *volatility budget*, not a quality
   score. For a trend entry, a larger ADR multiplies the payoff. For a fade, the same ADR widens the
   adverse excursion faster than it widens the reversion — our own MAE/MFE data says the adverse
   side arrives first 54.5% of the time and the MAE 5–100% bucket closes green only 2% of the time.
2. **The one variable that does matter is regime — and the deck and our data agree on the variable,
   with opposite signs.** Our best filter is ADX < 20 (range/chop, +0.23). The deck's gate is
   "trend up or stand aside". Both say the same thing: these setups are regime-conditional. For a
   fade book the profitable regime is the mirror of his.

---

## 5. What it actually adds — three items, ranked

### T1. Volatility-normalised stops (highest value, directly addresses a gap of ours)
The deck's stop rule is: never wider than 1 ADR, usually ~½ ATR — a *volatility* dimension. Our stop
ladder is in fixed % of the opening range (1.0×, 1.5×), and the result is flat: 1.0× fires on 84
trades (27%) and the net effect of stopping is **−5.3pp**; 1.5× fires on 43 and costs **−6.1pp**;
1.5× helped 23 and hurt 20. Flatness in opening-range units is consistent with our stops being
mis-specified in the wrong dimension — the opening range is itself a volatility proxy, but a single
bar's range is a noisy one. We have not tested the ladder normalised by daily ADR/ATR.
The `subset_study` `range_vs_adr` quartiles are a hint in that direction (the 0.65–1.09× bucket,
i.e. trades whose opening range has already consumed a full daily range, is the worst at −0.52%).
**Test:** re-run the existing stop ladder with stops at 0.5×, 0.75×, 1.0× and 1.5× **ADR14**,
holding everything else identical. Cheap, no new data, reuses `fade_common.stop_exit`.

### T2. Regime gate as a *precondition*, not a filter (medium value, cheap)
Our `filter_research` tested EMA alignment per-trade. The deck gates *the whole session*: trade
only when the index's 10-day is above its 20-day and both slope up. We have never tested a
session-level gate on the fade book — whether days when SPY/QQQ are in a 10>20 uptrend produce
worse fade trades. Given our per-trade alignment result (−0.166), the prior is that the gate helps
us in its *inverse* form: fade best when the index is not trending.
**Test:** split the 106 sessions by SPY 10/20 state at 09:30 and report the fade mean in each.
This is a descriptive, no-look-ahead split and it either shows a spread or it does not.

### T3. Breakout-failure rate as a real-time regime signal (speculative, interesting)
"If the fail rate on setups rises, the market is near a top" is a flow-based regime observer, and
we have a natural instrument for it: our own scan. The share of our top-20 rvol names whose
opening extension *reverses* (our MAE-first fraction) is a same-day, observable breadth-of-failure
measure. If it leads index weakness, it is a conditioning variable no index MA does.
**Test:** rolling 10-session MAE-first fraction vs. next-5-session SPY return. 106 sessions is too
short to conclude anything; treat as a data-collection item for the forward book, not a study.

### Not added (explicitly rejected)
- **ADR ≥ 4% screen.** Measured negative for us (§4). Adopting it would have cost 0.19pp/trade.
- **25% single-name sizing, 4–5 names, no stop wider than 1 ADR for an intraday fade.** Our book is
  10k notional across 20 names that gap together; concentration on a high-rvol day is a factor bet.
- **"Sell ⅓–½ after 3–5 days, trail the 10-day."** Untestable: our median holding period is
  6.5 hours and 100% of trades are flat by the close. Importing the *spirit* (scale out into
  strength) is already refuted for our horizon by the target study (−0.04 to −0.20pp).
- **All chart-pattern material.** 53 studies, no base rates. Nothing to implement, nothing to falsify.

---

## 6. Scorecard

| dimension | score | note |
|---|---|---|
| Data / sample | 1 / 5 | no sample, no period, no counts |
| Statistical rigour | 1 / 5 | no base rates, no costs, no OOS, selection on winners |
| Mechanism / coherence | 3 / 5 | internally consistent, economically plausible, regime-aware |
| Actionability | 4 / 5 | unusually specific rules — screen, gate, stop, exit all operational |
| Relevance to our book | 3 / 5 | sign-inverted, but supplies the counterparty's logic and one untested normalisation |
| **Overall as evidence** | **1 / 5** | would not clear our own bar for one filter |
| **Overall as design input** | **4 / 5** | generates three concrete, cheap tests |

---

## 7. What the panel would say to the desk in one minute

It adds no evidence and one genuinely useful idea. The idea is that our stops are specified in the
wrong dimension: we have been laddering fixed percentages of a single noisy bar when the deck's
practitioner convention — and our own `range_vs_adr` bucket — both point at daily volatility as the
right unit. Everything else it says either inverts for a fade (ADR, trend alignment) or cannot be
tested at our horizon (multi-day scale-outs). Read it as the opposition's playbook: it tells us
who is buying what we sell, and it explains why our book is a tail business.

The strongest caution is not about the deck, it is about us. We are reviewing a 53-example
survivorship catalogue with a 312-trade book whose CI contains zero, in a 106-session sample with no
momentum regime in it. We are not in a position to grade anyone's base rates. What we can do is
adopt the one normalisation it suggests and keep collecting.

---

## 8. Limits of this review

- The deck is a compressed 40 KB text extraction; chart images were not readable, so pattern
  definitions were taken from the captions only.
- Our two filter samples (419 and 258 trades, 21 sessions) are *earlier* samples than the 312-trade
  fade book and use the bias+doji stop entry, not the current fade entry. They are directionally
  informative, not decisive; the ADR and alignment signs should be re-confirmed on the 312-trade
  book before being treated as settled.
- Nothing here re-runs a study. T1–T3 are proposals, not findings.

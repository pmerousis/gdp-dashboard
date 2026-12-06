# The next three: the airlock, the ruler, and the paper's own rule

**Date:** 2026-12-05
**Status:** three follow-ups implemented as new files, each with its decision
rule written in its docstring *before* the run. No scanner, settler, filter,
existing study or `data/fade_book_ext.csv` was edited, and no pre-registered
threshold in `REVISION.md` §4 was changed. Nothing was pushed.
**Book:** `data/fade_book_ext.csv` — 344 trades, 114 sessions, 196 symbols,
2026-05-04 .. 2026-11-24. The universe test uses `data/cache_ext`
(`5m_*.json`, 503 symbols, full regular hours, 2026-05-04 .. 2026-11-25).

| # | question | verdict in one line |
|---|---|---|
| 1 | what do the five minutes between the 09:30 auction and our entry own? | **AUCTION ONLY**: 84.4% [71.2, 103.6] of the reversal that occurs is behind us at 09:35 — but only 32.4% of the gap reverses at all, so the book earns the remainder (+0.416%), and the paper's overnight rule owns the other 27.3% |
| 2 | is the ruler's iid-sessions assumption true? | **RULER HOLDS** for the fade (inflation 1.075, Ljung-Box p 0.818); **RULER WIDENS** for the ATR and burst books (1.35 / 1.26, p 0.000 / 0.042) — and the fade's interval spans zero at *every* cost |
| 3 | does Baltussen et al. (2021) replicate on our own window? | **NO REPLICATION**: SPY b1 −0.0115, Newey-West t −0.23 over 142 sessions; the cross-section is a weak positive (b1 +0.0087, t 1.27, 58.5% of names positive) and the 15:30 rule loses even at the floor |

Files: `fade_airlock.py`, `fade_dependence.py`, `momentum_universe.py`; outputs
`data/fade_airlock.txt`, `data/fade_dependence.txt`,
`data/momentum_universe.txt`. Run times ~4 s, ~6 s, ~22 s.

---

## 1. The airlock — what the five minutes before our entry own

**Script:** `fade_airlock.py` · **output:** `data/fade_airlock.txt`

Every earlier entry study re-prices a fill *inside* 09:35–09:40
(`fade_entry_fills.py`, `fade_vwap_1m.py`, `t2_limit_fills.py`) and every path
study looks *after* entry (`fade_1min_study.py`, `fade_exit_legs.py`). The five
minutes between the opening auction and the entry were unmeasured on all 344
trades. This splits the event, all from prices on the tape at each step:

    gap      = sign * (open / prev_close - 1) * 100      prior close -> 09:30
    airlock  = sign * (entry / open      - 1) * 100      09:30 -> 09:35
    rest     = sign * (exit  / entry     - 1) * 100      09:35 -> close

**Fidelity first, and it is exact.** `prev_close` is recovered from the book's own
row, `open / (1 + gap_pct/100)`. All 344 trades are priced, none skipped: the
first bar's close equals the book's `price` to **0.0 bps** on every row, and the
`rest` leg equals the book's `pnl` to **0.00e+00 pp**. The three legs telescope
to the event return with no cross term, unlike the 15:30 split.

| leg | mean | 95% CI (sessions) | what it is |
|---|---|---|---|
| gap | **−8.207%** | [−9.236, −7.295] | prior close → 09:30 auction; adverse by construction |
| airlock | **+2.243%** | [+2.058, +2.426] | 09:30 auction → our 09:35 entry |
| rest | **+0.416%** | [−0.066, +0.893] | our entry → close (the book's own pnl) |
| event | **−5.536%** | [−6.527, −4.570] | prior close → close |

Read with the gap, not instead of it: of the 8.21% mean |gap|, **32.4% reverses at
all** by the close; **27.3%** of the gap reverses before our entry and **5.1%**
after it. The capture share is 84.4% [71.2, 103.6] of the reversal that occurred,
and 267 of 344 trades had their reversal before the entry.

**Pre-registered verdict: AUCTION ONLY.** The share of the reversal that occurs is
at least 80% behind us at 09:35. Its scope matters and is stated under the
verdict in the output: this is a share of the reversal, not a claim that the
reversal is complete — most of the gap never closes. The desk does not trade the
paper's move; it trades the 5.1% of the gap that is left.

**Secondary, no verdict.** The share is the same on both sides (LONG 83.2% [68.5,
107.8], SHORT 85.5% [66.4, 121.5]) and falls with the gap band — 3–6% 109.0%
[82.8, 162.0], 6–10% 83.3% [64.5, 121.9], ≥10% 63.3% [50.4, 83.5], where 27.2%
of the gap reverses at all. That ordering is a hypothesis for the forward log, not
a change to any rule.

**What it changes for the desk.** The two literatures are not one trade on one
horizon: the paper's rule earns the first 27.3% of the gap, the desk earns the
5.1% that is left, and the two are complements, not substitutes. That is the
honest reading of the earlier "19 of 344 overlap" (which is not re-defined here —
its own definition lives in its own file, and a second definition would make the
two numbers disagree). It also puts a measured number on the entry time: any
proposal to move the entry starts from +2.243% over the five minutes before it,
not from the modelled 0.22%/5 min delay in `REVISION.md` §5 — different five
minutes, so T2 is not repriced here, but a second five-minute delay is unlikely
to be as cheap as a linear curve assumes.

---

## 2. The ruler — are consecutive sessions independent?

**Script:** `fade_dependence.py` · **output:** `data/fade_dependence.txt`

Every interval this desk has published resamples *sessions* and treats the draws as
independent (`fade_common.clustered`). No file in the repo tested whether
consecutive sessions are independent: `autocorr`, `HAC`, `Newey` and `block
bootstrap` appear nowhere. This measures dependence, not a new strategy — lag 1–5
autocorrelation and Ljung-Box Q, a Newey-West SE, and moving-block bootstraps over
sessions (b = 1, 5, 10, plus a stationary bootstrap with mean block 5, 10,000
draws, seed 20261205). b = 1 reproduces the published interval, so the inflation
is MB(5)/MB(1) on the same statistic.

| book | sessions | mean | ACF(1) | Ljung-Box p | inflation | SB/iid |
|---|---|---|---|---|---|---|
| fade (gap fade) | 114 | +0.359%/session | +0.081 | 0.818 | **1.075** | 1.088 |
| ATR trend | 141 | −1.461%/session | **+0.400** | **0.000** | **1.347** | **1.521** |
| burst | 111 | −0.448%/session | +0.235 | **0.042** | **1.260** | 1.287 |

The fade's SE barely moves: iid 0.2576, NW 0.2762, MB(1) 0.2587, MB(5) 0.2781,
MB(10) 0.2766, stationary 0.2804.

**Pre-registered verdict: RULER HOLDS for the fade** (inflation < 1.25, |ACF(1)| <
0.20, Ljung-Box p > 0.10). **RULER WIDENS for the ATR and burst books**: their
published session-clustered intervals are too narrow and must be re-quoted with
the stationary bootstrap. That is a statement about two books already documented as
nulls, so it changes their intervals, not their verdicts.

| fade at | net mean | 95% CI (b = 5 sessions) |
|---|---|---|
| gross | +0.416% | [−0.102, +0.945] |
| 18 bps | +0.236% | [−0.290, +0.758] |
| measured floor (2.86 bps) | +0.387% | [−0.126, +0.917] |

**Correction that follows from the table, not from dependence.** The fade's
full-book interval spans zero at *every* cost, including the measured floor, and
the dependence audit says that is not an artefact of the bootstrap: the ruler
holds for this book. T1's decision rule is satisfied only when *both* halves hold
— mean cost ≤ 20 bps **and** the full book's clustered interval excludes zero —
so the interval half is **not met**, and the "TRADABLE at all three costs" line in
`docs/FOLLOWUPS.md` §2 is the cost-band half of the rule, not the whole rule.
This file recorded that on 2026-12-05; the fix was carried into `FOLLOWUPS.md` §2 and
`REVISION.md` §4 T1 on 2026-12-06, with the rule itself unchanged.

---

## 3. The paper's own rule — Baltussen et al. (2021) on the whole universe

**Script:** `momentum_universe.py` · **output:** `data/momentum_universe.txt`

The panel's two BALT cells are *legs of our own fade trades* (entry → 15:30,
15:30 → close). The paper's rule is market-level intraday momentum: the first
half hour predicts the last half hour. That rule had never been run on data the
repo owns. It is run now on `data/cache_ext`, 503 symbols, regular hours:

    r_first = close(09:55) / open(09:30) - 1      the first half hour
    r_last  = close(15:55) / open(15:30) - 1      the last half hour
    r_prev  = the previous session's r_last
    overnight = open(09:30) / previous session's close - 1

**Fidelity:** 70,866 symbol-sessions, 503 symbols, 142 sessions; a session is
kept only if all four timestamps exist, and nothing is interpolated.

**P — the paper, as published (SPY, session level).** n = 142 sessions. b1 on
`r_first` **−0.0115** (SE 0.0508, Newey-West t at lag 4 **−0.23**); b2 on
`r_prev` +0.0189 (t +0.23); b3 on `overnight` −0.0355 (t −1.45).

**T — would the paper's rule have traded?** At 15:30 take the sign of `r_first`,
exit at the close: gross **−0.0019%** [−0.0280, +0.0255], hit rate 47.9%; net at
18 bps **−0.1819%**; at the floor **−0.0305%** [−0.0570, −0.0035]; **break-even
cost −0.2 bps round trip**.

**S — scale, no separate verdict.** Pooled over 70,866 symbol-sessions, b1 on
`r_first` **+0.0087** (session-clustered SE 0.0069, t **+1.27**). Per name, 501
names with at least 60 sessions: median b1 +0.0090, **58.5% positive**, 38 with
t > 2. The pooled rule at 18 bps is **−0.1726%** [−0.1850, −0.1600].

**Pre-registered verdict: NO REPLICATION.** b1 is not positive with a Newey-West t
above 2 on SPY, so the decision rule's first cell fails and T's number is moot —
which is the point: at this window the paper's market-level relation is not in the
data, and the rule loses money before cost. The cross-section's weak positive
t = 1.27 is reported for scale and carries no verdict, as pre-registered.

**What it changes for the desk.** Do not build a second book on this paper. The
panel was right to call the mechanism paper the more interesting one and to keep
the rule out; this is the first actual test of the rule and it is a null on the
window we trade. It is one trial in the ledger and is **not** folded into the 433
already booked, because folding it in after the fact would change the
multiple-testing accounting without a pre-registered trial count.

---

## 4. Sources

| claim | source |
|---|---|
| 344 trades / 114 sessions / 196 symbols, `pnl` gross | `data/fade_book_ext.csv` |
| airlock legs, exact first-bar close and rest == pnl | `python3 fade_airlock.py`; `data/fade_airlock.txt` |
| 84.4% share, 32.4% / 27.3% / 5.1% gap shares, band table | `data/fade_airlock.txt` |
| fade inflation 1.075, ATR 1.347, burst 1.260, Ljung-Box p | `data/fade_dependence.txt` |
| all three fade intervals span zero | `data/fade_dependence.txt` |
| T1's two-part rule, "TRADABLE at all three costs" | `REVISION.md` §4 T1 and `FOLLOWUPS.md` §2 |
| SPY b1 −0.0115, t −0.23, rule net, break-even −0.2 bps | `data/momentum_universe.txt` |
| pooled b1 +0.0087, t 1.27, 58.5% of names positive | `data/momentum_universe.txt` |
| 70,866 symbol-sessions, 503 symbols, 142 sessions | `data/cache_ext/5m_*.json` |

## 5. What this file does not do

- It does not update `reports/papers.html` or `paper_panel.py`: the panel's BALT
  cells are still legs of our trades and the market-level test is not a cell in it.
  Adding one would change the page's cell count and its "2 of 21" line, which is a
  decision for the page's owner, not a side effect of a study.
- It does not edit `REVISION.md` or `FOLLOWUPS.md`; the correction in §2 is
  recorded here and has to be carried into those documents deliberately.
- It does not re-define the 19 overlapping decline events, fetch new data, or
  change any scanner, settler, filter or pre-registered threshold.
- It does not push.

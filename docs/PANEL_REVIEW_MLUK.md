# Panel review — Martin Luk playbook and our two mechanical studies

**Reviewed:** the 20-page TraderLion podcast summary of Martin Luk (thread read
2026-12-28) and the two pre-registered mechanical studies run on our data:
1. **Old study (2026-12-28):** `mluk_pullback_study.py` — daily long pullback proxy.
2. **New study (2026-12-28; code review 2026-12-29):** `ema_bounce_short_study.py` —
   5-minute short of gap-ups into a declining 9 or 21 EMA.

**Against:** our gap-band fade book, 344 trades / 114 sessions / 196 symbols,
2026-05-04 .. 2026-11-24, gross +0.416%, net +0.236% at 18 bps, interval
[−0.269, +0.716], total +$8,114 on $10,000 per trade.

**Panel:** Head of Research, Strategy, Statistics/Risk, Execution. Chair's
verdict in §7.
**Status:** paper-trade. Nothing here changes a rule, book, cache, log, lock or
trial ledger.

---

## 0. What was reviewed

Martin Luk's playbook is discretionary swing trading: long pullbacks to a rising
9 or 21 EMA, short bounces into a falling EMA, parabolic shorts, fake-outs and
mean-reversion. His stated results are large but come from a contest record and
a summary document, not a trade-by-trade log. Our desk can test only small
mechanical slices of the playbook on its own data.

The two studies were written before their first runs, with fixed samples, rules,
costs and decision labels. Both are in-sample and both use the current S&P 500
list. This review asks two separate questions:

1. **What does the source document prove?** Almost nothing by our own standards.
2. **What do our two mechanical tests show?** Both fail to add to the fade book;
   the old long proxy is NEGATIVE and the new short rule is NO ADD.

---

## 1. Head of Research — evidence and study design

### 1.1 The source document

**Grade as evidence: 1 / 5. Useful as priors: 4 / 5.**

- It is a 20-page summary built from auto-generated subtitles, not a paper or a
  verified trade record. It has no base rates, win/loss counts, costs, capacity
  or out-of-sample period.
- The contest record is partly checkable: 2025 +969.8% is contest-verified;
  2026 +2,115.4% through October is an interim standing; the “3,625% in 12
  months” cover claim is not confirmed. The same record notes a roughly 26.6%
  drawdown in December 2025.
- The rules depend on judgement: “strong sector”, “index near support”,
  “ideally gaps up”, “wait for weakness”, “sell into strength”. These are not
  binary conditions that can be tested without choices.
- We can import the structure of the setups as hypotheses. We cannot import the
  result claim as evidence for our book.

### 1.2 The two studies

Both studies are honest tests of narrow mechanical proxies:

- Rules, samples, costs and decision labels were written before the first run.
- Seeds and draw counts are fixed; session-clustered intervals are used.
- Every old file is unchanged; `frozen_manifest.py` is MATCH.
- Code review found one reporting fault in the new study: the “all gap-ups”
  rows used gaps below 3%. The fault was labelled, the old output kept, and the
  selector fixed. Primary cells and the trade file did not change.
- This is not a test of Luk's discretion. It is a test of what a simple,
  repeatable version of his two main ideas does on our data.

---

## 2. Strategy — what the two studies add

### 2.1 Old study — daily long pullback proxy

**Verdict: NEGATIVE (in-sample).**

The rule buys the next open after a leading stock undercuts and reclaims a
rising 21 EMA. It stops at the signal-day low and exits on the first close below
the 9 EMA. On 503 S&P names plus SPY, 533 sessions, 2024-11-04 .. 2026-12-18:

- 7,607 signals, 6,086 trades, 491 symbols, 371 entry sessions.
- Mean gross +0.027%; mean net **−0.197%** at 18 bps, 95% interval
  **[−0.357, −0.033]**; median net −0.885%; win 24.3%; profit factor 0.83.
- Same-window SPY net mean −0.145%; excess **−0.052% [−0.209, +0.101]**.
- At the 2.86 bps cost floor: **−0.046% [−0.206, +0.116]**.
- Week-clustered net: **−0.197% [−0.395, +0.003]**.
- 2025 entries: −0.111% [−0.337, +0.132]; 2026 entries: −0.249%
  [−0.462, −0.027].

The verdict is negative by the pre-registered rule because the raw net interval
is below zero. It is also marginal: the upper bound is only −0.033%, the
week-cluster interval includes zero, and the rule does not separate from SPY.

The main reason is visible in the exit counts: 51.4% of trades exit on the entry
day, and 72.6% of stop exits happen on the entry day. A daily close below the
21 EMA often leaves the stock already below the 9 EMA, so the exit fires at
once; the signal-day low is also a tight stop for a daily proxy.

**Panel reading:** the old study does not show that Luk's discretionary long
pullback is bad. It shows that a naive daily implementation — no sector
strength, no index support, no volume gap, no intraday reversal entry, no
scale-outs — has no edge after cost on our sample.

### 2.2 New study — gap-up short into a declining 9 or 21 EMA

**Verdict: NO ADD (in-sample).**

The rule shorts a broken-down stock (prior close below EMA50) that gaps up into
a declining 9 or 21 EMA, touches the level, then closes a 5-minute bar back
below it. Entry is the next 5-minute open; stop is the high of the day so far;
exit is the 15:55 close. Existing fade-book symbol-sessions are excluded.

Primary scope is the fade book's 3% gap floor; 501 S&P names with 5-minute data,
143 sessions, 2026-05-04 .. 2026-11-24:

| primary cell | trades / sessions | mean net | 95% interval | 97.5% interval | win | PF | stop rate |
|---|---:|---:|---|---|---:|---:|---:|
| declining 9 EMA | 111 / 35 | **−0.180%** | [−0.604, +0.436] | [−0.653, +0.543] | 26.1% | 0.78 | 66.7% |
| declining 21 EMA | 105 / 46 | **−0.631%** | [−0.931, −0.250] | [−0.972, −0.179] | 19.0% | 0.32 | 64.8% |

Neither cell has a positive mean and a 97.5% lower bound above zero. The 21 EMA
cell is clearly negative; the 9 EMA cell is negative but its interval is wide.

The pre-declared secondaries point the same way:

- **All gap-ups above 0% (corrected after code review):** 9 EMA n=2,748, net
  −0.246% [−0.317, −0.163]; 21 EMA n=2,082, net −0.270% [−0.332, −0.205].
- **2.86 bps cost floor:** 9 EMA −0.029% [−0.452, +0.588]; 21 EMA −0.480%
  [−0.780, −0.098].
- **Short-SPY excess:** 9 EMA +0.053% [−0.292, +0.430]; 21 EMA −0.309%
  [−0.646, +0.015]. The short-only market drift does not explain the result;
  stock selection is not positive either.
- **Combined book at equal $10,000 per trade:** fade alone +$8,114; adding the
  9 EMA cell gives +$6,117; adding the 21 EMA cell gives +$1,488. Daily dollar
  correlation with the fade book on shared active sessions is −0.03 for both.
  Low correlation cannot help when the added book loses money.
- **Broad all-gap combined book (information only, corrected):** 9 EMA
  −$59,387; 21 EMA −$48,092.

Timing and overlap describe why the proxy is weak: median trigger is 09:50 for
9 EMA and 10:00 for 21 EMA; median holding is 9 and 10 five-minute bars; the
two cells overlap on 22 symbol-sessions. The high-of-the-day stop is wide and
is hit about two trades in three.

**Panel reading:** this is the direct test of whether the setup adds to the fade
book, and it does not. The rule is a losing short-only overlay in this sample.
That does not settle Luk's discretionary short, which uses sector weakness,
VWAP and old swing levels, 1-minute breaks and scale-outs.

### 2.3 What the pair says about our fade book

The two studies do not rescue each other and do not change the fade book's
status. The old long rule is a separate long-only proxy; the new short rule is
the direct add-on candidate and fails. The low correlation between the new
short trades and the fade book is not useful because the new trades have
negative expectancy.

This fits the earlier Qullamaggie panel review: our fade is on the other side of
momentum flow. A discretionary momentum trader's playbook can describe that flow
without giving us a mechanical overlay that pays after cost.

---

## 3. Statistics / Risk — what the numbers can carry

- **The old study has many trades but few independent clusters.** There are
  6,086 trades in 371 entry sessions, with overlapping multi-day holds. The
  entry-session interval is the primary ruler; week clustering is coarser and
  includes zero. The raw net result is just below zero, so the label is
  NEGATIVE but the size of the effect is small and uncertain. It is not proof
  that the rule loses in every sample.
- **The new study is small in the primary cells.** 111 trades over 35 sessions
  and 105 trades over 46 sessions in one 143-session window. The 9 EMA interval
  is wide; the 21 EMA cell is more clearly negative. Bonferroni’s 97.5% bound
  for two cells is the right bar and neither cell clears it.
- **Both studies are in-sample and survivorship-biased.** The 503-name list is
  today's S&P 500 list; names that left the index are absent. The two samples
  cover different windows (the old study runs to 2026-12-18; the new study stops
  at 2026-11-24), so they are not independent out-of-sample checks of each
  other.
- **Costs are a floor or a stress case, not a measured spread.** Both studies
  use 18 bps round trip and 10 bps extra on a stop fill, with a 2.86 bps floor.
  Short borrow and locate costs are not included in the new study.
- **The combined-book block is arithmetic, not a sizing plan.** Equal $10,000
  per trade makes the new set larger than a realistic overlay. It shows only
  that the added trades reduce the total.
- **Multiplicity.** Each study is one pre-registered family (the new study has
  two cells). Owner decision #4 is open, so N=433 is unchanged and
  `data/fade_trial_ledger.csv` was not edited. The panel should not count these
  studies in that ledger without the owner's decision.
- **Code review matters.** The new study's initial “all gap-ups” rows were
  actually gaps below 3%. The primary cells were unaffected, and the trade CSV
  is byte-identical, but the reporting fault would have misstated the broader
  secondary result. The old output and log are kept, and the corrected output
  uses all gap-ups.

---

## 4. Execution — what the proxies miss

- **Old daily proxy:** signals are known only at the close, entry is the next
  open, and the stop is the prior day's low. A gap through the stop fills at the
  open; a stop fill pays 10 bps extra. The proxy cannot model a 15-minute
  undercut-and-reclaim entry, a stop under an intraday low, scale-outs, or the
  choice of a strong sector and a supportive index.
- **New 5-minute proxy:** the entry is the bar after the first close back below
  the EMA, the stop is the high of the day so far, and an unfilled trade exits at
  15:55. The proxy cannot model a 1-minute breakdown, sector weakness, anchored
  VWAP, old swing highs, the 50 EMA as a separate resistance level, scale-outs,
  or re-entries after a stop. It also cannot resolve intra-bar order; a bar that
  touches both stop and close is handled by the stop-first convention.
- **Both:** trades overlap across symbols and are not account equity curves.
  The current S&P list and the short sample windows limit what can be claimed.
  Neither study has a forward or live record.

---

## 5. What the panel would add — and would not

### Added (ranked)

1. **Record both studies as nulls for the desk.** Do not add either rule to the
   fade book and do not size them. The direct add-on question is answered NO ADD
   on the current data.
2. **Keep the code-review habit.** A simple boolean selector label can misstate
   a pre-registered secondary even when the primary is right. Future studies
   should assert row counts against each mask (for example, `gap_ge_3` True +
   False = all trades).
3. **Only test Luk's discretion with a new pre-registered rule and new data.**
   If the desk wants to continue, the useful next idea is a true intraday
   pullback entry with a fixed 15-minute undercut/reclaim and an ATR-based stop,
   not a re-cut of these two samples. That is a new study, not a change to these.
4. **Resolve owner decision #4 before counting any new study.** The ledger,
   trial count and multiple-testing accounting remain the owner's call.

### Not added (explicitly rejected)

- **Adding the new short rule to the fade book.** Primary cells are negative;
  the 21 EMA cell is clearly negative; the combined book loses money.
- **Treating the old long proxy as a verdict on Luk's long pullback.** The
  daily implementation is too crude, and the result is marginal against SPY.
- **Sizing, live trading or ledger edits based on these studies.** No
  out-of-sample or forward evidence exists.

---

## 6. Scorecard

### 6.1 The source document

| dimension | score | note |
|---|---:|---|
| Data / sample | 1 / 5 | no trade log, no base rates, no sample period |
| Statistical rigour | 1 / 5 | no costs, no out-of-sample test, selection on winners |
| Mechanism / coherence | 4 / 5 | specific setups, clear risk and exit logic |
| Actionability | 4 / 5 | enough detail to build small mechanical proxies |
| Relevance to our book | 3 / 5 | opposite side of our fade; some ideas cross over |
| **Overall as evidence** | **1 / 5** | would not clear our bar for one filter |
| **Overall as design input** | **4 / 5** | generates testable proxies, but they failed here |

### 6.2 Our two studies

| study | verdict | what it establishes | what it does not establish |
|---|---|---|---|
| Old daily long pullback | **NEGATIVE** | this daily proxy has no edge after 18 bps in this sample; it does not separate from SPY | Luk's discretionary long pullback does not work |
| New gap-up short into 9/21 EMA | **NO ADD** | this 5-minute proxy does not add to the fade book; both cells are negative and the 21 EMA cell is clearly negative | Luk's discretionary short or a better intraday version cannot work |

---

## 7. What the panel would say to the desk in one minute

Both mechanical versions of Martin Luk's main pullback ideas fail on our data.
The old daily long proxy is negative after cost and not distinguishable from SPY.
The new gap-up short, which directly asks whether the setup adds to the fade
book, is NO ADD: both primary cells are negative, the 21 EMA cell strongly so,
and adding either cell lowers the combined book's dollars.

That is not a verdict on Luk. His edge is discretionary, multi-timeframe and
context-heavy; our proxies are small daily and 5-minute slices. But the desk
asked whether these rules add to the fade book, and the answer is no. Record
both as nulls, keep the pre-registered records and the labelled correction, and
do not spend more of the same sample re-cutting them.

---

## 8. Limits and what was not checked

- The source is a 20-page auto-subtitle summary; the full video was not reviewed
  and chart examples were not independently verified.
- The 2026 contest result is interim; the 3,625% cover claim is unverified.
- Neither study tests Luk's discretionary context: sector strength, index
  support, volume gaps, anchored VWAP, old swing highs, the 50 EMA as a separate
  resistance level, 1-minute entries, scale-outs or re-entries.
- Both studies use today's S&P 500 list, not point-in-time index membership.
- No short-borrow or locate cost is included in the new study.
- The fast and heavy check suites (`run_checks.py`, `run_checks.py --heavy`)
  were not re-run for this review. The two scripts compile, the corrected EMA
  study reran with exit 0, and `frozen_manifest.py` is MATCH. Quotes remain
  HTTP 403 (owner decision #5).
- `paper_long_history_check.py` remains NOT RUNNABLE at 533 sessions /
  22 periods (owner decision #7).

---

## 9. Sources and reproduction

- Source thread: https://x.com/BrkoutGeek/status/2137180603426771304?s=20
  (20-page TraderLion podcast summary; read 2026-12-28).
- Old study: `mluk_pullback_study.py`, `docs/PREREG_MLUK_PULLBACK.md`,
  `data/mluk_pullback_study.txt`, `data/mluk_pullback_study_trades.csv`.
- New study: `ema_bounce_short_study.py`, `docs/PREREG_EMA_BOUNCE_SHORT.md`,
  `data/ema_bounce_short_study.txt`, `data/ema_bounce_short_trades.csv`;
  initial output `data/ema_bounce_short_study_20261228_initial.txt`.
- Fade book: `data/fade_book_ext.csv` (344 trades / 114 sessions).
- Code review and correction: `logs/mluk_pullback_20261228.log`,
  `logs/ema_bounce_short_20261228.log`,
  `logs/ema_bounce_short_20261229.log`; `python3 frozen_manifest.py` MATCH.

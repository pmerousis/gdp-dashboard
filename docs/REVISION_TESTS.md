# The four pre-registered tests, run

**Date:** 2026-11-29
**Book:** `data/fade_book_ext.csv` — 344 trades, 114 sessions, 196 symbols,
2026-05-04 .. 2026-11-24, $10,000 notional, gross **+0.416%/trade**.
**Script:** `revision_tests.py` · **logs:** `logs/revision_tests_full.log` (all four
tests), `logs/revision_tests.log` (the T4-only rerun) · **book untouched**

`docs/REVISION.md` §4 fixes four tests and their decision rules. This file reports each
one against the rule as written. No threshold, cut, filter or seed was changed, and no
test was re-run with a different window or sample. Where a test could not be completed,
it is reported as incomplete with the reason.

| test | question | verdict |
|---|---|---|
| **T1** | real round-trip cost (NBBO) | **DEAD by the interval clause** — quotes still missing, but the verdict cannot change |
| **T2** | executable entry | **CONDITIONAL at the 5-minute VWAP (+10.6 bps)**, **FAIL at the 09:40 open (+21.6 bps)**; the limit the branch requires gives up 0.293 pp/signal |
| **T3** | the traded policy at measured cost | **withdrawn** — fails condition (1) by $11/session |
| **T4** | forward log | **collecting**: 29/40 trades, 6/20 sessions; kill switch triggered |

---

## T1 — real round-trip cost

**Data:** Polygon `/v3/quotes` is still not entitled on this key;
`fade_spread_measure.py --nbbo` re-run today returns *"spread not measured — no quotes on
this key"*. The mean-cost half of T1 therefore cannot be computed, and no proxy is
presented as a quote.

**What could be computed is the other half of T1's own rule**, which does not need the
spread:

> **DEAD** — mean `c` > 45 bps, **or** the full book's interval includes zero at measured
> cost.

The interval clause is decisive because it fails at zero cost and cost only shifts it
down. Session-clustered bootstrap, 10,000 draws, seed 20261123:

| region | cost convention | mean c | net mean | 95% CI | rule |
|---|---|---|---|---|---|
| full book | floor + 2 | 2.86 | +0.387% | [−0.125, +0.885] | DEAD (interval) |
| full book | CS 5m + 2 | 9.65 | +0.319% | [−0.192, +0.816] | DEAD (interval) |
| full book | CS 1m + 2 | 6.12 | +0.355% | [−0.157, +0.852] | DEAD (interval) |
| ≥6% | floor + 2 | 2.86 | +0.925% | [+0.252, +1.583] | TRADABLE |
| ≥6% | CS 5m + 2 | 11.11 | +0.843% | [+0.169, +1.502] | TRADABLE |
| ≥6% | CS 1m + 2 | 6.12 | +0.893% | [+0.219, +1.550] | TRADABLE |

Two of the cost constants are full-book figures applied to both regions: the floor
row charges **2.86 bps** and the 1m row **6.12 bps**, both from `revision_tests.py`'s
`T1_COSTS`; on the ≥6% subset the floor's own mean is 2.84 bps. The 1m constant sits
1.8 bps above what `gap_closure.py` measures for the same convention — `c = s_1m + 2`
comes to **4.30 bps**, net +0.407% [−0.099, +0.913] — because 6.12 charges the per-leg
1m estimate to both legs. No verdict turns on it: the full book is DEAD by the interval
clause either way, and ≥6% is TRADABLE at both costs. The row stands as run; rewriting
a cost input after the result would re-parameterise a pre-registered test.

At zero cost the full book is +0.416% [−0.096, +0.913]. **No admissible spread can lift
that lower bound above zero**, so T1's rule returns DEAD and the missing quotes cannot
change the answer. The cost half is separately *not* the problem: the proxy mean is
9.65 bps, comfortably inside the 20 bps TRADABLE band.

Two consequences, stated plainly:

1. **The full book fails its own pre-registered test.** This is the first time the
   revision's own rule has been applied to the book it was written for, and the verdict
   is negative on the branch that does not need quotes.
2. **The ≥6% region passes at every admissible cost.** It was pre-registered in §1.3 as
   a region, and it is the same population that passes in `FOLLOWUPS.md` §7.3 (+0.648%
   [+0.044, +1.240] pooled). T1's rule explicitly forbids *searching* for a
   cost-friendly subset after a DEAD verdict; the ≥6% region is not a search result but a
   pre-registered cell, and it is reported here as the only part of the book that clears.

**Secondary, pre-registered:** remove names with `c` > 60 bps if that is more than 10% of
trades. It is 0.0% of trades under both proxies, so **the liquidity screen is not
triggered** and no names are removed.

---

## T2 — executable entry

**Data:** 344 of 344 trades have 09:30, 09:35 and 09:40 bars; 326 have a true 5-minute
VWAP for 09:35–09:40 (the rest fall back to the bar's typical price). Fills compared
against the recorded entry, which is the 09:30–09:35 bar's close at 09:35:00 ET
(verified: 344/344 exact).

| fill | n | drag | 95% CI | book at that fill | rule |
|---|---|---|---|---|---|
| 09:35–09:40 VWAP | 326 | **+10.6 bps** | [−1.8, +23.3] | +0.013% [−0.501, +0.510] | **CONDITIONAL** |
| 09:40 bar open | 344 | **+21.6 bps** | [+0.8, +41.8] | −0.200% [−0.736, +0.322] | **FAIL** |

- **CONDITIONAL** (5–15 bps) means entries must be limit orders at or better than the
  09:35 close, the live runbook changes, and the limit-fill rate becomes the next
  measurement. The VWAP fill still leaves the book at +0.013%, i.e. the entire edge.
- **FAIL** (≥15 bps) at the next bar's open: one five-minute delay costs 21.6 bps and
  turns the book negative. The entry is not a "some time after the bar" instruction.

**Secondary, pre-registered:** the ≥10% trades drag **+25.1 bps [−4.7, +54.7]** against
the book's +10.6, a ratio of **2.36 > 2**. The rule therefore records that the screen's
advantage is partly an artefact of entering the widest-spread names: the biggest gaps pay
more gross and cost more to enter, in roughly the ratio that erases the difference.

### The measurement the CONDITIONAL branch asks for

CONDITIONAL means "limits at or better than the 09:35 close, and the limit-fill rate
becomes the next measurement". `t2_limit_fills.py` (log: `logs/t2_limit_fills.log`,
output `data/fade_limit_fills.csv`) posts a limit at each trade's recorded entry and
waits for the session to come back to it:

| | value |
|---|---|
| fill rate | **83.7%** (288 of 344) |
| time to fill | median 5 min, 89% inside 30 min |
| passive policy, per signal (unfilled = 0) | **+0.123% [−0.254, +0.486]** |
| book, per trade (market fill at 09:35) | +0.416% [−0.079, +0.900] |
| difference | **−0.293 pp** |

The trades that never fill look extraordinary (+4.06%, 56 of them, 100% winners) — and
that is arithmetic, not alpha: a long whose low never returns to the entry is a long that
only went up. The informative number is the passive policy's **+0.123% per signal**
against the book's +0.416%. Even crediting the full 10.6 bps of avoided VWAP drag to the
filled trades (0.106 pp) it lands at +0.229%, still short.

**So the CONDITIONAL branch has no executable form at this sample:** the limit fills on
the trades that keep going against it and misses the ones that run. The only entry that
keeps the book is a market order inside the first five minutes — which is what T2's FAIL
branch on the 09:40 open rules out one bar later.

---

## T3 — the traded policy at measured cost

**Specification:** entry at 09:35:00, hard stop at the opening bar's opposite extreme
(filled at the level, or at the bar's open if it gaps through), no re-entry, exit at the
close; caps 5 open / 6 a session / 2 a GICS sector / 3% open risk at 0.5% risk per trade;
equity $100,000; cost from T1's bracket; short borrow at 0, 50 and 200 bps annualised.

37% of trades hit the stop (the fixed-close book never did).

| cost | borrow | trades | $/session | 95% CI | $/trade | max DD | caps remove |
|---|---|---|---|---|---|---|---|
| 2.86 | 0 | 280 | **+216** | [−11, +473] | +88 | −8,104 | 2.7% |
| 2.86 | 200 | 280 | +214 | [−13, +471] | +87 | −8,128 | 2.5% |
| 9.65 | 0 | 280 | +178 | [−49, +434] | +73 | −8,608 | −1.4% |
| 9.65 | 200 | 280 | +176 | [−51, +432] | +72 | −8,633 | −1.7% |

Decision rule, all three required:

1. clustered 95% interval on $/session excludes zero — **FAIL**, by $11
   ([−11, +473]);
2. caps remove < 25% of P&L — **PASS** (2.7%);
3. net positive with 200 bps borrow — **PASS** ($214/session).

**Verdict: the policy is withdrawn by T3's own rule**, on a miss of $11 per session. The
honest reading is that this is the same zero-crossing as everywhere else in the pack: the
point estimate is +$216/session on 280 trades, the caps cost almost nothing (so the book
is *not* a sector or single-day bet), borrow is immaterial at intraday holding periods,
and the interval misses zero by the width of the sampling error. The rule does not allow
"close enough", so the verdict is negative and the strategy is not promoted to a live
rule on this evidence.

---

## T4 — forward log

**Data:** sessions from 2026-11-19 onward, in one log from two sources. The book covers
2026-11-19 .. 2026-11-24 (**18 trades**). The two sessions after it were pulled into their
own caches — `data/pm_fwd/5m` (503 symbols, 2026-11-25 09:30 .. 2026-11-29 00:00) and
`data/cache_fwd` — and built through the unchanged pipeline as `data/fade_book_fwd.csv`
(**11 trades**: 2026-11-25 and 2026-11-27; 2026-11-26 was Thanksgiving, 11-28/29 the
weekend). `data/cache_oos` was not touched (same files, same digests).
`revision_tests.py --tests T4` merges the two on (symbol, session) so no date is logged
twice, and rewrites `data/fade_forward.csv` with signal, planned fill, actual fill, stop,
exit and the measured-cost convention (2.86 bps).

| | value |
|---|---|
| trades logged | 29 |
| sessions | 6 |
| mean | −0.985% [−4.063, +0.934] |
| forward-only (after the book) | −2.265%/trade on 11 trades, 18.2% win, −$2,491 on $10,000 |
| rolling 20-trade profit factor | min 0.54, latest 0.54 — **kill switch TRIGGERED** (3 of 10 windows < 1.0) |
| reassessment at 40 trades / 20 sessions | **collecting** (29/40, 6/20) |

The formal decay test still cannot fire: it needs 40 trades or 20 sessions, and its
interval ([−4.063, +0.934]) contains zero. **The kill switch does not wait for that
sample.** `REVISION.md` §T4 pre-registers "rolling 20-trade profit factor < 1.0 → stop and
re-run `entry_cost.py`", and with 29 trades the window is finally computable: it reads
0.94, 0.82 and 0.54 on the three most recent windows (trades 8–27, 9–28, 10–29) after
sitting at 1.08–1.80 on the earlier ones. That is a stop on the
strategy as logged, not a verdict about the fade — the window mixes the book's own tail
with two forward sessions, and 8 of the 11 forward trades sit on the half-session
2026-11-27 (mean −3.791% there, +1.807% on the 3 trades of 11-25).

**The kill-switch action, run.** The rule's action is "stop and re-run `entry_cost.py`",
and the rerun was done on 2026-11-30 with the script unchanged (log:
`logs/entry_cost_killswitch.log`). It reproduced the stored `data/entry_cost_report.txt`
**byte for byte**: 320 candidates over its own 21 sessions (2026-10-05 .. 2026-11-02, not
the forward log), 258 filled (80.6%), the stop fill paying **+0.423%**
[+0.350, +0.505] versus a 09:35 close, the live stop-entry rule at **−0.113%**, and the
close entry with a ≥3% gap opposed at **+1.075%** (n=55, 15/18 sessions positive,
[+0.19, +1.86]).

`entry_cost.py` carries no decision rule of its own — it prices the entry, it does not
re-decide T4 — so the trigger's status is unchanged: **the fade is stopped as logged and
the forward log keeps collecting**. **No threshold, cut, filter or cost convention has
been changed**, and none may be until the 40-trade / 20-session reassessment.

---

## What this changes

- **T1's interval clause is now the binding constraint, and it says DEAD for the full
  book.** Every other section of this repo has been quoting the *region* result; the
  full-book test fails its own pre-registered rule.
- **Execution is the second binding constraint, not the first.** Cost (2.86–9.65 bps) sits
  comfortably inside the TRADABLE band; a realistic 5-minute VWAP fill costs three times
  as much (10.6 bps) and a 5-minute delay costs seven times (21.6 bps).
- **The ≥10% names are where execution and P&L are both largest**, and their drag is 2.36×
  the book's — the one place where the screen and the cost fight each other directly.
- **A hard stop at the opening bar's extreme is not the problem** (it removes little P&L
  and no cap risk); the policy still lands on the wrong side of zero by $11/session.

Reported as pre-registered, not as advice: T1 DEAD, T2 CONDITIONAL, T3 withdrawn,
T4 collecting with its kill switch triggered and the pre-registered `entry_cost.py` rerun
done.

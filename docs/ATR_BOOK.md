# The ATR-trend book — scrapped, kept as a null

**Decision, committed with this file: SCRAP the standalone mechanical
"ATR trend" book as a strategy candidate, KEEP the run as a documented null,
and DO NOT tune it after the result.** `atr_book.py` was pre-registered and is
untouched; `atr_followups.py` is a new file with its own cells, written down
before the run and reported as-is. No scanner or settler logic changed.

Source strategy: Cory Mitchell (CMT), *Trend Trading Strategy for High Momentum
Stocks (with ATR-based entries and exits)*, tradethatswing.com, 2026-03-31 —
a practitioner playbook: daily chart, long-only on curated high-momentum names,
HPotter/Sylvain Vervoort ATR trailing stop (period 6, 1.5×) as the colour flip
that marks entry and exit, hold days to weeks, sized by risk. Evidence grade
same as the Qullamaggie note: 1/5 evidence, 4/5 as design input.

## What was tested

Universe: today's 502 S&P 500 names in `data/cache_ext` (survivorship bias
noted). Signal: daily close above the ATR stop flips it green; enter at the
signal-day close. Exit: close of the flip-to-red day, max hold 60 sessions.
Cost: the repo's 18 bps round trip stress case; flat $10,000 notional; rolling
20-trade kill switch at PF < 1.0 with mean < −1%/trade, fixed in advance.

## Results

Primary (`data/atr_book.txt`): **2,906 trades, 141 sessions, −0.52%/trade net
(−0.34% gross), 95% CI [−1.26, +0.16], win 37.1%, PF 0.89, max DD −$204.7k on
$2.54M average capital, Sharpe −2.09; kill switch TRIGGERED.** The CI spans
zero, so the honest reading is "no edge demonstrated, point estimate negative,
own rule stopped the book", not "proven losing".

**T1 curated universe** (the article's own premise — high-momentum names only).
Screen fixed in advance: signal-day cross-sectional top decile by trailing
126-session total return; secondary: top quintile.

| screen | trades | sessions | mean net | 95% CI | win | PF | RoC |
|---|---|---|---|---|---|---|---|
| broad (as run) | 2,906 | 141 | −0.52% | [−1.26, +0.16] | 37.1% | 0.89 | −5.9% |
| top decile | 301 | 101 | **−2.94%** | [−4.77, −1.17] | 31.2% | 0.53 | −38.6% |
| top quintile | 594 | 127 | −2.00% | [−3.08, −0.91] | 33.0% | 0.59 | −25.1% |

Curation does not rescue the book — it makes it decisively worse, monotonically,
and the decile's CI is wholly below zero. "The broad universe diluted a curated
strategy" is answered: the curated slice is the worst part.

**T2 earnings blackout** — proxy only, because no earnings calendar is on disk.
Skip signals with a ≥7% close-to-close move on the signal day or the prior 3
sessions (a news-like jump, **not** an earnings date).

| slice | trades | mean net | 95% CI | win | PF | RoC |
|---|---|---|---|---|---|---|
| proxy skip | 2,517 | −0.04% | [−0.74, +0.63] | 38.3% | 1.05 | −0.4% |

The proxy moves the point estimate to about zero but leaves the CI spanning zero
and the median at −1.78%. It cannot be read as a test of the article's "no
entries near earnings" rule; that rule remains untestable here.

**T3 parameter grid** — already run, re-read verbatim from `data/atr_book.txt`:

```
=== 4. ATR period x multiplier (close/close, mean net % / n) ===
period               1.5             2.0             2.5
2          -0.41% (2915)   -0.11% (1952)   +0.36% (1438)
6          -0.52% (2906)   -0.39% (1918)   +0.03% (1360)
```

The only non-negative cell (period 2 × 2.5) was rerun with full stats against a
promotion gate fixed before the rerun — **CI lower bound > 0 and PF ≥ 1.1**:
1,438 trades, **+0.36%, CI [−0.77, +1.49]**, PF 1.14, win 41.1%, RoC +2.2%.
PF clears 1.1, the CI does not become positive, so the gate fails. It is also a
post-hoc parameter change, so even passing would not be a rescue.

**T4 the one adjustment the method implies** — the ATR trailing stop as an
*exit* on the momentum-burst entries (`young TI65 + 4% breakout`, next-open
entry); same entries, three arms, only the exit differs:

| arm | trades | mean net | 95% CI | win | PF | RoC | exits |
|---|---|---|---|---|---|---|---|
| burst control (hold 5, stop 5%) | 390 | +0.02% | [−1.14, +1.28] | 37.7% | 1.07 | +0.6% | 219 time, 143 stop, 28 gap-stop |
| overlay (hold 5, early ATR flip-red) | 390 | **+0.32%** | [−0.84, +1.52] | 42.6% | 1.19 | +10.1% | 282 time, 108 flip |
| pure ATR exit (flip-red, max 60) | 390 | −0.56% | [−1.89, +0.90] | 30.3% | 0.90 | −7.5% | 372 flip, 18 time |

Paired per trade: overlay minus control **+0.30%, CI [−0.12, +0.68]**; pure ATR
minus control −0.57%, CI [−1.72, +0.55]. The overlay is directionally better —
it cuts the hold short before the stop breaks — but the difference is not
distinguishable from zero on a control that is itself indistinguishable from
zero. Letting the ATR stop run the trade (pure arm) loses.

## Verdict

Consistent across every cell: the broad book, both curated screens, the
news-jump proxy and the pure-ATR arm are negative, so no edge is demonstrated
there. Every non-negative cell — the p2 × 2.5 grid cell, the burst control and the
5-session hold with an early ATR-flip cut — either fails the fixed gate or has a
95% CI spanning zero. The article's edge is discretionary selection (fundamentals, catalysts,
relative strength, earnings timing) with the ATR stop as a risk overlay — the
mechanical standalone version of it is a null in this tape, and the one curated
version we can test (momentum rank) is the worst. Hence: scrap, keep the
negative result, don't tune.

## Reproduce

    python3 atr_book.py                 # primary + grid -> data/atr_book.txt
    python3 atr_followups.py            # T1-T4 -> data/atr_followups.txt
    python3 atr_followups.py --selftest

## Limitations

- Survivorship: today's S&P 500 membership flatters long results; the true
  numbers are worse than the ones quoted.
- No earnings calendar on disk, so the article's earnings rule is proxied, not
  tested (T2).
- Cost is the repo's 18 bps stress case, not a measured spread; thinner curated
  names would pay more.
- Signals cluster on the same days; intervals resample entry dates, and the
  paired difference is computed on the same entries.
- Entry at the signal-day close and exit at the flip-red close are the article's
  mechanical rules; discretionary entries, stops and sizing were not modelled.

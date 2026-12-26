# Pre-registration: the ≥6% gap cell (F2) and the session calendar (F10)

**Written:** 2026-12-02, before any forward session of either rule is scored.
**Author:** the fade desk's research side, not the book.
**Status:** binding. Any change to a threshold below is a new trial and goes into
`data/fade_trial_ledger.csv`, not a quiet edit of this file.

This document exists because the desk review (`reports/desk.html`) found that the
live fade rule trades a cell that loses money and that the forward log was mixing a
paying region with a losing band. It does **not** change `relative_volume.py`,
`orb_pnl.py`, `filter_research.py`, `entry_cost.py`, `orb_stop.py` or
`gap_band_scan.py`, and it does not change what the live rule does. It pins the
cell before the next sample arrives, and it is the thing F3 is scored against.

## 1. The event and the books

| item | value | source |
|---|---|---|
| signal | \|gap\| ≥ 6% (09:30 open vs prior close) | same scan as the book |
| entry | the 09:35 print | `price` column of `data/fade_book_ext.csv` |
| exit | the session close | `pnl` column, close exit |
| cost, floor | 2.86 bps round trip | `revision_tests.py` T1 floor |
| cost, stress | 9.65 bps round trip | Corwin-Schultz 5m + 2 bps |
| book, current | 355 trades, 116 sessions | `data/daily_panel.csv` |
| book, gross mean | +0.333% | 33.3 bps |
| sample floor | $10,000 a name | notional convention |

The 3–6% band stays an **observation, not a book**. The live rule keeps running
it in code; this doc does not stop it, and no result here re-cuts it.

## 2. The in-sample record of the cell (the reason for the test)

At the 2.86 bps floor, as re-derived by `desk_followups.py` from the stored book:

| cell | trades | sessions | gross | net at floor | clustered 95% | win | PF | total net |
|---|---|---|---|---|---|---|---|---|
| 3–6% | 171 | 91 | −0.264% | −0.293% | [−0.909, +0.324] | 50.3% | 0.79 | −50.1% |
| 6–10% | 106 | 63 | +0.284% | +0.255% | [−0.532, +1.005] | 47.2% | 1.20 | +27.0% |
| ≥10% | 78 | 47 | +1.709% | +1.681% | [+0.612, +2.752] | 64.1% | 2.61 | +131.1% |
| ≥6% | 184 | 88 | +0.888% | +0.859% | [+0.166, +1.541] | 54.3% | 1.72 | +158.1% |

The cell's break-even round trip is therefore **88.8 bps** at the gross mean. The
3–6% band's is negative: there is no spread at which it pays, which is why it is
not being promoted.

## 3. Decision rule G2 (the gate)

The ≥6% cell is promoted to the primary forward book only when **both**:

1. the forward log holds **≥ 40 trades over ≥ 20 sessions**, and
2. the session-clustered 95% interval on net P&L per trade, at the floor cost,
   lies **entirely above zero**.

It fails if the interval lies entirely below zero. It stays "collecting" otherwise.
At the current rate of ≈2.1 ≥6% picks a session, 40 trades is ≈19 sessions.

## 4. The one-shot test F3 (pre-declared, not yet run)

Scored **once**, on sessions after 2026-11-24, with no bucket search:

- model: isotonic (monotone non-decreasing) regression of per-trade net P&L on
  |gap|, fit with a **session-clustered bootstrap**, seed **20261202**, 10,000
  draws;
- statistic: the p-value of the ≥10% cell's mean against zero under that fit;
- sample: the crossing has to hold at ≥6% and at ≥10% without re-cutting.

At 2026-12-02 the forward log holds 11 trades over 2 sessions and 3 in the ≥10%
cell, so the test is **not runnable**. The rule above is fixed now, before the
sample exists, and it will not be changed when it does.

**Runners for G2 and the kill switch, 2026-12-22.** Until now no script
executed §3 or §5. `g2_gate.py` does, and changes neither rule: it reads
`data/ge6_forward_log.csv`, checks net = gross − 2.86 bps, evaluates the
§5 kill switch over every rolling 20-trade window (PF < 0.8 or mean < −1.0%)
and the §3 gate, and locks its first PASS, FAIL or WITHDRAWN to
`data/g2_gate.txt`. §3 names no seed or draw count for the gate interval, so
they were fixed before the floor is reached: session-clustered bootstrap,
10,000 draws, seed 20261222. At 2026-12-22 the log holds 13 trades over 9
sessions: kill switch not evaluable (< 20 trades), gate COLLECTING, exit 3.

**Runner correction, 2026-12-21.** `f3_isotonic.py` first read
`data/fade_book_fwd.csv` (every forward trade, including gaps below 6%) for
both its sample and its 40-trade / 20-session guard. §4 and §6 name the forward
log as `data/ge6_forward_log.csv` (one row per forward ≥6% trade), and the
2026-12-02 count quoted above is that log. The runner was corrected to read the
forward ≥6% log before any score existed (the log holds 13 trades over 9
sessions; the guard is not met). The rule, seed, guard and one-shot lock are
unchanged.

## 5. Kill switch

If the forward ≥6% log, at any rolling 20 trades, has a profit factor below 0.8 or
a mean below −1.0% a trade at the floor cost, the cell is withdrawn and the
reason is written to this file's log. It is not re-cut and not re-bucketed.

## 6. The forward log

`data/ge6_forward_log.csv` — one row per forward ≥6% trade, written by
`desk_followups.py` from `data/fade_book_fwd.csv`. Columns: session, symbol,
side, gap_pct, rvol, price, dollar_vol, gross, net. It held 5 trades
(2026-11-25, 2026-11-27) when this document was written; as of 2026-12-13 it holds
6 trades over 3 sessions, the sixth being NTAP on 2026-12-02 (gap 6.007%,
net −2.83%). The row was added by `desk_followups.py`, not by hand, and no rule in
this file is affected by the count. The forward trades are built by `fade_book_ext.build`
on the pulled bars, so they are comparable to the book.

**Data correction, 2026-12-18.** The earlier forward pull (2026-11-25 .. 2026-12-02)
had no daily volume rows for November, so the 14-day volume baseline, RVOL and the
top-20 pick were mis-scaled (up to 18% on a spot check). The forward sessions were
pulled again from 2026-11-25 through 2026-12-17 with the baseline taken from the
book's own feed (`data/cache_ext`), and the book and this log were rebuilt
(`forward_cache.py`, then `desk_followups.py`). The log now holds **12 trades over 8
sessions** (2026-11-25 .. 2026-12-17), mean gross −0.46%: HPE 11-25, MRVL 11-27,
SNDK 11-27, NTAP 12-02, VEEV 12-04, FFIV 12-07, VRT 12-07, SNPS 12-09, JBL 12-16,
FDS 12-17, LEN 12-17, MRNA 12-17; the earlier 6-trade count is superseded. The
gate in §3, the kill switch in §5 and the F3 rule in §4 are unchanged.

**Refresh, 2026-12-19.** The window was pulled again through 2026-12-18 (end
exclusive 2026-12-19) and the book and log rebuilt (`forward_cache.py`, then
`desk_followups.py`). The log now holds **13 trades over 9 sessions**; the new
row is DRI 2026-12-18 SHORT (gap 6.448%, gross −0.58%). The forward book holds
36 trades over 15 sessions. The gate in §3, the kill switch in §5 and the F3
rule in §4 are unchanged.

## 7. Session calendar (F10)

Declared exchange early closes: **2026-11-27** (1 pm, day after Thanksgiving)
and **2026-12-24** (1 pm, Christmas Eve). 2026-07-03 was a full closure.

On a declared early close: **no new entries for either book**, and the session is
marked on the panels. 2026-11-27 is inside the book window and holds 8 fade
trades; the burst book has none there. The 5-minute cache carries a full 78 bars for that date, so the early close is **not encoded in the bars on this tape** —
the marker is the exchange calendar, not a measurement. Recording that limitation
is part of the rule: a bar-count detector would see nothing.

**Forward early-close check, 2026-12-21.** `early_close_check.py` applies §7 to the
forward book and the ≥6% forward log. `2026-11-27` is inside the forward window
(2026-11-25 ..) and already holds 7 forward-book trades and 2 ≥6% log trades
(MRVL −3.18% gross, SNDK −9.63% gross; net sum −12.865%). They are disclosed and
not edited. Excluding that session moves the forward book from 36 trades / 15
sessions at +0.069% gross to 29 / 14 at +0.945% (win 55.2% against 44.4%), and
the ≥6% log from 13 trades / 9 sessions at −0.468% gross (−0.497% net at the
floor) to 11 / 8 at +0.611% gross (+0.583% net). Gate progress without the
session is 11/8 of 40/20. `2026-12-24` has no forward rows because it is not
yet in the data; the check exits 1 (FLAGGED) if a declared early close on or
after that date holds forward rows, and is a step in `refresh_forward.py`. The
rule in §7 and the gate and kill-switch thresholds do not change; whether to
filter forward entries on early-close sessions is an owner decision.

**Owner decision 1 (2026-12-26).** No trades after 1 pm on declared early
closes. From 2026-12-24 onward, forward rows on a declared 1 pm early close are
not allowed: `forward_cache.py --run` drops them after the build (`--run`
reports the count) and `forward_repro_check.py` applies the same filter to its
rebuild. The disclosed 2026-11-27 rows stay in the book and log, not edited;
`early_close_check.py` stays the guard and must return CLEAR. The rule in §7,
the gate and the kill-switch thresholds do not change.

## 8. What this document is not

It is not a promotion of the fade. The raw book's clustered interval spans zero
and the fade does not clear the cost test. It is not a change to the burst book's
five-day hold or stop. It is not a change to the live scanner. It fixes the cell
that F3 and G2 will be judged on, so the next sample cannot be scored against a
rule invented after it.

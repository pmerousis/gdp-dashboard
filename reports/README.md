# Pages

## Progress and the path ahead — `progress.html`

`progress_page.py` writes `progress.html`, a one-page review of where the desk
stands: the record in three samples (in-sample book, the older era, the forward
book), the gap cells, the forward gates G2 / F3 / T1, an honest list of what
holds and what does not, and the walkthrough ahead.

    python3 progress_page.py

It is stdlib-only, reads only the stored trade files (`fade_book_ext.csv`,
`fade_book_oos.csv`, `fade_book_fwd.csv`, `ge6_forward_log.csv`,
`fade_trial_ledger.csv`) and re-derives its numbers. It changes no rule or file.
Exit codes: 0 page written, 2 an input is missing.

## Daily page — the strategies we kept

One HTML page per session for the two books the November review kept:
**GAP-BAND FADE** and **MOMENTUM BURST** (both KEEP, WATCH in
`data/november_review.txt`; ORB and TOP-20 DOJI were dropped). Each page shows
that session's picks with an annotation of why each stock qualified, plus the
progress of each kept book to that session.

`index.html` lists every session newest-first, with today's page pinned when it is
not in the settled list yet.

## Build

    python3 daily_page.py --all              # every session, plus today
    python3 daily_page.py --session today    # just the page to regenerate daily
    python3 daily_page.py --session 2026-11-24

The generator is stdlib-only. It reads `data/daily_panel.csv`,
`data/fade_book_ext.csv`, `data/fade_book_fwd.csv` and
`data/burst_book_trades.csv`; nothing is recomputed and no rule is re-fitted.
Net is gross less a fixed round trip: 2.86 bps is the measured tick floor,
18 bps the stress case. Progress sums per-trade percentages on $10,000 notional;
it is not compounded.

## Fire after the New York open

The page depends on the 09:30–09:35 bars, so it is generated after the open.
Arm the daily job once (weekdays, 09:42 ET):

    python3 daily_page.py --install-cron

or add this line to a crontab yourself:

    42 9 * * 1-5 cd /workspace/chats/7d785f54fd1d983928886389 && python3 daily_page.py --session today >> logs/daily_page.log 2>&1

That job renders today's page from whatever is on disk. If a session's bars are
missing it says so on the page instead of inventing a pick; to pull the forward
sessions first, run the existing pipeline (it needs pandas) before the page:

    python3 forward_pull.py --fetch --start 2026-11-25 --end 2026-12-02
    python3 forward_pull.py --build
    python3 forward_pull.py --run

Those steps are the unchanged forward-log pipeline from `docs/REVISION.md` T4;
`daily_page.py` only renders what they wrote.

## Desk review — `desk.html`

`desk_panel.py` writes `desk.html`, a one-page quant review of the kept set:
the per-trade record, the gap/RVOL cells, the burst month decomposition, the
execution and capacity numbers, the four pre-registered verdicts, and a ranked
follow-up agenda with pass/fail gates.

    python3 desk_panel.py

It is stdlib-only and re-derives its own statistics from the stored trade files
(session-clustered bootstrap, 10,000 draws, seed 20261202) so the page cannot
drift from the data. It changes no rule, cut, cost convention or pre-registered
threshold: it reviews the record and proposes tests, it does not promote either
book to a live rule. Re-run it after a forward session is logged.

## Follow-ups — `followups.html`

`desk_followups.py` executes the desk review's F2–F10 agenda on the stored
record and writes `followups.html`:

    python3 desk_followups.py

It answers the ≥6% cell's forward setup (F2, with `docs/PREREG_GE6.md` and
`data/ge6_forward_log.csv`), the out-of-sample monotonicity test's readiness
(F3), the RVOL-versus-gap model (F4), the beta- and sector-neutral hedge (F5),
the queue-position half of the entry question (F6, blocked on quotes), the burst
post-mortem and its VIX/trend regime split (F7), the square-root impact model at
$100k and $1m (F8), the funded equity curve (F9), and the declared half-day
rule (F10). Section 10 describes what the big May winners actually had in common.

It is stdlib-only, reads only the trade files and the cached 1-day/5-minute bars,
and writes `data/followups_*.csv`, `data/may_winners.csv` and
`data/ge6_forward_log.csv`. It changes no scanner, settler, cut, cost convention
or pre-registered threshold; the one rule change is the pre-registration itself.

## Winners versus losers — `winners_losers.html`

`wl_review.py` splits the 390-trade momentum-burst book into the 37 trades that
made +10% or more gross and the 238 that did not, and measures every field at the
signal close, before the next open's fill: ADR and its trend, the volume
contraction before the break, EMA alignment, the news gap and freshness, and the
signal day's volume spike.

    python3 wl_review.py

It writes `winners_losers.html` and `data/wl_trades.csv`, `wl_groups.csv`,
`wl_quintiles.csv`, `wl_splits.csv`, `wl_months.csv`. Separation is the rank AUC
of big winners against losers with a 2,000-draw session-clustered bootstrap, and
every comparison is repeated inside May and outside it. It is descriptive and
in-sample: nothing is promoted, and the page says so.

The finding: only the pre-signal base separates, and in the quiet direction —
3-day volume is 0.78× its 20-day base before a big winner against 0.94× before a
loser (AUC 0.31, clustered [0.23, 0.41]; 0.32 inside May and 0.32 outside). ADR,
EMA alignment, the overnight gap and the signal-day RVOL do not separate. PEAD is
proxied by the gap because there is no earnings calendar on disk.

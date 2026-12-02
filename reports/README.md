# Daily page — the strategies we kept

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

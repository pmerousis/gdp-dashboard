#!/usr/bin/env python3
"""Report how many declared trading sessions the forward record is behind.

This is a check, not a study: it changes nothing. The forward record is the
pulled forward data (`data/cache_fwd/1d_*.json`) together with the forward
book (`data/fade_book_fwd.csv`) and the >=6% log (`data/ge6_forward_log.csv`).
The page line "forward data to <date>" uses the last session with a trade; it
can be older than the last pulled session. This check reports the last pulled
session and the gap to the declared exchange calendar.

Declared exchange calendar (written 2026-12-27, before the first run): US NYSE
full-day closures and 1 pm early closes, 2026-11-25 .. 2027-12-31. All other
weekdays are trading sessions. Early closes (1 pm) are trading sessions and
are marked here because the 5-minute tape does not encode them (full 78 bars).
  closed 2026: 2026-11-26 (Thanksgiving), 2026-12-25 (Christmas).
  closed 2027: 2027-01-01 (New Year's Day), 2027-01-18 (Martin Luther King
    Jr. Day), 2027-02-15 (Washington's Birthday), 2027-04-02 (Good Friday),
    2027-05-31 (Memorial Day), 2027-06-18 (Juneteenth, observed; Jun 19 is a
    Saturday), 2027-07-05 (Independence Day, observed; Jul 4 is a Sunday),
    2027-09-06 (Labor Day), 2027-11-25 (Thanksgiving), 2027-12-24 (Christmas,
    observed; Dec 25 is a Saturday).
  early close 2026: 2026-11-27, 2026-12-24.
  early close 2027: 2027-11-26.

Decision rule, written 2026-12-27 before the first run:
  - now = current UTC time (or --asof for reproducing a past reading).
  - A declared trading session D is complete at 22:00 UTC on D (after the US
    close). latest = latest declared trading session with D < today, or
    D == today when the UTC hour is 22 or later.
  - record_last = max daily session date in data/cache_fwd/1d_SPY.json.
  - behind = number of declared trading sessions D with record_last < D <=
    latest. missing = that list.
  - If latest is after 2027-12-31 (the declared calendar ends), print
    CALENDAR ENDED and exit 4; extend the declared lists first.
  - behind == 0 -> VERDICT FRESH, exit 0.
  - behind > 0 -> VERDICT BEHIND n, exit 1, with the missing sessions.
  - Missing input -> exit 2. Every verdict prints the last trade session in
    the forward book and in the >=6% log beside the last pulled session.

Outputs: data/forward_freshness.txt; copy in logs/forward_freshness_1227.log.

Usage:
    python3 forward_freshness.py
    python3 forward_freshness.py --asof 2026-12-27T09:30
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import date, datetime, time, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SPY_1D = DATA / "cache_fwd" / "1d_SPY.json"
BOOK = DATA / "fade_book_fwd.csv"
GE6 = DATA / "ge6_forward_log.csv"
OUT = DATA / "forward_freshness.txt"
LOG = ROOT / "logs" / "forward_freshness_1227.log"

CALENDAR_START = date(2026, 11, 25)
CALENDAR_END = date(2027, 12, 31)
COMPLETE_UTC = time(22, 0)

CLOSED = {
    # 2026
    "2026-11-26": "Thanksgiving",
    "2026-12-25": "Christmas",
    # 2027
    "2027-01-01": "New Year's Day",
    "2027-01-18": "Martin Luther King Jr. Day",
    "2027-02-15": "Washington's Birthday",
    "2027-04-02": "Good Friday",
    "2027-05-31": "Memorial Day",
    "2027-06-18": "Juneteenth (observed; Jun 19 is a Saturday)",
    "2027-07-05": "Independence Day (observed; Jul 4 is a Sunday)",
    "2027-09-06": "Labor Day",
    "2027-11-25": "Thanksgiving",
    "2027-12-24": "Christmas (observed; Dec 25 is a Saturday)",
}
EARLY_CLOSE = {
    "2026-11-27": "1 pm close, day after Thanksgiving",
    "2026-12-24": "1 pm close, Christmas Eve",
    "2027-11-26": "1 pm close, day after Thanksgiving",
}


def trading_days(start: date = CALENDAR_START, end: date = CALENDAR_END) -> list[date]:
    """Declared US trading sessions from start to end inclusive."""
    out: list[date] = []
    d = start
    while d <= end:
        if d.weekday() < 5 and d.isoformat() not in CLOSED:
            out.append(d)
        d = date.fromordinal(d.toordinal() + 1)
    return out


def latest_completed(now: datetime) -> date | None:
    """Latest declared trading session that is complete at 22:00 UTC on its day."""
    now = now.astimezone(timezone.utc)
    today = now.date()
    complete_today = now.time() >= COMPLETE_UTC
    days = [d for d in trading_days(CALENDAR_START, min(CALENDAR_END, today))
            if d < today or (d == today and complete_today)]
    return days[-1] if days else None


def record_last_session() -> date:
    j = json.loads(SPY_1D.read_text(encoding="utf-8"))
    if not j.get("t"):
        raise ValueError("data/cache_fwd/1d_SPY.json has no bars")
    stamps = [datetime.fromtimestamp(t, timezone.utc).date() for t in j["t"]]
    return max(stamps)


def _csv_last_date(path: Path) -> str:
    with path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    return max((r["session"] for r in rows), default="none")


def freshness(now: datetime | None = None) -> dict:
    """Compute the record's freshness against the declared calendar."""
    now = now or datetime.now(timezone.utc)
    latest = latest_completed(now)
    rec = record_last_session()
    days = trading_days(CALENDAR_START, min(CALENDAR_END, latest or CALENDAR_START))
    missing = [d for d in days if d > rec] if latest else []
    ended = bool(latest is None or now.astimezone(timezone.utc).date() > CALENDAR_END)
    return {
        "now": now.astimezone(timezone.utc),
        "latest": latest.isoformat() if latest else "none",
        "record_last": rec.isoformat(),
        "behind": len(missing),
        "missing": [d.isoformat() for d in missing],
        "book_last": _csv_last_date(BOOK),
        "ge6_last": _csv_last_date(GE6),
        "early_close": EARLY_CLOSE.get(rec.isoformat(), ""),
        "calendar_ended": ended,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--asof", default=None,
                    help="UTC timestamp YYYY-MM-DDTHH:MM for reproducing a reading")
    a = ap.parse_args(argv)
    for p in (SPY_1D, BOOK, GE6):
        if not p.exists():
            print(f"missing input: {p.relative_to(ROOT)}")
            return 2
    now = (datetime.fromisoformat(a.asof).replace(tzinfo=timezone.utc)
           if a.asof else datetime.now(timezone.utc))
    fr = freshness(now)
    lines: list[str] = []

    def say(s: str = "") -> None:
        print(s)
        lines.append(s)

    say("Forward freshness guard (rule written 2026-12-27)")
    say(f"as of {fr['now']:%Y-%m-%d %H:%M} UTC; declared calendar "
        f"{CALENDAR_START} .. {CALENDAR_END} ({len(CLOSED)} full closures)")
    say(f"latest completed declared session: {fr['latest']}")
    say(f"forward data pulled to:            {fr['record_last']}"
        + (f" ({fr['early_close']})" if fr["early_close"] else ""))
    say(f"forward book last trade session:   {fr['book_last']}")
    say(f">=6% log last trade session:       {fr['ge6_last']}")
    say(f"sessions the record is behind:     {fr['behind']}")
    if fr["missing"]:
        say("missing declared sessions:         " + ", ".join(fr["missing"]))
    if fr["calendar_ended"]:
        say("\nCALENDAR ENDED - the declared calendar stops 2027-12-31; extend "
            "CLOSED and EARLY_CLOSE in forward_freshness.py before reading it.")
        text = "\n".join(lines) + "\n"
        OUT.write_text(text, encoding="utf-8")
        LOG.parent.mkdir(exist_ok=True)
        LOG.write_text(text, encoding="utf-8")
        return 4
    say("")
    if fr["behind"] == 0:
        say(f"VERDICT: FRESH - the forward record holds the latest completed "
            f"declared session ({fr['latest']}).")
        rc = 0
    else:
        say(f"VERDICT: BEHIND {fr['behind']} - the forward record is "
            f"{fr['behind']} declared session(s) behind {fr['latest']}: "
            + ", ".join(fr["missing"]) + ". Run refresh_forward.py.")
        rc = 1
    text = "\n".join(lines) + "\n"
    OUT.write_text(text, encoding="utf-8")
    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text(text, encoding="utf-8")
    print(f"\nwrote {OUT.relative_to(ROOT)} and {LOG.relative_to(ROOT)}")
    return rc


if __name__ == "__main__":
    sys.exit(main())

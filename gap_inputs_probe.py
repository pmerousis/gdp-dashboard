#!/usr/bin/env python3
"""Re-test the two external inputs that still block work: quotes and era length.

Nothing here changes a rule, a threshold or a book. It sends a handful of read-only
requests and prints what the plan actually serves.

Decision rules, written before the run (2026-12-13):

  Q1  quotes. One GET /v3/quotes for AAPL in a 20-second window around 09:35 ET on
      the book's last session (2026-11-24).
        HTTP 200 with >= 1 result  -> quotes are on the plan; T1 is runnable. UNBLOCKED.
        HTTP 401                   -> the key itself is refused. KEY.
        HTTP 403 with an entitlement message ("not entitled" or
                                      "NOT_AUTHORIZED") -> the key is valid but the
                                      plan has no quotes. T1 stays blocked. BLOCKED.
        HTTP 404                   -> still "quotes are not on this key's plan".
                                      T1 stays blocked. Verdict BLOCKED.
        any other HTTP 403         -> KEY (the request was refused before the plan
                                      was read).
        anything else              -> report the code and treat as BLOCKED (unknown).

  Post-run correction (2026-12-23, labelled): the original rule (2026-12-13) mapped
  every HTTP 401/403 to KEY. Run 11 recorded a bare 32-character key: quotes
  returned HTTP 403 with {"status":"NOT_AUTHORIZED","message":"You are not
  entitled to this data. Please upgrade your plan ..."} while 5-minute bars on
  2025-03-03 returned HTTP 200. That 403 is a plan limit, not a refused key. The
  quotes 403 case now reads the message and returns BLOCKED; 401 stays KEY. Runs
  1-11 were made under the original rule and are kept in the log. In the era
  scan a 401 on any date returns KEY; a 403 on a date means that date is not
  served and the oldest-first scan continues.

  E1  era horizon. GET 5-minute bars for AAPL on seven candidate sessions, oldest
      first: 2023-12-01, 2024-06-03, 2024-12-16, 2025-03-03, 2025-06-02,
      2025-09-02, 2026-01-20 (the last is already pulled). A session "serves" if it
      returns >= 60 RTH bars. The list is oldest first, so the scan stops at the
      first date that serves: that is the era start, and the newer dates cannot
      move it. The two oldest dates are there so the REACHES branch can fire at
      all: with only the old four, the oldest session was 2024-12-16, 16.6 months
      back, so 21 months could never be reported. Then
        era_months = (2026-05-04 - era_start) / 30.44
        E1 = REACHES 21 m if era_months >= 21, else SHORT by (21 - era_months).
      The second branch is the expected one: the plan serves two years of 5-minute
      bars, and two years before 2026-12-13 is 2024-12-13.

  E2  cost. era_months / 3.4 months-per-window, against the 100 min the tracked
      2026-01-20..2026-05-01 pull cost. Printed, not acted on.

Exit codes, so an automated caller can tell a blocked probe from a clean one:

  0  every probe answered: quotes UNBLOCKED, and the era REACHES or is SHORT.
  1  a probe recorded BLOCKED: quotes 404 or an unknown reply, or no candidate
     session served bars.
  2  POLYGON_API_KEY is not set; nothing was sent.
  3  a probe recorded KEY, or the secret is URL-shaped and was not sent.
 64  a bad argument (usage error); nothing was sent.

  If one run holds both a BLOCKED and a KEY result, the exit code is 3.

Every run is appended to `logs/gap_inputs_probe.log`, with a run header that carries
'# run N  <UTC timestamp>  argv=...'. This is the file docs/FOLLOWUPS.md §7.1 cites as
evidence, so the run must write its own output, not be copied by hand. The log never
contains the secret: the key value is replaced by `<redacted>` before any write.

Usage:
    python3 gap_inputs_probe.py                    # normal run; refuses a URL-shaped key
    python3 gap_inputs_probe.py --allow-url-key    # ask anyway, to record what the
                                                   # server says about that value
    python3 gap_inputs_probe.py --base-url URL --log PATH
                                                   # ask another server (a local stub)
                                                   # and log there, so the tracked log
                                                   # keeps real runs only

Exit codes: 0 clean, 1 a probe recorded BLOCKED, 2 no key, 3 a probe recorded
KEY (or the secret is URL-shaped), 64 a bad argument. Codes 1 and 3 win over 0;
3 wins over 1.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime, time as dtime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parent
BASE = "https://api.polygon.io"
LOG = ROOT / "logs" / "gap_inputs_probe.log"

BOOK_LAST = date(2026, 11, 24)
BOOK_FIRST = date(2026, 5, 4)
TARGET_MONTHS = 21.0
WINDOW_MONTHS = 3.4          # 2026-01-20..2026-05-01, one page per symbol
WINDOW_MINUTES = 100.0       # what that window cost


RPM = 5.0                    # the plan's request cap, so we do not get a 429
_last = [0.0]


def spaced() -> None:
    wait = 60.0 / RPM - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    _last[0] = time.time()


class Tee:
    """Append stdout to the run log, with the secret replaced."""

    def __init__(self, path: Path, secret: str) -> None:
        self.stream = sys.stdout
        self.fh = path.open("a", encoding="utf-8")
        self.secret = secret

    def write(self, s: str) -> int:
        if self.secret:
            s = s.replace(self.secret, "<redacted>")
        self.stream.write(s)
        self.fh.write(s)
        self.fh.flush()
        return len(s)

    def flush(self) -> None:
        self.fh.flush()


def start_log(argv: list[str], secret: str) -> None:
    """Send stdout to the log and write this run's header."""
    n = 1
    if LOG.exists():
        with LOG.open(encoding="utf-8") as fh:
            n += sum(1 for line in fh if line.startswith("# run "))
    sys.stdout = Tee(LOG, secret)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"# run {n}  {stamp}  argv={argv}  key_present={bool(secret)}")


def check_key(k: str, allow_url: bool) -> bool:
    """True if the value can be sent. A URL is a saved page, not a key."""
    if "://" in k or "/" in k or len(k) > 80:
        print(f"KEY: the saved secret does not look like an API key "
              f"({len(k)} chars, starts {k[:2]!r}, contains a URL separator).")
        if not allow_url:
            print("No request was sent. This value is a link or a saved page, not a key.")
            print("Copy the bare key from the Polygon dashboard (API keys) and save it")
            print("as POLYGON_API_KEY in Settings -> Project settings -> Secrets.")
            print("   VERDICT: KEY - plan state unreadable, so quotes and era stay open.")
            return False
        print("--allow-url-key: sending the read-only probes anyway, to record what "
              "the server says about this value. The value itself is not printed.")
    return True


def get(url: str) -> tuple[int, dict | str]:
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")[:200]
        return e.code, body


def not_entitled(body: dict | str) -> bool:
    """True when a 403 body says the key is valid but the plan lacks the data."""
    s = str(body).lower()
    return "not entitled" in s or "not_authorized" in s


def probe_quotes(k: str) -> str:
    """Ask for quotes. Returns UNBLOCKED, BLOCKED or KEY."""
    t = datetime.combine(BOOK_LAST, dtime(9, 35, 0), NY)
    lo = int(t.timestamp() * 1000) - 10_000
    hi = int(t.timestamp() * 1000) + 10_000
    url = (f"{BASE}/v3/quotes/AAPL?timestamp.gte={lo}&timestamp.lte={hi}"
           f"&limit=10&apiKey={k}")
    spaced()
    code, body = get(url)
    print(f"Q1 /v3/quotes AAPL {BOOK_LAST} 09:35 ET  -> HTTP {code}")
    if code == 200 and isinstance(body, dict):
        n = len(body.get("results") or [])
        print(f"   results={n}  status={body.get('status')}")
        print("   VERDICT: UNBLOCKED - quotes are served; T1 can be measured.")
        return "UNBLOCKED"
    if code == 404:
        print(f"   body: {str(body)[:160]}")
        print("   VERDICT: BLOCKED - quotes are still not on this key's plan.")
        return "BLOCKED"
    if code in (401, 403):
        print(f"   body: {str(body)[:160]}")
        if code == 403 and not_entitled(body):
            print("   VERDICT: BLOCKED - the key is valid but quotes are not on this plan.")
            return "BLOCKED"
        print("   VERDICT: KEY - the request was refused before the plan was read.")
        return "KEY"
    print(f"   body: {str(body)[:160]}")
    print("   VERDICT: BLOCKED (unknown response).")
    return "BLOCKED"


def bars_5m(k: str, day: str) -> int:
    url = (f"{BASE}/v2/aggs/ticker/AAPL/range/5/minute/{day}/{day}"
           f"?adjusted=true&limit=50000&apiKey={k}")
    spaced()
    code, body = get(url)
    if code == 401:
        print(f"   {day}: HTTP 401 (key refused) {str(body)[:80]}")
        return -2
    if code != 200 or not isinstance(body, dict):
        print(f"   {day}: HTTP {code} {str(body)[:80]}")
        return -1
    out = 0
    for b in body.get("results") or []:
        hm = datetime.fromtimestamp(b["t"] / 1000, NY).time()
        if dtime(9, 30) <= hm <= dtime(15, 55):
            out += 1
    print(f"   {day}: HTTP 200, {len(body.get('results') or [])} bars, {out} in RTH")
    return out


def probe_era(k: str) -> str:
    """Ask how far back bars go. Returns OK, or BLOCKED if no session served."""
    print("E1 earliest session the plan serves (AAPL, 5-minute):")
    earliest = None
    for day in ("2023-12-01", "2024-06-03", "2024-12-16", "2025-03-03",
                "2025-06-02", "2025-09-02", "2026-01-20"):
        n = bars_5m(k, day)
        if n == -2:
            print("   VERDICT: KEY - the key was refused before the era could be read.")
            return "KEY"
        if n >= 60:
            earliest = day
            print("   stop: this is the oldest date that serves, so it is the era start")
            break
    if earliest is None:
        print("   VERDICT: no candidate session served bars; era cannot be extended.")
        return "BLOCKED"
    months = (BOOK_FIRST - date.fromisoformat(earliest)).days / 30.44
    print(f"   era start {earliest}: {months:.1f} months before the book's "
          f"{BOOK_FIRST}")
    if months >= TARGET_MONTHS:
        print(f"   E1: REACHES {TARGET_MONTHS:.0f} m.")
    else:
        print(f"   E1: SHORT by {TARGET_MONTHS - months:.1f} m - "
              f"{TARGET_MONTHS:.0f} m is not on this plan.")
    windows = months / WINDOW_MONTHS
    print(f"E2 cost: {windows:.1f} windows of ~{WINDOW_MONTHS} m at "
          f"~{WINDOW_MINUTES:.0f} min per window, "
          f"~{windows * WINDOW_MINUTES:.0f} min total "
          f"(~{windows * WINDOW_MINUTES / 60:.1f} h).")
    return "OK"


def parse_args(argv: list[str]) -> tuple[str, Path, bool]:
    """Return (base url, log path, allow_url_key)."""
    base, log, allow_url = BASE, LOG, False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--allow-url-key":
            allow_url = True
        elif a in ("--base-url", "--log"):
            if i + 1 >= len(argv):
                print(f"{a} needs a value", file=sys.stderr)
                raise SystemExit(64)
            v = argv[i + 1]
            i += 1
            if a == "--base-url":
                base = v.rstrip("/")
            else:
                log = Path(v)
        else:
            print(f"unknown argument {a!r}", file=sys.stderr)
            raise SystemExit(64)
        i += 1
    return base, log, allow_url


def main() -> int:
    global BASE, LOG
    argv = sys.argv[1:]
    BASE, LOG, allow_url = parse_args(argv)
    k = os.environ.get("POLYGON_API_KEY") or os.environ.get("MASSIVE_API_KEY") or ""
    start_log(argv, k)
    if not k:
        print("POLYGON_API_KEY is not set; nothing to probe")
        return 2
    if not check_key(k, allow_url=allow_url):
        return 3
    quotes = probe_quotes(k)
    era = probe_era(k)
    print("VERDICT: done")
    if "KEY" in (quotes, era):
        return 3
    if "BLOCKED" in (quotes, era):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

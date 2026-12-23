#!/usr/bin/env python3
"""Check gap_inputs_probe.py's exit codes and era branches against a local stub.

This is a check, not a research file: it changes no rule, threshold or book, and it
never talks to Polygon. It starts a stub server on 127.0.0.1, runs the probe with
`--base-url` and `--log /tmp/...`, and checks the exit code and the printed verdict.
The tracked log is not touched.

Written before the run (2026-12-13), one rule per case:

  all dates serve        quotes 200, 7 dates 200 -> UNBLOCKED, era start 2023-12-01,
                         REACHES, exit 0
  only 2025-06-02+ serve quotes 200, scan stops at 2025-06-02 -> SHORT, exit 0
  bars 401, quotes 404   -> KEY, exit 3 (401 on bars is a key refusal)
  key is a URL           -> nothing sent, exit 3
  no key                 -> exit 2
  bad argument           -> exit 64

Case added 2026-12-23 (post-run correction for the quotes 403 rule):
  quotes 403 NOT_AUTHORIZED (not entitled), bars all 200 -> BLOCKED, exit 1
  (the key is valid but quotes are not on the plan; not KEY).

Exit 0 if every case matches, 1 if any case fails.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from datetime import datetime, time as dtime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
HERE = Path(__file__).resolve().parent
LOG = Path("/tmp/gap_inputs_probe_selfcheck.log")
TEST_KEY = "TESTKEY0123456789"

MODE = "all"


def bars(day: str) -> dict:
    base = datetime.combine(datetime.fromisoformat(day).date(), dtime(9, 30), NY)
    return {"status": "OK",
            "results": [{"t": int(base.timestamp() * 1000) + k * 300_000} for k in range(78)]}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path.startswith("/v3/quotes/"):
            if MODE == "entitled":
                body, code = ({"status": "NOT_AUTHORIZED",
                               "message": "You are not entitled to this data."}, 403)
            else:
                body, code = ({"status": "OK", "results": [{"bid": 1.0}]}, 200) \
                    if MODE != "blocked" else ({"error": "Unknown API Key"}, 404)
        else:
            day = self.path.split("?")[0].rsplit("/", 1)[-1]
            if MODE == "blocked":
                body, code = {"error": "Unknown API Key"}, 401
            elif MODE == "entitled" or MODE == "all" or day >= MODE:
                body, code = bars(day), 200
            else:
                body, code = {"error": "not found"}, 404
        raw = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args) -> None:
        pass


def run(args: list[str], key: str | None) -> tuple[int, str]:
    env = {k: v for k, v in os.environ.items() if k not in ("POLYGON_API_KEY", "MASSIVE_API_KEY")}
    if key is not None:
        env["POLYGON_API_KEY"] = key
    LOG.unlink(missing_ok=True)
    r = subprocess.run([sys.executable, "gap_inputs_probe.py", *args],
                       cwd=HERE, env=env, capture_output=True, text=True, timeout=300)
    out = r.stdout + r.stderr
    if LOG.exists():
        out += LOG.read_text(encoding="utf-8")
        LOG.unlink()
    return r.returncode, out


def main() -> int:
    global MODE
    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = ["--base-url", f"http://127.0.0.1:{srv.server_port}"]
    log = ["--log", str(LOG)]
    cases = [
        ("all dates serve", "all", base + log, TEST_KEY, 0, ("REACHES 21 m",)),
        ("only 2025-06-02+", "2025-06-02", base + log, TEST_KEY, 0,
         ("era start 2025-06-02", "SHORT by 10.0 m")),
        ("bars 401, quotes 404", "blocked", base + log, TEST_KEY, 3, ("VERDICT: KEY",)),
        ("quotes 403 not entitled", "entitled", base + log, TEST_KEY, 1,
         ("BLOCKED", "not on this plan", "REACHES 21 m")),
        ("url-shaped key", "all", base + log, "https://example.com/key", 3, ("VERDICT: KEY",)),
        ("no key", "all", base + log, None, 2, ("POLYGON_API_KEY is not set",)),
        ("bad argument", "all", ["--nope"], TEST_KEY, 64, ("unknown argument",)),
    ]
    bad = 0
    for name, mode, args, key, want_code, wants in cases:
        MODE = mode
        code, out = run(args, key)
        miss = [w for w in wants if w not in out]
        ok = code == want_code and not miss
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name}: exit {code} (want {want_code})"
              + (f", missing {miss}" if miss else ""))
    srv.shutdown()
    print("all cases pass" if not bad else f"{bad} case(s) failed")
    return 0 if not bad else 1


if __name__ == "__main__":
    sys.exit(main())

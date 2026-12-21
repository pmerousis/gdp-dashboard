#!/usr/bin/env python3
"""F3 — the one-shot isotonic test of P&L on |gap|, pre-registered in PREREG_GE6 §4.

`docs/PREREG_GE6.md` §4 fixes the test: one isotonic (monotone non-decreasing)
regression of per-trade net P&L on |gap|, fit with a session-clustered
bootstrap, seed 20261202, 10,000 draws; statistic: the p-value of the >=10%
cell's mean against zero under that fit; sample: the crossing has to hold at
>=6% and at >=10% without re-cutting. It is scored ONCE on the forward log
(sessions after 2026-11-24) and never re-cut.

This file only executes that rule. It changes no threshold, book or ledger.

Operational reading of §4 (written before the first real run, 2026-12-19):
  - data: data/ge6_forward_log.csv (the forward log named in §4 and §6: one
    row per forward >=6% trade), sessions after 2026-11-24; net P&L = the
    net column (gross minus the 2.86 bps tick floor, a lower bound, not a spread).
  - Correction, 2026-12-21: the first version of this runner read
    data/fade_book_fwd.csv (all forward trades, including gaps below 6%)
    instead of data/ge6_forward_log.csv, for both the sample and the guard.
    It was corrected to the forward log before any score existed (neither
    version reached the guard). The rule in PREREG_GE6 §4 is unchanged.
  - one draw: resample sessions with replacement (seed 20261202), gather their
    trades, fit PAVA isotonic regression of net P&L on |gap|, and take the
    fitted cell mean (mean fitted value over the drawn trades in the cell) for
    >=6% and for >=10%.
  - p-value: two-sided percentile bootstrap p = 2 * min(P(draw <= 0),
    P(draw >= 0)), capped at 1. The raw (non-isotonic) cell mean p-value is
    printed beside it for comparison only.
  - PASS: both p-values < 0.05 (the usual two-sided 5% level); FAIL: either
    cell's interval lies entirely below zero; otherwise INCONCLUSIVE. Reported
    once with that one of these three labels.
  - guard: the test is not scored while the forward >=6% log holds fewer than
    40 trades over 20 sessions (the G2 sample floor). This is an operational
    guard so a thin log is not scored early; it is not a change to §4.
  - one shot: when scored, the output is written to data/f3_isotonic.txt and
    any later run refuses to overwrite it unless --overwrite is passed. That
    flag exists for a data correction, not for a re-look.

Usage:
    python3 f3_isotonic.py               # status; scores only if the guard allows
    python3 f3_isotonic.py --selfcheck   # synthetic data only, never reads the log
    python3 f3_isotonic.py --overwrite   # allow a second write (data correction)

Exit codes:
    0  scored and PASS, or selfcheck passed
    1  scored and FAIL or INCONCLUSIVE, or selfcheck failed
    2  input missing
    3  NOT RUNNABLE (guard) or output already exists (one-shot locked)
"""

from __future__ import annotations

import argparse
import csv
import math
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
FORWARD_LOG = DATA / "ge6_forward_log.csv"
OUT = DATA / "f3_isotonic.txt"
FLOOR_BPS = 2.86
SEED = 20261202
DRAWS = 10_000
GUARD_TRADES, GUARD_SESSIONS = 40, 20
ALPHA = 0.05


def pava(xs: list[float], ys: list[float]) -> list[float]:
    """Pool-adjacent-violators isotonic fit (non-decreasing), unit weights."""
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    blocks: list[list[float]] = []          # [sum_y, count, ...values]
    for i in order:
        blocks.append([ys[i], 1.0])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
            b = blocks.pop()
            blocks[-1][0] += b[0]
            blocks[-1][1] += b[1]
    out = [0.0] * len(xs)
    pos = 0
    for s, c in blocks:
        for _ in range(int(c)):
            out[order[pos]] = s / c
            pos += 1
    return out


def cell_fit_mean(xs: list[float], ys: list[float], lo: float, hi: float) -> float:
    fit = pava(xs, ys)
    vals = [f for x, f in zip(xs, fit) if lo <= x < hi]
    return sum(vals) / len(vals) if vals else float("nan")


def draw_stat(rows: list[tuple[str, float, float]], rng: random.Random,
              lo: float, hi: float) -> tuple[float, float]:
    """One session-clustered draw: (isotonic fitted cell mean, raw cell mean)."""
    sessions: dict[str, list[tuple[float, float]]] = {}
    for s, g, y in rows:
        sessions.setdefault(s, []).append((g, y))
    keys = sorted(sessions)
    xs: list[float] = []
    ys: list[float] = []
    for _ in keys:
        for g, y in sessions[keys[rng.randrange(len(keys))]]:
            xs.append(g)
            ys.append(y)
    raw = [y for g, y in zip(xs, ys) if lo <= g < hi]
    return cell_fit_mean(xs, ys, lo, hi), (sum(raw) / len(raw) if raw else float("nan"))


def two_sided_p(vals: list[float]) -> float:
    n = len(vals)
    le = sum(1 for v in vals if v <= 0)
    ge = sum(1 for v in vals if v >= 0)
    return min(1.0, 2.0 * min(le, ge) / n)


def classify(rows: list[tuple[str, float, float]]) -> tuple[str, dict]:
    out = {}
    for label, lo, hi in ((">=6%", 6.0, 1e9), (">=10%", 10.0, 1e9)):
        cells = [y for _, g, y in rows if lo <= g < hi]
        rng = random.Random(SEED)
        iso, raw = [], []
        for _ in range(DRAWS):
            a, b = draw_stat(rows, rng, lo, hi)
            iso.append(a)
            raw.append(b)
        out[label] = {
            "n": len(cells),
            "mean": sum(cells) / len(cells) if cells else float("nan"),
            "iso_p": two_sided_p(iso),
            "raw_p": two_sided_p(raw),
            "iso_lo": sorted(iso)[int(0.025 * DRAWS)],
            "iso_hi": sorted(iso)[int(0.975 * DRAWS) - 1],
        }
    passes = all(v["iso_p"] < ALPHA for v in out.values())
    below = any(v["iso_hi"] < 0 for v in out.values())
    verdict = "PASS" if passes else ("FAIL" if below else "INCONCLUSIVE")
    return verdict, out


def read_book() -> list[tuple[str, float, float]]:
    """Forward >=6% log rows after 2026-11-24: (session, |gap|, net at floor)."""
    rows = []
    with FORWARD_LOG.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["session"] <= "2026-11-24":
                continue
            gross = float(r["gross"])
            net = float(r["net"])
            floor_net = gross - FLOOR_BPS / 100.0
            if abs(net - floor_net) > 1e-3:
                raise ValueError(f"ge6 log net {net} != gross - floor {floor_net} "
                                 f"on {r['session']} {r['symbol']}")
            rows.append((r["session"], abs(float(r["gap_pct"])), net))
    return rows


def report(rows: list[tuple[str, float, float]]) -> tuple[str, dict]:
    verdict, out = classify(rows)
    sessions = len({s for s, _, _ in rows})
    lines = [f"F3 one-shot isotonic test (docs/PREREG_GE6.md §4)",
             f"sample: {len(rows)} forward trades over {sessions} sessions, "
             f"sessions after 2026-11-24, net of {FLOOR_BPS} bps floor",
             f"seed {SEED}, {DRAWS} session-clustered draws, alpha {ALPHA}",
             ""]
    for label, v in out.items():
        lines.append(f"{label:5} n={v['n']:3}  raw mean {v['mean']:+.3f}%  "
                     f"isotonic p {v['iso_p']:.4f}  raw p {v['raw_p']:.4f}  "
                     f"fitted 95% [{v['iso_lo']:+.3f}, {v['iso_hi']:+.3f}]")
    lines += ["", f"VERDICT: {verdict}"]
    return "\n".join(lines) + "\n", out


def selfcheck() -> int:
    rng = random.Random(7)
    ok = True
    # a) a real monotone step: should PASS
    real = []
    for i in range(12):
        for j in range(4):
            g = 3.0 + i * 1.5 + j * 0.2
            y = 0.15 * (g - 6.0) + rng.gauss(0, 0.4)
            real.append((f"2026-12-{i + 1:02d}", g, y))
    v_real, _ = classify(real)
    print(f"selfcheck monotone signal: {v_real} (expect PASS)")
    ok &= v_real == "PASS"
    # b) flat noise: should not PASS
    noise = []
    for i in range(12):
        for j in range(4):
            g = 3.0 + i * 1.5 + j * 0.2
            noise.append((f"2026-12-{i + 1:02d}", g, rng.gauss(0, 1.0)))
    v_noise, _ = classify(noise)
    print(f"selfcheck flat noise:      {v_noise} (expect INCONCLUSIVE or FAIL)")
    ok &= v_noise != "PASS"
    print("SELFCHECK:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--selfcheck", action="store_true")
    ap.add_argument("--overwrite", action="store_true")
    a = ap.parse_args(argv)
    if a.selfcheck:
        return selfcheck()
    if not FORWARD_LOG.exists():
        print(f"missing: {FORWARD_LOG.relative_to(ROOT)}")
        return 2
    rows = read_book()
    sessions = len({s for s, _, _ in rows})
    if OUT.exists() and not a.overwrite:
        print(f"NOT RUNNABLE - {OUT.relative_to(ROOT)} already exists; the test is "
              "one-shot (use --overwrite only for a data correction)")
        return 3
    if len(rows) < GUARD_TRADES or sessions < GUARD_SESSIONS:
        print(f"NOT RUNNABLE - forward >=6% log holds {len(rows)} trades over "
              f"{sessions} sessions; the guard needs {GUARD_TRADES} trades over "
              f"{GUARD_SESSIONS} sessions (G2 sample floor). No score was computed.")
        return 3
    text, _ = report(rows)
    print(text, end="")
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0 if "VERDICT: PASS" in text else 1


if __name__ == "__main__":
    sys.exit(main())

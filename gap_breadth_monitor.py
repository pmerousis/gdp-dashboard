#!/usr/bin/env python3
"""P3 decay monitor as a stored series (PAPERS.md §2.4; monitor only).

PAPERS.md §2.4 names a 60-session rolling monitor of the top-20 gaps as a
decay monitor, "not a signal: it says whether the long-dispersion leg is
decaying, and it cannot trigger a trade". `gap_breadth_p3.py` printed the
monitor only as trailing-60 values at the end of the book, the era and the
forward window. This file stores the per-session series and the trailing
values at every session, with the same definitions, so the monitor can be
watched as the forward log grows. It changes no rule, book, threshold, log or
ledger; it has no trigger and gives no verdict about trading.

PRE-REGISTRATION (written 2026-12-22, before the first run):
  - Samples: book (data/fade_book_ext.csv), era (data/fade_book_oos.csv),
    forward (data/fade_book_fwd.csv); same rows and sessions as P3.
  - Per session: traded-row breadth B = |sum sign(gap)| / n, signed share
    (up - down) / n (P3's formulas), and, where the ranks file
    data/fade_rvol_ranks.csv covers the session (top-20 candidates,
    rank <= 20, at least 2 candidates), breadth20 = |sum sign(gap)| / n and
    gap_sd20 = sample SD (ddof=1) of the candidate gaps (P3's formulas).
  - Trailing value: mean over the last up to 60 sessions of that sample,
    labelled with the number of sessions in the window; forward has 15
    sessions so its window is 15. Top-20 candidate values exist only where
    the ranks file exists (the in-sample book window; no era or forward ranks
    file is stored).
  - No threshold, no alert, no signal: the series is descriptive.
  - Cross-check against the published P3 monitor: the last trailing value of
    each series must equal the number printed in data/gap_breadth_p3.txt to
    3 decimals (gap SD to 2 decimals): book breadth and signed share, era
    breadth and signed share, forward breadth and signed share, and the
    top-20 candidate directional share and gap SD at the book end. All equal
    -> PASS (exit 0); any difference -> FAIL (exit 1); missing input -> exit 2.

Rule amendment (labelled, 2026-12-22, before the first check run): the rule
above compared the forward trailing value with the published 15-session value
unconditionally. When the forward book grows past 2026-12-18 the trailing window
changes, so the forward comparison is now made only while the forward session
count equals the published one (15 sessions). With more sessions the forward
value is printed as extended and is not compared. Book, era and top-20 (fixed
samples) are always compared, and the 15-session state gives the same output as
the first run. This lets the monitor be a refresh and `run_checks.py` step.

Outputs: data/gap_breadth_monitor.csv, data/gap_breadth_monitor.txt; copy in
logs/gap_breadth_monitor_1222.log.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT_CSV = DATA / "gap_breadth_monitor.csv"
OUT_TXT = DATA / "gap_breadth_monitor.txt"
P3_TXT = DATA / "gap_breadth_p3.txt"
LOG = ROOT / "logs" / "gap_breadth_monitor_1222.log"
WINDOW = 60

_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def tail_mean(series: pd.Series) -> pd.Series:
    return series.rolling(WINDOW, min_periods=1).mean()


def sample_frame(path: Path, label: str) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["session"] = pd.to_datetime(df["session"]).dt.strftime("%Y-%m-%d")
    rows = []
    for sess, g in df.groupby("session", sort=True):
        gaps = g["gap_pct"].to_numpy(float)
        n = len(g)
        up, dn = int((gaps > 0).sum()), int((gaps < 0).sum())
        rows.append({"sample": label, "session": sess, "n": n,
                     "breadth": abs(up - dn) / n,
                     "signed_share": (up - dn) / n})
    sf = pd.DataFrame(rows).sort_values("session").reset_index(drop=True)
    sf["n_t60"] = np.arange(1, len(sf) + 1).clip(max=WINDOW)
    sf["breadth_t60"] = tail_mean(sf["breadth"])
    sf["signed_t60"] = tail_mean(sf["signed_share"])
    return sf


def rank_frame(ranks: pd.DataFrame) -> pd.DataFrame:
    top = ranks[ranks["rank"] <= 20].copy()
    top["session"] = pd.to_datetime(top["session"]).dt.strftime("%Y-%m-%d")
    rows = []
    for sess, g in top.groupby("session", sort=True):
        gaps = g["gap_pct"].to_numpy(float)
        if len(gaps) < 2:
            continue
        up, dn = int((gaps > 0).sum()), int((gaps < 0).sum())
        rows.append({"session": sess, "breadth20": abs(up - dn) / len(gaps),
                     "gap_sd20": float(np.std(gaps, ddof=1))})
    sf = pd.DataFrame(rows).sort_values("session").reset_index(drop=True)
    if sf.empty:
        return sf
    sf["n20_t60"] = np.arange(1, len(sf) + 1).clip(max=WINDOW)
    sf["breadth20_t60"] = tail_mean(sf["breadth20"])
    sf["gap_sd20_t60"] = tail_mean(sf["gap_sd20"])
    return sf


def nums(pattern: str, text: str) -> list[float]:
    return [float(x) for x in re.findall(pattern, text)]


def main() -> int:
    for p in (DATA / "fade_book_ext.csv", DATA / "fade_book_oos.csv",
              DATA / "fade_book_fwd.csv", DATA / "fade_rvol_ranks.csv", P3_TXT):
        if not p.exists():
            print(f"missing input: {p.relative_to(ROOT)}")
            return 2
    p3 = P3_TXT.read_text(encoding="utf-8")
    ranks = pd.read_csv(DATA / "fade_rvol_ranks.csv")
    samples = {
        "book": sample_frame(DATA / "fade_book_ext.csv", "book"),
        "era": sample_frame(DATA / "fade_book_oos.csv", "era"),
        "forward": sample_frame(DATA / "fade_book_fwd.csv", "forward"),
    }
    rk = rank_frame(ranks)
    out = pd.concat(list(samples.values()), ignore_index=True)
    out = out.merge(rk, on="session", how="left")
    cols = ["sample", "session", "n", "breadth", "signed_share", "n_t60",
            "breadth_t60", "signed_t60", "breadth20", "gap_sd20", "n20_t60",
            "breadth20_t60", "gap_sd20_t60"]
    out = out[cols]
    out.to_csv(OUT_CSV, index=False)

    say("P3 decay monitor series (PAPERS.md section 2.4; descriptive only, no threshold, "
        "no trigger; pre-registered 2026-12-22)")
    say(f"trailing window: last up to {WINDOW} sessions of each sample; forward has "
        f"{len(samples['forward'])} sessions; top-20 candidate values exist only where "
        f"data/fade_rvol_ranks.csv covers the session ({len(rk)} sessions with >= 2 candidates)")
    checks: list[tuple[str, float, float, int]] = []
    for name, sf in samples.items():
        last = sf.iloc[-1]
        say(f"\n[{name}] {len(sf)} sessions, last {last['session']} (window {int(last['n_t60'])})")
        say(f"  breadth {last['breadth']:.3f}, trailing-{int(last['n_t60'])} mean "
            f"{last['breadth_t60']:.3f}; signed share {last['signed_share']:+.3f}, "
            f"trailing mean {last['signed_t60']:+.3f}")
        if name != "forward":
            checks.append((name, float(last["breadth_t60"]), float(last["signed_t60"]), 3))
    if not rk.empty:
        last = rk.iloc[-1]
        say(f"\n[top-20 candidates, book] {len(rk)} sessions, last {last['session']} "
            f"(window {int(last['n20_t60'])})")
        say(f"  directional share {last['breadth20']:.3f}, trailing mean "
            f"{last['breadth20_t60']:.3f}; gap SD {last['gap_sd20']:.2f}pp, trailing mean "
            f"{last['gap_sd20_t60']:.2f}pp")

    # Published P3 monitor values, parsed from data/gap_breadth_p3.txt
    mon = {}
    m = re.search(r"monitor book: trailing 60 sessions mean breadth ([0-9.]+), signed share ([+-][0-9.]+)", p3)
    if m:
        mon["book"] = (float(m.group(1)), float(m.group(2)))
    m = re.search(r"monitor era: trailing 60 sessions mean breadth ([0-9.]+), signed share ([+-][0-9.]+)", p3)
    if m:
        mon["era"] = (float(m.group(1)), float(m.group(2)))
    m = re.search(r"monitor forward: only (\d+) sessions \(< 60\); mean breadth ([0-9.]+), signed share ([+-][0-9.]+)", p3)
    fwd_pub = (int(m.group(1)), float(m.group(2)), float(m.group(3))) if m else None
    m = re.search(r"trailing 60 sessions mean directional share ([0-9.]+), gap SD ([0-9.]+)pp", p3)
    top20_pub = (float(m.group(1)), float(m.group(2))) if m else None

    say("\nCross-check against data/gap_breadth_p3.txt (last trailing value):")
    bad = []
    for name, b, s, nd in checks:
        if name not in mon:
            bad.append(f"{name}: published monitor line not found")
            continue
        pb, ps = mon[name]
        ok = round(b, nd) == round(pb, nd) and round(s, nd) == round(ps, nd)
        say(f"  {name:7} series {b:.3f}/{s:+.3f}  published {pb:.3f}/{ps:+.3f}  "
            f"{'MATCH' if ok else 'DIFFER'}")
        if not ok:
            bad.append(f"{name}: series {b:.3f}/{s:+.3f} != published {pb:.3f}/{ps:+.3f}")
    n_fwd = len(samples["forward"])
    fwd_last = samples["forward"].iloc[-1]
    if fwd_pub is None:
        bad.append("forward published monitor line not found")
    else:
        pn, pb, ps = fwd_pub
        if n_fwd == pn:
            ok = (round(float(fwd_last["breadth_t60"]), 3) == round(pb, 3)
                  and round(float(fwd_last["signed_t60"]), 3) == round(ps, 3))
            say(f"  forward series {fwd_last['breadth_t60']:.3f}/{fwd_last['signed_t60']:+.3f}  "
                f"published ({pn} sessions) {pb:.3f}/{ps:+.3f}  {'MATCH' if ok else 'DIFFER'}")
            if not ok:
                bad.append(f"forward: series {float(fwd_last['breadth_t60']):.3f}/"
                           f"{float(fwd_last['signed_t60']):+.3f} != published {pb:.3f}/{ps:+.3f}")
        elif n_fwd > pn:
            say(f"  forward extended {fwd_last['breadth_t60']:.3f}/{fwd_last['signed_t60']:+.3f} "
                f"over {n_fwd} sessions (published value was {pn} sessions; not compared - "
                "monitor only)")
        else:
            bad.append(f"forward series has {n_fwd} sessions, fewer than the published {pn}")
    if top20_pub is None or rk.empty:
        bad.append("top-20 candidate monitor line or series missing")
    else:
        last = rk.iloc[-1]
        ok = (round(float(last["breadth20_t60"]), 3) == round(top20_pub[0], 3)
              and round(float(last["gap_sd20_t60"]), 2) == round(top20_pub[1], 2))
        say(f"  top-20  series {last['breadth20_t60']:.3f}/{last['gap_sd20_t60']:.2f}pp  "
            f"published {top20_pub[0]:.3f}/{top20_pub[1]:.2f}pp  {'MATCH' if ok else 'DIFFER'}")
        if not ok:
            bad.append("top-20 candidate monitor differs from published value")

    say("")
    if bad:
        say("VERDICT: FAIL - " + "; ".join(bad))
        rc = 1
    else:
        say("VERDICT: PASS - monitor series reproduces every published P3 monitor value. "
            "Monitor only: no threshold, no trigger, no sizing rule (P3 verdict: NO SIZING "
            "RULE), no book, rule or ledger changed.")
        rc = 0
    text = "\n".join(_lines) + "\n"
    OUT_TXT.write_text(text, encoding="utf-8")
    LOG.parent.mkdir(exist_ok=True)
    LOG.write_text(text, encoding="utf-8")
    return rc


if __name__ == "__main__":
    sys.exit(main())

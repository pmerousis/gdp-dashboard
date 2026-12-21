#!/usr/bin/env python3
"""Pre-registered check: does the fade short side fail when SPY gaps up?

PRE-REGISTRATION (written 2026-12-21, before this run was seen):

Background. paper_backtests.py H5 (descriptive) found the fade book's holdings
net beta becomes more negative when SPY gaps up (slope -0.888 per 1% gap,
corr -0.424), and FOLLOWUPS.md sections 4 and 6 found the long side replicated
out of sample (+0.47% book, +0.47% era) while the short side flipped (+0.37%
book, -0.59% era). Question: does the short-side weakness concentrate on
sessions when SPY gaps up?

Data. data/fade_book_ext.csv (344 trades / 114 sessions, 2026-05-04..11-24) and
data/fade_book_oos.csv (148 trades / 60 sessions, 2026-01-20..04-30). SPY
overnight gap = SPY open / prior close - 1, in percent, from the clean daily
panel built by paper_engine.load_panel() (data/cache split-adjusted plus the
scaled data/cache_fwd tail; it covers both samples). Gross pnl in percent as
stored; net at the 2.86 bps floor and at 18 bps is reported as a secondary
shift. Sessions missing SPY gap are dropped and the count is printed.

Primary split: SPY gap-up session = SPY overnight gap > 0; other = gap <= 0.
Primary statistic: for each sample (book, era) and pooled, mean gross pnl of
SHORT trades on gap-up sessions minus mean gross pnl of SHORT trades on other
sessions, with a 95% CI from a session-clustered bootstrap (10,000 draws, seed
20261221; resample sessions with replacement and recompute both means).
Decision rule: "SHORT-SIDE CONCENTRATION" SUPPORTED if (a) in BOTH the book
and the era the SHORT mean on gap-up sessions is lower than on other sessions,
AND (b) the pooled session-clustered bootstrap 95% CI of that difference lies
entirely below zero. Otherwise NOT SUPPORTED.

Secondary, no verdict: the same split for LONG trades and for all trades;
SPY gap magnitude (|gap| >= 0.5% vs < 0.5%); a sensitivity excluding the two
disclosed corrupt boundary rows (FDX 2026-05-04, CRWD 2026-07-02); per-cell
counts and net shifts. No book, rule, threshold or ledger is changed.

Outputs: data/fade_spy_gap_split.txt, data/fade_spy_gap_split.csv; copy in
logs/fade_spy_gap_split_1221.log.
Exit codes: 0 completed, 2 missing input.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

import paper_engine as pe

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT_TXT = DATA / "fade_spy_gap_split.txt"
OUT_CSV = DATA / "fade_spy_gap_split.csv"
LOG = ROOT / "logs" / "fade_spy_gap_split_1221.log"
DRAWS = 10_000
SEED = 20261221
FLOOR = 2.86 / 100.0
STRESS = 18.0 / 100.0
BOUNDARY = {("2026-05-04", "FDX"), ("2026-07-02", "CRWD")}

_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def cluster_means(trades: pd.DataFrame, mask: pd.Series) -> tuple[float, float, float, float]:
    """Mean of mask=True and mask=False trades and the clustered CI of the diff.

    Sessions are resampled with replacement (one session = all its trades in the
    two groups); a draw returns mean(True) - mean(False).
    """
    keys = sorted(trades["session"].unique())
    pos = {k: i for i, k in enumerate(keys)}
    n = len(keys)
    a_sum = np.zeros(n)
    a_cnt = np.zeros(n)
    b_sum = np.zeros(n)
    b_cnt = np.zeros(n)
    for row, m in zip(trades.itertuples(index=False), mask):
        i = pos[row.session]
        if m:
            a_sum[i] += row.pnl
            a_cnt[i] += 1
        else:
            b_sum[i] += row.pnl
            b_cnt[i] += 1
    ma = a_sum.sum() / a_cnt.sum() if a_cnt.sum() else float("nan")
    mb = b_sum.sum() / b_cnt.sum() if b_cnt.sum() else float("nan")
    rng = np.random.default_rng(SEED)
    pick = rng.integers(0, n, size=(DRAWS, n))
    ca = a_cnt[pick].sum(axis=1)
    cb = b_cnt[pick].sum(axis=1)
    da = np.where(ca > 0, a_sum[pick].sum(axis=1) / np.maximum(ca, 1), np.nan)
    db = np.where(cb > 0, b_sum[pick].sum(axis=1) / np.maximum(cb, 1), np.nan)
    d = da - db
    d = d[np.isfinite(d)]
    lo, hi = (np.percentile(d, [2.5, 97.5]) if len(d) else (np.nan, np.nan))
    return float(ma), float(mb), float(lo), float(hi)


def load_trades(spy_gap: pd.Series) -> tuple[pd.DataFrame, list[str]]:
    parts = []
    notes = []
    for name, path in (("book", DATA / "fade_book_ext.csv"),
                       ("era", DATA / "fade_book_oos.csv")):
        df = pd.read_csv(path)
        df["session"] = pd.to_datetime(df["session"]).dt.strftime("%Y-%m-%d")
        df["sample"] = name
        df["spy_gap_pct"] = df["session"].map(spy_gap)
        miss = int(df["spy_gap_pct"].isna().sum())
        if miss:
            notes.append(f"{name}: {miss} trades dropped (no SPY gap on session)")
            df = df[df["spy_gap_pct"].notna()]
        parts.append(df[["sample", "session", "symbol", "side", "pnl", "gap_pct",
                         "spy_gap_pct"]])
    return pd.concat(parts, ignore_index=True), notes


def block(label: str, tr: pd.DataFrame, rule: str) -> dict:
    if rule == "gap_up":
        mask = tr["spy_gap_pct"] > 0
        a_name, b_name = "SPY gap > 0", "SPY gap <= 0"
    else:
        mask = tr["spy_gap_pct"].abs() >= 0.5
        a_name, b_name = "|SPY gap| >= 0.5%", "|SPY gap| < 0.5%"
    short = tr[tr["side"] == "SHORT"]
    long_ = tr[tr["side"] == "LONG"]
    say(f"\n[{label}] split: {a_name} vs {b_name}")
    out = {}
    for name, sub in (("SHORT", short), ("LONG", long_), ("ALL", tr)):
        m = mask.loc[sub.index]
        ma, mb, lo, hi = cluster_means(sub, m)
        na = int((m).sum())
        nb = int((~m).sum())
        sa = sub.loc[m, "session"].nunique()
        sb = sub.loc[~m, "session"].nunique()
        out[name] = {"ma": ma, "mb": mb, "lo": lo, "hi": hi,
                     "na": na, "nb": nb, "sa": sa, "sb": sb}
        diff = ma - mb
        say(f"  {name:5} gap-up n {na:3} ({sa:3} sess) mean {ma:+.3f}%  |  "
            f"other n {nb:3} ({sb:3} sess) mean {mb:+.3f}%  |  "
            f"diff {diff:+.3f}%  95% CI [{lo:+.3f}%, {hi:+.3f}%]")
    return out


def main() -> int:
    for p in (pe.UNIVERSE_CSV, pe.CACHE, pe.FWD, DATA / "fade_book_ext.csv",
              DATA / "fade_book_oos.csv"):
        if not p.exists():
            print(f"missing input: {p}")
            return 2
    panel = pe.load_panel()
    spy_gap = ((panel.open["SPY"] / panel.close["SPY"].shift(1) - 1.0) * 100.0)
    spy_gap.index = spy_gap.index.strftime("%Y-%m-%d")
    tr, notes = load_trades(spy_gap)
    tr["gap_up"] = (tr["spy_gap_pct"] > 0).astype(int)
    tr["big_gap"] = (tr["spy_gap_pct"].abs() >= 0.5).astype(int)
    tr.to_csv(OUT_CSV, index=False)

    say("Fade short side by SPY overnight gap sign (pre-registered 2026-12-21)")
    say(f"spec: primary split SPY gap > 0 vs <= 0; session-clustered bootstrap "
        f"{DRAWS} draws, seed {SEED}; gross pnl in %")
    for n in notes:
        say(f"  note: {n}")
    say(f"trades: book {int((tr['sample'] == 'book').sum())} / era "
        f"{int((tr['sample'] == 'era').sum())}; sessions with SPY gap "
        f"{tr['session'].nunique()}; "
        f"gap-up sessions {tr.loc[tr['gap_up'] == 1, 'session'].nunique()}")

    res = {}
    for sample in ("book", "era"):
        res[sample] = block(f"{sample}", tr[tr["sample"] == sample], "gap_up")
    res["pooled"] = block("pooled", tr, "gap_up")

    b, e, p = res["book"]["SHORT"], res["era"]["SHORT"], res["pooled"]["SHORT"]
    both_lower = bool(b["ma"] < b["mb"] and e["ma"] < e["mb"])
    ci_below = bool(p["hi"] < 0)
    supported = both_lower and ci_below
    say("")
    say("Primary rule (SHORT only): both samples lower on SPY gap-up sessions AND "
        f"pooled CI entirely below zero -> "
        f"{'SUPPORTED' if supported else 'NOT SUPPORTED'}")
    say(f"  book lower on gap-up: {b['ma'] < b['mb']} ({b['ma']:+.3f}% vs {b['mb']:+.3f}%)")
    say(f"  era lower on gap-up:  {e['ma'] < e['mb']} ({e['ma']:+.3f}% vs {e['mb']:+.3f}%)")
    say(f"  pooled diff {p['ma'] - p['mb']:+.3f}% CI [{p['lo']:+.3f}%, {p['hi']:+.3f}%]")

    say("\nSecondary (no verdict): big-gap split |SPY gap| >= 0.5% vs < 0.5%")
    for sample in ("book", "era", "pooled"):
        sub = tr if sample == "pooled" else tr[tr["sample"] == sample]
        m = sub["big_gap"] == 1
        ma, mb, lo, hi = cluster_means(sub[sub["side"] == "SHORT"], m.loc[sub[sub["side"] == "SHORT"].index])
        say(f"  {sample:6} SHORT big-gap n {int(m.sum())} mean {ma:+.3f}% vs "
            f"other mean {mb:+.3f}% diff {ma - mb:+.3f}% CI [{lo:+.3f}%, {hi:+.3f}%]")

    keep = ~tr.apply(lambda r: (r["session"], r["symbol"]) in BOUNDARY, axis=1)
    clean = tr[keep]
    cp = block("pooled, excluding FDX 2026-05-04 and CRWD 2026-07-02", clean,
               "gap_up")["SHORT"]
    say(f"\nSensitivity excluding the two disclosed boundary rows: pooled SHORT diff "
        f"{cp['ma'] - cp['mb']:+.3f}% CI [{cp['lo']:+.3f}%, {cp['hi']:+.3f}%]")
    say("\nNet shift at 2.86 bps floor (-0.029%) and 18 bps (-0.180%): both group "
        "means and the difference shift by the same constant, so the CI and the "
        "verdict are unchanged.")

    OUT_TXT.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    LOG.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    print(f"\nwrote {OUT_TXT.relative_to(ROOT)}, {OUT_CSV.relative_to(ROOT)} and "
          f"{LOG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

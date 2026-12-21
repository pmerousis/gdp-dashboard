#!/usr/bin/env python3
"""P3 — gap breadth and the book's per-session P&L (pre-registered in PAPERS.md).

PRE-REGISTRATION (PAPERS.md section 2.4, written 2026-11-21; operational
formulas fixed here on 2026-12-21 before the first run):

PAPERS.md says: "Per session compute gap breadth — the signed net gap of the
top-20 list, or the share gapping the same way — and test whether the book's
per-session P&L is monotone in it. Decision rule: use for sizing only. If the
top breadth tercile's mean is <= 0 while the rest is positive, cap total open
risk at half in that tercile. Never change which names are traded. A separate
60-session rolling correlation of the top-20 gaps is a monitor, not a signal:
it says whether the long-dispersion leg is decaying, and it cannot trigger a
trade."

Operational reading of P3 (fixed before the run):
  - Book: data/fade_book_ext.csv (344 trades, 114 sessions). For each session
    take that session's traded fade trades. Directional breadth
    B = |sum_i sign(gap_i)| / n (0 = balanced, 1 = all gaps the same way).
    Also report the signed mean gap and signed share (up - down)/n.
  - Session P&L: mean trade pnl in percent (equal weight per trade), as in
    every other study; the session sum is printed beside it.
  - Terciles: order the sessions by (B, session date) and split into three
    equal-count groups (ties broken by date, so the split is deterministic).
    The top tercile is the highest-B group.
  - Monotonicity: Spearman rank correlation of B with session mean pnl, with
    a 10,000-draw session bootstrap 95% CI (seed 20261221); per-tercile
    means; and the top-tercile-minus-rest difference with the same clustered
    bootstrap CI.
  - Decision rule (P3): "CAP HALF IN TOP TERCILE" if the top breadth tercile's
    mean session P&L is <= 0 while the rest mean is > 0; otherwise
    "NO SIZING RULE". This is a sizing-only statement: no entry rule, book,
    threshold, ledger or live order changes.
  - Replication, descriptive: the same breadth statistics on the era book
    (data/fade_book_oos.csv, 148 trades / 60 sessions) and the forward book
    (data/fade_book_fwd.csv, 36 trades / 15 sessions), no separate verdict.
  - Monitor (operational reading of the 60-session rolling monitor): using
    data/fade_rvol_ranks.csv (top-20 candidates, rank <= 20, all sessions in
    the ranked sample), per session compute the directional share of the
    top-20 list and the cross-sectional standard deviation of its gaps; the
    monitor is the trailing 60-session mean of each, reported at the end of
    the book, the era and the forward window. It has no trigger.

Outputs: data/gap_breadth_p3.txt, data/gap_breadth_p3.csv; copy in
logs/gap_breadth_p3_1221.log.
Exit codes: 0 completed, 2 missing input.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
OUT_TXT = DATA / "gap_breadth_p3.txt"
OUT_CSV = DATA / "gap_breadth_p3.csv"
LOG = ROOT / "logs" / "gap_breadth_p3_1221.log"
DRAWS = 10_000
SEED = 20261221

_lines: list[str] = []


def say(s: str = "") -> None:
    print(s)
    _lines.append(s)


def session_frame(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["session"] = pd.to_datetime(df["session"]).dt.strftime("%Y-%m-%d")
    rows = []
    for sess, g in df.groupby("session", sort=True):
        gaps = g["gap_pct"].to_numpy(float)
        n = len(g)
        up = int((gaps > 0).sum())
        dn = int((gaps < 0).sum())
        breadth = abs(up - dn) / n
        rows.append({
            "session": sess, "n": n, "n_up": up, "n_down": dn,
            "breadth": breadth, "signed_share": (up - dn) / n,
            "mean_gap_pct": float(gaps.mean()),
            "mean_pnl": float(g["pnl"].mean()),
            "sum_pnl": float(g["pnl"].sum()),
            "win": float((g["pnl"] > 0).mean()),
        })
    return pd.DataFrame(rows)


def boot_spearman(x: np.ndarray, y: np.ndarray, sessions: np.ndarray) -> tuple:
    rng = np.random.default_rng(SEED)

    def rho(xx, yy):
        if len(xx) < 3:
            return float("nan")
        return float(pd.Series(xx).rank().corr(pd.Series(yy).rank()))

    point = rho(x, y)
    keys = sorted(set(sessions))
    idx = {k: np.flatnonzero(sessions == k) for k in keys}
    vals = []
    for _ in range(DRAWS):
        pick = rng.integers(0, len(keys), len(keys))
        ix = np.concatenate([idx[keys[j]] for j in pick])
        vals.append(rho(x[ix], y[ix]))
    vals = np.asarray(vals, float)
    vals = vals[np.isfinite(vals)]
    lo, hi = np.percentile(vals, [2.5, 97.5])
    return point, float(lo), float(hi)


def boot_diff(top: np.ndarray, rest: np.ndarray, top_sess: np.ndarray,
              rest_sess: np.ndarray) -> tuple:
    rng = np.random.default_rng(SEED + 1)
    # independent session resampling inside each group
    def one(vals, sess):
        keys = sorted(set(sess))
        g = [vals[sess == k] for k in keys]
        pick = rng.integers(0, len(keys), size=(DRAWS, len(keys)))
        means = np.empty(DRAWS)
        for i in range(DRAWS):
            means[i] = np.concatenate([g[j] for j in pick[i]]).mean()
        return means
    a = one(top, top_sess)
    b = one(rest, rest_sess)
    d = a - b
    point = float(top.mean() - rest.mean())
    lo, hi = np.percentile(d, [2.5, 97.5])
    return point, float(lo), float(hi)


def terciles(sf: pd.DataFrame) -> list[pd.DataFrame]:
    ordered = sf.sort_values(["breadth", "session"], kind="mergesort").reset_index(drop=True)
    return [ordered.iloc[ix] for ix in np.array_split(np.arange(len(ordered)), 3)]


def analyse(label: str, sf: pd.DataFrame, verdict: bool = False) -> dict:
    say(f"\n[{label}] {len(sf)} sessions, {int(sf['n'].sum())} trades, "
        f"mean per-trade pnl {sf['sum_pnl'].sum() / sf['n'].sum():+.3f}%")
    x = sf["breadth"].to_numpy(float)
    y = sf["mean_pnl"].to_numpy(float)
    sess = sf["session"].to_numpy(str)
    groups = terciles(sf)
    names = ["low B", "mid B", "top B"]
    rows = []
    for nm, g in zip(names, groups):
        rows.append(f"{nm}: B {g['breadth'].min():.2f}-{g['breadth'].max():.2f}  "
                    f"sessions {len(g):3}  mean/trade {g['mean_pnl'].mean():+.3f}%  "
                    f"sum {g['sum_pnl'].sum():+7.2f}pp  win {100 * (g['sum_pnl'] > 0).sum() / len(g):.1f}% sess+")
        say("  " + rows[-1])
    top, rest = groups[2], pd.concat(groups[:2])
    diff, lo, hi = boot_diff(top["mean_pnl"].to_numpy(float), rest["mean_pnl"].to_numpy(float),
                             top["session"].to_numpy(str), rest["session"].to_numpy(str))
    rho, rlo, rhi = boot_spearman(x, y, sess)
    say(f"  Spearman rho(breadth, session mean pnl) {rho:+.3f}  95% CI [{rlo:+.3f}, {rhi:+.3f}]")
    say(f"  top tercile minus rest: {diff:+.3f}%  95% CI [{lo:+.3f}%, {hi:+.3f}%]")
    out = {"label": label, "top": float(top["mean_pnl"].mean()),
           "rest": float(rest["mean_pnl"].mean()), "diff": diff, "lo": lo, "hi": hi,
           "rho": rho, "rlo": rlo, "rhi": rhi, "groups": groups}
    if verdict:
        ok = out["top"] <= 0 and out["rest"] > 0
        say("  P3 DECISION RULE: " + ("CAP HALF IN TOP TERCILE" if ok else "NO SIZING RULE")
            + " (needs top tercile mean <= 0 and rest mean > 0; sizing only, no entry rule change)")
        out["verdict"] = ok
    return out


def monitor(label: str, sf: pd.DataFrame, ranks: pd.DataFrame | None = None) -> None:
    if len(sf) >= 60:
        tail = sf.iloc[-60:]
        say(f"  monitor {label}: trailing 60 sessions mean breadth {tail['breadth'].mean():.3f}, "
            f"signed share {tail['signed_share'].mean():+.3f}")
    else:
        say(f"  monitor {label}: only {len(sf)} sessions (< 60); mean breadth "
            f"{sf['breadth'].mean():.3f}, signed share {sf['signed_share'].mean():+.3f}")
    if ranks is not None:
        top = ranks[ranks["rank"] <= 20].copy()
        top["session"] = pd.to_datetime(top["session"]).dt.strftime("%Y-%m-%d")
        per = []
        for sess, g in top.groupby("session", sort=True):
            gaps = g["gap_pct"].to_numpy(float)
            if len(gaps) < 2:
                continue
            up = int((gaps > 0).sum())
            dn = int((gaps < 0).sum())
            per.append((sess, abs(up - dn) / len(gaps), float(np.std(gaps, ddof=1))))
        per = pd.DataFrame(per, columns=["session", "breadth20", "gap_sd20"]).sort_values("session")
        tail = per.iloc[-60:]
        say(f"  top-20 candidate monitor ({label}, ranks file): {len(per)} sessions; trailing 60 "
            f"sessions mean directional share {tail['breadth20'].mean():.3f}, gap SD "
            f"{tail['gap_sd20'].mean():.2f}pp")


def main() -> int:
    for p in (DATA / "fade_book_ext.csv", DATA / "fade_book_oos.csv",
              DATA / "fade_book_fwd.csv"):
        if not p.exists():
            print(f"missing input: {p}")
            return 2
    ranks = None
    if (DATA / "fade_rvol_ranks.csv").exists():
        ranks = pd.read_csv(DATA / "fade_rvol_ranks.csv")

    say("P3: gap breadth and the book's per-session P&L (PAPERS.md section 2.4; "
        "operational formulas fixed 2026-12-21)")
    say(f"breadth B = |sum sign(gap)| / n per session; terciles by (B, session); "
        f"session bootstrap {DRAWS} draws, seed {SEED}")
    sf_book = session_frame(DATA / "fade_book_ext.csv")
    sf_era = session_frame(DATA / "fade_book_oos.csv")
    sf_fwd = session_frame(DATA / "fade_book_fwd.csv")

    res = analyse("book (in-sample)", sf_book, verdict=True)
    analyse("era (older out-of-sample)", sf_era)
    analyse("forward book", sf_fwd)

    say("\nMonitor (no trigger):")
    monitor("book", sf_book, ranks)
    monitor("era", sf_era)
    monitor("forward", sf_fwd)

    out = sf_book.copy()
    out["sample"] = "book"
    sf_era2 = sf_era.copy()
    sf_era2["sample"] = "era"
    sf_fwd2 = sf_fwd.copy()
    sf_fwd2["sample"] = "forward"
    pd.concat([out, sf_era2, sf_fwd2], ignore_index=True).to_csv(OUT_CSV, index=False)

    say("")
    say(f"P3 VERDICT: {'CAP HALF IN TOP TERCILE' if res.get('verdict') else 'NO SIZING RULE'} "
        f"(top tercile mean {res['top']:+.3f}%, rest {res['rest']:+.3f}%)")
    say("Sizing only: never changes which names are traded. No book, rule, threshold, "
        "forward log or ledger changed.")

    OUT_TXT.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    LOG.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    print(f"\nwrote {OUT_TXT.relative_to(ROOT)}, {OUT_CSV.relative_to(ROOT)} and "
          f"{LOG.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Are the newly collected months the same trade as the days we already had?

Every earlier study in this project was measured on 18 sessions of Yahoo
intraday data (2026-10-05..2026-11-02, 55 fades, +1.067% per trade). The
Polygon pull reaches back to 2026-05, so the identical rule can be replayed on
the months before that window. This splits the rebuilt book at a date and asks
whether the two halves are the same trade:

    sessions, trades, trades/session, mean P&L, total P&L, win rate

for each period, and the difference in mean P&L per trade between them. Every
interval is a session-clustered bootstrap (whole sessions resampled), because
trades inside one session share the same market tape and are not independent.

Nothing here decides anything: it is the read-out that says whether the
October edge is a stable property of the rule or a property of those 18 days.

Run:
    python3 fade_period_compare.py data/fade_book_ext.csv
    python3 fade_period_compare.py book.csv --split 2026-10-05 --by-session
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


def load(path: str | Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["session"] = pd.to_datetime(df["session"]).dt.date
    if "pnl" not in df.columns:
        raise SystemExit(f"{path}: no 'pnl' column")
    return df.sort_values(["session", "symbol"]).reset_index(drop=True)


def groups(df: pd.DataFrame) -> list[np.ndarray]:
    codes, _ = pd.factorize(df.session)
    return [np.flatnonzero(codes == k) for k in range(codes.max() + 1)]


def draw(df: pd.DataFrame, g: list[np.ndarray], rng) -> pd.DataFrame:
    pick = rng.integers(0, len(g), len(g))
    return df.iloc[np.concatenate([g[i] for i in pick])]


def describe(df: pd.DataFrame) -> dict:
    n = len(df)
    return dict(
        sessions=int(df.session.nunique()),
        trades=n,
        per_session=n / max(df.session.nunique(), 1),
        mean=float(df.pnl.mean()) if n else np.nan,
        total=float(df.pnl.sum()) if n else np.nan,
        win=float((df.pnl > 0).mean() * 100) if n else np.nan,
    )


def ci(df: pd.DataFrame, stat, n_boot: int = 3000, seed: int = 7) -> tuple:
    """Session-clustered bootstrap interval for `stat`."""
    if not len(df):
        return np.nan, np.nan, np.nan
    rng = np.random.default_rng(seed)
    g = groups(df)
    point = stat(df)
    draws = [stat(draw(df, g, rng)) for _ in range(n_boot)]
    draws = [d for d in draws if np.isfinite(d)]
    if not draws:
        return point, np.nan, np.nan
    return point, float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5))


def diff_ci(a: pd.DataFrame, b: pd.DataFrame, n_boot: int = 3000,
            seed: int = 7) -> tuple[float, float, float]:
    """Clustered interval for mean(a) - mean(b), resampling each side alone."""
    if not len(a) or not len(b):
        return np.nan, np.nan, np.nan
    rng = np.random.default_rng(seed)
    ga, gb = groups(a), groups(b)
    point = float(a.pnl.mean() - b.pnl.mean())
    draws = []
    for _ in range(n_boot):
        d = draw(a, ga, rng).pnl.mean() - draw(b, gb, rng).pnl.mean()
        if np.isfinite(d):
            draws.append(d)
    if not draws:
        return point, np.nan, np.nan
    return point, float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5))


def row(name: str, df: pd.DataFrame) -> str:
    s = describe(df)
    if not s["trades"]:
        return f"{name:<26} {'-':>6} {'-':>7} {'-':>9} {'-':>9} {'-':>8}"
    _, lo, hi = ci(df, lambda d: d.pnl.mean())
    return (f"{name:<26} {s['sessions']:>6} {s['trades']:>7} "
            f"{s['per_session']:>9.2f} {s['mean']:>+9.3f} {s['win']:>7.1f}%   "
            f"[{lo:+.2f}, {hi:+.2f}]")


def report(df: pd.DataFrame, split, by_session: bool = False) -> None:
    new = df[df.session < split]          # the months Polygon newly opened up
    old = df[df.session >= split]         # the window every earlier study used
    head = (f"{'period':<26} {'sess':>6} {'trades':>7} {'tr/sess':>9} "
            f"{'mean %':>9} {'win':>8}   95% CI (clustered)")
    print(f"book: {len(df)} trades, {df.session.nunique()} sessions "
          f"{min(df.session)}..{max(df.session)}")
    print(f"split at {split}: new = before, old = on/after\n")
    print(head)
    print("-" * len(head))
    print(row(f"old  {split}+", old))
    print(row("new  before split", new))
    print(row("all", df))

    if len(new) and len(old):
        d, lo, hi = diff_ci(new, old)
        print(f"\nnew - old mean P&L: {d:+.3f}%  [{lo:+.3f}, {hi:+.3f}]"
              f"  -> {'spans 0' if lo <= 0 <= hi else 'excludes 0'}")
        print(f"new total {describe(new)['total']:+.1f}% over "
              f"{describe(new)['sessions']} sessions vs "
              f"old total {describe(old)['total']:+.1f}% over "
              f"{describe(old)['sessions']}")

    for side in ("long", "short"):
        a, b = new[new.side == side], old[old.side == side]
        if len(a) or len(b):
            print(f"\n{side}: new n={len(a)} mean "
                  f"{a.pnl.mean() if len(a) else float('nan'):+.3f}  |  "
                  f"old n={len(b)} mean "
                  f"{b.pnl.mean() if len(b) else float('nan'):+.3f}")

    if by_session:
        print(f"\n{'session':<12} {'trades':>7} {'mean %':>9} {'total %':>9}")
        for sess, g in df.groupby("session"):
            tag = "new" if sess < split else "old"
            print(f"{str(sess):<12} {len(g):>7} {g.pnl.mean():>+9.3f} "
                  f"{g.pnl.sum():>+9.1f}  {tag}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("book", nargs="?", default="data/fade_book_ext.csv")
    ap.add_argument("--split", default="2026-10-05",
                    help="first date of the already-collected window")
    ap.add_argument("--by-session", action="store_true",
                    help="also list every session")
    args = ap.parse_args(argv)

    path = Path(args.book)
    if not path.exists():
        raise SystemExit(f"{path} not found — build the book first")
    df = load(path)
    if not len(df):
        raise SystemExit(f"{path}: empty book")
    split = pd.to_datetime(args.split).date()
    report(df, split, args.by_session)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

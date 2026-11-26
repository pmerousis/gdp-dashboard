#!/bin/bash
# Wait for the November pull, then rebuild everything that depends on it.
# Verifies before replacing artifacts, and keeps its backups inside the
# worktree (data/backups) because /tmp does not survive a runner restart.
# Snapshots are written ONLY as <book>_pre_<YYYYmmdd-HHMMSS>[-<pid>].csv, the pid
# being there to separate two runs in the same second. Do not reintroduce a fixed
# name, or a later run would overwrite the book it must verify against.
#
#   ./nov_after.sh <pull-pid> <end-date>
set -uo pipefail
cd "$(dirname "$0")"
PID="${1:-}"
END="${2:-2026-11-11}"
LOG=logs/nov_after.log
exec >>"$LOG" 2>&1
echo "=== $(date '+%F %T') waiting for pull pid=$PID, rebuild end=$END ==="

if [ -n "$PID" ]; then
  while kill -0 "$PID" 2>/dev/null; do sleep 10; done
fi
# A killed pull must not trigger a rebuild from partial data.
if ! grep -q "^done:" logs/nov_pull.log; then
  echo "=== $(date '+%F %T') pull did not report done; aborting rebuild ==="
  exit 1
fi
tail -3 logs/nov_pull.log

# Snapshot of the books as they stand BEFORE this run, under a dated name so a
# later run cannot overwrite the only evidence of what it was checking against.
# Every run therefore verifies against its own pre-run books, and the history of
# those snapshots stays on disk.
mkdir -p data/backups
STAMP="$(date '+%Y%m%d-%H%M%S')-$$"
export PRE_FADE="data/backups/fade_book_pre_${STAMP}.csv"
export PRE_BURST="data/backups/burst_book_pre_${STAMP}.csv"
cp -f data/fade_book_ext.csv "$PRE_FADE"
cp -f data/burst_book_trades.csv "$PRE_BURST"
echo "=== $(date '+%F %T') snapshots: $PRE_FADE / $PRE_BURST ==="

echo "=== $(date '+%F %T') rebuild cache_ext from merged bars ==="
python3 fade_book_ext.py --build --refresh || { echo "cache_ext build FAILED"; exit 1; }

echo "=== $(date '+%F %T') rebuild fade book to a temp path (end $END) ==="
python3 fade_book_ext.py --window "2026-05-03:$END" --out data/fade_book_ext_new.csv || {
  echo "fade book build FAILED"; exit 1; }

echo "=== $(date '+%F %T') verify and install the fade book ==="
python3 - <<'PY'
import os
import pandas as pd
pre = pd.read_csv(os.environ["PRE_FADE"])
new = pd.read_csv("data/fade_book_ext_new.csv")
for d in (pre, new):
    d["session"] = pd.to_datetime(d.session).dt.date
cut = pre.session.max()
sub = new[new.session <= cut]
m = pre.merge(sub, on=["symbol", "session"], suffixes=("_pre", "_new"))
diff = (m.pnl_pre - m.pnl_new).abs().max() if len(m) else float("nan")
print(f"fade: pre={len(pre)} ({os.path.basename(os.environ['PRE_FADE'])}) subset={len(sub)} "
      f"matched={len(m)} maxdiff={diff} new={len(new)}")
if len(m) == len(pre) and diff < 1e-9:
    new.to_csv("data/fade_book_ext.csv", index=False)
    print(f"INSTALLED fade book: {len(new)} trades, {new.session.nunique()} sessions, "
          f"last {new.session.max()}")
else:
    print("fade MISMATCH — old book kept, new file left at data/fade_book_ext_new.csv")
PY

echo "=== $(date '+%F %T') rebuild burst book (end $END) ==="
python3 burst_book.py --window "2026-05-04:$END" || echo "burst build FAILED"
python3 - <<'PY'
import os
import pandas as pd, shutil
pre = pd.read_csv(os.environ["PRE_BURST"])
new = pd.read_csv("data/burst_book_trades.csv")
for d in (pre, new):
    for c in ("signal_date", "entry_date", "exit_date"):
        d[c] = pd.to_datetime(d[c]).dt.date
# The book has no "held" column. What it does record is exit_date, and an exit
# dated at the backup's last session may be a hold merely truncated at the data
# edge -- burst_book.py marks unfinished positions at the last available bar.
# So a row counts as settled when it exited strictly before that edge, or when a
# stop filled on the edge (a stop price is fixed when it fires and cannot be
# revised by later bars). Everything else is allowed to extend.
edge = pre.exit_date.max()
final_fill = pre.why.astype(str).str.contains("stop", case=False, na=False)
settled = pre[(pre.exit_date < edge) | final_fill]
extended = pre[(pre.exit_date == edge) & ~final_fill]
m = settled.merge(new, on=["symbol", "signal_date"], suffixes=("_pre", "_new"))
diff = (m.pnl_pre - m.pnl_new).abs().max() if len(m) else float("nan")
px = (m.entry_px_pre - m.entry_px_new).abs().max() if len(m) else float("nan")
print(f"burst: pre={len(pre)} ({os.path.basename(os.environ['PRE_BURST'])}) "
      f"settled={len(settled)} (edge {edge}) matched={len(m)} "
      f"maxdiff={diff} max|dentry_px|={px} new={len(new)}")
print(f"burst: {len(extended)} edge-marked holds may extend with the new session")
if len(m) == len(settled) and diff < 1e-9 and px < 1e-9:
    print(f"burst book kept: {len(new)} rows, last entry {new.entry_date.max()}")
else:
    shutil.copy(os.environ["PRE_BURST"], "data/burst_book_trades.csv")
    print("burst MISMATCH on settled rows — restored the previous burst book")
PY

echo "=== $(date '+%F %T') regenerate November panels ==="
python3 november_panels.py > logs/nov_panels.log 2>&1 && {
  cp data/november_panels.html data/panel/index.html
  echo "panels regenerated: $(grep -c 'class=\"day\"' data/november_panels.html) day cards"
} || echo "panel regeneration FAILED (see logs/nov_panels.log)"

echo "=== $(date '+%F %T') finished ==="

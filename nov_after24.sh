#!/bin/bash
# Wait for the 19-23 November pull, then rebuild every book and panel that reads it.
# Same contract as nov_after18.sh: snapshot the books as they stood before the run,
# write rebuilt files to a temp path, install only if every shared session
# reproduces to the last digit. The window ends on 2026-11-23 because 24 November
# was still trading when the pull ran; END is inclusive here and passed straight
# to the builders.
#
#   ./nov_after24.sh <pull-pid> <end-date>
set -uo pipefail
cd "$(dirname "$0")"
PID="${1:-}"
END="${2:-2026-11-23}"
LOG=logs/nov_after24.log
exec >>"$LOG" 2>&1
echo "=== $(date '+%F %T') waiting for pull pid=$PID, rebuild end=$END ==="

if [ -n "$PID" ]; then
  while kill -0 "$PID" 2>/dev/null; do sleep 10; done
fi
if ! grep -q "^done:" logs/nov_pull24.log; then
  echo "=== $(date '+%F %T') pull did not report done; aborting rebuild ==="
  exit 1
fi
tail -4 logs/nov_pull24.log

mkdir -p data/backups
STAMP="$(date '+%Y%m%d-%H%M%S')-$$"
export PRE_FADE="data/backups/fade_book_pre_${STAMP}.csv"
export PRE_BURST="data/backups/burst_book_pre_${STAMP}.csv"
cp -f data/fade_book_ext.csv "$PRE_FADE"
cp -f data/burst_book_trades.csv "$PRE_BURST"
cp -f data/orb_nov_ext.csv "data/backups/orb_nov_ext_pre_${STAMP}.csv"
cp -f data/nov_top20_candidates.csv "data/backups/nov_top20_pre_${STAMP}.csv"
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
print(f"fade: pre={len(pre)} subset={len(sub)} matched={len(m)} "
      f"maxdiff={diff} new={len(new)}")
if len(m) == len(pre) and diff < 1e-9:
    new.to_csv("data/fade_book_ext.csv", index=False)
    print(f"INSTALLED fade book: {len(new)} trades, {new.session.nunique()} sessions, "
          f"last {new.session.max()}")
    added = new[new.session > cut]
    print(f"  new sessions: {sorted(added.session.unique())} ({len(added)} trades)")
else:
    print("fade MISMATCH — old book kept, new file left at data/fade_book_ext_new.csv")
PY

echo "=== $(date '+%F %T') rebuild burst book (end $END) ==="
python3 burst_book.py --window "2026-05-04:$END" || echo "burst build FAILED"
python3 - <<'PY'
import os, shutil
import pandas as pd
pre = pd.read_csv(os.environ["PRE_BURST"])
new = pd.read_csv("data/burst_book_trades.csv")
for d in (pre, new):
    for c in ("signal_date", "entry_date", "exit_date"):
        d[c] = pd.to_datetime(d[c]).dt.date
edge = pre.exit_date.max()
final_fill = pre.why.astype(str).str.contains("stop", case=False, na=False)
settled = pre[(pre.exit_date < edge) | final_fill]
extended = pre[(pre.exit_date == edge) & ~final_fill]
m = settled.merge(new, on=["symbol", "signal_date"], suffixes=("_pre", "_new"))
diff = (m.pnl_pre - m.pnl_new).abs().max() if len(m) else float("nan")
px = (m.entry_px_pre - m.entry_px_new).abs().max() if len(m) else float("nan")
print(f"burst: pre={len(pre)} settled={len(settled)} (edge {edge}) matched={len(m)} "
      f"maxdiff={diff} max|dentry_px|={px} new={len(new)}")
print(f"burst: {len(extended)} edge-marked holds may extend with the new session")
if len(m) == len(settled) and diff < 1e-9 and px < 1e-9:
    print(f"burst book kept: {len(new)} rows, last entry {new.entry_date.max()}")
else:
    shutil.copy(os.environ["PRE_BURST"], "data/burst_book_trades.csv")
    print("burst MISMATCH on settled rows — restored the previous burst book")
PY

echo "=== $(date '+%F %T') rebuild top20 candidates ==="
python3 nov_top20.py || echo "top20 build FAILED (its cross-check prints above)"

echo "=== $(date '+%F %T') rerun ORB bias on the extended cache ==="
python3 orb_nov_ext.py || echo "orb build FAILED"
echo "=== $(date '+%F %T') rerun the whole ORB record on the extended cache ==="
python3 orb_record_ext.py || echo "orb record build FAILED"

echo "=== $(date '+%F %T') regenerate the panels ==="
python3 november_panels.py >/dev/null 2>&1 || echo "november_panels FAILED"
python3 daily_panel.py >/dev/null 2>&1 || echo "daily_panel FAILED"
ls -la data/daily_panel.html data/november_panels.html

echo "=== $(date '+%F %T') finished ==="

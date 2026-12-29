# Download inputs: every data pull in the project

**Written:** 2026-12-29 (UTC). **Scope:** all raw price, bar and volume data
collected since the start of the project, with source, request, window,
universe, result, script and log for each pull. Use this file to repeat a
pull or to move the data to another machine. No API key value is written here.

Read these sections in order:

1. Common request rules and file shapes
2. All pulls at a glance (table)
3. Details of each pull
4. Caches that are copies or derived (no download)
5. Universes and symbol lists
6. What was not downloaded (limits and blocks)
7. Size on disk
8. Repeat commands

"Epoch ms" below means milliseconds since 1970-01-01 00:00 UTC, the time unit
the Polygon API uses. "End exclusive" means the end date itself is not in the
window; the last bar is from the session before it.

---

## 1. Common request rules and file shapes

### 1.1 Polygon (5-minute and 1-minute bars)

- Host: `https://api.polygon.io`. Fallback host in `premarket_volume.HOSTS`:
  `https://api.massive.com`.
- Plan: free "Stocks Basic" (2 years of history at 2026-12, 5 requests per
  minute, about 11,000-13,000 bars per page whatever `limit` asks).
- Key: environment variable `POLYGON_API_KEY` (also accepts
  `MASSIVE_API_KEY`); bare key only. Never commit or print it.
- 5-minute URL (written by `premarket_volume.build_url`, used by
  `pm_history.py`, `fade_oos_pull.py`, `forward_pull.py`, `era2_pull.py`,
  `nov_pull.py`, `premarket_volume.py`, `fade_vwap_volume.py`):

  ```
  GET {host}/v2/aggs/ticker/{SYMBOL}/range/5/minute/{start_ms}/{end_ms}
      ?adjusted=false&sort=asc&limit=50000&apiKey={KEY}
  ```

- 1-minute URL (`fade_1min_study.py`, `fade_1m_refresh.py`):

  ```
  GET {host}/v2/aggs/ticker/{SYMBOL}/range/1/minute/{start_ms}/{end_ms}
      ?adjusted=false&sort=asc&limit=50000&apiKey={KEY}
  ```

- `adjusted=false`: unadjusted prices. `sort=asc`. Pages follow `next_url`
  (the key is appended again); page cap per symbol: 20 in
  `premarket_volume._fetch_from`, 10 in `fade_1min_study`, 12 in
  `fade_vwap_volume`.
- Header: `User-Agent: Mozilla/5.0 (compatible; premarket-volume/1.0)`.
- Retries: 4 tries on HTTP 429/500/502/503/504, wait 15 s x attempt on 429 and
  4 s otherwise (`premarket_volume.request_json`); timeout 45 s per request
  (60 s in `fade_vwap_volume`). `pm_history.RateLimit` spaces requests to
  `rpm` (5 per minute unless stated).
- Raw file shape for the pull caches (`pm_oos`, `pm_fwd`, `pm_era2`,
  `pm_new*`, `pm_5m`, `pm_hist`):

  ```json
  {"from": <start_ms>, "to": <end_ms>,
   "bars": [{"t": <epoch ms>, "o": ..., "h": ..., "l": ..., "c": ..., "v": ...}, ...]}
  ```

  `pm_5m` and `pm_hist` also keep `vw` and `n` per bar (`pm_history` stores
  the full aggregate row). `pm_5m_vol` adds `"symbol"` and `"resolution": "5m"`;
  `pm_1m` adds `"resolution": "1m"` and keeps only `t, o, h, l, c` (no volume).
- Pipeline cache shape (`cache_ext`, `cache_oos`, `cache_fwd`, `cache_era2`):
  `{t, o, h, l, c, v}` columnar lists, `t` in epoch **seconds** (not ms).

### 1.2 Yahoo Finance (daily history and first 5-minute cache)

- Endpoint: `https://query1.finance.yahoo.com/v8/finance/chart/{symbol}`
  - with range: `?range={range}&interval={interval}&includePrePost=false`
    (`build_cache.py`, `top_volume.py`, `orb_pnl.py`)
  - with period: `?period1={p1}&period2={p2}&interval={interval}&includePrePost=false`
    (`build_cache.py` for 60d; `premarket_check.py` with `includePrePost=true`)
- Header: `User-Agent: Mozilla/5.0 (compatible; filter-research/1.0)`
  (`build_cache.py`). No API key. Retries on 429/500/502/503/504.
- Yahoo limit: 5-minute bars older than about 30 days are refused (HTTP 422).
  This is why the project moved to Polygon for 5-minute history.
- Yahoo pre-market bars carry OHLC but volume is 0.0 on every pre/post bar.

### 1.3 Session-time convention

All bar windows are set in New York time (America/New_York). Regular session
bars are 09:30-15:55 (bar start times; the 15:55 bar covers 15:55-16:00)
unless a pull says otherwise below. Pre-market bars are 04:00-09:25.

---

## 2. All pulls at a glance

| # | Pull (raw dir -> pipeline cache) | Feed, interval | Window (end exclusive unless noted) | Universe | Result | Script; log |
|---|---|---|---|---|---|---|
| A | `data/cache` (Yahoo first cache) | Yahoo: 5m `range=1mo`, 1d `range=2y` | 5m 2026-10-01..2026-11-02; 1d 2024-11-04..2026-11-02 | 506 symbols (S&P 500 list at pull time + QQQ, SPY, ^VIX) | 1012 files (506 5m + 506 1d) | `build_cache.py` |
| B | `data/pm_5m` + `data/pm_hist` (Polygon 5m, RTH + pre-market) | Polygon 5m | 2026-05-03 04:00 .. 2026-11-11 00:00 (`190` days back from 2026-11-10) | 507 symbols | 504 cached, 3 no bars (BRK-B, BF-B, ^VIX) | `pm_history.py`; `logs/pm_history.log` |
| B2 | `data/pm_new`, `pm_new19`, `pm_new24`, `pm_new25` (scratch pulls merged into `pm_5m` and `pm_hist`) | Polygon 5m | 4 windows: 2026-11-11..11-12, 11-12..11-19, 11-19..11-24, 11-24..11-25 | 507 symbols each | 503 cached + 4 no bars each (BRK-B, BF-B, KVUE, ^VIX); merged; final span 2026-05-04..2026-11-24 | `nov_pull.py`; `logs/nov_pull.log`, `nov_pull18.log`, `nov_pull24.log`, `nov_pull25.log` |
| C | `data/cache_ext` (book cache) | no new download: `pm_5m` + `cache` daily | 5m 2026-05-04..2026-11-24; 1d 2024-11-04..2026-11-24 | 503 5m / 506 1d names | 1009 files (503 5m + 506 1d) | `fade_book_ext.py --build`; `logs/book_ext.log` |
| D | `data/pm_oos/5m` -> `data/cache_oos` (first era) | Polygon 5m | 2026-01-20 09:30 .. 2026-05-01 00:00 | 507 symbols | 498 cached, 9 no bars (BRK-B, BF-B, ECHO, FDXF, HONA, SKYD, VMRK, VYLR, ^VIX) | `fade_oos_pull.py`; `logs/oos_pull.log` |
| E1 | `data/pm_era2/a/5m` -> `data/cache_era2/a` (second era, block A) | Polygon 5m | 2025-07-01 09:30 .. 2026-01-20 00:00 | 504 symbols | 494 cached, 10 no bars (BRK-B, BF-B, ECHO, P, FDXF, HONA, SKYD, VMRK, VYLR, ^VIX) | `era2_pull.py`; `logs/era2_pull_a_20261223.log`, `logs/era2_pull_shape_a_20261224.log` |
| E2 | `data/pm_era2/b/5m` -> `data/cache_era2/b` (second era, block B) | Polygon 5m | 2025-03-03 09:30 .. 2025-07-01 00:00 | 504 symbols | 491 cached, 13 no bars (BRK-B, BF-B, ECHO, P, FDXF, FISV, HONA, MRSH, Q, SKYD, VMRK, VYLR, ^VIX) | `era2_pull.py`; `logs/era2_pull_b_20261226.log`, `logs/era2_pull_shape_b_20261226.log` |
| F | `data/pm_fwd/5m` -> `data/cache_fwd` (forward record) | Polygon 5m | always starts 2026-11-25; end moves with each refresh, last 2026-12-29 (= 2026-12-28 last session) | 511 symbols now (507/509 earlier) | 507 cached, 4 no bars (BRK-B, BF-B, KVUE, ^VIX); cache 502 5m + 506 1d | `forward_pull.py`, `forward_cache.py`, `refresh_forward.py`; logs in §3.F |
| G | `data/pm_1m` (1-minute sequencing) | Polygon 1m, RTH 09:30-15:59 | per symbol: first book session - 1 day .. last book session + 2 days (now 2026-05-04..2026-11-19) | 193 book symbols (190 first, 3 added by the refresh) | 190 fetched first; 13 symbols refreshed to their tail | `fade_1min_study.py --fetch`, `fade_1m_refresh.py`; `logs/fade_1min_fetch.log`, `logs/fade_1m_refresh.log` |
| H | `data/pm_5m_vol` (entry VWAP cache) | Polygon 5m with `v` and `vw` | per symbol: min book session - 5 days .. max + 2 days (bars 2026-04-29..2026-11-20) | 193 book symbols | 193 files, 2828 s of fetch | `fade_vwap_volume.py`; `logs/fade_vwap_volume_fetch.log` |
| I | `data/pm_volume` (pre-market volume) | Polygon 5m extended hours | per symbol: first book session - 60 days .. last + 1 day, 04:00-16:00 NY (log window 2026-08-06..2026-11-03) | 51 symbols (the 55-trade panel) | 51 files | `premarket_volume.py`; `logs/pm_volume.log` |
| J | `data/premarket_features.csv` | Yahoo 5m `includePrePost=true` | per symbol: last 59 days ending at run time (sessions 2026-10-05..2026-11-02) | 51 symbols / 55 trades | 55 rows | `premarket_check.py`; `logs/analysis*.txt` era |
| K | `data/top_volume_last_week.csv`, `rvol_opening_bar_*.csv`, `relative_volume*.csv`, `orders_*.csv`, `orb_pnl_*.csv` | Yahoo daily `1mo` (top_volume), Yahoo 5m `1mo` (orb_pnl) | 1 month ending at run time; November 2026 outputs | S&P 500 list / rvol lists | small CSVs, no raw cache | `top_volume.py`, `orb_pnl.py` |

"->" means the raw pull is then converted into the pipeline cache format by
the build step of the same script (shape in §1.1).

---

## 3. Details of each pull

### A. `data/cache` - first Yahoo cache (filter study)

- Script: `build_cache.py`. Output: `data/cache/5m_{SYM}.json` and
  `data/cache/1d_{SYM}.json` (1012 files, 101.8 MB).
- Requests: `JOBS = (("5m", "1mo"), ("1d", "2y"))`, `includePrePost=false`,
  `EXTRA = ["SPY", "QQQ", "^VIX"]` added to the S&P 500 list from
  `top_volume.load_universe` (Wikipedia, with a bundled fallback list).
- Universe: 506 symbols (503 S&P 500 names at pull time + the 3 extras). The
  S&P 500 list has changed since; the current `data/sp500_symbols.csv` has
  503 rows, and 5 symbols pulled here (LNG, OKTA, RKT, ROIV, SN) are no longer
  in that CSV.
- Result on disk: 5-minute bars 2026-10-01..2026-11-02 (about 1 month; Yahoo
  refuses older 5-minute bars), daily bars 2024-11-04..2026-11-02 (2 years).
- Columnar shape `{t, o, h, l, c, v}`, `t` in epoch seconds.
- Re-running skips symbols already cached.

### B. `data/pm_5m`, `data/pm_hist` - Polygon 5-minute and pre-market pull

- Script: `pm_history.py`; fetch is run through `forward_pull`/`fade_oos_pull`
  style `fetch()` in `pm_history.py`. Window default: `default_window(days=190)`
  - 190 calendar days back from the last weekday, start at 04:00 NY, end at
  00:00 NY the day after the end date. Log window: 2026-05-03..2026-11-10.
- Universe `pm_history.universe()`: symbols in `data/sp500_symbols.csv` (503),
  then names with a daily file `data/cache/1d_*.json` (adds LNG, OKTA, RKT,
  ROIV, SN, QQQ, SPY, ^VIX), duplicates removed: 507 at pull time, 511 today.
- Result: 504 symbols cached; 3 without bars (BRK-B, BF-B, ^VIX). One request
  per symbol; bars split by time into:
  - `data/pm_5m/{SYM}.json`: regular session 09:30-15:55 (this is the only
    cache that carries the 09:30 bar), bars keep `t, o, h, l, c, v, vw, n`.
  - `data/pm_hist/{SYM}.json`: pre-market 04:00-09:25, same bar fields.
- Resumable: a file whose `from`/`to` covers the window is skipped.
- The log shows HTTP 429 waits during the pull (the limiter and retries
  handled them; 0 failed).

### B2. `nov_pull.py` - November top-ups merged into `pm_5m` and `pm_hist`

`pm_history.fetch` writes one file per symbol for the requested window only,
so the November sessions (after the original pull ended on 10 November) were
fetched into scratch directories and merged by timestamp into the main
caches. `merge_dir` refuses to drop bars; nothing existing was lost.

| Run | Scratch dir | Window (log) | rpm | Result (log) | Merged |
|---|---|---|---|---|---|
| 1 | `data/pm_new` | 2026-11-11..2026-11-12 | 6-ish | 503 cached, 4 no bars (BRK-B, BF-B, KVUE, ^VIX) | `pm_5m`: 503 files, 39171 new bars; `pm_hist`: 420 files, 6826 new bars |
| 2 | `data/pm_new19` | 2026-11-12..2026-11-19 | 240 | stopped early: 50 cached, 4 no bars; resumed to completion | `pm_5m`: 503 files, 195874 new bars; `pm_hist`: 494 files, 30304 new bars |
| 3 | `data/pm_new24` | 2026-11-19..2026-11-24 | 240 | stopped early: 270 cached, 4 no bars; resumed to completion | `pm_5m`: 503 files, 117600 new bars; `pm_hist`: 499 files, 23712 new bars |
| 4 | `data/pm_new25` | 2026-11-24..2026-11-25 | 240 | 503 cached, 4 no bars | `pm_5m`: 503 files, 39180 new bars; `pm_hist`: 395 files, 6425 new bars |

- Each scratch pull used the same universe (507 symbols) and the 5-minute URL
  of §1.1; the printed window starts at 00:00 NY of the start date.
- Final state: `pm_5m` 504 files, 2026-05-04..2026-11-24; `pm_hist` 504 files,
  2026-05-04..2026-11-24.
- A different window needs its own `--scratch` directory, or `covered()` sees
  the old window as satisfied.

### C. `data/cache_ext` - the book cache

- Script: `fade_book_ext.py --build` (redirects `filter_research.CACHE` to
  `data/cache_ext`; no rule changed). No download in this step.
- Inputs: `data/pm_5m` (Polygon 09:30-15:55 bars, 2026-05-04..2026-11-24) for
  the 5-minute cache and for the daily rows inside the window; `data/cache`
  Yahoo daily history before the window for the rest of the daily series.
- Output: `data/cache_ext/5m_{SYM}.json` (503 files) and
  `data/cache_ext/1d_{SYM}.json` (506 files); 1009 files, 347.9 MB.
  - 5m span 2026-05-04..2026-11-24, 09:30-15:55, 78 bars per full session.
  - 1d span 2024-11-04..2026-11-24.
- Daily volume inside the window is the sum of the Polygon bars, not Yahoo's
  daily volume, so RVOL uses one feed.
- Note: `data/cache_ext` daily closes differ from `data/cache` by a
  near-constant factor on 2026-05-04..2026-09-03 for nine names (APH, CRWD,
  CVNA, DD, FDX, HON, KLAC, MNST, SPGI); this is documented and guarded in
  `paper_data_check.py`, and copied (not edited) by `fault_clean_rebuild.py`.

### D. First era: `data/pm_oos/5m` -> `data/cache_oos`

- Script: `fade_oos_pull.py` (no flag = fetch; then `--build` and `--run`,
  one action per call).
- Window: `START=2026-01-20`, `END=2026-05-01` exclusive; `start_ms` = 09:30
  NY on the start date, `end_ms` = 00:00 NY on the end date. Bars
  2026-01-20..2026-04-30 (60 sessions).
- Universe: `pm_history.universe()` = 507 symbols at pull time.
- Result: 507 to fetch, 498 cached, 9 without RTH bars (BRK-B, BF-B, ECHO,
  FDXF, HONA, SKYD, VMRK, VYLR, ^VIX), 0 failed. About 195 minutes at 5/min.
- Raw: `data/pm_oos/5m/{SYM}.json` (498 files, 250.8 MB), RTH filter
  09:30-15:55, 5-minute boundaries only, fields `t,o,h,l,c,v` (drop `vw`,`n`;
  `t` stays in ms in the raw file).
- Cache: `data/cache_oos/5m_{SYM}.json` (497 files) + `1d_{SYM}.json`
  (506 files); 1003 files, 170.9 MB. 1d = Yahoo daily before the era plus
  daily rows summed from the era's Polygon 5m bars; index tickers without a
  pull keep the Yahoo daily file.
- `--guard` runs `era_cache_audit.py` and `corporate_action_audit.py --guard`.

### E1/E2. Second era: `data/pm_era2/{a,b}/5m` -> `data/cache_era2/{a,b}`

- Script: `era2_pull.py` (reuses `fade_oos_pull` code with redirected
  directories; each block has its own raw pull, cache, audits and book).
- Pre-registration: `docs/SECOND_ERA_PLAN.md` (written 2026-12-22).
  CLI: the fetch needs `--fetch`; `--build`, `--run`, `--shape`, `--status`
  are separate actions; `--block a|b` selects the block.
- Universe: `era2_pull.universe()` = symbols in `data/sp500_symbols.csv` (503)
  plus index tickers that have a Yahoo daily file (`^VIX`): 504 symbols.
- Window rule: same ms rule as the first era (`start_ms` 09:30 NY on start,
  `end_ms` 00:00 NY on end).
- Block A (`a`): `2025-07-01..2026-01-20`, bars 2025-07-01..2026-01-16
  (block described as 139 sessions in the plan). 504 symbols, 494 cached,
  10 without RTH bars (BRK-B, BF-B, ECHO, P, FDXF, HONA, SKYD, VMRK, VYLR,
  ^VIX), 0 failed. Log `logs/era2_pull_a_20261223.log`.
- Block B (`b`): `2025-03-03..2025-07-01`, bars 2025-03-03..2025-06-30
  (about 83 sessions). 504 symbols, 491 cached, 13 without RTH bars (BRK-B,
  BF-B, ECHO, P, FDXF, FISV, HONA, MRSH, Q, SKYD, VMRK, VYLR, ^VIX),
  0 failed. Log `logs/era2_pull_b_20261226.log`. Block B's start date is the
  oldest date the plan served on 2026-12-23 (`gap_inputs_probe.py` run 12:
  2025-03-03 HTTP 200; 2024-12-16 HTTP 403).
- Ticker alias: in both blocks the symbol BNY was pulled under Polygon ticker
  `BK`, because Polygon's BNY aggregates before the 2026-06-01 switch belong
  to a different issuer; see the labelled data correction in `era2_pull.py`
  and `era2_cache_audit.py`.
- Raw: `data/pm_era2/a/5m/` 494 files, `data/pm_era2/b/5m/` 491 files
  (985 files together, 734.1 MB).
- Cache: `data/cache_era2/a/` and `data/cache_era2/b/` (1000 + 997 = 1997
  files, 458.0 MB): 5m from the block pull, 1d = Yahoo daily before the block
  start plus daily rows summed from the block bars.
- Audit/build sequence: `era2_pull.py --shape`, `era2_cache_audit.py`,
  `era2_boundary_pool.py`, `era2_clean_rebuild.py` (logs
  `logs/era2_*_2026122*.log`).

### F. Forward record: `data/pm_fwd/5m` -> `data/cache_fwd`

- Scripts: `forward_pull.py --fetch` (calls `fade_oos_pull.fetch` with the
  forward directories), `forward_cache.py --build`, then `--run` builds
  `data/fade_book_fwd.csv`. `refresh_forward.py` runs the whole chain plus
  the 11 checks.
- Window rule: always starts `2026-11-25` (a fetch overwrites each symbol
  file with only the requested window); end date is exclusive. Default end:
  today (UTC), plus one day when UTC hour is >= 22. Pass `--end` to set it.
- `start_ms` 09:30 NY on 2026-11-25 = `1795617000000`; `end_ms` 00:00 NY on
  the end date (for 2026-12-29: `1798520400000`).
- Rate `--rpm 5`.
- Universe: `pm_history.universe()`; it grew with the S&P list / daily cache:
  507 (Nov 2026), 509 (from 2026-12-18), 511 (from 2026-12-25). Current 511
  list in §5. `^VIX` file is `_VIX.json`.
- Runs (all logs in `logs/`):

| Log | `--end` | End = last session | Universe | Result |
|---|---|---|---|---|
| `forward_pull.log` | 2026-11-29 | 2026-11-28 | 507 | 503 cached, 4 no bars (BRK-B, BF-B, KVUE, ^VIX) |
| `forward_pull_1202a.log` | 2026-12-02 | 2026-12-01 | 507 | interrupted mid-run (logged up to 220/507); no `done` line |
| `forward_pull_1203.log` | 2026-12-03 | 2026-12-02 | 507 | 503 cached, 4 no bars |
| `fwd_fetch_all_1218.log` | 2026-12-18 | 2026-12-17 | 509 | 505 cached, 4 no bars |
| `fwd_fetch_1219.log` | 2026-12-19 | 2026-12-18 | 509 | 505 cached, 4 no bars |
| `refresh_forward_1222.log` | no fetch | - | - | cache/book rebuild only |
| `refresh_1219.log` | no fetch | - | - | checks only |
| `refresh_forward_20261225.log` | 2026-12-24 | 2026-12-23 | 511 | 507 cached, 4 no bars (BRK-B, BF-B, KVUE, ^VIX) |
| `refresh_forward_20261227.log` | 2026-12-25 | 2026-12-24 | 511 | 507 cached, 4 no bars |
| `refresh_forward_20261229.log` | 2026-12-29 | 2026-12-28 | 511 | 507 cached, 4 no bars; 836,459 bars in 507 files |

- Raw: `data/pm_fwd/5m/{SYM}.json` (507 files, 78.2 MB), RTH filter
  09:30-15:55, 5-minute boundaries, fields `t,o,h,l,c,v`, `t` in ms.
- Cache (`forward_cache.py --build`): `data/cache_fwd/5m_{SYM}.json` (502
  files) + `1d_{SYM}.json` (506 files); 1008 files, 71.0 MB. 5m comes only
  from the forward pull; 1d = `data/cache_ext/1d_*.json` up to the pull's
  first date plus daily rows summed from the pull (baseline from the book's
  own feed, 2024-11-04..2026-12-28).
- Universe pin for `forward_cache.py --run`: `data/sp500_symbols.csv`
  (`top_volume.FALLBACK_LIST`).

### G. `data/pm_1m` - 1-minute bars for the sequencing study

- Scripts: `fade_1min_study.py --fetch`, then `fade_1m_refresh.py`.
- URL: 1-minute aggregates of §1.1, `HOSTS[0]` only (`api.polygon.io`),
  rate 5/min, up to 10 pages per symbol.
- Filter: keep bars 09:30-15:59 New York time; fields `t, o, h, l, c` only
  (the vendor's `v` is dropped).
- Window per symbol: `needed_windows`: `min(session) - 1 day` to
  `max(session) + 2 days` at 00:00 NY, for the symbols in the fade book that
  existed then (326 trades / 110 sessions / 193 symbols).
- Result of the first pull (2026-11-22): 190 symbols needed, 190 fetched,
  0 left; log `logs/fade_1min_fetch.log`.
- Refresh (`fade_1m_refresh.py`, 2026-11-22): 13 symbols had a cache that
  stopped before their last book session (AMD, APH, BE, COHR, COIN, DELL, HD,
  LITE, LOW, NVDA, SMCI, SNDK, TXT); it fetched from the missing session
  (2026-11-12 .. 2026-11-18) to the window end, merged new bars on timestamp
  (old bars never dropped), and wrote backups to
  `data/backups/pm_1m_pre_refresh_20261122_155418/`. Log
  `logs/fade_1m_refresh.log`, CSV `data/fade_1m_refresh.csv`.
- Current state: 193 files, 136.4 MB, bars 2026-05-04..2026-11-19.

### H. `data/pm_5m_vol` - measured entry VWAP (5-minute bars with volume)

- Script: `fade_vwap_volume.py` (fetch + report).
- URL: 5-minute aggregates of §1.1 on `api.polygon.io`, with `v` and `vw`
  kept; a bar without `v` or `vw` stops the run (no silent drop).
- Window per symbol (`window_for`): `min(book session) - 5 days` to
  `max(book session) + 2 days`; on disk `from`/`to` in epoch ms and
  `"resolution": "5m"`. Bars observed 2026-04-29..2026-11-20.
- Universe: the 193 symbols of the fade book at 2026-11-22 (326 trades / 110
  sessions).
- Result: 193 symbols to fetch, all 193 fetched; fetch elapsed 2828 s (~47
  minutes); log `logs/fade_vwap_volume_fetch.log`. Files 193, 48.8 MB.
- Used for: entry VWAP = `vw` of the 09:35 bar; exit VWAP = `vw` of the
  15:55 bar.

### I. `data/pm_volume` - pre-market volume panel (Polygon)

- Script: `premarket_volume.py`. URL: the 5-minute aggregates of §1.1 (the
  aggregates endpoint returns extended-hours bars; there is no RTH-only
  switch), hosts `api.polygon.io` then `api.massive.com`.
- Window per symbol (`window`): `min(book session) - 60 calendar days`
  (start 04:00 NY) to `max(book session) + 1 day` (end 16:00 NY). Log:
  `window 2026-08-06 .. 2026-11-03, 51 symbols, 5 req/min`.
- Result: 51 symbols to fetch, 51 files (45.5 MB); about 11 minutes at
  5/min. Raw bar rows keep `t,o,h,l,c,v,vw,n`; file keeps
  `symbol`, `resolution`, `from`, `to`, `bars`.
- Features written to `data/pm_volume_features.csv` (55 rows).
- Caveat: Polygon aggregates count only "qualifying" trades, so pre-market
  volume undercounts the consolidated tape, consistently across symbols.

### J. Yahoo small pulls (no raw cache kept)

- `data/premarket_features.csv` (55 rows, 55 trades, 51 symbols, sessions
  2026-10-05..2026-11-02): written by `premarket_check.py`. Request:
  `https://query1.finance.yahoo.com/v8/finance/chart/{SYM}?period1=...&period2=...&interval=5m&includePrePost=true`
  with `p1 = now - 59 days`, `p2 = now`. Only price structure is usable:
  volume is 0.0 on every pre-market Yahoo bar.
- `data/top_volume_last_week.csv` (and the `--top` / weekly outputs):
  `top_volume.py`, Yahoo daily `range=1mo&interval=1d`, default universe
  `data/sp500_symbols.csv` (Wikipedia refresh with fallback).
- `data/orb_pnl_*.csv`, `data/orders_*.csv` (November 2026): `orb_pnl.py`,
  Yahoo `range=1mo&interval=5m&includePrePost=false`, symbols from the
  rvol lists (e.g. `data/rvol_opening_bar_vs_daily.csv`).

---

## 4. Caches that are copies or derived (no download)

| Path | Files | Size | How it is made |
|---|---|---|---|
| `data/cache_ext_adj/` | 1009 | 349.2 MB | `fault_clean_rebuild.py` (2026-12-27): copy of `cache_ext`; nine names' 5m and daily o/h/l/c on fault dates scaled to the `data/cache` close; new files only |
| `data/cache_oos_adj/` | 1003 | 173.6 MB | `era_clean_rebuild.py` (2026-12-22): split-adjusted copy of `cache_oos`; 12 mismatch names scaled per era date; new files only |
| `data/cache_era2_adj/a/`, `b/` | 1997 | 472.2 MB | `era2_clean_rebuild.py` (2026-12-25, 2026-12-27): split-adjusted copies of each block cache; new files only |
| `data/panel/index.html` | 1 | ~0 | `november_panels.py` / `daily_panel.py`: HTML panels from the books |
| `data/backups/` | 240 | 149.4 MB | timestamped copies of the 1-minute cache and study reports before changes |
| `data/nbbo/` | 0 | 0 | empty; no NBBO or quote pull exists (see §6) |

Derived outputs (books, study tables, reports, follow-ups, HTML pages) come
from these caches and from each other; they are not downloads. Do not edit
any old cache, book, log, result or ledger by hand.

---

## 5. Universes and symbol lists

- `data/sp500_symbols.csv`: 503 rows (`symbol,name`), the pinned universe
  used by `forward_cache.py --run` and `era2_pull.py`. `top_volume.py`
  refreshes the list from Wikipedia and keeps this CSV as fallback.
- `pm_history.universe()`: `sp500_symbols.csv` first, then names that have
  `data/cache/1d_*.json`, duplicates removed. Today 511 (the 503 plus LNG,
  OKTA, RKT, ROIV, SN, QQQ, SPY, ^VIX). Earlier pulls logged 507 and 509
  symbols because the S&P list and the daily files changed over time.
- `era2_pull.universe()`: `sp500_symbols.csv` plus index tickers that have a
  Yahoo daily file (`^VIX`): 504 symbols in both second-era blocks.
- `fade_oos_pull` (first era) and `forward_pull` (forward) use
  `pm_history.universe()`: 507 at the first-era pull, 507/509/511 in the
  forward pulls.
- Files are named `{SYMBOL}.json` with `^` and `/` replaced by `_` (`^VIX` ->
  `_VIX.json`).
- Name changes and new listings inside the windows (e.g. FDXF, HONA, ECHO,
  KVUE, VMRK, VYLR, SKYD, FISV, MRSH, Q, P) are why some symbols have no bars
  in some windows; the lists above name every such symbol per pull.

Full current 511-symbol list (`pm_history.universe()`, in order):

```
MMM, AOS, ABT, ABBV, ACN, ADBE, AMD, AFL, A, APD, ABNB, AKAM, ALB, ALGN, ALLE,
LNT, ALL, GOOGL, GOOG, MO, AMZN, AMCR, AEE, AEP, AXP, AIG, AMT, AWK, AMP, AME,
AMGN, APH, ADI, AON, APA, APO, AAPL, AMAT, APP, APTV, ACGL, ADM, ARES, ANET,
AJG, AIZ, T, ATO, ADSK, ADP, AZO, AVY, AXON, BKR, BALL, BAC, BAX, BDX, BRK-B,
BBY, BIIB, BLK, BX, XYZ, BE, BNY, BA, BKNG, BSX, BMY, AVGO, BR, BRO, BF-B, BG,
BXP, CHRW, CDNS, CPT, COF, CAH, CCL, CARR, CVNA, CASY, CAT, CBOE, CBRE, CDW,
COR, CNC, CNP, CF, CRL, SCHW, CHTR, LNG, CVX, CMG, CB, CHD, CIEN, CI, CINF,
CTAS, CSCO, C, CFG, CLX, CME, CMS, KO, CTSH, COHR, COIN, CL, CMCSA, FIX, COP,
ED, STZ, CEG, COO, CPRT, GLW, CPAY, CSGP, COST, CRH, CRWD, CCI, CSX, CMI, CVS,
DHR, DRI, DDOG, DVA, DECK, DE, DELL, DAL, DVN, DXCM, FANG, DLR, DG, DLTR, D,
DPZ, DASH, DOV, DOW, DHI, DTE, DUK, DD, ETN, EBAY, ECHO, ECL, EIX, EW, ELV,
EME, EMR, ETR, EOG, EQT, EFX, EQIX, ERIE, ESS, EL, EG, EVRG, P, ES, EXC, EXE,
EXPE, EXPD, EXR, XOM, FFIV, FDS, FICO, FAST, FRT, FDX, FDXF, FERG, FIS, FITB,
FSLR, FE, FISV, FLEX, F, FTNT, FTV, FOXA, FOX, BEN, FCX, GRMN, IT, GE, GEHC,
GEV, GEN, GNRC, GD, GIS, GM, GPC, GILD, GPN, GL, GDDY, GS, HAL, HIG, HAS, HCA,
DOC, HSIC, HSY, HPE, HLT, HD, HONA, HON, HRL, HST, HWM, HPQ, HUBB, HUM, HBAN,
HII, IBM, IEX, IDXX, ITW, ILMN, INCY, IR, PODD, INTC, IBKR, ICE, IFF, IP, INTU,
ISRG, IVZ, INVH, IQV, IRM, JBHT, JBL, JKHY, J, JNJ, JCI, JPM, KDP, KEY, KEYS,
KMB, KIM, KMI, KKR, KLAC, KHC, KR, LHX, LH, LRCX, LVS, LDOS, LEN, LII, LLY,
LIN, LYV, LMT, L, LOW, LULU, LITE, LYB, MTB, MPC, MAR, MRSH, MLM, MRVL, MAS,
MA, MKC, MCD, MCK, MDT, MRK, META, MET, MTD, MGM, MCHP, MU, MSFT, MAA, MRNA,
MDLZ, MPWR, MNST, MCO, MS, MSI, MSCI, NDAQ, NTAP, NFLX, NEM, NWSA, NWS, NEE,
NKE, NI, NDSN, NSC, NTRS, NOC, NCLH, NRG, NUE, NVDA, NVR, NXPI, ORLY, OXY,
OKTA, ODFL, OMC, ON, OKE, ORCL, OTIS, PCAR, PKG, PLTR, PANW, PH, PAYX, PYPL,
PNR, PEP, PFE, PCG, PM, PSX, PNW, PNC, PPG, PPL, PFG, PG, PGR, PLD, PRU, PTC,
PEG, PSA, PHM, Q, QCOM, PWR, DGX, RL, RJF, RDDT, O, REG, REGN, RF, RSG, RMD,
RVTY, HOOD, RKT, ROK, ROIV, ROL, ROP, ROST, RCL, RTX, SPGI, CRM, SNDK, SBAC,
SLB, STX, SRE, NOW, SN, SHW, SPG, SKYD, SWKS, SJM, SW, SNA, SOLV, SO, LUV, SWK,
SBUX, STT, STLD, STE, SYK, SMCI, SYF, SNPS, SYY, TMUS, TROW, TTWO, TPR, TRGP,
TGT, TEL, TDY, TER, TSLA, TXN, TPL, TXT, TMO, TJX, TKO, TSCO, TT, TDG, TRV,
TRMB, TFC, TWLO, TYL, TSN, USB, UBER, UDR, ULTA, UNP, UAL, UPS, URI, UNH, UHS,
VLO, VEEV, VTR, VLTO, VRSN, VRSK, VZ, VRTX, VRT, VTRS, VICI, V, VST, VMRK, VMC,
VYLR, WRB, GWW, WAB, WMT, DIS, WM, WAT, WEC, WFC, WELL, WST, WDC, WY, WSM, WMB,
WTW, WDAY, WYNN, XEL, XYL, YUM, ZBRA, ZBH, ZTS, AES, ARE, KVUE, MOS, QQQ, SPY,
TECH, ^VIX
```

---

## 6. What was not downloaded (limits and blocks)

- **Quotes / NBBO** (`Polygon /v3/quotes`): not on this key's plan. Probe
  `gap_inputs_probe.py` (log `logs/gap_inputs_probe.log`) returned HTTP 404
  "Unknown API Key" when a URL-shaped key was tried and the key is not
  entitled to quotes; `data/nbbo/` is empty. Mean spread is therefore still
  a proxy (owner decision 5). This also blocks the T1 cost test.
- **Data before 2025-03-03**: the plan serves 5-minute bars back to 2025-03-03
  only; `gap_inputs_probe.py` run 12 got HTTP 403 for 2024-06-03 and
  2024-12-16. That is why second-era Block B starts 2025-03-03.
- **Daily history before 2024-11-04**: Yahoo `range=2y` gave ~2 years back
  from 2026-11-02; a longer daily history needs a paid feed (owner decision 7).
- **Pre-market volume from Yahoo**: 0.0 on every pre/post bar; this is why
  `premarket_volume.py` pulls the Polygon 5-minute extended-hours bars.
- **Symbols with no bars in a window**: the no-bar lists in §2 and §3 name
  every one per pull (new listings, name changes, tickers absent from the
  vendor data; e.g. KVUE has no RTH bars in the forward window, P and Q none
  in both second-era blocks). BNY in the second-era blocks is pulled as BK
  (alias above).
- **Nov 2026 top-ups**: the sessions 11-11..11-24 were fetched into scratch
  directories and merged; the scratch dirs `data/pm_new*` stay on disk.

---

## 7. Size on disk (2026-12-29)

| Directory | Files | Size |
|---|---|---|
| `data/cache/` | 1012 | 101.8 MB |
| `data/cache_ext/` | 1009 | 347.9 MB |
| `data/cache_ext_adj/` | 1009 | 349.2 MB |
| `data/cache_oos/` | 1003 | 170.9 MB |
| `data/cache_oos_adj/` | 1003 | 173.6 MB |
| `data/cache_era2/` (a, b) | 1997 | 458.0 MB |
| `data/cache_era2_adj/` (a, b) | 1997 | 472.2 MB |
| `data/cache_fwd/` | 1008 | 71.0 MB |
| `data/pm_5m/` | 504 | 522.0 MB |
| `data/pm_hist/` | 504 | 105.0 MB |
| `data/pm_oos/5m/` | 498 | 250.8 MB |
| `data/pm_era2/` (a, b raw) | 985 | 734.1 MB |
| `data/pm_fwd/5m/` | 507 | 78.2 MB |
| `data/pm_1m/` | 193 | 136.4 MB |
| `data/pm_5m_vol/` | 193 | 48.8 MB |
| `data/pm_volume/` | 51 | 45.5 MB |
| `data/pm_new*` (4 scratch pulls) | 4024 | 44.5 MB |
| `data/backups/` | 240 | 149.4 MB |
| whole `data/` | - | 4271.3 MB |

---

## 8. Repeat commands

```bash
export POLYGON_API_KEY=...            # bare key; also accepts MASSIVE_API_KEY

# A. Yahoo first cache (data/cache)
python3 build_cache.py

# B. Polygon 5m RTH + pre-market, then book cache
python3 pm_history.py                 # full universe, 190-day window
python3 nov_pull.py --status          # coverage without fetching
python3 fade_book_ext.py --build      # data/cache_ext from pm_5m + cache daily

# D. First era (data/pm_oos, data/cache_oos)
python3 fade_oos_pull.py --status
python3 fade_oos_pull.py              # full era pull (~100-200 min at 5/min; default action is fetch)
python3 fade_oos_pull.py --build
python3 fade_oos_pull.py --run
python3 fade_oos_pull.py --guard

# E. Second era blocks (data/pm_era2/{a,b}, data/cache_era2/{a,b})
python3 era2_pull.py --block a --fetch --limit 3   # smoke test
python3 era2_pull.py --block a --fetch             # fetch the block
python3 era2_pull.py --block a --shape             # pull-shape report
python3 era2_pull.py --block a --build
python3 era2_pull.py --block a --run
python3 era2_pull.py --block b --fetch             # same for block B

# F. Forward refresh (fetch + cache + book + followups + progress + 11 checks)
setsid nohup python3 -u refresh_forward.py --end 2026-12-29 \
  > logs/refresh_forward_20261229.log 2>&1 < /dev/null &
# or only the fetch:
python3 forward_pull.py --fetch --start 2026-11-25 --end 2026-12-29 --rpm 5

# G. 1-minute cache (data/pm_1m)
python3 fade_1min_study.py --fetch
python3 fade_1m_refresh.py

# H. Entry VWAP cache (data/pm_5m_vol)
python3 fade_vwap_volume.py

# I. Pre-market volume (data/pm_volume)
python3 premarket_volume.py
```

Notes:

- At the free plan's 5 requests/minute a full S&P universe pull of one block
  takes 1.5-2.5 hours. Run long pulls in the background with a log file.
- Every pull is resumable: a symbol file whose `from`/`to` covers the
  requested window is skipped.
- A window wider than the current one means the end date moves (forward) or
  the file is re-pulled (because the fetch writes one file per symbol for the
  requested window only).
- `refresh_forward.py` checks the key shape before any request; it never
  prints the key. A missing key stops the fetch with exit 3.

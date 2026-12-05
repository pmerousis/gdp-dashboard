# Large one-day declines: what the paper says, and what this desk can test

**Date:** 2026-12-05
**Status:** pre-registered event study, run once and reported as-is. New file
`decline_book.py`; no scanner, settler, study, `STRATEGY.md` or `REVISION.md` line
was edited, and no threshold was re-cut after the run.

Paper: Fehle & Zdorovtsov, "Large Price Declines, News, Liquidity, and Trading
Strategies: An Intraday Analysis" (working paper, University of South Carolina).

---

## 1. What it shows

Every CRSP stock whose daily close-to-close loss exceeds 10% and whose price is
above $5, in 2000–2001: 33,284 event-firms, 4,715 tickers, 630 SIC codes, 492
trading days. The trade is **buy at the average ask of the event day's last 15
minutes and sell at the bid at 09:35 next morning** — so the return measure is
already net of the quoted spread: `(bid − avg ask) / avg ask`.

**The headline is a loss.** Table 2, unconditional: **−1.50%** per trade,
t = −12.94, 25,358 firm-days. By relative-loss threshold it stays negative
everywhere: −1.35% at ≥15%, −1.05% at ≥20%, −0.76% at ≥25%, −0.77% at ≥30%,
−0.60% at ≥35%. The short-term reversal does not pay the spread.

The edge is cross-sectional, and its signs are the paper's:

| variable | coefficient (Table 4) | reading |
|---|---|---|
| `Spread` | −0.0729*** | wider spread, smaller return — mechanical |
| `RelLoss` | +0.0316*** (0.012–0.019 with controls) | bigger loss vs the index, bigger reversal |
| `LogVol` | +0.0051*** | more event-day volume, bigger reversal |
| `LogCap` | +0.0012*** | larger firm, bigger reversal (**puzzling**, kept) |
| `News` | −0.0018* to −0.0031*** | a news release shrinks the reversal |
| `N_News` | weak, negative | more releases, smaller reversal |

Only **24%** of its events have any release at all (0.95 releases on average when
they do), even though the average loss is 14%, and 61% of the firms had listed
options. The authors are explicit that this low incidence weakens inferring
information characteristics from price changes.

Its refined cell (Table 5): top-quartile volume **and** capitalization, with
|relative loss| ≥ 30%, earns **+1.10%** overnight (1.73% at ≥35%); ≥30%/35% alone
0.96%/1.73%. $10,000 compounded over the sample becomes $2.38; the bootstrap mean
is 61.13% a year with 5.3% of outcomes negative (min −47.70%, max +586.36%). The
median spread for that strategy is 0.56%, and their cost caveat is that they charge
no commissions or market impact.

---

## 2. What this desk can and cannot test

Daily bars only, so the design is a labelled proxy:

| element | paper | here |
|---|---|---|
| event | close-to-close ≤ −10%, price > $5 | the same filters, stated |
| entry | average ask, last 15 minutes | the event-day close |
| exit | bid at 09:35 | the next session's **open** (five minutes earlier) |
| return | net of the quoted spread | gross price move, net of 18 bps |
| benchmark | CRSP value-weighted index | SPY's same-day close-to-close return |
| universe | all CRSP, 2000–2001 | 506 cached symbols, 2024–2026, today's S&P 500 list |
| news | 11 electronic sources | **not available — untested, not proxied** |
| capitalization | CRSP market cap | **not available — dollar volume is not cap** |

Two consequences that are not fixable by code. The universe is today's list, so
survivorship flatters long results; and every cell here is **in-sample**, on one
market cycle, with no forward record. The paper's news cross-section is its most
interesting result and the one thing this disk cannot touch: no proxy is
substituted, so a no-news reversal is neither confirmed nor denied here.

Thresholds were written down before the run and are not re-cut afterwards. The
promotion gate is the repo's own, fixed before this rerun: **CI lower bound > 0 and
PF ≥ 1.1**.

| test | cell | prediction before the run |
|---|---|---|
| D1 | all events, mean net overnight | ≤ 0 — the paper's own loss should replicate |
| D2 | top vs bottom quartile, \|relative loss\| | positive, the paper's γ₂ > 0 |
| D3 | top vs bottom quartile, dollar volume | positive, the paper's γ₃ > 0 |
| D4 | refined cell: top volume and \|rel loss\| ≥ 30% | the paper's 1.10% cell |
| D5 | our fade after a ≤ −10% session | day leg ~0 or negative if the paper's reversal is the whole bounce |

---

## 3. What came back

**808 events on 270 event days, 278 symbols**, mean raw loss −14.36%, mean
|relative loss| 12.98%. Costs are the repo's 18 bps stress round trip; intervals
resample event days (4,000 draws, seed 20261205).

| cell | n | days | net @ 18 bps | 95% CI | med | win | PF |
|---|---|---|---|---|---|---|---|
| D1 all events | 808 | 270 | **+0.39%** | [−1.12, +2.06] | −0.11% | 47.6% | 1.31 |
| D2 bottom quartile \|rel loss\| | 202 | 33 | +0.19% | [−2.98, +5.83] | −1.34% | 37.6% | 1.08 |
| D2 top quartile \|rel loss\| | 202 | 137 | +0.26% | [−0.32, +0.92] | −0.18% | 46.0% | 1.32 |
| D3 bottom quartile volume | 202 | 104 | −0.86% | [−2.11, +0.76] | −0.87% | 34.2% | 0.48 |
| D3 top quartile volume | 202 | 111 | **+1.85%** | **[+0.33, +3.42]** | +0.63% | 62.9% | 3.41 |
| D4 refined cell | 4 | 4 | +6.84% | [−1.94, +17.81] | +2.92% | 50.0% | 8.05 |
| D5 our fade, post-decline | 19 | 5 | +0.38% | [−1.18, +2.54] | −0.72% | 47.4% | 1.25 |
| D5 the rest of the book | 325 | 114 | +0.23% | [−0.28, +0.70] | +0.34% | 52.3% | 1.18 |

Differences, resampling event days from the union of both arms:

| difference | n | net | 95% CI |
|---|---|---|---|
| D2 top − bottom \|relative loss\| | 404 | +0.07 pp | [−5.36, +3.01] |
| D3 top − bottom volume | 404 | **+2.72 pp** | **[+0.83, +4.25]** |
| D5 post-decline − rest | 344 | +0.15 pp | [−1.55, +3.33] |

**D1 fails the gate** (CI −1.12%, PF 1.31): the paper's unconditional loss does
not replicate on our large caps — the trade is +0.39% net (+0.57% gross) and its
interval spans zero. Neither a loss nor an edge. The likely reason, and it is my
inference, not their result: their sample averages a $24 price and includes the
small, illiquid names whose quoted spread eats the bounce; ours is 278 large caps
in two years.

**D2 does not replicate** (+0.07 pp): the relative-loss slope, the paper's own
first-order prediction, is flat here with a very wide interval.

**D3 does replicate** (+2.72 pp, [+0.83, +4.25]), and its top quartile (+1.85%,
[+0.33, +3.42], PF 3.41 across 111 event days) is the only paper-implied cell on
this page whose interval is entirely above zero. The illiquid quartile loses
(−0.86%), as the paper's liquidity story predicts.

**D4 is not a cell**: four events on four days. **D5 is not a result**: 19 trades on
5 sessions, all crash days. The composed round trip on those 19 (the paper's
overnight long plus our day leg) shows +15.16% gross / +14.80% net, which is a
selection artifact — the fade only trades names that gapped ≥3%, and on those the
overnight bounce is enormous (median gap +11.08% after a median −12.88% prior
session). It is not the paper's unconditional event and must never be quoted as one.

---

## 4. What it changes for this book

**Its exit is our entry — but it is not our trade.** The paper sells at 09:35 and
our fade sells at 09:35; both supply the bounce into the open. The paper buys every
large loser and holds it overnight; our fade sells only a ≥3% gap, only after the
gap has formed, and holds to the close. So the two books touch on **19 of our 344
trades**, and on those our day leg is +0.38% net — statistically the same as the
rest of the book (+0.23%, difference +0.15 pp [−1.55, +3.33]). Our book neither
feeds on the paper's reversal nor pays for it.

Three things it does change:

1. **"Big decliners bounce" is now a measured null on our own universe**, not an
   assumption imported from a paper: +0.39% net, interval across zero, PF 1.31.
   If anyone proposes a pre-close entry, this is the number that answers it.
2. **The one part that does show up is the volume split**, and it says the bounce
   is biggest in the most *liquid* names — the same names our fade shorts at 09:35,
   where our book still earned. So the paper's edge and our edge are not the same
   trade, and there is no reason to stop fading them.
3. **The paper's caveat is a warning to us, not a result for us.** It measures
   reversals net of the quoted spread with no commission or impact; our 18 bps is a
   stress case, and our book still only has 114 sessions. The paper needed 492
   event days to say something it could defend, and even then it does not claim the
   unconditional trade is profitable.

**Adopt nothing.** No close entry, no |relative loss| filter (it failed), no
volume filter (it would re-cut the pre-registered fade), and no "no-news" rule
(untestable here). The fade's rules stay as pre-registered; this paper is read as
evidence about a *different* leg of the same intraday structure.

---

## 5. What we cannot take

- **The news cross-section.** Its clearest behavioural result, and the one thing
  this desk has no data for. Not proxied.
- **Capitalization.** Dollar volume is not market cap; the paper's positive size
  coefficient is left untested rather than renamed.
- **The quotes.** Their return is measured on TAQ bids and asks; ours is a daily
  open and close. The 18 bps charge is not the same object, and neither is
  measured impact.
- **The compounded headline.** 54.29% a year and $2.38 on $10,000 are a 2000–2001
  artifact with a 5.3% chance of a negative year; nothing here reproduces that on
  270 event days over two years.

---

## 6. Sources and reproduction

| claim | source |
|---|---|
| event density, 33,284/31,076, 24% news, 61% options | `decline_book.py`, Table 1 of the paper |
| −1.50% unconditional, −1.35…−0.60% by threshold | Table 2 of the paper |
| γ₂, γ₃, news, cap, spread signs | Table 4 of the paper |
| +1.10% / +1.73% refined cell, 0.56% median spread | Table 5 and §III of the paper |
| every number in §3 | `data/decline_book.txt`, `data/decline_book_events.csv` |

`decline_book.py` reads only `data/cache_ext/1d_*.json` and
`data/fade_book_ext.csv`; it writes `data/decline_book.txt`,
`data/decline_book_events.csv` and `logs/decline_book.log`. Runtime ~3 s. The bar
under `paper_panel.py` re-reads the text file only.

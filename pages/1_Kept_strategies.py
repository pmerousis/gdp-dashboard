"""The kept-strategy panel, as a page of the research dashboard.

What survived `docs/REVISION.md` §1 — the fade direction and 09:35 entry, the ≥6% region,
the close exit, the stop as tail insurance, the measured-cost correction and the audit
chain — priced three ways: gross, at the 2.86 bps measured floor, and at the 18 bps
stress case.

Every panel number comes from `data/kept_panel.json`, which `kept_panel.py` writes from the two
trade books (`data/fade_book_ext.csv`, `data/fade_book_oos.csv`); if one of those is wrong, the
fix belongs in `kept_panel.py`, not in this page. The forward log is the exception: T4's count
and rolling profit factor are read live from `data/fade_forward.csv` through the same
`fade_common` helper the test calls, so the page cannot show a figure the test would not print.

Run: streamlit run streamlit_app.py   (then pick "Kept strategies" in the sidebar)
"""

import json
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).parent.parent
# `streamlit run streamlit_app.py` already puts the root on sys.path; this keeps the page
# importable when it is executed on its own, e.g. a headless AppTest.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import fade_common as fc  # noqa: E402  (needs ROOT on sys.path first)

PANEL = ROOT / "data" / "kept_panel.json"
FORWARD = ROOT / "data" / "fade_forward.csv"

GROUP_ORDER = [
    "book_full",
    "book_region",
    "book_below",
    "era_full",
    "era_region",
    "pooled",
    "pooled_region",
]


@st.cache_data
def load_panel(path: Path) -> dict:
    return json.loads(path.read_text())


@st.cache_data
def load_forward(path: Path) -> dict | None:
    """The forward log: trades, sessions, and T4's rolling profit-factor kill switch.

    The window is the pre-registered one, 20 trades in log order, from
    `fade_common.rolling_profit_factor` — the single definition T4's kill switch
    uses, so this page and `revision_tests.py` cannot drift apart.
    """
    if not path.exists():
        return None
    df = pd.read_csv(path)
    pf_roll = fc.rolling_profit_factor(df["pnl"])
    pf_min = float(pf_roll.min()) if len(pf_roll) else None
    return {
        "trades": int(len(df)),
        "sessions": int(df["session"].nunique()),
        "pf_min": pf_min,
        "kill": pf_min is not None and pf_min < fc.PF_KILL_SWITCH,
    }


def ci(lo: float, hi: float) -> str:
    return f"[{lo:+.3f}, {hi:+.3f}]"


st.set_page_config(page_title="Kept strategies — results", page_icon="📉", layout="wide")

st.title("Kept strategies — results panel")
st.caption(
    "`docs/REVISION.md` §1 keeps the fade direction and 09:35 entry, the ≥6% region, the "
    "close exit, the stop as tail insurance only, the measured-cost correction and the "
    "audit chain. This page prices that kept set on the two books that exist. "
    "Per trade on $10,000 notional."
)

if not PANEL.exists():
    st.error(f"missing {PANEL.relative_to(ROOT)} — run `python3 kept_panel.py` first")
    st.stop()

payload = load_panel(PANEL)
groups = payload["groups"]

floor = payload["cost_floor_bps"]
stress = payload["cost_stress_bps"]
region_pct = payload["region_pct"]
first = groups["pooled"]["first"]
last = groups["pooled"]["last"]

st.caption(
    f"Source: `{payload['generated_by']}` — book {groups['book_full']['trades']:,} trades / "
    f"{groups['book_full']['sessions']} sessions ({groups['book_full']['first']} .. "
    f"{groups['book_full']['last']}), era {groups['era_full']['trades']} trades / "
    f"{groups['era_full']['sessions']} sessions ({groups['era_full']['first']} .. "
    f"{groups['era_full']['last']}). Floor cost {floor} bps round trip, stress cost "
    f"{stress:.0f} bps, region cut ≥{region_pct:.0f}%, interval seed {payload['seed']}."
)

# ---------------------------------------------------------------- headline numbers

book, region, below = groups["book_full"], groups["book_region"], groups["book_below"]
era, era_region = groups["era_full"], groups["era_region"]
pooled, pooled_region = groups["pooled"], groups["pooled_region"]

k1, k2, k3, k4 = st.columns(4)
k1.metric(
    "Full book, at the floor",
    f"{book['net_floor_pct']:+.3f}%",
    help=f"{book['trades']} trades / {book['sessions']} sessions. "
    f"95% CI {ci(book['ci_lo_pct'], book['ci_hi_pct'])}. "
    f"{book['net_stress_pct']:+.3f}% at {stress:.0f} bps.",
)
k2.metric(
    f"Book ≥{region_pct:.0f}%, at the floor",
    f"{region['net_floor_pct']:+.3f}%",
    help=f"{region['trades']} trades / {region['sessions']} sessions. "
    f"95% CI {ci(region['ci_lo_pct'], region['ci_hi_pct'])}. "
    f"Break-even round trip {region['breakeven_bps']:.1f} bps.",
)
k3.metric(
    "Era (out of sample), at the floor",
    f"{era['net_floor_pct']:+.3f}%",
    help=f"{era['trades']} trades / {era['sessions']} sessions, "
    f"{era['first']} .. {era['last']}. 95% CI {ci(era['ci_lo_pct'], era['ci_hi_pct'])}.",
)
k4.metric(
    f"Pooled ≥{region_pct:.0f}%, at the floor",
    f"{pooled_region['net_floor_pct']:+.3f}%",
    help=f"{pooled_region['trades']} trades / {pooled_region['sessions']} sessions. "
    f"95% CI {ci(pooled_region['ci_lo_pct'], pooled_region['ci_hi_pct'])}.",
)

st.caption(
    "The floor is a lower bound, not a measured spread: no quotes entitlement, so T1 is "
    "DEAD. Every interval above is therefore the optimistic end of the cost bracket."
)

# ------------------------------------------------------------------------ the table


def group_row(key: str) -> dict:
    g = groups[key]
    return {
        "group": g["label"],
        "trades": g["trades"],
        "sessions": g["sessions"],
        "gross %": g["gross_pct"],
        "net @ floor %": g["net_floor_pct"],
        "95% CI": ci(g["ci_lo_pct"], g["ci_hi_pct"]),
        f"net @ {stress:.0f} bps %": g["net_stress_pct"],
        f"95% CI @ {stress:.0f} bps": ci(g["stress_lo_pct"], g["stress_hi_pct"]),
        "win rate": g["win_rate"],
        "PF": g["profit_factor"],
        "BE bps": g["breakeven_bps"],
        "top-10 share": g["top10_share"],
    }


st.subheader("Every group kept in the panel")
st.caption(
    "Gross mean, mean net of the 2.86 bps floor, mean net of the 18 bps stress case, "
    "session-clustered 95% intervals, and the share of gross P&L the ten best trades carry. "
    "Break-even is the round-trip cost in bps at which the group's mean goes to zero."
)

table = pd.DataFrame([group_row(k) for k in GROUP_ORDER])
st.dataframe(
    table,
    hide_index=True,
    width="stretch",
    column_config={
        "group": st.column_config.TextColumn("group"),
        "gross %": st.column_config.NumberColumn("gross %", format="%+.3f"),
        "net @ floor %": st.column_config.NumberColumn("net @ floor %", format="%+.3f"),
        f"net @ {stress:.0f} bps %": st.column_config.NumberColumn(
            f"net @ {stress:.0f} bps %", format="%+.3f"
        ),
        "win rate": st.column_config.NumberColumn("win rate", format="percent"),
        "top-10 share": st.column_config.NumberColumn("top-10 share", format="percent"),
    },
)

# ------------------------------------------------------------------------- by gap band

band_names = [b["label"] for b in payload["bands_book"]]
bcols = {b["label"]: b for b in payload["bands_book"]}
ecols = {b["label"]: b for b in payload["bands_era"]}

st.subheader("By gap band — book versus era")
band_frame = pd.DataFrame(
    [
        {
            "band": name,
            "book trades": bcols[name]["trades"],
            "book net %": bcols[name]["net_floor_pct"],
            "book 95% CI": ci(bcols[name]["ci_lo_pct"], bcols[name]["ci_hi_pct"]),
            "era trades": ecols[name]["trades"] if name in ecols else 0,
            "era net %": ecols[name]["net_floor_pct"] if name in ecols else None,
            "era 95% CI": (
                ci(ecols[name]["ci_lo_pct"], ecols[name]["ci_hi_pct"]) if name in ecols else "—"
            ),
        }
        for name in band_names
    ]
)

chart_data = pd.DataFrame(
    {
        "book": [bcols[n]["net_floor_pct"] for n in band_names],
        "era": [ecols[n]["net_floor_pct"] if n in ecols else None for n in band_names],
    },
    index=band_names,
)
st.bar_chart(chart_data, height=300, y_label="net % at the floor")

st.dataframe(
    band_frame,
    hide_index=True,
    width="stretch",
    column_config={
        "book net %": st.column_config.NumberColumn("book net %", format="%+.3f"),
        "era net %": st.column_config.NumberColumn("era net %", format="%+.3f"),
    },
)
st.caption(
    "Band edges are the pre-registered ladder; the region is ≥6%, and no cut tighter than "
    "6% is claimed as a point. Empty era cells mean the era book has no trade in that band."
)

# ---------------------------------------------------------------------- month by month

st.subheader("Month by month, at the floor")
monthly = pd.DataFrame(payload["monthly"])
monthly_chart = monthly.pivot(index="month", columns="book", values="net_floor_pct").sort_index()
st.bar_chart(monthly_chart, height=300, y_label="net % at the floor")

monthly_table = monthly.assign(
    usd_floor=monthly["usd_floor"].map(lambda v: f"${v:+,.0f}")
).rename(
    columns={
        "month": "month",
        "book": "book",
        "trades": "trades",
        "gross_pct": "gross %",
        "net_floor_pct": "net @ floor %",
        "usd_floor": "P&L $ at floor",
    }
)
st.dataframe(
    monthly_table[["month", "book", "trades", "gross %", "net @ floor %", "P&L $ at floor"]],
    hide_index=True,
    width="stretch",
    column_config={
        "gross %": st.column_config.NumberColumn("gross %", format="%+.3f"),
        "net @ floor %": st.column_config.NumberColumn("net @ floor %", format="%+.3f"),
    },
)

# ---------------------------------------------------------------------- honest review

era_months = [m for m in payload["monthly"] if m["book"] == "era"]
era_negative = [m for m in era_months if m["net_floor_pct"] < 0]
band_6_10 = bcols.get("6–10%")
forward = load_forward(FORWARD)
if forward is None:
    fwd_sentence = "collecting; the forward log is empty"
elif forward["kill"]:
    fwd_sentence = (
        f"collecting: {forward['trades']} trades / {forward['sessions']} sessions logged, "
        f"reassessment at 40 trades / 20 sessions — and the rolling 20-trade profit factor "
        f"has fallen to {forward['pf_min']:.2f}, so the pre-registered kill switch is "
        f"**TRIGGERED** and the fade is stopped as logged"
    )
elif forward["pf_min"] is None:
    fwd_sentence = (
        f"collecting: {forward['trades']} trades / {forward['sessions']} sessions logged, "
        f"reassessment at 40 trades / 20 sessions; the 20-trade kill-switch window is "
        f"not yet computable"
    )
else:
    fwd_sentence = (
        f"collecting: {forward['trades']} trades / {forward['sessions']} sessions logged, "
        f"reassessment at 40 trades / 20 sessions; the rolling 20-trade profit factor "
        f"has held at or above {forward['pf_min']:.2f}, so the kill switch has not fired"
    )

st.subheader("Honest review")
st.markdown(
    f"""
1. **The cost test never ran, so every number here is optimistic.** T1 is DEAD: Polygon
   quotes are not entitled on this key, so {floor} bps is an exact lower bound and
   {stress:.0f} bps is the stress case — neither is a measured spread. The sign of the
   truth is set by a spread we cannot see, and the paper premise's 56 bps median spread
   sits above the book's break-even of {book['breakeven_bps']:.1f} bps.

2. **The ≥{region_pct:.0f}% region is the only group whose floor-cost interval clears zero,
   and it is also the group chosen after looking at the ladder.** Book ≥{region_pct:.0f}%
   is {region['net_floor_pct']:+.3f}% {ci(region['ci_lo_pct'], region['ci_hi_pct'])} on
   {region['trades']} trades; pooled ≥{region_pct:.0f}% is
   {pooled_region['net_floor_pct']:+.3f}% {ci(pooled_region['ci_lo_pct'], pooled_region['ci_hi_pct'])}
   on {pooled_region['trades']}. Below the cut the book is
   {below['net_floor_pct']:+.3f}% with a break-even of {below['breakeven_bps']:.1f} bps,
   so the region is carrying the whole result. The multiplicity-adjusted evidence
   (`docs/REVISION.md` §1.3) comes from the same book that suggested the cut.

3. **The era does not replicate.** The out-of-sample book is
   {era['net_floor_pct']:+.3f}% {ci(era['ci_lo_pct'], era['ci_hi_pct'])} overall and
   {era_region['net_floor_pct']:+.3f}% {ci(era_region['ci_lo_pct'], era_region['ci_hi_pct'])}
   in the ≥{region_pct:.0f}% region — {len(era_negative)} of {len(era_months)} era months
   are negative at the floor. The pooled interval is wide enough to contain both stories,
   which is exactly the problem: this is not a confirmed effect, it is an unresolved one.

4. **The tail is the book.** The ten best trades carry
   {book['top10_share']:.1%} of the full book's gross P&L and
   {pooled['top10_share']:.1%} of the pooled book's.
   {"The 6–10% band's top-ten share is " + format(band_6_10['top10_share'], '.1%') + ", above 100%: the ten best trades in that band beat the band's entire net, so the rest of the band loses money." if band_6_10 and band_6_10['top10_share'] and band_6_10['top10_share'] > 1 else ""}
   A result that depends on a handful of names and sessions is a drawdown risk before it
   is an edge.

5. **Execution is the open question, and the studies say the entry is where it leaks.**
   T2 is CONDITIONAL: the measured 09:35 entry drag is +10.65 bps ([−1.82, +23.27]) and the
   09:40 market fill fails as an entry (`docs/REVISION_TESTS.md`). The 1.0×-range stop is
   kept as tail insurance, not as edge — it fires on roughly a quarter of trades for
   about 0.02 pp (`docs/REVISION.md` §1.5).

6. **Of the four registered tests, one is DEAD, one is withdrawn, one is conditional and
   one is still collecting — with its kill switch already triggered.** T3 (the traded
   policy at measured cost) is withdrawn on its own rule, by $11 per session. T4 is
   {fwd_sentence}
   (`data/fade_forward.csv`; the pre-registered stop action, `entry_cost.py` re-run
   unchanged on 2026-11-30, reproduced its stored output byte for byte). Nothing here
   should be read as a live rule until that log reports.
"""
)

st.caption(
    "Regenerate with `python3 kept_panel.py` (writes `data/kept_panel.json`), then reload "
    "this page. Thresholds, verdicts and the cost conventions live in `docs/REVISION.md` and "
    "`docs/REVISION_TESTS.md`; this page only prices them."
)

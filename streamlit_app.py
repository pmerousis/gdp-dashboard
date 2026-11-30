"""The research book, as a dashboard.

Reads `data/daily_panel.csv` — the one file that carries every trade of all four
books on a common schema (session, strategy, symbol, side, entry_px, exit_px,
gross, net, usd, note) — and shows it as headline numbers, an equity curve and a
trade table. `gross` and `net` are percent of notional; `usd` is on the desk's
$10,000 per trade. Nothing here recomputes a result: if a number is wrong, the
fix belongs in the panel builder, not in this page.

Run: streamlit run streamlit_app.py
"""

from pathlib import Path

import pandas as pd
import streamlit as st

PANEL = Path(__file__).parent / "data" / "daily_panel.csv"

BOOK_LABEL = {
    "fade": "fade — gap-opposed 09:35 entry, close exit",
    "orb": "ORB — opening-range breakout record",
    "top20": "top-20 doji",
    "burst": "burst",
}


@st.cache_data
def load_panel(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df["session"] = pd.to_datetime(df["session"]).dt.date
    return df.sort_values(["session", "strategy", "symbol"]).reset_index(drop=True)


st.set_page_config(page_title="Gap-fade research book", page_icon="📉", layout="wide")

st.title("Gap-fade research book")
st.caption(
    "Every book, as built. `gross`/`net` in percent of notional, `usd` on $10,000 per "
    "trade. Net is at the book's own cost basis — 2.86 bps is a floor, 18 bps the stress case."
)
st.page_link(
    "pages/1_Kept_strategies.py",
    label="Kept strategies — the surviving set from REVISION.md §1, priced gross, at the "
    "floor and at the stress cost, with the honest review",
    icon="📉",
)

if not PANEL.exists():
    st.error(f"missing {PANEL.relative_to(Path(__file__).parent)} — run daily_panel.py first")
    st.stop()

panel = load_panel(PANEL)

with st.sidebar:
    st.header("Filter")
    chosen = st.multiselect(
        "Books",
        options=sorted(panel["strategy"].unique()),
        default=sorted(panel["strategy"].unique()),
        format_func=lambda s: BOOK_LABEL.get(s, s),
    )
    lo, hi = panel["session"].min(), panel["session"].max()
    rng = st.slider("Session range", min_value=lo, max_value=hi, value=(lo, hi))

view = panel[panel["strategy"].isin(chosen) & panel["session"].between(rng[0], rng[1])]

if view.empty:
    st.warning("No trades in that selection.")
    st.stop()

c1, c2, c3, c4 = st.columns(4)
c1.metric("Trades", f"{len(view):,}")
c2.metric("Sessions", f"{view['session'].nunique():,}")
c3.metric("Mean net", f"{view['net'].mean():+.3f}%")
c4.metric("Total P&L", f"${view['usd'].sum():+,.0f}")

st.subheader("By book")
by_book = (
    view.groupby("strategy")
    .agg(
        trades=("net", "size"),
        sessions=("session", "nunique"),
        mean_gross_pct=("gross", "mean"),
        mean_net_pct=("net", "mean"),
        win_rate=("usd", lambda s: (s > 0).mean()),
        total_usd=("usd", "sum"),
    )
    .rename(
        columns={
            "mean_gross_pct": "mean gross %",
            "mean_net_pct": "mean net %",
            "win_rate": "win rate",
            "total_usd": "total $",
        }
    )
)
st.dataframe(
    by_book.style.format(
        {"mean gross %": "{:+.3f}", "mean net %": "{:+.3f}", "win rate": "{:.1%}", "total $": "${:+,.0f}"}
    ),
    use_container_width=True,
)

st.subheader("Cumulative P&L")
curve = (
    view.pivot_table(index="session", columns="strategy", values="usd", aggfunc="sum")
    .sort_index()
    .fillna(0.0)
    .cumsum()
)
st.line_chart(curve, height=320)

st.subheader("Sessions")
per_session = (
    view.pivot_table(index="session", columns="strategy", values="usd", aggfunc="sum")
    .fillna(0.0)
    .sort_index(ascending=False)
)
per_session["total"] = per_session.sum(axis=1)
st.dataframe(per_session.style.format("${:+,.0f}"), use_container_width=True, height=260)

st.subheader("Trades")
st.dataframe(
    view[
        ["session", "strategy", "symbol", "side", "entry_px", "exit_px", "gross", "net", "usd", "note"]
    ],
    use_container_width=True,
    hide_index=True,
    column_config={
        "gross": st.column_config.NumberColumn("gross %", format="%+.3f"),
        "net": st.column_config.NumberColumn("net %", format="%+.3f"),
        "usd": st.column_config.NumberColumn("P&L $", format="$%+.0f"),
        "entry_px": st.column_config.NumberColumn("entry", format="%.2f"),
        "exit_px": st.column_config.NumberColumn("exit", format="%.2f"),
    },
)

st.caption(
    "2.86 bps is a measured floor, not a spread — real NBBO spreads are not measurable here, "
    "so T1 is not runnable. See docs/PAPERS.md."
)

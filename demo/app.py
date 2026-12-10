"""Public demo. Replay a bundled fixture without contacting brokerage services."""
from decimal import Decimal
from pathlib import Path
import sys

import altair as alt
import pandas as pd
import streamlit as st

DEMO = Path(__file__).resolve().parent
sys.path.insert(0, str(DEMO.parent))
from paper_trading import read_quotes, simulate

st.set_page_config(page_title="AAPL Paper Trading Lab", page_icon="📈", layout="wide")
st.caption("PROJECT DEMO / TRADING SYSTEMS")
st.title("AAPL Paper Trading Lab")
st.markdown(
    "Replay a sentiment strategy from **signal to fill**. Change the execution cost "
    "and see how it affects equity on the same synthetic AAPL quotes."
)
st.caption("Synthetic market data · Simulated fills · Read-only")

quotes = read_quotes(DEMO / "sample_quotes.csv")
initial_cash = Decimal(1000)


@st.cache_data
def replay(cost):
    return simulate(quotes, initial_cash, Decimal(1), Decimal(cost), replay=True, max_shares=1)


def curve_for(report, name):
    return pd.DataFrame(report["equity_curve"]).assign(
        Time=lambda frame: pd.to_datetime(frame["time"], utc=True),
        Equity=lambda frame: pd.to_numeric(frame["equity"]),
        Scenario=name,
    )[["Time", "Equity", "Scenario"]]


def equity_chart(report, baseline, fills):
    curve = curve_for(report, "Selected cost")
    curves = pd.concat([curve, curve_for(baseline, "Zero cost")], ignore_index=True)
    curves["UTC label"] = curves["Time"].dt.strftime("%b %d %H:%M UTC")
    x = alt.X("Time:T", title="Quote time (UTC)", scale=alt.Scale(type="utc"))
    y = alt.Y("Equity:Q", title="Account equity (USD)", scale=alt.Scale(zero=False))
    colors = alt.Scale(domain=["Selected cost", "Zero cost"], range=["#5EEAD4", "#93A7C1"])
    line = alt.Chart(curves).mark_line(point=True, strokeWidth=2.5).encode(
        x=x, y=y, color=alt.Color("Scenario:N", scale=colors, title=None),
        strokeDash=alt.StrokeDash("Scenario:N", legend=None, scale=alt.Scale(
            domain=["Selected cost", "Zero cost"], range=[[1, 0], [5, 4]])),
        tooltip=[alt.Tooltip("UTC label:N", title="Quote time"),
                 "Scenario:N", alt.Tooltip("Equity:Q", format="$.2f")],
    )
    points = fills.merge(curve, on="Time")
    points["UTC label"] = points["Time"].dt.strftime("%b %d %H:%M UTC")
    markers = alt.Chart(points).mark_point(filled=True, size=170, opacity=1).encode(
        x=x, y=y,
        shape=alt.Shape("side:N", title="Fill", scale=alt.Scale(
            domain=["BUY", "SELL"], range=["triangle-up", "triangle-down"])),
        color=alt.Color("side:N", title="Fill", scale=alt.Scale(
            domain=["BUY", "SELL"], range=["#60A5FA", "#FB923C"])),
        tooltip=["side:N", alt.Tooltip("UTC label:N", title="Fill time"),
                 alt.Tooltip("fill_price:Q", title="Fill price", format="$.2f")],
    )
    return (line + markers).resolve_scale(color="independent").properties(height=350)


replay_tab, engine_tab = st.tabs(["Interactive replay", "Behind the bot"])
with replay_tab:
    with st.container(border=True):
        cost = st.slider("Execution cost per fill", 0, 50, 10, format="%d bps",
                         help="10 bps = 0.10%. A buy costs more and a sell receives less by this rate, before cent rounding.")
    report, baseline = replay(cost), replay(0)
    cost_drag = Decimal(baseline["equity"]) - Decimal(report["equity"])
    a, b, c, d = st.columns(4)
    a.metric("Ending equity", f"${Decimal(report['equity']):,.2f}",
             delta=f"-${cost_drag:,.2f} vs. zero cost" if cost_drag else None)
    b.metric("Simulated return", f"{report['return_pct']:+.2f}%")
    c.metric("Maximum drawdown", f"{report['max_drawdown_pct']:.2f}%")
    d.metric("Simulated fills", len(report["trades"]))

    fills = pd.DataFrame(report["trades"])
    fills["Time"] = pd.to_datetime(fills["fill_time"], utc=True)
    fills["fill_price"] = pd.to_numeric(fills["fill_price"])
    fills["cash"] = pd.to_numeric(fills["cash"])
    st.subheader("Equity and trade execution")
    st.altair_chart(equity_chart(report, baseline, fills), use_container_width=True)
    st.caption("Hover over a marker to see the fill. The dashed line replays the same signals with zero execution cost.")

    st.subheader("Replay details")
    fills_tab, signals_tab, data_tab = st.tabs(["Fill ledger", "Signal log", "Sample quotes"])
    with fills_tab:
        st.dataframe(
            fills[["side", "quantity", "signal_time", "fill_time", "fill_price", "cash"]]
            .rename(columns={"side": "Side", "quantity": "Shares", "signal_time": "Signal (UTC)",
                             "fill_time": "Fill (UTC)", "fill_price": "Fill price", "cash": "Cash after fill"}),
            hide_index=True,
            column_config={"Fill price": st.column_config.NumberColumn(format="dollar"),
                           "Cash after fill": st.column_config.NumberColumn(format="dollar")},
        )
    with signals_tab:
        decisions = pd.DataFrame(report["decisions"])
        st.dataframe(decisions[["time", "signal"]].rename(columns={"time": "Quote (UTC)", "signal": "Signal"}),
                     hide_index=True)
    with data_tab:
        st.dataframe(pd.read_csv(DEMO / "sample_quotes.csv"), hide_index=True)

with engine_tab:
    st.subheader("From input to order")
    st.markdown(
        "The public replay starts with **$1,000** and holds at most **one share**. "
        "Sentiment scores of 1.5 or higher signal BUY, 0.5 or lower signal SELL, "
        "and the rest signal HOLD. Orders can fill at the next sample quote."
    )
    st.markdown(
        "The scheduled paper bot uses Alpaca market data, a trained XGBoost model, and "
        "a SQLite ledger to reconcile paper orders. This demo uses fixed rules and bundled data."
    )
    st.subheader("How the AAPL models compared")
    st.caption("Separate project backtest · 62 held-out hourly observations · 10 bps per fill")
    st.table(pd.DataFrame({
        "Metric": ["Signal accuracy", "Macro F1", "Simulated return", "Maximum drawdown"],
        "Previous model": ["30.6%", "0.288", "−0.311%", "0.971%"],
        "Challenger": ["41.9%", "0.347", "+0.407%", "0.639%"],
    }).set_index("Metric"))
    st.caption("This short hourly backtest does not establish performance at the five-minute paper trading cadence.")

st.divider()
st.markdown("[GitHub source and methodology](https://github.com/LegendaryAkshat/Agentic-AI-Trading-Bot#readme)")

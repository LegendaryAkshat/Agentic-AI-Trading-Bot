"""Public demo. Replay a bundled fixture without contacting brokerage services."""
from decimal import Decimal
from pathlib import Path
import sys

import pandas as pd
import streamlit as st

DEMO = Path(__file__).resolve().parent
sys.path.insert(0, str(DEMO.parent))
from paper_trading import read_quotes, simulate

st.set_page_config(page_title="AAPL Paper Trading Demo", layout="wide")
st.title("AAPL Paper Trading Demo")
st.caption("Interactive replay · Synthetic quotes and sentiment · Simulated orders")
cost = st.sidebar.slider("Execution cost per fill (bps)", 0, 50, 10)
st.sidebar.markdown(
    "The demo uses fixed sentiment rules. A signal can fill at the next "
    "sample quote, with a maximum position of one share."
)
quotes = read_quotes(DEMO / "sample_quotes.csv")
report = simulate(quotes, Decimal(1000), Decimal(1), Decimal(cost), replay=True, max_shares=1)

equity, cash, returns, fills = st.columns(4)
equity.metric("Ending equity", f"${Decimal(report['equity']):,.2f}")
cash.metric("Cash", f"${Decimal(report['cash']):,.2f}")
returns.metric("Simulated return", f"{report['return_pct']:+.2f}%")
fills.metric("Fills", len(report["trades"]))

curve = pd.DataFrame(report["equity_curve"])
curve["time"] = pd.to_datetime(curve["time"], utc=True)
curve["Equity (USD)"] = pd.to_numeric(curve["equity"])
st.line_chart(curve, x="time", y="Equity (USD)")

fills_tab, signals_tab, data_tab = st.tabs(["Fills", "Signals", "Sample data"])
fills_tab.dataframe(report["trades"], hide_index=True)
signals_tab.dataframe(report["decisions"], hide_index=True)
data_tab.dataframe(pd.read_csv(DEMO / "sample_quotes.csv"), hide_index=True)
st.markdown("[View source on GitHub](https://github.com/LegendaryAkshat/Agentic-AI-Trading-Bot)")

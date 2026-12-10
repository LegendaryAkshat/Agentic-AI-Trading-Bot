"""Read-only dashboard for local and Alpaca paper accounts."""
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pandas as pd
import streamlit as st

st.set_page_config(page_title="Paper trading", layout="wide")
st.title("Paper trading")
default = sys.argv[1] if len(sys.argv) > 1 else "paper-report.json"
path = Path(default)
st.caption(f"Source: {path.name}")
st.button("Refresh")

try:
    if path.suffix == ".sqlite3":
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute("SELECT report FROM account WHERE id=1").fetchone()
        if not row:
            raise ValueError("The account has no saved session")
        report = json.loads(row[0])
    else:
        report = json.loads(path.read_text(encoding="utf-8-sig"))
except (OSError, sqlite3.Error, ValueError) as exc:
    st.error(str(exc))
    st.stop()

if report["mode"] == "alpaca-paper":
    account = report["account"]
    for column, label, field in zip(st.columns(3), ("Equity", "Cash", "Buying power"),
                                    ("equity", "cash", "buying_power")):
        column.metric(label, account[field])
    positions, orders = st.tabs(["Positions", "Recent orders"])
    positions.dataframe(report["positions"], hide_index=True)
    orders.dataframe(report["orders"], hide_index=True)
else:
    columns = st.columns(4)
    columns[0].metric("Equity", report["equity"])
    columns[1].metric("Cash", report["cash"])
    columns[2].metric("Return", f"{report['return_pct']:.2f}%")
    columns[3].metric("Max drawdown", f"{report['max_drawdown_pct']:.2f}%")
    curve = pd.DataFrame(report["equity_curve"])
    curve["equity"] = pd.to_numeric(curve["equity"])
    curve["time"] = pd.to_datetime(curve["time"], utc=True, format="ISO8601")
    st.line_chart(curve, x="time", y="equity")
    positions, trades, decisions = st.tabs(["Positions", "Fills", "Signals"])
    positions.dataframe([{"Ticker": symbol, "Quantity": qty} for symbol, qty in report["positions"].items()],
                        hide_index=True)
    trades.dataframe(report["trades"], hide_index=True)
    decisions.dataframe(report["decisions"], hide_index=True)

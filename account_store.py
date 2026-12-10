"""Persist local paper snapshots and replay the account transactionally."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime
from decimal import Decimal

from paper_trading import Quote, simulate


def update_account(path, quotes, cash, max_position, cost_bps, strategy):
    settings = json.dumps([str(cash), str(max_position), str(cost_bps), strategy])
    with closing(sqlite3.connect(path, isolation_level="IMMEDIATE")) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS account (id INTEGER PRIMARY KEY, settings TEXT, report TEXT)")
        db.execute("""CREATE TABLE IF NOT EXISTS quotes (
            ticker TEXT, time TEXT, price TEXT, sentiment TEXT, signal TEXT,
            PRIMARY KEY (ticker, time))""")
        account = db.execute("SELECT settings FROM account WHERE id=1").fetchone()
        if account and account[0] != settings:
            raise ValueError("Account settings changed. Use the original settings or a new database.")
        last = db.execute("SELECT MAX(time) FROM quotes").fetchone()[0]
        for quote in quotes:
            row = (quote.ticker, quote.time.isoformat(), str(quote.price), str(quote.sentiment), quote.signal)
            stored = db.execute("SELECT price, sentiment, signal FROM quotes WHERE ticker=? AND time=?", row[:2]).fetchone()
            if stored is not None:
                if stored != row[2:]:
                    raise ValueError("Existing quote changed. Account history is immutable.")
                continue
            if last and row[1] <= last:
                raise ValueError("New quotes must be later than the latest saved timestamp")
            db.execute("INSERT INTO quotes VALUES (?, ?, ?, ?, ?)", row)
        history = [
            Quote(ticker, datetime.fromisoformat(time), Decimal(price), Decimal(sentiment), signal)
            for ticker, time, price, sentiment, signal in db.execute(
                "SELECT * FROM quotes ORDER BY time, ticker")
        ]
        report = simulate(history, cash, max_position, cost_bps)
        report["mode"] = "persistent-paper"
        db.execute("INSERT OR REPLACE INTO account VALUES (1, ?, ?)", (settings, json.dumps(report)))
        return report

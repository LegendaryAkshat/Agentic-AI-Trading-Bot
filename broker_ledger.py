"""Durable order intents and reconciled Alpaca fill totals."""
from contextlib import closing
from datetime import datetime, timezone
import json
import sqlite3

TERMINAL = {"filled", "canceled", "expired", "rejected", "replaced"}


class OrderLedger:
    def __init__(self, path, broker, account_id):
        self.path = path
        self.broker = broker
        self.account_id = account_id
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS broker_orders (
                account_id TEXT, client_id TEXT, symbol TEXT, quote_time TEXT,
                status TEXT, intent TEXT, response TEXT, updated TEXT,
                PRIMARY KEY(account_id, client_id))""")

    def reserve(self, row):
        """Commit the intent before sending it, including when the response is lost."""
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = db.execute(
                "SELECT client_id, status FROM broker_orders WHERE account_id=? AND symbol=?",
                (self.account_id, row["symbol"])
            ).fetchall()
            if any(client_id == row["client_order_id"] or status not in TERMINAL
                   for client_id, status in records):
                return False
            db.execute("INSERT INTO broker_orders VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
                self.account_id, row["client_order_id"], row["symbol"], row["timestamp"],
                "submission_unknown", json.dumps(row), None, datetime.now(timezone.utc).isoformat()
            ))
        return True

    def update(self, client_id, response):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""UPDATE broker_orders SET status=?, response=?, updated=?
                          WHERE account_id=? AND client_id=?""",
                       (response["status"], json.dumps(response), datetime.now(timezone.utc).isoformat(),
                        self.account_id, client_id))

    def sync(self):
        orders = read_orders(self.path, self.account_id)
        for order in orders:
            if order["status"] in TERMINAL:
                continue
            client_id = order["client_order_id"]
            response = self.broker.request("GET", "/orders:by_client_order_id", missing_ok=True,
                                           params={"client_order_id": client_id})
            if response is not None:
                self.update(client_id, response)
        return read_orders(self.path, self.account_id)


def read_orders(path, account_id=None):
    from pathlib import Path

    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("""SELECT account_id, status, intent, response, updated FROM broker_orders
                             WHERE (? IS NULL OR account_id=?) ORDER BY quote_time DESC, client_id""",
                          (account_id, account_id)).fetchall()
    orders = []
    for account, status, intent, raw, updated in rows:
        response = json.loads(raw) if raw else {}
        orders.append({
            **json.loads(intent), "account_id": account, "status": status,
            "broker_order_id": response.get("id"), "filled_quantity": response.get("filled_qty", "0"),
            "average_fill_price": response.get("filled_avg_price"), "filled_at": response.get("filled_at"),
            "updated_at": updated,
        })
    return orders

"""Run one XGBoost execution cycle against Alpaca paper trading."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import re


def execute_signals(broker, quotes, signals, allowed, quantity, max_age, *, submit, ledger=None, account=None,
                    buy_block=None):
    """BUY targets a fixed long position; SELL closes up to the configured quantity."""
    if quantity < 1 or max_age < 1 or not allowed:
        raise ValueError("Provide an allowlist, positive quantity and maximum quote age")
    if submit and ledger is None:
        raise ValueError("Submission requires an order ledger")
    if account is None:
        account = broker.request("GET", "/account")
    if account.get("trading_blocked"):
        raise ValueError("Alpaca has blocked trading on this account")
    market_open = broker.request("GET", "/clock")["is_open"]
    positions = {row["symbol"]: Decimal(row["qty"])
                 for row in broker.request("GET", "/positions")}
    now = datetime.now(timezone.utc)
    results = []
    for quote, signal in zip(quotes, signals, strict=True):
        symbol = quote.ticker
        row = {"symbol": symbol, "timestamp": quote.time.isoformat(), "signal": signal}
        results.append(row)
        if symbol not in allowed or not re.fullmatch(r"[A-Z][A-Z0-9.]{0,14}", symbol):
            row["result"] = "outside allowlist"
            continue
        if not timedelta(0) <= now - quote.time <= timedelta(seconds=max_age):
            row["result"] = "stale or future quote"
            continue
        if signal == "HOLD" or not market_open:
            row["result"] = "hold" if signal == "HOLD" else "market closed"
            continue
        if signal == "BUY" and buy_block:
            row["result"] = buy_block
            continue
        asset = broker.request("GET", f"/assets/{symbol}")
        if asset.get("class") != "us_equity" or not asset.get("tradable"):
            row["result"] = "asset unavailable"
            continue
        if broker.request("GET", "/orders", params={"status": "open", "symbols": symbol, "limit": 1}):
            row["result"] = "open order exists"
            continue
        held = positions.get(symbol, Decimal(0))
        side = signal.lower()
        size = int(max(0, quantity - held if side == "buy" else min(quantity, held)))
        if held < 0 or not size:
            row["result"] = "position already at target or unsupported"
            continue
        order_id = "ml-" + sha256(f"{symbol}|{quote.time.isoformat()}".encode()).hexdigest()[:40]
        row.update(side=side, quantity=size, client_order_id=order_id)
        if submit:
            if not ledger.reserve(row):
                row["result"] = "already recorded or awaiting reconciliation"
                continue
            existing = broker.request("GET", "/orders:by_client_order_id", missing_ok=True,
                                      params={"client_order_id": order_id})
            row["order"] = existing if existing is not None else broker.order(symbol, side, size, order_id)
            ledger.update(order_id, row["order"])
            row["result"] = "order recorded"
        else:
            row["result"] = "preview"
    return results

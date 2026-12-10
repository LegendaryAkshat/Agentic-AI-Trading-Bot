"""Offline paper execution and chronological replay."""
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from itertools import groupby
from pathlib import Path

CENT = Decimal("0.01")


@dataclass(frozen=True)
class Quote:
    ticker: str
    time: datetime
    price: Decimal
    sentiment: Decimal
    signal: str | None = None


def read_quotes(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not {"ticker", "timestamp", "price", "avg_sentiment"} <= set(reader.fieldnames or []):
            raise ValueError("Expected ticker, timestamp, price and avg_sentiment columns")
        quotes = []
        seen = set()
        for row in reader:
            ticker = row["ticker"].strip().upper()
            time = datetime.fromisoformat(row["timestamp"])
            time = time.replace(tzinfo=timezone.utc) if time.tzinfo is None else time.astimezone(timezone.utc)
            price = Decimal(row["price"])
            score = Decimal(row["avg_sentiment"])
            if not ticker or not price.is_finite() or price < CENT or not score.is_finite() or not 0 <= score <= 2:
                raise ValueError(f"Invalid quote at CSV line {reader.line_num}")
            key = (ticker, time)
            if key in seen:
                raise ValueError(f"Duplicate quote for {ticker} at {time.isoformat()}")
            seen.add(key)
            quotes.append(Quote(ticker, time, price, score))
    if not quotes:
        raise ValueError("No quotes in input")
    return sorted(quotes, key=lambda quote: (quote.time, quote.ticker))


def simulate(quotes, initial_cash, max_position, cost_bps, *, replay=False, max_shares=None):
    if not all(value.is_finite() for value in (initial_cash, max_position, cost_bps)):
        raise ValueError("Simulation settings must be finite")
    if initial_cash < CENT or initial_cash % CENT or not 0 < max_position <= 1 or not 0 <= cost_bps < 10000:
        raise ValueError("Use positive cash in whole cents, a position fraction in (0, 1], and cost bps in [0, 10000)")
    cash = initial_cash
    positions, marks, pending = {}, {}, {}
    decisions, trades, equity_curve = [], [], []
    peak = cash
    drawdown = Decimal(0)
    cost = cost_bps / 10000

    def equity():
        return cash + sum(marks[ticker] * quantity for ticker, quantity in positions.items())

    for time, batch in groupby(quotes, key=lambda quote: quote.time):
        batch = list(batch)
        marks.update((quote.ticker, quote.price) for quote in batch)
        for quote in batch:
            ticker = quote.ticker
            action = quote.signal or ("BUY" if quote.sentiment >= Decimal("1.5") else "SELL" if quote.sentiment <= Decimal("0.5") else "HOLD")
            decisions.append({"ticker": ticker, "time": time.isoformat(), "signal": action})
            execution, signal_time = pending.get(ticker, ("HOLD", time)) if replay else (action, time)
            pending[ticker] = (action, time)
            if execution == "HOLD":
                continue
            held = positions.get(ticker, 0)
            if execution == "BUY":
                fill = (quote.price * (1 + cost)).quantize(CENT, rounding=ROUND_CEILING)
                room = max(Decimal(0), equity() * max_position - held * quote.price)
                quantity = int(min(cash, room) // fill)
                if max_shares is not None:
                    quantity = min(quantity, max(0, max_shares - held))
                if quantity:
                    positions[ticker] = held + quantity
                    cash -= quantity * fill
            else:
                fill = (quote.price * (1 - cost)).quantize(CENT, rounding=ROUND_FLOOR)
                quantity = held if fill > 0 else 0
                if quantity:
                    del positions[ticker]
                    cash += quantity * fill
            if quantity:
                trades.append({"ticker": ticker, "side": execution, "quantity": quantity,
                               "signal_time": signal_time.isoformat(), "fill_time": time.isoformat(),
                               "fill_price": str(fill), "cash": str(cash)})
        value = equity()
        peak = max(peak, value)
        drawdown = max(drawdown, (peak - value) / peak)
        equity_curve.append({"time": time.isoformat(), "equity": str(value.quantize(CENT))})

    value = equity()
    return {"mode": "replay" if replay else "snapshot", "initial_cash": str(initial_cash),
            "cash": str(cash), "positions": positions, "equity": str(value.quantize(CENT)),
            "return_pct": float((value / initial_cash - 1) * 100),
            "max_drawdown_pct": float(drawdown * 100),
            "decisions": decisions, "trades": trades, "equity_curve": equity_curve}

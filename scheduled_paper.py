"""Refresh inputs, evaluate the model and reconcile one scheduled paper cycle."""
import argparse
from decimal import Decimal, InvalidOperation
from contextlib import closing
import json
import logging
from pathlib import Path
import re
import sqlite3

from dotenv import load_dotenv

from alpaca_paper import AlpacaPaper
from alpaca_strategy import execute_signals
from broker_ledger import OrderLedger
from main import model_signals
from market.alpaca_refresh import refresh_quotes
from sentiment.providers import scorer_for


def risk_state(account, path):
    """Measure account-wide loss and persistent peak drawdown without placing orders."""
    try:
        current = Decimal(str(account["equity"]))
        prior = Decimal(str(account["last_equity"]))
        if not all(v.is_finite() and v > 0 for v in (current, prior)):
            raise ValueError
    except (KeyError, InvalidOperation, ValueError):
        return {"block": "equity unavailable"}
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS peaks (account TEXT PRIMARY KEY, equity TEXT)")
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT equity FROM peaks WHERE account=?", (account["id"],)).fetchone()
        peak = max(current, prior, Decimal(row[0]) if row else prior)
        db.execute("INSERT OR REPLACE INTO peaks VALUES (?,?)", (account["id"], str(peak)))
    loss = (1 - current / prior) * 100
    drawdown = (1 - current / peak) * 100
    block = "daily loss limit" if loss >= 2 else "drawdown limit" if drawdown >= 5 else None
    return {"block": block, "loss_pct": float(loss), "drawdown_pct": float(drawdown)}


def cycle(args, broker, score):
    account = broker.request("GET", "/account")
    if account.get("trading_blocked"):
        raise ValueError("Alpaca has blocked trading on this account")
    ledger = OrderLedger(args.directory / "alpaca-orders.sqlite3", broker, account["id"])
    report = {"mode": "alpaca-strategy", "orders": ledger.sync(), "decisions": []}
    report["risk"] = risk_state(account, args.directory / "risk.sqlite3")
    if not broker.request("GET", "/clock")["is_open"] and not args.check:
        return report
    quotes = refresh_quotes(broker.headers, set(args.symbols), score, feed=args.feed)
    if quotes:
        report["decisions"] = execute_signals(
            broker, quotes, model_signals(quotes, args.model), set(args.symbols),
            args.quantity, 300, submit=args.submit, ledger=ledger, account=account,
            buy_block=report["risk"]["block"]
        )
        report["orders"] = ledger.sync()
    elif args.check:
        # Closed sessions may have no fresh quote. Load the model to verify the artifact.
        from xgboost import XGBClassifier

        model = XGBClassifier(n_jobs=1)
        model.load_model(args.model)
        if not model.get_booster().attr("validation_start"):
            raise ValueError("Model is missing the validation cutoff")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--symbols", required=True, help="Comma-separated US equity symbols")
    parser.add_argument("--quantity", required=True, type=int)
    parser.add_argument("--feed", choices=("iex", "sip"), default="iex")
    parser.add_argument("--sentiment", choices=("openai", "vader"), default="openai")
    parser.add_argument("--directory", type=Path, default=Path("runtime"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Verify account and data access without placing orders")
    mode.add_argument("--submit", action="store_true")
    args = parser.parse_args()
    args.symbols = [value.strip().upper() for value in args.symbols.split(",")]
    if args.quantity < 1 or not all(re.fullmatch(r"[A-Z][A-Z0-9.]{0,14}", s) for s in args.symbols):
        parser.error("Provide a positive quantity and valid US equity symbols")
    load_dotenv(Path(__file__).resolve().with_name(".env"))
    try:
        broker = AlpacaPaper()
        score = scorer_for(args.sentiment)
        if not args.model.is_file():
            raise ValueError(f"Trained model file not found: {args.model}")
        from xgboost import XGBClassifier

        model = XGBClassifier(n_jobs=1)
        model.load_model(args.model)
        provider = model.get_booster().attr("sentiment_provider")
        if provider and provider != args.sentiment:
            raise ValueError(f"Model expects the {provider} sentiment provider")
        args.directory.mkdir(parents=True, exist_ok=True)
        logging.basicConfig(filename=args.directory / "scheduler.log", level=logging.INFO,
                            format="%(asctime)s %(levelname)s %(message)s")
        # Serialize scheduled and manually launched cycles sharing this directory.
        with closing(sqlite3.connect(args.directory / "cycle-lock.sqlite3", timeout=0)) as lock:
            lock.execute("BEGIN EXCLUSIVE")
            report = cycle(args, broker, score)
            target = args.directory / "broker-report.json"
            staged = target.with_suffix(".tmp")
            staged.write_text(json.dumps(report, indent=2), encoding="utf-8")
            staged.replace(target)
        logging.info("Cycle complete: %d decisions, %d tracked orders",
                     len(report["decisions"]), len(report["orders"]))
        print(f"Cycle complete: {len(report['decisions'])} decisions, {len(report['orders'])} tracked orders")
    except Exception as exc:
        if logging.getLogger().handlers:
            logging.error("Cycle failed (%s)", type(exc).__name__)
        parser.exit(1, f"Cycle failed: {exc}\n")


if __name__ == "__main__":
    main()

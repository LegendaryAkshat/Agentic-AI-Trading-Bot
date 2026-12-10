"""Run the paper bot or refresh saved sentiment with the OpenAI API."""
import argparse
from dataclasses import replace
from hashlib import sha256
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path

from paper_trading import read_quotes, simulate


def refresh_sentiment():
    from sentiment.llm_analyzer import analyze_dataset

    for name, fields in (("reddit_posts", ("title", "body")), ("news", ("title", "description"))):
        posts = json.loads(Path(f"data/raw/{name}.json").read_text(encoding="utf-8"))
        result = analyze_dataset(posts, text_fields=fields)
        target = "reddit" if name == "reddit_posts" else name
        directory = Path("data/processed")
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{target}_with_sentiment.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8"
        )


def publish_report(report, output):
    payload = json.dumps(report, indent=2) + "\n"
    if output:
        output.write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")


def model_signals(quotes, model):
    import pandas as pd
    from models.xgboost_model import predict

    frame = pd.DataFrame({
        "timestamp": [q.time.isoformat() for q in quotes],
        "price": [float(q.price) for q in quotes],
        "avg_sentiment": [float(q.sentiment) for q in quotes],
    })
    return predict(frame, model)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", nargs="?", default="paper", choices=("paper", "backtest", "sentiment", "broker-status", "broker-order", "broker-run", "broker-sync"))
    parser.add_argument("--input", type=Path, help="Feature CSV. Paper mode builds from saved inputs by default.")
    parser.add_argument("--output", type=Path, help="Write JSON report to this file instead of stdout")
    parser.add_argument("--cash", type=Decimal, default=Decimal("10000"))
    parser.add_argument("--max-position", type=Decimal, default=Decimal("0.10"))
    parser.add_argument("--cost-bps", type=Decimal, default=Decimal("10"))
    parser.add_argument("--account-db", type=Path, help="Persist a local paper account in SQLite")
    parser.add_argument("--model", type=Path, help="Use a trained XGBoost model for signals")
    parser.add_argument("--symbol")
    parser.add_argument("--side", choices=("buy", "sell"))
    parser.add_argument("--quantity", type=int)
    parser.add_argument("--order-id")
    parser.add_argument("--allow-symbol", action="append", default=[])
    parser.add_argument("--max-age-seconds", type=int, default=300)
    parser.add_argument("--broker-db", type=Path, default=Path("alpaca-orders.sqlite3"))
    parser.add_argument("--submit", action="store_true", help="Submit strategy orders to Alpaca paper")
    args = parser.parse_args()
    if args.mode.startswith("broker-"):
        from dotenv import load_dotenv
        from requests import RequestException
        from alpaca_paper import AlpacaPaper

        if args.mode == "broker-order" and not all((args.symbol, args.side, args.quantity, args.order_id)):
            parser.error("broker-order requires --symbol, --side, --quantity and --order-id")
        if args.mode == "broker-run" and not all((args.input, args.model, args.quantity, args.allow_symbol)):
            parser.error("broker-run requires --input, --model, --quantity and --allow-symbol")
        try:
            load_dotenv()
            broker = AlpacaPaper()
            if args.mode in ("broker-run", "broker-sync") and args.output and any(
                args.output.resolve() == path.resolve()
                for path in (args.broker_db, args.input, args.model) if path
            ):
                raise ValueError("--output must differ from the ledger, input and model paths")
            if args.mode == "broker-run":
                from alpaca_strategy import execute_signals

                quotes = read_quotes(args.input)
                if len({q.ticker for q in quotes}) != len(quotes):
                    raise ValueError("broker-run requires a single current quote per ticker")
                account = broker.request("GET", "/account")
                ledger = None
                if args.submit:
                    from broker_ledger import OrderLedger

                    ledger = OrderLedger(args.broker_db, broker, account["id"])
                    ledger.sync()
                result = {"mode": "alpaca-strategy", "decisions": execute_signals(
                    broker, quotes, model_signals(quotes, args.model),
                    {symbol.upper() for symbol in args.allow_symbol}, args.quantity,
                    args.max_age_seconds, submit=args.submit, ledger=ledger, account=account
                )}
                if ledger is not None:
                    result["orders"] = ledger.sync()
            elif args.mode == "broker-sync":
                from broker_ledger import OrderLedger

                account = broker.request("GET", "/account")
                result = {"mode": "alpaca-strategy",
                          "orders": OrderLedger(args.broker_db, broker, account["id"]).sync()}
            elif args.mode == "broker-status":
                result = broker.status()
            else:
                result = broker.order(args.symbol.upper(), args.side, args.quantity, args.order_id)
            publish_report(result, args.output)
        except (OSError, ValueError, RequestException) as exc:
            parser.error(str(exc))
        return
    if args.account_db and args.mode != "paper":
        parser.error("--account-db is only supported in paper mode")
    if args.output and any(args.output.resolve() == p.resolve() for p in
                           (args.account_db, args.input, args.model) if p):
        parser.error("--output must differ from the database, input and model paths")
    if args.mode == "sentiment":
        refresh_sentiment()
        return
    if args.mode == "backtest" and not args.input:
        parser.error("backtest requires --input with multiple observations per ticker")
    try:
        if args.input:
            quotes = read_quotes(args.input)
        else:
            from models.feature_engineering import build_feature_dataset
            import tempfile

            with tempfile.TemporaryDirectory() as directory:
                features = Path(directory) / "features.csv"
                build_feature_dataset().to_csv(features, index=False)
                quotes = read_quotes(features)
        if args.mode == "backtest" and len({q.ticker for q in quotes}) == len(quotes):
            raise ValueError("Backtest requires repeated observations for at least one ticker")
        if args.mode == "paper" and len({q.ticker for q in quotes}) != len(quotes):
            raise ValueError("Paper mode expects a single snapshot per ticker. Use backtest for history.")
        strategy = "sentiment-v1"
        if args.model:
            signals = model_signals(quotes, args.model)
            quotes = [replace(q, signal=signal) for q, signal in zip(quotes, signals, strict=True)]
            strategy = sha256(args.model.read_bytes()).hexdigest()
        settings = (args.cash, args.max_position, args.cost_bps)
        if args.account_db:
            from account_store import update_account

            report = update_account(args.account_db, quotes, *settings, strategy)
        else:
            report = simulate(quotes, *settings, replay=args.mode == "backtest")
        publish_report(report, args.output)
    except (OSError, ValueError, InvalidOperation) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

from alpaca_strategy import execute_signals
from broker_ledger import OrderLedger
from paper_trading import Quote


class BrokerTrackingTests(unittest.TestCase):
    def test_account_loss_and_persistent_drawdown(self):
        from scheduled_paper import risk_state
        with TemporaryDirectory() as directory:
            path = Path(directory) / "risk.sqlite3"
            account = {"id": "a", "last_equity": "100", "equity": "98"}
            self.assertEqual(risk_state(account, path)["block"], "daily loss limit")
            account.update(last_equity="95", equity="95")
            self.assertEqual(risk_state(account, path)["block"], "drawdown limit")
            account.update(id="b")
            self.assertIsNone(risk_state(account, path)["block"])
            account.update(equity="NaN")
            self.assertEqual(risk_state(account, path)["block"], "equity unavailable")

    def test_lost_submission_response_is_reconciled_without_resubmission(self):
        broker = Mock()
        responses = {
            "/clock": {"is_open": True}, "/positions": [],
            "/assets/ABC": {"class": "us_equity", "tradable": True},
            "/orders": [], "/orders:by_client_order_id": None,
        }
        broker.request.side_effect = lambda method, path, **kwargs: responses[path]
        broker.order.side_effect = TimeoutError("response lost")
        quote = Quote("ABC", datetime.now(timezone.utc), Decimal(10), Decimal(2))
        with TemporaryDirectory() as directory:
            path = Path(directory) / "orders.sqlite3"
            ledger = OrderLedger(path, broker, "account-a")

            def execute(ledger):
                return execute_signals(broker, [quote], ["BUY"], {"ABC"}, 2, 300,
                                       submit=True, ledger=ledger, account={"id": "account-a"})

            with self.assertRaises(TimeoutError):
                execute(ledger)
            ledger = OrderLedger(path, broker, "account-a")
            self.assertEqual(ledger.sync()[0]["status"], "submission_unknown")
            responses["/orders:by_client_order_id"] = {"status": "partially_filled", "filled_qty": "1"}
            self.assertEqual(ledger.sync()[0]["filled_quantity"], "1")
            responses["/orders:by_client_order_id"] = {
                "status": "filled", "filled_qty": "2", "filled_avg_price": "10.20"
            }
            self.assertEqual(ledger.sync()[0]["average_fill_price"], "10.20")
            self.assertEqual(execute(ledger)[0]["result"], "already recorded or awaiting reconciliation")
            broker.order.assert_called_once()

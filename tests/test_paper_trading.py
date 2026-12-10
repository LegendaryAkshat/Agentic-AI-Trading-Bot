import unittest
from datetime import datetime, timezone
from decimal import Decimal

from paper_trading import Quote, simulate


class PaperTradingTests(unittest.TestCase):
    def test_replay_fills_only_on_next_quote_for_same_ticker(self):
        quotes = [
            Quote("ABC", datetime(2025, 1, 1, tzinfo=timezone.utc), Decimal("5"), Decimal(2)),
            Quote("OTHER", datetime(2025, 1, 2, tzinfo=timezone.utc), Decimal("1"), Decimal(1)),
            Quote("ABC", datetime(2025, 1, 3, tzinfo=timezone.utc), Decimal("10"), Decimal(0)),
            Quote("ABC", datetime(2025, 1, 4, tzinfo=timezone.utc), Decimal("20"), Decimal(2)),
        ]
        report = simulate(quotes, Decimal(100), Decimal(".25"), Decimal(0), replay=True)
        self.assertEqual(
            [(t["side"], t["quantity"], t["fill_price"]) for t in report["trades"]],
            [("BUY", 2, "10.00"), ("SELL", 2, "20.00")],
        )
        self.assertEqual(report["positions"], {})
        self.assertEqual(report["cash"], "120.00")

    def test_buy_respects_available_cash_after_costs(self):
        time = datetime(2025, 1, 1, tzinfo=timezone.utc)
        quotes = [Quote(t, time, Decimal("10"), Decimal(2)) for t in ("ABC", "DEF")]
        report = simulate(quotes, Decimal(100), Decimal(1), Decimal(100))
        self.assertEqual(report["positions"], {"ABC": 9})
        self.assertEqual(report["cash"], "9.10")


if __name__ == "__main__":
    unittest.main()

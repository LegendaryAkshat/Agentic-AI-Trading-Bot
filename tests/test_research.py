import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from xgboost import XGBClassifier

from research import decisions, paper_orders, replay
from train_alpaca import build_rows


class ResearchTests(unittest.TestCase):
    def test_last_bar_is_never_used_as_a_training_label(self):
        bars = [{"t": f"2026-01-02T{h}:00:00Z", "c": h} for h in (14, 15, 17)]
        self.assertEqual(len(list(build_rows(bars, [], None, .002))), 1)
        rows = list(build_rows(bars, [], None, .002, include_unlabeled=True))
        self.assertEqual([r["label"] for r in rows], ["BUY", None, None])

    def test_cutoff_probabilities_and_contributions(self):
        times = pd.date_range("2025-01-01", periods=30, freq="h", tz="UTC")
        frame = pd.DataFrame(dict(timestamp=times, price=range(10, 40), avg_sentiment=1., label=None))
        model = XGBClassifier(n_estimators=3, n_jobs=1)
        model.fit(frame[["price", "avg_sentiment"]].iloc[:21], [0, 1, 2] * 7)
        model.get_booster().set_attr(validation_start=times[21].isoformat())
        signals, ranges = decisions(model, frame)
        self.assertEqual(len(signals), 9)
        self.assertAlmostEqual(sum(signals[-1]["probabilities"]), 1, places=5)
        self.assertEqual(len(signals[-1]["shap"]), 2)
        self.assertNotIn("price", signals[-1])
        self.assertEqual(ranges[0]["scored"], 0)

    def test_next_bar_fill_with_costs(self):
        frame = pd.DataFrame(dict(timestamp=pd.date_range("2025-01-01", periods=3),
                                  price=[20, 100, 110], signal=["BUY", "SELL", "HOLD"], label=None))
        report = replay(frame)
        self.assertEqual(report["fills"], 2)
        self.assertEqual(report["realized"], 9.79)

    @patch("research.read_orders")
    def test_order_projection(self, read):
        read.return_value = [dict(symbol="AAPL", signal="BUY", quantity=1, timestamp="2025-01-01T10:00Z",
                                  filled_quantity="0", status="new", filled_at=None, account_id="secret")]
        self.assertNotIn("secret", str(paper_orders(Path(__file__), "secret")))

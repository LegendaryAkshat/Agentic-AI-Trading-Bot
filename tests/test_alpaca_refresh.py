from datetime import datetime, timezone
from decimal import Decimal
import unittest
from unittest.mock import Mock, patch

from market.alpaca_refresh import refresh_quotes


class RefreshTests(unittest.TestCase):
    def test_uses_quote_time_midpoint_and_recent_sentiment(self):
        time = datetime.now(timezone.utc)
        news = Mock(status_code=200)
        news.json.return_value = {"news": [{"headline": "Example", "summary": ""}]}
        quotes = Mock(status_code=200)
        quotes.json.return_value = {"quotes": {"ABC": {"bp": 10, "ap": 12, "t": time.isoformat()}}}
        with patch("market.alpaca_refresh.requests.get", side_effect=[news, quotes]) as request:
            result = refresh_quotes({}, {"ABC"}, lambda _: {"sentiment": "Positive"})
        self.assertEqual((result[0].price, result[0].time, result[0].sentiment),
                         (Decimal(11), time, Decimal(2)))
        self.assertTrue(all(not call.kwargs["allow_redirects"] for call in request.call_args_list))

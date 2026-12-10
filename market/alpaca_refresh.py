"""Build point-in-time model inputs from Alpaca quotes and recent news."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache

import requests

from paper_trading import Quote

DATA_URL = "https://data.alpaca.markets"


def refresh_quotes(headers, symbols, score_article, *, feed="iex", max_age=300):
    def fetch(path, params):
        response = requests.get(DATA_URL + path, headers=headers, params=params,
                                timeout=15, allow_redirects=False)
        if response.status_code != 200:
            raise ValueError(f"Alpaca data {path} returned HTTP {response.status_code}")
        return response.json()

    @lru_cache(maxsize=128)
    def score(headline, summary):
        return {"Negative": 0, "Neutral": 1, "Positive": 2}[score_article(
            f"{headline}\n{summary}"
        )["sentiment"]]

    scores = {}
    for symbol in sorted(symbols):
        news = fetch("/v1beta1/news", {
            "symbols": symbol, "limit": 5, "sort": "desc",
            "start": (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(),
        })["news"]
        values = [score(article["headline"], article.get("summary") or "") for article in news]
        scores[symbol] = Decimal(sum(values)) / len(values) if values else Decimal(1)

    quotes = fetch("/v2/stocks/quotes/latest", {
        "symbols": ",".join(sorted(symbols)), "feed": feed,
    })["quotes"]
    now = datetime.now(timezone.utc)
    result = []
    for symbol in sorted(symbols):
        if symbol not in quotes:
            continue
        raw = quotes[symbol]
        bid, ask = Decimal(str(raw["bp"])), Decimal(str(raw["ap"]))
        time = datetime.fromisoformat(raw["t"]).astimezone(timezone.utc)
        if (bid.is_finite() and ask.is_finite() and Decimal("0.01") <= bid <= ask
                and timedelta(0) <= now - time <= timedelta(seconds=max_age)):
            result.append(Quote(symbol, time, (bid + ask) / 2, scores[symbol]))
    return result

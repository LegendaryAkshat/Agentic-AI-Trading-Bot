"""Build and train a single-symbol model from Alpaca historical bars and news."""
import argparse
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import json
from pathlib import Path
import re

from dotenv import load_dotenv
import pandas as pd
import requests

from alpaca_paper import AlpacaPaper
from market.alpaca_refresh import DATA_URL
from models.xgboost_model import train
from sentiment.providers import scorer_for


def pages(headers, path, params):
    while True:
        response = requests.get(DATA_URL + path, headers=headers, params=params,
                                timeout=30, allow_redirects=False)
        if response.status_code != 200:
            raise ValueError(f"Alpaca data {path} returned HTTP {response.status_code}")
        data = response.json()
        yield data
        token = data.get("next_page_token")
        if not token:
            return
        params = {**params, "page_token": token}


def build_rows(bars, news, score_article, threshold, *, include_unlabeled=False):
    @lru_cache(maxsize=None)
    def score(headline, summary):
        label = score_article(f"{headline}\n{summary}")["sentiment"]
        return {"Negative": 0, "Neutral": 1, "Positive": 2}[label]

    hour = timedelta(hours=1)
    prices = sorted((datetime.fromisoformat(bar["t"]) + hour, float(bar["c"])) for bar in bars)
    articles = sorted(
        ((datetime.fromisoformat(article["updated_at"]), article) for article in news),
        key=lambda pair: pair[0], reverse=True
    )
    for i, (time, price) in enumerate(prices):
        end, future = prices[i + 1] if i + 1 < len(prices) else (None, None)
        known = end == time + hour
        if not known and not include_unlabeled:
            continue
        recent = [(article["headline"], article.get("summary") or "") for updated, article in articles
                  if time - timedelta(hours=24) <= updated <= time][:5]
        values = [score(*article) for article in recent]
        change = future / price - 1 if known else 0
        label = "BUY" if change > threshold else "SELL" if change < -threshold else "HOLD"
        yield {"timestamp": time.isoformat(), "price": price,
               "avg_sentiment": sum(values) / len(values) if values else 1,
               "label": label if known else None, "label_end": end.isoformat() if known else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbol", default="AAPL")
    parser.add_argument("--days", type=int, default=60)
    parser.add_argument("--feed", choices=("iex", "sip"), default="iex")
    parser.add_argument("--sentiment", choices=("openai", "vader"), default="openai")
    parser.add_argument("--output-dir", type=Path, default=Path("runtime"))
    args = parser.parse_args()
    symbol = args.symbol.upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9.]{0,14}", symbol) or not 7 <= args.days <= 365:
        parser.error("Provide a US equity symbol and 7–365 days")
    load_dotenv(Path(__file__).resolve().with_name(".env"))
    try:
        broker = AlpacaPaper()
        score = scorer_for(args.sentiment)
        end = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) - timedelta(hours=1)
        start = end - timedelta(days=args.days)
        interval = {"symbols": symbol, "start": start.isoformat(), "end": end.isoformat()}
        bars = [bar for page in pages(broker.headers, "/v2/stocks/bars", {
            **interval, "timeframe": "1Hour", "feed": args.feed, "adjustment": "split", "limit": 10000,
        }) for bar in page["bars"].get(symbol, [])]
        news = {article["id"]: article for page in pages(broker.headers, "/v1beta1/news", {
            **interval, "start": (start - timedelta(days=1)).isoformat(), "limit": 50,
        }) for article in page["news"]}
        # Some providers return intervals by start time, so explicitly exclude unfinished bars.
        bars = [bar for bar in bars if datetime.fromisoformat(bar["t"]) + timedelta(hours=1) <= end]
        frame = pd.DataFrame(build_rows(bars, news.values(), score, .002))
        if frame.empty:
            raise ValueError("Alpaca returned no consecutive hourly bars")
        args.output_dir.mkdir(parents=True, exist_ok=True)
        stem = args.output_dir / f"{symbol.lower()}-xgb"
        frame.assign(ticker=symbol).to_csv(stem.with_suffix(".csv"), index=False)
        staged = stem.with_suffix(".tmp.json")
        metrics = train(frame, staged, sentiment_provider=args.sentiment)
        staged.replace(stem.with_suffix(".json"))
        print(json.dumps(metrics, indent=2))
    except (OSError, ValueError, KeyError, requests.RequestException) as exc:
        parser.exit(1, f"Training failed: {exc}\n")


if __name__ == "__main__":
    main()

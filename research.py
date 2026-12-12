"""Read-only AAPL research export. Only derived model outputs leave this host."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path

import pandas as pd
from sklearn.model_selection import TimeSeriesSplit
from sklearn.metrics import f1_score
from xgboost import DMatrix, XGBClassifier

from alpaca_paper import AlpacaPaper
from broker_ledger import read_orders
from models.xgboost_model import CLASSES, feature_matrix
from sentiment.providers import scorer_for
from train_alpaca import build_rows, pages

ROOT = Path(__file__).resolve().parent / "runtime"


def history(broker, now):
    start = now - timedelta(days=40)
    params = dict(symbols="AAPL", start=start.isoformat(), end=now.isoformat())
    bars = [b for page in pages(broker.headers, "/v2/stocks/bars", {
        **params, "timeframe": "1Hour", "feed": "iex", "adjustment": "split", "limit": 10000,
    }) for b in page["bars"].get("AAPL", [])
            if datetime.fromisoformat(b["t"]) + timedelta(hours=1) <= now]
    news = {a["id"]: a for page in pages(broker.headers, "/v1beta1/news", {
        **params, "start": (start - timedelta(days=1)).isoformat(), "limit": 50,
    }) for a in page["news"]}
    frame = pd.DataFrame(build_rows(bars, news.values(), scorer_for("vader"), .002,
                                    include_unlabeled=True))
    for key in ("timestamp", "label_end"):
        frame[key] = pd.to_datetime(frame[key], utc=True, format="ISO8601")
    if frame.timestamp.duplicated().any() or now - frame.timestamp.max() > timedelta(days=4):
        raise ValueError("Duplicate or stale hourly observations")
    feature_matrix(frame)
    return frame


def folds(frame):
    results = []
    labeled = frame.dropna(subset=["label_end"])
    for left, right in TimeSeriesSplit(n_splits=4).split(labeled):
        test = labeled.iloc[right]
        train = labeled.iloc[left]
        train = train[train.label_end < test.timestamp.iloc[0]]
        if set(train.label) != set(CLASSES):
            raise ValueError("Insufficient class coverage")
        model = XGBClassifier(n_estimators=100, max_depth=3, random_state=42, n_jobs=1)
        model.fit(feature_matrix(train), train.label.map(CLASSES.index))
        pred = model.predict(feature_matrix(test))
        results.append(dict(start=test.timestamp.iloc[0].date().isoformat(), n=len(test),
                            f1=round(float(f1_score(test.label.map(CLASSES.index), pred,
                                                    labels=[0, 1, 2], average="macro", zero_division=0)), 4)))
    return results


def replay(frame):
    # Match entry timing, share cap and costs for both portfolios.
    cash = benchmark = peak = 1000.
    entry = realized = worst = 0.
    fills = 0
    curve = []
    previous = None
    for row in frame.itertuples():
        if previous == "BUY" and not entry and cash >= row.price * 1.001:
            entry = row.price * 1.001
            cash -= entry
            fills += 1
        elif previous == "SELL" and entry:
            proceeds = row.price * .999
            cash += proceeds
            realized += proceeds - entry
            entry = 0.
            fills += 1
        if len(curve) == 1:
            benchmark -= row.price * 1.001
        equity = cash + (row.price if entry else 0)
        peak = max(peak, equity)
        worst = max(worst, 100 * (1 - equity / peak))
        hold = benchmark + (row.price if curve else 0)
        curve.append([round((equity - 1000) / 10, 2), round((hold - 1000) / 10, 2)])
        previous = row.signal
    scored = frame.dropna(subset=["label"])
    return dict(start=frame.timestamp.iloc[0].date().isoformat(), n=len(frame),
                accuracy=round(float((scored.label == scored.signal).mean()), 4) if len(scored) else None,
                scored=len(scored), fills=fills, realized=round(realized, 2), drawdown=round(worst, 3),
                curve=curve[:-1:max(1, len(curve) // 16)] + [curve[-1]])


def decisions(model, frame):
    cutoff = pd.Timestamp(model.get_booster().attr("validation_start"))
    data = frame[frame.timestamp >= cutoff].tail(240).copy()
    if len(data) < 2:
        raise ValueError("Missing holdout")
    features = feature_matrix(data)
    probs = model.predict_proba(features)
    contrib = model.get_booster().predict(DMatrix(features), pred_contribs=True)
    rows = []
    for time, sentiment, p, values in zip(data.timestamp, data.avg_sentiment, probs, contrib, strict=True):
        winner = int(p.argmax())
        rows.append(dict(time=time.isoformat(), signal=CLASSES[winner],
                         probabilities=[round(float(v), 6) for v in p],
                         sentiment=round(sentiment, 3),
                         shap=[round(float(v), 5) for v in values[winner, :2]]))
    data["signal"] = [r["signal"] for r in rows]
    ranges = [replay(data[data.timestamp >= day]) for day in data.timestamp.dt.floor("D").unique()
              if (data.timestamp >= day).sum() >= 2]
    return rows, ranges


def paper_orders(path, account):
    output = []
    for r in read_orders(path, account) if path.exists() else []:
        if r["symbol"] != "AAPL":
            continue
        output.append(dict(time=pd.Timestamp(r["timestamp"]).isoformat(), signal=r["signal"],
                           status=r["status"], quantity=int(r["quantity"]), filled=float(r["filled_quantity"]),
                           fillTime=pd.Timestamp(r["filled_at"]).isoformat() if r["filled_at"] else None))
    return output[:100]


def snapshot(model_path):
    now = datetime.now(timezone.utc)
    model = XGBClassifier(n_jobs=1)
    model.load_model(model_path)
    if model.get_booster().attr("sentiment_provider") != "vader":
        raise ValueError("Expected the scheduled VADER model")
    broker = AlpacaPaper()
    frame = history(broker, now)
    rows, ranges = decisions(model, frame)
    calendar = broker.request("GET", "/calendar", params={
        "start": (now - timedelta(days=1)).date().isoformat(),
        "end": (now + timedelta(days=8)).date().isoformat()})
    sessions = [[pd.Timestamp(c["date"] + " " + c[k], tz="America/New_York").isoformat()
                 for k in ("open", "close")] for c in calendar]
    orders = paper_orders(ROOT / "alpaca-orders.sqlite3", broker.request("GET", "/account")["id"])
    return dict(symbol="AAPL", model=sha256(model_path.read_bytes()).hexdigest()[:12],
                signals=rows, ranges=ranges, folds=folds(frame), orders=orders, sessions=sessions,
                last_run_utc=datetime.now(timezone.utc).isoformat())


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(ROOT.parent / ".env")
    result = snapshot(ROOT / "aapl-candidate.json")
    target = ROOT / "research.json"
    target.write_text(json.dumps(result, allow_nan=False, separators=(",", ":")), encoding="utf8")
    print(result["model"], len(result["signals"]), result["signals"][-1], len(result["orders"]))

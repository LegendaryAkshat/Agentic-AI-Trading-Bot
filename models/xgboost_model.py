"""Train and apply a supervised BUY/SELL/HOLD classifier."""
import argparse
import json

import numpy as np
import pandas as pd
from xgboost import XGBClassifier

FEATURES = ["price", "avg_sentiment"]
CLASSES = ("SELL", "HOLD", "BUY")


def feature_matrix(frame):
    features = frame[FEATURES].apply(pd.to_numeric, errors="raise")
    if features.empty or not np.isfinite(features.to_numpy()).all():
        raise ValueError("Features must contain finite prices and sentiment scores")
    if (features.price < 0.01).any() or not features.avg_sentiment.between(0, 2).all():
        raise ValueError("Prices must be at least 0.01 and scores between 0 and 2")
    return features


def train(frame, path, *, sentiment_provider=None):
    frame = frame.copy()
    frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True, format="ISO8601")
    frame["label_end"] = pd.to_datetime(frame["label_end"], utc=True, format="ISO8601")
    if frame[["timestamp", "label_end"]].isna().any().any() or (frame.label_end <= frame.timestamp).any():
        raise ValueError("Every label_end must follow its feature timestamp")
    times = sorted(frame.timestamp.unique())
    if len(times) < 3:
        raise ValueError("Training needs at least three distinct timestamps")
    cutoff = times[int(len(times) * .8)]
    training = frame[frame.label_end < cutoff]
    validation = frame[frame.timestamp >= cutoff]
    labels = {label: index for index, label in enumerate(CLASSES)}
    if set(training.label) != set(CLASSES) or not validation.label.isin(CLASSES).all():
        raise ValueError("Training needs all three classes before the validation cutoff")
    model = XGBClassifier(n_estimators=100, max_depth=3, random_state=42, n_jobs=1)
    model.fit(feature_matrix(training), training.label.map(labels))
    accuracy = model.score(feature_matrix(validation), validation.label.map(labels))
    model.get_booster().set_attr(validation_start=cutoff.isoformat(), sentiment_provider=sentiment_provider)
    model.save_model(path)
    return {"train_rows": len(training), "validation_rows": len(validation), "accuracy": float(accuracy),
            "validation_start": cutoff.isoformat()}


def predict(frame, path):
    model = XGBClassifier(n_jobs=1)
    model.load_model(path)
    cutoff = model.get_booster().attr("validation_start")
    if not cutoff or (pd.to_datetime(frame.timestamp, utc=True, format="ISO8601") < pd.Timestamp(cutoff)).any():
        raise ValueError("Prediction quotes must be at or after the model validation cutoff")
    return [CLASSES[int(index)] for index in model.predict(feature_matrix(frame))]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", required=True, choices=("train", "predict"))
    parser.add_argument("--input", required=True)
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    try:
        frame = pd.read_csv(args.input)
        result = train(frame, args.model) if args.mode == "train" else predict(frame, args.model)
        print(json.dumps(result, indent=2))
    except (ValueError, KeyError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()

"""Select an AAPL challenger without tuning on the incumbent's holdout."""
import argparse
from dataclasses import replace
from decimal import Decimal
from itertools import product
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import TimeSeriesSplit
from xgboost import XGBClassifier

from models.xgboost_model import CLASSES, feature_matrix
from paper_trading import read_quotes, simulate


def classify(model, frame):
    return np.asarray(CLASSES)[model.predict(feature_matrix(frame)).astype(int)]


def compare(history, incumbent_path, candidate_path):
    if candidate_path.resolve() in {history.resolve(), incumbent_path.resolve()}:
        raise ValueError("Candidate path must differ from the history and incumbent paths")
    frame = pd.read_csv(history)
    for column in ("timestamp", "label_end"):
        frame[column] = pd.to_datetime(frame[column], utc=True, format="ISO8601")
    if set(frame.ticker) != {"AAPL"} or frame.timestamp.duplicated().any():
        raise ValueError("Expected one observation per timestamp, for AAPL only")
    frame = frame.sort_values("timestamp").reset_index(drop=True)
    incumbent = XGBClassifier(n_jobs=1)
    incumbent.load_model(incumbent_path)
    cutoff_text = incumbent.get_booster().attr("validation_start")
    if not cutoff_text:
        raise ValueError("Incumbent model is missing its validation cutoff")
    cutoff = pd.Timestamp(cutoff_text)
    development = frame[frame.label_end < cutoff]
    holdout = frame[frame.timestamp >= cutoff]
    if len(development) < 40 or len(holdout) < 20:
        raise ValueError("Need at least 40 development and 20 holdout observations")
    labels = {label: i for i, label in enumerate(CLASSES)}
    folds = []
    for left, right in TimeSeriesSplit(n_splits=4).split(development):
        validation = development.iloc[right]
        training = development.iloc[left]
        training = training[training.label_end < validation.timestamp.iloc[0]]
        if set(training.label) != set(CLASSES):
            raise ValueError("Every training fold needs all three target classes")
        folds.append((training, validation))

    def fit(data, config):
        depth, trees, child_weight = config
        model = XGBClassifier(max_depth=depth, n_estimators=trees,
                              min_child_weight=child_weight, learning_rate=.05,
                              n_jobs=1, random_state=42)
        model.fit(feature_matrix(data), data.label.map(labels))
        return model

    def validation_score(config):
        return np.mean([
            f1_score(validation.label, classify(fit(training, config), validation),
                     labels=CLASSES, average="macro", zero_division=0)
            for training, validation in folds
        ])

    config = max(product((1, 2, 3), (40, 80, 120), (3, 8)), key=validation_score)
    candidate = fit(development, config)
    candidate.get_booster().set_attr(
        validation_start=cutoff.isoformat(),
        sentiment_provider=incumbent.get_booster().attr("sentiment_provider"),
    )
    quotes = [quote for quote in read_quotes(history) if quote.time >= cutoff]
    if len(quotes) != len(holdout):
        raise ValueError("Holdout signals and quotes do not align")

    def measure(model):
        signals = classify(model, holdout)
        report = simulate(
            [replace(q, signal=str(signal)) for q, signal in zip(quotes, signals, strict=True)],
            Decimal("1000"), Decimal(1), Decimal(10), replay=True, max_shares=1,
        )
        return {
            "accuracy": accuracy_score(holdout.label, signals),
            "macro_f1": f1_score(holdout.label, signals, labels=CLASSES, average="macro", zero_division=0),
            "return_pct": report["return_pct"], "max_drawdown_pct": report["max_drawdown_pct"],
            "fills": len(report["trades"]),
        }

    result = {
        "development_rows": len(development), "holdout_rows": len(holdout),
        "holdout_start": cutoff.isoformat(), "holdout_end": holdout.timestamp.iloc[-1].isoformat(),
        "candidate_config": dict(zip(("max_depth", "n_estimators", "min_child_weight"), config)),
        "incumbent": measure(incumbent), "candidate": measure(candidate),
    }
    candidate.save_model(candidate_path)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path, default=Path("runtime/aapl-xgb.csv"))
    parser.add_argument("--incumbent", type=Path, default=Path("runtime/aapl-xgb.json"))
    parser.add_argument("--candidate", type=Path, default=Path("runtime/aapl-candidate.json"))
    args = parser.parse_args()
    print(json.dumps(compare(args.history, args.incumbent, args.candidate), indent=2))

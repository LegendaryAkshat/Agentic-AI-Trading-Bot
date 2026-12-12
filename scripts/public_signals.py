"""Validate the public schema on both sides of the publication boundary."""
from datetime import datetime, timezone, timedelta
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys

REPO = "LegendaryAkshat/Agentic-AI-Trading-Bot"


def check(ok):
    if not ok:
        raise ValueError("Invalid or stale research snapshot")


def fields(row, names):
    check(set(row) == set(names.split()))


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def stamp(value):
    dt = datetime.fromisoformat(value)
    check(dt.tzinfo is not None)
    return dt


def validate(data, fresh=True):
    fields(data, "symbol model signals orders sessions folds ranges last_run_utc")
    check(data["symbol"] == "AAPL" and re.fullmatch("[0-9a-f]{12}", data["model"]))
    run = stamp(data["last_run_utc"])
    if fresh:
        check(timedelta(0) <= datetime.now(timezone.utc) - run < timedelta(hours=26))
    previous = run - timedelta(days=60)
    check(2 <= len(data["signals"]) <= 240)
    for row in data["signals"]:
        fields(row, "time signal sentiment probabilities shap")
        t = stamp(row["time"])
        check(previous < t <= run)
        previous = t
        p = row["probabilities"]
        check(len(p) == 3 and all(number(v) and 0 <= v <= 1 for v in p) and abs(sum(p)-1) < .00001)
        check(row["signal"] == ["SELL", "HOLD", "BUY"][p.index(max(p))])
        check(len(row["shap"]) == 2 and all(map(number, row["shap"])))
        check(number(row["sentiment"]) and 0 <= row["sentiment"] <= 2)
    check(run - previous < timedelta(days=4))
    for row in data["orders"]:
        fields(row, "time signal status quantity filled fillTime")
        check(row["signal"] in ("BUY", "SELL") and row["status"] in
              "new accepted pending_new filled partially_filled replaced canceled expired rejected pending_cancel pending_replace done_for_day stopped suspended calculated accepted_for_bidding submission_unknown".split())
        check(stamp(row["time"]) <= run and (not row["fillTime"] or stamp(row["fillTime"]) <= run))
        check(number(row["quantity"]) and number(row["filled"]) and 0 <= row["filled"] <= row["quantity"])
    check(data["sessions"] and all(stamp(a) < stamp(b) for a, b in data["sessions"]))
    check(len(data["folds"]) == 4 and data["ranges"])
    for row in data["folds"]:
        fields(row, "start n f1")
        check(datetime.fromisoformat(row["start"]) and number(row["n"]) and 0 <= row["f1"] <= 1)
    for row in data["ranges"]:
        fields(row, "start n accuracy scored fills realized drawdown curve")
        check(datetime.fromisoformat(row["start"]) and all(number(row[k]) for k in "n scored fills realized drawdown".split()))
        check(row["accuracy"] is None or 0 <= row["accuracy"] <= 1)
        check(row["curve"] and all(number(a) and number(b) for a, b in row["curve"]))


if __name__ == "__main__":
    target = Path("public-signals.json")
    if "--dispatch" in sys.argv:
        raw = Path("runtime/research.json").read_text()
        validate(json.loads(raw))
        subprocess.run(["gh", "workflow", "run", "public-signals.yml", "--repo", REPO,
                        "--ref", "main", "--json"], input=json.dumps({"snapshot": raw}),
                       text=True, check=True)
    else:
        raw = os.getenv("SNAPSHOT") or target.read_text()
        snapshot = json.loads(raw)
        validate(snapshot)
        if target.exists():
            old = json.loads(target.read_text())
            check(stamp(old["last_run_utc"]) <= stamp(snapshot["last_run_utc"]))
        target.write_text(json.dumps(snapshot, allow_nan=False, separators=(",", ":")))

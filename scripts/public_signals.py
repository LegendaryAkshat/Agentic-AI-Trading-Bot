"""Generate a display-only AAPL signal log from licensed historical bars."""
import csv
from datetime import date, datetime, timezone
from decimal import Decimal
import io
import json
import os
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

HOST = "api.hfdatalibrary.com"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class ArchiveError(ValueError):
    pass


def get(url, headers=None):
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != HOST:
        raise ArchiveError("Unexpected archive download host")
    try:
        with build_opener(NoRedirect()).open(Request(url, headers=headers or {}), timeout=60) as response:
            return response.read()
    except URLError as exc:
        raise ArchiveError(f"Archive request failed ({getattr(exc, 'code', 'network error')})") from None


def signals(csv_text):
    rows = csv.DictReader(io.StringIO(csv_text))
    closes = {}
    for row in rows:
        fields = {name.strip().lower(): value for name, value in row.items()}
        stamp = fields.get("date") or fields.get("datetime") or fields.get("timestamp")
        day = date.fromisoformat(stamp[:10])
        close = Decimal(fields["close"])
        if not close.is_finite() or close <= 0 or day in closes:
            raise ValueError("Invalid or repeated daily bar")
        if day < datetime.now(timezone.utc).date():
            closes[day] = close
    recent = sorted(closes.items())[-25:]
    if len(recent) < 6:
        raise ValueError("Need six completed daily bars")
    output = []
    for index in range(5, len(recent)):
        day, close = recent[index]
        average = sum(price for _, price in recent[index - 5:index]) / 5
        change = close / average - 1
        signal = "BUY" if change >= Decimal(".005") else "SELL" if change <= Decimal("-.005") else "HOLD"
        output.append({"session": day.isoformat(), "signal": signal, "close": str(close)})
    return list(reversed(output))


def main():
    key = os.getenv("HF_DATA_API_KEY")
    if not key:
        raise SystemExit("Set HF_DATA_API_KEY to enable the public signal runner")
    stage = "requesting the download token"
    try:
        token = json.loads(get(
            f"https://{HOST}/v1/download-token/AAPL?timeframe=daily&format=csv&version=clean",
            {"X-API-Key": key},
        ))
        stage = "downloading the archive"
        archive = get(token["url"])
        stage = "reading daily bars"
        rows = signals(archive.decode("utf-8-sig"))
        output = {"symbol": "AAPL", "last_run_utc": datetime.now(timezone.utc).isoformat(), "signals": rows}
        Path("public-signals.json").write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    except ArchiveError as exc:
        raise SystemExit(f"AAPL archive failed while {stage}: {exc}") from None
    except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
        raise SystemExit(f"AAPL archive failed while {stage}: {type(exc).__name__}") from None


if __name__ == "__main__":
    main()

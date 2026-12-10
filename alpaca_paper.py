import os
import re

import requests


class AlpacaPaper:
    BASE = "https://paper-api.alpaca.markets/v2"

    def __init__(self):
        key = os.getenv("APCA_API_KEY_ID")
        secret = os.getenv("APCA_API_SECRET_KEY")
        if not key or not secret:
            raise ValueError("Set APCA_API_KEY_ID and APCA_API_SECRET_KEY to your Alpaca paper credentials")
        self.headers = {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret}

    def request(self, method, path, *, missing_ok=False, **kwargs):
        response = requests.request(method, self.BASE + path, headers=self.headers,
                                    timeout=15, allow_redirects=False, **kwargs)
        if missing_ok and response.status_code == 404:
            return None
        if not 200 <= response.status_code < 300:
            raise ValueError(f"Alpaca {method} {path} returned HTTP {response.status_code}: {response.text[:300]}")
        return response.json()

    def status(self):
        return {"mode": "alpaca-paper", "account": self.request("GET", "/account"),
                "positions": self.request("GET", "/positions"),
                "orders": self.request("GET", "/orders", params={"status": "all", "limit": 100})}

    def order(self, symbol, side, quantity, order_id):
        if not re.fullmatch(r"[A-Z][A-Z0-9.]{0,14}", symbol) or side not in ("buy", "sell"):
            raise ValueError("Use a US equity symbol and buy or sell")
        if not isinstance(quantity, int) or quantity <= 0 or not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", order_id):
            raise ValueError("Use a positive whole quantity and a client ID of 1–48 letters, digits, underscores or hyphens")
        payload = {"symbol": symbol, "side": side, "qty": str(quantity), "type": "market",
                   "time_in_force": "day", "client_order_id": order_id}
        existing = self.request("GET", "/orders:by_client_order_id", missing_ok=True,
                                params={"client_order_id": order_id})
        if existing is not None:
            if any(existing.get(key) != value for key, value in payload.items()):
                raise ValueError("Client order ID already belongs to a different order")
            return existing
        return self.request("POST", "/orders", json=payload)

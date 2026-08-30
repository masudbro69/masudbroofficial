"""Market data providers.

- BinanceKlines: real, public, key-less crypto k-lines (same underlying
  price action that crypto binary-option charts quote).
- SimulatedFeed: offline geometric-random-walk feed, used as fallback
  or for quick tests. Supports price-path simulation so paper trades
  can be resolved instantly.
- get_feed(): auto-selects real data when reachable, else simulated.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass

import requests

from .logger import get_logger

log = get_logger()

BINANCE_BASES = (
    "https://api.binance.com",
    "https://api1.binance.com",
    "https://api2.binance.com",
    "https://data-api.binance.vision",
)


@dataclass
class Candle:
    open_time: int  # ms epoch
    open: float
    high: float
    low: float
    close: float
    volume: float

    def as_dict(self) -> dict:
        return {
            "t": self.open_time,
            "o": round(self.open, 8),
            "h": round(self.high, 8),
            "l": round(self.low, 8),
            "c": round(self.close, 8),
            "v": round(self.volume, 4),
        }


class BinanceKlines:
    """Public Binance spot k-lines. No API key required."""

    name = "binance (live)"

    def __init__(self, timeout: int = 10):
        self.timeout = timeout
        self._base = BINANCE_BASES[0]

    def _request(self, path: str, params: dict) -> list:
        last_err: Exception | None = None
        for base in BINANCE_BASES:
            try:
                r = requests.get(
                    base + path, params=params, timeout=self.timeout
                )
                r.raise_for_status()
                self._base = base
                return r.json()
            except Exception as e:  # noqa: BLE001 - try next mirror
                last_err = e
                log.debug("Binance base %s failed: %s", base, e)
        raise ConnectionError(f"All Binance endpoints failed: {last_err}")

    def klines(self, symbol: str, interval: str = "1m", limit: int = 120) -> list[Candle]:
        raw = self._request(
            "/api/v3/klines",
            {"symbol": symbol.upper(), "interval": interval, "limit": limit},
        )
        return [
            Candle(
                open_time=int(k[0]),
                open=float(k[1]),
                high=float(k[2]),
                low=float(k[3]),
                close=float(k[4]),
                volume=float(k[5]),
            )
            for k in raw
        ]

    def latest_price(self, symbol: str) -> float:
        raw = self._request("/api/v3/ticker/price", {"symbol": symbol.upper()})
        return float(raw["price"])

    def ping(self) -> bool:
        try:
            self._request("/api/v3/ping", {})
            return True
        except Exception:
            return False


class SimulatedFeed:
    """Deterministic-seedable random-walk feed for offline use/testing."""

    name = "simulated (offline)"

    # Rough realistic starting prices for common pairs.
    BASE_PRICES = {
        "BTCUSDT": 65000.0,
        "ETHUSDT": 3200.0,
        "BNBUSDT": 560.0,
        "SOLUSDT": 150.0,
        "XRPUSDT": 0.55,
    }

    def __init__(self, seed: int | None = None):
        self._rng = random.Random(seed if seed is not None else time.time_ns())
        self._prices: dict[str, float] = {}

    def _start_price(self, symbol: str) -> float:
        if symbol not in self._prices:
            base = self.BASE_PRICES.get(symbol.upper(), 100.0)
            jitter = 1.0 + self._rng.uniform(-0.02, 0.02)
            self._prices[symbol] = base * jitter
        return self._prices[symbol]

    def _step(self, price: float, seconds: int = 60) -> float:
        """One Random-walk step with per-second volatility ~0.05%."""
        steps = max(1, seconds)
        vol = 0.0005
        for _ in range(steps):
            price *= math.exp(self._rng.gauss(0.0, vol))
        return price

    def klines(self, symbol: str, interval: str = "1m", limit: int = 120) -> list[Candle]:
        sec = _interval_to_seconds(interval)
        price = self._start_price(symbol)
        now_ms = int(time.time() * 1000)
        step_ms = sec * 1000
        # Walk forward from (now - limit*step) up to now.
        start_price = price
        for _ in range(limit):  # reconstruct a plausible past
            start_price = start_price / math.exp(self._rng.gauss(0.0, 0.0005 * max(1, sec)))
        candles: list[Candle] = []
        p = start_price
        for i in range(limit):
            o = p
            path = [o]
            for _ in range(6):  # 6 sub-steps per candle
                path.append(self._step(path[-1], max(1, sec // 6)))
            c = path[-1]
            candles.append(
                Candle(
                    open_time=now_ms - (limit - i) * step_ms,
                    open=o,
                    high=max(path),
                    low=min(path),
                    close=c,
                    volume=self._rng.uniform(1, 100),
                )
            )
            p = c
        self._prices[symbol] = p
        return candles

    def latest_price(self, symbol: str) -> float:
        price = self._step(self._start_price(symbol), seconds=5)
        self._prices[symbol] = price
        return price

    def simulate_forward(self, symbol: str, seconds: int) -> float:
        """Advance the feed's own price by `seconds` and return it."""
        price = self._step(self._start_price(symbol), seconds=seconds)
        self._prices[symbol] = price
        return price

    def ping(self) -> bool:
        return True


def _interval_to_seconds(interval: str) -> int:
    unit = interval[-1]
    n = int(interval[:-1])
    return n * {"s": 1, "m": 60, "h": 3600, "d": 86400}.get(unit, 60)


def get_feed(source: str = "auto", seed: int | None = None):
    """Pick a market data feed.

    source: 'auto' | 'binance' | 'simulated'
    """
    if source == "simulated":
        log.info("Market data: simulated feed (forced).")
        return SimulatedFeed(seed=seed)
    live = BinanceKlines()
    if source in ("auto", "binance"):
        if live.ping():
            log.info("Market data: Binance live feed.")
            return live
        if source == "binance":
            raise ConnectionError(
                "MARKET_DATA_SOURCE=binance but Binance is unreachable."
            )
        log.warning("Binance unreachable — falling back to SIMULATED market data.")
        return SimulatedFeed(seed=seed)
    raise ValueError(f"Unknown market data source: {source}")

"""Pure-Python technical indicators (no pandas/numpy dependency).

All series functions take a list of floats and return a list aligned
to the input length; positions where an indicator is not yet defined
are filled with None.
"""

from __future__ import annotations

import math
from typing import Optional


def sma(values: list[float], period: int) -> list[Optional[float]]:
    out: list[Optional[float]] = []
    window: list[float] = []
    for v in values:
        window.append(v)
        if len(window) > period:
            window.pop(0)
        out.append(sum(window) / period if len(window) == period else None)
    return out


def ema(values: list[float], period: int) -> list[Optional[float]]:
    if not values:
        return []
    k = 2.0 / (period + 1)
    out: list[Optional[float]] = []
    prev: Optional[float] = None
    # Seed with SMA of first `period` values.
    for i, v in enumerate(values):
        if i < period - 1:
            out.append(None)
        elif i == period - 1:
            prev = sum(values[:period]) / period
            out.append(prev)
        else:
            assert prev is not None
            prev = v * k + prev * (1 - k)
            out.append(prev)
    return out


def rsi(closes: list[float], period: int = 14) -> list[Optional[float]]:
    """Wilder's RSI."""
    out: list[Optional[float]] = [None] * len(closes)
    if len(closes) <= period:
        return out
    gains, losses = [], []
    for i in range(1, len(closes)):
        change = closes[i] - closes[i - 1]
        gains.append(max(change, 0.0))
        losses.append(max(-change, 0.0))

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    out[period] = _rsi_from_avgs(avg_gain, avg_loss)
    for i in range(period + 1, len(closes)):
        g, l = gains[i - 1], losses[i - 1]
        avg_gain = (avg_gain * (period - 1) + g) / period
        avg_loss = (avg_loss * (period - 1) + l) / period
        out[i] = _rsi_from_avgs(avg_gain, avg_loss)
    return out


def _rsi_from_avgs(avg_gain: float, avg_loss: float) -> float:
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def macd(
    closes: list[float], fast: int = 12, slow: int = 26, signal: int = 9
) -> tuple[list[Optional[float]], list[Optional[float]], list[Optional[float]]]:
    """Returns (macd_line, signal_line, histogram), aligned to closes."""
    ema_fast = ema(closes, fast)
    ema_slow = ema(closes, slow)
    macd_line: list[Optional[float]] = []
    for f, s in zip(ema_fast, ema_slow):
        macd_line.append(f - s if (f is not None and s is not None) else None)

    defined = [m for m in macd_line if m is not None]
    sig_defined = ema(defined, signal)
    signal_line: list[Optional[float]] = [None] * len(closes)
    first = next(i for i, m in enumerate(macd_line) if m is not None)
    for j, sv in enumerate(sig_defined):
        signal_line[first + j] = sv

    hist: list[Optional[float]] = []
    for m, s in zip(macd_line, signal_line):
        hist.append(m - s if (m is not None and s is not None) else None)
    return macd_line, signal_line, hist


def bollinger(
    closes: list[float], period: int = 20, std_mult: float = 2.0
) -> tuple[list[Optional[float]], list[Optional[float]], list[Optional[float]]]:
    """Returns (middle, upper, lower) bands, aligned to closes."""
    mid = sma(closes, period)
    upper: list[Optional[float]] = []
    lower: list[Optional[float]] = []
    for i in range(len(closes)):
        if i < period - 1:
            upper.append(None)
            lower.append(None)
            continue
        window = closes[i - period + 1 : i + 1]
        mean = sum(window) / period
        var = sum((x - mean) ** 2 for x in window) / period
        sd = math.sqrt(var)
        upper.append(mean + std_mult * sd)
        lower.append(mean - std_mult * sd)
    return mid, upper, lower


def momentum(closes: list[float], lookback: int = 3) -> float:
    """Signed count of up vs down closes over the last `lookback` changes."""
    if len(closes) < lookback + 1:
        return 0.0
    score = 0.0
    for i in range(len(closes) - lookback, len(closes)):
        d = closes[i] - closes[i - 1]
        score += 1.0 if d > 0 else (-1.0 if d < 0 else 0.0)
    return score


def latest(series: list[Optional[float]]) -> Optional[float]:
    for v in reversed(series):
        if v is not None:
            return v
    return None

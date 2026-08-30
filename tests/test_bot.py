"""Offline test-suite for the bot core.

Runs without network, API keys or pytest:
    python tests/test_bot.py
(also pytest-compatible:  pytest tests/test_bot.py)
"""

from __future__ import annotations

import os
import sys
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_indicators():
    from bot.indicators import bollinger, latest, macd, rsi

    up = [float(x) for x in range(1, 60)]
    down = [float(x) for x in range(60, 1, -1)]
    accel = [float(x * x) / 10.0 for x in range(1, 60)]

    assert latest(rsi(up)) > 90
    assert latest(rsi(down)) < 10
    zig = [float(x % 2) for x in range(120)]
    assert latest(rsi(zig)) is not None

    _, _, h = macd(accel)
    assert latest(h) > 0

    mid, upr, low = bollinger(up)
    assert latest(upr) > latest(mid) > latest(low)


def test_ai_parse_and_failover():
    from bot.ai_analyst import ZenAnalyst

    v = ZenAnalyst._parse('{"action":"CALL","confidence":0.7,"reason":"trend up"}', "m1")
    assert v.action == "CALL" and abs(v.confidence - 0.7) < 1e-9
    v2 = ZenAnalyst._parse('```json\n{"action": "PUT", "confidence": 0.9, "reason": "x"}\n```', "m1")
    assert v2.action == "PUT" and v2.confidence == 0.9
    assert ZenAnalyst._parse("no json at all", "m1") is None
    assert ZenAnalyst._parse('{"action":"BUY"}', "m1") is None

    za = ZenAnalyst(api_key="k", models=["m1", "m2"], timeout=1)
    resp = MagicMock()
    resp.status_code = 200
    resp.raise_for_status = lambda: None
    resp.json = lambda: {
        "choices": [{"message": {"content": '{"action":"SKIP","confidence":0.4,"reason":"choppy"}'}}]
    }
    with patch(
        "bot.ai_analyst.requests.post",
        side_effect=[Exception("m1 a1"), Exception("m1 a2"), resp],
    ):
        out = za.analyze({"symbol": "BTCUSDT"})
    assert out.action == "SKIP"
    assert za.last_model_used == "m2"
    assert za.calls == 2 and za.successes == 1


def test_decide_modes():
    from bot.ai_analyst import AIVerdict
    from bot.market_data import SimulatedFeed
    from bot.strategy import build_snapshot, decide

    feed = SimulatedFeed(seed=42)
    snap = build_snapshot("BTCUSDT", feed.klines("BTCUSDT"), 60, "1m")

    class FakeAI:
        def __init__(self, verdict):
            self._v = verdict

        def analyze(self, snapshot):
            return self._v

    d_ai = decide(snap, FakeAI(AIVerdict("CALL", 0.9, "strong trend")), "ai", 0.55)
    assert d_ai.action == "CALL" and d_ai.source == "ai"

    d_both = decide(snap, FakeAI(AIVerdict("CALL", 0.9, "trend")), "both", 0.55)
    assert d_both.source == "ai+tech"

    d_tech = decide(snap, None, "tech", 0.55)
    assert d_tech.source == "tech"


def test_telegram_helpers():
    from bot.telegram_client import _chunk, _strip_html

    big = "\n".join(["x" * 100] * 100)
    chunks = _chunk(big)
    assert all(len(c) <= 4000 for c in chunks) and len(chunks) >= 2
    assert _strip_html("<b>hi</b> <code>there</code>") == "hi there"


def test_paper_exchange_accounting():
    from bot.exchange.paper import PaperExchange
    from bot.market_data import SimulatedFeed

    feed = SimulatedFeed(seed=42)
    ex = PaperExchange(feed, starting_balance=100.0, instant_resolve=True)
    res = ex.trade("BTCUSDT", "CALL", 1.0, 60, 0.92)
    assert res.status in ("WIN", "LOSS", "DRAW")
    expected = 100.0 + (
        0.92 if res.status == "WIN" else (-1.0 if res.status == "LOSS" else 0.0)
    )
    assert abs(ex.balance() - expected) < 1e-6
    assert ex.trade("BTCUSDT", "CALL", 99999.0, 60, 0.92).status == "ERROR"


def test_session_smoke():
    """Full quick-test session: simulated feed, instant resolve, no AI/TG."""
    from bot.config import Config
    from bot.exchange.paper import PaperExchange
    from bot.logger import setup_logging
    from bot.market_data import get_feed
    from bot.session import TradingSession
    from bot.telegram_client import TelegramClient

    setup_logging("logs")
    cfg = Config()
    cfg.market_data_source = "simulated"
    cfg.instant_resolve = True
    cfg.signal_cooldown_seconds = 0
    cfg.trades_per_session = 6
    feed = get_feed("simulated", seed=7)
    exchange = PaperExchange(feed, cfg.starting_balance, instant_resolve=True)
    session = TradingSession(cfg, feed, exchange, TelegramClient("", "", enabled=False))
    stats = session.run()
    assert stats.trades + stats.skips >= 1
    assert abs(
        stats.start_balance + stats.net_profit - stats.end_balance
    ) < 1e-6


def main():
    tests = [
        test_indicators,
        test_ai_parse_and_failover,
        test_decide_modes,
        test_telegram_helpers,
        test_paper_exchange_accounting,
        test_session_smoke,
    ]
    for t in tests:
        t()
        print(f"PASS  {t.__name__}")
    print(f"\n{len(tests)}/{len(tests)} tests passed ✅")


if __name__ == "__main__":
    main()

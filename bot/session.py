"""Trading session engine.

Flow per trade slot:
  fetch candles → build snapshot → get verdict (AI → technical fallback)
  → CALL/PUT: execute on the exchange → report to Telegram/log
  → SKIP: report quietly and move on
Risk guards stop the session early:
  - N consecutive losses
  - account drawdown beyond stop-loss %
  - session time budget exhausted (GitHub Actions friendly)
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field

from .ai_analyst import ZenAnalyst
from .config import Config
from .exchange.base import BaseExchange
from .logger import get_logger
from .strategy import build_snapshot, decide
from .telegram_client import TelegramClient

log = get_logger()


@dataclass
class SessionStats:
    trades: int = 0
    wins: int = 0
    losses: int = 0
    draws: int = 0
    skips: int = 0
    errors: int = 0
    net_profit: float = 0.0
    start_balance: float = 0.0
    end_balance: float = 0.0
    consecutive_losses: int = 0
    stopped_by: str = "completed"
    duration_s: float = 0.0
    feed: str = "?"
    ai_calls: int = 0
    ai_successes: int = 0
    ai_model: str = ""
    results: list = field(default_factory=list)

    @property
    def win_rate(self) -> float:
        decided = self.wins + self.losses
        return (self.wins / decided * 100.0) if decided else 0.0

    def as_dict(self) -> dict:
        return {
            "trades": self.trades,
            "wins": self.wins,
            "losses": self.losses,
            "draws": self.draws,
            "skips": self.skips,
            "errors": self.errors,
            "net_profit": round(self.net_profit, 2),
            "start_balance": round(self.start_balance, 2),
            "end_balance": round(self.end_balance, 2),
            "win_rate": round(self.win_rate, 1),
            "stopped_by": self.stopped_by,
            "duration_s": round(self.duration_s, 1),
            "feed": self.feed,
            "ai_calls": self.ai_calls,
            "ai_successes": self.ai_successes,
            "ai_model": self.ai_model,
        }


class TradingSession:
    def __init__(
        self,
        cfg: Config,
        feed,
        exchange: BaseExchange,
        telegram: TelegramClient,
        analyst: ZenAnalyst | None = None,
    ):
        self.cfg = cfg
        self.feed = feed
        self.exchange = exchange
        self.tg = telegram
        self.ai = analyst

    def run(self) -> SessionStats:
        cfg = self.cfg
        stats = SessionStats(feed=getattr(self.feed, "name", "?"))
        stats.start_balance = self.exchange.balance()
        started = time.time()
        deadline = started + cfg.session_minutes * 60

        self.tg.notify_session_start(cfg.public_summary(), stats.feed)
        log.info("Session started: %s", json.dumps(cfg.public_summary()))

        try:
            for slot in range(1, cfg.trades_per_session + 1):
                if time.time() > deadline:
                    stats.stopped_by = "time budget"
                    break

                symbol = cfg.assets[(slot - 1) % len(cfg.assets)]
                try:
                    verdict = self._get_verdict(symbol, stats)
                except Exception as e:  # noqa: BLE001
                    stats.errors += 1
                    log.exception("Signal generation failed for %s", symbol)
                    self.tg.notify_error(f"Signal failed for {symbol}: {e}")
                    continue

                self.tg.notify_signal(slot, cfg.trades_per_session, verdict.as_dict())
                log.info("Verdict %d/%d %s: %s", slot, cfg.trades_per_session, symbol, verdict.as_dict())

                if verdict.action not in ("CALL", "PUT"):
                    stats.skips += 1
                    self._cooldown(deadline, short=True)
                    continue

                result = self.exchange.trade(
                    symbol=symbol,
                    direction=verdict.action,
                    amount=cfg.trade_amount,
                    expiry_seconds=cfg.expiry_seconds,
                    payout_pct=cfg.payout_pct,
                )
                stats.trades += 1
                stats.results.append(
                    {"verdict": verdict.as_dict(), "result": result.as_dict()}
                )
                stats.net_profit += result.profit

                if result.status == "WIN":
                    stats.wins += 1
                    stats.consecutive_losses = 0
                elif result.status == "LOSS":
                    stats.losses += 1
                    stats.consecutive_losses += 1
                elif result.status == "DRAW":
                    stats.draws += 1
                else:
                    stats.errors += 1

                self.tg.notify_result(result.as_dict(), self.exchange.balance())

                if stats.consecutive_losses >= cfg.max_consecutive_losses:
                    stats.stopped_by = f"{stats.consecutive_losses} consecutive losses (risk guard)"
                    log.warning("Risk guard hit: %s", stats.stopped_by)
                    break

                drawdown = (stats.start_balance - self.exchange.balance()) / max(
                    stats.start_balance, 1e-9
                )
                if cfg.stop_loss_pct > 0 and drawdown >= cfg.stop_loss_pct / 100.0:
                    stats.stopped_by = f"stop-loss {cfg.stop_loss_pct}% (risk guard)"
                    log.warning("Risk guard hit: %s", stats.stopped_by)
                    break

                self._cooldown(deadline)
        except KeyboardInterrupt:
            stats.stopped_by = "interrupted"
        except Exception as e:  # noqa: BLE001
            stats.stopped_by = f"error: {e}"
            log.exception("Session crashed")
            self.tg.notify_error(str(e))

        stats.end_balance = self.exchange.balance()
        stats.duration_s = time.time() - started
        if self.ai:
            stats.ai_calls = self.ai.calls
            stats.ai_successes = self.ai.successes
            stats.ai_model = self.ai.last_model_used

        self.tg.notify_summary(stats.as_dict())
        log.info("Session summary: %s", json.dumps(stats.as_dict(), indent=2))
        self._write_logs(stats)
        return stats

    # ------------------------------------------------------------------
    def _get_verdict(self, symbol: str, stats: SessionStats):
        candles = self.feed.klines(symbol, self.cfg.interval, limit=120)
        history_stats = {
            "wins": stats.wins,
            "losses": stats.losses,
            "win_rate": round(stats.win_rate, 1),
            "balance": round(self.exchange.balance(), 2),
        }
        snapshot = build_snapshot(
            symbol=symbol,
            candles=candles,
            expiry_seconds=self.cfg.expiry_seconds,
            interval=self.cfg.interval,
            history_stats=history_stats,
        )
        return decide(
            snapshot,
            ai=self.ai,
            ai_mode=self.cfg.ai_decision_mode,
            ai_min_confidence=self.cfg.ai_min_confidence,
        )

    def _cooldown(self, deadline: float, short: bool = False) -> None:
        secs = self.cfg.signal_cooldown_seconds
        if short:
            secs = max(2, secs // 2)
        if self.exchange.instant:  # no real-time waits in quick mode
            return
        end = time.time() + secs
        while time.time() < min(end, deadline):
            time.sleep(min(1.0, end - time.time()))

    def _write_logs(self, stats: SessionStats) -> None:
        os.makedirs(self.cfg.log_dir, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
        payload = {
            "timestamp": stamp,
            "config": self.cfg.public_summary(),
            "stats": stats.as_dict(),
            "results": stats.results,
        }
        path = os.path.join(self.cfg.log_dir, f"session-{stamp}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
        history = os.path.join(self.cfg.log_dir, "history.ndjson")
        with open(history, "a", encoding="utf-8") as f:
            f.write(json.dumps({"timestamp": stamp, **stats.as_dict()}) + "\n")
        log.info("Session log written to %s", path)

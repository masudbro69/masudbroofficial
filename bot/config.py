"""Configuration — everything comes from environment variables (12-factor).

Secrets are never hard-coded or committed. On GitHub they live in
Repository Secrets; locally you can use a .env file (see .env.example).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

try:  # optional convenience for local runs
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover - dotenv is optional
    pass


def _get(*names: str, default: str = "") -> str:
    for n in names:
        v = os.environ.get(n)
        if v is not None and v != "":
            return v
    return default


def _get_int(name: str, default: int) -> int:
    try:
        return int(_get(name, default=str(default)))
    except ValueError:
        return default


def _get_float(name: str, default: float) -> float:
    try:
        return float(_get(name, default=str(default)))
    except ValueError:
        return default


def _get_bool(name: str, default: bool = False) -> bool:
    v = _get(name, default="true" if default else "false").strip().lower()
    return v in ("1", "true", "yes", "on")


# OpenCode Zen free models, tried in order until one answers.
DEFAULT_ZEN_MODELS = (
    "big-pickle,"
    "deepseek-v4-flash-free,"
    "minimax-m3-free,"
    "qwen3.6-plus-free,"
    "nemotron-3-ultra-free,"
    "mimo-v2.5-free"
)


@dataclass
class Config:
    # --- Telegram ---
    telegram_bot_token: str = field(
        default_factory=lambda: _get("TELEGRAM_BOT_TOKEN")
    )
    telegram_chat_id: str = field(
        default_factory=lambda: _get("TELEGRAM_CHAT_ID")
    )

    # --- OpenCode Zen (OpenAI-compatible AI gateway) ---
    zen_api_key: str = field(default_factory=lambda: _get("OPENCODE_ZEN_API_KEY"))
    zen_base_url: str = field(
        default_factory=lambda: _get(
            "OPENCODE_ZEN_BASE_URL", default="https://opencode.ai/zen/v1"
        )
    )
    zen_models: list[str] = field(
        default_factory=lambda: [
            m.strip()
            for m in _get("OPENCODE_ZEN_MODELS", default=DEFAULT_ZEN_MODELS).split(",")
            if m.strip()
        ]
    )
    # ai | both | tech
    ai_decision_mode: str = field(
        default_factory=lambda: _get("AI_DECISION_MODE", default="ai").lower()
    )
    ai_min_confidence: float = field(
        default_factory=lambda: _get_float("AI_MIN_CONFIDENCE", 0.55)
    )

    # --- Session / trading ---
    mode: str = field(default_factory=lambda: _get("BOT_MODE", default="paper").lower())
    assets: list[str] = field(
        default_factory=lambda: [
            a.strip().upper()
            for a in _get("ASSETS", default="BTCUSDT,ETHUSDT,BNBUSDT").split(",")
            if a.strip()
        ]
    )
    interval: str = field(default_factory=lambda: _get("INTERVAL", default="1m"))
    trades_per_session: int = field(
        default_factory=lambda: _get_int("TRADES_PER_SESSION", 5)
    )
    trade_amount: float = field(
        default_factory=lambda: _get_float("TRADE_AMOUNT", 1.0)
    )
    expiry_seconds: int = field(
        default_factory=lambda: _get_int("EXPIRY_SECONDS", 60)
    )
    payout_pct: float = field(
        default_factory=lambda: _get_float("PAYOUT_PCT", 0.92)
    )
    starting_balance: float = field(
        default_factory=lambda: _get_float("STARTING_BALANCE", 1000.0)
    )

    # --- Risk management ---
    max_consecutive_losses: int = field(
        default_factory=lambda: _get_int("MAX_CONSECUTIVE_LOSSES", 3)
    )
    stop_loss_pct: float = field(
        default_factory=lambda: _get_float("STOP_LOSS_PCT", 10.0)
    )
    session_minutes: int = field(
        default_factory=lambda: _get_int("SESSION_MINUTES", 18)
    )
    signal_cooldown_seconds: int = field(
        default_factory=lambda: _get_int("SIGNAL_COOLDOWN_SECONDS", 15)
    )

    # --- Data / execution ---
    # auto = real Binance data if reachable, else simulated feed
    market_data_source: str = field(
        default_factory=lambda: _get("MARKET_DATA_SOURCE", default="auto").lower()
    )
    instant_resolve: bool = field(
        default_factory=lambda: _get_bool("INSTANT_RESOLVE", False)
    )

    # --- Logging ---
    log_dir: str = field(default_factory=lambda: _get("LOG_DIR", default="logs"))
    verbose: bool = field(default_factory=lambda: _get_bool("VERBOSE", False))

    @property
    def ai_enabled(self) -> bool:
        return bool(self.zen_api_key) and self.ai_decision_mode != "tech"

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.telegram_bot_token) and bool(self.telegram_chat_id)

    def public_summary(self) -> dict:
        """Config values safe to print/forward (no secrets)."""
        return {
            "mode": self.mode,
            "assets": self.assets,
            "interval": self.interval,
            "trades_per_session": self.trades_per_session,
            "trade_amount": self.trade_amount,
            "expiry_seconds": self.expiry_seconds,
            "payout_pct": self.payout_pct,
            "ai_enabled": self.ai_enabled,
            "ai_mode": self.ai_decision_mode,
            "zen_models": self.zen_models if self.ai_enabled else [],
            "market_data_source": self.market_data_source,
            "instant_resolve": self.instant_resolve,
            "telegram_enabled": self.telegram_enabled,
        }

"""ExpertOption connector — EXPERIMENTAL, disabled by default.

⚠️  IMPORTANT, READ BEFORE ENABLING ⚠️

1. ExpertOption provides **no official public API** for automated trading.
2. Their Terms of Service **prohibit bots/automated trading**; using one
   can get your account permanently blocked and the balance forfeited.
3. Community connectors piggy-back on the private web-socket protocol
   using your browser session cookie (`ssid`). That protocol is private,
   undocumented, and changes without notice — so this connector is a
   best-effort skeleton, not a guarantee.

This module therefore refuses to do anything unless BOTH:
  - EXPERTOPTION_ENABLED=true
  - EXPERTOPTION_SSID=<your session cookie>

are set, and even then it only raises a clear error until you plug in a
working web-socket implementation. The recommended, zero-risk setup is
the default PaperExchange: identical trading logic, identical Telegram
reporting, zero chance of losing real money or your account.
"""

from __future__ import annotations

import os

from ..logger import get_logger
from .base import BaseExchange, OrderResult

log = get_logger()


class ExpertOptionExchange(BaseExchange):
    name = "expertoption"

    def __init__(self, starting_balance: float = 1000.0):
        self.enabled = os.environ.get("EXPERTOPTION_ENABLED", "").lower() in (
            "1",
            "true",
            "yes",
        )
        self.ssid = os.environ.get("EXPERTOPTION_SSID", "")
        self._balance = starting_balance

    def _guard(self) -> None:
        if not self.enabled:
            raise RuntimeError(
                "ExpertOption connector is DISABLED. Set EXPERTOPTION_ENABLED=true "
                "and EXPERTOPTION_SSID=<session cookie> to enable — but note that "
                "automation violates ExpertOption ToS and risks a ban. The paper "
                "exchange is the recommended default."
            )
        if not self.ssid:
            raise RuntimeError("EXPERTOPTION_ENABLED=true but EXPERTOPTION_SSID is empty.")
        raise NotImplementedError(
            "No official ExpertOption API exists. A private websocket connector "
            "must be implemented and maintained at your own risk. See module "
            "docstring for details."
        )

    def balance(self) -> float:
        return self._balance

    def trade(
        self,
        symbol: str,
        direction: str,
        amount: float,
        expiry_seconds: int,
        payout_pct: float,
    ) -> OrderResult:
        self._guard()
        raise NotImplementedError  # unreachable; keeps the interface honest

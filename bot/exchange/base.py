"""Exchange connector interface.

All connectors (paper / real) implement this contract so strategies
and the session engine never care where orders actually go.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field


@dataclass
class OrderResult:
    order_id: str
    symbol: str
    direction: str  # CALL | PUT
    amount: float
    entry_price: float
    exit_price: float
    payout_pct: float
    placed_at: float
    resolved_at: float
    status: str  # WIN | LOSS | DRAW | ERROR
    profit: float  # signed, in account currency
    meta: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "order_id": self.order_id,
            "symbol": self.symbol,
            "direction": self.direction,
            "amount": self.amount,
            "entry_price": self.entry_price,
            "exit_price": self.exit_price,
            "payout_pct": self.payout_pct,
            "placed_at": self.placed_at,
            "resolved_at": self.resolved_at,
            "status": self.status,
            "profit": self.profit,
            "meta": self.meta,
        }


class BaseExchange:
    """Fixed-expiry binary-style exchange interface."""

    name = "base"

    def balance(self) -> float:
        raise NotImplementedError

    def trade(
        self,
        symbol: str,
        direction: str,
        amount: float,
        expiry_seconds: int,
        payout_pct: float,
    ) -> OrderResult:
        """Place a CALL/PUT order and block until expiry resolves it."""
        raise NotImplementedError

    @staticmethod
    def _order_id() -> str:
        return uuid.uuid4().hex[:12].upper()

    @staticmethod
    def _now() -> float:
        return time.time()

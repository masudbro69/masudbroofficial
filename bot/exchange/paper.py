"""Paper (simulated) broker — the safe default.

Resolves fixed-expiry CALL/PUT trades against the market feed:
- Live feed: entry price now, wait real time until expiry, exit price then.
- Simulated feed + instant_resolve: the feed advances its own price
  path by the expiry and returns the future price immediately
  (used for quick tests/CI).

Accounting mirrors a real binary broker: risk `amount` per trade,
win pays `amount * payout_pct`.
"""

from __future__ import annotations

import time

from ..logger import get_logger
from ..market_data import SimulatedFeed
from .base import BaseExchange, OrderResult

log = get_logger()


class PaperExchange(BaseExchange):
    name = "paper"

    def __init__(self, feed, starting_balance: float = 1000.0, instant_resolve: bool = False):
        self.feed = feed
        self._balance = starting_balance
        self.instant = instant_resolve and isinstance(feed, SimulatedFeed)
        if instant_resolve and not self.instant:
            log.warning("instant_resolve requested but feed is live — using real-time waits.")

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
        if amount <= 0 or amount > self._balance:
            return OrderResult(
                order_id=self._order_id(),
                symbol=symbol,
                direction=direction,
                amount=amount,
                entry_price=0.0,
                exit_price=0.0,
                payout_pct=payout_pct,
                placed_at=self._now(),
                resolved_at=self._now(),
                status="ERROR",
                profit=0.0,
                meta={"error": f"invalid amount {amount} (balance {self._balance:.2f})"},
            )

        direction = direction.upper()
        self._balance -= amount  # stake locked
        placed = self._now()
        entry = float(self.feed.latest_price(symbol))
        log.info("PAPER %s %s $%.2f @ %.6f (expiry %ss)", direction, symbol, amount, entry, expiry_seconds)

        if self.instant:
            exit_price = float(self.feed.simulate_forward(symbol, expiry_seconds))
        else:
            deadline = placed + max(1, expiry_seconds)
            while True:
                remaining = deadline - time.time()
                if remaining <= 0:
                    break
                time.sleep(min(1.0, remaining))
            exit_price = float(self.feed.latest_price(symbol))

        if exit_price > entry:
            outcome = "WIN" if direction == "CALL" else ("LOSS" if direction == "PUT" else "DRAW")
        elif exit_price < entry:
            outcome = "WIN" if direction == "PUT" else ("LOSS" if direction == "CALL" else "DRAW")
        else:
            outcome = "DRAW"

        if outcome == "WIN":
            profit = amount * payout_pct
            self._balance += amount + profit
        elif outcome == "LOSS":
            profit = -amount
        else:
            profit = 0.0
            self._balance += amount  # refund stake

        return OrderResult(
            order_id=self._order_id(),
            symbol=symbol,
            direction=direction,
            amount=amount,
            entry_price=entry,
            exit_price=exit_price,
            payout_pct=payout_pct,
            placed_at=placed,
            resolved_at=self._now(),
            status=outcome,
            profit=round(profit, 8),
            meta={"exchange": self.name, "feed": getattr(self.feed, "name", "?")},
        )

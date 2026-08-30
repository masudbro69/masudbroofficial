"""CLI entry point.

    python -m bot.main                       # paper session, live data if reachable
    python -m bot.main --quick-test          # simulated feed, instant resolve
    python -m bot.main --trades 10 --amount 5 --expiry 60
    python -m bot.main --assets BTCUSDT,SOLUSDT --interval 1m
    python -m bot.main --no-telegram         # console only

Secrets are read from the environment (see .env.example / README).
"""

from __future__ import annotations

import argparse
import sys

from .ai_analyst import ZenAnalyst
from .config import Config
from .exchange.expertoption import ExpertOptionExchange
from .exchange.paper import PaperExchange
from .logger import setup_logging
from .market_data import get_feed
from .session import TradingSession
from .telegram_client import TelegramClient


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="masudbro-ai-trading-bot",
        description="AI-assisted binary-style trading bot with Telegram reporting.",
    )
    p.add_argument("--mode", choices=["paper", "expertoption"], help="Trading mode (default: env BOT_MODE or 'paper')")
    p.add_argument("--assets", help="Comma-separated pairs, e.g. BTCUSDT,ETHUSDT")
    p.add_argument("--interval", help="Candle interval, e.g. 1m, 5m")
    p.add_argument("--trades", type=int, help="Trades per session")
    p.add_argument("--amount", type=float, help="Stake per trade")
    p.add_argument("--expiry", type=int, help="Expiry in seconds")
    p.add_argument("--payout", type=float, help="Payout fraction, e.g. 0.92")
    p.add_argument("--balance", type=float, help="Paper starting balance")
    p.add_argument("--ai-mode", choices=["ai", "both", "tech"], help="Decision mode")
    p.add_argument("--data", choices=["auto", "binance", "simulated"], help="Market data source")
    p.add_argument("--quick-test", action="store_true", help="Simulated feed + instant resolution (CI smoke test)")
    p.add_argument("--no-telegram", action="store_true", help="Disable Telegram notifications")
    p.add_argument("--no-ai", action="store_true", help="Disable the AI analyst (technical strategy only)")
    p.add_argument("--verbose", action="store_true", help="Debug logging")
    return p.parse_args(argv)


def build_config(args: argparse.Namespace) -> Config:
    cfg = Config()
    if args.mode:
        cfg.mode = args.mode
    if args.assets:
        cfg.assets = [a.strip().upper() for a in args.assets.split(",") if a.strip()]
    if args.interval:
        cfg.interval = args.interval
    if args.trades:
        cfg.trades_per_session = args.trades
    if args.amount is not None:
        cfg.trade_amount = args.amount
    if args.expiry:
        cfg.expiry_seconds = args.expiry
    if args.payout is not None:
        cfg.payout_pct = args.payout
    if args.balance is not None:
        cfg.starting_balance = args.balance
    if args.ai_mode:
        cfg.ai_decision_mode = args.ai_mode
    if args.data:
        cfg.market_data_source = args.data
    if args.verbose:
        cfg.verbose = True
    if args.quick_test:
        cfg.market_data_source = "simulated"
        cfg.instant_resolve = True
        cfg.signal_cooldown_seconds = 0
    if args.no_ai:
        cfg.zen_api_key = ""
    return cfg


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    cfg = build_config(args)
    log = setup_logging(cfg.log_dir, cfg.verbose)

    no_telegram = args.no_telegram
    telegram = TelegramClient(
        cfg.telegram_bot_token,
        cfg.telegram_chat_id,
        enabled=(not no_telegram and cfg.telegram_enabled),
    )
    if not no_telegram and not cfg.telegram_enabled:
        log.warning(
            "Telegram not configured (TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID missing)."
        )

    analyst = None
    if cfg.ai_enabled:
        analyst = ZenAnalyst(
            api_key=cfg.zen_api_key,
            base_url=cfg.zen_base_url.rstrip("/"),
            models=cfg.zen_models,
        )
        log.info("AI analyst ready (models: %s)", ", ".join(cfg.zen_models))
    else:
        log.info("AI analyst disabled — technical strategy only.")

    feed = get_feed(cfg.market_data_source)

    if cfg.mode == "expertoption":
        exchange = ExpertOptionExchange(starting_balance=cfg.starting_balance)
    else:
        exchange = PaperExchange(
            feed,
            starting_balance=cfg.starting_balance,
            instant_resolve=cfg.instant_resolve,
        )

    session = TradingSession(cfg, feed, exchange, telegram, analyst)
    stats = session.run()

    decided = stats.wins + stats.losses
    print("\n================ SESSION RESULT ================")
    print(f"Trades: {stats.trades} | Wins: {stats.wins} | Losses: {stats.losses} "
          f"| Draws: {stats.draws} | Skips: {stats.skips}")
    print(f"Win rate: {stats.win_rate:.1f}% ({decided} decided trades)")
    print(f"Net P/L: {stats.net_profit:+.2f} | Balance: "
          f"{stats.start_balance:.2f} -> {stats.end_balance:.2f}")
    print(f"Stopped by: {stats.stopped_by}")
    print("================================================\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

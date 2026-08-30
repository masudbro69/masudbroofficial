"""Telegram notifications via the plain Bot API (no extra deps).

Sends session-start, signal, result, summary and error messages to the
configured chat. Fails soft (logs a warning) so a Telegram outage can
never crash the trading engine.
"""

from __future__ import annotations

import html
import time

import requests

from .logger import get_logger

log = get_logger()

MAX_LEN = 4000  # keep under Telegram's 4096-char limit with headroom


class TelegramClient:
    def __init__(self, bot_token: str, chat_id: str, enabled: bool = True):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.enabled = enabled and bool(bot_token) and bool(chat_id)
        self._base = f"https://api.telegram.org/bot{bot_token}" if bot_token else ""

    # ---------- low level ----------
    def send(self, text: str, disable_notification: bool = False) -> bool:
        """Send (possibly chunked) HTML text. Returns True on full success."""
        if not self.enabled:
            log.debug("Telegram disabled — message suppressed.")
            return False
        ok = True
        for chunk in _chunk(text):
            ok = self._send_chunk(chunk, disable_notification) and ok
        return ok

    def _send_chunk(self, text: str, disable_notification: bool) -> bool:
        for attempt in range(3):
            try:
                r = requests.post(
                    f"{self._base}/sendMessage",
                    json={
                        "chat_id": self.chat_id,
                        "text": text,
                        "parse_mode": "HTML",
                        "disable_web_page_preview": True,
                        "disable_notification": disable_notification,
                    },
                    timeout=15,
                )
                if r.status_code == 400:  # fall back to plain text
                    r = requests.post(
                        f"{self._base}/sendMessage",
                        json={
                            "chat_id": self.chat_id,
                            "text": _strip_html(text),
                            "disable_notification": disable_notification,
                        },
                        timeout=15,
                    )
                r.raise_for_status()
                return True
            except Exception as e:  # noqa: BLE001 - must never crash engine
                log.warning("Telegram send failed (attempt %d): %s", attempt + 1, e)
                time.sleep(2 * (attempt + 1))
        return False

    # ---------- message builders ----------
    def notify_session_start(self, cfg_summary: dict, feed_name: str) -> None:
        self.send(
            "🚀 <b>AI Trading Bot — session started</b>\n"
            f"• Mode: <b>{cfg_summary['mode'].upper()}</b> (paper = no real money)\n"
            f"• Assets: {', '.join(cfg_summary['assets'])}\n"
            f"• Trades planned: {cfg_summary['trades_per_session']} × "
            f"${cfg_summary['trade_amount']:.2f} / {cfg_summary['expiry_seconds']}s @ "
            f"{int(cfg_summary['payout_pct'] * 100)}% payout\n"
            f"• AI: {'🧠 ON (' + cfg_summary['ai_mode'] + ')' if cfg_summary['ai_enabled'] else '⚙️ OFF — technical strategy'}\n"
            f"• Market data: {feed_name}\n"
            f"• Time: {time.strftime('%Y-%m-%d %H:%M:%S UTC', time.gmtime())}"
        )

    def notify_signal(self, n: int, total: int, verdict: dict) -> None:
        icons = {"CALL": "🟢📈", "PUT": "🔴📉", "SKIP": "⏸️"}
        icon = icons.get(verdict["action"], "❔")
        ai_line = ""
        if verdict.get("ai"):
            ai_line = (
                f"\nAI ({html.escape(str(verdict['ai']['model']))}): "
                f"{verdict['ai']['action']} {verdict['ai']['confidence']:.0%}"
            )
        self.send(
            f"{icon} <b>Signal {n}/{total}: {verdict['action']}</b> "
            f"({verdict['confidence']:.0%})\n"
            f"Reason: {html.escape(verdict['reason'])}{ai_line}",
            disable_notification=(verdict["action"] == "SKIP"),
        )

    def notify_result(self, result: dict, balance: float) -> None:
        icons = {"WIN": "✅", "LOSS": "❌", "DRAW": "➖", "ERROR": "⚠️"}
        icon = icons.get(result["status"], "❔")
        pnl = result["profit"]
        pnl_txt = f"+${pnl:.2f}" if pnl > 0 else (f"-${abs(pnl):.2f}" if pnl < 0 else "$0.00")
        self.send(
            f"{icon} <b>{result['symbol']} {result['direction']} → {result['status']}</b>\n"
            f"Entry {result['entry_price']:.6f} → Exit {result['exit_price']:.6f}\n"
            f"P/L: <b>{pnl_txt}</b> | Balance: <b>${balance:.2f}</b>"
        )

    def notify_summary(self, stats: dict) -> None:
        pnl = stats["net_profit"]
        pnl_txt = f"+${pnl:.2f}" if pnl >= 0 else f"-${abs(pnl):.2f}"
        emoji = "🏆" if pnl > 0 else ("⚖️" if pnl == 0 else "📉")
        ai_line = ""
        if stats.get("ai_calls"):
            ai_line = (
                f"\n• AI calls: {stats['ai_calls']} "
                f"({stats['ai_successes']} ok, model: {html.escape(stats.get('ai_model') or '?')})"
            )
        self.send(
            f"{emoji} <b>Session summary</b>\n"
            f"• Trades: {stats['trades']} "
            f"(✅{stats['wins']} ❌{stats['losses']} ➖{stats['draws']} ⏸️{stats['skips']} skip)\n"
            f"• Win rate: <b>{stats['win_rate']:.1f}%</b>\n"
            f"• Net P/L: <b>{pnl_txt}</b>\n"
            f"• Balance: ${stats['start_balance']:.2f} → <b>${stats['end_balance']:.2f}</b>\n"
            f"• Market data: {stats['feed']}{ai_line}\n"
            f"• Stopped by: {stats['stopped_by']}\n"
            f"• Duration: {stats['duration_s']:.0f}s"
        )

    def notify_error(self, message: str) -> None:
        self.send(f"⚠️ <b>Bot error</b>\n<code>{html.escape(message[:1500])}</code>")


def _chunk(text: str) -> list[str]:
    if len(text) <= MAX_LEN:
        return [text]
    chunks, current = [], ""
    for line in text.split("\n"):
        if len(current) + len(line) + 1 > MAX_LEN:
            chunks.append(current)
            current = line
        else:
            current = f"{current}\n{line}" if current else line
    if current:
        chunks.append(current)
    return chunks


def _strip_html(text: str) -> str:
    import re

    return re.sub(r"<[^>]+>", "", text)

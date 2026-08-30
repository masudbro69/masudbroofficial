# 🤖 Masud Bro — AI Trading Bot

Professional **AI-assisted fixed-expiry (binary-style) trading bot** that runs
**live on GitHub Actions** and reports every signal, result and session summary
to your **Telegram**.

- 🧠 **AI analyst** powered by [OpenCode Zen](https://opencode.ai/zen) **free models**
  (`big-pickle`, `deepseek-v4-flash-free`, `minimax-m3-free`, `qwen3.6-plus-free`, …)
  with automatic failover between models — fully OpenAI-compatible API.
- 📊 **Technical confluence strategy** (RSI, EMA 9/21, MACD, Bollinger Bands,
  momentum) as a built-in fallback — the bot works **100% free even without an
  AI key**.
- 📈 **Live market data** from Binance's public, key-less k-lines API
  (same crypto price action binary brokers quote), with an offline simulated
  feed for testing.
- 🛡️ **Risk guards**: consecutive-loss stop, account stop-loss %, session time
  budget, per-signal cooldown.
- 💬 **Telegram reporting**: session start → every signal → every result →
  final summary (win rate, P/L, balance), plus error alerts.
- 🧾 **Logs** saved as JSON + NDJSON history and uploaded as GitHub artifacts.

> ⚠️ **Default mode is PAPER trading** — identical logic, zero real money at
> risk. See the [disclaimer](#%EF%B8%8F-disclaimer--risk-warning) before doing
> anything else.

---

## 🏗️ Architecture

```
┌────────────────────────────────────────────────────────────┐
│                    GitHub Actions (cron/30min)             │
│  ┌────────────┐   ┌──────────────┐   ┌──────────────────┐  │
│  │ Market data │ → │  Strategy    │ → │  Paper Exchange  │  │
│  │ Binance API │   │  engine      │   │  (simulated      │  │
│  │ (+simulated)│   │              │   │   broker)        │  │
│  └────────────┘   │ 1. AI analyst│   └────────┬─────────┘  │
│                   │   OpenCode   │            │            │
│                   │   Zen (free) │            ▼            │
│                   │ 2. Technical │   ┌──────────────────┐  │
│                   │   confluence │ → │  Telegram Bot    │  │
│                   │   fallback   │   │  signals/results │  │
│                   └──────────────┘   │  /summary/logs   │  │
│                                      └──────────────────┘  │
└────────────────────────────────────────────────────────────┘
```

```
bot/
├── main.py                 # CLI entry point
├── config.py               # 12-factor env config (no secrets in code)
├── logger.py               # console + file logging
├── market_data.py          # Binance live k-lines + simulated feed
├── indicators.py           # RSI / EMA / MACD / Bollinger (pure Python)
├── ai_analyst.py           # OpenCode Zen client, free-model failover chain
├── strategy.py             # snapshot builder, technical verdict, AI combiner
├── session.py              # session engine + risk guards + stats
├── telegram_client.py      # Bot API client (chunking, retries, templates)
└── exchange/
    ├── base.py             # exchange interface
    ├── paper.py            # simulated broker (DEFAULT, safe)
    └── expertoption.py     # EXPERIMENTAL stub (disabled, see file docstring)
tests/test_bot.py           # offline test-suite (6 tests)
deploy/ai-trading-bot.yml       # workflow template (install: setup step 3)
```

**Decision pipeline per trade:**

```
candles → indicators → snapshot ─┬─► OpenCode Zen AI verdict (JSON)
                                 │      CALL / PUT / SKIP + confidence
                                 └─► Technical confluence verdict
                                            │
                 AI_DECISION_MODE ──────────┤
                   ai   → AI primary, technical fallback
                   both → trade only when AI and technical agree
                   tech → technical only (no AI key needed)
                                            ▼
                              CALL/PUT → execute → report
                              SKIP     → report quietly
```

---

## 🚀 Go live on GitHub (5 minutes)

### 1. Add Repository Secrets

`Settings → Secrets and variables → Actions → New repository secret`:

| Secret | Required | Value |
| --- | --- | --- |
| `TELEGRAM_BOT_TOKEN` | ✅ | Token from [@BotFather](https://t.me/BotFather) |
| `TELEGRAM_CHAT_ID` | ✅ | Your Telegram user/chat id (from [@userinfobot](https://t.me/userinfobot)) |
| `OPENCODE_ZEN_API_KEY` | ⭐ recommended | Free key from [opencode.ai/auth](https://opencode.ai/auth) — free models cost $0 |

> 💡 Without `OPENCODE_ZEN_API_KEY` the bot still runs fully — it just uses the
> built-in technical strategy instead of AI verdicts.
>
> 📱 **Important:** open your bot in Telegram and press **Start** once,
> otherwise Telegram refuses to deliver its messages.

### 2. (Optional) tune via Repository Variables

Same page → **Variables** tab. Everything has a sane default:

`ASSETS` (default `BTCUSDT,ETHUSDT,BNBUSDT`) · `INTERVAL` (`1m`) ·
`TRADES_PER_SESSION` (`5`) · `TRADE_AMOUNT` (`1.0`) · `EXPIRY_SECONDS` (`60`) ·
`PAYOUT_PCT` (`0.92`) · `STARTING_BALANCE` (`1000.0`) · `AI_DECISION_MODE` (`ai`) ·
`MAX_CONSECUTIVE_LOSSES` (`3`) · `STOP_LOSS_PCT` (`10.0`) · `SESSION_MINUTES` (`18`) ·
`MARKET_DATA_SOURCE` (`auto`) · `OPENCODE_ZEN_MODELS` (free-model failover chain)

### 3. Install the workflow (one-time, 1 minute)

The ready-made workflow ships at **`deploy/ai-trading-bot.yml`**. GitHub only
allows workflow files to be added by a human (not by automation), so:

1. Open your repo → **Add file → Create new file**
2. File name: `.github/workflows/ai-trading-bot.yml`
3. Paste the full contents of **`deploy/ai-trading-bot.yml`** → **Commit changes**
   (commit straight to `main` (or your default branch)). GitHub shows a
   "Workflows need permission" banner — approve it.

Once the file exists on your default branch it runs:

- ⏰ **Automatically** every 30 minutes (edit the `cron:` line to change), and
- ▶️ **Manually** any time: `Actions → AI Trading Bot → Run workflow`
  (optional inputs: trades, stake, expiry, AI mode, quick smoke test).

---

## 💻 Run locally

```bash
pip install -r requirements.txt
cp .env.example .env            # fill in your keys (never commit .env!)

python -m bot.main              # paper session on live Binance data
python -m bot.main --trades 10 --amount 5 --expiry 60 --ai-mode both
python -m bot.main --quick-test # simulated market, instant resolve (CI smoke test)
python -m bot.main --no-ai      # technical strategy only
python -m bot.main --no-telegram

python tests/test_bot.py        # offline test-suite
```

---

## 💬 What you get on Telegram

| Event | Example |
| --- | --- |
| 🚀 Session start | mode, assets, stake, AI on/off, data source |
| 🟢/🔴 Signal | asset, CALL/PUT, confidence %, AI + reasons |
| ✅/❌ Result | entry → exit price, P/L, running balance |
| 📊 Summary | trades, win rate, net P/L, balance change, AI model used |
| ⚠️ Alerts | risk-guard stops, workflow failures |

---

## ⚠️ Disclaimer & risk warning

- **Binary-options style trading is extremely high risk.** Most retail traders
  lose money. This bot is an **educational software project**, not financial
  advice, and **no strategy or AI can guarantee profit**.
- **Default and recommended mode is PAPER trading** on a simulated broker —
  no real money is ever touched unless you deliberately wire up a real
  connector.
- **ExpertOption has no official API and its Terms of Service prohibit
  automated trading.** Connecting a bot there risks a **permanent account ban
  and loss of funds**. The experimental connector stub
  (`bot/exchange/expertoption.py`) is disabled by default for this reason.
- Keep your tokens secret. Never commit `.env`. If a token is ever exposed
  publicly, revoke it immediately (BotFather → `/revoke`) and set a new one.

---

## 📃 License

MIT — use at your own risk.

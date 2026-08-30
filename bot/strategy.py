"""Trading logic.

1. build_snapshot(): condenses candles + indicators into a dict that is
   sent to the AI analyst and used by the technical fallback.
2. technical_verdict(): transparent multi-indicator confluence scoring.
   This is the fallback when no AI key is configured (or all AI models
   fail), so the bot stays fully functional 100% free.
3. decide(): combines AI and technical verdicts per AI_DECISION_MODE.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .ai_analyst import AIVerdict, ZenAnalyst
from .indicators import bollinger, ema, latest, macd, momentum, rsi
from .logger import get_logger
from .market_data import Candle

log = get_logger()


@dataclass
class Verdict:
    action: str  # CALL | PUT | SKIP
    confidence: float
    reason: str
    source: str  # "ai" | "tech" | "ai+tech"
    ai: AIVerdict | None = None
    tech: "Verdict | None" = None
    votes: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "action": self.action,
            "confidence": round(self.confidence, 3),
            "reason": self.reason,
            "source": self.source,
            "ai": self.ai.as_dict() if self.ai else None,
            "votes": self.votes,
        }


def build_snapshot(
    symbol: str,
    candles: list[Candle],
    expiry_seconds: int,
    interval: str,
    history_stats: dict | None = None,
    candle_count: int = 20,
) -> dict:
    closes = [c.close for c in candles]
    rsi_s = rsi(closes, 14)
    ema_fast = ema(closes, 9)
    ema_slow = ema(closes, 21)
    macd_line, sig_line, hist = macd(closes)
    mid, upper, lower = bollinger(closes, 20, 2.0)

    snap = {
        "symbol": symbol,
        "interval": interval,
        "expiry_seconds": expiry_seconds,
        "last_close": closes[-1],
        "candles": [c.as_dict() for c in candles[-candle_count:]],
        "indicators": {
            "rsi14": _r(latest(rsi_s)),
            "ema9": _r(latest(ema_fast)),
            "ema21": _r(latest(ema_slow)),
            "macd": _r(latest(macd_line)),
            "macd_signal": _r(latest(sig_line)),
            "macd_hist": _r(latest(hist)),
            "bb_mid": _r(latest(mid)),
            "bb_upper": _r(latest(upper)),
            "bb_lower": _r(latest(lower)),
            "momentum3": momentum(closes, 3),
        },
    }
    if history_stats:
        snap["recent_performance"] = history_stats
    return snap


def _r(v, ndigits: int = 6):
    return round(v, ndigits) if isinstance(v, float) else v


def technical_verdict(snapshot: dict) -> Verdict:
    """Confluence scoring → CALL / PUT / SKIP with confidence."""
    ind = snapshot["indicators"]
    close = float(snapshot["last_close"])
    score = 0.0
    reasons: list[str] = []
    votes: dict[str, float] = {}

    r = ind.get("rsi14")
    if r is not None:
        if r <= 30:
            score += 1.5
            votes["rsi"] = 1.5
            reasons.append(f"RSI {r:.0f} oversold")
        elif r >= 70:
            score -= 1.5
            votes["rsi"] = -1.5
            reasons.append(f"RSI {r:.0f} overbought")

    e9, e21 = ind.get("ema9"), ind.get("ema21")
    if e9 is not None and e21 is not None and close:
        spread = (e9 - e21) / close
        if spread > 0.0002:
            score += 1.0
            votes["ema"] = 1.0
            reasons.append("EMA9 above EMA21 (uptrend)")
        elif spread < -0.0002:
            score -= 1.0
            votes["ema"] = -1.0
            reasons.append("EMA9 below EMA21 (downtrend)")

    h = ind.get("macd_hist")
    if h is not None:
        if h > 0:
            score += 1.0
            votes["macd"] = 1.0
            reasons.append("MACD histogram positive")
        elif h < 0:
            score -= 1.0
            votes["macd"] = -1.0
            reasons.append("MACD histogram negative")

    bu, bl = ind.get("bb_upper"), ind.get("bb_lower")
    if bu is not None and bl is not None:
        if close <= bl:
            score += 1.25
            votes["bb"] = 1.25
            reasons.append("Price at lower Bollinger band")
        elif close >= bu:
            score -= 1.25
            votes["bb"] = -1.25
            reasons.append("Price at upper Bollinger band")

    m = ind.get("momentum3", 0.0)
    if m >= 2:
        score += 0.75
        votes["momentum"] = 0.75
        reasons.append("Short-term momentum up")
    elif m <= -2:
        score -= 0.75
        votes["momentum"] = -0.75
        reasons.append("Short-term momentum down")

    threshold = 2.0
    if score >= threshold:
        action = "CALL"
    elif score <= -threshold:
        action = "PUT"
    else:
        action = "SKIP"
    confidence = min(1.0, abs(score) / 4.0)
    return Verdict(
        action=action,
        confidence=confidence,
        reason="; ".join(reasons) if reasons else "No confluence",
        source="tech",
        votes=votes,
    )


def decide(
    snapshot: dict,
    ai: ZenAnalyst | None,
    ai_mode: str = "ai",
    ai_min_confidence: float = 0.55,
) -> Verdict:
    """Combine AI + technical verdicts.

    ai_mode:
      - "ai":   AI primary; technical if AI unavailable/unsure.
      - "both": trade only when AI and technical agree.
      - "tech": technical only.
    """
    tech = technical_verdict(snapshot)

    ai_verdict: AIVerdict | None = None
    if ai is not None and ai_mode != "tech":
        ai_verdict = ai.analyze(snapshot)

    if ai_mode == "tech" or ai is None:
        tech.ai = None
        return tech

    if ai_verdict is None:
        tech.source = "tech"
        return tech

    if ai_mode == "both":
        if ai_verdict.action in ("CALL", "PUT") and tech.action == ai_verdict.action:
            return Verdict(
                action=ai_verdict.action,
                confidence=(ai_verdict.confidence + tech.confidence) / 2,
                reason=f"AI+Tech agree: {ai_verdict.reason}",
                source="ai+tech",
                ai=ai_verdict,
                tech=tech,
            )
        return Verdict(
            action="SKIP",
            confidence=0.0,
            reason=f"No agreement (AI={ai_verdict.action}, Tech={tech.action})",
            source="ai+tech",
            ai=ai_verdict,
            tech=tech,
        )

    # default "ai": AI primary
    if ai_verdict.action in ("CALL", "PUT") and ai_verdict.confidence >= ai_min_confidence:
        return Verdict(
            action=ai_verdict.action,
            confidence=ai_verdict.confidence,
            reason=ai_verdict.reason,
            source="ai",
            ai=ai_verdict,
            tech=tech,
        )
    if tech.action in ("CALL", "PUT") and tech.confidence >= 0.5:
        log.info("AI was unsure (%s %.2f) — using technical verdict.", ai_verdict.action, ai_verdict.confidence)
        tech.ai = ai_verdict
        tech.source = "tech"
        return tech
    return Verdict(
        action="SKIP",
        confidence=ai_verdict.confidence,
        reason=f"AI skipped/unsure: {ai_verdict.reason}",
        source="ai",
        ai=ai_verdict,
        tech=tech,
    )

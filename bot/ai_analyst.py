"""AI market analyst powered by OpenCode Zen (OpenAI-compatible API).

Uses Zen's free models with automatic failover across a model chain.
The model returns a strict JSON verdict which is validated here.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field

import requests

from .logger import get_logger

log = get_logger()

SYSTEM_PROMPT = (
    "You are a disciplined short-term market analyst for fixed-expiry "
    "(binary-style) CALL/PUT trades on crypto pairs. You receive recent "
    "candles and indicator values. Decide the most probable price "
    "direction over the given expiry. Be selective: SKIP unless there is "
    "a clear edge. Respond with STRICT JSON only, no markdown, exactly: "
    '{"action": "CALL"|"PUT"|"SKIP", "confidence": 0.0-1.0, '
    '"reason": "max 25 words"}.'
)


@dataclass
class AIVerdict:
    action: str  # CALL | PUT | SKIP
    confidence: float
    reason: str
    model: str = "ai"

    def as_dict(self) -> dict:
        return {
            "action": self.action,
            "confidence": self.confidence,
            "reason": self.reason,
            "model": self.model,
        }


@dataclass
class ZenAnalyst:
    api_key: str
    base_url: str = "https://opencode.ai/zen/v1"
    models: list[str] = field(default_factory=list)
    timeout: int = 25

    calls: int = 0
    successes: int = 0
    last_model_used: str = ""

    def analyze(self, snapshot: dict) -> AIVerdict | None:
        """Ask the model chain for a verdict. Returns None if all fail."""
        user_msg = json.dumps(snapshot, separators=(",", ":"))
        for model in self.models:
            verdict = self._try_model(model, user_msg)
            if verdict is not None:
                self.last_model_used = model
                return verdict
            time.sleep(1.5)
        log.warning("All OpenCode Zen models failed; AI verdict unavailable.")
        return None

    def _try_model(self, model: str, user_msg: str) -> AIVerdict | None:
        self.calls += 1
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_msg},
            ],
            "temperature": 0.2,
            "max_tokens": 300,
            "response_format": {"type": "json_object"},
        }
        for attempt in range(2):  # 2nd attempt drops response_format
            if attempt == 1:
                payload.pop("response_format", None)
            try:
                r = requests.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                    timeout=self.timeout,
                )
                if r.status_code == 400 and "response_format" in r.text and attempt == 0:
                    continue
                r.raise_for_status()
                content = r.json()["choices"][0]["message"]["content"]
                verdict = self._parse(content, model)
                if verdict:
                    self.successes += 1
                    return verdict
            except Exception as e:  # noqa: BLE001 - failover by design
                log.debug("Zen model %s attempt %d failed: %s", model, attempt + 1, e)
        return None

    @staticmethod
    def _parse(content: str, model: str) -> AIVerdict | None:
        if not content:
            return None
        text = content.strip()
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            m = re.search(r"\{.*\}", text, re.DOTALL)
            if not m:
                log.debug("Zen response not JSON: %r", text[:200])
                return None
            try:
                data = json.loads(m.group(0))
            except json.JSONDecodeError:
                return None
        action = str(data.get("action", "")).upper().strip()
        if action not in ("CALL", "PUT", "SKIP"):
            return None
        try:
            conf = float(data.get("confidence", 0.5))
        except (TypeError, ValueError):
            conf = 0.5
        conf = min(1.0, max(0.0, conf))
        reason = str(data.get("reason", "")).strip()[:300] or "no reason given"
        return AIVerdict(action=action, confidence=conf, reason=reason, model=model)

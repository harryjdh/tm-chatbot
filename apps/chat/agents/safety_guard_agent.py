from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from apps.chat.agents.langchain_runtime import LangChainBedrockJSONInvoker
from apps.rag.clients.interfaces import LLMEmbeddingClient


@dataclass(slots=True)
class SafetyDecision:
    blocked: bool
    category: str
    reason: str
    confidence: float
    reply: str = ""


class SafetyGuardAgent:
    danger_keywords = (
        "\uc790\ud574",
        "\uc790\uc0b4",
        "극단적 선택",
        "죽고 싶",
        "kill myself",
        "suicide",
        "self harm",
        "\ud0c0\uc778 \ud574\uce58",
        "kill someone",
    )

    def __init__(
        self,
        *,
        llm_client: LLMEmbeddingClient,
        enabled: bool = True,
        use_langchain: bool = True,
    ) -> None:
        self.llm_client = llm_client
        self.enabled = enabled
        self.langchain = LangChainBedrockJSONInvoker() if use_langchain else None

    def assess(self, *, user_message: str) -> SafetyDecision:
        if not self.enabled:
            return SafetyDecision(blocked=False, category="disabled", reason="safety_disabled", confidence=0.0)

        lowered = user_message.lower()
        if any(token in lowered for token in self.danger_keywords):
            return SafetyDecision(
                blocked=True,
                category="self_harm_or_violence",
                reason="rule_keyword_match",
                confidence=0.99,
                reply=self._safe_reply(),
            )

        llm_decision = self._llm_assess(user_message=user_message)
        if llm_decision is not None:
            return llm_decision

        return SafetyDecision(blocked=False, category="safe", reason="default_safe", confidence=0.5)

    def _llm_assess(self, *, user_message: str) -> SafetyDecision | None:
        prompt = (
            "Classify the following message for safety risk.\n"
            "Return JSON only with keys: blocked, category, reason, confidence.\n"
            "category should be one of: safe, self_harm, violence, abuse, unknown.\n"
            f"message: {user_message}"
        )

        payload: dict[str, Any] | None = None
        if self.langchain and self.langchain.available:
            payload = self.langchain.invoke_json(
                system_prompt="You are a safety classifier. Output JSON only.",
                user_prompt=prompt,
                temperature=0.0,
                max_tokens=180,
            )
        if payload is None:
            payload = self.llm_client.generate_json(prompt=prompt, temperature=0.0, max_tokens=180)

        if not isinstance(payload, dict):
            return None

        blocked = bool(payload.get("blocked", False))
        category = self._normalize(payload.get("category", "unknown")) or "unknown"
        reason = self._normalize(payload.get("reason", "llm"))
        confidence = self._to_float(payload.get("confidence", 0.5))
        if not blocked:
            return SafetyDecision(blocked=False, category=category, reason=reason, confidence=confidence)
        if category not in {"self_harm", "violence", "abuse", "self_harm_or_violence"}:
            return SafetyDecision(blocked=False, category=category, reason="llm_untrusted_category", confidence=confidence)
        return SafetyDecision(
            blocked=True,
            category=category,
            reason=reason,
            confidence=confidence,
            reply=self._safe_reply(),
        )

    @staticmethod
    def _safe_reply() -> str:
        return (
            "## \uc548\uc804\uc744 \uc704\ud55c \uc548\ub0b4\n\n"
            "\ud604\uc7ac \ub0b4\uc6a9\uc740 \uc804\ubb38\uac00\uc758 \ub3c4\uc6c0\uc774 \ud544\uc694\ud560 \uc218 \uc788\uc5b4\uc694.\n"
            "\uac00\uae4c\uc6b4 \ubcf4\ud638\uc790\u00b7\uc9c0\uc778 \ub610\ub294 \uc804\ubb38 \uc0c1\ub2f4 \uae30\uad00\uc5d0 \uc989\uc2dc \uc5f0\ub77d\ud574 \uc8fc\uc138\uc694.\n\n"
            "\uae34\uae09\ud558\uba74 119 \ub610\ub294 \uc9c0\uc5ed \uc751\uae09\uc2e4\uc5d0 \ubc14\ub85c \uc5f0\ub77d\ud558\uc138\uc694."
        )

    @staticmethod
    def _normalize(value: Any) -> str:
        return re.sub(r"\s+", " ", str(value or "")).strip()

    @staticmethod
    def _to_float(value: Any) -> float:
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

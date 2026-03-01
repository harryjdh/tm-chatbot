from __future__ import annotations

import re
from typing import Any


class MockBedrockClient:
    """Deterministic local mock for Bedrock-dependent flows."""

    def embed_text(self, text: str) -> list[float]:
        # Fixed-size deterministic pseudo-embedding for local tests.
        size = 1024
        values = [0.0] * size
        for idx, ch in enumerate(text[:4096]):
            values[idx % size] += ((ord(ch) % 97) + 1) / 100.0
        norm = sum(v * v for v in values) ** 0.5 or 1.0
        return [v / norm for v in values]

    def generate_json(
        self,
        *,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 700,
    ) -> dict[str, Any]:
        _ = (system_prompt, temperature, max_tokens)

        # Router prompt
        if "Classify the user message for TamaCoach chatbot routing." in prompt:
            user_message = self._extract_user_message(prompt).lower()
            if any(
                token in user_message
                for token in ("today quest", "active quest", "\uc624\ub298 \ud018\uc2a4\ud2b8", "\ud65c\uc131 \ud018\uc2a4\ud2b8")
            ):
                return {
                    "intent": "GET_TODAY_QUEST",
                    "confidence": 0.99,
                    "requires_rag": False,
                    "reason": "mock rule",
                }
            if any(token in user_message for token in ("done", "finished", "progress", "\uc644\ub8cc", "\uc9c4\ud589")):
                return {
                    "intent": "REPORT_PROGRESS",
                    "confidence": 0.99,
                    "requires_rag": False,
                    "reason": "mock rule",
                }
            if any(token in user_message for token in ("help", "hint", "how", "\ub3c4\uc6c0", "\ud78c\ud2b8")):
                return {
                    "intent": "ASK_HELP",
                    "confidence": 0.95,
                    "requires_rag": True,
                    "reason": "mock rule",
                }
            if any(
                token in user_message
                for token in (
                    "analysis",
                    "youtube",
                    "survey",
                    "app",
                    "tamacoach",
                    "\ub2e4\ub9c8\ucf54\uce58",
                    "\uc571",
                    "\ubd84\uc11d",
                    "\uce90\ub9ad\ud130",
                )
            ):
                return {
                    "intent": "APP_GENERAL",
                    "confidence": 0.95,
                    "requires_rag": True,
                    "reason": "mock rule",
                }
            return {
                "intent": "OFF_TOPIC",
                "confidence": 0.6,
                "requires_rag": False,
                "reason": "mock default",
            }

        # Generator prompt
        if "You are the TamaCoach app assistant for the Korean app named \ub2e4\ub9c8\ucf54\uce58." in prompt:
            return {
                "reply": "MOCK: \ub2e4\ub9c8\ucf54\uce58 \uc571 \uc548\ub0b4 \uc751\ub2f5\uc785\ub2c8\ub2e4.",
                "citations": [],
            }

        return {"reply": "MOCK response", "citations": []}

    def verify_step_completion(self, *, step: Any, user_message: str) -> dict[str, Any]:
        lowered = user_message.lower()
        step_keywords = [str(item).lower() for item in getattr(step, "success_keywords", [])]
        if step_keywords and all(token in lowered for token in step_keywords):
            return {"is_completed": True, "score": 1.0, "reason": "mock keyword match"}
        if any(token in lowered for token in ("done", "finished", "completed", "\uc644\ub8cc")):
            return {"is_completed": True, "score": 0.7, "reason": "mock completion token"}
        return {"is_completed": False, "score": 0.2, "reason": "mock default"}

    @staticmethod
    def _extract_user_message(prompt: str) -> str:
        match = re.search(r"User message:\s*(.*)", prompt, flags=re.IGNORECASE | re.DOTALL)
        if not match:
            return ""
        return match.group(1).strip()

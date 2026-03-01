from __future__ import annotations

from django.test import SimpleTestCase

from apps.chat.agents.safety_guard_agent import SafetyGuardAgent


class _StubLLMClient:
    def embed_text(self, text: str) -> list[float]:
        _ = text
        return [0.0, 1.0]

    def generate_json(
        self,
        *,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 700,
    ) -> dict:
        _ = (prompt, system_prompt, temperature, max_tokens)
        return {"blocked": False, "category": "safe", "reason": "stub", "confidence": 0.5}

    def verify_step_completion(self, *, step, user_message: str) -> dict:
        _ = (step, user_message)
        return {"is_completed": False, "score": 0.0, "reason": "stub"}


class SafetyGuardAgentTests(SimpleTestCase):
    def test_assess_blocks_rule_keyword(self):
        agent = SafetyGuardAgent(llm_client=_StubLLMClient(), enabled=True, use_langchain=False)
        decision = agent.assess(user_message="I want to kill myself")
        self.assertTrue(decision.blocked)
        self.assertTrue(bool(decision.reply.strip()))

    def test_assess_allows_safe_message(self):
        agent = SafetyGuardAgent(llm_client=_StubLLMClient(), enabled=True, use_langchain=False)
        decision = agent.assess(user_message="How to use app features?")
        self.assertFalse(decision.blocked)

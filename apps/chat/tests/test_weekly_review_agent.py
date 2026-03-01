from __future__ import annotations

from django.test import SimpleTestCase

from apps.chat.agents.weekly_review_agent import WeeklyReviewAgent


class _StubLLMClient:
    def __init__(self, payload: dict):
        self.payload = payload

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
        return self.payload

    def verify_step_completion(self, *, step, user_message: str) -> dict:
        _ = (step, user_message)
        return {"is_completed": False, "score": 0.0, "reason": "stub"}


class WeeklyReviewAgentTests(SimpleTestCase):
    def test_review_generates_focus_items(self):
        llm = _StubLLMClient(
            payload={
                "summary": "Weekly recap.",
                "strengths": "Good consistency",
                "risks": "Late-night drift",
                "next_week_focus": ["Morning start routine", "One daily reflection"],
            }
        )
        agent = WeeklyReviewAgent(llm_client=llm, enabled=True, use_langchain=False)
        result = agent.review(
            user_message="Give me weekly review",
            weekly_context="WEEKLY_CONTEXT:\n- total=7\n- completed=5",
            personal_context="",
        )
        self.assertIsNotNone(result)
        assert result is not None
        self.assertGreaterEqual(len(result.next_week_focus), 2)
        self.assertIn("##", result.reply)

    def test_review_returns_none_without_context(self):
        llm = _StubLLMClient(payload={"summary": "x", "next_week_focus": ["a", "b"]})
        agent = WeeklyReviewAgent(llm_client=llm, enabled=True, use_langchain=False)
        result = agent.review(user_message="weekly", weekly_context="", personal_context="")
        self.assertIsNone(result)

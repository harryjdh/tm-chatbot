from __future__ import annotations

from django.test import SimpleTestCase

from apps.chat.activity_agent import ActivityRecommendationAgent
from apps.chat.quest_backend import ActiveQuestState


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


class ActivityRecommendationAgentTests(SimpleTestCase):
    def test_recommend_returns_markdown_from_structured_payload(self):
        llm = _StubLLMClient(
            payload={
                "summary": "Profile-based activity suggestions.",
                "recommendations": [
                    {"action": "Post-run emotion journal", "reason": "Strengthens emotional awareness"},
                    {"action": "One-line reading memo", "reason": "Improves retention"},
                    {"action": "10-minute focus timer", "reason": "Reduces context switching"},
                ],
            }
        )
        agent = ActivityRecommendationAgent(llm_client=llm, enabled=True, use_langchain=False)
        result = agent.recommend(
            user_message="Recommend activities for my tendency",
            personal_context="PERSONAL_ANALYSIS_CONTEXT:\n- summary: ...",
            state=ActiveQuestState(quest=None, step=None, progress=None),
        )

        self.assertIsNotNone(result)
        assert result is not None
        self.assertIn("##", result.reply)
        self.assertGreaterEqual(len(result.recommendations), 3)

    def test_recommend_returns_none_for_empty_payload(self):
        llm = _StubLLMClient(payload={"summary": "", "recommendations": []})
        agent = ActivityRecommendationAgent(llm_client=llm, enabled=True, use_langchain=False)
        result = agent.recommend(
            user_message="Recommend activities",
            personal_context="PERSONAL_ANALYSIS_CONTEXT:\n- summary: ...",
            state=ActiveQuestState(quest=None, step=None, progress=None),
        )
        self.assertIsNone(result)

    def test_recommend_uses_reply_fallback_when_recommendations_missing(self):
        llm = _StubLLMClient(
            payload={
                "reply": (
                    "1. Run and write one feeling word\n"
                    "2. Add one line memo after reading\n"
                    "3. Pause for 3 minute breathing before lunch"
                )
            }
        )
        agent = ActivityRecommendationAgent(llm_client=llm, enabled=True, use_langchain=False)
        result = agent.recommend(
            user_message="Recommend habits based on my profile",
            personal_context="PERSONAL_ANALYSIS_CONTEXT:\n- summary: ...",
            state=ActiveQuestState(quest=None, step=None, progress=None),
        )
        self.assertIsNotNone(result)
        assert result is not None
        self.assertGreaterEqual(len(result.recommendations), 3)

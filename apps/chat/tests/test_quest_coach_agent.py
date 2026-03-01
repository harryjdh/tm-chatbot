from __future__ import annotations

from django.test import SimpleTestCase

from apps.chat.agents.quest_coach_agent import QuestCoachAgent
from apps.chat.quest_backend import ActiveQuestState, ExternalQuest, ExternalQuestProgress, ExternalQuestStep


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


class QuestCoachAgentTests(SimpleTestCase):
    def test_coach_generates_reply(self):
        llm = _StubLLMClient(
            payload={
                "coach_tip": "Keep the step small and concrete.",
                "next_action": "Write one line progress note now.",
                "checklist": ["Open notes app", "Write one sentence", "Mark done"],
            }
        )
        agent = QuestCoachAgent(llm_client=llm, enabled=True, use_langchain=False)
        result = agent.coach(
            user_message="How should I proceed?",
            state=ActiveQuestState(
                quest=ExternalQuest(id=1, title="Focus quest", difficulty="medium", status="in_progress"),
                step=ExternalQuestStep(step_no=1, title="Start", instructions="Start now", success_keywords=[]),
                progress=ExternalQuestProgress(status="in_progress"),
            ),
            personal_context="",
        )
        self.assertIsNotNone(result)
        assert result is not None
        self.assertIn("progress", result.next_action.lower())
        self.assertIn("##", result.reply)

    def test_coach_returns_none_without_step(self):
        llm = _StubLLMClient(payload={"next_action": "do this"})
        agent = QuestCoachAgent(llm_client=llm, enabled=True, use_langchain=False)
        result = agent.coach(
            user_message="help",
            state=ActiveQuestState(quest=None, step=None, progress=None),
        )
        self.assertIsNone(result)

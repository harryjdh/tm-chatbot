from __future__ import annotations

from django.test import SimpleTestCase

from apps.chat.quest_backend import ActiveQuestState
from apps.chat.router import ChatRouter


class _DummyLLM:
    def generate_json(self, prompt: str, temperature: float, max_tokens: int) -> dict:
        _ = (prompt, temperature, max_tokens)
        return {"intent": "OFF_TOPIC", "confidence": 0.1, "requires_rag": False, "reason": "dummy"}


class ChatRouterTests(SimpleTestCase):
    def setUp(self) -> None:
        self.router = ChatRouter()
        self.llm = _DummyLLM()
        self.state = ActiveQuestState(quest=None, step=None, progress=None)

    def test_fashion_request_routes_to_catalog_search(self):
        decision = self.router.route(
            user_message="musinsa outfit recommendation",
            state=self.state,
            llm_client=self.llm,  # type: ignore[arg-type]
        )
        self.assertEqual(decision.intent, "CATALOG_SEARCH")

    def test_activity_request_routes_to_activity_recommendation(self):
        decision = self.router.route(
            user_message="recommend activity habit for me",
            state=self.state,
            llm_client=self.llm,  # type: ignore[arg-type]
        )
        self.assertEqual(decision.intent, "ACTIVITY_RECOMMENDATION")

    def test_music_recommendation_routes_to_catalog_search(self):
        decision = self.router.route(
            user_message="집중할 때 들을 음악 추천해줘",
            state=self.state,
            llm_client=self.llm,  # type: ignore[arg-type]
        )
        self.assertEqual(decision.intent, "CATALOG_SEARCH")


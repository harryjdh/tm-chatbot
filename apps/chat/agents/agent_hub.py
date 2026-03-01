from __future__ import annotations

from django.conf import settings

from apps.chat.activity_agent import ActivityRecommendationAgent
from apps.chat.agents.quest_coach_agent import QuestCoachAgent
from apps.chat.agents.safety_guard_agent import SafetyGuardAgent
from apps.chat.agents.shopping_agent import ShoppingAgent
from apps.chat.agents.weekly_review_agent import WeeklyReviewAgent
from apps.rag.clients.interfaces import LLMEmbeddingClient


class ChatAgentHub:
    def __init__(self, *, llm_client: LLMEmbeddingClient) -> None:
        framework = str(getattr(settings, "CHAT_AGENT_FRAMEWORK", "langchain")).strip().lower()
        use_langchain = framework == "langchain"

        self.activity = ActivityRecommendationAgent(
            llm_client=llm_client,
            enabled=bool(getattr(settings, "CHAT_ACTIVITY_AGENT_ENABLED", True)),
            use_langchain=use_langchain,
        )
        self.quest_coach = QuestCoachAgent(
            llm_client=llm_client,
            enabled=bool(getattr(settings, "CHAT_QUEST_COACH_AGENT_ENABLED", True)),
            use_langchain=use_langchain,
        )
        self.weekly_review = WeeklyReviewAgent(
            llm_client=llm_client,
            enabled=bool(getattr(settings, "CHAT_WEEKLY_REVIEW_AGENT_ENABLED", True)),
            use_langchain=use_langchain,
        )
        self.safety = SafetyGuardAgent(
            llm_client=llm_client,
            enabled=bool(getattr(settings, "CHAT_SAFETY_AGENT_ENABLED", True)),
            use_langchain=use_langchain,
        )
        self.shopping = ShoppingAgent(
            llm_client=llm_client,
            enabled=bool(getattr(settings, "CHAT_SHOPPING_AGENT_ENABLED", True)),
            use_langchain=use_langchain,
        )

from __future__ import annotations

from dataclasses import dataclass
import re

from apps.chat.tools.catalog import infer_catalog_category, is_catalog_search_request
from apps.chat.prompt_builder import build_router_prompt
from apps.chat.quest_backend import ActiveQuestState
from apps.rag.clients.interfaces import LLMEmbeddingClient


@dataclass(slots=True)
class RouteDecision:
    intent: str
    confidence: float
    requires_rag: bool
    reason: str


class ChatRouter:
    app_general_keywords = (
        "analysis",
        "personality",
        "tendency",
        "self check",
        "youtube",
        "survey",
        "result",
        "quest history",
        "my page",
        "character",
        "app",
        "tamacoach",
        "\ub2e4\ub9c8\ucf54\uce58",
        "\uc571",
        "\ubd84\uc11d",
        "\ud018\uc2a4\ud2b8 \uae30\ub85d",
        "\ub9c8\uc774\ud398\uc774\uc9c0",
        "\uce90\ub9ad\ud130",
        "\uc815\ucc45",
        "\uc81c\ud55c",
        "\ud55c\uacc4",
        "\uac1c\uc778\uc815\ubcf4",
        "\ub370\uc774\ud130",
        "\uc0ac\uc6a9\ubc95",
        "\uac00\uc774\ub4dc",
    )
    ask_help_keywords = (
        "help",
        "hint",
        "how",
        "\ub3c4\uc6c0",
        "\ud78c\ud2b8",
        "\uc5b4\ub5bb\uac8c",
        "\ub9c9\ud614",
    )
    strong_progress_keywords = (
        "done",
        "finished",
        "completed",
        "i did",
        "i have done",
        "\uc644\ub8cc\ud588",
        "\ub05d\ub0c8",
        "\ud574\ub0c8",
        "\ud588\uc5b4",
    )
    progress_context_keywords = ("progress", "\uc9c4\ud589", "\ud604\ud669")
    quest_context_keywords = (
        "quest",
        "step",
        "\ud018\uc2a4\ud2b8",
        "\ub2e8\uacc4",
        "\ub2e4\uc74c \ub2e8\uacc4",
        "\ud018\uc2a4\ud2b8 \uc9c4\ud589",
        "\uc624\ub298 \ud018\uc2a4\ud2b8",
    )
    non_quest_topic_keywords = (
        "\uc601\ud654",
        "\ucc45",
        "\ub3c4\uc11c",
        "\uac8c\uc784",
        "\uc6b4\ub3d9",
        "\ud65c\ub3d9",
        "\uc2b5\uad00",
        "\ub8e8\ud2f4",
        "\uc131\ud5a5",
        "\uc131\uaca9",
        "movie",
        "book",
        "game",
        "ott",
        "\uc608\ub9e4",
        "\uad6c\ub9e4",
        "\uc124\uce58",
        "\ucd94\ucc9c",
    )

    def route(
        self,
        *,
        user_message: str,
        state: ActiveQuestState,
        llm_client: LLMEmbeddingClient,
    ) -> RouteDecision:
        message = user_message.lower().strip()

        catalog_category = infer_catalog_category(message)
        if catalog_category == "fashion":
            return RouteDecision("CATALOG_SEARCH", 1.0, False, "Rule-based fashion catalog request")
        if catalog_category and is_catalog_search_request(message):
            return RouteDecision("CATALOG_SEARCH", 1.0, False, "Rule-based catalog search request")
        if self._is_activity_recommendation_request(message):
            return RouteDecision("ACTIVITY_RECOMMENDATION", 0.95, False, "Rule-based activity recommendation request")

        if any(token in message for token in ("regen", "regenerate", "new quest", "\uc7ac\uc0dd\uc131", "\uc0c8 \ud018\uc2a4\ud2b8")):
            return RouteDecision("REGEN_QUEST", 0.95, False, "Rule-based regeneration request")
        if any(token in message for token in ("difficulty", "harder", "easier", "\ub09c\uc774\ub3c4", "\uc5b4\ub835\uac8c", "\uc26d\uac8c")):
            return RouteDecision("CHANGE_DIFFICULTY", 0.95, False, "Rule-based difficulty change")
        if any(token in message for token in ("today quest", "active quest", "\uc624\ub298 \ud018\uc2a4\ud2b8", "\ud65c\uc131 \ud018\uc2a4\ud2b8")):
            return RouteDecision("GET_TODAY_QUEST", 1.0, False, "Rule-based quest query")
        if self._is_progress_report(message):
            return RouteDecision("REPORT_PROGRESS", 0.95, False, "Rule-based progress report")

        if self._is_quest_help_request(message):
            return RouteDecision("ASK_HELP", 0.9, True, "Rule-based quest help request")
        if self._is_non_quest_topic(message) or any(token in message for token in self.app_general_keywords):
            return RouteDecision("APP_GENERAL", 0.9, True, "Rule-based app-general query")

        prompt = build_router_prompt(state=state, user_message=user_message)
        response = llm_client.generate_json(prompt=prompt, temperature=0.0, max_tokens=200)
        intent = str(response.get("intent", "OFF_TOPIC")).upper()
        if intent not in {
            "GET_TODAY_QUEST",
            "REPORT_PROGRESS",
            "ASK_HELP",
            "APP_GENERAL",
            "OFF_TOPIC",
            "CHANGE_DIFFICULTY",
            "REGEN_QUEST",
            "CATALOG_SEARCH",
            "ACTIVITY_RECOMMENDATION",
        }:
            intent = "OFF_TOPIC"
        return RouteDecision(
            intent=intent,
            confidence=float(response.get("confidence", 0.5)),
            requires_rag=bool(response.get("requires_rag", intent in {"ASK_HELP", "APP_GENERAL"})),
            reason=str(response.get("reason", "LLM router fallback")),
        )

    def _is_progress_report(self, message: str) -> bool:
        if any(token in message for token in self.strong_progress_keywords):
            return True

        has_progress_context = any(token in message for token in self.progress_context_keywords)
        has_quest_context = any(token in message for token in self.quest_context_keywords)
        if has_progress_context and has_quest_context:
            return True

        if re.search(r"\b\d+\s*(step|\ub2e8\uacc4)\b", message):
            if any(token in message for token in ("\uc644\ub8cc", "finish", "finished", "done")):
                return True

        return False

    def _is_quest_help_request(self, message: str) -> bool:
        has_help = any(token in message for token in self.ask_help_keywords)
        has_quest_context = any(token in message for token in self.quest_context_keywords)
        return has_help and has_quest_context

    def _is_non_quest_topic(self, message: str) -> bool:
        if any(token in message for token in self.quest_context_keywords):
            return False
        return any(token in message for token in self.non_quest_topic_keywords)

    @staticmethod
    def _is_activity_recommendation_request(message: str) -> bool:
        recommendation_tokens = (
            "\ucd94\ucc9c",
            "\ucd94\ucc9c\ud574\uc918",
            "\ucd94\ucc9c\ud574 \uc918",
            "\uc54c\ub824\uc918",
            "\ucc3e\uc544\uc918",
            "\ubb50 \ud560\uae4c",
            "\ubb58 \ud558\uba74",
            "recommend",
            "recommendation",
        )
        activity_tokens = (
            "\ud65c\ub3d9",
            "\uc6b4\ub3d9",
            "\uc2b5\uad00",
            "\ub8e8\ud2f4",
            "\ucde8\ubbf8",
            "\uc131\ud5a5",
            "\uc131\uaca9",
            "activity",
            "habit",
            "workout",
        )
        return any(token in message for token in recommendation_tokens) and any(token in message for token in activity_tokens)

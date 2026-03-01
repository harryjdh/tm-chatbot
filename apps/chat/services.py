from __future__ import annotations

import json
import logging
import re
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.chat.agents.agent_hub import ChatAgentHub
from apps.chat.agents.langchain_runtime import LangChainBedrockJSONInvoker
from apps.chat.tools.action import (
    build_action_items,
    build_action_items_tool,
    build_langchain_action_tools,
    detect_action_category,
)
from apps.chat.tools.catalog import CatalogSearchService, infer_catalog_category
from apps.chat.tools.context import build_langchain_context_tools
from apps.chat.tools.fact import MediaFactSearchService
from apps.chat.generator import ChatGenerator, GenerationResult
from apps.chat.intent_gate import build_langchain_intent_tools, gate_intent
from apps.chat.intent_policy import get_intent_policy
from apps.chat.intent_policy import policy_prefers_tools, policy_uses_rag
from apps.chat.quest_backend import QuestBackendService
from apps.chat.result_rerank import rerank_catalog_items
from apps.chat.router import ChatRouter, RouteDecision
from apps.chat.tool_planner import ToolPlanner
from apps.chat.tools.web import WebSearchService, build_langchain_web_tools
from apps.chat.verifier import QuestVerifier, VerificationResult
from apps.rag.clients.factory import get_llm_client
from apps.rag.retriever import PgVectorRetriever

logger = logging.getLogger(__name__)


class ChatService:
    def __init__(self) -> None:
        self.llm_client = get_llm_client()
        self.quest_service = QuestBackendService()
        self.router = ChatRouter()
        self.verifier = QuestVerifier()
        self.retriever = PgVectorRetriever(embedder=self.llm_client)
        self.generator = ChatGenerator()
        self.agent_hub = ChatAgentHub(llm_client=self.llm_client)
        self.catalog_service = CatalogSearchService()
        self.media_fact_search = MediaFactSearchService()
        self.web_search_service = WebSearchService()
        self.langchain_runtime = LangChainBedrockJSONInvoker()
        self.langchain_intent_tools = build_langchain_intent_tools()
        self.langchain_action_tools = build_langchain_action_tools()
        self.langchain_web_tools = build_langchain_web_tools()
        self.langchain_context_tools = build_langchain_context_tools()
        self.tool_planner = ToolPlanner()

    def handle_message(
        self,
        *,
        user_id: int,
        message: str,
        session_id: str | None = None,
        debug: bool = False,
    ) -> dict:
        self.quest_service.ensure_profile(user_id=user_id)
        try:
            self.quest_service.prune_old_events(user_id=user_id)
        except Exception:
            logger.exception("Failed to prune old chat events", extra={"user_id": user_id})
        state = self.quest_service.get_active_state(user_id=user_id)
        action_category: str | None = None

        if self._is_greeting(message):
            self.quest_service.record_event(
                user_id=user_id,
                event_type="GREETING",
                message=message,
                quest=state.quest,
                step=state.step,
                metadata={"session_id": session_id or "", "confidence": 1.0},
            )
            response = {
                "reply": (
                    "## \uc548\ub155\ud558\uc138\uc694, \ub2e4\ub9c8\ucf54\uce58\uc608\uc694 \ud83d\udc4b\n\n"
                    "\ub3c4\uc640\ub4dc\ub9b4 \uc218 \uc788\ub294 \ub0b4\uc6a9:\n"
                    "- \uc131\ud5a5 \uae30\ubc18 \ud65c\ub3d9 \ucd94\ucc9c\n"
                    "- \ucf58\ud150\uce20 \ucd94\ucc9c(\ucc45/\uac8c\uc784/\ud328\uc158/\uc74c\uc545)\n"
                    "- \uc571 \uc0ac\uc6a9 \uac00\uc774\ub4dc\n\n"
                    "\ubc14\ub85c \uc774\ub807\uac8c \ub9d0\ud574\ubcf4\uc138\uc694:\n"
                    "- \uc624\ub298 \ud560 \ud65c\ub3d9 \ucd94\ucc9c\ud574\uc918\n"
                    "- \ub0b4 \uc131\ud5a5\uc5d0 \ub9de\ub294 \uc601\ud654/\uac8c\uc784/\ub178\ub798 \ucd94\ucc9c\ud574\uc918\n"
                    "- \uc9d1\uc911\ud560 \ub54c \ub4e3\uae30 \uc88b\uc740 \ub178\ub798 \ucd94\ucc9c\ud574\uc918"
                ),
                "quest_id": state.quest.id if state.quest else None,
                "current_step_no": state.step.step_no if state.step else None,
                "step_status": state.progress.status if state.progress else None,
                "citations": [],
            }
            if debug:
                response["debug"] = {
                    "route": {"intent": "GREETING", "confidence": 1.0, "requires_rag": False, "reason": "Rule-based greeting"}
                }
            return self._normalize_response_payload(response)

        if self._is_identity_question(message):
            self.quest_service.record_event(
                user_id=user_id,
                event_type="IDENTITY",
                message=message,
                quest=state.quest,
                step=state.step,
                metadata={"session_id": session_id or "", "confidence": 1.0},
            )
            response = {
                "reply": (
                    "## \uc800\ub294 \ub2e4\ub9c8\ucf54\uce58 \ucc57\ubd07\uc774\uc5d0\uc694\n\n"
                    "\ud604\uc7ac \ub3c4\uc640\ub4dc\ub9b4 \uc218 \uc788\ub294 \ub0b4\uc6a9:\n"
                    "- \uc131\ud5a5 \uae30\ubc18 \ud65c\ub3d9 \ucd94\ucc9c\n"
                    "- \ucf58\ud150\uce20 \ucd94\ucc9c(\ucc45/\uac8c\uc784/\ud328\uc158/\uc74c\uc545)\n"
                    "- \uc571 \uc0ac\uc6a9 \uac00\uc774\ub4dc\n\n"
                    "\uc6d0\ud558\ub294 \uc8fc\uc81c\ub97c \ubc14\ub85c \ub9d0\ud574 \uc8fc\uc2dc\uba74 \ud604\uc7ac \uc0c1\ud669\uc5d0 \ub9de\uac8c \uc774\uc5b4\uc11c \uc548\ub0b4\ud560\uac8c\uc694."
                ),
                "quest_id": state.quest.id if state.quest else None,
                "current_step_no": state.step.step_no if state.step else None,
                "step_status": state.progress.status if state.progress else None,
                "citations": [],
            }
            if debug:
                response["debug"] = {
                    "route": {"intent": "IDENTITY", "confidence": 1.0, "requires_rag": False, "reason": "Rule-based identity"}
                }
            return self._normalize_response_payload(response)

        safety = self.agent_hub.safety.assess(user_message=message)
        if safety.blocked:
            self.quest_service.record_event(
                user_id=user_id,
                event_type="SAFETY_BLOCKED",
                message=message,
                quest=state.quest,
                step=state.step,
                metadata={"session_id": session_id or "", "category": safety.category, "confidence": safety.confidence},
            )
            response = {
                "reply": safety.reply,
                "quest_id": state.quest.id if state.quest else None,
                "current_step_no": state.step.step_no if state.step else None,
                "step_status": state.progress.status if state.progress else None,
                "citations": [],
            }
            if debug:
                response["debug"] = {
                    "safety": {
                        "blocked": safety.blocked,
                        "category": safety.category,
                        "reason": safety.reason,
                        "confidence": safety.confidence,
                    }
                }
            return self._normalize_response_payload(response)

        try:
            route = self.router.route(user_message=message, state=state, llm_client=self.llm_client)
        except Exception:
            logger.exception("Router failed; fallback to APP_GENERAL", extra={"user_id": user_id})
            route = RouteDecision(
                intent="APP_GENERAL",
                confidence=0.0,
                requires_rag=False,
                reason="router_exception_fallback",
            )

        personal_context = self._build_personal_analysis_context(user_id=user_id)
        wants_personal_recommendation = self._is_personal_activity_recommendation_question(message)
        wants_weekly_review = self._is_weekly_review_question(message)
        catalog_category = infer_catalog_category(message)
        intent_gate_result = self._resolve_intent_gate(
            user_message=message,
            routed_intent=route.intent,
            catalog_category=catalog_category or "",
            wants_personal_recommendation=wants_personal_recommendation,
        )

        gated_intent = str(intent_gate_result.get("intent", "")).strip().upper()
        gated_category = str(intent_gate_result.get("category", "")).strip().lower()
        if gated_category and not catalog_category:
            catalog_category = gated_category
        if gated_intent in {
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
            route.intent = gated_intent
            route.requires_rag = gated_intent in {"ASK_HELP", "APP_GENERAL"}
            route.reason = f"intent_gate:{intent_gate_result.get('reason', 'applied')}"

        # For fashion/music requests, keep catalog routing deterministic.
        if catalog_category in {"fashion", "music"} and route.intent != "CATALOG_SEARCH":
            route.intent = "CATALOG_SEARCH"
            route.requires_rag = False
            route.reason = f"Rule-based {catalog_category} catalog routing"
        elif wants_personal_recommendation and route.intent in {"APP_GENERAL", "OFF_TOPIC", "ASK_HELP"}:
            route.intent = "ACTIVITY_RECOMMENDATION"
            route.requires_rag = False
            route.reason = "Rule-based personal activity recommendation request"
        elif route.intent == "ASK_HELP" and not self._is_quest_help_request(message):
            route.intent = "APP_GENERAL"
            route.requires_rag = True
            route.reason = "Non-quest help request rerouted to APP_GENERAL"

        pre_policy = get_intent_policy(route.intent)
        tool_plan = self.tool_planner.plan(
            user_message=message,
            routed_intent=route.intent,
            policy_tool=pre_policy.tool,
        )
        if tool_plan.override_intent and tool_plan.override_intent != route.intent:
            route.intent = tool_plan.override_intent
            route.requires_rag = policy_uses_rag(get_intent_policy(tool_plan.override_intent))
            route.confidence = max(route.confidence, 0.92)
            route.reason = f"{route.reason}; planner={tool_plan.reason}"

        policy = get_intent_policy(route.intent)
        route.requires_rag = policy_uses_rag(policy)
        tool_calling_debug: dict[str, object] = {
            "enabled": False,
            "used": False,
            "reason": "not_attempted",
            "tool_calls": 0,
            "item_count": 0,
            "category": action_category or "",
        }
        tool_action_category: str | None = None
        tool_prefetched_actions: list[dict[str, str]] = []
        if self._should_attempt_action_tool_calling(message):
            tool_action_category, tool_prefetched_actions, tool_calling_debug = self._resolve_actions_via_tool_calling(
                user_message=message
            )
            if tool_action_category:
                action_category = tool_action_category
        if action_category is None:
            # Keep deterministic fallback only when tool-calling does not return a category.
            action_category = detect_action_category(message)

        prefetched_actions = tool_prefetched_actions or build_action_items(
            category=action_category,
            user_message=message,
            catalog_items=[],
        )

        if action_category is not None and prefetched_actions:
            self.quest_service.record_event(
                user_id=user_id,
                event_type="ACTION_REQUEST",
                message=message,
                quest=state.quest,
                step=state.step,
                metadata={
                    "session_id": session_id or "",
                    "category": action_category,
                    "action_count": len(prefetched_actions),
                },
            )
            response = {
                "reply": self._build_action_reply(action_category=action_category, actions=prefetched_actions),
                "quest_id": state.quest.id if state.quest else None,
                "current_step_no": state.step.step_no if state.step else None,
                "step_status": state.progress.status if state.progress else None,
                "citations": [],
                "actions": prefetched_actions,
            }
            if debug:
                response["debug"] = {
                    "route": {
                        "intent": route.intent,
                        "confidence": route.confidence,
                        "requires_rag": policy.requires_rag,
                        "reason": "action_shortcut",
                    },
                    "tool": {
                        "name": "action",
                        "category": action_category,
                        "item_count": len(prefetched_actions),
                        "tool_calling": tool_calling_debug,
                    },
                }
            return self._normalize_response_payload(response)

        web_search_debug: dict[str, object] = {
            "enabled": bool(getattr(self.web_search_service, "enabled", False)),
            "used": False,
            "reason": "not_attempted",
            "item_count": 0,
            "category": "",
        }
        web_search_items: list[dict[str, str]] = []
        if self._should_attempt_web_search(
            user_message=message,
            route_intent=route.intent,
            action_category=action_category,
            policy=policy,
        ):
            web_search_items, web_search_debug = self._resolve_web_search_via_tool_calling(user_message=message)

        if web_search_items:
            selected_web_items = self._select_web_search_items_for_response(
                user_message=message,
                items=web_search_items,
                category=str(web_search_debug.get("category", "")),
                max_items=3,
            )
            self.quest_service.record_event(
                user_id=user_id,
                event_type="WEB_SEARCH",
                message=message,
                quest=state.quest,
                step=state.step,
                metadata={
                    "session_id": session_id or "",
                    "item_count": len(selected_web_items),
                    "category": str(web_search_debug.get("category", "")),
                },
            )
            response = {
                "reply": self._build_web_search_reply(
                    user_message=message,
                    items=selected_web_items,
                    category=str(web_search_debug.get("category", "")),
                ),
                "quest_id": state.quest.id if state.quest else None,
                "current_step_no": state.step.step_no if state.step else None,
                "step_status": state.progress.status if state.progress else None,
                "citations": [],
                "actions": [
                    {
                        "category": "web_search",
                        "type": "open_url",
                        "label": item.get("title", "").strip() or "바로가기",
                        "url": item.get("url", "").strip(),
                    }
                    for item in selected_web_items
                    if str(item.get("url", "")).strip()
                ],
            }
            if debug:
                response["debug"] = {
                    "route": {
                        "intent": route.intent,
                        "confidence": route.confidence,
                        "requires_rag": policy.requires_rag,
                        "reason": "web_search_shortcut",
                    },
                    "tool": {
                        "name": "web_search",
                        **web_search_debug,
                    },
                }
            return self._normalize_response_payload(response)

        if route.intent == "CATALOG_SEARCH" and catalog_category == "fashion":
            try:
                shopping_result = self.agent_hub.shopping.recommend(
                    user_message=message,
                    routed_intent=route.intent,
                    catalog_category=catalog_category,
                    wants_personal_recommendation=wants_personal_recommendation,
                    personal_context=personal_context,
                )
            except Exception:
                logger.exception("Shopping agent failed", extra={"user_id": user_id})
                shopping_result = None

            if shopping_result is not None:
                self.quest_service.record_event(
                    user_id=user_id,
                    event_type="SHOPPING_AGENT",
                    message=message,
                    quest=state.quest,
                    step=state.step,
                    metadata={"session_id": session_id or "", "confidence": route.confidence},
                )
                response = {
                    "reply": shopping_result.reply,
                    "quest_id": state.quest.id if state.quest else None,
                    "current_step_no": state.step.step_no if state.step else None,
                    "step_status": state.progress.status if state.progress else None,
                    "citations": [],
                    "actions": shopping_result.actions,
                }
                if debug:
                    response["debug"] = {
                        "route": {
                            "intent": route.intent,
                            "confidence": route.confidence,
                            "requires_rag": False,
                            "reason": route.reason,
                        },
                        "agent": {
                            "used": True,
                            "type": "shopping",
                            "item_count": len(shopping_result.items),
                            "intent_gate": intent_gate_result,
                        },
                    }
                return self._normalize_response_payload(response)

        if wants_personal_recommendation and personal_context:
            try:
                activity_result = self.agent_hub.activity.recommend(
                    user_message=message,
                    personal_context=personal_context,
                    state=state,
                )
            except Exception:
                logger.exception("Activity recommendation agent failed", extra={"user_id": user_id})
                activity_result = None

            if activity_result is not None:
                self.quest_service.record_event(
                    user_id=user_id,
                    event_type="ACTIVITY_RECOMMENDATION_AGENT",
                    message=message,
                    quest=state.quest,
                    step=state.step,
                    metadata={"session_id": session_id or "", "confidence": route.confidence},
                )
                response = {
                    "reply": activity_result.reply,
                    "quest_id": state.quest.id if state.quest else None,
                    "current_step_no": state.step.step_no if state.step else None,
                    "step_status": state.progress.status if state.progress else None,
                    "citations": [],
                }
                if debug:
                    response["debug"] = {
                        "agent": {
                            "used": True,
                            "type": "activity_recommendation",
                            "recommendation_count": len(activity_result.recommendations),
                        }
                    }
                return self._normalize_response_payload(response)

        if wants_weekly_review:
            weekly_context = self._build_weekly_summary_context(user_id=user_id)
            if weekly_context:
                try:
                    weekly_result = self.agent_hub.weekly_review.review(
                        user_message=message,
                        weekly_context=weekly_context,
                        personal_context=personal_context,
                    )
                except Exception:
                    logger.exception("Weekly review agent failed", extra={"user_id": user_id})
                    weekly_result = None

                if weekly_result is not None:
                    self.quest_service.record_event(
                        user_id=user_id,
                        event_type="WEEKLY_REVIEW_AGENT",
                        message=message,
                        quest=state.quest,
                        step=state.step,
                        metadata={"session_id": session_id or "", "confidence": route.confidence},
                    )
                    response = {
                        "reply": weekly_result.reply,
                        "quest_id": state.quest.id if state.quest else None,
                        "current_step_no": state.step.step_no if state.step else None,
                        "step_status": state.progress.status if state.progress else None,
                        "citations": [],
                    }
                    if debug:
                        response["debug"] = {
                            "agent": {
                                "used": True,
                                "type": "weekly_review",
                                "focus_count": len(weekly_result.next_week_focus),
                            }
                        }
                    return self._normalize_response_payload(response)

        if (self._is_personality_question(message) or wants_personal_recommendation) and not personal_context:
            response = {
                "reply": (
                    "## \uac1c\uc778\ud654 \ub2f5\ubcc0\uc744 \uc704\ud574 \uc131\ud5a5 \ub370\uc774\ud130\uac00 \ud544\uc694\ud574\uc694.\n\n"
                    "\ud604\uc7ac \uacc4\uc815\uc5d0 \uc5f0\uacb0\ub41c \uc131\ud5a5\ubd84\uc11d \uacb0\uacfc\uac00 \uc5c6\uc2b5\ub2c8\ub2e4.\n"
                    "\uba3c\uc800 \uc131\ud5a5\ubd84\uc11d\uc744 \uc644\ub8cc\ud55c \ub4a4 \ub2e4\uc2dc \ubb3c\uc5b4\ubd10 \uc8fc\uc138\uc694."
                ),
                "quest_id": state.quest.id if state.quest else None,
                "current_step_no": state.step.step_no if state.step else None,
                "step_status": state.progress.status if state.progress else None,
                "citations": [],
            }
            return self._normalize_response_payload(response)

        if route.intent == "REGEN_QUEST":
            self.quest_service.record_event(
                user_id=user_id,
                event_type="REGEN_QUEST_REQUESTED",
                message=message,
                quest=state.quest,
                step=state.step,
                metadata={"session_id": session_id or "", "confidence": route.confidence},
            )
            response = {
                "reply": (
                    "## \ud018\uc2a4\ud2b8 \uc7ac\uc0dd\uc131 \uc548\ub0b4\n\n"
                    "\ud018\uc2a4\ud2b8\ub294 \uc131\ud5a5\ubd84\uc11d \uacb0\uacfc\ub97c \uae30\ubc18\uc73c\ub85c \uc0dd\uc131\ub429\ub2c8\ub2e4.\n"
                    "\uc131\ud5a5\ubd84\uc11d\uc744 \uc644\ub8cc\ud558\uac70\ub098 \uc7ac\uc2e4\ud589\ud55c \ub4a4 \ub2e4\uc2dc \uc694\uccad\ud574 \uc8fc\uc138\uc694."
                ),
                "quest_id": state.quest.id if state.quest else None,
                "current_step_no": state.step.step_no if state.step else None,
                "step_status": state.progress.status if state.progress else None,
                "citations": [],
            }
            return self._normalize_response_payload(response)

        if route.intent == "CHANGE_DIFFICULTY":
            self._update_difficulty(user_id=user_id, message=message)
            if state.quest is None:
                response = {
                    "reply": (
                        "## \ub09c\uc774\ub3c4 \uc124\uc815 \uc800\uc7a5 \uc644\ub8cc\n\n"
                        "\ud604\uc7ac \uc120\ud638 \ub09c\uc774\ub3c4\ub97c \uc800\uc7a5\ud588\uc2b5\ub2c8\ub2e4.\n"
                        "\ub2e4\uc74c \ud018\uc2a4\ud2b8 \uc0dd\uc131 \uc2dc \ubc18\uc601\ub429\ub2c8\ub2e4."
                    ),
                    "quest_id": None,
                    "current_step_no": None,
                    "step_status": None,
                    "citations": [],
                }
                return self._normalize_response_payload(response)

        if state.quest is None and route.intent in {"GET_TODAY_QUEST", "REPORT_PROGRESS"}:
            response = {
                "reply": (
                    "## \ud604\uc7ac \ud65c\uc131 \ud018\uc2a4\ud2b8\uac00 \uc5c6\uc5b4\uc694.\n\n"
                    "\ud018\uc2a4\ud2b8 \uc9c4\ud589 \uc815\ubcf4\ub294 \ud65c\uc131 \ud018\uc2a4\ud2b8\uac00 \uc788\uc744 \ub54c \uc548\ub0b4\ud560 \uc218 \uc788\uc2b5\ub2c8\ub2e4.\n"
                    "\uba3c\uc800 \uc131\ud5a5\ubd84\uc11d\uc744 \uc644\ub8cc\ud574 \ud018\uc2a4\ud2b8\ub97c \uc0dd\uc131\ud55c \ub4a4 \ub2e4\uc2dc \uc694\uccad\ud574 \uc8fc\uc138\uc694.\n\n"
                    "\uc6d0\ud558\uc2dc\uba74 \uc571 \uc0ac\uc6a9\ubc95\uc740 \ubc14\ub85c \uc548\ub0b4\ud574\ub4dc\ub9b4\uac8c\uc694."
                ),
                "quest_id": None,
                "current_step_no": None,
                "step_status": None,
                "citations": [],
            }
            return self._normalize_response_payload(response)

        if route.intent == "ASK_HELP" and state.step is not None and self._is_quest_help_request(message):
            try:
                coach_result = self.agent_hub.quest_coach.coach(
                    user_message=message,
                    state=state,
                    personal_context=personal_context,
                )
            except Exception:
                logger.exception("Quest coach agent failed", extra={"user_id": user_id})
                coach_result = None
            if coach_result is not None:
                self.quest_service.record_event(
                    user_id=user_id,
                    event_type="QUEST_COACH_AGENT",
                    message=message,
                    quest=state.quest,
                    step=state.step,
                    metadata={"session_id": session_id or "", "confidence": route.confidence},
                )
                response = {
                    "reply": coach_result.reply,
                    "quest_id": state.quest.id if state.quest else None,
                    "current_step_no": state.step.step_no if state.step else None,
                    "step_status": state.progress.status if state.progress else None,
                    "citations": [],
                }
                if debug:
                    response["debug"] = {
                        "agent": {
                            "used": True,
                            "type": "quest_coach",
                            "next_action": coach_result.next_action,
                        }
                    }
                return self._normalize_response_payload(response)

        planned_tools = tool_plan.tool_names or (() if policy.tool == "none" else (policy.tool,))
        tool_context, tool_debug = self._resolve_tools_context(
            tool_names=planned_tools,
            user_message=message,
            personal_context=personal_context,
        )
        context_tool_context = ""
        context_tool_debug: dict[str, object] = {
            "enabled": bool(getattr(settings, "CHAT_CONTEXT_TOOLS_ENABLED", True)),
            "used": False,
            "reason": "not_attempted",
            "tool_calls": 0,
            "tools": [],
        }
        if self._should_attempt_context_tool_calling(user_message=message, route_intent=route.intent):
            context_tool_context, context_tool_debug = self._resolve_context_tools_via_tool_calling(user_message=message)
            if context_tool_context:
                tool_context = (
                    f"{tool_context}\n\n{context_tool_context}".strip()
                    if tool_context
                    else context_tool_context
                )
        if isinstance(tool_debug, dict):
            tool_debug["context_tools"] = context_tool_debug

        catalog_items_for_action: list[dict[str, str]] = []
        raw_items = tool_debug.get("items", [])
        if isinstance(raw_items, list):
            catalog_items_for_action = [item for item in raw_items if isinstance(item, dict)]

        if "catalog" in planned_tools:
            item_count = int(tool_debug.get("item_count", 0))
            if route.intent == "CATALOG_SEARCH" and item_count == 0:
                response = {
                    "reply": self._build_catalog_no_result_reply(category=str(tool_debug.get("category", ""))),
                    "quest_id": state.quest.id if state.quest else None,
                    "current_step_no": state.step.step_no if state.step else None,
                    "step_status": state.progress.status if state.progress else None,
                    "citations": [],
                    "actions": build_action_items(
                        category=action_category,
                        user_message=message,
                        catalog_items=catalog_items_for_action,
                    ),
                }
                if debug:
                    response["debug"] = {
                        "route": {
                            "intent": route.intent,
                            "confidence": route.confidence,
                            "requires_rag": route.requires_rag,
                            "reason": route.reason,
                        },
                        "tool_plan": {
                            "tool_names": list(planned_tools),
                            "override_intent": tool_plan.override_intent,
                            "reason": tool_plan.reason,
                        },
                        "tool": tool_debug,
                    }
                return self._normalize_response_payload(response)

            # Keep fashion catalog responses deterministic (product candidates + links),
            # so they are not overwritten by generic generation.
            if route.intent == "CATALOG_SEARCH" and str(tool_debug.get("category", "")).lower() == "fashion" and catalog_items_for_action:
                fashion_actions = self._build_fashion_actions_from_catalog_items(catalog_items_for_action)
                response = {
                    "reply": self._build_fashion_catalog_reply(
                        user_message=message,
                        items=catalog_items_for_action,
                    ),
                    "quest_id": state.quest.id if state.quest else None,
                    "current_step_no": state.step.step_no if state.step else None,
                    "step_status": state.progress.status if state.progress else None,
                    "citations": [],
                    "actions": fashion_actions,
                }
                if debug:
                    response["debug"] = {
                        "route": {
                            "intent": route.intent,
                            "confidence": route.confidence,
                            "requires_rag": route.requires_rag,
                            "reason": route.reason,
                        },
                        "tool_plan": {
                            "tool_names": list(planned_tools),
                            "override_intent": tool_plan.override_intent,
                            "reason": tool_plan.reason,
                        },
                        "tool": tool_debug,
                    }
                return self._normalize_response_payload(response)

        retrieved_chunks = []
        context = "No external knowledge used."
        if policy_uses_rag(policy):
            try:
                retrieved_chunks = self.retriever.retrieve(query=message)
                context = self.retriever.make_context(retrieved_chunks)
            except Exception:
                logger.exception("RAG retrieval failed", extra={"user_id": user_id, "intent": route.intent})
                retrieved_chunks = []
                context = "No relevant context found."

        if personal_context:
            context = self._merge_context(base_context=context, personal_context=personal_context)
        if wants_personal_recommendation:
            context = self._merge_context(
                base_context=context,
                personal_context=(
                    "RECOMMENDATION_INSTRUCTION:\n"
                    "Based on PERSONAL_ANALYSIS_CONTEXT, recommend 3-5 practical activities/habits.\n"
                    "Each recommendation must include: action and short reason.\n"
                ),
            )

        verification = VerificationResult(
            should_update=False,
            is_completed=False,
            score=0.0,
            reason="not_required_by_policy",
            rule_applied=True,
        )
        updated_state = state
        if policy.update_progress:
            try:
                verification = self.verifier.verify(
                    intent=route.intent,
                    step=state.step,
                    user_message=message,
                    llm=self.llm_client,
                )
            except Exception:
                logger.exception("Verification failed", extra={"user_id": user_id, "intent": route.intent})
                verification = VerificationResult(
                    should_update=False,
                    is_completed=False,
                    score=0.0,
                    reason="verification_exception_fallback",
                    rule_applied=True,
                )

            try:
                updated_state = self.quest_service.apply_verification(
                    user_id=user_id,
                    quest=state.quest,
                    step=state.step,
                    verification=verification,
                    user_message=message,
                )
            except Exception:
                logger.exception("Progress update failed", extra={"user_id": user_id, "intent": route.intent})
                updated_state = state

        try:
            generation = self.generator.generate(
                user_message=message,
                state=updated_state,
                route_intent=route.intent,
                chunks=retrieved_chunks,
                retriever_context=context,
                tool_context=tool_context,
                llm_client=self.llm_client,
            )
        except Exception:
            logger.exception("Reply generation failed", extra={"user_id": user_id, "intent": route.intent})
            generation = GenerationResult(
                reply=(
                    "## \uc77c\uc2dc\uc801\uc778 \ubaa8\ub378 \uc751\ub2f5 \uc624\ub958\n\n"
                    "\uac19\uc740 \uc9c8\ubb38\uc744 \ud55c \ubc88 \ub354 \uc2dc\ub3c4\ud574 \uc8fc\uc138\uc694."
                ),
                citations=[],
            )

        if self._should_apply_media_fact_guard(
            user_message=message,
            retrieved_chunks=retrieved_chunks,
            tool_debug=tool_debug,
        ):
            topic = self._extract_media_topic(message)
            fact = self.media_fact_search.lookup(topic=topic)
            if fact is not None:
                generation = GenerationResult(
                    reply=self._build_verified_media_reply(fact=fact),
                    citations=[],
                )
            else:
                generation = GenerationResult(
                    reply=self._build_unverified_media_reply(user_message=message),
                    citations=[],
                )

        self.quest_service.record_event(
            user_id=user_id,
            event_type=route.intent,
            message=message,
            quest=updated_state.quest,
            step=updated_state.step,
            metadata={"session_id": session_id or "", "confidence": route.confidence},
        )

        response = {
            "reply": generation.reply,
            "quest_id": updated_state.quest.id if updated_state.quest else None,
            "current_step_no": updated_state.step.step_no if updated_state.step else None,
            "step_status": updated_state.progress.status if updated_state.progress else None,
            "citations": generation.citations,
            "actions": prefetched_actions or build_action_items(
                category=action_category,
                user_message=message,
                catalog_items=catalog_items_for_action,
            ),
        }
        if debug:
            debug_payload: dict[str, object] = {
                "route": {
                    "intent": route.intent,
                    "confidence": route.confidence,
                    "requires_rag": policy.requires_rag,
                    "reason": route.reason,
                },
                "tool_plan": {
                    "tool_names": list(planned_tools),
                    "override_intent": tool_plan.override_intent,
                    "reason": tool_plan.reason,
                },
                "tool": {
                    **tool_debug,
                    "action_tool_calling": tool_calling_debug,
                },
            }
            if policy.update_progress:
                debug_payload["verification"] = {
                    "should_update": verification.should_update,
                    "is_completed": verification.is_completed,
                    "score": verification.score,
                    "reason": verification.reason,
                    "rule_applied": verification.rule_applied,
                }
            debug_payload["intent_gate"] = intent_gate_result
            response["debug"] = debug_payload
        return self._normalize_response_payload(response)

    def _resolve_intent_gate(
        self,
        *,
        user_message: str,
        routed_intent: str,
        catalog_category: str,
        wants_personal_recommendation: bool,
    ) -> dict[str, object]:
        if self.langchain_runtime.available and self.langchain_intent_tools:
            system_prompt = (
                "You are an intent-gate orchestrator for TamaCoach.\n"
                "Rules:\n"
                "1) Always call intent_gate_tool once.\n"
                "2) Return JSON only: {\"intent\":\"...\",\"category\":\"...\"}.\n"
            )
            payload, tool_logs = self.langchain_runtime.invoke_with_tools(
                system_prompt=system_prompt,
                user_prompt=(
                    f"user_message: {user_message}\n"
                    f"routed_intent: {routed_intent}\n"
                    f"catalog_category: {catalog_category}\n"
                    f"wants_personal_recommendation: {str(bool(wants_personal_recommendation)).lower()}\n"
                ),
                tools=self.langchain_intent_tools,
                temperature=0.0,
                max_tokens=180,
                max_rounds=1,
            )
            for call in tool_logs:
                if str(call.get("name", "")).strip() != "intent_gate_tool":
                    continue
                output = call.get("output")
                if isinstance(output, dict):
                    return output
            if isinstance(payload, dict):
                return payload

        return gate_intent(
            user_message=user_message,
            routed_intent=routed_intent,
            catalog_category=catalog_category,
            wants_personal_recommendation=wants_personal_recommendation,
        )

    def _resolve_actions_via_tool_calling(
        self,
        *,
        user_message: str,
    ) -> tuple[str | None, list[dict[str, str]], dict[str, object]]:
        debug: dict[str, object] = {
            "enabled": True,
            "used": False,
            "reason": "",
            "tool_calls": 0,
            "item_count": 0,
            "category": "",
        }
        if not self.langchain_runtime.available:
            debug["enabled"] = False
            debug["reason"] = f"runtime_unavailable:{self.langchain_runtime.reason}"
            return None, [], debug
        if not self.langchain_action_tools:
            debug["enabled"] = False
            debug["reason"] = "no_langchain_action_tools"
            return None, [], debug

        system_prompt = (
            "You are an action-tool orchestrator for TamaCoach chatbot. "
            "Use tools to classify and build action links.\n"
            "Rules:\n"
            "1) Always call detect_action_category_tool first.\n"
            "2) If category is empty, do not call build_action_items_tool.\n"
            "3) If category is non-empty, call build_action_items_tool with category and original user message.\n"
            "4) Return JSON only: {\"category\": \"\", \"should_action\": boolean}.\n"
        )
        payload, tool_logs = self.langchain_runtime.invoke_with_tools(
            system_prompt=system_prompt,
            user_prompt=f"user_message: {user_message}",
            tools=self.langchain_action_tools,
            temperature=0.0,
            max_tokens=240,
            max_rounds=2,
        )

        debug["used"] = bool(tool_logs)
        debug["tool_calls"] = len(tool_logs)

        category = ""
        action_items: list[dict[str, str]] = []
        for call in tool_logs:
            name = str(call.get("name", "")).strip()
            output = call.get("output")
            if name == "detect_action_category_tool":
                category = str(output or "").strip()
            elif name == "build_action_items_tool":
                action_items = self._normalize_action_items_payload(output)

        if not category and isinstance(payload, dict):
            # Trust only tool outputs for category; do not allow model-only category override.
            payload_actions = payload.get("actions")
            if not action_items:
                action_items = self._normalize_action_items_payload(payload_actions)

        if category and not action_items:
            # If model stops after category detection, execute second tool deterministically.
            try:
                action_items = self._normalize_action_items_payload(
                    build_action_items_tool(category=category, user_message=user_message)
                )
            except Exception:
                logger.exception("Fallback action tool execution failed", extra={"category": category})

        if not category and action_items:
            category = self._infer_category_from_action_items(action_items)

        debug["category"] = category
        debug["item_count"] = len(action_items)
        if not debug.get("reason"):
            debug["reason"] = "ok" if action_items else "no_action_items"

        return (category or None), action_items, debug

    @staticmethod
    def _normalize_action_items_payload(raw_payload: object) -> list[dict[str, str]]:
        if not isinstance(raw_payload, list):
            return []
        normalized: list[dict[str, str]] = []
        for raw_item in raw_payload:
            if not isinstance(raw_item, dict):
                continue
            category = str(raw_item.get("category", "")).strip()
            item_type = str(raw_item.get("type", "")).strip()
            label = str(raw_item.get("label", "")).strip()
            url = str(raw_item.get("url", "")).strip()
            if not (category and item_type and label and url):
                continue
            normalized.append(
                {
                    "category": category,
                    "type": item_type,
                    "label": label,
                    "url": url,
                }
            )
        return normalized

    @staticmethod
    def _infer_category_from_action_items(items: list[dict[str, str]]) -> str:
        for item in items:
            category = str(item.get("category", "")).strip()
            if category:
                return category
        return ""

    @staticmethod
    def _should_attempt_action_tool_calling(user_message: str) -> bool:
        return bool(str(user_message or "").strip())

    @staticmethod
    def _should_attempt_context_tool_calling(*, user_message: str, route_intent: str) -> bool:
        if route_intent not in {"APP_GENERAL", "ACTIVITY_RECOMMENDATION", "OFF_TOPIC"}:
            return False
        lowered = str(user_message or "").lower().strip()
        if not lowered:
            return False

        weather_tokens = ("날씨", "비 와", "비오", "온도", "기온", "weather")
        place_tokens = (
            "근처",
            "주변",
            "러닝코스",
            "러닝 코스",
            "체육시설",
            "헬스장",
            "서점",
            "도서관",
            "place",
            "nearby",
        )
        music_tokens = (
            "음악 추천",
            "노래 추천",
            "플레이리스트",
            "분위기",
            "집중 음악",
            "music recommendation",
            "playlist",
        )
        return any(token in lowered for token in (*weather_tokens, *place_tokens, *music_tokens))

    def _resolve_context_tools_via_tool_calling(self, *, user_message: str) -> tuple[str, dict[str, object]]:
        debug: dict[str, object] = {
            "enabled": bool(getattr(settings, "CHAT_CONTEXT_TOOLS_ENABLED", True)),
            "used": False,
            "reason": "not_attempted",
            "tool_calls": 0,
            "tools": [],
        }
        if not bool(getattr(settings, "CHAT_CONTEXT_TOOLS_ENABLED", True)):
            debug["reason"] = "disabled_by_setting"
            return "", debug
        if not (self.langchain_runtime.available and self.langchain_context_tools):
            debug["reason"] = "langchain_or_tools_unavailable"
            return "", debug

        system_prompt = (
            "You are a context-tools orchestrator for TamaCoach chatbot.\n"
            "Rules:\n"
            "1) Call only tools relevant to the user message.\n"
            "2) Use weather_tool for weather-dependent activity planning.\n"
            "3) Use place_search_tool for nearby running course/gym/bookstore search.\n"
            "4) Use music_recommendation_tool for mood/focus based track candidates.\n"
            "5) Return JSON only: {\"used_context_tools\": true}.\n"
        )

        payload, tool_logs = self.langchain_runtime.invoke_with_tools(
            system_prompt=system_prompt,
            user_prompt=f"user_message: {user_message}",
            tools=self.langchain_context_tools,
            temperature=0.0,
            max_tokens=260,
            max_rounds=3,
        )
        debug["used"] = bool(tool_logs)
        debug["tool_calls"] = len(tool_logs)

        blocks: list[str] = []
        used_tools: list[str] = []
        for call in tool_logs:
            name = str(call.get("name", "")).strip()
            output = call.get("output")
            if name not in {"weather_tool", "place_search_tool", "music_recommendation_tool"}:
                continue
            if not isinstance(output, dict):
                continue
            used_tools.append(name)
            block_name = name.replace("_tool", "").upper() + "_RESULT"
            blocks.append(f"{block_name}:\n{json.dumps(output, ensure_ascii=False)}")

        if blocks:
            debug["reason"] = "tool_call_ok"
            debug["tools"] = used_tools
            return "\n\n".join(blocks), debug

        if isinstance(payload, dict) and payload:
            debug["reason"] = "payload_only_no_tool_log"
            return f"CONTEXT_TOOLS_RESULT:\n{json.dumps(payload, ensure_ascii=False)}", debug

        debug["reason"] = "no_tool_output"
        return "", debug

    def _should_attempt_web_search(
        self,
        *,
        user_message: str,
        route_intent: str,
        action_category: str | None,
        policy,
    ) -> bool:
        if not bool(getattr(self.web_search_service, "enabled", False)):
            return False
        if not policy_prefers_tools(policy):
            return False
        if action_category is not None:
            return False
        if route_intent not in {"APP_GENERAL", "OFF_TOPIC"}:
            return False
        lowered = str(user_message or "").lower().strip()
        if not lowered:
            return False
        intent_tokens = (
            "추천",
            "추천해줘",
            "추천해 줘",
            "검색",
            "찾아",
            "어디서",
            "브랜드",
            "코디",
            "어울리는",
            "뭐 살",
            "뭐 있어",
            "뭐있어",
            "뭐 입",
            "뭐입",
            "구매",
            "비교",
            "review",
            "best",
        )
        topic_tokens = (
            "옷",
            "패션",
            "브랜드",
            "코디",
            "신발",
            "가방",
            "아우터",
            "상의",
            "하의",
            "fashion",
            "clothes",
            "outfit",
        )
        has_topic = any(token in lowered for token in topic_tokens)
        has_intent = any(token in lowered for token in intent_tokens)
        question_markers = ("?", "어때", "괜찮", "알려", "추천", "뭐")
        has_question_signal = any(token in lowered for token in question_markers)
        return has_topic and (has_intent or has_question_signal)

    @staticmethod
    def _select_web_search_items_for_response(
        *,
        user_message: str,
        items: list[dict[str, str]],
        category: str,
        max_items: int = 3,
    ) -> list[dict[str, str]]:
        if not items:
            return []
        safe_max = max(1, min(int(max_items), 5))
        scored = [
            (
                ChatService._score_web_search_item(
                    user_message=user_message,
                    item=item,
                    category=category,
                ),
                idx,
                item,
            )
            for idx, item in enumerate(items)
        ]
        scored.sort(key=lambda row: (-row[0], row[1]))
        return [row[2] for row in scored[:safe_max]]

    @staticmethod
    def _score_web_search_item(*, user_message: str, item: dict[str, str], category: str) -> int:
        text = " ".join(
            [
                str(item.get("title", "")),
                str(item.get("snippet", "")),
                str(item.get("source", "")),
            ]
        ).lower()
        query_text = str(user_message or "").lower()
        query_tokens = [token for token in re.findall(r"[0-9a-zA-Z가-힣]{2,}", query_text) if token not in {"추천", "해줘", "해", "줘"}]

        score = 0
        for token in query_tokens:
            if token in text:
                score += 2

        source = str(item.get("source", "")).lower()
        if category == "fashion":
            preferred_domains = (
                "musinsa",
                "29cm",
                "wconcept",
                "zigzag",
                "ably",
                "ssfshop",
            )
            if any(domain in source for domain in preferred_domains):
                score += 6
            fashion_tokens = ("코디", "스타일", "룩", "fashion", "outfit", "브랜드")
            if any(token in text for token in fashion_tokens):
                score += 3
        return score

    @staticmethod
    def _infer_web_search_category(user_message: str) -> str:
        lowered = str(user_message or "").lower()
        fashion_tokens = ("옷", "패션", "브랜드", "코디", "신발", "가방", "outfit", "fashion", "clothes")
        if any(token in lowered for token in fashion_tokens):
            return "fashion"
        music_tokens = ("노래", "음악", "music", "song", "playlist")
        if any(token in lowered for token in music_tokens):
            return "music"
        return "general"

    def _resolve_web_search_via_tool_calling(self, *, user_message: str) -> tuple[list[dict[str, str]], dict[str, object]]:
        category = self._infer_web_search_category(user_message)
        debug: dict[str, object] = {
            "enabled": bool(getattr(self.web_search_service, "enabled", False)),
            "used": False,
            "reason": "not_attempted",
            "item_count": 0,
            "category": category,
            "tool_calls": 0,
        }
        items: list[dict[str, str]] = []

        if self.langchain_runtime.available and self.langchain_web_tools:
            system_prompt = (
                "You are a web-search orchestrator for TamaCoach chatbot.\n"
                "Rules:\n"
                "1) Always call web_search_tool once.\n"
                "2) Use provided category and original user query.\n"
                "3) Return JSON only: {\"used_web_search\": true}.\n"
            )
            payload, tool_logs = self.langchain_runtime.invoke_with_tools(
                system_prompt=system_prompt,
                user_prompt=f"user_message: {user_message}\ncategory: {category}",
                tools=self.langchain_web_tools,
                temperature=0.0,
                max_tokens=220,
                max_rounds=2,
            )
            debug["used"] = bool(tool_logs)
            debug["tool_calls"] = len(tool_logs)

            for call in tool_logs:
                if str(call.get("name", "")).strip() != "web_search_tool":
                    continue
                output = call.get("output")
                if isinstance(output, dict):
                    raw_items = output.get("items", [])
                    items = self._normalize_web_search_items(raw_items)
                    break
            if not items and isinstance(payload, dict):
                items = self._normalize_web_search_items(payload.get("items", []))

        if not items:
            try:
                items = self._normalize_web_search_items(
                    self.web_search_service.search(query=user_message, category=category, limit=5)
                )
                debug["reason"] = "fallback_direct_search"
            except Exception:
                logger.exception("Direct web search fallback failed")
                debug["reason"] = "fallback_failed"
                items = []
        else:
            debug["reason"] = "tool_call_ok"

        debug["item_count"] = len(items)
        return items, debug

    @staticmethod
    def _normalize_web_search_items(raw_payload: object) -> list[dict[str, str]]:
        if not isinstance(raw_payload, list):
            return []
        normalized: list[dict[str, str]] = []
        for raw_item in raw_payload:
            if not isinstance(raw_item, dict):
                continue
            title = str(raw_item.get("title", "")).strip()
            url = str(raw_item.get("url", "")).strip()
            snippet = str(raw_item.get("snippet", "")).strip()
            source = str(raw_item.get("source", "")).strip()
            if not title or not url:
                continue
            if not (url.startswith("http://") or url.startswith("https://")):
                continue
            normalized.append(
                {
                    "title": title,
                    "url": url,
                    "snippet": snippet,
                    "source": source,
                }
            )
        return normalized[:10]

    @staticmethod
    def _build_web_search_reply(*, user_message: str, items: list[dict[str, str]], category: str) -> str:
        title = "## 웹 검색 결과 (POC)"
        intro = "요청하신 내용을 기준으로 바로 확인 가능한 링크를 모았어요."
        if category == "fashion":
            title = "## 패션 추천 후보 (POC)"
            intro = "요청 내용에 맞춰 먼저 볼 만한 후보 3개를 골랐어요."
        lines = [
            title,
            "",
            intro,
            "",
        ]
        for item in items[:3]:
            title = str(item.get("title", "")).strip() or "검색 결과"
            url = str(item.get("url", "")).strip()
            snippet = str(item.get("snippet", "")).strip()
            source = str(item.get("source", "")).strip()
            source_suffix = f" ({source})" if source else ""
            line = f"- [{title}]({url}){source_suffix}"
            if snippet:
                line += f" · {snippet[:120]}"
            lines.append(line)
        lines.extend(
            [
                "",
                "예산/스타일/사이즈를 알려주시면 후보를 더 좁혀드릴게요.",
            ]
        )
        return "\n".join(lines).strip()

    def _resolve_tools_context(
        self,
        *,
        tool_names: tuple[str, ...] | list[str],
        user_message: str,
        personal_context: str,
    ) -> tuple[str, dict[str, object]]:
        normalized_tools: list[str] = []
        for tool_name in tool_names:
            key = str(tool_name or "").strip().lower()
            if key in {"catalog", "profile"} and key not in normalized_tools:
                normalized_tools.append(key)

        if not normalized_tools:
            return "", {"name": "none", "tool_chain": []}

        context_blocks: list[str] = []
        merged_debug: dict[str, object] = {
            "name": "+".join(normalized_tools),
            "tool_chain": normalized_tools,
        }

        for tool_name in normalized_tools:
            if tool_name == "catalog":
                context_text, debug_payload = self._resolve_tool_context(user_message=user_message)
            else:
                context_text, debug_payload = self._resolve_profile_tool_context(personal_context=personal_context)

            if context_text:
                context_blocks.append(context_text)
            merged_debug[tool_name] = debug_payload

            if tool_name == "catalog":
                merged_debug["category"] = str(debug_payload.get("category", ""))
                merged_debug["item_count"] = int(debug_payload.get("item_count", 0))
                merged_debug["items"] = debug_payload.get("items", [])

        return "\n\n".join(context_blocks), merged_debug

    @staticmethod
    def _resolve_profile_tool_context(*, personal_context: str) -> tuple[str, dict[str, object]]:
        normalized = str(personal_context or "").strip()
        if not normalized:
            return "", {"name": "profile", "item_count": 0}

        payload = {
            "type": "profile_context",
            "content": normalized,
        }
        return f"PROFILE_TOOL_RESULT:\n{json.dumps(payload, ensure_ascii=False)}", {
            "name": "profile",
            "item_count": 1,
            "content_length": len(normalized),
        }

    def _resolve_tool_context(self, *, user_message: str) -> tuple[str, dict[str, object]]:
        category = infer_catalog_category(user_message or "")
        if not category:
            return "", {"name": "catalog", "category": "", "item_count": 0}

        try:
            items = self.catalog_service.search(category=category, query=user_message, limit=5)
        except Exception:
            logger.exception("Catalog tool failed")
            return "", {"name": "catalog", "category": category, "item_count": 0}

        normalized_items: list[dict[str, str]] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            normalized_items.append(
                {
                    "title": str(item.get("title", "")).strip(),
                    "subtitle": str(item.get("subtitle", "")).strip(),
                    "summary": str(item.get("summary", "")).strip(),
                    "source_url": str(item.get("source_url", "")).strip(),
                    "provider": str(item.get("provider", "")).strip(),
                }
            )

        if category == "fashion" and normalized_items:
            lowered = str(user_message or "").lower()
            preferred_provider = "musinsa" if ("무신사" in lowered or "musinsa" in lowered) else ""
            reranked = rerank_catalog_items(
                items=normalized_items,
                user_message=user_message,
                category="fashion",
                preferred_provider=preferred_provider,
                top_k=5,
            )
            normalized_items = [item for item in reranked if isinstance(item, dict)]

        tool_payload = {
            "type": "catalog_results",
            "category": category,
            "query": user_message,
            "items": normalized_items,
        }
        return json.dumps(tool_payload, ensure_ascii=False), {
            "name": "catalog",
            "category": category,
            "item_count": len(normalized_items),
            "items": normalized_items,
        }

    @staticmethod
    def _build_catalog_no_result_reply(*, category: str) -> str:
        if category == "game":
            return (
                "원하는 게임을 바로 찾지 못했어요.\n\n"
                "게임 이름이나 장르(예: 액션, 로그라이크, 스포츠)로 다시 요청해 주시면 "
                "후보를 더 정확히 찾아드릴게요."
            )
        if category == "music":
            return (
                "원하는 노래/음악 후보를 바로 찾지 못했어요.\n\n"
                "장르(예: 발라드, 힙합, 팝), 상황(운동, 집중, 휴식), 분위기(차분, 신나는) 중 "
                "한두 가지를 알려주시면 후보를 더 정확히 찾아드릴게요."
            )
        if category == "fashion":
            return (
                "원하는 패션/의류 후보를 바로 찾지 못했어요.\n\n"
                "스타일(예: 미니멀, 캐주얼), 아이템(예: 아우터, 신발), 예산을 알려주시면 "
                "후보를 더 정확히 좁혀드릴게요."
            )
        return (
            "원하는 책을 바로 찾지 못했어요.\n\n"
            "주제나 키워드(예: 자기계발, 소설, 심리, 개발사)로 다시 요청해 주시면 "
            "후보를 더 정확히 찾아드릴게요."
        )

    @staticmethod
    def _build_fashion_actions_from_catalog_items(items: list[dict[str, str]]) -> list[dict[str, str]]:
        actions: list[dict[str, str]] = []
        seen_urls: set[str] = set()
        for item in items[:5]:
            url = str(item.get("source_url", "")).strip()
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            title = str(item.get("title", "상품 후보")).strip() or "상품 후보"
            subtitle = str(item.get("subtitle", "")).strip()
            label = f"{title} · {subtitle}에서 보기" if subtitle else f"{title} 보기"
            actions.append(
                {
                    "category": "fashion_pick",
                    "type": "open_url",
                    "label": label,
                    "url": url,
                }
            )
        return actions

    @staticmethod
    def _build_fashion_catalog_reply(*, user_message: str, items: list[dict[str, str]]) -> str:
        lines = [
            "## 무신사/패션 상품 후보",
            "",
            "요청하신 스타일 기준으로 바로 볼 수 있는 후보를 골랐어요.",
            "",
        ]
        for item in items[:5]:
            title = str(item.get("title", "상품 후보")).strip() or "상품 후보"
            summary = str(item.get("summary", "")).strip()
            url = str(item.get("source_url", "")).strip()
            line = f"- **{title}**"
            if url:
                line += f" — [바로 보기]({url})"
            if summary:
                line += f" · {summary[:120]}"
            lines.append(line)

        lines.extend(
            [
                "",
                "원하면 예산/사이즈/선호 핏(슬림·레귤러·오버핏)을 알려주세요. 후보를 더 좁혀드릴게요.",
            ]
        )
        return "\n".join(lines).strip()

    @staticmethod
    def _build_action_reply(*, action_category: str, actions: list[dict[str, str]]) -> str:
        title_map = {
            "movie_booking": "영화 상영관/OTT 확인 링크를 준비했어요.",
            "book_purchase": "도서 구매 링크를 준비했어요.",
            "game_install": "게임 설치/스토어 링크를 준비했어요.",
            "music_play": "음악 재생/검색 링크를 준비했어요.",
        }
        title = title_map.get(action_category, "요청하신 실행 링크를 준비했어요.")

        lines = [title, "", "아래 링크로 바로 진행할 수 있어요:"]
        if action_category == "movie_booking":
            lines.insert(2, "상영 중이 아니면 OTT 검색 링크로 바로 확인해 보세요.")
            lines.insert(3, "")
        for item in actions[:5]:
            label = str(item.get("label", "바로가기")).strip() or "바로가기"
            url = str(item.get("url", "")).strip()
            if not url:
                continue
            lines.append(f"- [{label}]({url})")
        return "\n".join(lines).strip()

    def _should_apply_media_fact_guard(
        self,
        *,
        user_message: str,
        retrieved_chunks: list,
        tool_debug: dict[str, object],
    ) -> bool:
        if not self._is_media_fact_query(user_message):
            return False
        if retrieved_chunks:
            return False
        if int(tool_debug.get("item_count", 0)) > 0:
            return False
        return True

    @staticmethod
    def _is_media_fact_query(message: str) -> bool:
        lowered = (message or "").lower()
        fact_tokens = (
            "무슨 내용",
            "내용이야",
            "줄거리",
            "원작",
            "스토리",
            "어떤 이야기",
            "설정",
            "작품 설명",
            "plot",
            "synopsis",
            "origin",
        )
        return any(token in lowered for token in fact_tokens)

    @staticmethod
    def _build_unverified_media_reply(*, user_message: str) -> str:
        topic = ChatService._extract_media_topic(user_message)
        if topic:
            return (
                f"{topic}의 원작/줄거리 정보는 현재 근거 컨텍스트에서 검증되지 않아 단정하지 않겠습니다.\n\n"
                "정확한 정보가 필요하면 공식 소개 페이지나 신뢰 가능한 출처로 확인해 주세요. "
                "원하면 검색 키워드를 정리해드릴게요."
            )
        return (
            "해당 작품의 원작/줄거리 정보는 현재 근거 컨텍스트에서 검증되지 않아 단정하지 않겠습니다.\n\n"
            "정확한 정보가 필요하면 공식 소개 페이지나 신뢰 가능한 출처로 확인해 주세요. "
            "원하면 검색 키워드를 정리해드릴게요."
        )

    @staticmethod
    def _build_verified_media_reply(*, fact: dict[str, str]) -> str:
        title = str(fact.get("title", "")).strip() or "작품"
        summary = re.sub(r"\s+", " ", str(fact.get("summary", "")).strip())
        if len(summary) > 500:
            summary = summary[:497].rstrip() + "..."
        source_url = str(fact.get("source_url", "")).strip()
        provider = str(fact.get("provider", "")).strip()

        lines = [f"**{title}** 정보예요.", "", summary]
        if source_url:
            lines.extend(["", f"출처: [{provider or 'reference'}]({source_url})"])
        return "\n".join(lines).strip()

    @staticmethod
    def _extract_media_topic(message: str) -> str:
        text = re.sub(r"\s+", " ", str(message or "").strip())
        text = re.sub(
            r"(무슨 내용이야\??|무슨 내용\??|줄거리 알려줘\??|줄거리\??|원작이 뭐야\??|원작\??|스토리\??)",
            " ",
            text,
            flags=re.IGNORECASE,
        )
        text = re.sub(r"\s+", " ", text).strip(" ?!.")
        return text[:80]

    def _update_difficulty(self, *, user_id: int, message: str) -> None:
        lowered = message.lower()
        difficulty = "medium"
        if any(token in lowered for token in ("hard", "harder", "high")):
            difficulty = "hard"
        elif any(token in lowered for token in ("easy", "easier", "low")):
            difficulty = "easy"
        self.quest_service.set_preferred_difficulty(user_id=user_id, difficulty=difficulty)

    def _build_personal_analysis_context(self, *, user_id: int) -> str:
        try:
            from analysis.models import AnalysisResult

            latest = AnalysisResult.objects.filter(user_id=user_id).order_by("-created_at").first()
        except Exception:
            logger.exception("Failed to load personal analysis context", extra={"user_id": user_id})
            return ""

        if latest is None:
            return ""

        lines: list[str] = []
        if latest.character_name:
            lines.append(f"- character_name: {self._clip_text(latest.character_name, 120)}")
        if latest.summary:
            lines.append(f"- summary: {self._clip_text(latest.summary, 900)}")
        if latest.tendency_personality:
            lines.append(f"- tendency_personality: {self._clip_text(latest.tendency_personality, 900)}")
        if latest.tendency_behavior_pattern:
            lines.append(f"- tendency_behavior_pattern: {self._clip_text(latest.tendency_behavior_pattern, 900)}")
        if latest.preference_likes:
            lines.append(f"- preference_likes: {self._clip_text(latest.preference_likes, 600)}")
        if latest.preference_dislikes:
            lines.append(f"- preference_dislikes: {self._clip_text(latest.preference_dislikes, 600)}")
        if latest.coaching_tips:
            lines.append(f"- coaching_tips: {self._clip_text(latest.coaching_tips, 600)}")

        if not lines:
            return ""

        return (
            "PERSONAL_ANALYSIS_CONTEXT:\n"
            "Use this as user-specific profile information when answering personal tendency/personality questions.\n"
            + "\n".join(lines)
        )

    def _build_weekly_summary_context(self, *, user_id: int) -> str:
        try:
            from quests.models import UserQuest
        except Exception:
            logger.exception("Failed to import UserQuest for weekly context", extra={"user_id": user_id})
            return ""

        since = timezone.now() - timedelta(days=7)
        qs = UserQuest.objects.filter(user_id=user_id, created_at__gte=since).select_related("quest_template").order_by("-created_at")
        total = qs.count()
        if total == 0:
            return ""

        completed = qs.filter(status="completed").count()
        in_progress = qs.filter(status="in_progress").count()
        pending = qs.filter(status="pending").count()
        completion_rate = round((completed / total) * 100, 1)

        recent_lines: list[str] = []
        for item in qs[:5]:
            title = getattr(item.quest_template, "title", "") if item.quest_template else ""
            recent_lines.append(f"- {title or 'quest'} | status={item.status}")

        return (
            "WEEKLY_CONTEXT:\n"
            f"- total={total}\n"
            f"- completed={completed}\n"
            f"- in_progress={in_progress}\n"
            f"- pending={pending}\n"
            f"- completion_rate={completion_rate}\n"
            "- recent_quests:\n"
            + ("\n".join(recent_lines) if recent_lines else "- none")
        )

    @staticmethod
    def _clip_text(value: str, limit: int) -> str:
        normalized = re.sub(r"\s+", " ", str(value or "")).strip()
        if len(normalized) <= limit:
            return normalized
        return normalized[: limit - 3].rstrip() + "..."

    @staticmethod
    def _merge_context(*, base_context: str, personal_context: str) -> str:
        stripped = base_context.strip()
        if not stripped or stripped == "No external knowledge used.":
            return personal_context
        return f"{stripped}\n\n{personal_context}"

    @staticmethod
    def _is_greeting(message: str) -> bool:
        lowered = message.lower().strip()
        return any(token in lowered for token in ("\uc548\ub155", "\ud558\uc774", "hello", "hi", "hey", "\ubc18\uac00"))

    @staticmethod
    def _is_identity_question(message: str) -> bool:
        lowered = message.lower().strip()
        return any(
            token in lowered
            for token in ("who are you", "who r you", "\ub108 \ub204\uad6c", "\ub108\ub294 \ub204\uad6c", "\ub2f9\uc2e0\uc740 \ub204\uad6c", "\uc815\uccb4")
        )

    @staticmethod
    def _is_personality_question(message: str) -> bool:
        lowered = message.lower().strip()
        return any(token in lowered for token in ("personality", "tendency", "\uc131\ud5a5", "\uc131\uaca9", "\ub0b4 \uc131\ud5a5", "\ub0b4 \uc131\uaca9"))

    @staticmethod
    def _is_personal_activity_recommendation_question(message: str) -> bool:
        lowered = message.lower().strip()
        recommendation_tokens = (
            "\ud65c\ub3d9 \ucd94\ucc9c",
            "\uc2b5\uad00 \ucd94\ucc9c",
            "\ucd94\ucc9c\ud574\uc918",
            "\ucd94\ucc9c\ud574 \uc918",
            "\ubb58 \ud558\uba74",
            "\ubb34\uc5c7\uc744 \ud558\uba74",
            "\ub9d0\uace0",
            "\ub2e4\ub978 \uac70",
            "\ub2e4\ub978 \uc6b4\ub3d9",
            "\ub2e4\ub978 \ud65c\ub3d9",
            "what should i do",
            "activity recommendation",
            "habit recommendation",
            "recommend activity",
            "recommend habit",
        )
        activity_tokens = ("\ud65c\ub3d9", "\uc6b4\ub3d9", "\uc2b5\uad00", "\ub8e8\ud2f4", "\ucde8\ubbf8")
        profile_tokens = ("\ub0b4", "\uc800", "\uc131\ud5a5", "\uc131\uaca9", "personality", "tendency", "based on me")
        has_recommendation = any(token in lowered for token in recommendation_tokens)
        has_activity_topic = any(token in lowered for token in activity_tokens)
        has_profile_signal = any(token in lowered for token in profile_tokens)
        return has_recommendation and (has_profile_signal or has_activity_topic)

    @staticmethod
    def _is_weekly_review_question(message: str) -> bool:
        lowered = message.lower().strip()
        return any(
            token in lowered
            for token in (
                "\uc8fc\uac04 \ub9ac\ubdf0",
                "\uc8fc\uac04 \ud68c\uace0",
                "\uc774\ubc88\uc8fc \uc815\ub9ac",
                "weekly review",
                "weekly summary",
                "week recap",
            )
        )

    @staticmethod
    def _is_quest_help_request(message: str) -> bool:
        lowered = message.lower().strip()
        quest_tokens = (
            "quest",
            "step",
            "\ud018\uc2a4\ud2b8",
            "\ub2e8\uacc4",
            "\ud018\uc2a4\ud2b8 \uc9c4\ud589",
            "\ub2e4\uc74c \ub2e8\uacc4",
            "\uc624\ub298 \ud018\uc2a4\ud2b8",
            "\ud65c\uc131 \ud018\uc2a4\ud2b8",
        )
        help_tokens = (
            "help",
            "hint",
            "how",
            "\ub3c4\uc6c0",
            "\ub3c4\uc640",
            "\ud78c\ud2b8",
            "\uc5b4\ub5bb\uac8c",
            "\ub9c9\ud614",
            "\uc5b4\ub824\uc6cc",
            "\ubabb\ud558\uaca0\uc5b4",
        )
        has_quest = any(token in lowered for token in quest_tokens)
        has_help = any(token in lowered for token in help_tokens)
        return has_quest and has_help

    @classmethod
    def _normalize_response_payload(cls, payload: dict) -> dict:
        payload["reply"] = cls._normalize_branding_text(str(payload.get("reply", "")))
        payload["reply"] = cls._strip_invalid_surrogates(payload["reply"])
        payload["citations"] = []
        actions = payload.get("actions", [])
        payload["actions"] = actions if isinstance(actions, list) else []
        return payload

    @staticmethod
    def _normalize_source(source: str) -> str:
        normalized = re.sub(r"damacoach", "tamacoach", source, flags=re.IGNORECASE)
        normalized = re.sub(r"\btama\s*coach\b", "tamacoach", normalized, flags=re.IGNORECASE)
        return normalized

    @staticmethod
    def _normalize_branding_text(text: str) -> str:
        normalized = ChatService._strip_invalid_surrogates(text).strip()
        normalized = re.sub(r"^```(?:json)?\s*", "", normalized, flags=re.IGNORECASE)
        normalized = re.sub(r"\s*```$", "", normalized, flags=re.IGNORECASE)
        normalized = re.sub(r"^`{1,3}\s*json\s*", "", normalized, flags=re.IGNORECASE)
        normalized = re.sub(r"^`{1,3}", "", normalized)
        normalized = re.sub(r"`{1,3}$", "", normalized)

        reply_match = re.search(r'"reply"\s*:\s*"((?:\\.|[^"\\])*)"', normalized, flags=re.DOTALL)
        if reply_match:
            try:
                normalized = json.loads(f'"{reply_match.group(1)}"')
            except json.JSONDecodeError:
                normalized = reply_match.group(1).replace("\\n", "\n").strip()
        else:
            escaped_reply_match = re.search(r'\\"reply\\"\s*:\s*\\"((?:\\\\.|[^"\\\\])*)\\"', normalized, flags=re.DOTALL)
            if escaped_reply_match:
                normalized = escaped_reply_match.group(1).replace("\\\\n", "\n").replace('\\"', '"').strip()

        normalized = re.sub(r'^\{\s*(?:"reply"|reply|\\\"reply\\\")\s*:\s*', "", normalized, flags=re.IGNORECASE)
        if normalized.startswith('"'):
            normalized = normalized[1:]
        if normalized.startswith('\\"') and len(normalized) >= 2:
            normalized = normalized[2:]
        normalized = re.sub(
            r'"\s*,\s*(?:"citations"|citations|\\\"citations\\\")\s*:\s*.*$',
            "",
            normalized,
            flags=re.IGNORECASE | re.DOTALL,
        )
        normalized = re.sub(r"\s*\}\s*$", "", normalized)

        normalized = re.sub(r"\[\s*sources?\s*\].*$", "", normalized, flags=re.IGNORECASE | re.DOTALL)
        normalized = re.sub(r"(?:^|\n)\s*\d+\.\s*(?:source\s*:)?\s*(?:s3://|https?://)\S+", "", normalized, flags=re.IGNORECASE)
        normalized = re.sub(r"(?:^|\n)\s*source\s*:\s*\S+", "", normalized, flags=re.IGNORECASE)
        normalized = re.sub(r"da\s*ma\s*coach", "\ub2e4\ub9c8\ucf54\uce58", normalized, flags=re.IGNORECASE)
        normalized = re.sub(r"tama\s*coach", "\ub2e4\ub9c8\ucf54\uce58", normalized, flags=re.IGNORECASE)
        normalized = re.sub(r"tamacoach", "\ub2e4\ub9c8\ucf54\uce58", normalized, flags=re.IGNORECASE)
        normalized = re.sub(r"\btama\b", "\ub2e4\ub9c8\ucf54\uce58", normalized, flags=re.IGNORECASE)
        normalized = re.sub(r"damacoach", "\ub2e4\ub9c8\ucf54\uce58", normalized, flags=re.IGNORECASE)
        normalized = re.sub(
            r"(?:^|\n)\s*\ud83d\ude0a?\s*\ub2e4\ub9c8\ucf54\uce58\ub294[^.\n]*\uc804\ubb38\s*\uc11c\ube44\uc2a4[^.\n]*(?:[.,]|$)",
            "\n",
            normalized,
            flags=re.IGNORECASE,
        )
        normalized = re.sub(
            r"(?:^|\n)\s*[^.\n]*\uc8fc\uc694\s*\uae30\ub2a5\s*\ubc94\uc704\ub97c[^.\n]*(?:[.,]|$)",
            "\n",
            normalized,
            flags=re.IGNORECASE,
        )
        normalized = re.sub(
            r"(?:^|\n)\s*[^.\n]*\ucda9\ubd84\ud55c\s*\uc815\ubcf4\ub97c\s*\ub4dc\ub9ac\uae30\s*\uc5b4\ub835[^.\n]*(?:[.,]|$)",
            "\n",
            normalized,
            flags=re.IGNORECASE,
        )
        normalized = re.sub(
            r"(?:^|\n)\s*[^.\n]*\uc804\ubb38\s*\uc11c\ube44\uc2a4\uac00\s*\uc544\ub2c8[^.\n]*(?:[.,]|$)",
            "\n",
            normalized,
            flags=re.IGNORECASE,
        )
        normalized = re.sub(
            r"(?:^|\n)\s*[^.\n]*\uc9c0\uc6d0\ud558\uc9c0\s*\uc54a\ub294\s*\uae30\ub2a5[^.\n]*(?:[.,]|$)",
            "\n",
            normalized,
            flags=re.IGNORECASE,
        )
        normalized = re.sub(
            r"(?:^|\n)\s*[^.\n]*\uae30\ub2a5\s*\ubc94\uc704\s*\ubc16[^.\n]*(?:[.,]|$)",
            "\n",
            normalized,
            flags=re.IGNORECASE,
        )
        normalized = ChatService._flatten_shopping_markdown_lists(normalized)
        normalized = re.sub(r"\n{3,}", "\n\n", normalized).strip()
        normalized = ChatService._strip_invalid_surrogates(normalized)
        return ChatService._ensure_readable_paragraphs(normalized)

    @staticmethod
    def _strip_invalid_surrogates(text: str) -> str:
        # Some model outputs occasionally contain broken surrogate code points,
        # which raise UnicodeEncodeError on JSON serialization.
        return re.sub(r"[\ud800-\udfff]", "", str(text or ""))

    @staticmethod
    def _flatten_shopping_markdown_lists(text: str) -> str:
        """
        Normalize shopping recommendation markdown from mixed nested list format
        into single-level bullet format for stable mobile rendering.
        """
        lines = str(text or "").splitlines()
        output: list[str] = []
        i = 0
        while i < len(lines):
            current = lines[i].strip()
            brand_match = re.match(r"^\d+\.\s+\*\*브랜드:\*\*\s*(.+)$", current)
            if not brand_match:
                output.append(lines[i])
                i += 1
                continue

            brand = brand_match.group(1).strip()
            product_name = ""
            summary = ""
            link = ""
            j = i + 1
            while j < len(lines):
                candidate = lines[j].strip()
                if not candidate:
                    j += 1
                    continue
                if re.match(r"^\d+\.\s+\*\*브랜드:\*\*", candidate):
                    break
                if candidate.startswith("## "):
                    break
                if candidate.startswith("### "):
                    break

                if candidate.startswith("- **상품명:**"):
                    product_name = candidate[len("- **상품명:**") :].strip()
                elif candidate.startswith("- [바로 보기]("):
                    link = candidate[2:].strip()
                elif candidate.startswith("- "):
                    summary = candidate[2:].strip()
                elif summary:
                    summary = f"{summary} {candidate}".strip()
                j += 1

            detail_parts = [f"**브랜드:** {brand}"]
            if product_name:
                detail_parts.append(f"**상품명:** {product_name}")
            if summary:
                detail_parts.append(f"요약: {summary}")
            if link:
                detail_parts.append(link)
            output.append("- " + " · ".join(detail_parts))
            i = j

        return "\n".join(output)

    @staticmethod
    def _ensure_readable_paragraphs(text: str) -> str:
        compact = re.sub(r"[ \t]+", " ", text).strip()
        compact = re.sub(r"\n{3,}", "\n\n", compact)
        if not compact:
            return compact
        if "\n" in compact:
            return compact

        sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", compact) if part.strip()]
        if len(sentences) >= 3:
            pivot = max(1, min(len(sentences) - 1, len(sentences) // 2))
            first = " ".join(sentences[:pivot]).strip()
            second = " ".join(sentences[pivot:]).strip()
            if first and second:
                return f"{first}\n\n{second}"

        if len(compact) > 140:
            midpoint = len(compact) // 2
            split_at = compact.rfind(" ", 0, midpoint + 20)
            if split_at <= 0:
                split_at = midpoint
            first = compact[:split_at].strip()
            second = compact[split_at:].strip()
            if first and second:
                return f"{first}\n\n{second}"
        return compact








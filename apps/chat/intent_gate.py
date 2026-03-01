from __future__ import annotations

from typing import Any

try:
    from langchain_core.tools import tool

    _LANGCHAIN_TOOL_AVAILABLE = True
except Exception:  # pragma: no cover - optional runtime dependency
    _LANGCHAIN_TOOL_AVAILABLE = False

    def tool(*_args, **_kwargs):  # type: ignore[no-redef]
        def _decorator(func):
            return func

        return _decorator


def gate_intent(
    *,
    user_message: str,
    routed_intent: str = "",
    catalog_category: str = "",
    wants_personal_recommendation: bool = False,
) -> dict[str, Any]:
    lowered = str(user_message or "").lower().strip()
    normalized_routed_intent = str(routed_intent or "").strip().upper()
    normalized_category = str(catalog_category or "").strip().lower()

    fashion_tokens = (
        "옷",
        "패션",
        "코디",
        "스타일",
        "무신사",
        "브랜드",
        "상의",
        "하의",
        "아우터",
        "신발",
        "outfit",
        "fashion",
    )
    shopping_tokens = (
        "추천",
        "추천해줘",
        "추천해 줘",
        "찾아줘",
        "골라줘",
        "구매",
        "살까",
        "뭐 입",
        "어울리는",
    )
    activity_tokens = (
        "활동",
        "운동",
        "습관",
        "루틴",
        "취미",
        "activity",
        "habit",
        "workout",
    )

    is_fashion_topic = normalized_category == "fashion" or any(token in lowered for token in fashion_tokens)
    is_shopping_request = any(token in lowered for token in shopping_tokens)
    is_activity_request = any(token in lowered for token in activity_tokens)

    if is_fashion_topic and (is_shopping_request or normalized_category == "fashion"):
        return {
            "intent": "CATALOG_SEARCH",
            "category": "fashion",
            "reason": "fashion_shopping_priority",
            "confidence": 1.0,
            "should_override": normalized_routed_intent != "CATALOG_SEARCH",
        }

    if wants_personal_recommendation and is_activity_request:
        return {
            "intent": "ACTIVITY_RECOMMENDATION",
            "category": "",
            "reason": "personal_activity_priority",
            "confidence": 0.95,
            "should_override": normalized_routed_intent != "ACTIVITY_RECOMMENDATION",
        }

    return {
        "intent": normalized_routed_intent or "OFF_TOPIC",
        "category": normalized_category,
        "reason": "keep_router_intent",
        "confidence": 0.5,
        "should_override": False,
    }


@tool("intent_gate_tool")
def intent_gate_tool(
    user_message: str,
    routed_intent: str = "",
    catalog_category: str = "",
    wants_personal_recommendation: bool = False,
) -> dict[str, Any]:
    """
    Decide final intent for ambiguous messages.
    """
    return gate_intent(
        user_message=str(user_message or ""),
        routed_intent=str(routed_intent or ""),
        catalog_category=str(catalog_category or ""),
        wants_personal_recommendation=bool(wants_personal_recommendation),
    )


def build_langchain_intent_tools() -> list[Any]:
    if not _LANGCHAIN_TOOL_AVAILABLE:
        return []
    return [intent_gate_tool]


__all__ = [
    "gate_intent",
    "intent_gate_tool",
    "build_langchain_intent_tools",
]

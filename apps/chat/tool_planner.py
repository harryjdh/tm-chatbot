from __future__ import annotations

from dataclasses import dataclass

from apps.chat.tools.catalog import infer_catalog_category, is_catalog_search_request


@dataclass(frozen=True, slots=True)
class ToolPlan:
    tool_names: tuple[str, ...]
    override_intent: str | None
    reason: str


class ToolPlanner:
    _profile_tokens = (
        "성향",
        "mbti",
        "나한테 맞는",
        "내게 맞는",
        "내 성격",
        "내 성향",
        "personality",
    )
    _activity_tokens = (
        "활동",
        "루틴",
        "습관",
        "추천",
        "recommend",
    )

    def plan(
        self,
        *,
        user_message: str,
        routed_intent: str,
        policy_tool: str,
    ) -> ToolPlan:
        message = str(user_message or "").lower()
        has_catalog_signal = bool(infer_catalog_category(message)) and is_catalog_search_request(message)
        has_profile_signal = self._needs_profile_context(message)
        has_activity_signal = self._is_activity_recommendation(message)

        tool_chain: list[str] = []
        override_intent: str | None = None
        reasons: list[str] = []

        if has_catalog_signal:
            tool_chain.append("catalog")
            override_intent = "CATALOG_SEARCH"
            reasons.append("catalog_signal")
            if has_profile_signal:
                tool_chain.insert(0, "profile")
                reasons.append("profile_signal_with_catalog")
            return ToolPlan(tuple(self._dedupe(tool_chain)), override_intent, ",".join(reasons))

        if has_activity_signal or routed_intent == "ACTIVITY_RECOMMENDATION":
            tool_chain.append("profile")
            override_intent = "ACTIVITY_RECOMMENDATION"
            reasons.append("activity_or_profile_signal")
            return ToolPlan(tuple(self._dedupe(tool_chain)), override_intent, ",".join(reasons))

        if policy_tool and policy_tool != "none":
            tool_chain.append(policy_tool)
            reasons.append("policy_tool")

        return ToolPlan(tuple(self._dedupe(tool_chain)), None, ",".join(reasons) or "no_tool")

    def _needs_profile_context(self, message: str) -> bool:
        return any(token in message for token in self._profile_tokens)

    def _is_activity_recommendation(self, message: str) -> bool:
        return any(token in message for token in self._activity_tokens) and self._needs_profile_context(message)

    @staticmethod
    def _dedupe(items: list[str]) -> list[str]:
        seen: set[str] = set()
        result: list[str] = []
        for item in items:
            key = str(item).strip().lower()
            if not key or key in seen:
                continue
            seen.add(key)
            result.append(key)
        return result


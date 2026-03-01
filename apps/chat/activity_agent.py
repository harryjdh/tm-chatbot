from __future__ import annotations

from dataclasses import dataclass
import logging
import re
from typing import Any

from apps.chat.agents.langchain_runtime import LangChainBedrockJSONInvoker
from apps.chat.quest_backend import ActiveQuestState
from apps.rag.clients.interfaces import LLMEmbeddingClient

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ActivityRecommendation:
    action: str
    reason: str


@dataclass(slots=True)
class ActivityAgentResult:
    reply: str
    recommendations: list[ActivityRecommendation]
    summary: str


class ActivityRecommendationAgent:
    def __init__(
        self,
        *,
        llm_client: LLMEmbeddingClient,
        enabled: bool = True,
        use_langchain: bool = True,
    ) -> None:
        self.llm_client = llm_client
        self.enabled = enabled
        self.langchain = LangChainBedrockJSONInvoker() if use_langchain else None

    def recommend(
        self,
        *,
        user_message: str,
        personal_context: str,
        state: ActiveQuestState,
    ) -> ActivityAgentResult | None:
        if not self.enabled:
            return None

        prompt = self._build_prompt(
            user_message=user_message,
            personal_context=personal_context,
            state=state,
        )
        payload = self._invoke_payload(prompt=prompt)
        parsed = self._parse_payload(payload=payload, user_message=user_message)
        if parsed is None:
            logger.warning("Activity agent returned no structured recommendation payload")
            return None
        return parsed

    def _invoke_payload(self, *, prompt: str) -> dict[str, Any]:
        if self.langchain and self.langchain.available:
            response = self.langchain.invoke_json(
                system_prompt=(
                    "You are a personalization activity recommendation agent for "
                    "the Korean coaching app '다마코치'. Return JSON only."
                ),
                user_prompt=prompt,
                temperature=0.2,
                max_tokens=700,
            )
            if isinstance(response, dict):
                return response

        return self.llm_client.generate_json(prompt=prompt, temperature=0.2, max_tokens=700)

    def _build_prompt(
        self,
        *,
        user_message: str,
        personal_context: str,
        state: ActiveQuestState,
    ) -> str:
        allow_quest_reference = self._is_quest_related_message(user_message)
        quest_info = "no active quest"
        if state.quest:
            quest_info = (
                f"id={state.quest.id}, title={state.quest.title}, "
                f"difficulty={state.quest.difficulty}, status={state.quest.status}"
            )
        step_info = "no active step"
        if state.step:
            step_info = f"step_no={state.step.step_no}, title={state.step.title}"

        return (
            "You are a personalization activity recommendation agent for the Korean coaching app '다마코치'.\n"
            "Return JSON only.\n"
            "Schema:\n"
            "{"
            '"summary":"string",'
            '"recommendations":[{"action":"string","reason":"string"}]'
            "}\n"
            "Rules:\n"
            "- Use PERSONAL_ANALYSIS_CONTEXT as the main evidence.\n"
            "- Generate 3 to 5 concrete, immediately actionable activities.\n"
            "- Keep each action under 35 chars and reason under 80 chars.\n"
            "- Reply language must be Korean.\n"
            "- Do not include limitation disclaimers.\n"
            "- Start directly with practical recommendations.\n"
            "- If quest_reference_allowed is false, do not mention quest/step/progress in summary or reasons.\n"
            f"User message: {user_message}\n"
            f"quest_reference_allowed: {str(allow_quest_reference).lower()}\n"
            f"Quest state: {quest_info}\n"
            f"Step state: {step_info}\n"
            f"{personal_context}\n"
        )

    def _parse_payload(self, *, payload: dict[str, Any], user_message: str) -> ActivityAgentResult | None:
        if not isinstance(payload, dict):
            return None

        allow_quest_reference = self._is_quest_related_message(user_message)
        summary = self._clip(self._normalize(payload.get("summary", "")), 220)
        if not allow_quest_reference:
            summary = self._strip_quest_mentions(summary)

        raw_items = payload.get("recommendations", [])
        recommendations: list[ActivityRecommendation] = []

        if isinstance(raw_items, list):
            for item in raw_items:
                action = ""
                reason = ""
                if isinstance(item, dict):
                    action = self._normalize(item.get("action", ""))
                    reason = self._normalize(item.get("reason", ""))
                elif isinstance(item, str):
                    action = self._normalize(item)

                if not allow_quest_reference:
                    action = self._strip_quest_mentions(action)
                    reason = self._strip_quest_mentions(reason)
                if not action:
                    continue

                recommendations.append(
                    ActivityRecommendation(
                        action=self._clip(action, 80),
                        reason=self._clip(reason, 120),
                    )
                )
                if len(recommendations) >= 5:
                    break

        if len(recommendations) < 3:
            fallback_reply = self._normalize(payload.get("reply", ""))
            if not allow_quest_reference:
                fallback_reply = self._strip_quest_mentions(fallback_reply)
            if fallback_reply:
                recommendations = self._extract_recommendations_from_text(fallback_reply)
                if not summary:
                    summary = self._clip(fallback_reply, 180)

        if len(recommendations) < 3:
            return None

        if not summary:
            summary = "성향 패턴에 맞춰 실행 가능한 활동을 추렸어요."

        reply = self._render_markdown_reply(summary=summary, recommendations=recommendations)
        return ActivityAgentResult(reply=reply, recommendations=recommendations, summary=summary)

    def _render_markdown_reply(
        self,
        *,
        summary: str,
        recommendations: list[ActivityRecommendation],
    ) -> str:
        lines: list[str] = []
        lines.append("## 내 성향 기반 활동 추천")
        lines.append("")
        lines.append(summary)
        lines.append("")

        for index, item in enumerate(recommendations[:5], start=1):
            action_text = item.action
            reason_text = item.reason or "성향 패턴에 맞는 실행이에요."
            lines.append(f"{index}. **{action_text}** - 이유: {reason_text}")

        lines.append("")
        lines.append("필요하면 위 활동을 일정표로 나눠 드릴게요.")
        return "\n".join(lines).strip()

    def _extract_recommendations_from_text(self, text: str) -> list[ActivityRecommendation]:
        normalized = self._normalize(text)
        if not normalized:
            return []

        candidates = re.split(r"(?:\n+|(?:\d+\.)|(?:[-*]\s+))", normalized)
        results: list[ActivityRecommendation] = []
        for candidate in candidates:
            line = self._normalize(candidate)
            if len(line) < 3:
                continue
            if line.lower().startswith("reason"):
                continue
            line = self._strip_quest_mentions(line)
            if not line:
                continue
            results.append(ActivityRecommendation(action=self._clip(line, 80), reason=""))
            if len(results) >= 5:
                break
        return results

    @staticmethod
    def _normalize(value: Any) -> str:
        text = re.sub(r"\s+", " ", str(value or "")).strip()
        return text.replace("\\n", " ").strip()

    @staticmethod
    def _clip(value: str, max_len: int) -> str:
        if len(value) <= max_len:
            return value
        return value[: max_len - 3].rstrip() + "..."

    @staticmethod
    def _is_quest_related_message(message: str) -> bool:
        lowered = str(message or "").lower()
        quest_tokens = ("quest", "step", "progress", "퀘스트", "단계", "진행", "완료")
        return any(token in lowered for token in quest_tokens)

    @staticmethod
    def _strip_quest_mentions(text: str) -> str:
        value = str(text or "")
        if not value:
            return ""
        patterns = (
            r"[^.\n]*퀘스트[^.\n]*",
            r"[^.\n]*단계[^.\n]*",
            r"[^.\n]*progress[^.\n]*",
            r"[^.\n]*quest[^.\n]*",
            r"[^.\n]*step[^.\n]*",
        )
        for pattern in patterns:
            value = re.sub(pattern, " ", value, flags=re.IGNORECASE)
        value = re.sub(r"\s+", " ", value).strip(" .,-")
        return value

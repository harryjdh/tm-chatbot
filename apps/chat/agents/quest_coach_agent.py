from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from apps.chat.agents.langchain_runtime import LangChainBedrockJSONInvoker
from apps.chat.quest_backend import ActiveQuestState
from apps.rag.clients.interfaces import LLMEmbeddingClient


@dataclass(slots=True)
class QuestCoachResult:
    reply: str
    next_action: str


class QuestCoachAgent:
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

    def coach(
        self,
        *,
        user_message: str,
        state: ActiveQuestState,
        personal_context: str = "",
    ) -> QuestCoachResult | None:
        if not self.enabled or state.step is None:
            return None

        prompt = self._build_prompt(
            user_message=user_message,
            state=state,
            personal_context=personal_context,
        )
        payload = self._invoke_payload(prompt=prompt)
        if not isinstance(payload, dict):
            return None

        next_action = self._normalize(payload.get("next_action", ""))
        tip = self._normalize(payload.get("coach_tip", ""))
        checklist = payload.get("checklist", [])

        checklist_items: list[str] = []
        if isinstance(checklist, list):
            for item in checklist:
                line = self._normalize(item)
                if line:
                    checklist_items.append(self._clip(line, 70))
                if len(checklist_items) >= 3:
                    break

        if not next_action:
            next_action = self._extract_next_action_from_text(self._normalize(payload.get("reply", "")))
        if not next_action:
            return None

        reply = self._render_markdown_reply(
            next_action=self._clip(next_action, 90),
            tip=self._clip(tip, 160) if tip else "",
            checklist=checklist_items,
        )
        return QuestCoachResult(reply=reply, next_action=next_action)

    def _invoke_payload(self, *, prompt: str) -> dict[str, Any]:
        if self.langchain and self.langchain.available:
            response = self.langchain.invoke_json(
                system_prompt=(
                    "You are a quest coach agent for the Korean coaching app '\ub2e4\ub9c8\ucf54\uce58'. "
                    "Always respond in Korean with JSON only."
                ),
                user_prompt=prompt,
                temperature=0.2,
                max_tokens=500,
            )
            if isinstance(response, dict):
                return response

        return self.llm_client.generate_json(prompt=prompt, temperature=0.2, max_tokens=500)

    @staticmethod
    def _build_prompt(*, user_message: str, state: ActiveQuestState, personal_context: str) -> str:
        quest_text = "no active quest"
        if state.quest:
            quest_text = (
                f"quest_id={state.quest.id}, title={state.quest.title}, "
                f"difficulty={state.quest.difficulty}, status={state.quest.status}"
            )
        step_text = (
            f"step_no={state.step.step_no}, title={state.step.title}, "
            f"instructions={state.step.instructions}, success_keywords={state.step.success_keywords}"
        )

        return (
            "Return JSON only.\n"
            "Schema: {"
            '"coach_tip":"string",'
            '"next_action":"string",'
            '"checklist":["string"]'
            "}\n"
            "Rules:\n"
            "- Focus only on the current quest step execution.\n"
            "- Suggest exactly one clear next action.\n"
            "- checklist should have 2-3 short items.\n"
            "- Use Korean.\n"
            f"User message: {user_message}\n"
            f"Quest: {quest_text}\n"
            f"Step: {step_text}\n"
            f"{personal_context}\n"
        )

    @staticmethod
    def _render_markdown_reply(*, next_action: str, tip: str, checklist: list[str]) -> str:
        lines = [
            "## \ud018\uc2a4\ud2b8 \ucf54\uce6d \uac00\uc774\ub4dc",
            "",
            f"- **\ub2e4\uc74c \ud589\ub3d9:** {next_action}",
        ]
        if tip:
            lines.append(f"- **\ucf54\uce6d \ud301:** {tip}")
        if checklist:
            lines.append("")
            lines.append("### \uccb4\ud06c\ub9ac\uc2a4\ud2b8")
            for item in checklist:
                lines.append(f"- {item}")
        lines.append("")
        lines.append("\uc644\ub8cc \ud6c4 '\ud588\uc5b4' \ub77c\uace0 \ubcf4\uace0\ud574\uc8fc\uba74 \ub2e4\uc74c \ub2e8\uacc4\ub97c \uc548\ub0b4\ud560\uac8c\uc694.")
        return "\n".join(lines).strip()

    @staticmethod
    def _extract_next_action_from_text(text: str) -> str:
        lines = [line.strip("-* \t") for line in text.splitlines() if line.strip()]
        for line in lines:
            if len(line) >= 4:
                return line
        return ""

    @staticmethod
    def _normalize(value: Any) -> str:
        return re.sub(r"\s+", " ", str(value or "")).strip().replace("\\n", " ")

    @staticmethod
    def _clip(value: str, max_len: int) -> str:
        if len(value) <= max_len:
            return value
        return value[: max_len - 3].rstrip() + "..."

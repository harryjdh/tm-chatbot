from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any

from apps.chat.agents.langchain_runtime import LangChainBedrockJSONInvoker
from apps.rag.clients.interfaces import LLMEmbeddingClient


@dataclass(slots=True)
class WeeklyReviewResult:
    reply: str
    next_week_focus: list[str]


class WeeklyReviewAgent:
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

    def review(
        self,
        *,
        user_message: str,
        weekly_context: str,
        personal_context: str = "",
    ) -> WeeklyReviewResult | None:
        if not self.enabled or not weekly_context.strip():
            return None

        prompt = self._build_prompt(
            user_message=user_message,
            weekly_context=weekly_context,
            personal_context=personal_context,
        )
        payload = self._invoke_payload(prompt=prompt)
        if not isinstance(payload, dict):
            return None

        summary = self._normalize(payload.get("summary", ""))
        strengths = self._normalize(payload.get("strengths", ""))
        risks = self._normalize(payload.get("risks", ""))
        focus_raw = payload.get("next_week_focus", [])

        focus_items: list[str] = []
        if isinstance(focus_raw, list):
            for item in focus_raw:
                line = self._normalize(item)
                if line:
                    focus_items.append(self._clip(line, 80))
                if len(focus_items) >= 3:
                    break

        if len(focus_items) < 2:
            focus_items = self._extract_focus_from_text(self._normalize(payload.get("reply", "")))

        if len(focus_items) < 2:
            return None

        if not summary:
            summary = "\uc774\ubc88 \uc8fc \uc9c4\ud589 \ud328\ud134\uc744 \uae30\uc900\uc73c\ub85c \ub2e4\uc74c \uc8fc \ud3ec\uc778\ud2b8\ub97c \uc815\ub9ac\ud588\uc5b4\uc694."

        reply = self._render_markdown_reply(
            summary=self._clip(summary, 220),
            strengths=self._clip(strengths, 160),
            risks=self._clip(risks, 160),
            focus_items=focus_items,
        )
        return WeeklyReviewResult(reply=reply, next_week_focus=focus_items)

    def _invoke_payload(self, *, prompt: str) -> dict[str, Any]:
        if self.langchain and self.langchain.available:
            response = self.langchain.invoke_json(
                system_prompt=(
                    "You are a weekly review coach for the Korean coaching app '\ub2e4\ub9c8\ucf54\uce58'. "
                    "Respond in Korean JSON only."
                ),
                user_prompt=prompt,
                temperature=0.2,
                max_tokens=600,
            )
            if isinstance(response, dict):
                return response
        return self.llm_client.generate_json(prompt=prompt, temperature=0.2, max_tokens=600)

    @staticmethod
    def _build_prompt(*, user_message: str, weekly_context: str, personal_context: str) -> str:
        return (
            "Return JSON only.\n"
            "Schema: {"
            '"summary":"string",'
            '"strengths":"string",'
            '"risks":"string",'
            '"next_week_focus":["string"]'
            "}\n"
            "Rules:\n"
            "- Use WEEKLY_CONTEXT as the primary source.\n"
            "- next_week_focus must contain 2-3 practical items.\n"
            "- Keep output concise in Korean.\n"
            f"User message: {user_message}\n"
            f"WEEKLY_CONTEXT:\n{weekly_context}\n"
            f"{personal_context}\n"
        )

    @staticmethod
    def _render_markdown_reply(
        *,
        summary: str,
        strengths: str,
        risks: str,
        focus_items: list[str],
    ) -> str:
        lines = [
            "## \uc8fc\uac04 \ub9ac\ubdf0",
            "",
            summary,
            "",
        ]
        if strengths:
            lines.append(f"- **\uac15\uc810:** {strengths}")
        if risks:
            lines.append(f"- **\uc8fc\uc758 \ud3ec\uc778\ud2b8:** {risks}")
        lines.append("")
        lines.append("### \ub2e4\uc74c \uc8fc \uc9d1\uc911 \ud3ec\uc778\ud2b8")
        for item in focus_items[:3]:
            lines.append(f"- {item}")
        lines.append("")
        lines.append("\uc6d0\ud558\uba74 \ud3ec\uc778\ud2b8\ubcc4\ub85c \uc2e4\ud589 \uc2dc\uac04\ud45c\ub97c \ub9cc\ub4e4\uc5b4\ub4dc\ub9b4\uac8c\uc694.")
        return "\n".join(lines).strip()

    @staticmethod
    def _extract_focus_from_text(text: str) -> list[str]:
        lines = [line.strip("-* \t") for line in re.split(r"\n+|\d+\.", text) if line.strip()]
        results: list[str] = []
        for line in lines:
            if len(line) < 3:
                continue
            results.append(line)
            if len(results) >= 3:
                break
        return results

    @staticmethod
    def _normalize(value: Any) -> str:
        return re.sub(r"\s+", " ", str(value or "")).strip().replace("\\n", " ")

    @staticmethod
    def _clip(value: str, max_len: int) -> str:
        if len(value) <= max_len:
            return value
        return value[: max_len - 3].rstrip() + "..."

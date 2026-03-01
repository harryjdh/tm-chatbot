from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from django.conf import settings

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class LangChainRuntimeState:
    available: bool
    reason: str = ""


class LangChainBedrockJSONInvoker:
    """
    Thin runtime wrapper so agents can use LangChain when available and
    gracefully fall back to native client logic when it is not.
    """

    def __init__(self) -> None:
        self._state = LangChainRuntimeState(available=False, reason="not_initialized")
        self._chat_prompt_template: Any | None = None
        self._model: Any | None = None
        self._initialize()

    @property
    def available(self) -> bool:
        return self._state.available

    @property
    def reason(self) -> str:
        return self._state.reason

    def invoke_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        max_tokens: int = 700,
    ) -> dict[str, Any] | None:
        if not self.available or self._chat_prompt_template is None or self._model is None:
            return None

        try:
            prompt = self._chat_prompt_template.from_messages(
                [
                    ("system", "{system_prompt}"),
                    ("human", "{user_prompt}"),
                ]
            )
            chain = prompt | self._model
            response = chain.invoke(
                {
                    "system_prompt": system_prompt,
                    "user_prompt": user_prompt,
                },
                config={"max_tokens": max_tokens, "temperature": temperature},
            )
            text = self._extract_text(response)
            return self._extract_json(text)
        except Exception:
            logger.exception("LangChain invoke_json failed")
            return None

    def invoke_with_tools(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tools: list[Any],
        temperature: float = 0.0,
        max_tokens: int = 600,
        max_rounds: int = 2,
    ) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        """
        Run a tool-calling loop with a LangChain chat model.

        Returns:
        - parsed JSON payload from final assistant text (if any)
        - executed tool call logs
        """
        if not self.available or self._model is None:
            return None, []
        if not tools:
            return None, []

        try:
            from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
        except Exception:
            return None, []

        try:
            if not hasattr(self._model, "bind_tools"):
                return None, []

            model = self._model.bind_tools(tools)
            tool_map = {getattr(tool, "name", ""): tool for tool in tools if getattr(tool, "name", "")}
            executed_calls: list[dict[str, Any]] = []

            messages: list[Any] = [
                SystemMessage(content=system_prompt),
                HumanMessage(content=user_prompt),
            ]

            rounds = max(1, int(max_rounds))
            for _ in range(rounds):
                ai_message = model.invoke(
                    messages,
                    config={"max_tokens": max_tokens, "temperature": temperature},
                )
                messages.append(ai_message)

                tool_calls = list(getattr(ai_message, "tool_calls", []) or [])
                if not tool_calls:
                    text = self._extract_text(ai_message)
                    return self._extract_json(text), executed_calls

                for call in tool_calls:
                    tool_name = str(call.get("name", "")).strip()
                    tool_args = call.get("args", {})
                    if not isinstance(tool_args, dict):
                        tool_args = {}

                    tool_impl = tool_map.get(tool_name)
                    call_id = str(call.get("id", "")).strip() or f"call_{len(executed_calls) + 1}"

                    if tool_impl is None:
                        tool_output: Any = {"error": "unknown_tool", "tool_name": tool_name}
                    else:
                        try:
                            tool_output = tool_impl.invoke(tool_args)
                        except Exception as exc:
                            logger.exception("LangChain tool invocation failed: %s", tool_name)
                            tool_output = {
                                "error": "tool_invoke_failed",
                                "tool_name": tool_name,
                                "detail": str(exc),
                            }

                    executed_calls.append(
                        {
                            "name": tool_name,
                            "args": tool_args,
                            "output": tool_output,
                            "call_id": call_id,
                        }
                    )
                    messages.append(
                        ToolMessage(
                            content=json.dumps(tool_output, ensure_ascii=False),
                            tool_call_id=call_id,
                        )
                    )
            return None, executed_calls
        except Exception:
            logger.exception("LangChain invoke_with_tools failed")
            return None, []

    def _initialize(self) -> None:
        try:
            from langchain_core.prompts import ChatPromptTemplate
        except Exception as exc:
            self._state = LangChainRuntimeState(available=False, reason=f"langchain_core_missing:{exc.__class__.__name__}")
            return

        model_cls = None
        try:
            from langchain_aws import ChatBedrockConverse as model_cls  # type: ignore
        except Exception:
            try:
                from langchain_aws import ChatBedrock as model_cls  # type: ignore
            except Exception as exc:
                self._state = LangChainRuntimeState(available=False, reason=f"langchain_aws_missing:{exc.__class__.__name__}")
                return

        model_id = str(getattr(settings, "BEDROCK_LLM_MODEL_ID", "")).strip()
        region_name = str(getattr(settings, "BEDROCK_REGION", "")).strip()
        if not model_id or not region_name:
            self._state = LangChainRuntimeState(available=False, reason="bedrock_settings_missing")
            return

        try:
            init_kwargs: dict[str, Any] = {"model_id": model_id, "region_name": region_name}
            provider = self._resolve_provider(model_id=model_id)
            if provider and "Converse" in getattr(model_cls, "__name__", ""):
                init_kwargs["provider"] = provider

            self._model = model_cls(**init_kwargs)
            self._chat_prompt_template = ChatPromptTemplate
            self._state = LangChainRuntimeState(available=True, reason=f"ok:{provider or 'no_provider'}")
        except Exception as exc:
            logger.exception("Failed to initialize LangChain Bedrock model")
            self._state = LangChainRuntimeState(available=False, reason=f"langchain_init_failed:{exc.__class__.__name__}")

    @staticmethod
    def _resolve_provider(*, model_id: str) -> str:
        """
        For Bedrock inference-profile ARNs, ChatBedrockConverse can require `provider`.
        This resolves provider from env override or model_id patterns.
        """
        env_provider = str(getattr(settings, "BEDROCK_LLM_PROVIDER", "")).strip().lower()
        if env_provider:
            return env_provider

        lowered = model_id.lower()
        known = ("anthropic", "amazon", "meta", "mistral", "cohere", "ai21", "stability")
        for provider in known:
            if f".{provider}." in lowered or f"/{provider}." in lowered or f":{provider}." in lowered:
                return provider
        return ""

    @staticmethod
    def _extract_text(response: Any) -> str:
        if response is None:
            return ""
        if isinstance(response, str):
            return response
        content = getattr(response, "content", None)
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            chunks: list[str] = []
            for item in content:
                if isinstance(item, str):
                    chunks.append(item)
                elif isinstance(item, dict) and "text" in item:
                    chunks.append(str(item.get("text", "")))
                else:
                    chunks.append(str(item))
            return "\n".join(chunks).strip()
        return str(response)

    def _extract_json(self, text: str) -> dict[str, Any] | None:
        normalized = (text or "").strip()
        if not normalized:
            return None

        for candidate in self._json_candidates(normalized):
            candidate = candidate.strip()
            if not candidate:
                continue
            try:
                parsed = json.loads(candidate)
            except json.JSONDecodeError:
                continue
            if isinstance(parsed, dict):
                return parsed
            return {"reply": str(parsed)}
        return None

    @staticmethod
    def _json_candidates(text: str) -> list[str]:
        candidates = [text]

        for match in re.finditer(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE):
            block = match.group(1).strip()
            if block:
                candidates.append(block)

        n = len(text)
        for start in range(n):
            if text[start] != "{":
                continue
            depth = 0
            in_string = False
            escaped = False
            for idx in range(start, n):
                ch = text[idx]
                if in_string:
                    if escaped:
                        escaped = False
                    elif ch == "\\":
                        escaped = True
                    elif ch == '"':
                        in_string = False
                    continue
                if ch == '"':
                    in_string = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        candidates.append(text[start : idx + 1])
                        break
        return candidates

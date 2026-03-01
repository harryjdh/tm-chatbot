from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from apps.chat.prompt_builder import build_generator_prompt
from apps.chat.quest_backend import ActiveQuestState
from apps.rag.clients.interfaces import LLMEmbeddingClient
from apps.rag.retriever import RetrievedChunk


@dataclass(slots=True)
class GenerationResult:
    reply: str
    citations: list[dict[str, Any]]


class ChatGenerator:
    def generate(
        self,
        *,
        user_message: str,
        state: ActiveQuestState,
        route_intent: str,
        chunks: list[RetrievedChunk],
        retriever_context: str,
        tool_context: str,
        llm_client: LLMEmbeddingClient,
    ) -> GenerationResult:
        prompt = build_generator_prompt(
            state=state,
            user_message=user_message,
            context=retriever_context,
            tool_context=tool_context,
            route_intent=route_intent,
            citations=chunks,
        )
        payload = llm_client.generate_json(prompt=prompt, temperature=0.0, max_tokens=1100)
        reply = self._sanitize_reply_text(str(payload.get("reply", "I do not have enough evidence to answer confidently.")))
        reply = self._finalize_reply(reply)

        allowed_ids = {chunk.chunk_id for chunk in chunks}
        normalized_citations: list[dict[str, Any]] = []
        for item in payload.get("citations", []):
            if not isinstance(item, dict):
                continue
            try:
                chunk_id = int(item.get("chunk_id"))
            except (TypeError, ValueError):
                continue
            if chunk_id not in allowed_ids:
                continue
            normalized_citations.append(
                {
                    "source": str(item.get("source", "")),
                    "chunk_id": chunk_id,
                    "snippet": str(item.get("snippet", ""))[:280],
                }
            )
        if not normalized_citations:
            normalized_citations = [
                {"source": c.source, "chunk_id": c.chunk_id, "snippet": c.snippet}
                for c in chunks[:3]
            ]
        return GenerationResult(reply=reply, citations=normalized_citations)

    def _sanitize_reply_text(self, text: str) -> str:
        current = str(text or "").strip()
        if not current:
            return current

        for _ in range(4):
            previous = current
            current = self._strip_code_fence_prefix(current)
            unwrapped = self._unwrap_json_wrappers(current)
            if unwrapped:
                current = unwrapped
            current = self._strip_malformed_json_wrapper(current)
            current = current.strip()
            if current == previous:
                break

        return current.replace("\\n", "\n").strip()

    @staticmethod
    def _strip_code_fence_prefix(text: str) -> str:
        normalized = text.strip()
        normalized = re.sub(r"^```(?:json)?\s*", "", normalized, flags=re.IGNORECASE)
        normalized = re.sub(r"\s*```$", "", normalized, flags=re.IGNORECASE)
        normalized = re.sub(r"^`{1,3}\s*json\s*", "", normalized, flags=re.IGNORECASE)
        normalized = re.sub(r"^`{1,3}", "", normalized)
        normalized = re.sub(r"`{1,3}$", "", normalized)
        return normalized.strip()

    def _unwrap_json_wrappers(self, text: str) -> str:
        candidate_list = [text]
        candidate_list.append(text.replace('\\"', '"'))

        for candidate in candidate_list:
            candidate = candidate.strip()
            if not candidate:
                continue

            try:
                parsed = json.loads(candidate)
                if isinstance(parsed, dict) and "reply" in parsed:
                    return str(parsed.get("reply", "")).strip()
                if isinstance(parsed, str):
                    return parsed.strip()
            except json.JSONDecodeError:
                pass

            match = re.search(r'"reply"\s*:\s*"((?:\\.|[^"\\])*)"', candidate, flags=re.DOTALL)
            if match:
                raw = match.group(1)
                try:
                    return json.loads(f'"{raw}"').strip()
                except json.JSONDecodeError:
                    return raw.replace("\\n", "\n").strip()

            match_escaped = re.search(r'\\"reply\\"\s*:\s*\\"((?:\\\\.|[^"\\\\])*)\\"', candidate, flags=re.DOTALL)
            if match_escaped:
                raw_escaped = match_escaped.group(1)
                return raw_escaped.replace("\\\\n", "\n").replace('\\"', '"').strip()

        return text

    @staticmethod
    def _strip_malformed_json_wrapper(text: str) -> str:
        normalized = text.strip()
        # Remove leading JSON wrapper even when output is truncated and invalid.
        normalized = re.sub(
            r'^\{\s*(?:"reply"|reply|\\\"reply\\\")\s*:\s*',
            "",
            normalized,
            flags=re.IGNORECASE,
        )
        if normalized.startswith('"') and normalized.count('"') >= 1:
            normalized = normalized[1:]
        if normalized.startswith('\\"') and len(normalized) >= 2:
            normalized = normalized[2:]

        # Remove trailing wrapper fragments if present.
        normalized = re.sub(
            r'"\s*,\s*(?:"citations"|citations|\\\"citations\\\")\s*:\s*.*$',
            "",
            normalized,
            flags=re.IGNORECASE | re.DOTALL,
        )
        normalized = re.sub(r"\s*\}\s*$", "", normalized)
        if normalized.endswith('"'):
            normalized = normalized[:-1]
        if normalized.endswith('\\"'):
            normalized = normalized[:-2]
        return normalized.strip()

    @staticmethod
    def _finalize_reply(text: str) -> str:
        cleaned = str(text or "").strip()
        if not cleaned:
            return cleaned

        # If output appears cut off mid-sentence, add a natural ending.
        completed_endings = (
            ".",
            "!",
            "?",
            "。",
            "…",
            "다",
            "요",
            "니다",
            "습니다",
        )
        if len(cleaned) >= 120 and not cleaned.endswith(completed_endings):
            cleaned = (
                cleaned.rstrip(" ,;:")
                + ".\n\n필요하시면 이어서 다음 추천도 정리해드릴게요."
            )
        return cleaned

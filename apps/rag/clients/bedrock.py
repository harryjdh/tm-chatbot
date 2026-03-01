from __future__ import annotations

import json
import logging
import re
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings

logger = logging.getLogger(__name__)


class BedrockClient:
    def __init__(
        self,
        *,
        region_name: str | None = None,
        llm_model_id: str | None = None,
        embed_model_id: str | None = None,
    ) -> None:
        region = region_name or settings.BEDROCK_REGION
        self.llm_model_id = llm_model_id or settings.BEDROCK_LLM_MODEL_ID
        self.embed_model_id = embed_model_id or settings.BEDROCK_EMBED_MODEL_ID
        self.runtime = boto3.client("bedrock-runtime", region_name=region)

    def embed_text(self, text: str) -> list[float]:
        body = {"inputText": text}
        response = self.runtime.invoke_model(
            modelId=self.embed_model_id,
            contentType="application/json",
            accept="application/json",
            body=json.dumps(body),
        )
        payload = json.loads(response["body"].read())
        if "embedding" in payload:
            return payload["embedding"]
        if "embeddingsByType" in payload and "float" in payload["embeddingsByType"]:
            return payload["embeddingsByType"]["float"]
        raise ValueError("Unsupported embedding response format from Bedrock")

    def generate_json(
        self,
        *,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 700,
    ) -> dict[str, Any]:
        raw_text = self._generate_text(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        return self._extract_json(raw_text)

    def verify_step_completion(self, *, step: Any, user_message: str) -> dict[str, Any]:
        step_keywords = getattr(step, "success_keywords", [])
        prompt = (
            "You are a strict quest progress verifier.\n"
            "Respond with JSON only.\n"
            "{"
            '"is_completed": boolean, '
            '"score": number, '
            '"reason": "string"'
            "}\n"
            f"Step instructions: {getattr(step, 'instructions', '')}\n"
            f"Step success keywords: {step_keywords}\n"
            f"User message: {user_message}"
        )
        return self.generate_json(prompt=prompt, temperature=0.0, max_tokens=200)

    def _generate_text(
        self,
        *,
        prompt: str,
        system_prompt: str | None,
        temperature: float,
        max_tokens: int,
    ) -> str:
        body: dict[str, Any] = {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": [
                {
                    "role": "user",
                    "content": [{"type": "text", "text": prompt}],
                }
            ],
        }
        if system_prompt:
            body["system"] = system_prompt

        try:
            response = self.runtime.invoke_model(
                modelId=self.llm_model_id,
                contentType="application/json",
                accept="application/json",
                body=json.dumps(body),
            )
        except (BotoCoreError, ClientError) as exc:
            logger.exception("Bedrock invocation failed")
            raise RuntimeError("Failed to call Bedrock model") from exc

        payload = json.loads(response["body"].read())
        content = payload.get("content", [])
        if not content:
            raise ValueError(f"Unexpected Bedrock LLM response: {payload}")
        first = content[0]
        if isinstance(first, dict) and "text" in first:
            return str(first["text"])
        raise ValueError(f"Unexpected Bedrock LLM content format: {content}")

    def _extract_json(self, text: str) -> dict[str, Any]:
        normalized = text.strip()
        candidates = self._build_json_candidates(normalized)
        seen: set[str] = set()

        for candidate in candidates:
            candidate = candidate.strip()
            if not candidate or candidate in seen:
                continue
            seen.add(candidate)
            try:
                parsed = json.loads(candidate)
            except json.JSONDecodeError:
                continue

            if isinstance(parsed, dict):
                return parsed
            return {"reply": str(parsed), "citations": []}

        reply_only = self._extract_reply_value(normalized)
        if reply_only:
            return {"reply": reply_only, "citations": []}

        malformed_reply = self._extract_reply_from_malformed_prefix(normalized)
        if malformed_reply:
            return {"reply": malformed_reply, "citations": []}

        logger.warning("No valid JSON object in LLM output; using text fallback")
        fallback_reply = normalized or "Temporary model response issue. Please try again."
        return {"reply": fallback_reply, "citations": []}

    def _build_json_candidates(self, text: str) -> list[str]:
        candidates: list[str] = [text]
        candidates.extend(self._extract_fenced_blocks(text))
        candidates.extend(self._extract_braced_objects(text))
        return candidates

    @staticmethod
    def _extract_fenced_blocks(text: str) -> list[str]:
        blocks: list[str] = []
        for match in re.finditer(r"```(?:json)?\s*([\s\S]*?)```", text, flags=re.IGNORECASE):
            block = match.group(1).strip()
            if block:
                blocks.append(block)
        return blocks

    @staticmethod
    def _extract_braced_objects(text: str) -> list[str]:
        objects: list[str] = []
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
                        objects.append(text[start : idx + 1])
                        break
                elif depth == 0:
                    break
        return objects

    @staticmethod
    def _extract_reply_value(text: str) -> str:
        match = re.search(r'"reply"\s*:\s*"((?:\\.|[^"\\])*)"', text, flags=re.DOTALL)
        if not match:
            return ""
        raw = match.group(1)
        try:
            return json.loads(f'"{raw}"')
        except json.JSONDecodeError:
            return raw.replace("\\n", "\n").strip()

    @staticmethod
    def _extract_reply_from_malformed_prefix(text: str) -> str:
        cleaned = re.sub(
            r'^\{\s*(?:"reply"|reply|\\\"reply\\\")\s*:\s*',
            "",
            text.strip(),
            flags=re.IGNORECASE,
        )
        if cleaned.startswith('"'):
            cleaned = cleaned[1:]
        if cleaned.startswith('\\"') and len(cleaned) >= 2:
            cleaned = cleaned[2:]
        cleaned = re.sub(
            r'"\s*,\s*(?:"citations"|citations|\\\"citations\\\")\s*:\s*.*$',
            "",
            cleaned,
            flags=re.IGNORECASE | re.DOTALL,
        )
        cleaned = re.sub(r"\s*\}\s*$", "", cleaned)
        return cleaned.replace("\\n", "\n").replace("\\\\n", "\n").replace('\\"', '"').strip()

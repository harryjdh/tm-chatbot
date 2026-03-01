from __future__ import annotations

from typing import Any, Protocol


class LLMEmbeddingClient(Protocol):
    def embed_text(self, text: str) -> list[float]:
        ...

    def generate_json(
        self,
        *,
        prompt: str,
        system_prompt: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 700,
    ) -> dict[str, Any]:
        ...

    def verify_step_completion(self, *, step: Any, user_message: str) -> dict[str, Any]:
        ...

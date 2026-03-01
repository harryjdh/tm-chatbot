from __future__ import annotations

import re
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


def rerank_catalog_items(
    *,
    items: list[dict[str, Any]],
    user_message: str,
    category: str = "fashion",
    preferred_provider: str = "",
    top_k: int = 5,
) -> list[dict[str, Any]]:
    safe_top_k = max(1, min(int(top_k), 10))
    normalized_category = str(category or "").strip().lower()
    normalized_provider = str(preferred_provider or "").strip().lower()
    query_tokens = _tokenize(str(user_message or ""))

    scored_rows: list[tuple[int, int, dict[str, Any]]] = []
    seen_urls: set[str] = set()
    for idx, raw in enumerate(items):
        if not isinstance(raw, dict):
            continue

        url = str(raw.get("source_url", "")).strip()
        if not url:
            continue
        if url in seen_urls:
            continue
        seen_urls.add(url)

        text = " ".join(
            [
                str(raw.get("title", "")),
                str(raw.get("subtitle", "")),
                str(raw.get("summary", "")),
                str(raw.get("provider", "")),
            ]
        ).lower()
        provider = str(raw.get("provider", "")).strip().lower()

        score = 0
        for token in query_tokens:
            if token in text:
                score += 2

        if normalized_provider and provider == normalized_provider:
            score += 8
        if normalized_category == "fashion" and provider == "musinsa":
            score += 4

        scored_rows.append((score, idx, raw))

    scored_rows.sort(key=lambda row: (-row[0], row[1]))
    return [row[2] for row in scored_rows[:safe_top_k]]


@tool("rerank_catalog_items_tool")
def rerank_catalog_items_tool(
    items: list[dict[str, Any]],
    user_message: str,
    category: str = "fashion",
    preferred_provider: str = "",
    top_k: int = 5,
) -> dict[str, Any]:
    """
    Rerank catalog candidates by query relevance/provider preference.
    """
    reranked = rerank_catalog_items(
        items=items if isinstance(items, list) else [],
        user_message=str(user_message or ""),
        category=str(category or ""),
        preferred_provider=str(preferred_provider or ""),
        top_k=int(top_k or 5),
    )
    return {
        "category": str(category or ""),
        "preferred_provider": str(preferred_provider or ""),
        "items": reranked,
    }


def build_langchain_rerank_tools() -> list[Any]:
    if not _LANGCHAIN_TOOL_AVAILABLE:
        return []
    return [rerank_catalog_items_tool]


def _tokenize(text: str) -> list[str]:
    return [token for token in re.findall(r"[0-9a-zA-Z가-힣]{2,}", text.lower()) if token not in {"추천", "해줘", "해", "줘"}]


__all__ = [
    "rerank_catalog_items",
    "rerank_catalog_items_tool",
    "build_langchain_rerank_tools",
]

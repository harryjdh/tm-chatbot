from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TypeVar

T = TypeVar("T")


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[T]],
    *,
    key: Callable[[T], str],
    k: int = 60,
    top_k: int | None = None,
) -> list[T]:
    safe_k = max(1, int(k or 60))
    safe_top_k = None if top_k is None else max(1, int(top_k))

    fused_scores: dict[str, float] = {}
    representatives: dict[str, T] = {}
    best_ranks: dict[str, int] = {}
    first_seen_order: dict[str, int] = {}
    seen_count = 0

    for ranking in rankings:
        seen_in_ranking: set[str] = set()
        for rank, item in enumerate(ranking, start=1):
            item_key = str(key(item) or "").strip()
            if not item_key or item_key in seen_in_ranking:
                continue

            seen_in_ranking.add(item_key)
            if item_key not in representatives:
                representatives[item_key] = item
                first_seen_order[item_key] = seen_count
                seen_count += 1

            fused_scores[item_key] = fused_scores.get(item_key, 0.0) + (1.0 / (safe_k + rank))
            best_ranks[item_key] = min(best_ranks.get(item_key, rank), rank)

    ordered_keys = sorted(
        fused_scores,
        key=lambda item_key: (
            -fused_scores[item_key],
            best_ranks[item_key],
            first_seen_order[item_key],
        ),
    )
    if safe_top_k is not None:
        ordered_keys = ordered_keys[:safe_top_k]
    return [representatives[item_key] for item_key in ordered_keys]


__all__ = ["reciprocal_rank_fusion"]

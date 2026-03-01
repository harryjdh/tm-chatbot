from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Sequence

from django.conf import settings
from pgvector.django import CosineDistance, MaxInnerProduct

from apps.docs.models import DocChunk
from apps.rag.clients.interfaces import LLMEmbeddingClient


@dataclass(slots=True)
class RetrievedChunk:
    chunk_id: int
    source: str
    snippet: str
    score: float
    document_id: int


class PgVectorRetriever:
    def __init__(self, embedder: LLMEmbeddingClient) -> None:
        self.embedder = embedder

    def retrieve(
        self,
        *,
        query: str,
        top_k: int | None = None,
        fetch_k: int | None = None,
    ) -> list[RetrievedChunk]:
        top_k = top_k or settings.RAG_TOP_K
        fetch_k = fetch_k or settings.RAG_FETCH_K

        query_embedding = self.embedder.embed_text(query)
        candidates = (
            DocChunk.objects.select_related("document")
            .annotate(distance=CosineDistance("embedding", query_embedding))
            .order_by("distance")[:fetch_k]
        )

        ranked = [
            RetrievedChunk(
                chunk_id=row.id,
                source=row.document.s3_uri,
                snippet=row.chunk_text[:280],
                score=float(1 - row.distance),
                document_id=row.document_id,
            )
            for row in candidates
        ]
        if not ranked:
            ranked = self._fallback_rank_by_python(
                query_embedding=query_embedding,
                fetch_k=fetch_k,
            )
        return self._diversify(ranked, top_k=top_k)

    # Example: inner product retrieval when vectors are normalized.
    def retrieve_by_inner_product(self, *, query: str, top_k: int = 5) -> Sequence[DocChunk]:
        query_embedding = self.embedder.embed_text(query)
        return (
            DocChunk.objects.annotate(score=MaxInnerProduct("embedding", query_embedding))
            .order_by("-score")[:top_k]
        )

    def make_context(self, chunks: list[RetrievedChunk]) -> str:
        if not chunks:
            return "No relevant context found."
        lines: list[str] = []
        for idx, chunk in enumerate(chunks, start=1):
            lines.append(f"[{idx}] source={chunk.source} chunk_id={chunk.chunk_id}\n{chunk.snippet}")
        return "\n\n".join(lines)

    @staticmethod
    def _diversify(candidates: list[RetrievedChunk], *, top_k: int) -> list[RetrievedChunk]:
        selected: list[RetrievedChunk] = []
        seen_fingerprints: set[str] = set()
        per_document_count: dict[int, int] = {}

        for candidate in candidates:
            fingerprint = " ".join(candidate.snippet.lower().split())
            if fingerprint in seen_fingerprints:
                continue
            current_doc_count = per_document_count.get(candidate.document_id, 0)
            if current_doc_count >= 2:
                continue
            selected.append(candidate)
            seen_fingerprints.add(fingerprint)
            per_document_count[candidate.document_id] = current_doc_count + 1
            if len(selected) >= top_k:
                break
        return selected

    def _fallback_rank_by_python(self, *, query_embedding: list[float], fetch_k: int) -> list[RetrievedChunk]:
        rows = DocChunk.objects.select_related("document").all()
        scored: list[RetrievedChunk] = []
        query_norm = self._norm(query_embedding)
        if query_norm == 0.0:
            return scored

        for row in rows:
            if hasattr(row.embedding, "tolist"):
                chunk_values = row.embedding.tolist()
            else:
                chunk_values = row.embedding
            chunk_embedding = [float(value) for value in chunk_values]
            chunk_norm = self._norm(chunk_embedding)
            if chunk_norm == 0.0:
                continue
            score = self._dot(query_embedding, chunk_embedding) / (query_norm * chunk_norm)
            scored.append(
                RetrievedChunk(
                    chunk_id=row.id,
                    source=row.document.s3_uri,
                    snippet=row.chunk_text[:280],
                    score=float(score),
                    document_id=row.document_id,
                )
            )

        scored.sort(key=lambda item: item.score, reverse=True)
        return scored[:fetch_k]

    @staticmethod
    def _dot(left: list[float], right: list[float]) -> float:
        return sum(float(a) * float(b) for a, b in zip(left, right))

    @staticmethod
    def _norm(vector: list[float]) -> float:
        return math.sqrt(sum(float(value) * float(value) for value in vector))

from __future__ import annotations

import io
import json
import logging
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from django.db import transaction

from apps.docs.models import DocChunk, Document
from apps.rag.chunking import chunk_text, normalize_text
from apps.rag.clients.interfaces import LLMEmbeddingClient

logger = logging.getLogger(__name__)


class DocumentIngestService:
    def __init__(self, *, embedder: LLMEmbeddingClient, s3_client: Any | None = None) -> None:
        self.embedder = embedder
        self.s3_client = s3_client or boto3.client("s3")

    def ingest_document(self, document: Document) -> int:
        document.status = Document.Status.PROCESSING
        document.save(update_fields=["status", "updated_at"])

        try:
            body_bytes, content_type = self._download_s3(document.bucket, document.key)
            text = self._extract_text(body_bytes=body_bytes, content_type=content_type, key=document.key)
            normalized = normalize_text(text)
            chunks = chunk_text(normalized)

            if not chunks:
                raise ValueError("No text extracted from document")

            self._upsert_chunks(document=document, chunks=chunks, source=document.s3_uri)

            document.status = Document.Status.READY
            document.content_type = content_type or ""
            document.metadata = {"chunks": len(chunks), "characters": len(normalized)}
            document.save(update_fields=["status", "content_type", "metadata", "updated_at"])
            return len(chunks)
        except Exception:
            logger.exception("Document ingest failed: doc_id=%s", document.id)
            document.status = Document.Status.FAILED
            document.save(update_fields=["status", "updated_at"])
            raise

    def ingest_text(
        self,
        *,
        document: Document,
        raw_text: str,
        source: str | None = None,
        content_type: str = "text/plain",
    ) -> int:
        document.status = Document.Status.PROCESSING
        document.save(update_fields=["status", "updated_at"])

        try:
            normalized = normalize_text(raw_text)
            chunks = chunk_text(normalized)
            if not chunks:
                raise ValueError("No text extracted from provided raw_text")

            resolved_source = source or document.s3_uri
            self._upsert_chunks(document=document, chunks=chunks, source=resolved_source)

            document.status = Document.Status.READY
            document.content_type = content_type
            document.metadata = {"chunks": len(chunks), "characters": len(normalized)}
            document.save(update_fields=["status", "content_type", "metadata", "updated_at"])
            return len(chunks)
        except Exception:
            logger.exception("Raw text ingest failed: doc_id=%s", document.id)
            document.status = Document.Status.FAILED
            document.save(update_fields=["status", "updated_at"])
            raise

    def _upsert_chunks(self, *, document: Document, chunks: list[str], source: str) -> None:
        with transaction.atomic():
            for idx, chunk in enumerate(chunks):
                embedding = self.embedder.embed_text(chunk)
                DocChunk.objects.update_or_create(
                    document=document,
                    chunk_index=idx,
                    defaults={
                        "chunk_text": chunk,
                        "metadata": {"source": source, "chunk_index": idx},
                        "token_count": len(chunk.split()),
                        "embedding": embedding,
                    },
                )
            DocChunk.objects.filter(document=document, chunk_index__gte=len(chunks)).delete()

    def _download_s3(self, bucket: str, key: str) -> tuple[bytes, str]:
        try:
            response = self.s3_client.get_object(Bucket=bucket, Key=key)
        except (BotoCoreError, ClientError) as exc:
            raise RuntimeError(f"Failed to download s3://{bucket}/{key}") from exc
        body = response["Body"].read()
        content_type = response.get("ContentType") or ""
        return body, content_type

    def _extract_text(self, *, body_bytes: bytes, content_type: str, key: str) -> str:
        lowered_key = key.lower()
        if lowered_key.endswith(".pdf") or content_type == "application/pdf":
            return self._extract_pdf(body_bytes)
        if lowered_key.endswith(".json") or content_type == "application/json":
            data = json.loads(body_bytes.decode("utf-8"))
            return json.dumps(data, ensure_ascii=False)
        for encoding in ("utf-8", "cp949", "latin-1"):
            try:
                return body_bytes.decode(encoding)
            except UnicodeDecodeError:
                continue
        raise ValueError("Unsupported text encoding")

    def _extract_pdf(self, body_bytes: bytes) -> str:
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise RuntimeError("pypdf is required for PDF extraction") from exc
        reader = PdfReader(io.BytesIO(body_bytes))
        pages = [page.extract_text() or "" for page in reader.pages]
        return "\n".join(pages)

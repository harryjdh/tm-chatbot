from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timezone

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.db import DEFAULT_DB_ALIAS, connections
from django.db.utils import OperationalError, ProgrammingError

from apps.docs.models import Document
from apps.docs.services import get_or_create_document, parse_s3_input
from apps.rag.clients.factory import get_llm_client
from apps.rag.ingest import DocumentIngestService

logger = logging.getLogger(__name__)

_BOOTSTRAP_SCHEDULED = False
_BOOTSTRAP_SCHEDULE_LOCK = threading.Lock()
_BOOTSTRAP_ADVISORY_LOCK_KEY = 907312220154


@dataclass(slots=True)
class S3ObjectMeta:
    etag: str
    size: int
    last_modified_iso: str


def schedule_bootstrap_ingest() -> None:
    if not getattr(settings, "RAG_BOOTSTRAP_ON_STARTUP", False):
        return

    global _BOOTSTRAP_SCHEDULED
    with _BOOTSTRAP_SCHEDULE_LOCK:
        if _BOOTSTRAP_SCHEDULED:
            return
        _BOOTSTRAP_SCHEDULED = True

    thread = threading.Thread(target=_run_bootstrap_safely, name="rag-bootstrap-ingest", daemon=True)
    thread.start()


def run_bootstrap_ingest(*, force: bool = False) -> dict[str, int]:
    uris = list(getattr(settings, "RAG_BOOTSTRAP_S3_URIS", []))
    if not uris:
        logger.info("RAG bootstrap skipped: no URIs configured")
        return {"total": 0, "ingested": 0, "skipped": 0, "failed": 0}

    if not _acquire_advisory_lock():
        logger.info("RAG bootstrap skipped: another instance is currently running bootstrap")
        return {"total": len(uris), "ingested": 0, "skipped": len(uris), "failed": 0}

    try:
        should_force = force or bool(getattr(settings, "RAG_BOOTSTRAP_FORCE_REINGEST", False))
        return _ingest_configured_uris(uris=uris, force=should_force)
    finally:
        _release_advisory_lock()


def _run_bootstrap_safely() -> None:
    try:
        summary = run_bootstrap_ingest(force=False)
        logger.info("RAG bootstrap finished: %s", summary)
    except Exception:
        logger.exception("RAG bootstrap failed")


def _ingest_configured_uris(*, uris: list[str], force: bool) -> dict[str, int]:
    ingested = 0
    skipped = 0
    failed = 0

    s3_client = boto3.client("s3")
    ingest_service = DocumentIngestService(embedder=get_llm_client(), s3_client=s3_client)

    for s3_uri in uris:
        try:
            s3_ref = parse_s3_input(s3_uri=s3_uri)
            document = get_or_create_document(s3_ref)
            s3_meta = _get_s3_object_meta(s3_client=s3_client, bucket=s3_ref.bucket, key=s3_ref.key)

            if not _needs_reingest(document=document, s3_meta=s3_meta, force=force):
                skipped += 1
                continue

            chunk_count = ingest_service.ingest_document(document=document)
            _update_document_metadata(document=document, s3_meta=s3_meta, chunk_count=chunk_count)
            ingested += 1
        except Exception:
            failed += 1
            logger.exception("Bootstrap ingest failed for %s", s3_uri)

    return {"total": len(uris), "ingested": ingested, "skipped": skipped, "failed": failed}


def _needs_reingest(*, document: Document, s3_meta: S3ObjectMeta | None, force: bool) -> bool:
    if force:
        return True
    if document.status != Document.Status.READY:
        return True
    if not document.chunks.exists():
        return True

    metadata = document.metadata if isinstance(document.metadata, dict) else {}
    stored_etag = str(metadata.get("s3_etag", "")).strip().strip('"')
    if s3_meta and s3_meta.etag and stored_etag:
        return s3_meta.etag != stored_etag

    if s3_meta:
        stored_size = metadata.get("s3_size")
        stored_last_modified = str(metadata.get("s3_last_modified", "")).strip()
        if str(stored_size) != str(s3_meta.size):
            return True
        if stored_last_modified != s3_meta.last_modified_iso:
            return True

    return False


def _get_s3_object_meta(*, s3_client, bucket: str, key: str) -> S3ObjectMeta | None:
    try:
        head = s3_client.head_object(Bucket=bucket, Key=key)
    except (ClientError, BotoCoreError):
        logger.exception("Failed to head s3://%s/%s. Bootstrap will continue with ingest attempt.", bucket, key)
        return None

    etag = str(head.get("ETag", "")).strip().strip('"')
    size = int(head.get("ContentLength") or 0)
    last_modified = head.get("LastModified")
    if isinstance(last_modified, datetime):
        if last_modified.tzinfo is None:
            last_modified = last_modified.replace(tzinfo=timezone.utc)
        last_modified_iso = last_modified.isoformat()
    else:
        last_modified_iso = ""
    return S3ObjectMeta(etag=etag, size=size, last_modified_iso=last_modified_iso)


def _update_document_metadata(*, document: Document, s3_meta: S3ObjectMeta | None, chunk_count: int) -> None:
    metadata = dict(document.metadata) if isinstance(document.metadata, dict) else {}
    metadata.update({"bootstrap_managed": True, "chunks": chunk_count})
    if s3_meta:
        metadata.update(
            {
                "s3_etag": s3_meta.etag,
                "s3_size": s3_meta.size,
                "s3_last_modified": s3_meta.last_modified_iso,
            }
        )
    document.metadata = metadata
    document.save(update_fields=["metadata", "updated_at"])


def _acquire_advisory_lock() -> bool:
    try:
        with connections[DEFAULT_DB_ALIAS].cursor() as cursor:
            cursor.execute("SELECT pg_try_advisory_lock(%s)", [_BOOTSTRAP_ADVISORY_LOCK_KEY])
            row = cursor.fetchone()
            return bool(row and row[0])
    except (OperationalError, ProgrammingError):
        logger.exception("Could not acquire bootstrap advisory lock")
        return False


def _release_advisory_lock() -> None:
    try:
        with connections[DEFAULT_DB_ALIAS].cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(%s)", [_BOOTSTRAP_ADVISORY_LOCK_KEY])
    except (OperationalError, ProgrammingError):
        logger.exception("Could not release bootstrap advisory lock")

from __future__ import annotations

import logging

from celery import shared_task

from apps.docs.models import IngestJob
from apps.docs.services import get_or_create_document, parse_s3_input
from apps.rag.clients.factory import get_llm_client
from apps.rag.ingest import DocumentIngestService

logger = logging.getLogger(__name__)


@shared_task(bind=True, autoretry_for=(Exception,), retry_backoff=True, retry_kwargs={"max_retries": 3})
def process_ingest_job(self, job_id: int) -> dict:
    job = IngestJob.objects.get(id=job_id)
    job.status = IngestJob.Status.RUNNING
    job.error_message = ""
    job.save(update_fields=["status", "error_message", "updated_at"])

    try:
        s3_ref = parse_s3_input(s3_uri=job.s3_uri)
        document = get_or_create_document(s3_ref)
        ingest_service = DocumentIngestService(embedder=get_llm_client())
        chunks = ingest_service.ingest_document(document)
        job.status = IngestJob.Status.COMPLETED
        job.save(update_fields=["status", "updated_at"])
        return {"job_id": job_id, "chunks": chunks}
    except Exception as exc:
        logger.exception("Ingest job failed: job_id=%s", job_id)
        job.status = IngestJob.Status.FAILED
        job.error_message = str(exc)
        job.save(update_fields=["status", "error_message", "updated_at"])
        raise

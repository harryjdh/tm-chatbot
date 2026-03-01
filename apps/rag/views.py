from __future__ import annotations

import logging

from django.conf import settings
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.docs.models import IngestJob
from apps.docs.services import get_or_create_document, parse_s3_input
from apps.rag.clients.factory import get_llm_client
from apps.rag.ingest import DocumentIngestService
from apps.rag.serializers import IngestRequestSerializer
from apps.rag.tasks import process_ingest_job

logger = logging.getLogger(__name__)


class IngestAPIView(APIView):
    def post(self, request):
        serializer = IngestRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            s3_ref = parse_s3_input(
                s3_uri=serializer.validated_data.get("s3_uri"),
                bucket=serializer.validated_data.get("bucket"),
                key=serializer.validated_data.get("key"),
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        job = IngestJob.objects.create(s3_uri=s3_ref.s3_uri, status=IngestJob.Status.QUEUED)

        if settings.ASYNC_INGEST and settings.USE_CELERY:
            process_ingest_job.delay(job.id)
            return Response({"job_id": job.id, "status": job.status}, status=status.HTTP_202_ACCEPTED)

        try:
            job.status = IngestJob.Status.RUNNING
            job.save(update_fields=["status", "updated_at"])

            document = get_or_create_document(s3_ref)
            ingest_service = DocumentIngestService(embedder=get_llm_client())
            ingest_service.ingest_document(document=document)

            job.status = IngestJob.Status.COMPLETED
            job.save(update_fields=["status", "updated_at"])
            return Response({"job_id": job.id, "status": job.status}, status=status.HTTP_200_OK)
        except Exception as exc:
            logger.exception("Synchronous ingest failed")
            job.status = IngestJob.Status.FAILED
            job.error_message = str(exc)
            job.save(update_fields=["status", "error_message", "updated_at"])
            return Response(
                {"job_id": job.id, "status": job.status, "error": str(exc)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

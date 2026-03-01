from __future__ import annotations

from django.db import models
from pgvector.django import VectorField

EMBEDDING_DIM = 1024


class Document(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        PROCESSING = "processing", "Processing"
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"

    s3_uri = models.CharField(max_length=1024, unique=True)
    bucket = models.CharField(max_length=255)
    key = models.CharField(max_length=1024)
    title = models.CharField(max_length=512, blank=True)
    content_type = models.CharField(max_length=128, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "documents"
        indexes = [
            models.Index(fields=["bucket", "key"]),
            models.Index(fields=["status", "created_at"]),
        ]

    def __str__(self) -> str:
        return f"Document(id={self.id}, status={self.status})"


class DocChunk(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name="chunks")
    chunk_index = models.PositiveIntegerField()
    chunk_text = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)
    token_count = models.PositiveIntegerField(default=0)
    embedding = VectorField(dimensions=EMBEDDING_DIM)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "doc_chunks"
        constraints = [models.UniqueConstraint(fields=["document", "chunk_index"], name="uq_doc_chunk_index")]
        indexes = [
            models.Index(fields=["document", "chunk_index"]),
            models.Index(fields=["created_at"]),
        ]

    def __str__(self) -> str:
        return f"DocChunk(id={self.id}, doc_id={self.document_id}, idx={self.chunk_index})"


class IngestJob(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"

    s3_uri = models.CharField(max_length=1024)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.QUEUED)
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "ingest_jobs"
        indexes = [models.Index(fields=["status", "created_at"])]

    def __str__(self) -> str:
        return f"IngestJob(id={self.id}, status={self.status})"

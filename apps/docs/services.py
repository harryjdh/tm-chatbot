from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse

from apps.docs.models import Document


@dataclass(slots=True)
class S3ObjectRef:
    bucket: str
    key: str

    @property
    def s3_uri(self) -> str:
        return f"s3://{self.bucket}/{self.key}"


def parse_s3_input(*, s3_uri: str | None = None, bucket: str | None = None, key: str | None = None) -> S3ObjectRef:
    if s3_uri:
        parsed = urlparse(s3_uri)
        if parsed.scheme != "s3" or not parsed.netloc or not parsed.path:
            raise ValueError("Invalid s3_uri. Expected format: s3://bucket/key")
        return S3ObjectRef(bucket=parsed.netloc, key=parsed.path.lstrip("/"))
    if bucket and key:
        return S3ObjectRef(bucket=bucket, key=key)
    raise ValueError("Provide either s3_uri or bucket+key")


def get_or_create_document(s3_ref: S3ObjectRef) -> Document:
    document, _ = Document.objects.get_or_create(
        s3_uri=s3_ref.s3_uri,
        defaults={"bucket": s3_ref.bucket, "key": s3_ref.key},
    )
    if document.bucket != s3_ref.bucket or document.key != s3_ref.key:
        document.bucket = s3_ref.bucket
        document.key = s3_ref.key
        document.save(update_fields=["bucket", "key", "updated_at"])
    return document

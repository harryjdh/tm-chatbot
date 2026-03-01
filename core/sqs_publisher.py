from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from typing import Any, Protocol

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PublishResult:
    message_id: str
    sequence_number: str


class Publisher(Protocol):
    def publish_fifo(
        self,
        *,
        queue_url: str,
        message_group_id: str,
        message_deduplication_id: str,
        payload: dict[str, Any],
    ) -> PublishResult: ...


@dataclass(frozen=True)
class NoopPublisher:
    def publish_fifo(
        self,
        *,
        queue_url: str,
        message_group_id: str,
        message_deduplication_id: str,
        payload: dict[str, Any],
    ) -> PublishResult:
        _ = (queue_url, message_group_id, message_deduplication_id)
        # PoC: intentionally do nothing when AWS is not configured.
        return PublishResult(message_id="", sequence_number="")


@dataclass(frozen=True)
class Boto3SQSPublisher:
    def publish_fifo(
        self,
        *,
        queue_url: str,
        message_group_id: str,
        message_deduplication_id: str,
        payload: dict[str, Any],
    ) -> PublishResult:
        try:
            import boto3  # type: ignore
        except ImportError as exc:
            raise RuntimeError("boto3 is required to publish to SQS") from exc

        region = (
            os.getenv("AWS_REGION")
            or os.getenv("AWS_DEFAULT_REGION")
            or os.getenv("BEDROCK_REGION")
            or "ap-northeast-2"
        )
        client = boto3.client("sqs", region_name=region)
        resp = client.send_message(
            QueueUrl=queue_url,
            MessageBody=json.dumps(payload, ensure_ascii=False),
            MessageGroupId=message_group_id,
            MessageDeduplicationId=message_deduplication_id,
        )
        return PublishResult(
            message_id=str(resp.get("MessageId") or ""),
            sequence_number=str(resp.get("SequenceNumber") or ""),
        )


def resolve_publish_queue_url() -> str:
    publish_queue_url = os.getenv("SQS_PUBLISH_QUEUE_URL", "").strip()
    if publish_queue_url:
        return publish_queue_url

    fallback_queue_url = os.getenv("SQS_QUEUE_URL", "").strip()
    if fallback_queue_url:
        logger.warning("SQS_PUBLISH_QUEUE_URL is not set; falling back to legacy SQS_QUEUE_URL")
        return fallback_queue_url
    return ""


def get_publisher() -> Publisher:
    enabled = os.getenv("SQS_PUBLISH_ENABLED", "0") == "1"
    if not enabled:
        return NoopPublisher()
    return Boto3SQSPublisher()

import os
import logging
from datetime import timedelta
from typing import TypedDict

from django.utils import timezone

from accounts.models import User
from analysis.ctx_builder import build_analysis_ctx
from analysis.models import AnalysisResult
from core.sqs_publisher import get_publisher, resolve_publish_queue_url

logger = logging.getLogger(__name__)


class EnsureRecentAnalysisResult(TypedDict, total=False):
    triggered: bool
    published: bool
    reason: str
    analysisResultId: int


def ensure_recent_analysis(*, user: User, max_age_days: int = 7) -> EnsureRecentAnalysisResult:
    now = timezone.now()
    latest = AnalysisResult.objects.filter(user=user).order_by("-created_at").first()
    if latest is None:
        return {"triggered": False, "reason": "no previous analysis"}

    age_days = (now - latest.created_at).days
    if age_days < max_age_days:
        return {"triggered": False, "reason": "fresh"}

    recent_pending = AnalysisResult.objects.filter(
        user=user,
        llm_status="pending",
        created_at__gte=now - timedelta(days=max_age_days),
    ).exists()
    if recent_pending:
        return {"triggered": False, "reason": "pending exists"}

    enabled = os.getenv("SQS_PUBLISH_ENABLED", "0") == "1"
    queue_url = resolve_publish_queue_url()
    if not enabled:
        return {"triggered": False, "published": False, "reason": "sqs disabled"}
    if not queue_url:
        logger.error("reanalysis enqueue failed: publish queue URL is not set (userId=%s)", user.id)
        return {"triggered": False, "published": False, "reason": "publish queue missing"}

    obj = AnalysisResult.objects.create(
        user=user,
        character_name=latest.character_name,
        character_image_url=latest.character_image_url,
        summary="",
        tendency_personality="",
        tendency_behavior_pattern="",
        preference_likes="",
        preference_dislikes="",
        coaching_tips="",
        llm_status="pending",
        llm_requested_at=now,
        llm_error="",
        source_type="auto_refresh",
        source_id=latest.id,
    )

    payload = {
        "schemaVersion": "1",
        "eventType": "analysis.requested.v1",
        "analysisResultId": obj.id,
        "userId": obj.user_id,
        "sourceType": obj.source_type,
        "sourceId": obj.source_id,
        "requestedAt": now.isoformat(),
    }
    payload["ctx"] = build_analysis_ctx(user=user, analysis_result=obj)

    group_id = f"analysisResult:{obj.id}"
    dedup_id = f"analysisResult:{obj.id}:v1"
    publisher = get_publisher()
    publish_result = publisher.publish_fifo(
        queue_url=queue_url,
        message_group_id=group_id,
        message_deduplication_id=dedup_id,
        payload=payload,
    )
    logger.info(
        "reanalysis enqueue published: analysisResultId=%s messageId=%s groupId=%s dedupId=%s",
        obj.id,
        publish_result.message_id,
        group_id,
        dedup_id,
    )

    return {"triggered": True, "published": True, "analysisResultId": obj.id}

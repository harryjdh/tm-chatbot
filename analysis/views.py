import os
import json
import logging
from datetime import timedelta
from typing import Any

from django.db.models import QuerySet
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.serializers import UserSummarySerializer
from analysis.models import AnalysisResult, EgogramType
from analysis.serializers import (
    AnalysisResultCreateRequestSerializer,
    AnalysisResultDetailSerializer,
    AnalysisResultListItemSerializer,
)
from analysis.ctx_builder import build_analysis_ctx
from core.services import get_current_local_user
from core.sqs_publisher import get_publisher, resolve_publish_queue_url
from quests.models import QuestTemplate, UserQuest

logger = logging.getLogger(__name__)


def _first_non_empty(*values):
    for value in values:
        if isinstance(value, str):
            if value.strip():
                return value.strip()
        elif value is not None:
            return value
    return ""


def _normalize_parsed(parsed, raw):
    if isinstance(parsed, dict):
        return parsed
    if isinstance(parsed, str):
        try:
            loaded = json.loads(parsed)
            if isinstance(loaded, dict):
                return loaded
        except Exception:
            return {}
    if isinstance(raw, str):
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                return loaded
        except Exception:
            return {}
    return {}


def _extract_md_sections(report_text: str) -> list[str]:
    if not report_text or not isinstance(report_text, str):
        return []

    lines = report_text.splitlines()
    sections: list[str] = []
    current: list[str] = []

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("## "):
            if current:
                text = "\n".join(current).strip()
                if text:
                    sections.append(text)
                current = []
            continue
        current.append(line)

    if current:
        text = "\n".join(current).strip()
        if text:
            sections.append(text)

    return sections


def _normalize_section_title(title: str) -> str:
    if not isinstance(title, str):
        return ""
    return title.strip().replace(" ", "").lower()


def _extract_md_sections_by_title(report_text: str) -> dict[str, str]:
    if not report_text or not isinstance(report_text, str):
        return {}

    lines = report_text.splitlines()
    sections: dict[str, str] = {}
    current_title = ""
    current_body: list[str] = []

    def flush():
        nonlocal current_title, current_body
        if not current_title:
            current_body = []
            return
        body = "\n".join(current_body).strip()
        if body:
            sections[_normalize_section_title(current_title)] = body
        current_body = []

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("## "):
            flush()
            current_title = stripped[3:].strip()
            continue
        current_body.append(line)

    flush()
    return sections


def _extract_preface_block(report_text: str) -> str:
    if not report_text or not isinstance(report_text, str):
        return ""
    lines = report_text.splitlines()
    preface_lines: list[str] = []
    for line in lines:
        if line.strip().startswith("## "):
            break
        preface_lines.append(line)
    return "\n".join(preface_lines).strip()


def _strip_markdown_emphasis(text: str) -> str:
    if not isinstance(text, str):
        return ""
    v = text.strip()
    if v.startswith("**") and v.endswith("**") and len(v) >= 4:
        v = v[2:-2].strip()
    if v.startswith("*") and v.endswith("*") and len(v) >= 2:
        v = v[1:-1].strip()
    return v


def _normalize_for_name_compare(text: str) -> str:
    if not isinstance(text, str):
        return ""
    v = _strip_markdown_emphasis(text)
    v = v.replace("\n", "").replace("\r", "").replace("\t", "")
    v = v.replace(" ", "")
    v = v.replace("*", "").replace("_", "").replace("`", "").replace("#", "")
    return v.strip().lower()


def _looks_like_egogram_code(text: str) -> bool:
    if not isinstance(text, str):
        return False
    v = text.strip()
    return len(v) == 5 and v.isalpha() and v.upper() == v


def _extract_agent_quests(parsed_dict: dict) -> tuple[list[str], list[str]]:
    raw_quests = parsed_dict.get("quests")
    if not isinstance(raw_quests, list):
        return ([], [])

    daily: list[str] = []
    weekly: list[str] = []
    for item in raw_quests:
        if not isinstance(item, dict):
            continue
        action = item.get("action")
        freq = item.get("frequency")
        if not isinstance(action, str) or not action.strip():
            continue
        title = action.strip()
        freq_norm = str(freq or "").strip().lower()
        if freq_norm == "weekly":
            if title not in weekly:
                weekly.append(title)
        else:
            if title not in daily:
                daily.append(title)
    return (daily, weekly)


def _ensure_user_quests_from_agent(*, user, parsed_dict: dict) -> None:
    daily_titles, weekly_titles = _extract_agent_quests(parsed_dict)
    if not daily_titles and not weekly_titles:
        return

    today = timezone.localdate()
    week_start = today - timedelta(days=today.weekday())

    # Keep a full template pool so deleted quests can be replaced with different ones.
    for title in daily_titles:
        QuestTemplate.objects.get_or_create(
            title=title,
            type="daily",
            defaults={"description": "", "is_active": True},
        )
    for title in weekly_titles:
        QuestTemplate.objects.get_or_create(
            title=title,
            type="weekly",
            defaults={"description": "", "is_active": True},
        )

    if daily_titles:
        existing_daily_count = (
            UserQuest.objects.filter(user=user, period_date=today, quest_template__type="daily")
            .exclude(status="deleted")
            .count()
        )
        if existing_daily_count == 0:
            for title in daily_titles[:5]:
                template, _ = QuestTemplate.objects.get_or_create(
                    title=title,
                    type="daily",
                    defaults={"description": "", "is_active": True},
                )
                UserQuest.objects.create(
                    user=user,
                    quest_template=template,
                    status="pending",
                    period_date=today,
                )

    if weekly_titles:
        existing_weekly_count = (
            UserQuest.objects.filter(user=user, week_start_date=week_start, quest_template__type="weekly")
            .exclude(status="deleted")
            .count()
        )
        if existing_weekly_count == 0:
            for title in weekly_titles[:3]:
                template, _ = QuestTemplate.objects.get_or_create(
                    title=title,
                    type="weekly",
                    defaults={"description": "", "is_active": True},
                )
                UserQuest.objects.create(
                    user=user,
                    quest_template=template,
                    status="pending",
                    week_start_date=week_start,
                )


def _is_summary_name_only(summary_text: str, character_name: str) -> bool:
    s_norm = _normalize_for_name_compare(summary_text)
    if not s_norm:
        return False
    c_norm = _normalize_for_name_compare(character_name)
    if c_norm and s_norm == c_norm:
        return True
    return _looks_like_character_name(summary_text)


def _looks_like_character_name(text: str) -> bool:
    if not isinstance(text, str):
        return False
    v = _strip_markdown_emphasis(text)
    if not v:
        return False
    if len(v) > 24:
        return False
    return ("타마" in v) or ("탐험가" in v)


class AnalysisResultDetailView(APIView):
    def get(self, request, id: int):
        obj = AnalysisResult.objects.filter(id=id).first()
        if obj is None:
            return Response({"detail": "Not found"}, status=404)
        return Response(AnalysisResultDetailSerializer(obj).data)


class AnalysisResultCreateView(APIView):
    def post(self, request):
        serializer = AnalysisResultCreateRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        user = User.objects.filter(id=data["userId"]).first()
        if user is None:
            return Response({"detail": "User not found"}, status=404)

        obj = AnalysisResult.objects.create(
            user=user,
            character_name=data["characterName"],
            character_image_url=data.get("characterImageUrl", ""),
            summary=data.get("summary", ""),
            tendency_personality=data.get("tendencyPersonality", ""),
            tendency_behavior_pattern=data.get("tendencyBehaviorPattern", ""),
            preference_likes=data.get("preferenceLikes", ""),
            preference_dislikes=data.get("preferenceDislikes", ""),
            coaching_tips=data.get("coachingTips", ""),
        )

        return Response({"id": obj.id, "createdAt": obj.created_at})


class UserAnalysisResultsView(APIView):
    def get(self, request, userId: int):
        qs: QuerySet[AnalysisResult] = AnalysisResult.objects.filter(user_id=userId).order_by("-created_at")

        page = int(request.query_params.get("page", "1") or 1)
        page_size = int(request.query_params.get("pageSize", "20") or 20)
        page = max(page, 1)
        page_size = max(min(page_size, 100), 1)
        offset = (page - 1) * page_size

        total_count = qs.count()
        items = qs[offset : offset + page_size]
        return Response(
            {
                "items": AnalysisResultListItemSerializer(items, many=True).data,
                "totalCount": total_count,
            }
        )


class MypageView(APIView):
    def get(self, request):
        user = get_current_local_user(request)
        recent = AnalysisResult.objects.filter(user=user).order_by("-created_at")[:5]
        return Response(
            {
                "user": UserSummarySerializer(user).data,
                "recentAnalysisResults": AnalysisResultListItemSerializer(recent, many=True).data,
            }
        )


class AnalysisResultEnqueueView(APIView):
    def post(self, request, id: int):
        user = get_current_local_user(request)
        obj = AnalysisResult.objects.filter(id=id, user=user).first()
        if obj is None:
            return Response({"detail": "Not found"}, status=404)

        if os.getenv("SQS_PUBLISH_ENABLED", "0") != "1":
            return Response({"published": False, "reason": "SQS_PUBLISH_ENABLED is not set to 1"}, status=200)

        queue_url = resolve_publish_queue_url()
        if not queue_url:
            logger.error("enqueue failed: publish queue URL is not set (analysisResultId=%s)", obj.id)
            return Response(
                {"published": False, "reason": "SQS_PUBLISH_QUEUE_URL is not set"},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        group_id = f"analysisResult:{obj.id}"
        dedup_id = f"analysisResult:{obj.id}:v1"

        payload = {
            "schemaVersion": "1",
            "eventType": "analysis.requested.v1",
            "analysisResultId": obj.id,
            "userId": obj.user_id,
            "sourceType": obj.source_type,
            "sourceId": obj.source_id,
            "requestedAt": timezone.now().isoformat(),
        }
        payload["ctx"] = build_analysis_ctx(user=user, analysis_result=obj)

        publisher = get_publisher()
        publish_result = publisher.publish_fifo(
            queue_url=queue_url,
            message_group_id=group_id,
            message_deduplication_id=dedup_id,
            payload=payload,
        )
        logger.info(
            "enqueue published: analysisResultId=%s messageId=%s groupId=%s dedupId=%s",
            obj.id,
            publish_result.message_id,
            group_id,
            dedup_id,
        )

        obj.llm_status = "pending"
        obj.llm_requested_at = timezone.now()
        obj.llm_error = ""
        obj.save(update_fields=["llm_status", "llm_requested_at", "llm_error", "updated_at"])

        return Response({"published": True, "analysisResultId": obj.id})


class AnalysisResultCallbackView(APIView):
    authentication_classes: list = []
    permission_classes: list = []

    def post(self, request):
        payload = request.data if isinstance(request.data, dict) else {}
        source_event = payload.get("sourceEvent") if isinstance(payload.get("sourceEvent"), dict) else {}
        result_data = payload.get("result") if isinstance(payload.get("result"), dict) else {}

        analysis_result_id = source_event.get("analysisResultId") or payload.get("analysisResultId")
        try:
            analysis_result_id = int(analysis_result_id)
        except Exception:
            return Response({"detail": "analysisResultId is required"}, status=status.HTTP_400_BAD_REQUEST)

        obj = AnalysisResult.objects.filter(id=analysis_result_id).first()
        if obj is None:
            return Response({"detail": "Not found"}, status=status.HTTP_404_NOT_FOUND)

        raw = result_data.get("raw", "")
        parsed = result_data.get("parsed")
        response_keys = result_data.get("responseKeys")
        parsed_dict = _normalize_parsed(parsed, raw)
        report_text = parsed_dict.get("report_text") if isinstance(parsed_dict.get("report_text"), str) else ""

        sections = _extract_md_sections(report_text)
        sections_by_title = _extract_md_sections_by_title(report_text)
        preface_block = _extract_preface_block(report_text)
        preface_lines = [line.strip() for line in preface_block.splitlines() if line.strip()]
        preface_name_candidate = preface_lines[0] if preface_lines else ""
        summary_from_preface = "\n".join(preface_lines[1:]).strip() if len(preface_lines) > 1 else ""
        has_titled_sections = bool(sections_by_title)
        summary_by_title = _first_non_empty(
            sections_by_title.get("종합설명"),
            sections_by_title.get("종합평가"),
            sections_by_title.get("종합"),
            sections_by_title.get("요약"),
        )
        traits_by_title = _first_non_empty(
            sections_by_title.get("성향"),
            sections_by_title.get("성격"),
        )
        taste_by_title = _first_non_empty(
            sections_by_title.get("취향"),
            sections_by_title.get("선호"),
            sections_by_title.get("선호도"),
        )
        coaching_by_title = _first_non_empty(
            sections_by_title.get("행동코칭"),
            sections_by_title.get("행동코칭팁"),
            sections_by_title.get("코칭팁"),
            sections_by_title.get("코칭"),
        )
        character_name_by_title = _first_non_empty(
            sections_by_title.get("캐릭터"),
            sections_by_title.get("캐릭터이름"),
        )
        character_name_from_sections = sections[0] if len(sections) > 0 else ""
        summary_from_sections = sections[1] if len(sections) > 1 else ""
        traits_from_sections = sections[2] if len(sections) > 2 else ""
        taste_from_sections = sections[3] if len(sections) > 3 else ""
        coaching_from_sections = sections[-1] if len(sections) > 4 else ""
        summary_from_index_fallback = summary_from_sections if not has_titled_sections else ""
        traits_from_index_fallback = traits_from_sections if not has_titled_sections else ""
        taste_from_index_fallback = taste_from_sections if not has_titled_sections else ""
        coaching_from_index_fallback = coaching_from_sections if not has_titled_sections else ""
        parsed_character_name = _first_non_empty(
            parsed_dict.get("character_name"),
            parsed_dict.get("characterName"),
            parsed_dict.get("character"),
            parsed_dict.get("title"),
        )
        if _looks_like_egogram_code(parsed_character_name):
            parsed_character_name = ""

        character_name = _first_non_empty(
            _strip_markdown_emphasis(character_name_by_title) if _looks_like_character_name(character_name_by_title) else "",
            _strip_markdown_emphasis(preface_name_candidate) if _looks_like_character_name(preface_name_candidate) else "",
            character_name_from_sections if _looks_like_character_name(character_name_from_sections) else "",
            parsed_character_name,
            obj.character_name,
        )
        character_name = _strip_markdown_emphasis(character_name)

        summary = _first_non_empty(
            summary_by_title,
            summary_from_preface,
            summary_from_index_fallback,
            parsed_dict.get("summary"),
            parsed_dict.get("overall"),
            parsed_dict.get("overall_summary"),
            parsed_dict.get("종합설명"),
            obj.summary,
        )
        tendency_personality = _first_non_empty(
            traits_by_title,
            traits_from_index_fallback,
            parsed_dict.get("tendency_personality"),
            parsed_dict.get("traits"),
            parsed_dict.get("personality"),
            parsed_dict.get("성향"),
            obj.tendency_personality,
        )
        tendency_behavior_pattern = _first_non_empty(
            parsed_dict.get("tendency_behavior_pattern"),
            parsed_dict.get("behavior_pattern"),
            parsed_dict.get("behavior"),
            obj.tendency_behavior_pattern,
        )
        preference_likes = _first_non_empty(
            taste_by_title,
            taste_from_index_fallback,
            parsed_dict.get("preference_likes"),
            parsed_dict.get("taste"),
            parsed_dict.get("likes"),
            parsed_dict.get("취향"),
            obj.preference_likes,
        )
        preference_dislikes = _first_non_empty(
            parsed_dict.get("preference_dislikes"),
            parsed_dict.get("dislikes"),
            obj.preference_dislikes,
        )
        coaching_tips = _first_non_empty(
            coaching_by_title,
            coaching_from_index_fallback,
            parsed_dict.get("coaching_tips"),
            parsed_dict.get("coaching"),
            parsed_dict.get("tips"),
            parsed_dict.get("행동코칭"),
            obj.coaching_tips,
        )
        if (
            isinstance(summary, str)
            and isinstance(character_name, str)
            and _is_summary_name_only(summary, character_name)
        ):
            summary = _first_non_empty(
                summary_by_title,
                parsed_dict.get("overall"),
                parsed_dict.get("overall_summary"),
                parsed_dict.get("종합설명"),
                summary_from_preface,
                "",
            )

        obj.agent_raw = raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False)
        obj.agent_parsed = parsed if parsed is not None else parsed_dict
        obj.agent_response_keys = response_keys if isinstance(response_keys, list) else []
        obj.character_name = character_name
        obj.summary = summary
        obj.tendency_personality = tendency_personality
        obj.tendency_behavior_pattern = tendency_behavior_pattern
        obj.preference_likes = preference_likes
        obj.preference_dislikes = preference_dislikes
        obj.coaching_tips = coaching_tips
        obj.llm_status = "completed"
        obj.llm_error = ""
        obj.save(
            update_fields=[
                "agent_raw",
                "agent_parsed",
                "agent_response_keys",
                "character_name",
                "summary",
                "tendency_personality",
                "tendency_behavior_pattern",
                "preference_likes",
                "preference_dislikes",
                "coaching_tips",
                "llm_status",
                "llm_error",
                "updated_at",
            ]
        )
        _ensure_user_quests_from_agent(user=obj.user, parsed_dict=parsed_dict)

        return Response({"updated": True, "analysisResultId": obj.id}, status=status.HTTP_200_OK)

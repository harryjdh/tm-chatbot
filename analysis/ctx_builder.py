from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from django.utils import timezone

from accounts.models import User
from analysis.models import AnalysisResult, EgogramType
from quests.models import UserQuest
from sns_integration.models import YoutubeProfileSnapshot
from selfcheck.models import SelfCheckEntry


def _split_hobbies(text: str) -> list[str]:
    raw = (text or "").strip()
    if not raw:
        return []
    parts: list[str] = []
    for chunk in raw.replace("\n", ",").split(","):
        v = chunk.strip()
        if v:
            parts.append(v)
    return parts


def _maybe_s3_uri(value: str | None) -> str | None:
    if not value:
        return None
    v = value.strip()
    if not v:
        return None
    return v


@dataclass(frozen=True)
class BuildCtxOptions:
    locale: str = "ko-KR"
    max_completed_quests: int = 10


def build_analysis_ctx(*, user: User, analysis_result: AnalysisResult, opts: BuildCtxOptions | None = None) -> dict[str, Any]:
    opts = opts or BuildCtxOptions()

    last_selfcheck = SelfCheckEntry.objects.filter(user=user).order_by("-created_at").first()

    profile: dict[str, Any] = {
        "age": user.age,
        "gender": user.gender,
    }

    if last_selfcheck:
        if last_selfcheck.mbti:
            profile["mbti"] = last_selfcheck.mbti
        profile["hobbies"] = _split_hobbies(last_selfcheck.hobby)
        if last_selfcheck.sleep_pattern:
            profile["sleep_pattern"] = last_selfcheck.sleep_pattern
        profile["exercise"] = bool(last_selfcheck.exercise_flag)
        if last_selfcheck.pet_type:
            profile["pet_type"] = last_selfcheck.pet_type
        if last_selfcheck.outing_per_week is not None:
            profile["weekly_outings"] = last_selfcheck.outing_per_week

    profile = {k: v for k, v in profile.items() if v is not None}

    ego_code = (analysis_result.character_name or "").strip() or None
    ego_analysis = ""
    if ego_code:
        ego = EgogramType.objects.filter(code=ego_code).first()
        if ego and ego.interpretation:
            ego_analysis = ego.interpretation

    egogram: dict[str, Any] = {}
    if ego_code:
        egogram["code"] = ego_code
    if ego_analysis:
        egogram["analysis"] = ego_analysis

    completed_qs = (
        UserQuest.objects.filter(user=user, status="completed")
        .exclude(completed_at=None)
        .select_related("quest_template")
        .order_by("-completed_at")[: opts.max_completed_quests]
    )

    completed_quests: list[dict[str, Any]] = []
    for uq in completed_qs:
        completed_quests.append(
            {
                "action": uq.quest_template.title,
                "frequency": uq.quest_template.type,
                "completed_at": uq.completed_at.date().isoformat() if uq.completed_at else None,
            }
        )

    # Best-effort: overall achievement rate in existing quests (excluding deleted)
    total_cnt = UserQuest.objects.filter(user=user).exclude(status="deleted").count()
    completed_cnt = UserQuest.objects.filter(user=user, status="completed").count()
    achievement_rate = (completed_cnt / total_cnt) if total_cnt else None

    is_new_user = False
    if user.created_at:
        is_new_user = (timezone.now() - user.created_at).days < 7

    behavior: dict[str, Any] = {
        "is_new_user": is_new_user,
        "current_character_id": (analysis_result.character_name or ""),
        "completed_quests": [q for q in completed_quests if q.get("completed_at")],
        "login_rate": None,
        "login_streak_days": None,
    }
    if achievement_rate is not None:
        behavior["achievement_rate"] = round(float(achievement_rate), 4)

    pointers: dict[str, Any] = {}
    if last_selfcheck:
        file_uri = _maybe_s3_uri(last_selfcheck.self_intro_doc_path)
        voice_uri = _maybe_s3_uri(last_selfcheck.speech_audio_path)
        if file_uri:
            pointers["file_uris"] = [file_uri]
        if voice_uri:
            pointers["voice_uris"] = [voice_uri]

    ctx: dict[str, Any] = {
        "locale": opts.locale,
        "profile": profile,
    }

    latest_youtube = YoutubeProfileSnapshot.objects.filter(user=user).order_by("-synced_at", "-id").first()
    if latest_youtube and isinstance(latest_youtube.profile, dict):
        videos = latest_youtube.profile.get("videos")
        posts = len(videos) if isinstance(videos, list) else None
        channels = latest_youtube.profile.get("channels")
        youtube_subscriptions: list[str] = []
        if isinstance(channels, list):
            for ch in channels:
                if not isinstance(ch, dict):
                    continue
                title = ch.get("title")
                if isinstance(title, str) and title.strip():
                    youtube_subscriptions.append(title.strip())
        youtube_subscriptions = youtube_subscriptions[:50]
        topic_set: set[str] = set()
        if isinstance(videos, list):
            for v in videos:
                if not isinstance(v, dict):
                    continue
                tags = v.get("tags")
                if isinstance(tags, list):
                    for t in tags:
                        if isinstance(t, str) and t.strip():
                            topic_set.add(t.strip())

        features: dict[str, Any] = {
            "sns_stats": {
                "posts": posts,
                "topics_top": list(topic_set)[:10],
            },
            "sns_states": {
                "youtube_subscriptions": youtube_subscriptions,
                "youtube_keywords": sorted(topic_set)[:50],
            },
        }
        ctx["features"] = features
    if egogram:
        ctx["egogram"] = egogram
    if behavior:
        ctx["behavior"] = behavior
    if pointers:
        ctx["pointers"] = pointers

    return ctx

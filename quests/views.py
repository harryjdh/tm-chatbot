from datetime import date, timedelta

from django.db.models import Count, Q
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.views import APIView

from analysis.models import AnalysisResult
from analysis.reanalysis import ensure_recent_analysis
from core.services import get_current_local_user
from quests.models import QuestTemplate, UserQuest
from quests.serializers import (
    QuestBulkStatusRequestSerializer,
    QuestStatusUpdateRequestSerializer,
)


def _dedupe_active_userquests(*, user, quest_type: str, base_date: date | None, week_start: date | None) -> None:
    qs = UserQuest.objects.filter(user=user, quest_template__type=quest_type).exclude(status="deleted")
    if quest_type == "daily":
        qs = qs.filter(period_date=base_date)
    else:
        qs = qs.filter(week_start_date=week_start)

    rows = list(qs.select_related("quest_template").order_by("id"))
    seen_titles: set[str] = set()
    for row in rows:
        title = row.quest_template.title
        if title in seen_titles:
            # System dedupe should not pollute user-facing deleted history.
            row.delete()
            continue
        seen_titles.add(title)


def _cleanup_shadow_deleted_duplicates(*, user, quest_type: str, base_date: date | None, week_start: date | None) -> None:
    base_qs = UserQuest.objects.filter(user=user, quest_template__type=quest_type)
    if quest_type == "daily":
        base_qs = base_qs.filter(period_date=base_date)
    else:
        base_qs = base_qs.filter(week_start_date=week_start)

    active_titles = set(base_qs.exclude(status="deleted").values_list("quest_template__title", flat=True))
    if not active_titles:
        return

    # Remove stale deleted rows when the same title already exists as active.
    base_qs.filter(status="deleted", quest_template__title__in=active_titles).delete()


def _pick_replacement_template(*, quest_type: str, active_titles: set[str], deleted_title: str | None = None) -> QuestTemplate | None:
    # Prefer a different title first.
    preferred_qs = QuestTemplate.objects.filter(type=quest_type, is_active=True).exclude(title__in=active_titles)
    if deleted_title:
        preferred_qs = preferred_qs.exclude(title=deleted_title)
    candidate = preferred_qs.order_by("id").first()
    if candidate is not None:
        return candidate

    # Fallback: allow reusing deleted title to keep fixed card counts.
    return (
        QuestTemplate.objects.filter(type=quest_type, is_active=True)
        .exclude(title__in=active_titles)
        .order_by("id")
        .first()
    )


def _ensure_quest_counts(*, user, base_date: date, week_start: date) -> None:
    daily_target = 5
    weekly_target = 3
    _dedupe_active_userquests(user=user, quest_type="daily", base_date=base_date, week_start=None)
    _dedupe_active_userquests(user=user, quest_type="weekly", base_date=None, week_start=week_start)
    _cleanup_shadow_deleted_duplicates(user=user, quest_type="daily", base_date=base_date, week_start=None)
    _cleanup_shadow_deleted_duplicates(user=user, quest_type="weekly", base_date=None, week_start=week_start)

    daily_active_qs = (
        UserQuest.objects.filter(user=user, period_date=base_date, quest_template__type="daily")
        .exclude(status="deleted")
        .select_related("quest_template")
        .order_by("id")
    )
    daily_missing = max(0, daily_target - daily_active_qs.count())
    if daily_missing > 0:
        active_daily_titles = set(daily_active_qs.values_list("quest_template__title", flat=True))
        for _ in range(daily_missing):
            template = _pick_replacement_template(quest_type="daily", active_titles=active_daily_titles)
            if template is None:
                break
            UserQuest.objects.create(
                user=user,
                quest_template=template,
                status="pending",
                period_date=base_date,
            )
            active_daily_titles.add(template.title)

    weekly_active_qs = (
        UserQuest.objects.filter(user=user, week_start_date=week_start, quest_template__type="weekly")
        .exclude(status="deleted")
        .select_related("quest_template")
        .order_by("id")
    )
    weekly_missing = max(0, weekly_target - weekly_active_qs.count())
    if weekly_missing > 0:
        active_weekly_titles = set(weekly_active_qs.values_list("quest_template__title", flat=True))
        for _ in range(weekly_missing):
            template = _pick_replacement_template(quest_type="weekly", active_titles=active_weekly_titles)
            if template is None:
                break
            UserQuest.objects.create(
                user=user,
                quest_template=template,
                status="pending",
                week_start_date=week_start,
            )
            active_weekly_titles.add(template.title)


def _create_replacement_for_deleted(*, user, deleted_obj: UserQuest) -> None:
    quest_type = deleted_obj.quest_template.type
    period_date = deleted_obj.period_date
    week_start_date = deleted_obj.week_start_date

    base_qs = UserQuest.objects.filter(user=user, quest_template__type=quest_type)
    if quest_type == "daily":
        base_qs = base_qs.filter(period_date=period_date)
    else:
        base_qs = base_qs.filter(week_start_date=week_start_date)

    active_titles = set(
        base_qs.exclude(status="deleted").values_list("quest_template__title", flat=True)
    )
    deleted_title = deleted_obj.quest_template.title

    candidate = _pick_replacement_template(
        quest_type=quest_type,
        active_titles=active_titles,
        deleted_title=deleted_title,
    )
    if candidate is None:
        return

    create_kwargs = {
        "user": user,
        "quest_template": candidate,
        "status": "pending",
    }
    if quest_type == "daily":
        create_kwargs["period_date"] = period_date
    else:
        create_kwargs["week_start_date"] = week_start_date
    UserQuest.objects.create(**create_kwargs)


class HomeView(APIView):
    def get(self, request):
        user = get_current_local_user(request)
        try:
            ensure_recent_analysis(user=user, max_age_days=7)
        except Exception:
            pass
        today = timezone.localdate()
        week_start = today - timedelta(days=today.weekday())
        _ensure_quest_counts(user=user, base_date=today, week_start=week_start)

        latest_result = (
            AnalysisResult.objects.filter(user=user).order_by("-created_at").first()
        )
        character = {
            "name": latest_result.character_name if latest_result else "",
            "imageUrl": latest_result.character_image_url if latest_result else "",
            "status": latest_result.summary if latest_result else "",
        }

        daily_qs = list(
            UserQuest.objects.filter(user=user, period_date=today)
            .exclude(status="deleted")
            .select_related("quest_template")
            .filter(quest_template__type="daily")
            .order_by("id")
        )
        weekly_qs = list(
            UserQuest.objects.filter(user=user, week_start_date=week_start)
            .exclude(status="deleted")
            .select_related("quest_template")
            .filter(quest_template__type="weekly")
            .order_by("id")
        )

        def pick_home_daily(items: list[UserQuest]) -> list[UserQuest]:
            if not items:
                return []
            # Keep three slots stable: if a slot is completed, pull the next pending quest
            # from the rest of the page list; if none exists, keep the completed one.
            visible = list(items[:3])
            if len(items) <= 3:
                return visible

            remainder_pending = [q for q in items[3:] if q.status != "completed"]
            replace_idx = 0
            for idx, q in enumerate(visible):
                if q.status == "completed" and replace_idx < len(remainder_pending):
                    visible[idx] = remainder_pending[replace_idx]
                    replace_idx += 1
            return visible

        def pick_home_weekly(items: list[UserQuest]) -> UserQuest | None:
            if not items:
                return None
            for q in items:
                if q.status != "completed":
                    return q
            return items[-1]

        def to_item(uq: UserQuest):
            return {
                "userQuestId": uq.id,
                "title": uq.quest_template.title,
                "description": uq.quest_template.description,
                "status": uq.status,
            }

        home_daily = pick_home_daily(daily_qs)
        home_weekly = pick_home_weekly(weekly_qs)

        return Response(
            {
                "user": {"id": user.id, "email": user.email, "name": user.name},
                "character": character,
                "dailyQuests": [to_item(q) for q in home_daily],
                "weeklyQuest": to_item(home_weekly) if home_weekly else None,
            }
        )


class QuestsView(APIView):
    def get(self, request):
        user = get_current_local_user(request)
        date_str = request.query_params.get("date")
        if date_str:
            base_date = date.fromisoformat(date_str)
        else:
            base_date = timezone.localdate()
        week_start = base_date - timedelta(days=base_date.weekday())
        _ensure_quest_counts(user=user, base_date=base_date, week_start=week_start)

        qs = UserQuest.objects.filter(user=user).exclude(status="deleted").select_related("quest_template")
        daily = qs.filter(period_date=base_date, quest_template__type="daily").order_by("id")
        weekly = qs.filter(week_start_date=week_start, quest_template__type="weekly").order_by("id")

        def to_item(uq: UserQuest):
            return {
                "userQuestId": uq.id,
                "title": uq.quest_template.title,
                "description": uq.quest_template.description,
                "status": uq.status,
            }

        return Response(
            {
                "daily": [to_item(q) for q in daily],
                "weekly": [to_item(q) for q in weekly],
            }
        )


class QuestStatusView(APIView):
    def patch(self, request, userQuestId: int):
        user = get_current_local_user(request)
        obj = UserQuest.objects.filter(id=userQuestId, user=user).first()
        if obj is None:
            return Response({"detail": "Not found"}, status=404)

        serializer = QuestStatusUpdateRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        status_value = serializer.validated_data["status"]
        obj.status = status_value
        if status_value == "completed":
            obj.completed_at = timezone.now()
        obj.save(update_fields=["status", "completed_at"])
        if status_value == "deleted":
            _create_replacement_for_deleted(user=user, deleted_obj=obj)
        return Response({"userQuestId": obj.id, "status": obj.status})


class QuestBulkStatusView(APIView):
    def patch(self, request):
        user = get_current_local_user(request)
        serializer = QuestBulkStatusRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ids = serializer.validated_data["userQuestIds"]
        status_value = serializer.validated_data["status"]
        qs = UserQuest.objects.filter(user=user, id__in=ids)
        updated = 0
        now = timezone.now()
        for obj in qs:
            obj.status = status_value
            if status_value == "completed":
                obj.completed_at = now
            obj.save(update_fields=["status", "completed_at"])
            if status_value == "deleted":
                _create_replacement_for_deleted(user=user, deleted_obj=obj)
            updated += 1
        return Response({"updatedCount": updated})


class QuestHistoryByDateView(APIView):
    def get(self, request):
        user = get_current_local_user(request)
        date_str = request.query_params.get("date")
        if not date_str:
            return Response({"detail": "date is required"}, status=400)
        target = date.fromisoformat(date_str)
        week_start = target - timedelta(days=target.weekday())

        qs = UserQuest.objects.filter(user=user).select_related("quest_template")
        daily = qs.filter(period_date=target, quest_template__type="daily")
        weekly = qs.filter(week_start_date=week_start, quest_template__type="weekly")

        def to_daily(uq: UserQuest):
            return {
                "userQuestId": uq.id,
                "title": uq.quest_template.title,
                "description": uq.quest_template.description,
                "status": uq.status,
                "completedAt": uq.completed_at,
            }

        def to_weekly(uq: UserQuest):
            return {
                "userQuestId": uq.id,
                "title": uq.quest_template.title,
                "description": uq.quest_template.description,
                "status": uq.status,
                "weekStartDate": str(uq.week_start_date) if uq.week_start_date else None,
            }

        return Response(
            {
                "date": date_str,
                "dailyQuests": [to_daily(q) for q in daily],
                "weeklyQuests": [to_weekly(q) for q in weekly],
            }
        )


class QuestHistorySummaryView(APIView):
    def get(self, request):
        user = get_current_local_user(request)
        year = request.query_params.get("year")
        month = request.query_params.get("month")
        if not year or not month:
            return Response({"detail": "year and month are required"}, status=400)
        year_i = int(year)
        month_i = int(month)
        first = date(year_i, month_i, 1)
        if month_i == 12:
            next_month = date(year_i + 1, 1, 1)
        else:
            next_month = date(year_i, month_i + 1, 1)

        qs = UserQuest.objects.filter(user=user).select_related("quest_template")
        # daily quests within month (include deleted so deleted dots can be shown)
        daily = qs.filter(period_date__gte=first, period_date__lt=next_month, quest_template__type="daily")
        by_day = (
            daily.values("period_date")
            .annotate(
                total=Count("id"),
                completed=Count("id", filter=Q(status="completed")),
                deleted=Count("id", filter=Q(status="deleted")),
            )
            .order_by("period_date")
        )

        days = []
        for row in by_day:
            d = row["period_date"]
            days.append(
                {
                    "date": d.isoformat(),
                    "hasQuest": row["total"] > 0,
                    "completedCount": row["completed"],
                    "deletedCount": row["deleted"],
                    "totalCount": row["total"],
                }
            )

        return Response({"year": year_i, "month": month_i, "days": days})

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.utils import timezone

from apps.chat.verifier import VerificationResult

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ExternalQuest:
    id: int
    title: str = ""
    difficulty: str = ""
    status: str = ""


@dataclass(slots=True)
class ExternalQuestStep:
    id: int | None = None
    step_no: int = 0
    title: str = ""
    instructions: str = ""
    success_keywords: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ExternalQuestProgress:
    status: str = ""


@dataclass(slots=True)
class ActiveQuestState:
    quest: ExternalQuest | None
    step: ExternalQuestStep | None
    progress: ExternalQuestProgress | None


class QuestBackendService:
    def __init__(self) -> None:
        self.backend_mode = str(getattr(settings, "QUEST_BACKEND_MODE", "api")).strip().lower()

    def ensure_profile(self, user_id: int) -> None:
        # Profile/quest preferences are owned by analysis quest backend in API mode.
        _ = user_id
        return None

    def set_preferred_difficulty(self, *, user_id: int, difficulty: str) -> None:
        if self._is_local_mode():
            logger.info("Local quest mode: skip preferred difficulty update (no local preference model)")
            _ = (user_id, difficulty)
            return
        endpoint = str(getattr(settings, "QUEST_API_DIFFICULTY_PATH", "")).strip()
        if not endpoint:
            logger.info("QUEST_API_DIFFICULTY_PATH is empty; skip difficulty update")
            return
        payload = {"user_id": user_id, "preferred_difficulty": difficulty}
        self._external_request(method="POST", path=endpoint, payload=payload, default={})

    def get_active_state(self, user_id: int) -> ActiveQuestState:
        if self._is_local_mode():
            return self._get_local_active_state(user_id=user_id)
        endpoint = str(getattr(settings, "QUEST_API_ACTIVE_PATH", "/api/quests/active")).strip()
        response = self._external_request(
            method="GET",
            path=endpoint,
            query={"user_id": user_id},
            default={},
        )
        return self._map_external_active_state(response)

    def apply_verification(
        self,
        *,
        user_id: int,
        quest: ExternalQuest | None,
        step: ExternalQuestStep | None,
        verification: VerificationResult,
        user_message: str,
    ) -> ActiveQuestState:
        if self._is_local_mode():
            _ = user_message
            return self._apply_local_verification(
                user_id=user_id,
                quest=quest,
                verification=verification,
            )
        endpoint = str(getattr(settings, "QUEST_API_PROGRESS_PATH", "")).strip()
        quest_id = getattr(quest, "id", None)
        step_no = getattr(step, "step_no", None)
        if not endpoint or quest_id is None or step_no is None:
            return self.get_active_state(user_id=user_id)

        payload = {
            "user_id": user_id,
            "quest_id": quest_id,
            "step_no": step_no,
            "is_completed": verification.is_completed,
            "score": verification.score,
            "reason": verification.reason,
            "should_update": verification.should_update,
            "evidence_text": user_message,
        }
        response = self._external_request(method="POST", path=endpoint, payload=payload, default={})
        mapped = self._map_external_active_state(response)
        if mapped.quest is None:
            return self.get_active_state(user_id=user_id)
        return mapped

    def record_event(
        self,
        *,
        user_id: int,
        event_type: str,
        message: str = "",
        quest: ExternalQuest | None = None,
        step: ExternalQuestStep | None = None,
        metadata: dict | None = None,
    ) -> None:
        if self._is_local_mode():
            _ = (user_id, event_type, message, quest, step, metadata)
            return
        endpoint = str(getattr(settings, "QUEST_API_EVENT_PATH", "")).strip()
        if not endpoint:
            return
        payload = {
            "user_id": user_id,
            "event_type": event_type,
            "message": message,
            "quest_id": getattr(quest, "id", None),
            "step_no": getattr(step, "step_no", None),
            "metadata": metadata or {},
        }
        self._external_request(method="POST", path=endpoint, payload=payload, default={})

    def prune_old_events(self, *, user_id: int | None = None, retention_days: int | None = None) -> int:
        _ = (user_id, retention_days)
        # Retention is owned by quest backend in API mode.
        return 0

    def regenerate_quests(self, user_id: int | None = None) -> int:
        if self._is_local_mode():
            logger.info("Local quest mode: regenerate_quests is not implemented")
            _ = user_id
            return 0
        endpoint = str(getattr(settings, "QUEST_API_REGEN_PATH", "/api/quests/regen")).strip()
        payload: dict[str, Any] = {}
        if user_id is not None:
            payload["user_id"] = user_id
        response = self._external_request(method="POST", path=endpoint, payload=payload, default={})
        regenerated_count = response.get("regenerated_count", 0)
        try:
            return int(regenerated_count)
        except (TypeError, ValueError):
            return 0

    def _map_external_active_state(self, payload: dict[str, Any]) -> ActiveQuestState:
        if not isinstance(payload, dict):
            return ActiveQuestState(quest=None, step=None, progress=None)

        quest_id = self._as_int(payload.get("quest_id"))
        if quest_id is None:
            return ActiveQuestState(quest=None, step=None, progress=None)

        quest = ExternalQuest(
            id=quest_id,
            title=str(payload.get("title", "") or ""),
            difficulty=str(payload.get("difficulty", "") or ""),
            status=str(payload.get("status", "") or ""),
        )

        step_no = self._as_int(payload.get("current_step_no"))
        step: ExternalQuestStep | None = None
        if step_no is not None:
            success_keywords_raw = payload.get("current_step_success_keywords", [])
            success_keywords = [str(item) for item in success_keywords_raw] if isinstance(success_keywords_raw, list) else []
            step = ExternalQuestStep(
                id=self._as_int(payload.get("current_step_id")),
                step_no=step_no,
                title=str(payload.get("current_step_title", "") or ""),
                instructions=str(payload.get("current_step_instructions", "") or ""),
                success_keywords=success_keywords,
            )

        progress_status = payload.get("step_status")
        progress = ExternalQuestProgress(status=str(progress_status)) if progress_status is not None else None
        return ActiveQuestState(quest=quest, step=step, progress=progress)

    @staticmethod
    def _as_int(value: Any) -> int | None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    def _is_local_mode(self) -> bool:
        return self.backend_mode in {"local", "internal", "orm"}

    def _get_local_active_state(self, *, user_id: int) -> ActiveQuestState:
        from quests.models import UserQuest

        user_quest = (
            UserQuest.objects.filter(user_id=user_id)
            .exclude(status="deleted")
            .exclude(status="completed")
            .select_related("quest_template")
            .order_by("-created_at")
            .first()
        )
        if user_quest is None:
            return ActiveQuestState(quest=None, step=None, progress=None)

        quest = ExternalQuest(
            id=user_quest.id,
            title=user_quest.quest_template.title,
            difficulty=user_quest.quest_template.type,
            status=user_quest.status,
        )
        step = ExternalQuestStep(
            id=user_quest.id,
            step_no=1,
            title=user_quest.quest_template.title,
            instructions=user_quest.quest_template.description or "",
            success_keywords=[],
        )
        progress = ExternalQuestProgress(status=user_quest.status)
        return ActiveQuestState(quest=quest, step=step, progress=progress)

    def _apply_local_verification(
        self,
        *,
        user_id: int,
        quest: ExternalQuest | None,
        verification: VerificationResult,
    ) -> ActiveQuestState:
        from quests.models import UserQuest

        quest_id = getattr(quest, "id", None)
        if quest_id is None or not verification.should_update:
            return self._get_local_active_state(user_id=user_id)

        user_quest = UserQuest.objects.filter(id=quest_id, user_id=user_id).first()
        if user_quest is None:
            return self._get_local_active_state(user_id=user_id)

        update_fields: list[str] = []
        if verification.is_completed:
            if user_quest.status != "completed":
                user_quest.status = "completed"
                update_fields.append("status")
            if user_quest.completed_at is None:
                user_quest.completed_at = timezone.now()
                update_fields.append("completed_at")
        else:
            if user_quest.status == "pending":
                user_quest.status = "in_progress"
                update_fields.append("status")

        if update_fields:
            user_quest.save(update_fields=update_fields)

        return self._get_local_active_state(user_id=user_id)

    def _external_request(
        self,
        *,
        method: str,
        path: str,
        query: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
        default: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if self.backend_mode != "api":
            logger.warning("QUEST_BACKEND_MODE is not 'api'; returning default response")
            return default or {}

        base_url = str(getattr(settings, "QUEST_API_BASE_URL", "")).rstrip("/")
        if not base_url:
            logger.warning("QUEST_API_BASE_URL is empty; returning default response")
            return default or {}

        normalized_path = path if path.startswith("/") else f"/{path}"
        url = f"{base_url}{normalized_path}"
        if query:
            query_string = urlencode({k: v for k, v in query.items() if v is not None})
            if query_string:
                url = f"{url}?{query_string}"

        headers = {"Accept": "application/json"}
        token = str(getattr(settings, "QUEST_API_BEARER_TOKEN", "")).strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"

        body = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload).encode("utf-8")

        try:
            timeout = float(getattr(settings, "QUEST_API_TIMEOUT_SEC", 5))
        except (TypeError, ValueError):
            timeout = 5.0

        request_obj = Request(url=url, data=body, headers=headers, method=method.upper())
        try:
            with urlopen(request_obj, timeout=timeout) as response:
                raw = response.read().decode("utf-8")
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            logger.warning("Quest API HTTP error (%s %s): %s", method.upper(), normalized_path, detail)
            return default or {}
        except (URLError, OSError, TimeoutError) as exc:
            logger.warning("Quest API request failed (%s %s): %s", method.upper(), normalized_path, exc)
            return default or {}

        if not raw:
            return default or {}
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("Quest API returned non-JSON response (%s %s)", method.upper(), normalized_path)
            return default or {}
        return parsed if isinstance(parsed, dict) else (default or {})

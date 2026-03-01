from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_DNS, uuid5

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from rest_framework.test import APIRequestFactory

from accounts.models import User
from analysis.models import AnalysisResult
from analysis.views import AnalysisResultCallbackView
from quests.models import UserQuest


class Command(BaseCommand):
    help = "Import agent output JSON (out.json) into local AnalysisResult and run callback parser."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--file",
            type=str,
            required=True,
            help="Path to agent output json file (e.g. C:/Users/.../out.json)",
        )
        parser.add_argument(
            "--user-id",
            type=int,
            required=False,
            help="Existing local user id. If omitted, user is created/found by --email.",
        )
        parser.add_argument(
            "--email",
            type=str,
            default="local-agent-import@tamacoach.net",
            help="User email used when --user-id is not provided.",
        )
        parser.add_argument(
            "--name",
            type=str,
            default="Local Agent Import",
            help="User name used when creating a local user.",
        )
        parser.add_argument(
            "--cognito-sub",
            type=str,
            default="",
            help="Optional cognito_sub for created user.",
        )

    def handle(self, *args, **options):
        file_path = Path(str(options["file"])).expanduser().resolve()
        parsed = self._load_json(file_path)
        user = self._resolve_user(
            user_id=options.get("user_id"),
            email=str(options.get("email") or "").strip(),
            name=str(options.get("name") or "").strip(),
            cognito_sub=str(options.get("cognito_sub") or "").strip(),
        )

        raw_text = json.dumps(parsed, ensure_ascii=False)
        character_name = self._resolve_character_name(parsed)

        analysis = AnalysisResult.objects.create(
            user=user,
            character_name=character_name,
            llm_status="pending",
            llm_requested_at=timezone.now(),
            llm_error="",
            source_type="agentcore_local_import",
        )

        payload = {
            "analysisResultId": analysis.id,
            "result": {
                "raw": raw_text,
                "parsed": parsed,
                "responseKeys": sorted(parsed.keys()) if isinstance(parsed, dict) else [],
            },
        }
        response = self._invoke_callback(payload)
        if response.status_code >= 400:
            raise CommandError(f"Callback failed ({response.status_code}): {getattr(response, 'data', None)}")

        analysis.refresh_from_db()
        daily_quest_count = UserQuest.objects.filter(
            user=analysis.user,
            period_date=timezone.localdate(),
            quest_template__type="daily",
        ).exclude(status="deleted").count()
        week_start = timezone.localdate() - timedelta(days=timezone.localdate().weekday())
        weekly_quest_count = UserQuest.objects.filter(
            user=analysis.user,
            week_start_date=week_start,
            quest_template__type="weekly",
        ).exclude(status="deleted").count()

        self.stdout.write(
            self.style.SUCCESS(
                "Imported agent out.json successfully: "
                f"user_id={analysis.user_id}, analysis_result_id={analysis.id}, "
                f"llm_status={analysis.llm_status}, summary_len={len(analysis.summary or '')}, "
                f"daily_quests={daily_quest_count}, weekly_quests={weekly_quest_count}"
            )
        )

    def _load_json(self, path: Path) -> dict[str, Any]:
        if not path.exists():
            raise CommandError(f"File not found: {path}")
        if not path.is_file():
            raise CommandError(f"Not a file: {path}")

        decoded = ""
        for encoding in ("utf-8-sig", "utf-8", "cp949", "latin-1"):
            try:
                decoded = path.read_text(encoding=encoding)
                break
            except UnicodeDecodeError:
                continue
        if not decoded:
            raise CommandError(f"Could not decode json file: {path}")

        try:
            payload = json.loads(decoded)
        except json.JSONDecodeError as exc:
            raise CommandError(f"Invalid JSON: {exc}") from exc

        if not isinstance(payload, dict):
            raise CommandError("Top-level JSON must be an object")
        return payload

    def _resolve_user(self, *, user_id: int | None, email: str, name: str, cognito_sub: str) -> User:
        if user_id is not None:
            user = User.objects.filter(id=user_id).first()
            if user is None:
                raise CommandError(f"User not found: id={user_id}")
            return user

        if not email:
            raise CommandError("--email is required when --user-id is not provided")

        generated_sub = cognito_sub or str(uuid5(NAMESPACE_DNS, f"local-import:{email}"))
        user, created = User.objects.get_or_create(
            email=email,
            defaults={
                "name": name or "Local Agent Import",
                "cognito_sub": generated_sub[:64],
            },
        )

        updated_fields: list[str] = []
        if not user.cognito_sub:
            user.cognito_sub = generated_sub[:64]
            updated_fields.append("cognito_sub")
        if not user.name and name:
            user.name = name
            updated_fields.append("name")
        if updated_fields:
            updated_fields.append("updated_at")
            user.save(update_fields=updated_fields)

        if created:
            self.stdout.write(self.style.SUCCESS(f"Created local user: id={user.id}, email={user.email}"))
        return user

    def _resolve_character_name(self, parsed: dict[str, Any]) -> str:
        persona = parsed.get("persona") if isinstance(parsed.get("persona"), dict) else {}
        candidates = [
            parsed.get("character_name"),
            parsed.get("characterName"),
            parsed.get("character_title"),
            parsed.get("characterTitle"),
            persona.get("character_name"),
            persona.get("characterName"),
            persona.get("character_title"),
            persona.get("characterTitle"),
            persona.get("character_name_ko"),
            persona.get("character"),
        ]
        for candidate in candidates:
            if isinstance(candidate, str) and candidate.strip():
                return candidate.strip()
        return "다마코치"

    def _invoke_callback(self, payload: dict[str, Any]):
        factory = APIRequestFactory()
        request = factory.post("/api/analysis-results/callback", payload, format="json")
        view = AnalysisResultCallbackView.as_view()
        return view(request)

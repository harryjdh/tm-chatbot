from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

from django.core.management.base import BaseCommand, CommandError

from apps.docs.models import Document
from apps.rag.clients.factory import get_llm_client
from apps.rag.ingest import DocumentIngestService

DEFAULT_SOURCE_URI = "s3://local-seed/tamacoach/app-overview-v1.md"
DEFAULT_TITLE = "TamaCoach App Overview"
DEFAULT_APP_KNOWLEDGE_TEXT = """\
TamaCoach App Overview

TamaCoach is a coaching app with features for quests, analysis, chatbot guidance, and user profile management.

Core sections:
1) Home
- Shows character status and current progress.
- Displays daily and weekly quest summary.

2) Quest
- Users can check active quest steps and step instructions.
- Progress can move through pending, in_progress, and completed states.
- Quest history is available for retrospective review.

3) Analysis
- Users can run analysis workflows through input, youtube, and survey flows.
- Analysis results are shown in the result view and can be revisited.

4) Chatbot
- Supports quest-related coaching and general app usage guidance.
- If quest context exists, chatbot can guide progress and next steps.
- If quest context does not exist, chatbot can still explain app features and navigation.

5) My Page
- Users can review and update personal profile/settings.

Guidance policy:
- Explain available app features first.
- When user asks quest progress, require active quest context.
- When user asks general app usage, provide practical navigation steps.
- If no evidence is available for a claim, state limitation clearly.
"""


class Command(BaseCommand):
    help = "Seed TamaCoach app-wide knowledge into documents/doc_chunks for RAG retrieval."

    def add_arguments(self, parser):
        parser.add_argument(
            "--source-uri",
            type=str,
            default=DEFAULT_SOURCE_URI,
            help="Logical source URI stored with the document (default: s3://local-seed/tamacoach/app-overview-v1.md)",
        )
        parser.add_argument(
            "--title",
            type=str,
            default=DEFAULT_TITLE,
            help="Document title to store (default: TamaCoach App Overview)",
        )
        parser.add_argument(
            "--from-file",
            type=str,
            required=False,
            help="Optional local UTF-8/CP949 text file path to ingest instead of built-in template.",
        )
        parser.add_argument(
            "--replace",
            action="store_true",
            help="Replace existing content for the same source URI if present.",
        )

    def handle(self, *args, **options):
        source_uri = str(options["source_uri"]).strip()
        title = str(options["title"]).strip()
        from_file = options.get("from_file")
        replace = bool(options.get("replace"))

        if not source_uri:
            raise CommandError("--source-uri must not be empty")
        if not title:
            raise CommandError("--title must not be empty")

        bucket, key, normalized_source_uri = self._resolve_document_ref(source_uri)
        raw_text = self._load_seed_text(from_file=from_file)

        document, _ = Document.objects.get_or_create(
            s3_uri=normalized_source_uri,
            defaults={
                "bucket": bucket,
                "key": key,
                "title": title,
            },
        )

        update_fields: list[str] = []
        if document.bucket != bucket:
            document.bucket = bucket
            update_fields.append("bucket")
        if document.key != key:
            document.key = key
            update_fields.append("key")
        if document.title != title:
            document.title = title
            update_fields.append("title")
        if update_fields:
            update_fields.append("updated_at")
            document.save(update_fields=update_fields)

        if replace:
            document.chunks.all().delete()

        ingest_service = DocumentIngestService(embedder=get_llm_client())
        chunk_count = ingest_service.ingest_text(
            document=document,
            raw_text=raw_text,
            source=normalized_source_uri,
            content_type="text/markdown",
        )

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded app knowledge: document_id={document.id}, chunks={chunk_count}, source={normalized_source_uri}"
            )
        )

    def _load_seed_text(self, *, from_file: str | None) -> str:
        if not from_file:
            return DEFAULT_APP_KNOWLEDGE_TEXT

        path = Path(from_file).expanduser().resolve()
        if not path.exists():
            raise CommandError(f"--from-file not found: {path}")

        for encoding in ("utf-8", "cp949", "latin-1"):
            try:
                return path.read_text(encoding=encoding)
            except UnicodeDecodeError:
                continue
        raise CommandError(f"Unable to decode file with supported encodings: {path}")

    def _resolve_document_ref(self, source_uri: str) -> tuple[str, str, str]:
        parsed = urlparse(source_uri)
        if parsed.scheme == "s3" and parsed.netloc and parsed.path:
            key = parsed.path.lstrip("/")
            return parsed.netloc, key, f"s3://{parsed.netloc}/{key}"

        fallback_key = source_uri.strip().strip("/")
        if not fallback_key:
            fallback_key = "tamacoach/app-overview-v1.md"
        bucket = "local-seed"
        return bucket, fallback_key, f"s3://{bucket}/{fallback_key}"

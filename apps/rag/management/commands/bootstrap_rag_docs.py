from __future__ import annotations

from django.core.management.base import BaseCommand

from apps.rag.bootstrap import run_bootstrap_ingest


class Command(BaseCommand):
    help = "Ingest configured bootstrap RAG documents from S3 (idempotent)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--force",
            action="store_true",
            help="Force re-ingest even when ETag and metadata indicate no changes.",
        )

    def handle(self, *args, **options):
        summary = run_bootstrap_ingest(force=bool(options.get("force")))
        self.stdout.write(
            self.style.SUCCESS(
                f"Bootstrap ingest finished: total={summary['total']}, "
                f"ingested={summary['ingested']}, skipped={summary['skipped']}, failed={summary['failed']}"
            )
        )

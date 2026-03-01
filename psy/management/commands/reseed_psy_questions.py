from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from psy.models import PsyQuestion


class Command(BaseCommand):
    help = "Delete all psy questions and re-seed from docs/egogram_questions.csv (or fallback sources)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--force",
            action="store_true",
            help="Actually delete existing PsyQuestion rows before seeding",
        )

    def handle(self, *args, **options):
        if not options.get("force"):
            raise CommandError("This command deletes data. Re-run with --force")

        with transaction.atomic():
            deleted, _ = PsyQuestion.objects.all().delete()
            self.stdout.write(self.style.WARNING(f"Deleted {deleted} psy question related rows"))

        call_command("seed_psy_questions")
        self.stdout.write(self.style.SUCCESS("Re-seeded psy questions"))

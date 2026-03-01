from django.apps import AppConfig


class RagConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.rag"

    def ready(self) -> None:
        # Startup bootstrap should run only in web app server process.
        import sys
        from pathlib import Path

        argv0 = Path(sys.argv[0]).name.lower() if sys.argv else ""
        if argv0 == "manage.py":
            command = sys.argv[1] if len(sys.argv) > 1 else ""
            if command != "runserver":
                return
        if "celery" in argv0:
            return

        from apps.rag.bootstrap import schedule_bootstrap_ingest

        schedule_bootstrap_ingest()

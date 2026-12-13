"""Management command to purge expired bug reports and their video files."""

from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from reports.models import BugReport


class Command(BaseCommand):
    """Delete BugReport records and media files older than N days."""

    help = "Delete bug reports and stored videos older than RETENTION_DAYS (or --days N)."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--days",
            type=int,
            default=None,
            help="Retention period in days (defaults to RETENTION_DAYS in .env).",
        )

    def handle(self, *args, **options) -> None:
        days = options["days"]
        if days is None:
            days = int(getattr(settings, "RETENTION_DAYS", 30))

        if days < 0:
            raise CommandError("--days must be a non-negative integer.")

        cutoff = timezone.now() - timedelta(days=days)
        expired_qs = BugReport.objects.filter(created_at__lt=cutoff)

        total_bytes = 0
        for report in expired_qs.only("id", "video_file").iterator():
            if report.video_file and report.video_file.name:
                try:
                    storage = report.video_file.storage
                    if storage.exists(report.video_file.name):
                        total_bytes += storage.size(report.video_file.name)
                except OSError:
                    pass

        _, deleted_by_model = expired_qs.delete()
        deleted_count = deleted_by_model.get(BugReport._meta.label, 0)
        freed_mb = total_bytes / (1024 * 1024)

        self.stdout.write(
            self.style.SUCCESS(
                f"Cleanup complete: removed {deleted_count} report(s) older than "
                f"{days} day(s), freeing {freed_mb:.2f} MB."
            )
        )

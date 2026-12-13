# Generated manually to match BugReport schema cleanly.

import uuid

from django.db import migrations, models

import reports.models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="BugReport",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("title", models.CharField(max_length=255)),
                ("description", models.TextField(blank=True, default="")),
                ("page_url", models.URLField(blank=True, default="", max_length=2000)),
                (
                    "video_file",
                    models.FileField(upload_to=reports.models.report_video_upload_path),
                ),
                ("console_logs", models.JSONField(blank=True, default=list)),
                ("network_logs", models.JSONField(blank=True, default=list)),
                ("device_info", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
            ],
            options={
                "verbose_name": "Bug Report",
                "verbose_name_plural": "Bug Reports",
                "ordering": ["-created_at"],
            },
        ),
    ]

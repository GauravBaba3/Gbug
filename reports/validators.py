"""Input validation and report creation helpers for uploads and web triage."""

import json
import os
from typing import Any

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import URLValidator

from reports.models import BugActivity, BugReport
from reports.utils import scrub_sensitive_data

ALLOWED_VIDEO_EXTENSIONS = frozenset({".webm", ".mp4"})
ALLOWED_AVATAR_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp"})
MAX_AVATAR_SIZE_BYTES = 2 * 1024 * 1024
WEBM_EBML_MAGIC = b"\x1a\x45\xdf\xa3"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"
_HTTP_URL_VALIDATOR = URLValidator(schemes=["http", "https"])


class ReportValidationError(Exception):
    """Structured validation error carrying an HTTP status code and optional field."""

    def __init__(
        self, message: str, status_code: int = 400, field: str = "__all__"
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.field = field


def validate_video_file(video_file: Any) -> None:
    """Validate uploaded video file presence, size, extension, and magic bytes."""
    if video_file is None:
        raise ReportValidationError(
            "Field 'video_file' is required.", status_code=400, field="video_file"
        )

    max_mb = int(getattr(settings, "MAX_UPLOAD_SIZE_MB", 50))
    max_bytes = max_mb * 1024 * 1024

    if video_file.size is None or video_file.size <= 0:
        raise ReportValidationError(
            "Uploaded video file is empty.", status_code=400, field="video_file"
        )

    if video_file.size > max_bytes:
        raise ReportValidationError(
            f"Video file exceeds maximum allowed size of {max_mb} MB.",
            status_code=413,
            field="video_file",
        )

    ext = os.path.splitext(getattr(video_file, "name", "") or "")[1].lower()
    if ext not in ALLOWED_VIDEO_EXTENSIONS:
        raise ReportValidationError(
            "Unsupported file extension. Only .webm and .mp4 files are allowed.",
            status_code=400,
            field="video_file",
        )

    try:
        video_file.seek(0)
        header = video_file.read(64)
    finally:
        video_file.seek(0)

    if not _matches_video_signature(ext, header):
        raise ReportValidationError(
            "Invalid file content: header signature does not match a valid WebM or MP4 video.",
            status_code=400,
            field="video_file",
        )


def _matches_video_signature(ext: str, header: bytes) -> bool:
    """Check container magic bytes against the claimed video file extension."""
    if ext == ".webm":
        return (
            len(header) >= 4
            and header[:4] == WEBM_EBML_MAGIC
            and b"matroska" not in header.lower()
        )

    if ext == ".mp4":
        if len(header) < 12:
            return False
        box_size = int.from_bytes(header[:4], "big")
        major_brand = header[8:12]
        return (
            header[4:8] == b"ftyp"
            and box_size >= 12
            and all(32 <= byte <= 126 for byte in major_brand)
        )

    return False


def validate_avatar_file(avatar_file: Any) -> None:
    """Validate uploaded avatar presence, 2 MB limit, extension, and image magic bytes."""
    if avatar_file is None:
        raise ReportValidationError(
            "Please select an image file to upload.", status_code=400, field="avatar"
        )

    if avatar_file.size is None or avatar_file.size <= 0:
        raise ReportValidationError(
            "Uploaded image file is empty.", status_code=400, field="avatar"
        )

    if avatar_file.size > MAX_AVATAR_SIZE_BYTES:
        raise ReportValidationError(
            "Profile photo exceeds maximum allowed size of 2 MB.",
            status_code=400,
            field="avatar",
        )

    ext = os.path.splitext(getattr(avatar_file, "name", "") or "")[1].lower()
    if ext not in ALLOWED_AVATAR_EXTENSIONS:
        raise ReportValidationError(
            "Unsupported image format. Allowed formats: .jpg, .jpeg, .png, .webp.",
            status_code=400,
            field="avatar",
        )

    try:
        avatar_file.seek(0)
        header = avatar_file.read(32)
    finally:
        avatar_file.seek(0)

    if not _matches_avatar_signature(ext, header):
        raise ReportValidationError(
            "Invalid image file: header bytes do not match a valid JPEG, PNG, or WebP image.",
            status_code=400,
            field="avatar",
        )


def _matches_avatar_signature(ext: str, header: bytes) -> bool:
    """Verify image magic bytes match the claimed extension."""
    if ext in {".jpg", ".jpeg"}:
        return len(header) >= 3 and header[:3] == JPEG_MAGIC
    if ext == ".png":
        return len(header) >= 8 and header[:8] == PNG_MAGIC
    if ext == ".webp":
        return (
            len(header) >= 12
            and header[:4] == b"RIFF"
            and header[8:12] == b"WEBP"
        )
    return False


def parse_json_field(raw_value: str | None, field_name: str, expected_type: type) -> Any:
    """Parse an optional JSON string field and enforce its expected top-level type."""
    if raw_value is None or raw_value.strip() == "":
        return expected_type()

    try:
        parsed = json.loads(raw_value)
    except (json.JSONDecodeError, TypeError) as exc:
        raise ReportValidationError(
            f"Invalid JSON in field '{field_name}'.",
            status_code=400,
            field=field_name,
        ) from exc

    if not isinstance(parsed, expected_type):
        expected_label = "JSON array" if expected_type is list else "JSON object"
        raise ReportValidationError(
            f"Field '{field_name}' must be a {expected_label}.",
            status_code=400,
            field=field_name,
        )

    return parsed


def validate_choice(
    raw_value: str | None, choices_cls: Any, field_name: str, default: str
) -> str:
    """Validate an optional enum choice field against a Django TextChoices class."""
    cleaned = (raw_value or "").strip().upper()
    if not cleaned:
        return default
    if cleaned not in choices_cls.values:
        raise ReportValidationError(
            f"Invalid value for '{field_name}'.", status_code=400, field=field_name
        )
    return cleaned


def resolve_user(raw_user_id: str | int | None, field_name: str = "assignee"):
    """Resolve an optional User primary key to a User instance or None."""
    if raw_user_id is None or str(raw_user_id).strip() == "":
        return None
    User = get_user_model()
    try:
        user_pk = int(str(raw_user_id).strip())
    except (ValueError, TypeError) as exc:
        raise ReportValidationError(
            f"Invalid user selected for '{field_name}'.",
            status_code=400,
            field=field_name,
        ) from exc
    user = User.objects.filter(pk=user_pk, is_active=True).first()
    if user is None:
        raise ReportValidationError(
            f"Selected {field_name} user does not exist or is inactive.",
            status_code=400,
            field=field_name,
        )
    return user


def validate_and_create_bug_report(
    *,
    title: str | None,
    description: str | None,
    page_url: str | None,
    video_file: Any,
    console_logs_raw: str | None = None,
    network_logs_raw: str | None = None,
    device_info_raw: str | None = None,
    reason_context: str | None = None,
    status: str | None = None,
    priority: str | None = None,
    category: str | None = None,
    reporter: Any = None,
    assignee_id: str | int | None = None,
    initial_action: str = "Created bug report",
) -> BugReport:
    """Validate inputs, scrub sensitive diagnostics, and persist a BugReport with activity."""
    clean_title = (title or "").strip()
    if not clean_title:
        raise ReportValidationError(
            "Field 'title' is required.", status_code=400, field="title"
        )
    if len(clean_title) > 255:
        raise ReportValidationError(
            "Field 'title' must be 255 characters or fewer.",
            status_code=400,
            field="title",
        )

    clean_description = (description or "").strip()
    clean_reason = (reason_context or "").strip()
    clean_url = (page_url or "").strip()
    if clean_url:
        if len(clean_url) > 2000:
            raise ReportValidationError(
                "Field 'page_url' must be 2000 characters or fewer.",
                status_code=400,
                field="page_url",
            )
        try:
            _HTTP_URL_VALIDATOR(clean_url)
        except DjangoValidationError as exc:
            raise ReportValidationError(
                "Field 'page_url' must be a valid http:// or https:// URL.",
                status_code=400,
                field="page_url",
            ) from exc

    clean_status = validate_choice(
        status, BugReport.Status, "status", BugReport.Status.OPEN
    )
    clean_priority = validate_choice(
        priority, BugReport.Priority, "priority", BugReport.Priority.MEDIUM
    )
    clean_category = validate_choice(
        category, BugReport.Category, "category", BugReport.Category.OTHER
    )
    assignee = resolve_user(assignee_id, field_name="assignee")

    validate_video_file(video_file)

    console_logs = scrub_sensitive_data(
        parse_json_field(console_logs_raw, "console_logs", list)
    )
    network_logs = scrub_sensitive_data(
        parse_json_field(network_logs_raw, "network_logs", list)
    )
    device_info = scrub_sensitive_data(
        parse_json_field(device_info_raw, "device_info", dict)
    )

    report = BugReport.objects.create(
        title=clean_title,
        description=clean_description,
        reason_context=clean_reason,
        page_url=clean_url,
        video_file=video_file,
        console_logs=console_logs,
        network_logs=network_logs,
        device_info=device_info,
        status=clean_status,
        priority=clean_priority,
        category=clean_category,
        reporter=reporter,
        assignee=assignee,
    )

    BugActivity.objects.create(
        report=report,
        actor=reporter,
        action=initial_action,
    )
    if assignee is not None:
        BugActivity.objects.create(
            report=report,
            actor=reporter,
            action=f"Assigned to {assignee.username}",
        )

    return report

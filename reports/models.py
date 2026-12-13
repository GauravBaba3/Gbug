"""Database models and file cleanup hooks for bug reports, comments, activity, and API keys."""

import hashlib
import os
import secrets
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone


def report_video_upload_path(instance, filename: str) -> str:
    """Generate a UUID-based upload path to prevent collisions and path traversal."""
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in {".webm", ".mp4"}:
        ext = ".webm"
    return f"reports/{uuid.uuid4().hex}{ext}"


def user_avatar_upload_path(instance, filename: str) -> str:
    """Generate a UUID-based upload path for user profile avatars."""
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
        ext = ".png"
    return f"avatars/{uuid.uuid4().hex}{ext}"


class BugReport(models.Model):
    """Self-hosted bug report with session recording video, triage state, and logs."""

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        RESOLVED = "RESOLVED", "Resolved"
        CLOSED = "CLOSED", "Closed"

    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        CRITICAL = "CRITICAL", "Critical"

    class Category(models.TextChoices):
        UI = "UI", "UI"
        BACKEND = "BACKEND", "Backend"
        API = "API", "API"
        PERFORMANCE = "PERFORMANCE", "Performance"
        SECURITY = "SECURITY", "Security"
        OTHER = "OTHER", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    reason_context = models.TextField(blank=True, default="")
    page_url = models.URLField(max_length=2000, blank=True, default="")
    video_file = models.FileField(upload_to=report_video_upload_path)
    console_logs = models.JSONField(default=list, blank=True)
    network_logs = models.JSONField(default=list, blank=True)
    device_info = models.JSONField(default=dict, blank=True)

    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
    )
    priority = models.CharField(
        max_length=20,
        choices=Priority.choices,
        default=Priority.MEDIUM,
        db_index=True,
    )
    category = models.CharField(
        max_length=20,
        choices=Category.choices,
        default=Category.OTHER,
    )
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reported_bugs",
    )
    assignee = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_bugs",
    )

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Bug Report"
        verbose_name_plural = "Bug Reports"

    def __str__(self) -> str:
        return f"{self.title} ({self.id})"

    @property
    def video_extension(self) -> str:
        """Return the normalized lowercase file extension for the stored video."""
        if not self.video_file or not self.video_file.name:
            return ""
        return os.path.splitext(self.video_file.name)[1].lower()

    @property
    def video_content_type(self) -> str:
        """Return the MIME type corresponding to the stored video extension."""
        if self.video_extension == ".mp4":
            return "video/mp4"
        return "video/webm"

    @property
    def has_safe_page_url(self) -> bool:
        """Return True only when page_url uses an http:// or https:// scheme."""
        return self.page_url.lower().startswith(("http://", "https://"))


class BugComment(models.Model):
    """Discussion comment attached to a BugReport."""

    report = models.ForeignKey(
        BugReport,
        on_delete=models.CASCADE,
        related_name="comments",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="bug_comments",
    )
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "Bug Comment"
        verbose_name_plural = "Bug Comments"

    def __str__(self) -> str:
        author_name = self.author.username if self.author else "Deleted user"
        return f"Comment by {author_name} on {self.report_id}"


class BugActivity(models.Model):
    """Chronological audit trail entry for bug creation, triage, and comments."""

    report = models.ForeignKey(
        BugReport,
        on_delete=models.CASCADE,
        related_name="activities",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="bug_activities",
    )
    action = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]
        verbose_name = "Bug Activity"
        verbose_name_plural = "Bug Activities"

    def __str__(self) -> str:
        return f"{self.action} ({self.report_id})"


class UserAPIKey(models.Model):
    """Per-user SHA-256 hashed upload API key (raw token is never persisted)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="api_keys",
    )
    name = models.CharField(max_length=100, default="My Chrome Extension")
    key_prefix = models.CharField(max_length=16)
    key_hash = models.CharField(max_length=64, unique=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    last_used_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "User API Key"
        verbose_name_plural = "User API Keys"

    def __str__(self) -> str:
        return f"{self.user} ({self.key_prefix}...)"

    @property
    def is_expired(self) -> bool:
        """Return True if this key has an expiry timestamp in the past."""
        return self.expires_at is not None and self.expires_at <= timezone.now()

    @staticmethod
    def hash_raw_key(raw_key: str) -> str:
        """Compute the SHA-256 hex digest of a raw API key."""
        return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()

    @classmethod
    def generate_for_user(
        cls, user, name: str = "My Chrome Extension"
    ) -> tuple["UserAPIKey", str]:
        """Replace any existing key for user and return (UserAPIKey, raw_token)."""
        raw_key = f"bv_{secrets.token_urlsafe(32)}"
        clean_name = (name or "").strip()[:100] or "My Chrome Extension"
        expiry_days = int(getattr(settings, "API_KEY_EXPIRY_DAYS", 90))
        expires_at = (
            timezone.now() + timedelta(days=expiry_days)
            if expiry_days > 0
            else None
        )
        cls.objects.filter(user=user).delete()
        key_obj = cls.objects.create(
            user=user,
            name=clean_name,
            key_prefix=raw_key[:10],
            key_hash=cls.hash_raw_key(raw_key),
            expires_at=expires_at,
        )
        return key_obj, raw_key


class UserProfile(models.Model):
    """Per-user profile storing an optional UUID-renamed avatar image."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    avatar = models.FileField(
        upload_to=user_avatar_upload_path,
        blank=True,
        null=True,
    )

    class Meta:
        verbose_name = "User Profile"
        verbose_name_plural = "User Profiles"

    def __str__(self) -> str:
        return f"Profile ({self.user})"

    @property
    def avatar_extension(self) -> str:
        """Return the normalized lowercase extension for the stored avatar."""
        if not self.avatar or not self.avatar.name:
            return ""
        return os.path.splitext(self.avatar.name)[1].lower()

    @property
    def avatar_content_type(self) -> str:
        """Return the MIME type corresponding to the stored avatar extension."""
        ext = self.avatar_extension
        if ext in {".jpg", ".jpeg"}:
            return "image/jpeg"
        if ext == ".webp":
            return "image/webp"
        return "image/png"

    def delete_avatar_file(self) -> None:
        """Delete the stored avatar file from disk if it exists."""
        if self.avatar and self.avatar.name:
            try:
                self.avatar.delete(save=False)
            except OSError:
                pass


@receiver(post_delete, sender=BugReport)
def delete_report_video_on_delete(sender, instance: BugReport, **kwargs) -> None:
    """Safely delete the associated video file from disk when a BugReport is deleted."""
    if instance.video_file and instance.video_file.name:
        try:
            instance.video_file.delete(save=False)
        except OSError:
            pass


@receiver(post_delete, sender=UserProfile)
def delete_user_avatar_on_delete(sender, instance: UserProfile, **kwargs) -> None:
    """Safely delete the stored avatar file from disk when a UserProfile is deleted."""
    instance.delete_avatar_file()

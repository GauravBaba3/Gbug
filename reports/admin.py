"""Django admin registration for bug reports, comments, and activities."""

from django.contrib import admin

from reports.models import BugActivity, BugComment, BugReport, UserAPIKey, UserProfile

admin.site.site_header = "gbug Admin"
admin.site.site_title = "gbug Admin"
admin.site.index_title = "gbug Administration"


@admin.register(BugReport)
class BugReportAdmin(admin.ModelAdmin):
    """Admin configuration for inspecting BugReport records."""

    list_display = (
        "title",
        "status",
        "priority",
        "category",
        "reporter",
        "assignee",
        "created_at",
    )
    list_filter = ("status", "priority", "category")
    search_fields = ("title", "page_url", "reason_context", "id")
    readonly_fields = ("id", "created_at", "updated_at")
    ordering = ("-created_at",)


@admin.register(BugComment)
class BugCommentAdmin(admin.ModelAdmin):
    """Admin configuration for bug comments."""

    list_display = ("report", "author", "created_at")
    search_fields = ("body",)
    readonly_fields = ("created_at",)


@admin.register(BugActivity)
class BugActivityAdmin(admin.ModelAdmin):
    """Admin configuration for audit trail entries."""

    list_display = ("report", "actor", "action", "created_at")
    search_fields = ("action",)
    readonly_fields = ("created_at",)


@admin.register(UserAPIKey)
class UserAPIKeyAdmin(admin.ModelAdmin):
    """Admin configuration for hashed user API keys."""

    list_display = ("user", "name", "key_prefix", "created_at", "expires_at", "last_used_at")
    search_fields = ("user__username", "name", "key_prefix")
    readonly_fields = ("id", "key_prefix", "key_hash", "created_at", "last_used_at", "last_used_ip")


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    """Admin configuration for user profile avatars."""

    list_display = ("user", "avatar")
    search_fields = ("user__username",)

"""Authenticated UI views for analytics, signup, RBAC triage, API keys, and video playback."""

import re
from datetime import date, datetime, timedelta

from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import PermissionDenied, RequestDataTooBig
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.http import (
    FileResponse,
    Http404,
    HttpResponse,
    JsonResponse,
    StreamingHttpResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from reports.models import BugActivity, BugComment, BugReport, UserAPIKey, UserProfile
from reports.validators import (
    ReportValidationError,
    resolve_user,
    validate_and_create_bug_report,
    validate_avatar_file,
    validate_choice,
)

_RANGE_HEADER_RE = re.compile(r"^bytes=(\d*)-(\d*)$")
_VIDEO_CHUNK_SIZE = 64 * 1024


class SignUpForm(UserCreationForm):
    """Registration form creating standard non-staff gbug user accounts."""

    email = forms.EmailField(
        required=False,
        label="Email (optional)",
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("username", "email")

    def save(self, commit: bool = True):
        user = super().save(commit=False)
        user.email = (self.cleaned_data.get("email") or "").strip()
        user.is_staff = False
        user.is_superuser = False
        if commit:
            user.save()
        return user


class GbugLoginView(auth_views.LoginView):
    """Login view that dynamically exposes signup availability from settings."""

    template_name = "registration/login.html"
    redirect_authenticated_user = True

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["allow_signup"] = bool(getattr(settings, "ALLOW_SIGNUP", True))
        return context


@require_http_methods(["GET", "POST"])
def signup(request):
    """Self-service user registration (controlled by ALLOW_SIGNUP in .env)."""
    if request.user.is_authenticated:
        return redirect("reports:dashboard")

    if not getattr(settings, "ALLOW_SIGNUP", True):
        return render(
            request,
            "registration/signup.html",
            {"signup_disabled": True},
            status=403,
        )

    if request.method == "POST":
        form = SignUpForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, f"Welcome to gbug, {user.username}!")
            return redirect("reports:dashboard")
    else:
        form = SignUpForm()

    return render(
        request,
        "registration/signup.html",
        {"form": form, "signup_disabled": False},
    )


def _scoped_reports_for_user(user):
    """Return BugReport queryset restricted by user role (all for superuser)."""
    qs = BugReport.objects.all()
    if user.is_superuser:
        return qs
    return qs.filter(Q(assignee=user) | Q(reporter=user))


def _get_accessible_report_or_403(
    request, report_id, *, require_delete_permission: bool = False
) -> BugReport:
    """Fetch a BugReport and enforce role/ownership access rules."""
    report = get_object_or_404(
        BugReport.objects.select_related("reporter", "assignee"),
        pk=report_id,
    )
    user = request.user
    if user.is_superuser:
        return report
    if require_delete_permission:
        if report.reporter_id != user.id:
            raise PermissionDenied(
                "Only superusers or the original reporter can delete this bug report."
            )
        return report
    if report.reporter_id == user.id or report.assignee_id == user.id:
        return report
    raise PermissionDenied("You do not have permission to access this bug report.")


def _stream_file_range(storage, file_name: str, start: int, length: int):
    """Yield a byte range from a storage file and guarantee file closure."""
    with storage.open(file_name, "rb") as handle:
        handle.seek(start)
        remaining = length
        while remaining > 0:
            chunk = handle.read(min(_VIDEO_CHUNK_SIZE, remaining))
            if not chunk:
                break
            remaining -= len(chunk)
            yield chunk


def _parse_range_header(range_header: str, file_size: int) -> tuple[int, int] | None:
    """Parse an HTTP Range header into an inclusive (start, end) byte tuple."""
    match = _RANGE_HEADER_RE.match(range_header.strip())
    if not match:
        return None
    start_str, end_str = match.groups()
    if not start_str and not end_str:
        return None

    if not start_str:
        suffix_len = int(end_str)
        if suffix_len <= 0:
            return None
        start = max(0, file_size - suffix_len)
        end = file_size - 1
    else:
        start = int(start_str)
        end = int(end_str) if end_str else file_size - 1
        end = min(end, file_size - 1)

    if start < 0 or start >= file_size or start > end:
        return None
    return start, end


def _build_dashboard_analytics(user) -> tuple[dict, dict]:
    """Compute role-scoped KPI counts and SVG chart datasets."""
    base_qs = _scoped_reports_for_user(user)

    kpis = base_qs.aggregate(
        total=Count("id"),
        open=Count("id", filter=Q(status=BugReport.Status.OPEN)),
        in_progress=Count("id", filter=Q(status=BugReport.Status.IN_PROGRESS)),
        resolved_closed=Count(
            "id",
            filter=Q(
                status__in=[BugReport.Status.RESOLVED, BugReport.Status.CLOSED]
            ),
        ),
        critical_high=Count(
            "id",
            filter=Q(
                priority__in=[BugReport.Priority.CRITICAL, BugReport.Priority.HIGH]
            ),
        ),
        assigned_to_me=Count("id", filter=Q(assignee=user)),
    )

    today = timezone.now().date()
    days = [today - timedelta(days=offset) for offset in range(13, -1, -1)]
    window_start = timezone.make_aware(
        datetime.combine(days[0], datetime.min.time()),
        timezone.get_current_timezone(),
    )

    daily_rows = (
        base_qs.filter(created_at__gte=window_start)
        .annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(count=Count("id"))
    )
    daily_map: dict[date, int] = {}
    for row in daily_rows:
        day_val = row["day"]
        if isinstance(day_val, datetime):
            day_val = day_val.date()
        elif isinstance(day_val, str):
            day_val = date.fromisoformat(day_val[:10])
        if day_val is not None:
            daily_map[day_val] = row["count"]

    over_time = [
        {
            "date": day.isoformat(),
            "label": day.strftime("%b %d"),
            "count": daily_map.get(day, 0),
        }
        for day in days
    ]

    total = kpis["total"] or 0
    status_counts = {
        row["status"]: row["count"]
        for row in base_qs.values("status").annotate(count=Count("id"))
    }
    by_status = [
        {
            "key": key,
            "label": label,
            "count": status_counts.get(key, 0),
            "percentage": round((status_counts.get(key, 0) / total) * 100, 1)
            if total > 0
            else 0.0,
        }
        for key, label in BugReport.Status.choices
    ]

    priority_counts = {
        row["priority"]: row["count"]
        for row in base_qs.values("priority").annotate(count=Count("id"))
    }
    priority_order = [
        BugReport.Priority.CRITICAL,
        BugReport.Priority.HIGH,
        BugReport.Priority.MEDIUM,
        BugReport.Priority.LOW,
    ]
    priority_labels = dict(BugReport.Priority.choices)
    by_priority = [
        {
            "key": key,
            "label": priority_labels[key],
            "count": priority_counts.get(key, 0),
        }
        for key in priority_order
    ]

    # Compute contributor workload strictly from the role-scoped queryset
    rep_rows = (
        base_qs.filter(reporter__isnull=False)
        .values("reporter__username")
        .annotate(count=Count("id"))
    )
    asg_rows = (
        base_qs.filter(assignee__isnull=False)
        .values("assignee__username")
        .annotate(count=Count("id"))
    )
    workload_map: dict[str, dict[str, int]] = {}
    for row in rep_rows:
        uname = row["reporter__username"]
        workload_map.setdefault(uname, {"reported": 0, "assigned": 0})
        workload_map[uname]["reported"] = row["count"]
    for row in asg_rows:
        uname = row["assignee__username"]
        workload_map.setdefault(uname, {"reported": 0, "assigned": 0})
        workload_map[uname]["assigned"] = row["count"]

    team_workload = [
        {
            "username": uname,
            "reported": counts["reported"],
            "assigned": counts["assigned"],
        }
        for uname, counts in sorted(
            workload_map.items(),
            key=lambda item: (-item[1]["assigned"], -item[1]["reported"], item[0]),
        )[:12]
    ]

    analytics = {
        "over_time": over_time,
        "by_status": by_status,
        "by_priority": by_priority,
        "team_workload": team_workload,
        "total": total,
    }
    return kpis, analytics


@login_required
@require_GET
def dashboard(request):
    """Default landing page: role-scoped, filterable All Bugs table."""
    query = request.GET.get("q", "").strip()
    status_filter = request.GET.get("status", "").strip().upper()
    priority_filter = request.GET.get("priority", "").strip().upper()
    reporter_filter = request.GET.get("reporter", "").strip()
    assignee_filter = request.GET.get("assignee", "").strip()

    queryset = (
        _scoped_reports_for_user(request.user)
        .select_related("reporter", "assignee")
        .defer("console_logs", "network_logs", "device_info")
    )

    if query:
        queryset = queryset.filter(
            Q(title__icontains=query)
            | Q(page_url__icontains=query)
            | Q(reason_context__icontains=query)
        )

    if status_filter in BugReport.Status.values:
        queryset = queryset.filter(status=status_filter)
    else:
        status_filter = ""

    if priority_filter in BugReport.Priority.values:
        queryset = queryset.filter(priority=priority_filter)
    else:
        priority_filter = ""

    if reporter_filter == "me":
        queryset = queryset.filter(reporter=request.user)
    elif reporter_filter.isdigit():
        queryset = queryset.filter(reporter_id=int(reporter_filter))
    else:
        reporter_filter = ""

    if assignee_filter == "me":
        queryset = queryset.filter(assignee=request.user)
    elif assignee_filter == "unassigned":
        queryset = queryset.filter(assignee__isnull=True)
    elif assignee_filter.isdigit():
        queryset = queryset.filter(assignee_id=int(assignee_filter))
    else:
        assignee_filter = ""

    paginator = Paginator(queryset, 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    User = get_user_model()
    users = list(User.objects.order_by("username").only("id", "username"))
    has_active_filters = any(
        [query, status_filter, priority_filter, reporter_filter, assignee_filter]
    )

    return render(
        request,
        "reports/dashboard.html",
        {
            "page_obj": page_obj,
            "filtered_count": paginator.count,
            "has_active_filters": has_active_filters,
            "users": users,
            "status_choices": BugReport.Status.choices,
            "priority_choices": BugReport.Priority.choices,
            "filters": {
                "q": query,
                "status": status_filter,
                "priority": priority_filter,
                "reporter": reporter_filter,
                "assignee": assignee_filter,
            },
        },
    )


@login_required
@require_GET
def analytics(request):
    """Dedicated role-scoped Analytics page with KPI summary cards and SVG charts."""
    kpis, analytics_data = _build_dashboard_analytics(request.user)
    return render(
        request,
        "reports/analytics.html",
        {
            "kpis": kpis,
            "analytics": analytics_data,
        },
    )


@login_required
@require_GET
def report_detail(request, report_id):
    """Split-screen bug report viewer with triage controls, comments, and activity."""
    report = _get_accessible_report_or_403(request, report_id)

    video_exists = False
    video_size_bytes = 0
    if report.video_file and report.video_file.name:
        try:
            storage = report.video_file.storage
            if storage.exists(report.video_file.name):
                video_exists = True
                video_size_bytes = storage.size(report.video_file.name)
        except OSError:
            video_exists = False

    comments = list(report.comments.select_related("author").all())
    activities = list(report.activities.select_related("actor").all())

    active_tab = request.GET.get("tab", "console").strip().lower()
    if active_tab not in {"console", "network", "device", "activity"}:
        active_tab = "console"

    User = get_user_model()
    users = list(User.objects.order_by("username").only("id", "username"))
    can_delete = request.user.is_superuser or report.reporter_id == request.user.id

    return render(
        request,
        "reports/report_detail.html",
        {
            "report": report,
            "video_exists": video_exists,
            "video_size_bytes": video_size_bytes,
            "console_count": len(report.console_logs or []),
            "network_count": len(report.network_logs or []),
            "device_count": len(report.device_info or {}),
            "comments": comments,
            "activities": activities,
            "activity_tab_count": len(comments) + len(activities),
            "active_tab": active_tab,
            "users": users,
            "can_delete": can_delete,
            "status_choices": BugReport.Status.choices,
            "priority_choices": BugReport.Priority.choices,
            "category_choices": BugReport.Category.choices,
        },
    )


@login_required
@require_POST
def report_triage(request, report_id):
    """Update status, priority, category, and assignee and record audit trail entries."""
    report = _get_accessible_report_or_403(request, report_id)

    try:
        new_status = validate_choice(
            request.POST.get("status"),
            BugReport.Status,
            "status",
            report.status,
        )
        new_priority = validate_choice(
            request.POST.get("priority"),
            BugReport.Priority,
            "priority",
            report.priority,
        )
        new_category = validate_choice(
            request.POST.get("category"),
            BugReport.Category,
            "category",
            report.category,
        )
        new_assignee = resolve_user(request.POST.get("assignee"), field_name="assignee")
    except ReportValidationError as exc:
        messages.error(request, exc.message)
        return redirect("reports:report_detail", report_id=report.id)

    actions: list[str] = []
    if report.status != new_status:
        actions.append(f"Changed status from {report.status} to {new_status}")
        report.status = new_status

    if report.priority != new_priority:
        actions.append(f"Updated priority from {report.priority} to {new_priority}")
        report.priority = new_priority

    if report.category != new_category:
        actions.append(f"Updated category from {report.category} to {new_category}")
        report.category = new_category

    old_assignee_id = report.assignee_id
    new_assignee_id = new_assignee.id if new_assignee else None
    if old_assignee_id != new_assignee_id:
        if new_assignee is not None:
            actions.append(f"Assigned to {new_assignee.username}")
        elif report.assignee is not None:
            actions.append(f"Unassigned from {report.assignee.username}")
        report.assignee = new_assignee

    if not actions:
        messages.info(request, "No triage changes to save.")
        return redirect("reports:report_detail", report_id=report.id)

    report.save()
    BugActivity.objects.bulk_create(
        [
            BugActivity(report=report, actor=request.user, action=text)
            for text in actions
        ]
    )
    messages.success(request, "Bug triage details updated.")
    return redirect("reports:report_detail", report_id=report.id)


@login_required
@require_POST
def report_comment(request, report_id):
    """Post a discussion comment and append an audit trail entry."""
    report = _get_accessible_report_or_403(request, report_id)
    body = (request.POST.get("body") or "").strip()
    detail_url = reverse("reports:report_detail", kwargs={"report_id": report.id})

    if not body:
        messages.error(request, "Comment text cannot be empty.")
        return redirect(f"{detail_url}?tab=activity")

    BugComment.objects.create(
        report=report,
        author=request.user,
        body=body,
    )
    BugActivity.objects.create(
        report=report,
        actor=request.user,
        action="Added a comment",
    )
    messages.success(request, "Comment added.")
    return redirect(f"{detail_url}?tab=activity")


@login_required
@require_GET
def report_video(request, report_id):
    """Stream or download a report's video recording behind RBAC authentication."""
    report = _get_accessible_report_or_403(request, report_id)
    if not report.video_file or not report.video_file.name:
        raise Http404("Video recording not found.")

    storage = report.video_file.storage
    if not storage.exists(report.video_file.name):
        raise Http404("Video recording file is missing from storage.")

    file_size = storage.size(report.video_file.name)
    content_type = report.video_content_type
    download = request.GET.get("download") == "1"
    ext = report.video_extension or ".webm"
    safe_filename = f"bug-report-{report.id}{ext}"

    range_header = request.headers.get("Range")
    if range_header and not download and file_size > 0:
        byte_range = _parse_range_header(range_header, file_size)
        if byte_range is None:
            response = HttpResponse(status=416)
            response["Content-Range"] = f"bytes */{file_size}"
            return response

        start, end = byte_range
        length = end - start + 1
        response = StreamingHttpResponse(
            _stream_file_range(storage, report.video_file.name, start, length),
            status=206,
            content_type=content_type,
        )
        response["Content-Length"] = str(length)
        response["Content-Range"] = f"bytes {start}-{end}/{file_size}"
        response["Accept-Ranges"] = "bytes"
        response["X-Content-Type-Options"] = "nosniff"
        return response

    file_handle = storage.open(report.video_file.name, "rb")
    response = FileResponse(
        file_handle,
        as_attachment=download,
        filename=safe_filename,
        content_type=content_type,
    )
    response["Content-Length"] = str(file_size)
    response["Accept-Ranges"] = "bytes"
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
@require_POST
def report_delete(request, report_id):
    """Delete a bug report (superuser or original reporter only) and its video file."""
    report = _get_accessible_report_or_403(
        request, report_id, require_delete_permission=True
    )
    title = report.title
    report.delete()
    messages.success(request, f'Deleted bug report "{title}".')
    return redirect("reports:dashboard")


@login_required
@require_http_methods(["GET", "POST"])
def create_bug_report(request):
    """Authenticated page to record or upload a bug report with context and assignee."""
    max_mb = int(getattr(settings, "MAX_UPLOAD_SIZE_MB", 50))
    User = get_user_model()
    users = list(User.objects.order_by("username").only("id", "username"))

    context = {
        "max_upload_size_mb": max_mb,
        "users": users,
        "priority_choices": BugReport.Priority.choices,
        "category_choices": BugReport.Category.choices,
        "form_data": {
            "title": "",
            "priority": BugReport.Priority.MEDIUM,
            "category": BugReport.Category.OTHER,
            "assignee": "",
            "page_url": "",
            "reason_context": "",
            "description": "",
            "console_logs": "",
            "network_logs": "",
            "device_info": "",
        },
        "error_message": None,
    }

    if request.method == "GET":
        return render(request, "reports/upload_test.html", context)

    is_ajax = (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or "application/json" in request.headers.get("Accept", "")
    )

    try:
        post_data = request.POST
        files_data = request.FILES
    except RequestDataTooBig:
        msg = "Submitted data exceeds maximum allowed request size."
        if is_ajax:
            return JsonResponse(
                {"ok": False, "errors": {"__all__": [msg]}, "message": msg},
                status=400,
            )
        context["error_message"] = msg
        return render(request, "reports/upload_test.html", context, status=413)

    context["form_data"] = {
        "title": post_data.get("title", ""),
        "priority": post_data.get("priority", BugReport.Priority.MEDIUM),
        "category": post_data.get("category", BugReport.Category.OTHER),
        "assignee": post_data.get("assignee", ""),
        "page_url": post_data.get("page_url", ""),
        "reason_context": post_data.get("reason_context", ""),
        "description": post_data.get("description", ""),
        "console_logs": post_data.get("console_logs", ""),
        "network_logs": post_data.get("network_logs", ""),
        "device_info": post_data.get("device_info", ""),
    }

    try:
        report = validate_and_create_bug_report(
            title=post_data.get("title"),
            description=post_data.get("description"),
            reason_context=post_data.get("reason_context"),
            page_url=post_data.get("page_url"),
            video_file=files_data.get("video_file"),
            console_logs_raw=post_data.get("console_logs"),
            network_logs_raw=post_data.get("network_logs"),
            device_info_raw=post_data.get("device_info"),
            priority=post_data.get("priority"),
            category=post_data.get("category"),
            reporter=request.user,
            assignee_id=post_data.get("assignee"),
        )
    except ReportValidationError as exc:
        if is_ajax:
            return JsonResponse(
                {
                    "ok": False,
                    "errors": {exc.field: [exc.message]},
                    "message": exc.message,
                },
                status=400,
            )
        context["error_message"] = exc.message
        return render(
            request,
            "reports/upload_test.html",
            context,
            status=exc.status_code,
        )

    messages.success(
        request,
        "Bug report recorded and sensitive fields were scrubbed cleanly.",
    )
    redirect_url = reverse("reports:report_detail", kwargs={"report_id": report.id})
    if is_ajax:
        return JsonResponse(
            {"ok": True, "redirect_url": redirect_url},
            status=201,
        )
    return redirect(redirect_url)


# Alias kept for any external imports referencing upload_test directly
upload_test = create_bug_report


@login_required
@require_GET
def api_key_settings(request):
    """Profile & personal API key management view with one-time raw key reveal."""
    api_key = UserAPIKey.objects.filter(user=request.user).first()
    revealed_raw_key = request.session.pop("new_api_key_once", None)
    server_url = request.build_absolute_uri("/").rstrip("/")
    expiry_days = int(getattr(settings, "API_KEY_EXPIRY_DAYS", 90))

    return render(
        request,
        "reports/api_key_settings.html",
        {
            "api_key": api_key,
            "revealed_raw_key": revealed_raw_key,
            "server_url": server_url,
            "expiry_days": expiry_days,
        },
    )


@login_required
@require_POST
def api_key_generate(request):
    """Create (or replace) the current user's personal API key."""
    name = request.POST.get("name", "")
    _, raw_key = UserAPIKey.generate_for_user(request.user, name=name)
    request.session["new_api_key_once"] = raw_key
    messages.success(request, "Personal API key generated.")
    return redirect("reports:api_key_settings")


@login_required
@require_POST
def api_key_rename(request):
    """Rename the current user's active API key."""
    api_key = get_object_or_404(UserAPIKey, user=request.user)
    new_name = (request.POST.get("name") or "").strip()
    if not new_name:
        messages.error(request, "API key name cannot be empty.")
        return redirect("reports:api_key_settings")
    if len(new_name) > 100:
        messages.error(request, "API key name must be 100 characters or fewer.")
        return redirect("reports:api_key_settings")
    api_key.name = new_name
    api_key.save(update_fields=["name"])
    messages.success(request, "API key renamed.")
    return redirect("reports:api_key_settings")


@login_required
@require_POST
def api_key_regenerate(request):
    """Invalidate the current user's API key and issue a new one."""
    existing = UserAPIKey.objects.filter(user=request.user).first()
    name = existing.name if existing else "My Chrome Extension"
    _, raw_key = UserAPIKey.generate_for_user(request.user, name=name)
    request.session["new_api_key_once"] = raw_key
    messages.success(request, "API key regenerated. Previous key is now invalid.")
    return redirect("reports:api_key_settings")


@login_required
@require_POST
def api_key_revoke(request):
    """Permanently delete the current user's personal API key."""
    deleted, _ = UserAPIKey.objects.filter(user=request.user).delete()
    request.session.pop("new_api_key_once", None)
    if deleted:
        messages.success(request, "API key deleted and revoked.")
    else:
        messages.info(request, "No active API key to delete.")
    return redirect("reports:api_key_settings")


@login_required
@require_GET
def profile_view(request):
    """Dedicated user profile page showing account details and avatar management."""
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    return render(
        request,
        "reports/profile.html",
        {
            "profile": profile,
            "avatar_error": None,
        },
    )


@login_required
@require_POST
def profile_avatar_upload(request):
    """Validate and save a user profile photo, removing any previous file on disk."""
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    avatar_file = request.FILES.get("avatar")

    try:
        validate_avatar_file(avatar_file)
    except ReportValidationError as exc:
        return render(
            request,
            "reports/profile.html",
            {
                "profile": profile,
                "avatar_error": exc.message,
            },
            status=exc.status_code,
        )

    old_avatar_name = profile.avatar.name if profile.avatar else ""
    storage = profile.avatar.storage if profile.avatar else None
    profile.avatar = avatar_file
    profile.save()

    if old_avatar_name and old_avatar_name != profile.avatar.name and storage:
        try:
            storage.delete(old_avatar_name)
        except OSError:
            pass

    messages.success(request, "Profile photo updated.")
    return redirect("reports:profile")


@login_required
@require_POST
def profile_avatar_remove(request):
    """Remove the user's current profile photo from disk and database."""
    profile = UserProfile.objects.filter(user=request.user).first()
    if profile and profile.avatar and profile.avatar.name:
        profile.delete_avatar_file()
        profile.avatar = None
        profile.save(update_fields=["avatar"])
        messages.success(request, "Profile photo removed.")
    else:
        messages.info(request, "No profile photo to remove.")
    return redirect("reports:profile")


@login_required
@require_GET
def user_avatar(request, user_id: int):
    """Serve a user's avatar image behind @login_required."""
    profile = get_object_or_404(UserProfile, user_id=user_id)
    if not profile.avatar or not profile.avatar.name:
        raise Http404("Avatar not found.")

    storage = profile.avatar.storage
    if not storage.exists(profile.avatar.name):
        raise Http404("Avatar image is missing from storage.")

    file_handle = storage.open(profile.avatar.name, "rb")
    response = FileResponse(file_handle, content_type=profile.avatar_content_type)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, max-age=3600"
    return response

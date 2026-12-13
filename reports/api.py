"""Hardened upload API endpoint with hashed per-user API keys and rate limiting."""

import hashlib
import ipaddress
import secrets
import time

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.exceptions import RequestDataTooBig
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from reports.models import UserAPIKey
from reports.validators import ReportValidationError, validate_and_create_bug_report

User = get_user_model()


def _parse_valid_ip(raw_ip: str | None) -> str | None:
    """Validate an IPv4/IPv6 string and return its canonical representation."""
    if not raw_ip:
        return None
    candidate = raw_ip.strip()
    if not candidate:
        return None
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def _get_client_ip(request) -> str | None:
    """Extract client IP safely, trusting X-Forwarded-For only behind a local/HTTPS proxy."""
    remote_ip = _parse_valid_ip(request.META.get("REMOTE_ADDR"))
    trust_xff = getattr(settings, "USE_HTTPS", False) or remote_ip in {
        "127.0.0.1",
        "::1",
    }
    if trust_xff:
        xff = request.META.get("HTTP_X_FORWARDED_FOR", "")
        if xff:
            first_hop = _parse_valid_ip(xff.split(",")[0])
            if first_hop:
                return first_hop
    return remote_ip


def _authenticate_api_key(request) -> tuple[UserAPIKey | None, str | None, JsonResponse | None]:
    """Authenticate X-API-Key against hashed UserAPIKey records or .env fallback."""
    provided_key = (request.headers.get("X-API-Key", "") or "").strip()
    if not provided_key:
        return (
            None,
            None,
            JsonResponse(
                {"error": "Unauthorized: missing X-API-Key header."},
                status=401,
            ),
        )

    key_hash = UserAPIKey.hash_raw_key(provided_key)
    api_key_obj = (
        UserAPIKey.objects.select_related("user")
        .filter(key_hash=key_hash)
        .first()
    )
    if api_key_obj is not None:
        if not api_key_obj.user.is_active:
            return (
                None,
                None,
                JsonResponse(
                    {"error": "Unauthorized: user account is inactive."},
                    status=401,
                ),
            )
        if api_key_obj.is_expired:
            return (
                None,
                None,
                JsonResponse(
                    {"error": "API key expired. Generate a new key in Profile & API Key settings."},
                    status=401,
                ),
            )
        return api_key_obj, f"userkey:{key_hash}", None

    expected_env_key = getattr(settings, "UPLOAD_API_KEY", "") or ""
    if expected_env_key and secrets.compare_digest(
        provided_key.encode("utf-8"),
        expected_env_key.encode("utf-8"),
    ):
        env_hash = hashlib.sha256(expected_env_key.encode("utf-8")).hexdigest()
        return None, f"envkey:{env_hash}", None

    return (
        None,
        None,
        JsonResponse(
            {"error": "Unauthorized: invalid X-API-Key header."},
            status=401,
        ),
    )


def _increment_and_check_rate_limit(bucket_id: str, client_ip: str | None) -> bool:
    """Enforce hourly upload limit per API key hash and per client IP."""
    limit = int(getattr(settings, "UPLOAD_RATE_LIMIT_PER_HOUR", 20))
    if limit <= 0:
        return False

    hour_window = int(time.time() // 3600)
    buckets = [f"gbug:rl:key:{bucket_id}:{hour_window}"]
    if client_ip:
        buckets.append(f"gbug:rl:ip:{client_ip}:{hour_window}")

    for cache_key in buckets:
        cache.add(cache_key, 0, timeout=3600)
        try:
            count = cache.incr(cache_key)
        except ValueError:
            cache.set(cache_key, 1, timeout=3600)
            count = 1
        if count > limit:
            return True
    return False


@csrf_exempt
@require_http_methods(["GET"])
def api_assignees(request):
    """Return active users (id and username only) for authenticated API clients."""
    _api_key_obj, _bucket_id, auth_error = _authenticate_api_key(request)
    if auth_error is not None:
        return auth_error

    users = list(
        User.objects.filter(is_active=True)
        .order_by("username")
        .values("id", "username")
    )
    return JsonResponse({"ok": True, "users": users}, status=200)


@csrf_exempt
@require_http_methods(["POST"])
def api_upload(request):
    """Accept write-only multipart/form-data bug reports from external clients."""
    api_key_obj, rate_bucket_id, auth_error = _authenticate_api_key(request)
    if auth_error is not None:
        return auth_error

    client_ip = _get_client_ip(request)
    if rate_bucket_id and _increment_and_check_rate_limit(rate_bucket_id, client_ip):
        return JsonResponse(
            {"error": "Rate limit exceeded. Too many uploads this hour."},
            status=429,
        )

    try:
        post_data = request.POST
        files_data = request.FILES
    except RequestDataTooBig:
        return JsonResponse(
            {"error": "Payload exceeds maximum allowed request size."},
            status=413,
        )

    reporter = api_key_obj.user if api_key_obj is not None else None
    initial_action = (
        "Created bug report via Chrome Extension"
        if api_key_obj is not None
        else "Created bug report"
    )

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
            status=post_data.get("status"),
            priority=post_data.get("priority"),
            category=post_data.get("category"),
            reporter=reporter,
            assignee_id=post_data.get("assignee"),
            initial_action=initial_action,
        )
    except ReportValidationError as exc:
        return JsonResponse({"error": exc.message}, status=exc.status_code)

    if api_key_obj is not None:
        UserAPIKey.objects.filter(pk=api_key_obj.pk).update(
            last_used_at=timezone.now(),
            last_used_ip=client_ip,
        )

    report_url = request.build_absolute_uri(
        reverse("reports:report_detail", kwargs={"report_id": report.id})
    )
    return JsonResponse(
        {
            "id": str(report.id),
            "report_url": report_url,
        },
        status=201,
    )

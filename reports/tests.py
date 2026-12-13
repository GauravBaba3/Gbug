"""Comprehensive tests for upload API, scrubbing, file validation, UI auth, and retention."""

import json
import os
import shutil
import tempfile
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from reports.models import BugActivity, BugComment, BugReport, UserAPIKey, UserProfile
from reports.utils import REDACTED_PLACEHOLDER, scrub_sensitive_data

VALID_WEBM_BYTES = (
    b"\x1a\x45\xdf\xa3\x9f\x42\x86\x81\x01\x42\xf7\x81\x01\x42\xf2\x81"
    b"\x04\x42\xf3\x81\x08\x42\x82\x84webm\x42\x87\x81\x02\x42\x85\x81\x02"
)
VALID_MP4_BYTES = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"


class SensitiveDataScrubberTests(TestCase):
    """Verify recursive key masking and inline credential scrubbing."""

    def test_masks_all_required_sensitive_keys_case_insensitively(self):
        payload = {
            "Authorization": "Bearer super-secret-jwt",
            "cookie": "session=abc123",
            "Set-Cookie": "csrftoken=xyz; HttpOnly",
            "X-API-Key": "key-123",
            "api_key": "key-456",
            "apiKey": "key-789",
            "apikey": "key-000",
            "PASSWORD": "hunter2",
            "passwd": "rootpassword",
            "token": "tok-1",
            "access_token": "acc-2",
            "refresh_token": "ref-3",
            "otp": "654321",
            "secret": "my-secret",
            "credit_card": "4111-1111-1111-1111",
            "nested": [
                {"clientSecret": "nested-secret", "userPassword": "p2"},
                {"name": "Authorization", "value": "Bearer header-array-secret"},
            ],
            "cookieEnabled": True,
            "status": 200,
        }

        scrubbed = scrub_sensitive_data(payload)

        for key in (
            "Authorization",
            "cookie",
            "Set-Cookie",
            "X-API-Key",
            "api_key",
            "apiKey",
            "apikey",
            "PASSWORD",
            "passwd",
            "token",
            "access_token",
            "refresh_token",
            "otp",
            "secret",
            "credit_card",
        ):
            self.assertEqual(scrubbed[key], REDACTED_PLACEHOLDER)

        self.assertEqual(scrubbed["nested"][0]["clientSecret"], REDACTED_PLACEHOLDER)
        self.assertEqual(scrubbed["nested"][0]["userPassword"], REDACTED_PLACEHOLDER)
        self.assertEqual(scrubbed["nested"][1]["name"], "Authorization")
        self.assertEqual(scrubbed["nested"][1]["value"], REDACTED_PLACEHOLDER)
        self.assertTrue(scrubbed["cookieEnabled"])
        self.assertEqual(scrubbed["status"], 200)

    def test_scrubs_bearer_basic_and_inline_secrets_in_strings(self):
        logs = [
            "Sent header Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig",
            "Legacy header Basic dXNlcjpwYXNzMTIz",
            "Called https://alice:s3cr3t@api.example.com/v1?access_token=abc999&page=2",
            'JSON dump {"password": "my-raw-password", "ok": "yes"}',
            "Basic check passed without credentials",
        ]

        scrubbed = scrub_sensitive_data(logs)

        self.assertNotIn("eyJhbGciOiJIUzI1NiJ9", scrubbed[0])
        self.assertIn(REDACTED_PLACEHOLDER, scrubbed[0])

        self.assertNotIn("dXNlcjpwYXNzMTIz", scrubbed[1])
        self.assertIn("Basic [REDACTED]", scrubbed[1])

        self.assertNotIn("s3cr3t", scrubbed[2])
        self.assertNotIn("abc999", scrubbed[2])
        self.assertIn("page=2", scrubbed[2])

        self.assertNotIn("my-raw-password", scrubbed[3])
        self.assertIn(REDACTED_PLACEHOLDER, scrubbed[3])

        # Normal English prose should remain intact
        self.assertEqual(scrubbed[4], "Basic check passed without credentials")


class UploadAPITests(TestCase):
    """Verify API key authentication, validation, scrubbing, and upload storage."""

    def setUp(self):
        cache.clear()
        self.temp_media = tempfile.mkdtemp()
        self.media_override = override_settings(
            MEDIA_ROOT=self.temp_media,
            UPLOAD_API_KEY="super-secret-upload-key",
            MAX_UPLOAD_SIZE_MB=50,
            UPLOAD_RATE_LIMIT_PER_HOUR=20,
        )
        self.media_override.enable()
        self.upload_url = reverse("reports:api_upload")

    def tearDown(self):
        cache.clear()
        self.media_override.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def _make_video(self, name="session.webm", content=VALID_WEBM_BYTES, content_type="video/webm"):
        return SimpleUploadedFile(name, content, content_type=content_type)

    def test_missing_or_invalid_api_key_returns_401(self):
        res_missing = self.client.post(
            self.upload_url,
            data={"title": "Test", "video_file": self._make_video()},
        )
        self.assertEqual(res_missing.status_code, 401)

        res_wrong = self.client.post(
            self.upload_url,
            data={"title": "Test", "video_file": self._make_video()},
            HTTP_X_API_KEY="wrong-key",
        )
        self.assertEqual(res_wrong.status_code, 401)
        self.assertEqual(BugReport.objects.count(), 0)

    @override_settings(UPLOAD_API_KEY="")
    def test_empty_server_api_key_fails_closed_with_401(self):
        res = self.client.post(
            self.upload_url,
            data={"title": "Test", "video_file": self._make_video()},
            HTTP_X_API_KEY="",
        )
        self.assertEqual(res.status_code, 401)

    def test_valid_webm_upload_creates_report_and_scrubs_secrets(self):
        console_logs = json.dumps(
            [{"level": "error", "message": "Auth failed with Bearer top-secret-token"}]
        )
        network_logs = json.dumps(
            [
                {
                    "method": "POST",
                    "url": "https://app.example.com/login",
                    "status": 401,
                    "requestHeaders": {
                        "Authorization": "Basic dXNlcjpwYXNz",
                        "X-API-Key": "secret-key-val",
                    },
                    "requestBody": {"password": "raw-password-value"},
                }
            ]
        )
        device_info = json.dumps(
            {"browser": "Chrome", "refresh_token": "should-be-redacted"}
        )

        res = self.client.post(
            self.upload_url,
            data={
                "title": "Login crash",
                "description": "Crashes after clicking sign in.",
                "page_url": "https://app.example.com/login",
                "video_file": self._make_video(name="../../traversal_attempt.webm"),
                "console_logs": console_logs,
                "network_logs": network_logs,
                "device_info": device_info,
            },
            HTTP_X_API_KEY="super-secret-upload-key",
        )

        self.assertEqual(res.status_code, 201)
        body = res.json()
        self.assertIn("id", body)
        self.assertIn("report_url", body)
        self.assertIn(body["id"], body["report_url"])

        report = BugReport.objects.get(pk=body["id"])
        self.assertNotIn("traversal_attempt", report.video_file.name)
        self.assertTrue(report.video_file.name.startswith("reports/"))
        self.assertTrue(report.video_file.name.endswith(".webm"))
        self.assertTrue(os.path.exists(report.video_file.path))

        # Verify sensitive data was scrubbed before saving
        serialized = json.dumps(
            [report.console_logs, report.network_logs, report.device_info]
        )
        self.assertNotIn("top-secret-token", serialized)
        self.assertNotIn("dXNlcjpwYXNz", serialized)
        self.assertNotIn("secret-key-val", serialized)
        self.assertNotIn("raw-password-value", serialized)
        self.assertNotIn("should-be-redacted", serialized)
        self.assertIn(REDACTED_PLACEHOLDER, serialized)

    def test_valid_mp4_upload_succeeds(self):
        res = self.client.post(
            self.upload_url,
            data={
                "title": "MP4 recording",
                "video_file": self._make_video(
                    name="clip.mp4",
                    content=VALID_MP4_BYTES,
                    content_type="video/mp4",
                ),
            },
            HTTP_X_API_KEY="super-secret-upload-key",
        )
        self.assertEqual(res.status_code, 201)
        report = BugReport.objects.get(pk=res.json()["id"])
        self.assertTrue(report.video_file.name.endswith(".mp4"))

    def test_rejects_disallowed_extension(self):
        res = self.client.post(
            self.upload_url,
            data={
                "title": "Bad ext",
                "video_file": self._make_video(
                    name="payload.html",
                    content=b"<html><script>alert(1)</script></html>",
                    content_type="text/html",
                ),
            },
            HTTP_X_API_KEY="super-secret-upload-key",
        )
        self.assertEqual(res.status_code, 400)
        self.assertEqual(BugReport.objects.count(), 0)

    def test_rejects_spoofed_magic_bytes(self):
        res_fake_webm = self.client.post(
            self.upload_url,
            data={
                "title": "Spoofed webm",
                "video_file": self._make_video(
                    name="evil.webm",
                    content=b"<script>alert('xss')</script>",
                ),
            },
            HTTP_X_API_KEY="super-secret-upload-key",
        )
        self.assertEqual(res_fake_webm.status_code, 400)

        res_mismatched_mp4 = self.client.post(
            self.upload_url,
            data={
                "title": "WebM renamed to mp4",
                "video_file": self._make_video(
                    name="spoof.mp4",
                    content=VALID_WEBM_BYTES,
                    content_type="video/mp4",
                ),
            },
            HTTP_X_API_KEY="super-secret-upload-key",
        )
        self.assertEqual(res_mismatched_mp4.status_code, 400)
        self.assertEqual(BugReport.objects.count(), 0)

    @override_settings(MAX_UPLOAD_SIZE_MB=1)
    def test_rejects_oversized_file_with_413(self):
        oversized = VALID_WEBM_BYTES + (b"\x00" * (1024 * 1024 + 100))
        res = self.client.post(
            self.upload_url,
            data={
                "title": "Too large",
                "video_file": self._make_video(content=oversized),
            },
            HTTP_X_API_KEY="super-secret-upload-key",
        )
        self.assertEqual(res.status_code, 413)
        self.assertEqual(BugReport.objects.count(), 0)

    def test_rejects_javascript_url_and_invalid_json(self):
        res_url = self.client.post(
            self.upload_url,
            data={
                "title": "XSS URL",
                "page_url": "javascript:alert(1)",
                "video_file": self._make_video(),
            },
            HTTP_X_API_KEY="super-secret-upload-key",
        )
        self.assertEqual(res_url.status_code, 400)

        res_json = self.client.post(
            self.upload_url,
            data={
                "title": "Bad JSON",
                "console_logs": "{not-valid-json",
                "video_file": self._make_video(),
            },
            HTTP_X_API_KEY="super-secret-upload-key",
        )
        self.assertEqual(res_json.status_code, 400)

    def test_cors_preflight_allows_chrome_extension_and_x_api_key(self):
        with override_settings(
            CORS_ALLOWED_ORIGINS=["chrome-extension://abcdefghijklmnop"]
        ):
            res = self.client.options(
                self.upload_url,
                HTTP_ORIGIN="chrome-extension://abcdefghijklmnop",
                HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
                HTTP_ACCESS_CONTROL_REQUEST_HEADERS="x-api-key",
            )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            res["Access-Control-Allow-Origin"],
            "chrome-extension://abcdefghijklmnop",
        )
        self.assertIn("x-api-key", res["Access-Control-Allow-Headers"].lower())

    def test_api_assignees_requires_valid_key_and_returns_minimal_active_users(self):
        assignees_url = reverse("reports:api_assignees")
        User = get_user_model()
        zoe = User.objects.create_user(
            username="zoe",
            email="zoe@example.com",
            password="pass-zoe-123!",
            is_staff=True,
        )
        alice = User.objects.create_user(
            username="alice",
            email="alice@example.com",
            password="pass-alice-123!",
        )
        User.objects.create_user(
            username="inactive_bob",
            email="bob@example.com",
            password="pass-bob-123!",
            is_active=False,
        )

        self.assertEqual(self.client.get(assignees_url).status_code, 401)
        self.assertEqual(
            self.client.get(assignees_url, HTTP_X_API_KEY="wrong-key").status_code,
            401,
        )

        expired_key, raw_expired = UserAPIKey.generate_for_user(
            alice,
            name="Expired Key",
        )
        UserAPIKey.objects.filter(pk=expired_key.pk).update(
            expires_at=timezone.now() - timedelta(hours=1)
        )
        self.assertEqual(
            self.client.get(assignees_url, HTTP_X_API_KEY=raw_expired).status_code,
            401,
        )

        _active_key, raw_active = UserAPIKey.generate_for_user(
            zoe,
            name="Active Key",
        )
        for key in ("super-secret-upload-key", raw_active):
            res = self.client.get(assignees_url, HTTP_X_API_KEY=key)
            self.assertEqual(res.status_code, 200)
            payload = res.json()
            self.assertTrue(payload["ok"])
            self.assertEqual(
                payload["users"],
                [
                    {"id": alice.id, "username": "alice"},
                    {"id": zoe.id, "username": "zoe"},
                ],
            )
            for item in payload["users"]:
                self.assertEqual(set(item.keys()), {"id", "username"})

    def test_api_assignees_cors_preflight_allows_get(self):
        assignees_url = reverse("reports:api_assignees")
        with override_settings(
            CORS_ALLOWED_ORIGINS=["chrome-extension://abcdefghijklmnop"]
        ):
            res = self.client.options(
                assignees_url,
                HTTP_ORIGIN="chrome-extension://abcdefghijklmnop",
                HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET",
                HTTP_ACCESS_CONTROL_REQUEST_HEADERS="x-api-key",
            )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            res["Access-Control-Allow-Origin"],
            "chrome-extension://abcdefghijklmnop",
        )
        self.assertIn("GET", res["Access-Control-Allow-Methods"])
        self.assertIn("x-api-key", res["Access-Control-Allow-Headers"].lower())

    def test_api_upload_assigns_valid_active_user_and_rejects_invalid_assignee(self):
        User = get_user_model()
        assignee = User.objects.create_user(
            username="dev_assignee",
            password="dev-password-123!",
        )
        inactive_user = User.objects.create_user(
            username="disabled_dev",
            password="dev-password-123!",
            is_active=False,
        )

        res_ok = self.client.post(
            self.upload_url,
            data={
                "title": "Assigned from extension",
                "assignee": str(assignee.id),
                "video_file": self._make_video(),
            },
            HTTP_X_API_KEY="super-secret-upload-key",
        )
        self.assertEqual(res_ok.status_code, 201)
        report = BugReport.objects.get(pk=res_ok.json()["id"])
        self.assertEqual(report.assignee, assignee)

        res_unassigned = self.client.post(
            self.upload_url,
            data={
                "title": "Unassigned from extension",
                "assignee": "",
                "video_file": self._make_video(),
            },
            HTTP_X_API_KEY="super-secret-upload-key",
        )
        self.assertEqual(res_unassigned.status_code, 201)
        unassigned_report = BugReport.objects.get(pk=res_unassigned.json()["id"])
        self.assertIsNone(unassigned_report.assignee)

        for bad_value in ("abc", "999999", str(inactive_user.id)):
            res_bad = self.client.post(
                self.upload_url,
                data={
                    "title": "Invalid assignee",
                    "assignee": bad_value,
                    "video_file": self._make_video(),
                },
                HTTP_X_API_KEY="super-secret-upload-key",
            )
            self.assertEqual(res_bad.status_code, 400)

    def test_logo_dimensions_and_cache_busted_css_rendered(self):
        User = get_user_model()
        user = User.objects.create_user(
            username="nav_check",
            password="nav-password-123!",
        )
        for url in (reverse("login"), reverse("signup")):
            auth_res = self.client.get(url)
            self.assertEqual(auth_res.status_code, 200)
            self.assertContains(auth_res, 'width="36" height="36"')
            self.assertContains(auth_res, "css/styles.css?v=20261213")

        self.client.force_login(user)
        dash_res = self.client.get(reverse("reports:dashboard"))
        self.assertEqual(dash_res.status_code, 200)
        self.assertContains(dash_res, 'width="26" height="26"')
        self.assertContains(dash_res, "css/styles.css?v=20261213")


class CleanupCommandTests(TestCase):
    """Verify cleanup_old_reports deletes expired reports and disk media."""

    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.media_override = override_settings(
            MEDIA_ROOT=self.temp_media,
            RETENTION_DAYS=30,
        )
        self.media_override.enable()

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_cleanup_removes_only_expired_reports_and_files(self):
        old_report = BugReport.objects.create(
            title="Old bug",
            video_file=SimpleUploadedFile("old.webm", VALID_WEBM_BYTES),
        )
        recent_report = BugReport.objects.create(
            title="Recent bug",
            video_file=SimpleUploadedFile("recent.webm", VALID_WEBM_BYTES),
        )

        old_path = old_report.video_file.path
        recent_path = recent_report.video_file.path
        self.assertTrue(os.path.exists(old_path))
        self.assertTrue(os.path.exists(recent_path))

        # Backdate old_report beyond 30-day cutoff
        BugReport.objects.filter(pk=old_report.pk).update(
            created_at=timezone.now() - timedelta(days=45)
        )

        stdout = StringIO()
        call_command("cleanup_old_reports", days=30, stdout=stdout)

        self.assertFalse(BugReport.objects.filter(pk=old_report.pk).exists())
        self.assertTrue(BugReport.objects.filter(pk=recent_report.pk).exists())
        self.assertFalse(os.path.exists(old_path))
        self.assertTrue(os.path.exists(recent_path))
        self.assertIn("1 report(s)", stdout.getvalue())
        self.assertIn("MB", stdout.getvalue())

    def test_cleanup_negative_days_raises_command_error(self):
        with self.assertRaises(CommandError):
            call_command("cleanup_old_reports", days=-1)

    @override_settings(RETENTION_DAYS=7)
    def test_cleanup_uses_retention_days_setting_by_default(self):
        expired = BugReport.objects.create(
            title="Ten days old",
            video_file=SimpleUploadedFile("ten.webm", VALID_WEBM_BYTES),
        )
        fresh = BugReport.objects.create(
            title="Two days old",
            video_file=SimpleUploadedFile("two.webm", VALID_WEBM_BYTES),
        )
        BugReport.objects.filter(pk=expired.pk).update(
            created_at=timezone.now() - timedelta(days=10)
        )
        BugReport.objects.filter(pk=fresh.pk).update(
            created_at=timezone.now() - timedelta(days=2)
        )

        stdout = StringIO()
        call_command("cleanup_old_reports", stdout=stdout)

        self.assertFalse(BugReport.objects.filter(pk=expired.pk).exists())
        self.assertTrue(BugReport.objects.filter(pk=fresh.pk).exists())
        self.assertIn("older than 7 day(s)", stdout.getvalue())


class ViewerAndAccessControlTests(TestCase):
    """Verify @login_required protection, XSS-safe rendering, video range, and deletion."""

    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.media_override = override_settings(MEDIA_ROOT=self.temp_media)
        self.media_override.enable()
        User = get_user_model()
        self.user = User.objects.create_user(username="dev", password="StrongPassword123!")
        self.report = BugReport.objects.create(
            title="<script>alert('xss')</script>",
            page_url="https://example.com/app",
            reporter=self.user,
            video_file=SimpleUploadedFile("rec.webm", VALID_WEBM_BYTES),
            console_logs=[
                {"level": "error", "message": "<img src=x onerror=alert(1)>"}
            ],
            network_logs=[
                {"method": "GET", "url": "https://example.com/api", "status": 500}
            ],
            device_info={"os": "Linux"},
        )

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_views_require_authentication(self):
        protected_urls = [
            reverse("reports:dashboard"),
            reverse("reports:analytics"),
            reverse("reports:new_report"),
            reverse("reports:upload_test"),
            reverse("reports:profile"),
            reverse("reports:profile_avatar_upload"),
            reverse("reports:profile_avatar_remove"),
            reverse("reports:user_avatar", args=[self.user.id]),
            reverse("reports:api_key_settings"),
            reverse("reports:report_detail", args=[self.report.id]),
            reverse("reports:report_video", args=[self.report.id]),
            reverse("reports:report_triage", args=[self.report.id]),
            reverse("reports:report_comment", args=[self.report.id]),
            reverse("reports:report_delete", args=[self.report.id]),
        ]
        for url in protected_urls:
            is_post = any(
                key in url for key in ("delete", "triage", "comment", "remove")
            ) or url == reverse("reports:profile_avatar_upload")
            res = self.client.post(url) if is_post else self.client.get(url)
            self.assertEqual(res.status_code, 302)
            self.assertIn("/login/", res.url)

    def test_authenticated_viewer_escapes_html_and_serves_video_ranges(self):
        self.client.force_login(self.user)

        detail_res = self.client.get(
            reverse("reports:report_detail", args=[self.report.id])
        )
        self.assertEqual(detail_res.status_code, 200)
        content = detail_res.content.decode("utf-8")
        # Ensure HTML tags are escaped, never injected raw
        self.assertNotIn("<script>alert('xss')</script>", content)
        self.assertNotIn("<img src=x onerror=alert(1)>", content)
        self.assertIn("&lt;script&gt;", content)
        self.assertEqual(detail_res["X-Frame-Options"], "DENY")

        video_url = reverse("reports:report_video", args=[self.report.id])
        video_res = self.client.get(video_url, HTTP_RANGE="bytes=0-3")
        self.assertEqual(video_res.status_code, 206)
        self.assertEqual(b"".join(video_res.streaming_content), VALID_WEBM_BYTES[:4])

    def test_authenticated_delete_removes_record_and_video_file(self):
        self.client.force_login(self.user)
        video_path = self.report.video_file.path
        self.assertTrue(os.path.exists(video_path))

        res = self.client.post(
            reverse("reports:report_delete", args=[self.report.id])
        )
        self.assertEqual(res.status_code, 302)
        self.assertFalse(BugReport.objects.filter(pk=self.report.id).exists())
        self.assertFalse(os.path.exists(video_path))

    def test_dashboard_search_video_download_and_manual_upload(self):
        self.client.force_login(self.user)

        BugReport.objects.create(
            title="Checkout failure",
            page_url="https://shop.example.com/cart",
            reporter=self.user,
            video_file=SimpleUploadedFile("cart.webm", VALID_WEBM_BYTES),
        )

        search_res = self.client.get(reverse("reports:dashboard"), {"q": "cart"})
        self.assertEqual(search_res.status_code, 200)
        html = search_res.content.decode("utf-8")
        self.assertIn("Checkout failure", html)
        self.assertNotIn("&lt;script&gt;", html)

        download_res = self.client.get(
            reverse("reports:report_video", args=[self.report.id]),
            {"download": "1"},
        )
        self.assertEqual(download_res.status_code, 200)
        self.assertIn("attachment;", download_res["Content-Disposition"])
        self.assertEqual(download_res["X-Content-Type-Options"], "nosniff")
        download_res.close()

        manual_res = self.client.post(
            reverse("reports:upload_test"),
            data={
                "title": "Manual QA report",
                "page_url": "https://example.com/qa",
                "video_file": SimpleUploadedFile("qa.webm", VALID_WEBM_BYTES),
                "console_logs": json.dumps(
                    [{"level": "warn", "message": "Bearer manual-secret-token"}]
                ),
                "network_logs": "[]",
                "device_info": json.dumps({"api_key": "manual-api-key"}),
            },
        )
        self.assertEqual(manual_res.status_code, 302)
        created = BugReport.objects.get(title="Manual QA report")
        self.assertNotIn("manual-secret-token", json.dumps(created.console_logs))
        self.assertEqual(created.device_info["api_key"], REDACTED_PLACEHOLDER)
        self.assertEqual(created.reporter, self.user)


class AnalyticsTriageAndTrackingTests(TestCase):
    """Verify analytics KPIs, chart data, filters, triage activity, and comments."""

    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.media_override = override_settings(MEDIA_ROOT=self.temp_media)
        self.media_override.enable()
        User = get_user_model()
        self.superuser = User.objects.create_superuser(
            username="admin", email="admin@example.com", password="StrongPassword123!"
        )
        self.reporter = User.objects.create_user(
            username="alice", password="StrongPassword123!"
        )
        self.assignee = User.objects.create_user(
            username="rahul", password="StrongPassword123!"
        )

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def _create_report(self, **kwargs):
        defaults = {
            "title": "Sample bug",
            "video_file": SimpleUploadedFile("clip.webm", VALID_WEBM_BYTES),
        }
        defaults.update(kwargs)
        return BugReport.objects.create(**defaults)

    def test_new_bug_creation_tracks_reporter_assignee_context_and_activity(self):
        self.client.force_login(self.reporter)

        res = self.client.post(
            reverse("reports:new_report"),
            data={
                "title": "Payment webhook timeout",
                "priority": BugReport.Priority.CRITICAL,
                "category": BugReport.Category.API,
                "assignee": str(self.assignee.id),
                "page_url": "https://app.example.com/billing",
                "reason_context": "Fails when Stripe sends large payload.\n1. Open billing.\n2. Submit.",
                "description": "Reproduced on staging.",
                "video_file": SimpleUploadedFile("billing.webm", VALID_WEBM_BYTES),
            },
        )
        self.assertEqual(res.status_code, 302)

        report = BugReport.objects.get(title="Payment webhook timeout")
        self.assertEqual(report.reporter, self.reporter)
        self.assertEqual(report.assignee, self.assignee)
        self.assertEqual(report.priority, BugReport.Priority.CRITICAL)
        self.assertEqual(report.category, BugReport.Category.API)
        self.assertEqual(report.status, BugReport.Status.OPEN)
        self.assertIn("Stripe sends large payload", report.reason_context)

        actions = list(report.activities.values_list("action", flat=True))
        self.assertEqual(actions, ["Created bug report", "Assigned to rahul"])

    def test_dashboard_kpis_analytics_json_and_filters(self):
        self._create_report(
            title="Open critical UI issue",
            status=BugReport.Status.OPEN,
            priority=BugReport.Priority.CRITICAL,
            reporter=self.reporter,
            assignee=self.assignee,
            reason_context="Button overlaps modal header",
        )
        self._create_report(
            title="In progress backend job",
            status=BugReport.Status.IN_PROGRESS,
            priority=BugReport.Priority.HIGH,
            reporter=self.reporter,
            assignee=None,
        )
        resolved = self._create_report(
            title="Resolved auth issue",
            status=BugReport.Status.RESOLVED,
            priority=BugReport.Priority.LOW,
            reporter=self.assignee,
            assignee=self.reporter,
        )
        BugReport.objects.filter(pk=resolved.pk).update(
            created_at=timezone.now() - timedelta(days=3)
        )

        self.client.force_login(self.superuser)

        # / (All Bugs) must not render analytics charts or KPIs
        bugs_res = self.client.get(reverse("reports:dashboard"))
        self.assertEqual(bugs_res.status_code, 200)
        self.assertNotIn("analytics-data", bugs_res.content.decode("utf-8"))
        self.assertEqual(bugs_res.context["filtered_count"], 3)

        # /analytics/ renders KPIs and chart data scoped for superuser
        res = self.client.get(reverse("reports:analytics"))
        self.assertEqual(res.status_code, 200)
        self.assertIn("analytics-data", res.content.decode("utf-8"))

        kpis = res.context["kpis"]
        self.assertEqual(kpis["total"], 3)
        self.assertEqual(kpis["open"], 1)
        self.assertEqual(kpis["in_progress"], 1)
        self.assertEqual(kpis["resolved_closed"], 1)
        self.assertEqual(kpis["critical_high"], 2)
        self.assertEqual(kpis["assigned_to_me"], 0)

        analytics = res.context["analytics"]
        self.assertEqual(len(analytics["over_time"]), 14)
        self.assertEqual(sum(d["count"] for d in analytics["over_time"]), 3)
        by_status = {item["key"]: item for item in analytics["by_status"]}
        self.assertEqual(by_status["OPEN"]["count"], 1)
        self.assertEqual(by_status["OPEN"]["percentage"], 33.3)
        workload = {item["username"]: item for item in analytics["team_workload"]}
        self.assertEqual(workload["alice"]["reported"], 2)
        self.assertEqual(workload["alice"]["assigned"], 1)
        self.assertEqual(workload["rahul"]["reported"], 1)
        self.assertEqual(workload["rahul"]["assigned"], 1)

        # Normal user All Bugs and Analytics are strictly scoped to reported/assigned bugs
        self.client.force_login(self.assignee)
        scoped_bugs = self.client.get(reverse("reports:dashboard"))
        self.assertEqual(scoped_bugs.context["filtered_count"], 2)
        self.assertNotIn("In progress backend job", scoped_bugs.content.decode("utf-8"))

        scoped_analytics = self.client.get(reverse("reports:analytics"))
        self.assertEqual(scoped_analytics.context["kpis"]["total"], 2)
        self.assertEqual(scoped_analytics.context["kpis"]["assigned_to_me"], 1)

        # Superuser filters: assignee=unassigned, status=OPEN, q matching reason_context
        self.client.force_login(self.superuser)
        unassigned_res = self.client.get(
            reverse("reports:dashboard"), {"assignee": "unassigned"}
        )
        self.assertEqual(unassigned_res.context["filtered_count"], 1)
        self.assertIn("In progress backend job", unassigned_res.content.decode("utf-8"))

        reason_res = self.client.get(
            reverse("reports:dashboard"), {"q": "overlaps modal"}
        )
        self.assertEqual(reason_res.context["filtered_count"], 1)
        self.assertIn("Open critical UI issue", reason_res.content.decode("utf-8"))

    def test_triage_updates_and_comments_record_audit_trail_and_escape_html(self):
        report = self._create_report(
            title="Triage target",
            reporter=self.reporter,
            status=BugReport.Status.OPEN,
            priority=BugReport.Priority.MEDIUM,
            category=BugReport.Category.OTHER,
        )
        self.client.force_login(self.reporter)

        triage_res = self.client.post(
            reverse("reports:report_triage", args=[report.id]),
            data={
                "status": BugReport.Status.IN_PROGRESS,
                "priority": BugReport.Priority.CRITICAL,
                "category": BugReport.Category.SECURITY,
                "assignee": str(self.assignee.id),
            },
        )
        self.assertEqual(triage_res.status_code, 302)

        report.refresh_from_db()
        self.assertEqual(report.status, BugReport.Status.IN_PROGRESS)
        self.assertEqual(report.priority, BugReport.Priority.CRITICAL)
        self.assertEqual(report.category, BugReport.Category.SECURITY)
        self.assertEqual(report.assignee, self.assignee)

        actions = list(report.activities.values_list("action", flat=True))
        self.assertIn("Changed status from OPEN to IN_PROGRESS", actions)
        self.assertIn("Updated priority from MEDIUM to CRITICAL", actions)
        self.assertIn("Updated category from OTHER to SECURITY", actions)
        self.assertIn("Assigned to rahul", actions)

        # Post XSS-containing comment and blank comment
        blank_res = self.client.post(
            reverse("reports:report_comment", args=[report.id]),
            data={"body": "   "},
        )
        self.assertEqual(blank_res.status_code, 302)
        self.assertEqual(BugComment.objects.filter(report=report).count(), 0)

        comment_res = self.client.post(
            reverse("reports:report_comment", args=[report.id]),
            data={"body": "<script>alert('comment-xss')</script> Verified fix."},
        )
        self.assertEqual(comment_res.status_code, 302)
        self.assertEqual(BugComment.objects.filter(report=report).count(), 1)
        self.assertTrue(
            BugActivity.objects.filter(report=report, action="Added a comment").exists()
        )

        detail_res = self.client.get(
            reverse("reports:report_detail", args=[report.id]),
            {"tab": "activity"},
        )
        html = detail_res.content.decode("utf-8")
        self.assertNotIn("<script>alert('comment-xss')</script>", html)
        self.assertIn("&lt;script&gt;alert(&#x27;comment-xss&#x27;)&lt;/script&gt;", html)
        self.assertIn("Changed status from OPEN to IN_PROGRESS", html)


class SignupAndRBACTests(TestCase):
    """Verify self-signup, ALLOW_SIGNUP toggle, and strict role-based boundaries."""

    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.media_override = override_settings(MEDIA_ROOT=self.temp_media)
        self.media_override.enable()
        User = get_user_model()
        self.superuser = User.objects.create_superuser(
            username="rootadmin", email="root@example.com", password="StrongPassword123!"
        )
        self.alice = User.objects.create_user(
            username="alice", password="StrongPassword123!"
        )
        self.bob = User.objects.create_user(
            username="bob", password="StrongPassword123!"
        )
        self.charlie = User.objects.create_user(
            username="charlie", password="StrongPassword123!"
        )
        self.report = BugReport.objects.create(
            title="Alice's bug assigned to Bob",
            reporter=self.alice,
            assignee=self.bob,
            video_file=SimpleUploadedFile("alice.webm", VALID_WEBM_BYTES),
        )

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    @override_settings(ALLOW_SIGNUP=True)
    def test_signup_creates_standard_user_and_logs_in(self):
        login_page = self.client.get(reverse("login"))
        self.assertIn("Create an account", login_page.content.decode("utf-8"))

        res = self.client.post(
            reverse("signup"),
            data={
                "username": "newdev",
                "email": "newdev@example.com",
                "password1": "VeryStrongPass!987",
                "password2": "VeryStrongPass!987",
            },
        )
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res.url, reverse("reports:dashboard"))

        User = get_user_model()
        created = User.objects.get(username="newdev")
        self.assertFalse(created.is_staff)
        self.assertFalse(created.is_superuser)
        self.assertEqual(created.email, "newdev@example.com")
        self.assertEqual(self.client.session.get("_auth_user_id"), str(created.pk))

    @override_settings(ALLOW_SIGNUP=False)
    def test_disabled_signup_blocks_registration(self):
        login_page = self.client.get(reverse("login"))
        self.assertNotIn("Create an account", login_page.content.decode("utf-8"))

        get_res = self.client.get(reverse("signup"))
        self.assertEqual(get_res.status_code, 403)
        post_res = self.client.post(
            reverse("signup"),
            data={
                "username": "blockeduser",
                "password1": "VeryStrongPass!987",
                "password2": "VeryStrongPass!987",
            },
        )
        self.assertEqual(post_res.status_code, 403)
        self.assertFalse(get_user_model().objects.filter(username="blockeduser").exists())

    def test_unrelated_user_cannot_access_or_modify_report(self):
        self.client.force_login(self.charlie)

        dash_res = self.client.get(reverse("reports:dashboard"))
        self.assertEqual(dash_res.context["filtered_count"], 0)
        self.assertNotIn("Alice&#x27;s bug assigned to Bob", dash_res.content.decode("utf-8"))

        analytics_res = self.client.get(reverse("reports:analytics"))
        self.assertEqual(analytics_res.context["kpis"]["total"], 0)

        endpoints = [
            ("get", reverse("reports:report_detail", args=[self.report.id])),
            ("get", reverse("reports:report_video", args=[self.report.id])),
            ("post", reverse("reports:report_triage", args=[self.report.id])),
            ("post", reverse("reports:report_comment", args=[self.report.id])),
            ("post", reverse("reports:report_delete", args=[self.report.id])),
        ]
        for method, url in endpoints:
            res = getattr(self.client, method)(url)
            self.assertEqual(res.status_code, 403)

    def test_assignee_can_triage_and_comment_but_cannot_delete(self):
        self.client.force_login(self.bob)

        detail_res = self.client.get(reverse("reports:report_detail", args=[self.report.id]))
        self.assertEqual(detail_res.status_code, 200)

        triage_res = self.client.post(
            reverse("reports:report_triage", args=[self.report.id]),
            data={
                "status": BugReport.Status.IN_PROGRESS,
                "priority": BugReport.Priority.HIGH,
                "category": BugReport.Category.UI,
                "assignee": str(self.bob.id),
            },
        )
        self.assertEqual(triage_res.status_code, 302)

        del_res = self.client.post(reverse("reports:report_delete", args=[self.report.id]))
        self.assertEqual(del_res.status_code, 403)
        self.assertTrue(BugReport.objects.filter(pk=self.report.id).exists())

    def test_superuser_sees_admin_badge_and_can_delete_any_report(self):
        self.client.force_login(self.superuser)
        profile_res = self.client.get(reverse("reports:profile"))
        self.assertIn("Admin", profile_res.content.decode("utf-8"))

        del_res = self.client.post(reverse("reports:report_delete", args=[self.report.id]))
        self.assertEqual(del_res.status_code, 302)
        self.assertFalse(BugReport.objects.filter(pk=self.report.id).exists())


class UserAPIKeyAndRateLimitTests(TestCase):
    """Verify hashed UserAPIKey lifecycle, expiry, IP audit, reporter attribution, and 429 limits."""

    def setUp(self):
        cache.clear()
        self.temp_media = tempfile.mkdtemp()
        self.media_override = override_settings(
            MEDIA_ROOT=self.temp_media,
            UPLOAD_API_KEY="env-fallback-key-123456",
            API_KEY_EXPIRY_DAYS=90,
            UPLOAD_RATE_LIMIT_PER_HOUR=20,
        )
        self.media_override.enable()
        self.user = get_user_model().objects.create_user(
            username="extdev", password="StrongPassword123!"
        )
        self.upload_url = reverse("reports:api_upload")

    def tearDown(self):
        cache.clear()
        self.media_override.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_api_key_generation_one_time_reveal_rename_regenerate_and_revoke(self):
        self.client.force_login(self.user)

        gen_res = self.client.post(
            reverse("reports:api_key_generate"),
            data={"name": "Work Laptop"},
            follow=True,
        )
        self.assertEqual(gen_res.status_code, 200)
        html_once = gen_res.content.decode("utf-8")
        key_obj = UserAPIKey.objects.get(user=self.user)

        self.assertEqual(key_obj.name, "Work Laptop")
        self.assertIn(key_obj.key_prefix, html_once)
        self.assertIn("Copy this key now", html_once)

        # Extract the revealed key and confirm DB stores only SHA-256 hash
        revealed_key = gen_res.context["revealed_raw_key"]
        self.assertTrue(revealed_key.startswith("bv_"))
        self.assertNotEqual(key_obj.key_hash, revealed_key)
        self.assertEqual(key_obj.key_hash, UserAPIKey.hash_raw_key(revealed_key))

        # Second visit must NOT reveal the raw key again
        second_visit = self.client.get(reverse("reports:api_key_settings"))
        self.assertIsNone(second_visit.context["revealed_raw_key"])
        self.assertNotIn(revealed_key, second_visit.content.decode("utf-8"))

        # Rename
        self.client.post(
            reverse("reports:api_key_rename"),
            data={"name": "Home Chrome"},
        )
        key_obj.refresh_from_db()
        self.assertEqual(key_obj.name, "Home Chrome")

        # Regenerate invalidates old key and issues new one
        regen_res = self.client.post(reverse("reports:api_key_regenerate"), follow=True)
        new_raw_key = regen_res.context["revealed_raw_key"]
        self.assertNotEqual(new_raw_key, revealed_key)

        old_upload = self.client.post(
            self.upload_url,
            data={"title": "Old key", "video_file": SimpleUploadedFile("a.webm", VALID_WEBM_BYTES)},
            HTTP_X_API_KEY=revealed_key,
        )
        self.assertEqual(old_upload.status_code, 401)

        # Revoke / Delete
        self.client.post(reverse("reports:api_key_revoke"))
        self.assertFalse(UserAPIKey.objects.filter(user=self.user).exists())

    def test_personal_api_key_upload_attributes_reporter_ip_and_rejects_expired(self):
        key_obj, raw_key = UserAPIKey.generate_for_user(self.user, name="Ext")

        res = self.client.post(
            self.upload_url,
            data={
                "title": "Captured via extension",
                "priority": BugReport.Priority.HIGH,
                "category": BugReport.Category.UI,
                "reason_context": "Modal clips off screen",
                "video_file": SimpleUploadedFile("ext.webm", VALID_WEBM_BYTES),
            },
            HTTP_X_API_KEY=raw_key,
            HTTP_X_FORWARDED_FOR="203.0.113.42",
        )
        self.assertEqual(res.status_code, 201)

        report = BugReport.objects.get(pk=res.json()["id"])
        self.assertEqual(report.reporter, self.user)
        self.assertEqual(report.priority, BugReport.Priority.HIGH)
        self.assertEqual(report.category, BugReport.Category.UI)
        self.assertTrue(
            BugActivity.objects.filter(
                report=report, action="Created bug report via Chrome Extension"
            ).exists()
        )

        key_obj.refresh_from_db()
        self.assertIsNotNone(key_obj.last_used_at)
        self.assertEqual(key_obj.last_used_ip, "203.0.113.42")

        # Write-only check: API key header does not authenticate dashboard reads
        dash_with_key = self.client.get(reverse("reports:dashboard"), HTTP_X_API_KEY=raw_key)
        self.assertEqual(dash_with_key.status_code, 302)
        self.assertIn("/login/", dash_with_key.url)

        # Expired key returns 401 with clear message
        UserAPIKey.objects.filter(pk=key_obj.pk).update(
            expires_at=timezone.now() - timedelta(minutes=5)
        )
        expired_res = self.client.post(
            self.upload_url,
            data={"title": "Expired", "video_file": SimpleUploadedFile("b.webm", VALID_WEBM_BYTES)},
            HTTP_X_API_KEY=raw_key,
        )
        self.assertEqual(expired_res.status_code, 401)
        self.assertIn("expired", expired_res.json()["error"].lower())

    @override_settings(UPLOAD_RATE_LIMIT_PER_HOUR=2)
    def test_upload_rate_limit_returns_429(self):
        _, raw_key = UserAPIKey.generate_for_user(self.user, name="RateTest")
        for idx in range(2):
            res = self.client.post(
                self.upload_url,
                data={
                    "title": f"Upload {idx}",
                    "video_file": SimpleUploadedFile("r.webm", VALID_WEBM_BYTES),
                },
                HTTP_X_API_KEY=raw_key,
            )
            self.assertEqual(res.status_code, 201)

        limited_res = self.client.post(
            self.upload_url,
            data={
                "title": "Upload 3",
                "video_file": SimpleUploadedFile("r.webm", VALID_WEBM_BYTES),
            },
            HTTP_X_API_KEY=raw_key,
        )
        self.assertEqual(limited_res.status_code, 429)


class NewBugAjaxAndBuilderTests(TestCase):
    """Verify AJAX JSON validation/success responses and structured builder markup on /new/."""

    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.media_override = override_settings(MEDIA_ROOT=self.temp_media)
        self.media_override.enable()
        self.user = get_user_model().objects.create_user(
            username="builderdev", password="StrongPassword123!"
        )

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_new_bug_page_renders_structured_builders_instead_of_raw_json_textareas(self):
        self.client.force_login(self.user)
        res = self.client.get(reverse("reports:new_report"))
        self.assertEqual(res.status_code, 200)
        html = res.content.decode("utf-8")
        self.assertIn("add-console-btn", html)
        self.assertIn("add-network-btn", html)
        self.assertIn("add-device-btn", html)
        self.assertIn("autofill-device-btn", html)
        self.assertNotIn("<textarea\n                id=\"id_console_logs\"", html)

    def test_ajax_submit_returns_structured_400_errors_and_201_success_json(self):
        self.client.force_login(self.user)
        new_url = reverse("reports:new_report")

        err_res = self.client.post(
            new_url,
            data={
                "title": "   ",
                "video_file": SimpleUploadedFile("rec.webm", VALID_WEBM_BYTES),
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(err_res.status_code, 400)
        err_body = err_res.json()
        self.assertFalse(err_body["ok"])
        self.assertIn("title", err_body["errors"])
        self.assertEqual(BugReport.objects.count(), 0)

        bad_url_res = self.client.post(
            new_url,
            data={
                "title": "Valid title",
                "page_url": "javascript:alert(1)",
                "video_file": SimpleUploadedFile("rec.webm", VALID_WEBM_BYTES),
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(bad_url_res.status_code, 400)
        self.assertIn("page_url", bad_url_res.json()["errors"])

        ok_res = self.client.post(
            new_url,
            data={
                "title": "AJAX created report",
                "page_url": "https://app.example.com/checkout",
                "video_file": SimpleUploadedFile("rec.webm", VALID_WEBM_BYTES),
                "console_logs": json.dumps(
                    [{"level": "error", "message": "Bearer ajax-secret"}]
                ),
                "network_logs": json.dumps(
                    [{"method": "POST", "url": "https://api.example.com/pay", "status": 500, "duration": 210}]
                ),
                "device_info": json.dumps({"browser": "Chrome 131", "password": "pw"}),
            },
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(ok_res.status_code, 201)
        ok_body = ok_res.json()
        self.assertTrue(ok_body["ok"])
        self.assertIn("/report/", ok_body["redirect_url"])

        report = BugReport.objects.get(title="AJAX created report")
        self.assertEqual(report.reporter, self.user)
        self.assertNotIn("ajax-secret", json.dumps(report.console_logs))
        self.assertEqual(report.device_info["password"], REDACTED_PLACEHOLDER)


class ProfileAndNavigationTests(TestCase):
    """Verify clean navbar dropdown structure, avatar validation, serving, and removal."""

    VALID_PNG_BYTES = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    VALID_JPEG_BYTES = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9"
    VALID_WEBP_BYTES = b"RIFF\x18\x00\x00\x00WEBPVP8 \x0c\x00\x00\x00\x00\x00\x00\x00"

    def setUp(self):
        self.temp_media = tempfile.mkdtemp()
        self.media_override = override_settings(MEDIA_ROOT=self.temp_media)
        self.media_override.enable()
        self.user = get_user_model().objects.create_user(
            username="baba", email="baba@example.com", password="StrongPassword123!"
        )

    def tearDown(self):
        self.media_override.disable()
        shutil.rmtree(self.temp_media, ignore_errors=True)

    def test_navbar_has_clean_links_initials_avatar_and_ordered_dropdown(self):
        self.client.force_login(self.user)
        res = self.client.get(reverse("reports:dashboard"))
        self.assertEqual(res.status_code, 200)
        html = res.content.decode("utf-8")

        # Clean left links without Profile & API Key or New Bug / Record
        self.assertIn(">All Bugs<", html)
        self.assertIn(">Analytics<", html)
        self.assertIn(">Add Bug<", html)
        self.assertNotIn("Profile &amp; API Key", html)
        self.assertNotIn("New Bug / Record", html)

        # Circular avatar initials button + ordered dropdown (Profile, Settings, divider, Logout)
        self.assertIn('id="user-menu-btn"', html)
        self.assertIn(">BA<", html)
        p_idx = html.index(">Profile<")
        s_idx = html.index(">Settings<")
        d_idx = html.index('class="user-menu-divider"')
        l_idx = html.index(">Logout<")
        self.assertTrue(p_idx < s_idx < d_idx < l_idx)
        # Ensure Logout is inside the dropdown POST form, not standalone in topbar-right outside menu
        self.assertIn(f'action="{reverse("logout")}"', html)

    def test_avatar_upload_validation_replacement_serving_and_removal(self):
        self.client.force_login(self.user)
        upload_url = reverse("reports:profile_avatar_upload")

        # Reject invalid extension
        bad_ext = self.client.post(
            upload_url,
            data={"avatar": SimpleUploadedFile("evil.svg", b"<svg></svg>", content_type="image/svg+xml")},
        )
        self.assertEqual(bad_ext.status_code, 400)
        self.assertIn("Unsupported image format", bad_ext.content.decode("utf-8"))

        # Reject spoofed magic bytes
        bad_magic = self.client.post(
            upload_url,
            data={"avatar": SimpleUploadedFile("fake.png", b"<script>alert(1)</script>", content_type="image/png")},
        )
        self.assertEqual(bad_magic.status_code, 400)
        self.assertIn("Invalid image file", bad_magic.content.decode("utf-8"))

        # Reject file > 2 MB
        oversized = self.client.post(
            upload_url,
            data={"avatar": SimpleUploadedFile("huge.png", self.VALID_PNG_BYTES + (b"\x00" * (2 * 1024 * 1024 + 10)))},
        )
        self.assertEqual(oversized.status_code, 400)
        self.assertIn("2 MB", oversized.content.decode("utf-8"))

        # Valid PNG upload
        ok_png = self.client.post(
            upload_url,
            data={"avatar": SimpleUploadedFile("../../my photo.png", self.VALID_PNG_BYTES, content_type="image/png")},
        )
        self.assertEqual(ok_png.status_code, 302)
        profile = UserProfile.objects.get(user=self.user)
        first_path = profile.avatar.path
        self.assertTrue(profile.avatar.name.startswith("avatars/"))
        self.assertNotIn("my photo", profile.avatar.name)
        self.assertTrue(os.path.exists(first_path))

        # Protected avatar endpoint serves PNG bytes cleanly
        avatar_res = self.client.get(reverse("reports:user_avatar", args=[self.user.id]))
        self.assertEqual(avatar_res.status_code, 200)
        self.assertEqual(avatar_res["Content-Type"], "image/png")
        self.assertEqual(avatar_res["X-Content-Type-Options"], "nosniff")
        avatar_res.close()

        # Navbar now renders avatar <img> instead of initials
        dash_html = self.client.get(reverse("reports:dashboard")).content.decode("utf-8")
        self.assertIn(reverse("reports:user_avatar", args=[self.user.id]), dash_html)

        # Replacing with WebP deletes old PNG file from disk
        ok_webp = self.client.post(
            upload_url,
            data={"avatar": SimpleUploadedFile("photo.webp", self.VALID_WEBP_BYTES, content_type="image/webp")},
        )
        self.assertEqual(ok_webp.status_code, 302)
        profile.refresh_from_db()
        second_path = profile.avatar.path
        self.assertFalse(os.path.exists(first_path))
        self.assertTrue(os.path.exists(second_path))
        self.assertTrue(profile.avatar.name.endswith(".webp"))

        # Removing photo deletes file from disk
        rem_res = self.client.post(reverse("reports:profile_avatar_remove"))
        self.assertEqual(rem_res.status_code, 302)
        profile.refresh_from_db()
        self.assertFalse(bool(profile.avatar))
        self.assertFalse(os.path.exists(second_path))

    def test_settings_page_uses_clean_tabbed_interface(self):
        self.client.force_login(self.user)
        res = self.client.get(reverse("reports:api_key_settings"))
        self.assertEqual(res.status_code, 200)
        html = res.content.decode("utf-8")

        self.assertIn("<h1>Settings</h1>", html)
        self.assertIn("<title>Settings | gbug</title>", html)
        self.assertIn("gbug-logo.png", html)
        self.assertIn("favicon.png", html)
        self.assertIn("apple-touch-icon.png", html)
        self.assertNotIn("BugVault", html)
        self.assertIn('role="tablist"', html)
        self.assertIn('data-settings-tab="settings-tab-api-key"', html)
        self.assertIn('data-settings-tab="settings-tab-extension"', html)
        self.assertIn("enhbmapedofhcikfblfofbeglicmiahe", html)
        self.assertNotIn("OFFICIAL_GBUG_EXTENSION_ID", html)
        self.assertNotIn("Write-Only (/api/upload/)", html)
        self.assertNotIn("Settings &amp; API Key", html)

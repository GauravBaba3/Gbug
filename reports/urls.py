"""URL routing for the reports app and upload API."""

from django.urls import path

from reports import api, views

app_name = "reports"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("analytics/", views.analytics, name="analytics"),
    path("new/", views.create_bug_report, name="new_report"),
    path("upload-test/", views.create_bug_report, name="upload_test"),
    path("profile/", views.profile_view, name="profile"),
    path("profile/avatar/", views.profile_avatar_upload, name="profile_avatar_upload"),
    path("profile/avatar/remove/", views.profile_avatar_remove, name="profile_avatar_remove"),
    path("profile/avatar/<int:user_id>/", views.user_avatar, name="user_avatar"),
    path("settings/api-key/", views.api_key_settings, name="api_key_settings"),
    path("settings/api-key/generate/", views.api_key_generate, name="api_key_generate"),
    path("settings/api-key/rename/", views.api_key_rename, name="api_key_rename"),
    path("settings/api-key/regenerate/", views.api_key_regenerate, name="api_key_regenerate"),
    path("settings/api-key/revoke/", views.api_key_revoke, name="api_key_revoke"),
    path("report/<uuid:report_id>/", views.report_detail, name="report_detail"),
    path("report/<uuid:report_id>/triage/", views.report_triage, name="report_triage"),
    path("report/<uuid:report_id>/comment/", views.report_comment, name="report_comment"),
    path("report/<uuid:report_id>/video/", views.report_video, name="report_video"),
    path("report/<uuid:report_id>/delete/", views.report_delete, name="report_delete"),
    path("api/assignees/", api.api_assignees, name="api_assignees"),
    path("api/upload/", api.api_upload, name="api_upload"),
]

"""Root URL configuration for the Bug Report & Session Recorder project."""

from django.conf import settings
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import include, path, re_path
from django.views.static import serve

from reports import views as report_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path(
        "login/",
        report_views.GbugLoginView.as_view(),
        name="login",
    ),
    path("signup/", report_views.signup, name="signup"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("", include("reports.urls")),
]

# Serve collected static files when running standalone without a reverse proxy (DEBUG=False).
# In production behind Caddy/Nginx, the reverse proxy should serve /static/ directly.
if not settings.DEBUG:
    urlpatterns += [
        re_path(
            r"^static/(?P<path>.*)$",
            serve,
            {"document_root": settings.STATIC_ROOT},
        ),
    ]

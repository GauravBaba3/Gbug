"""Template context processor exposing safe navbar avatar URL and user initials."""

import os

from django.urls import reverse

from reports.models import UserProfile


def user_profile_nav(request) -> dict:
    """Provide protected avatar URL and initials for authenticated users."""
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {"nav_avatar_url": None, "nav_user_initials": ""}

    first = (getattr(user, "first_name", "") or "").strip()
    last = (getattr(user, "last_name", "") or "").strip()
    if first and last:
        initials = (first[0] + last[0]).upper()
    else:
        initials = (user.username[:2] or "U").upper()

    avatar_name = (
        UserProfile.objects.filter(user=user)
        .values_list("avatar", flat=True)
        .first()
    )
    avatar_url = None
    if avatar_name:
        version = os.path.splitext(os.path.basename(avatar_name))[0][:8]
        avatar_url = f"{reverse('reports:user_avatar', args=[user.id])}?v={version}"

    return {
        "nav_avatar_url": avatar_url,
        "nav_user_initials": initials,
    }

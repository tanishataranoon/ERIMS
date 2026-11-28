from django import template
from django.utils.html import format_html

from accounts import roles

register = template.Library()

ROLE_TONES = {
    roles.ADMIN: "ink",
    roles.MANAGER: "tarp",
    roles.COORDINATOR: "signal",
    roles.LOGISTICS: "river",
    roles.PROCUREMENT: "clay",
    roles.ANALYST: "slate",
    roles.COMMUNITY: "mist",
}


@register.inclusion_tag("partials/avatar.html")
def avatar(user, size=40, extra_class=""):
    profile = getattr(user, "profile", None) if user is not None else None
    url = None
    if profile is not None and profile.avatar_id and not getattr(user, "is_deleted", False):
        url = f"/files/{profile.avatar_id}/"
    return {
        "url": url,
        "initials": user.initials if user is not None else "?",
        "name": user.public_name if user is not None else "Deleted user",
        "size": size,
        "font": max(11, int(size * 0.38)),
        "tone": (user.pk % 6) if user is not None and user.pk else 0,
        "extra_class": extra_class,
    }


@register.simple_tag
def role_badge(user_or_role):
    role = user_or_role if isinstance(user_or_role, str) else roles.get_role(user_or_role) or getattr(
        user_or_role, "role", None)
    if not role:
        return ""
    return format_html('<span class="role-badge tone-{}">{}</span>', ROLE_TONES.get(role, "mist"),
                       roles.role_label(role))


@register.filter
def display_name(user):
    return user.public_name if user is not None else "Deleted user"


@register.filter
def get_item(mapping, key):
    try:
        return mapping.get(key)
    except AttributeError:
        return None


@register.simple_tag(takes_context=True)
def active(context, *url_names):
    """'is-active' when the current page's URL name is one of url_names (used by the sidebar)."""
    match = getattr(context.get("request"), "resolver_match", None)
    return "is-active" if match and match.url_name in url_names else ""

from django.conf import settings


def site(request):
    """Site name, plus unread notifications for the bell in the top bar."""
    context = {"site_name": getattr(settings, "SITE_NAME", "ERIMS")}
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        notes = user.notifications.all()
        context["unread_count"] = notes.filter(is_read=False).count()
        context["recent_notifications"] = notes.select_related("actor")[:6]
    return context

"""Small helper so every app creates notifications the same way."""
from .models import Notification


def notify(recipients, *, verb, message, url="", actor=None):
    """Send one notification to each recipient (skipping the actor and inactive users)."""
    if recipients is None:
        return 0
    if not hasattr(recipients, "__iter__"):
        recipients = [recipients]
    seen, rows = set(), []
    for user in recipients:
        if user is None or user.pk in seen or not user.is_active:
            continue
        if actor is not None and user.pk == actor.pk:
            continue
        seen.add(user.pk)
        rows.append(Notification(recipient=user, actor=actor, verb=verb, message=message[:255], url=url))
    Notification.objects.bulk_create(rows)
    return len(rows)

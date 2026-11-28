from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import ActivityLog, Profile, User
from .services import log


@receiver(post_save, sender=User)
def create_profile(sender, instance, created, raw=False, **kwargs):
    if created and not raw:
        Profile.objects.get_or_create(user=instance)


@receiver(user_logged_in)
def on_login(sender, request, user, **kwargs):
    log(user, ActivityLog.Action.SIGN_IN, request=request)


@receiver(user_logged_out)
def on_logout(sender, request, user, **kwargs):
    if user is not None:
        log(user, ActivityLog.Action.SIGN_OUT, request=request)


@receiver(user_login_failed)
def on_login_failed(sender, credentials, request=None, **kwargs):
    username = (credentials or {}).get("username", "")[:60]
    user = User.objects.filter(username__iexact=username).first() if username else None
    log(user, ActivityLog.Action.SIGN_IN_FAILED, f"username tried: {username}", request=request)

"""
Account operations. Views call these so the rules (and the activity log) live in one place.
"""
from django.contrib.auth.models import Group
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from core.models import Notification
from core.notify import notify

from . import roles
from .models import ActivityLog, InviteCode, Profile, RoleRequest, User

A = ActivityLog.Action


def client_ip(request):
    if request is None:
        return None
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    ip = forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR")
    return ip or None


def log(user, action, detail="", *, request=None, target_user=None):
    return ActivityLog.objects.create(
        user=user if (user is not None and user.pk) else None,
        action=action,
        detail=detail[:255],
        target_user=target_user,
        ip_address=client_ip(request),
    )


def admins():
    return User.objects.filter(is_active=True).filter(role=roles.ADMIN) | User.objects.filter(
        is_active=True, is_superuser=True
    )


def set_role(user, role, *, by=None, request=None, reason=""):
    """Change a user's role and keep Django groups / is_staff in step with it."""
    old = user.role
    user.role = role
    user.is_staff = role == roles.ADMIN or user.is_superuser
    user.save(update_fields=["role", "is_staff"])
    group_name = roles.GROUP_NAMES.get(role)
    groups = list(Group.objects.filter(name=group_name)) if group_name else []
    user.groups.set(groups)
    if by is not None and old != role:
        detail = f"{roles.role_label(old)} → {roles.role_label(role)}"
        if reason:
            detail += f" ({reason})"
        log(by, A.ROLE_CHANGED, detail, request=request, target_user=user)
    return user


def find_invite(code, role=None):
    """Return a usable invite (locked for update) or None."""
    code = (code or "").strip().upper()
    if not code:
        return None
    invite = InviteCode.objects.select_for_update().filter(code=code).first()
    if invite is None or not invite.is_usable:
        return None
    if role is not None and invite.role != role:
        return None
    return invite


@transaction.atomic
def submit_role_request(user, *, role, details, document=None, invite_code="", request=None):
    """
    Record a request for a staff role. With a valid invite code it is approved at once;
    otherwise it waits for an admin and the user stays a Community member.
    """
    RoleRequest.objects.filter(user=user, status=RoleRequest.Status.PENDING).update(
        status=RoleRequest.Status.WITHDRAWN
    )
    invite = find_invite(invite_code, role)
    req = RoleRequest.objects.create(user=user, role=role, document=document, invite_code=invite, **details)
    log(user, A.ROLE_REQUESTED, roles.role_label(role), request=request)

    # Copy the verified work details to the profile so others can see them.
    profile = user.profile
    profile.organization = details.get("organization", "") or profile.organization
    profile.designation = details.get("designation", "") or profile.designation
    profile.staff_id = details.get("staff_id", "") or profile.staff_id
    profile.region = details.get("region", "") or profile.region
    if details.get("assigned_location"):
        profile.assigned_location = details["assigned_location"]
    profile.save()

    if invite is not None:
        invite.used_by = user
        invite.used_at = timezone.now()
        invite.save(update_fields=["used_by", "used_at"])
        _approve(req, reviewer=invite.created_by, note=f"Approved with invite code {invite.code}", request=request)
    else:
        notify(
            admins(),
            verb=Notification.Verb.ROLE_PENDING,
            message=f"{user.username} asked for the {roles.role_label(role)} role.",
            url=reverse("access_request_detail", args=[req.pk]),
            actor=user,
        )
    return req


def _approve(req, *, reviewer, note="", request=None):
    req.status = RoleRequest.Status.APPROVED
    req.reviewed_by = reviewer
    req.reviewed_at = timezone.now()
    req.review_note = note
    req.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_note"])
    set_role(req.user, req.role)
    log(reviewer, A.ROLE_APPROVED, f"{req.user.username}: {req.get_role_display()}", request=request,
        target_user=req.user)
    notify(
        req.user,
        verb=Notification.Verb.ROLE_APPROVED,
        message=f"You now have the {req.get_role_display()} role.",
        url=reverse("dashboard"),
        actor=reviewer,
    )


@transaction.atomic
def review_role_request(req, *, approve, reviewer, note="", request=None):
    req = RoleRequest.objects.select_for_update().get(pk=req.pk)
    if req.status != RoleRequest.Status.PENDING:
        raise ValueError("This request has already been reviewed.")
    if approve:
        _approve(req, reviewer=reviewer, note=note, request=request)
    else:
        req.status = RoleRequest.Status.REJECTED
        req.reviewed_by = reviewer
        req.reviewed_at = timezone.now()
        req.review_note = note
        req.save(update_fields=["status", "reviewed_by", "reviewed_at", "review_note"])
        log(reviewer, A.ROLE_REJECTED, f"{req.user.username}: {req.get_role_display()}", request=request,
            target_user=req.user)
        notify(
            req.user,
            verb=Notification.Verb.ROLE_REJECTED,
            message=f"Your {req.get_role_display()} request was declined." + (f" Note: {note}" if note else ""),
            url=reverse("profile_detail", args=[req.user.username]),
            actor=reviewer,
        )
    return req


@transaction.atomic
def delete_account(user, *, request=None):
    """
    Anonymise instead of deleting rows: stock transactions, comments and posts keep
    pointing at this user, so the audit trail stays complete. The username stays
    reserved so nobody can later sign up under the same name.
    """
    from blog.models import Bookmark, Post  # local import avoids a circular import

    log(user, A.ACCOUNT_DELETED, request=request)
    profile, _ = Profile.objects.get_or_create(user=user)
    if profile.avatar_id:
        profile.avatar.delete()
    for field in ("display_name", "bio", "phone", "organization", "designation", "staff_id", "region"):
        setattr(profile, field, "")
    profile.assigned_location = None
    profile.avatar = None
    profile.save()

    RoleRequest.objects.filter(user=user, status=RoleRequest.Status.PENDING).update(
        status=RoleRequest.Status.WITHDRAWN
    )
    Bookmark.objects.filter(user=user).delete()
    Post.objects.filter(author=user).exclude(status=Post.Status.PUBLISHED).delete()
    user.notifications.all().delete()

    user.first_name = user.last_name = user.email = ""
    user.set_unusable_password()
    user.is_active = False
    user.is_staff = False
    user.role = roles.COMMUNITY
    user.deleted_at = timezone.now()
    user.save()
    user.groups.clear()

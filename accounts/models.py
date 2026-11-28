"""
People, their profiles and how they got their role.

* User         - Django's user plus a role. The username is permanent and unique
                 regardless of letter case (a PostgreSQL trigger blocks any change).
* Profile      - public-facing details and the profile picture (one per user).
* RoleRequest  - a request for a staff role with the work details used to verify it.
* InviteCode   - single-use code created by an admin; a valid code approves a role at once.
* ActivityLog  - sign-ins, profile changes, approvals, exports (the account audit trail).
"""
import secrets

from django.conf import settings
from django.contrib.auth.models import AbstractUser, UserManager
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.urls import reverse
from django.utils import timezone

from . import roles


class ERIMSUserManager(UserManager):
    def get_by_natural_key(self, username):
        # Sign-in is case-insensitive, matching the case-insensitive unique rule.
        return self.get(username__iexact=username)


class User(AbstractUser):
    role = models.CharField(max_length=12, choices=roles.CHOICES, default=roles.COMMUNITY)
    deleted_at = models.DateTimeField(
        null=True, blank=True, help_text="Set when the person deletes their account (data is anonymised)."
    )

    objects = ERIMSUserManager()

    class Meta:
        ordering = ["username"]
        constraints = [
            models.UniqueConstraint(Lower("username"), name="username_unique_ignoring_case"),
            models.UniqueConstraint(
                Lower("email"), condition=~Q(email=""), name="email_unique_ignoring_case"
            ),
        ]

    def __str__(self):
        return self.username

    @property
    def effective_role(self):
        return roles.get_role(self)

    @property
    def role_label(self):
        return roles.role_label(self.effective_role or self.role)

    @property
    def is_deleted(self):
        return self.deleted_at is not None

    @property
    def is_staff_member(self):
        return self.effective_role in roles.STAFF_ROLES

    @property
    def public_name(self):
        if self.is_deleted:
            return "Deleted user"
        profile = getattr(self, "profile", None)
        if profile and profile.display_name:
            return profile.display_name
        return self.get_full_name() or self.username

    @property
    def initials(self):
        if self.is_deleted:
            return "?"
        parts = self.public_name.split()
        return "".join(p[0] for p in parts[:2]).upper() or self.username[:1].upper()

    def get_absolute_url(self):
        return reverse("profile_detail", args=[self.username])


class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="profile")
    display_name = models.CharField(max_length=80, blank=True)
    bio = models.TextField(max_length=600, blank=True)
    phone = models.CharField(max_length=30, blank=True)
    organization = models.CharField(max_length=120, blank=True)
    designation = models.CharField(max_length=80, blank=True)
    staff_id = models.CharField(max_length=40, blank=True)
    assigned_location = models.ForeignKey(
        "inventory.Location", on_delete=models.SET_NULL, null=True, blank=True, related_name="staff_profiles"
    )
    region = models.CharField(max_length=80, blank=True, help_text="District or region of responsibility")
    avatar = models.ForeignKey(
        "core.StoredFile", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Profile of {self.user.username}"


def generate_invite_code():
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I
    raw = "".join(secrets.choice(alphabet) for _ in range(8))
    return f"{raw[:4]}-{raw[4:]}"


class InviteCode(models.Model):
    code = models.CharField(max_length=12, unique=True, default=generate_invite_code)
    role = models.CharField(max_length=12, choices=[(r, roles.LABELS[r]) for r in roles.SIGNUP_STAFF_ROLES])
    note = models.CharField(max_length=150, blank=True, help_text="Who is this for?")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="invites_created"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_by = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="invite_used"
    )
    used_at = models.DateTimeField(null=True, blank=True)
    is_revoked = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.code} ({self.get_role_display()})"

    @property
    def status(self):
        if self.used_by_id or self.used_at:
            return "Used"
        if self.is_revoked:
            return "Revoked"
        if self.expires_at <= timezone.now():
            return "Expired"
        return "Active"

    @property
    def is_usable(self):
        return self.status == "Active"


class RoleRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Waiting for review"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Declined"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="role_requests")
    role = models.CharField(max_length=12, choices=[(r, roles.LABELS[r]) for r in roles.SIGNUP_STAFF_ROLES])
    # Work details used to verify the request (not personal data).
    organization = models.CharField(max_length=120)
    designation = models.CharField(max_length=80, blank=True)
    staff_id = models.CharField(max_length=40, blank=True)
    assigned_location = models.ForeignKey(
        "inventory.Location", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    region = models.CharField(max_length=80, blank=True)
    supervisor_name = models.CharField(max_length=80, blank=True)
    supervisor_contact = models.CharField(max_length=80, blank=True)
    authority_reference = models.CharField(max_length=80, blank=True)
    fleet_reference = models.CharField(max_length=80, blank=True)
    purpose = models.TextField(max_length=600, blank=True)
    document = models.ForeignKey(
        "core.StoredFile", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    invite_code = models.ForeignKey(InviteCode, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")

    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="reviews_done"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["user"], condition=Q(status="PENDING"), name="one_pending_role_request_per_user"
            ),
        ]

    def __str__(self):
        return f"{self.user} → {self.get_role_display()} ({self.get_status_display()})"


class ActivityLog(models.Model):
    class Action(models.TextChoices):
        SIGN_UP = "SIGN_UP", "Signed up"
        SIGN_IN = "SIGN_IN", "Signed in"
        SIGN_OUT = "SIGN_OUT", "Signed out"
        SIGN_IN_FAILED = "SIGN_IN_FAILED", "Failed sign-in"
        PROFILE_UPDATED = "PROFILE_UPDATED", "Updated profile"
        PASSWORD_CHANGED = "PASSWORD_CHANGED", "Changed password"
        ROLE_REQUESTED = "ROLE_REQUESTED", "Requested a role"
        ROLE_APPROVED = "ROLE_APPROVED", "Role approved"
        ROLE_REJECTED = "ROLE_REJECTED", "Role request declined"
        ROLE_CHANGED = "ROLE_CHANGED", "Role changed by admin"
        INVITE_CREATED = "INVITE_CREATED", "Created invite code"
        INVITE_REVOKED = "INVITE_REVOKED", "Revoked invite code"
        ACCOUNT_DEACTIVATED = "ACCOUNT_DEACTIVATED", "Account deactivated"
        ACCOUNT_REACTIVATED = "ACCOUNT_REACTIVATED", "Account reactivated"
        ACCOUNT_DELETED = "ACCOUNT_DELETED", "Deleted account"
        EXPORT = "EXPORT", "Exported data"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="activity"
    )
    action = models.CharField(max_length=20, choices=Action.choices)
    detail = models.CharField(max_length=255, blank=True)
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["user", "-created_at"]), models.Index(fields=["action"])]

    def __str__(self):
        return f"{self.user} {self.get_action_display()}"

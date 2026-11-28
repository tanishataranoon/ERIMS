"""
Shared tables used by several apps:

* StoredFile   - uploaded images and documents, kept inside PostgreSQL (bytea) so they
                 survive redeploys on hosts with a temporary disk (e.g. Render free tier).
* Notification - "someone replied to you", "your access request was approved", ...
* Milestone    - achievements shown on the public home page (edited in Django Admin).
"""
import uuid

from django.conf import settings
from django.db import models
from django.urls import reverse


class StoredFile(models.Model):
    class Kind(models.TextChoices):
        AVATAR = "AVATAR", "Profile picture"
        COVER = "COVER", "Blog cover image"
        DOCUMENT = "DOCUMENT", "Verification document"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    data = models.BinaryField()
    content_type = models.CharField(max_length=60)
    filename = models.CharField(max_length=150, blank=True)
    size = models.PositiveIntegerField(help_text="Bytes")
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    is_public = models.BooleanField(
        default=True, help_text="Private files (documents) are shown only to their owner and admins."
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="files"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.CheckConstraint(condition=models.Q(size__gt=0), name="stored_file_not_empty")]

    def __str__(self):
        return f"{self.get_kind_display()} ({self.filename or self.id})"

    @property
    def url(self):
        return reverse("stored_file", args=[self.id])

    @property
    def is_image(self):
        return self.content_type.startswith("image/")


class Notification(models.Model):
    class Verb(models.TextChoices):
        COMMENT = "COMMENT", "New comment"
        REPLY = "REPLY", "New reply"
        POST_PENDING = "POST_PENDING", "Post waiting for review"
        POST_APPROVED = "POST_APPROVED", "Post published"
        POST_REJECTED = "POST_REJECTED", "Post returned"
        ROLE_PENDING = "ROLE_PENDING", "Access request waiting"
        ROLE_APPROVED = "ROLE_APPROVED", "Access approved"
        ROLE_REJECTED = "ROLE_REJECTED", "Access declined"
        PROCUREMENT = "PROCUREMENT", "Procurement update"

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    verb = models.CharField(max_length=15, choices=Verb.choices)
    message = models.CharField(max_length=255)
    url = models.CharField(max_length=255, blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["recipient", "is_read"])]

    def __str__(self):
        return f"To {self.recipient}: {self.message}"


class Milestone(models.Model):
    """An achievement shown on the public home page."""

    title = models.CharField(max_length=120)
    description = models.CharField(max_length=255)
    date = models.DateField()
    is_published = models.BooleanField(default=True)

    class Meta:
        ordering = ["-date"]

    def __str__(self):
        return self.title

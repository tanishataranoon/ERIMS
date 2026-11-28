from django.contrib import admin

from .models import Milestone, Notification, StoredFile


@admin.register(Milestone)
class MilestoneAdmin(admin.ModelAdmin):
    list_display = ("date", "title", "is_published")
    list_editable = ("is_published",)


@admin.register(StoredFile)
class StoredFileAdmin(admin.ModelAdmin):
    list_display = ("id", "kind", "filename", "content_type", "size", "is_public", "uploaded_by", "created_at")
    list_filter = ("kind", "is_public")
    exclude = ("data",)
    readonly_fields = ("kind", "filename", "content_type", "size", "width", "height", "uploaded_by")

    def has_add_permission(self, request):
        return False


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("created_at", "recipient", "verb", "message", "is_read")
    list_filter = ("verb", "is_read")
    raw_id_fields = ("recipient", "actor")

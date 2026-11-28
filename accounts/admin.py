from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import ActivityLog, InviteCode, Profile, RoleRequest, User


class ProfileInline(admin.StackedInline):
    model = Profile
    can_delete = False
    autocomplete_fields = ("assigned_location",)
    exclude = ("avatar",)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    inlines = [ProfileInline]
    list_display = ("username", "email", "role", "is_active", "is_superuser", "date_joined", "deleted_at")
    list_filter = ("role", "is_active", "is_superuser")
    fieldsets = BaseUserAdmin.fieldsets + (("ERIMS", {"fields": ("role", "deleted_at")}),)

    def get_readonly_fields(self, request, obj=None):
        # Usernames are permanent (a database trigger enforces this too).
        return ("username",) if obj else ()


@admin.register(RoleRequest)
class RoleRequestAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "organization", "status", "created_at", "reviewed_by")
    list_filter = ("status", "role")
    search_fields = ("user__username", "organization", "staff_id")
    raw_id_fields = ("user", "reviewed_by", "document", "invite_code")


@admin.register(InviteCode)
class InviteCodeAdmin(admin.ModelAdmin):
    list_display = ("code", "role", "note", "created_by", "expires_at", "used_by", "is_revoked")
    list_filter = ("role", "is_revoked")
    search_fields = ("code", "note")
    raw_id_fields = ("created_by", "used_by")


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "action", "detail", "target_user", "ip_address")
    list_filter = ("action",)
    search_fields = ("user__username", "detail")
    date_hierarchy = "created_at"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

from django.contrib import admin

from .models import ProcurementRequest


@admin.register(ProcurementRequest)
class ProcurementRequestAdmin(admin.ModelAdmin):
    list_display = ("reference", "supply", "quantity", "deliver_to", "emergency_event", "status", "priority",
                    "created_at")
    list_filter = ("status", "priority")
    raw_id_fields = ("created_by", "handled_by", "received_by")

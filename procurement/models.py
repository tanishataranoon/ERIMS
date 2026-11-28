"""
Procurement: buying what transfers cannot cover.

A request is usually raised from an emergency's readiness check ("still missing"),
ordered by a Procurement Officer and finally received into stock by an Inventory
Manager, which writes a normal RECEIVED stock transaction.

    OPEN → ORDERED → RECEIVED
       ↘ CANCELLED ↙
"""
from django.conf import settings
from django.db import models
from django.db.models import Q


class ProcurementRequest(models.Model):
    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        ORDERED = "ORDERED", "Ordered"
        RECEIVED = "RECEIVED", "Received"
        CANCELLED = "CANCELLED", "Cancelled"

    class Priority(models.IntegerChoices):
        HIGH = 1, "High"
        MEDIUM = 2, "Medium"
        LOW = 3, "Low"

    supply = models.ForeignKey("inventory.Supply", on_delete=models.PROTECT, related_name="procurement_requests")
    quantity = models.PositiveIntegerField()
    deliver_to = models.ForeignKey("inventory.Location", on_delete=models.PROTECT, related_name="procurement_requests")
    emergency_event = models.ForeignKey(
        "emergencies.EmergencyEvent", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="procurement_requests",
    )
    priority = models.PositiveSmallIntegerField(choices=Priority.choices, default=Priority.MEDIUM)
    needed_by = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    notes = models.TextField(blank=True)

    supplier = models.CharField(max_length=120, blank=True)
    expected_date = models.DateField(null=True, blank=True)
    received_quantity = models.PositiveIntegerField(null=True, blank=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="procurement_raised"
    )
    handled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="procurement_handled"
    )
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="procurement_received"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    ordered_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["status", "priority", "-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="procurement_quantity_positive"),
            # One live request per supply per emergency, so the button can't create duplicates.
            models.UniqueConstraint(
                fields=["emergency_event", "supply"],
                condition=Q(status__in=["OPEN", "ORDERED"]) & Q(emergency_event__isnull=False),
                name="one_open_procurement_per_event_supply",
            ),
        ]

    def __str__(self):
        return f"{self.reference}: {self.quantity} × {self.supply.name}"

    @property
    def reference(self):
        return f"PR-{self.pk:04d}" if self.pk else "PR-new"

    @property
    def is_open(self):
        return self.status in (self.Status.OPEN, self.Status.ORDERED)

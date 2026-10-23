"""Alert queries shared by the alerts page and the dashboard."""
from django.conf import settings
from django.db.models import Sum

from .models import Location, StockBatch, Supply


def expiry_warning_days():
    return getattr(settings, "EXPIRY_WARNING_DAYS", 30)


def low_stock_rows():
    """Every (location, supply) whose usable stock is below the supply's reorder level."""
    totals = {
        (row["location_id"], row["supply_id"]): row["total"]
        for row in StockBatch.objects.usable()
        .order_by()
        .values("location_id", "supply_id")
        .annotate(total=Sum("quantity"))
    }
    supplies = list(Supply.objects.filter(is_active=True, reorder_level__gt=0))
    rows = []
    for location in Location.objects.filter(is_active=True):
        for supply in supplies:
            have = totals.get((location.id, supply.id), 0)
            if have < supply.reorder_level:
                rows.append(
                    {
                        "location": location,
                        "supply": supply,
                        "quantity": have,
                        "reorder_level": supply.reorder_level,
                        "deficit": supply.reorder_level - have,
                    }
                )
    rows.sort(key=lambda r: (-r["deficit"], r["supply"].name, r["location"].name))
    return rows


def expiring_batches(days=None):
    days = expiry_warning_days() if days is None else days
    return (
        StockBatch.objects.expiring_within(days)
        .select_related("supply", "location")
        .order_by("expiry_date", "supply__name")
    )


def expired_batches():
    return StockBatch.objects.expired().select_related("supply", "location").order_by("expiry_date")

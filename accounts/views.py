from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from emergencies import readiness
from emergencies.models import EmergencyEvent
from inventory import alerts
from inventory.models import Location, StockBatch, StockTransaction, Supply


@login_required
def home(request):
    """Dashboard: key numbers, alerts, active emergencies and recent movements."""
    active_events = EmergencyEvent.objects.filter(status=EmergencyEvent.Status.ACTIVE).select_related(
        "response_location"
    )
    reports = [readiness.evaluate(event) for event in active_events]
    context = {
        "location_count": Location.objects.filter(is_active=True).count(),
        "supply_count": Supply.objects.filter(is_active=True).count(),
        "batch_count": StockBatch.objects.in_stock().count(),
        "low_stock_count": len(alerts.low_stock_rows()),
        "expiring_count": alerts.expiring_batches().count(),
        "expired_count": alerts.expired_batches().count(),
        "warning_days": alerts.expiry_warning_days(),
        "reports": reports,
        "chart_report": reports[0] if reports else None,
        "chart_data": reports[0].chart_data() if reports else None,
        "recent_transactions": StockTransaction.objects.select_related(
            "supply", "from_location", "to_location", "performed_by"
        )[:8],
    }
    return render(request, "home.html", context)

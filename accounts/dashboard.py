"""The signed-in home page. Every role sees the shared numbers plus panels for their own work."""
from collections import Counter
from datetime import timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.db.models.functions import TruncDate
from django.shortcuts import render
from django.utils import timezone

from blog.models import Bookmark, Comment, Post
from emergencies import readiness
from emergencies.models import EmergencyEvent
from inventory import alerts
from inventory.models import Location, StockBatch, StockTransaction, Supply
from procurement.models import ProcurementRequest

from . import roles
from .models import RoleRequest, User

T = StockTransaction.Type


def stock_health():
    """Each (location, supply) pair counted as healthy, low or empty. Unit-free, so one chart fits all."""
    locations = Location.objects.filter(is_active=True).count()
    tracked = Supply.objects.filter(is_active=True, reorder_level__gt=0).count()
    low_rows = alerts.low_stock_rows()
    empty = sum(1 for r in low_rows if r["quantity"] == 0)
    low = len(low_rows) - empty
    healthy = max(locations * tracked - len(low_rows), 0)
    return {"labels": ["Above reorder level", "Below reorder level", "None in stock"], "values": [healthy, low, empty]}


def expiry_profile():
    today = timezone.localdate()
    buckets = Counter()
    for expiry in StockBatch.objects.usable().values_list("expiry_date", flat=True):
        if expiry is None:
            buckets["No expiry"] += 1
            continue
        days = (expiry - today).days
        if days <= 7:
            buckets["0–7 days"] += 1
        elif days <= 30:
            buckets["8–30 days"] += 1
        elif days <= 90:
            buckets["31–90 days"] += 1
        else:
            buckets["Over 90 days"] += 1
    labels = ["0–7 days", "8–30 days", "31–90 days", "Over 90 days", "No expiry"]
    return {"labels": labels, "values": [buckets[label] for label in labels]}


def movement_series(days=30, user=None):
    """Stock movements per day for the last `days` days, in three groups."""
    start = timezone.localdate() - timedelta(days=days - 1)
    qs = StockTransaction.objects.filter(created_at__date__gte=start)
    if user is not None:
        qs = qs.filter(performed_by=user)
    rows = qs.annotate(day=TruncDate("created_at")).values("day", "transaction_type").annotate(n=Count("id"))
    groups = {"In": {T.RECEIVED}, "Moved": {T.TRANSFERRED}, "Out": {T.DISPATCHED, T.DAMAGED, T.EXPIRED},
              "Adjusted": {T.ADJUSTED}}
    dates = [start + timedelta(days=i) for i in range(days)]
    series = {name: dict.fromkeys(dates, 0) for name in groups}
    for row in rows:
        for name, types in groups.items():
            if row["transaction_type"] in types and row["day"] in series[name]:
                series[name][row["day"]] += row["n"]
    return {
        "labels": [d.strftime("%d %b") for d in dates],
        "series": {name: list(values.values()) for name, values in series.items()},
    }


@login_required
def dashboard(request):
    user = request.user
    role = roles.get_role(user)
    context = {"role": role, "R": {code: code for code, _ in roles.CHOICES}}

    if role == roles.COMMUNITY or role is None:
        context.update({
            "pending_request": user.role_requests.filter(status=RoleRequest.Status.PENDING).first(),
            "my_comments": Comment.objects.filter(author=user, is_removed=False).select_related("post")[:6],
            "bookmarks": Bookmark.objects.filter(user=user).select_related("post", "post__category")[:6],
            "latest_posts": Post.objects.filter(status=Post.Status.PUBLISHED).select_related("author", "category",
                                                                                              "cover")[:4],
        })
        return render(request, "dashboard/community.html", context)

    events = EmergencyEvent.objects.exclude(status=EmergencyEvent.Status.CLOSED).select_related("response_location")
    reports = [readiness.evaluate(event) for event in events]
    active_reports = [r for r in reports if r.event.status == EmergencyEvent.Status.ACTIVE]
    chart_report = active_reports[0] if active_reports else (reports[0] if reports else None)

    context.update({
        "location_count": Location.objects.filter(is_active=True).count(),
        "supply_count": Supply.objects.filter(is_active=True).count(),
        "low_stock_count": len(alerts.low_stock_rows()),
        "expiring_count": alerts.expiring_batches().count(),
        "expired_count": alerts.expired_batches().count(),
        "warning_days": alerts.expiry_warning_days(),
        "reports": reports,
        "chart_report": chart_report,
        "chart_data": chart_report.chart_data() if chart_report else None,
        "open_procurement": ProcurementRequest.objects.filter(
            status__in=[ProcurementRequest.Status.OPEN, ProcurementRequest.Status.ORDERED]).count(),
        "recent_transactions": StockTransaction.objects.select_related(
            "supply", "from_location", "to_location", "performed_by")[:8],
    })

    if role in (roles.ADMIN, roles.MANAGER, roles.ANALYST):
        context["health"] = stock_health()
        context["expiry"] = expiry_profile()
        context["low_rows"] = alerts.low_stock_rows()[:6]
    if role in (roles.ADMIN, roles.ANALYST, roles.LOGISTICS, roles.MANAGER):
        context["movement"] = movement_series(30, user=user if role == roles.LOGISTICS else None)
    if role in (roles.LOGISTICS, roles.MANAGER, roles.ADMIN):
        context["plans_waiting"] = [r for r in reports if r.has_transfers]
        context["my_moves"] = StockTransaction.objects.filter(
            performed_by=user, transaction_type__in=[T.TRANSFERRED, T.DISPATCHED]
        ).select_related("supply", "from_location", "to_location")[:6]
    if role in (roles.COORDINATOR, roles.ADMIN):
        context["my_events"] = EmergencyEvent.objects.filter(created_by=user)[:5]
        shortages = []
        for report in reports:
            for row in report.rows:
                if row.plan.missing:
                    shortages.append({"event": report.event, "supply": row.supply, "missing": row.plan.missing})
        context["shortages"] = shortages[:8]
    if role in (roles.PROCUREMENT, roles.ADMIN, roles.COORDINATOR):
        status_counts = dict(ProcurementRequest.objects.order_by().values_list("status").annotate(n=Count("id")))
        context["procurement_counts"] = [(label, status_counts.get(code, 0))
                                         for code, label in ProcurementRequest.Status.choices]
        context["procurement_open"] = ProcurementRequest.objects.filter(
            status__in=[ProcurementRequest.Status.OPEN, ProcurementRequest.Status.ORDERED]
        ).select_related("supply", "deliver_to", "emergency_event")[:6]
    if role == roles.ADMIN:
        by_role = dict(User.objects.filter(deleted_at__isnull=True, is_active=True)
                       .order_by().values_list("role").annotate(n=Count("id")))
        context["users_by_role"] = {"labels": [label for _, label in roles.CHOICES],
                                    "values": [by_role.get(code, 0) for code, _ in roles.CHOICES]}
        context["pending_requests"] = RoleRequest.objects.filter(
            status=RoleRequest.Status.PENDING).select_related("user")[:6]
        context["pending_posts"] = Post.objects.filter(status=Post.Status.PENDING).select_related("author")[:6]
    return render(request, "dashboard/staff.html", context)

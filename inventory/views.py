import csv

from django.contrib import messages
from django.http import HttpResponse
from django.urls import reverse
from django.utils import timezone
from django.core.paginator import Paginator
from django.db.models import F, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render

from accounts.roles import can, capability_required

from . import alerts, forms, services
from .models import Category, Location, StockBatch, StockTransaction, Supply
from .services import StockError


@capability_required("view_stock")
def stock_overview(request):
    """Usable stock per supply per location, with simple filters."""
    table, filters = _stock_rows(request)
    context = {
        "rows": table,
        "locations": Location.objects.filter(is_active=True),
        "categories": Category.objects.all(),
        **filters,
    }
    return render(request, "inventory/stock_overview.html", context)


def _stock_rows(request):
    rows = (
        StockBatch.objects.usable()
        .order_by()
        .values(
            "supply_id",
            "supply__sku",
            "supply__name",
            "supply__unit",
            "supply__reorder_level",
            "location_id",
            "location__code",
            "location__name",
        )
        .annotate(total=Sum("quantity"))
    )
    location_id = request.GET.get("location", "")
    category_id = request.GET.get("category", "")
    query = request.GET.get("q", "").strip()
    if location_id.isdigit():
        rows = rows.filter(location_id=int(location_id))
    if category_id.isdigit():
        rows = rows.filter(supply__category_id=int(category_id))
    if query:
        rows = rows.filter(Q(supply__name__icontains=query) | Q(supply__sku__icontains=query))
    rows = rows.order_by("supply__name", "location__name")

    unit_labels = dict(Supply.Unit.choices)
    table = []
    for row in rows:
        row["unit_label"] = unit_labels.get(row["supply__unit"], row["supply__unit"])
        row["is_low"] = row["total"] < row["supply__reorder_level"]
        table.append(row)
    filters = {"selected_location": location_id, "selected_category": category_id, "query": query}
    return table, filters


@capability_required("view_stock")
def supply_detail(request, pk):
    supply = get_object_or_404(Supply.objects.select_related("category"), pk=pk)
    batches = (
        StockBatch.objects.in_stock()
        .filter(supply=supply)
        .select_related("location")
        .order_by("location__name", F("expiry_date").asc(nulls_last=True))
    )
    totals = {}
    for batch in batches:
        entry = totals.setdefault(batch.location_id, {"location": batch.location, "usable": 0, "expired": 0})
        entry["expired" if batch.is_expired else "usable"] += batch.quantity
    history = (
        StockTransaction.objects.filter(supply=supply)
        .select_related("from_location", "to_location", "performed_by")[:30]
    )
    context = {
        "supply": supply,
        "batches": batches,
        "location_totals": totals.values(),
        "history": history,
        "can_edit": can(request.user, "edit_stock"),
        "can_move": can(request.user, "move_stock"),
    }
    return render(request, "inventory/supply_detail.html", context)


@capability_required("view_stock")
def transactions(request):
    """The audit trail: every stock movement, newest first."""
    qs, filters = _filtered_transactions(request)
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    context = {
        "page": page,
        "types": StockTransaction.Type.choices,
        "locations": Location.objects.filter(is_active=True),
        "querystring": params.urlencode(),
        **filters,
    }
    return render(request, "inventory/transactions.html", context)


def _filtered_transactions(request):
    qs = StockTransaction.objects.select_related(
        "supply", "from_location", "to_location", "performed_by", "emergency_event"
    )
    txn_type = request.GET.get("type", "")
    location_id = request.GET.get("location", "")
    query = request.GET.get("q", "").strip()
    if txn_type in StockTransaction.Type.values:
        qs = qs.filter(transaction_type=txn_type)
    if location_id.isdigit():
        qs = qs.filter(Q(from_location_id=int(location_id)) | Q(to_location_id=int(location_id)))
    if query:
        qs = qs.filter(Q(supply__name__icontains=query) | Q(supply__sku__icontains=query))
    return qs, {"selected_type": txn_type, "selected_location": location_id, "query": query}


@capability_required("view_stock")
def alerts_page(request):
    low = alerts.low_stock_rows()
    expiring = alerts.expiring_batches()
    expired = alerts.expired_batches()
    context = {
        "low_stock": low,
        "expiring": expiring,
        "expired": expired,
        "warning_days": alerts.expiry_warning_days(),
    }
    return render(request, "inventory/alerts.html", context)


# ---------------------------------------------------------------------------
# Stock operations (Admin and Inventory Manager only)
# ---------------------------------------------------------------------------
def _operation(request, *, form_class, title, submit_label, run, success_message):
    if request.method == "POST":
        form = form_class(request.POST)
        if form.is_valid():
            try:
                run(form.cleaned_data, request.user)
            except StockError as exc:
                form.add_error(None, str(exc))
            else:
                messages.success(request, success_message)
                return redirect("transactions")
    else:
        initial = {k: v for k, v in request.GET.items() if k in form_class.base_fields}
        form = form_class(initial=initial)
    return render(
        request,
        "inventory/operation_form.html",
        {"form": form, "title": title, "submit_label": submit_label},
    )


@capability_required("edit_stock")
def receive_stock(request):
    def run(d, user):
        services.receive_stock(
            supply=d["supply"],
            location=d["location"],
            quantity=d["quantity"],
            user=user,
            expiry_date=d["expiry_date"],
            batch_number=d["batch_number"] or "",
            reference=d["reference"] or "",
            reason=d["reason"] or "",
        )

    return _operation(
        request,
        form_class=forms.ReceiveForm,
        title="Receive stock",
        submit_label="Receive",
        run=run,
        success_message="Stock received.",
    )


@capability_required("move_stock")
def dispatch_stock(request):
    def run(d, user):
        services.dispatch_stock(
            supply=d["supply"],
            location=d["location"],
            quantity=d["quantity"],
            user=user,
            emergency_event=d["emergency_event"],
            reference=d["reference"] or "",
            reason=d["reason"] or "",
        )

    return _operation(
        request,
        form_class=forms.DispatchForm,
        title="Dispatch stock",
        submit_label="Dispatch",
        run=run,
        success_message="Stock dispatched (earliest-expiring batches used first).",
    )


@capability_required("move_stock")
def transfer_stock(request):
    def run(d, user):
        services.transfer_stock(
            supply=d["supply"],
            from_location=d["from_location"],
            to_location=d["to_location"],
            quantity=d["quantity"],
            user=user,
            emergency_event=d["emergency_event"],
            reason=d["reason"] or "",
        )

    return _operation(
        request,
        form_class=forms.TransferForm,
        title="Transfer stock",
        submit_label="Transfer",
        run=run,
        success_message="Stock transferred.",
    )


@capability_required("edit_stock")
def adjust_stock(request):
    def run(d, user):
        services.adjust_stock(batch=d["batch"], new_quantity=d["new_quantity"], user=user, reason=d["reason"])

    return _operation(
        request,
        form_class=forms.AdjustForm,
        title="Adjust stock after a count",
        submit_label="Adjust",
        run=run,
        success_message="Stock adjusted.",
    )


@capability_required("edit_stock")
def write_off_stock(request):
    def run(d, user):
        services.write_off_stock(
            batch=d["batch"],
            quantity=d["quantity"],
            transaction_type=d["transaction_type"],
            user=user,
            reason=d["reason"] or "",
        )

    return _operation(
        request,
        form_class=forms.WriteOffForm,
        title="Write off damaged or expired stock",
        submit_label="Write off",
        run=run,
        success_message="Stock written off.",
    )


# ---------------------------------------------------------------------------
# Map and CSV exports
# ---------------------------------------------------------------------------
@capability_required("view_stock")
def stock_map(request):
    """Locations coloured by stock health, plus where each open emergency is happening."""
    from emergencies import readiness
    from emergencies.models import EmergencyEvent

    low_by_location = {}
    for row in alerts.low_stock_rows():
        low_by_location[row["location"].id] = low_by_location.get(row["location"].id, 0) + 1
    tracked = Supply.objects.filter(is_active=True, reorder_level__gt=0).count()
    totals = dict(
        StockBatch.objects.usable().order_by().values_list("location_id").annotate(n=Sum("quantity"))
    )
    sites = []
    for loc in Location.objects.filter(is_active=True):
        low = low_by_location.get(loc.id, 0)
        sites.append({
            "id": loc.id, "code": loc.code, "name": loc.name, "type": loc.get_location_type_display(),
            "district": loc.district, "lat": float(loc.latitude) if loc.latitude is not None else None,
            "lng": float(loc.longitude) if loc.longitude is not None else None,
            "low": low, "tracked": tracked, "units": totals.get(loc.id, 0),
            "health": "bad" if tracked and low / tracked > 0.5 else ("warn" if low else "good"),
            "url": f"{reverse('stock_overview')}?location={loc.id}",
        })
    events = []
    for event in EmergencyEvent.objects.exclude(status=EmergencyEvent.Status.CLOSED).select_related(
            "response_location"):
        report = readiness.evaluate(event)
        hub = event.response_location
        events.append({
            "id": event.id, "name": event.name, "type": event.get_event_type_display(),
            "status": event.get_status_display(), "severity": event.get_severity_display(),
            "area": event.affected_area,
            "lat": float(event.latitude) if event.latitude is not None else None,
            "lng": float(event.longitude) if event.longitude is not None else None,
            "hub": {"name": hub.name, "lat": float(hub.latitude) if hub.latitude is not None else None,
                    "lng": float(hub.longitude) if hub.longitude is not None else None},
            "ready_now": report.pct_now, "ready_after": report.pct_after,
            "url": reverse("emergency_detail", args=[event.id]),
        })
    missing = [s["name"] for s in sites if s["lat"] is None] + [e["name"] for e in events if e["lat"] is None]
    return render(request, "inventory/map.html", {"map_data": {"sites": sites, "events": events},
                                                  "missing_coords": missing})


def _csv_response(request, filename, header, rows, what):
    from accounts.models import ActivityLog
    from accounts.services import log

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("\ufeff")  # lets Excel detect UTF-8
    writer = csv.writer(response)
    writer.writerow(header)
    count = 0
    for row in rows:
        writer.writerow(row)
        count += 1
    log(request.user, ActivityLog.Action.EXPORT, f"{what}: {count} rows", request=request)
    return response


@capability_required("export")
def export_stock(request):
    table, _ = _stock_rows(request)
    rows = ([r["supply__sku"], r["supply__name"], r["location__code"], r["location__name"], r["total"],
             r["unit_label"], r["supply__reorder_level"], "yes" if r["is_low"] else "no"] for r in table)
    stamp = timezone.localdate().isoformat()
    return _csv_response(request, f"erims-stock-{stamp}.csv",
                         ["SKU", "Supply", "Location code", "Location", "Usable quantity", "Unit",
                          "Reorder level", "Below reorder level"], rows, "Stock overview")


@capability_required("export")
def export_transactions(request):
    qs, _ = _filtered_transactions(request)
    rows = ([t.id, timezone.localtime(t.created_at).strftime("%Y-%m-%d %H:%M"), t.get_transaction_type_display(),
             t.supply.sku, t.supply.name, t.quantity, t.from_location.code if t.from_location else "",
             t.to_location.code if t.to_location else "", t.emergency_event.name if t.emergency_event else "",
             t.reference, t.reason, t.performed_by.username if t.performed_by else ""] for t in qs.iterator())
    stamp = timezone.localdate().isoformat()
    return _csv_response(request, f"erims-transactions-{stamp}.csv",
                         ["ID", "When", "Type", "SKU", "Supply", "Quantity", "From", "To", "Emergency",
                          "Reference", "Reason", "By"], rows, "Transactions")

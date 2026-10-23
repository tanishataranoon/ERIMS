from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import F, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render

from accounts.roles import ADMIN, ALL_ROLES, MANAGER, has_role, role_required

from . import alerts, forms, services
from .models import Category, Location, StockBatch, StockTransaction, Supply
from .services import StockError

CAN_EDIT = (ADMIN, MANAGER)


@role_required(*ALL_ROLES)
def stock_overview(request):
    """Usable stock per supply per location, with simple filters."""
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

    context = {
        "rows": table,
        "locations": Location.objects.filter(is_active=True),
        "categories": Category.objects.all(),
        "selected_location": location_id,
        "selected_category": category_id,
        "query": query,
    }
    return render(request, "inventory/stock_overview.html", context)


@role_required(*ALL_ROLES)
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
        "can_edit": has_role(request.user, *CAN_EDIT),
    }
    return render(request, "inventory/supply_detail.html", context)


@role_required(*ALL_ROLES)
def transactions(request):
    """The audit trail: every stock movement, newest first."""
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

    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    context = {
        "page": page,
        "types": StockTransaction.Type.choices,
        "locations": Location.objects.filter(is_active=True),
        "selected_type": txn_type,
        "selected_location": location_id,
        "query": query,
        "querystring": params.urlencode(),
    }
    return render(request, "inventory/transactions.html", context)


@role_required(*ALL_ROLES)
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


@role_required(*CAN_EDIT)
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


@role_required(*CAN_EDIT)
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


@role_required(*CAN_EDIT)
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


@role_required(*CAN_EDIT)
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


@role_required(*CAN_EDIT)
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

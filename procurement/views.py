from django.contrib import messages
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from accounts import roles
from accounts.models import User
from accounts.roles import capability_required
from core.models import Notification
from core.notify import notify
from emergencies import readiness
from emergencies.models import EmergencyEvent
from inventory import services
from inventory.services import StockError

from .forms import OrderForm, ReceiveDeliveryForm, RequestForm
from .models import ProcurementRequest

S = ProcurementRequest.Status


def procurement_officers():
    return User.objects.filter(is_active=True, role=roles.PROCUREMENT)


def _announce(req, actor):
    notify(procurement_officers(), verb=Notification.Verb.PROCUREMENT, actor=actor,
           message=f"New procurement request {req.reference}: {req.quantity} × {req.supply.name} "
                   f"for {req.deliver_to.name}.",
           url=reverse("procurement_detail", args=[req.pk]))


@capability_required("view_stock")
def request_list(request):
    status = request.GET.get("status", "live")
    qs = ProcurementRequest.objects.select_related("supply", "deliver_to", "emergency_event", "created_by",
                                                   "handled_by")
    if status == "live":
        qs = qs.filter(status__in=[S.OPEN, S.ORDERED])
    elif status in S.values:
        qs = qs.filter(status=status)
    counts = dict(ProcurementRequest.objects.order_by().values_list("status").annotate(n=Count("id")))
    return render(request, "procurement/list.html", {
        "requests": qs[:200],
        "selected": status,
        "statuses": S.choices,
        "counts": counts,
        "live_count": counts.get(S.OPEN, 0) + counts.get(S.ORDERED, 0),
    })


@capability_required("raise_procurement")
def request_create(request):
    initial = {k: v for k, v in request.GET.items() if k in RequestForm.base_fields}
    form = RequestForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        req = form.save(commit=False)
        req.created_by = request.user
        req.save()
        _announce(req, request.user)
        messages.success(request, f"Procurement request {req.reference} raised.")
        return redirect("procurement_detail", pk=req.pk)
    return render(request, "procurement/form.html", {"form": form, "title": "Raise a procurement request"})


@capability_required("view_stock")
def request_detail(request, pk):
    req = get_object_or_404(
        ProcurementRequest.objects.select_related("supply", "deliver_to", "emergency_event", "created_by",
                                                  "handled_by", "received_by"),
        pk=pk,
    )
    user = request.user
    return render(request, "procurement/detail.html", {
        "req": req,
        "order_form": OrderForm(initial={"supplier": req.supplier, "expected_date": req.expected_date})
        if roles.can(user, "manage_procurement") and req.status == S.OPEN else None,
        "receive_form": ReceiveDeliveryForm(initial={"quantity": req.quantity})
        if roles.can(user, "receive_procurement") and req.status in (S.OPEN, S.ORDERED) else None,
        "can_cancel": req.is_open and (roles.can(user, "manage_procurement") or req.created_by_id == user.pk),
        "transactions": req.supply.transactions.filter(reference=req.reference).select_related("to_location")[:10],
    })


@capability_required("manage_procurement")
@require_POST
def request_order(request, pk):
    req = get_object_or_404(ProcurementRequest, pk=pk, status=S.OPEN)
    form = OrderForm(request.POST)
    if form.is_valid():
        req.status = S.ORDERED
        req.supplier = form.cleaned_data["supplier"]
        req.expected_date = form.cleaned_data["expected_date"]
        if form.cleaned_data["notes"]:
            req.notes = (req.notes + "\n" if req.notes else "") + form.cleaned_data["notes"]
        req.handled_by = request.user
        req.ordered_at = timezone.now()
        req.save()
        notify(req.created_by, verb=Notification.Verb.PROCUREMENT, actor=request.user,
               message=f"{req.reference} was ordered from {req.supplier}.",
               url=reverse("procurement_detail", args=[req.pk]))
        messages.success(request, f"{req.reference} marked as ordered.")
    else:
        messages.error(request, "Enter the supplier's name.")
    return redirect("procurement_detail", pk=pk)


@capability_required("receive_procurement")
@require_POST
def request_receive(request, pk):
    req = get_object_or_404(ProcurementRequest.objects.select_related("supply", "deliver_to"), pk=pk,
                            status__in=[S.OPEN, S.ORDERED])
    form = ReceiveDeliveryForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Check the quantity and expiry date.")
        return redirect("procurement_detail", pk=pk)
    try:
        with transaction.atomic():
            services.receive_stock(
                supply=req.supply, location=req.deliver_to, quantity=form.cleaned_data["quantity"],
                user=request.user, expiry_date=form.cleaned_data["expiry_date"],
                batch_number=form.cleaned_data["batch_number"] or req.reference,
                reference=req.reference, reason=f"Delivery for {req.reference}"
                                                + (f" from {req.supplier}" if req.supplier else ""),
            )
            req.status = S.RECEIVED
            req.received_quantity = form.cleaned_data["quantity"]
            req.received_by = request.user
            req.closed_at = timezone.now()
            req.save()
    except StockError as exc:
        messages.error(request, str(exc))
        return redirect("procurement_detail", pk=pk)
    notify([req.created_by, req.handled_by], verb=Notification.Verb.PROCUREMENT, actor=request.user,
           message=f"{req.reference} arrived at {req.deliver_to.name}.",
           url=reverse("procurement_detail", args=[req.pk]))
    messages.success(request, f"Delivery booked into stock at {req.deliver_to.name}.")
    return redirect("procurement_detail", pk=pk)


@capability_required("view_stock")
@require_POST
def request_cancel(request, pk):
    req = get_object_or_404(ProcurementRequest, pk=pk, status__in=[S.OPEN, S.ORDERED])
    if not (roles.can(request.user, "manage_procurement") or req.created_by_id == request.user.pk):
        messages.error(request, "Only procurement officers or the person who raised it can cancel this request.")
        return redirect("procurement_detail", pk=pk)
    req.status = S.CANCELLED
    req.closed_at = timezone.now()
    req.save()
    messages.success(request, f"{req.reference} cancelled.")
    return redirect("procurement_detail", pk=pk)


@capability_required("raise_procurement")
@require_POST
def raise_from_event(request, event_pk):
    """Create one request for every item the readiness plan can't cover."""
    event = get_object_or_404(EmergencyEvent.objects.select_related("response_location"), pk=event_pk)
    report = readiness.evaluate(event)
    created, skipped = [], 0
    for row in report.rows:
        if not row.plan.missing:
            continue
        exists = ProcurementRequest.objects.filter(
            emergency_event=event, supply=row.supply, status__in=[S.OPEN, S.ORDERED]
        ).exists()
        if exists:
            skipped += 1
            continue
        try:
            with transaction.atomic():
                req = ProcurementRequest.objects.create(
                    supply=row.supply, quantity=row.plan.missing, deliver_to=event.response_location,
                    emergency_event=event, priority=row.requirement.priority, created_by=request.user,
                    notes=f"Shortfall from the readiness check for {event.name}.",
                )
        except IntegrityError:
            skipped += 1
            continue
        created.append(req)
        _announce(req, request.user)
    if created:
        messages.success(request, f"Raised {len(created)} procurement request(s)."
                                  + (f" {skipped} item(s) already had an open request." if skipped else ""))
    elif skipped:
        messages.info(request, "Every missing item already has an open procurement request.")
    else:
        messages.info(request, "Nothing is missing: transfers cover every requirement.")
    return redirect("emergency_detail", pk=event.pk)

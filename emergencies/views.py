from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

import csv

from django.http import HttpResponse
from django.utils import timezone

from accounts.roles import can, capability_required
from inventory.services import StockError

from . import readiness
from .forms import EventForm, RequirementForm
from .models import EmergencyEvent, EventRequirement


@capability_required("view_stock")
def emergency_list(request):
    events = EmergencyEvent.objects.select_related("response_location")
    status = request.GET.get("status", "")
    if status in EmergencyEvent.Status.values:
        events = events.filter(status=status)
    reports = [readiness.evaluate(event) for event in events]
    context = {
        "reports": reports,
        "statuses": EmergencyEvent.Status.choices,
        "selected_status": status,
        "can_edit": can(request.user, "manage_emergencies"),
    }
    return render(request, "emergencies/list.html", context)


@capability_required("view_stock")
def emergency_detail(request, pk):
    event = get_object_or_404(EmergencyEvent.objects.select_related("response_location"), pk=pk)
    report = readiness.evaluate(event)
    user = request.user
    can_edit = can(user, "manage_emergencies")
    is_open = event.status != EmergencyEvent.Status.CLOSED
    hub = event.response_location
    context = {
        "event": event,
        "report": report,
        "chart_data": report.chart_data(),
        "can_edit": can_edit and is_open,
        "can_edit_event": can_edit,
        "can_execute": can(user, "move_stock") and is_open and report.has_transfers,
        "can_procure": can(user, "raise_procurement") and is_open and report.needs_procurement,
        "requirement_form": RequirementForm(event=event) if can_edit and is_open else None,
        "procurement": event.procurement_requests.select_related("supply")[:20],
        "map_data": {
            "event": {"lat": float(event.latitude), "lng": float(event.longitude), "name": event.name}
            if event.has_coordinates else None,
            "hub": {"lat": float(hub.latitude), "lng": float(hub.longitude), "name": hub.name}
            if hub.has_coordinates else None,
        },
    }
    return render(request, "emergencies/detail.html", context)


def _sites():
    from inventory.models import Location

    return [{"name": l.name, "lat": float(l.latitude), "lng": float(l.longitude)}
            for l in Location.objects.filter(is_active=True, latitude__isnull=False, longitude__isnull=False)]


@capability_required("manage_emergencies")
def emergency_create(request):
    form = EventForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        event = form.save(commit=False)
        event.created_by = request.user
        event.save()
        messages.success(request, "Emergency created. Now add the resources it needs.")
        return redirect("emergency_detail", pk=event.pk)
    return render(request, "emergencies/form.html", {"form": form, "title": "New emergency", "sites": _sites()})


@capability_required("manage_emergencies")
def emergency_edit(request, pk):
    event = get_object_or_404(EmergencyEvent, pk=pk)
    form = EventForm(request.POST or None, instance=event)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Emergency updated.")
        return redirect("emergency_detail", pk=event.pk)
    return render(request, "emergencies/form.html", {"form": form, "title": f"Edit {event.name}", "sites": _sites()})


@capability_required("manage_emergencies")
@require_POST
def requirement_add(request, pk):
    event = get_object_or_404(EmergencyEvent, pk=pk)
    if event.status == EmergencyEvent.Status.CLOSED:
        messages.error(request, "This emergency is closed, so its requirements can't change.")
        return redirect("emergency_detail", pk=pk)
    form = RequirementForm(request.POST, event=event)
    if form.is_valid():
        requirement = form.save(commit=False)
        requirement.event = event
        requirement.save()
        messages.success(request, f"Added {requirement.supply.name} to the requirements.")
    else:
        errors = "; ".join(e for errs in form.errors.values() for e in errs)
        messages.error(request, f"Could not add the requirement: {errors}")
    return redirect("emergency_detail", pk=event.pk)


@capability_required("manage_emergencies")
@require_POST
def requirement_delete(request, pk, requirement_pk):
    requirement = get_object_or_404(EventRequirement, pk=requirement_pk, event_id=pk)
    if requirement.event.status == EmergencyEvent.Status.CLOSED:
        messages.error(request, "This emergency is closed, so its requirements can't change.")
        return redirect("emergency_detail", pk=pk)
    requirement.delete()
    messages.success(request, "Requirement removed.")
    return redirect("emergency_detail", pk=pk)


@capability_required("move_stock")
@require_POST
def emergency_execute(request, pk):
    """Carry out the planned transfers (the plan is recalculated at this moment)."""
    event = get_object_or_404(EmergencyEvent.objects.select_related("response_location"), pk=pk)
    if event.status == EmergencyEvent.Status.CLOSED:
        messages.error(request, "This emergency is closed, so no transfers can be made for it.")
        return redirect("emergency_detail", pk=pk)
    try:
        done = readiness.execute_transfers(event, request.user)
    except StockError as exc:
        messages.error(request, f"Transfers were not made: {exc}")
    else:
        if done:
            messages.success(request, f"{len(done)} transfer(s) completed. Readiness has been recalculated.")
        else:
            messages.info(request, "Nothing to transfer right now.")
    return redirect("emergency_detail", pk=pk)


@capability_required("export")
def emergency_export(request, pk):
    """The readiness report as CSV."""
    from accounts.models import ActivityLog
    from accounts.services import log

    event = get_object_or_404(EmergencyEvent.objects.select_related("response_location"), pk=pk)
    report = readiness.evaluate(event)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="readiness-{event.pk}-{timezone.localdate()}.csv"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(["Supply", "Unit", "Priority", "Required", f"Available at {event.response_location.name}",
                     "Gap", "Covered by transfers", "Still missing", "Status", "Transfer sources"])
    for row in report.rows:
        writer.writerow([
            row.supply.name, row.supply.get_unit_display(), row.requirement.get_priority_display(),
            row.plan.required, row.plan.at_target, row.plan.gap, row.plan.covered, row.plan.missing,
            row.status_label, "; ".join(f"{qty} from {loc.name}" for loc, qty in row.transfers),
        ])
    log(request.user, ActivityLog.Action.EXPORT, f"Readiness report: {event.name}", request=request)
    return response

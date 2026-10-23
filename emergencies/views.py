from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.roles import ADMIN, ALL_ROLES, MANAGER, has_role, role_required
from inventory.services import StockError

from . import readiness
from .forms import EventForm, RequirementForm
from .models import EmergencyEvent, EventRequirement

CAN_EDIT = (ADMIN, MANAGER)


@role_required(*ALL_ROLES)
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
        "can_edit": has_role(request.user, *CAN_EDIT),
    }
    return render(request, "emergencies/list.html", context)


@role_required(*ALL_ROLES)
def emergency_detail(request, pk):
    event = get_object_or_404(EmergencyEvent.objects.select_related("response_location"), pk=pk)
    report = readiness.evaluate(event)
    can_edit = has_role(request.user, *CAN_EDIT)
    context = {
        "event": event,
        "report": report,
        "chart_data": report.chart_data(),
        "can_edit": can_edit,
        "can_execute": can_edit and event.status != EmergencyEvent.Status.CLOSED and report.has_transfers,
        "requirement_form": RequirementForm(event=event) if can_edit else None,
    }
    return render(request, "emergencies/detail.html", context)


@role_required(*CAN_EDIT)
def emergency_create(request):
    form = EventForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        event = form.save(commit=False)
        event.created_by = request.user
        event.save()
        messages.success(request, "Emergency created. Now add the resources it needs.")
        return redirect("emergency_detail", pk=event.pk)
    return render(request, "emergencies/form.html", {"form": form, "title": "New emergency"})


@role_required(*CAN_EDIT)
def emergency_edit(request, pk):
    event = get_object_or_404(EmergencyEvent, pk=pk)
    form = EventForm(request.POST or None, instance=event)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Emergency updated.")
        return redirect("emergency_detail", pk=event.pk)
    return render(request, "emergencies/form.html", {"form": form, "title": f"Edit {event.name}"})


@role_required(*CAN_EDIT)
@require_POST
def requirement_add(request, pk):
    event = get_object_or_404(EmergencyEvent, pk=pk)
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


@role_required(*CAN_EDIT)
@require_POST
def requirement_delete(request, pk, requirement_pk):
    requirement = get_object_or_404(EventRequirement, pk=requirement_pk, event_id=pk)
    requirement.delete()
    messages.success(request, "Requirement removed.")
    return redirect("emergency_detail", pk=pk)


@role_required(*CAN_EDIT)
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

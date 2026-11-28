"""Admin tools: access requests, invite codes, users and the account activity log."""
from datetime import timedelta

from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import roles, services
from .forms import ChangeRoleForm, InviteForm, ReviewForm
from .models import ActivityLog, InviteCode, RoleRequest, User
from .roles import capability_required

A = ActivityLog.Action


@capability_required("manage_users")
def access_requests(request):
    status = request.GET.get("status", RoleRequest.Status.PENDING)
    qs = RoleRequest.objects.select_related("user", "assigned_location", "reviewed_by", "invite_code")
    if status in RoleRequest.Status.values:
        qs = qs.filter(status=status)
    counts = dict(RoleRequest.objects.order_by().values_list("status").annotate(n=Count("id")))
    return render(request, "manage/access_requests.html", {
        "requests": qs[:100],
        "statuses": RoleRequest.Status.choices,
        "selected": status,
        "counts": counts,
    })


@capability_required("manage_users")
def access_request_detail(request, pk):
    req = get_object_or_404(
        RoleRequest.objects.select_related("user", "user__profile", "assigned_location", "reviewed_by", "document",
                                           "invite_code"),
        pk=pk,
    )
    form = ReviewForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        decision = request.POST.get("decision")
        if decision not in ("approve", "reject"):
            messages.error(request, "Choose approve or decline.")
        else:
            try:
                services.review_role_request(req, approve=decision == "approve", reviewer=request.user,
                                             note=form.cleaned_data["note"], request=request)
            except ValueError as exc:
                messages.error(request, str(exc))
            else:
                verb = "approved" if decision == "approve" else "declined"
                messages.success(request, f"Request from {req.user.username} {verb}.")
                return redirect("access_requests")
    others = req.user.role_requests.exclude(pk=req.pk)[:5]
    return render(request, "manage/access_request_detail.html", {"req": req, "form": form, "others": others})


@capability_required("manage_users")
def invite_codes(request):
    form = InviteForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        invite = InviteCode.objects.create(
            role=form.cleaned_data["role"],
            note=form.cleaned_data["note"],
            created_by=request.user,
            expires_at=timezone.now() + timedelta(days=form.cleaned_data["valid_days"]),
        )
        services.log(request.user, A.INVITE_CREATED, f"{invite.code} for {invite.get_role_display()}",
                     request=request)
        messages.success(request, f"Invite code {invite.code} created. Share it with the person privately.")
        return redirect("invite_codes")
    invites = InviteCode.objects.select_related("created_by", "used_by")[:100]
    return render(request, "manage/invite_codes.html", {"form": form, "invites": invites})


@capability_required("manage_users")
@require_POST
def invite_revoke(request, pk):
    invite = get_object_or_404(InviteCode, pk=pk)
    if invite.is_usable:
        invite.is_revoked = True
        invite.save(update_fields=["is_revoked"])
        services.log(request.user, A.INVITE_REVOKED, invite.code, request=request)
        messages.success(request, f"Invite code {invite.code} revoked.")
    return redirect("invite_codes")


@capability_required("manage_users")
def user_list(request):
    qs = User.objects.filter(deleted_at__isnull=True).select_related("profile")
    role = request.GET.get("role", "")
    query = request.GET.get("q", "").strip()
    if role in dict(roles.CHOICES):
        qs = qs.filter(role=role)
    if query:
        qs = qs.filter(Q(username__icontains=query) | Q(email__icontains=query) | Q(first_name__icontains=query)
                       | Q(last_name__icontains=query))
    by_role = dict(User.objects.filter(deleted_at__isnull=True).order_by().values_list("role").annotate(n=Count("id")))
    page = Paginator(qs.order_by("-date_joined"), 25).get_page(request.GET.get("page"))
    return render(request, "manage/users.html", {
        "page": page,
        "roles": [(code, label, by_role.get(code, 0)) for code, label in roles.CHOICES],
        "selected_role": role,
        "query": query,
        "role_form": ChangeRoleForm(),
    })


@capability_required("manage_users")
@require_POST
def user_change_role(request, pk):
    target = get_object_or_404(User, pk=pk, deleted_at__isnull=True)
    form = ChangeRoleForm(request.POST)
    if target.pk == request.user.pk:
        messages.error(request, "You can't change your own role.")
    elif form.is_valid():
        services.set_role(target, form.cleaned_data["role"], by=request.user, request=request,
                          reason=form.cleaned_data["reason"])
        messages.success(request, f"{target.username} is now {roles.role_label(target.role)}.")
    return redirect(request.POST.get("next") or "user_list")


@capability_required("manage_users")
@require_POST
def user_toggle_active(request, pk):
    target = get_object_or_404(User, pk=pk, deleted_at__isnull=True)
    if target.pk == request.user.pk or target.is_superuser:
        messages.error(request, "This account can't be deactivated here.")
    else:
        target.is_active = not target.is_active
        target.save(update_fields=["is_active"])
        services.log(request.user, A.ACCOUNT_REACTIVATED if target.is_active else A.ACCOUNT_DEACTIVATED,
                     request=request, target_user=target)
        messages.success(request, f"{target.username} {'reactivated' if target.is_active else 'deactivated'}.")
    return redirect(request.POST.get("next") or "user_list")


@capability_required("manage_users")
def activity_log(request):
    qs = ActivityLog.objects.select_related("user", "target_user")
    action = request.GET.get("action", "")
    query = request.GET.get("q", "").strip()
    if action in A.values:
        qs = qs.filter(action=action)
    if query:
        qs = qs.filter(Q(user__username__icontains=query) | Q(target_user__username__icontains=query)
                       | Q(detail__icontains=query))
    page = Paginator(qs, 40).get_page(request.GET.get("page"))
    params = request.GET.copy()
    params.pop("page", None)
    return render(request, "manage/activity_log.html", {
        "page": page, "actions": A.choices, "selected_action": action, "query": query,
        "querystring": params.urlencode(),
    })

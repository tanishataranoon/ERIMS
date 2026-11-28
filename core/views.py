from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts import roles
from blog.models import Post
from emergencies.models import EmergencyEvent
from inventory.models import Location, StockBatch, StockTransaction, Supply

from . import geo
from .models import Milestone, Notification, StoredFile


def public_numbers():
    """Live figures for the home page, straight from the database."""
    moved = StockTransaction.objects.filter(transaction_type=StockTransaction.Type.TRANSFERRED).aggregate(
        total=Sum("quantity"))["total"] or 0
    delivered = StockTransaction.objects.filter(transaction_type=StockTransaction.Type.DISPATCHED).aggregate(
        total=Sum("quantity"))["total"] or 0
    return [
        {"value": Location.objects.filter(is_active=True).count(), "label": "warehouses, depots and relief centres"},
        {"value": Supply.objects.filter(is_active=True).count(), "label": "kinds of supplies tracked batch by batch"},
        {"value": EmergencyEvent.objects.count(), "label": "emergencies planned for or responded to"},
        {"value": moved, "label": "units moved to where they were needed"},
        {"value": delivered, "label": "units handed out to affected families"},
        {"value": StockBatch.objects.in_stock().count(), "label": "batches watched for expiry right now"},
    ]


def home(request):
    events = EmergencyEvent.objects.filter(status=EmergencyEvent.Status.ACTIVE).select_related("response_location")
    posts = (
        Post.objects.filter(status=Post.Status.PUBLISHED)
        .select_related("author", "author__profile", "category", "cover")[:3]
    )
    return render(request, "public/home.html", {
        "numbers": public_numbers(),
        "milestones": Milestone.objects.filter(is_published=True)[:5],
        "posts": posts,
        "map": geo.hero_map(Location.objects.filter(is_active=True), events),
        "active_event": events.first(),
        "role_cards": [(roles.LABELS[r], roles.DESCRIPTIONS[r]) for r in
                       (roles.MANAGER, roles.COORDINATOR, roles.LOGISTICS, roles.PROCUREMENT, roles.ANALYST,
                        roles.COMMUNITY)],
    })


def about(request):
    return render(request, "public/about.html", {
        "role_cards": [(roles.LABELS[r], roles.DESCRIPTIONS[r]) for r, _ in roles.CHOICES],
    })


def stored_file(request, pk):
    """Serve an image or document saved in the database."""
    f = get_object_or_404(StoredFile, pk=pk)
    if not f.is_public:
        user = request.user
        if not user.is_authenticated or not (f.uploaded_by_id == user.pk or roles.can(user, "manage_users")):
            raise Http404
    response = HttpResponse(bytes(f.data), content_type=f.content_type)
    response["Content-Length"] = f.size
    response["X-Content-Type-Options"] = "nosniff"
    if f.is_public:
        response["Cache-Control"] = "public, max-age=604800, immutable"
    else:
        response["Cache-Control"] = "private, no-store"
        response["Content-Disposition"] = f'inline; filename="{f.filename or "document"}"'
    return response


@login_required
def notifications(request):
    items = request.user.notifications.select_related("actor")[:100]
    return render(request, "core/notifications.html", {"items": items})


@login_required
def notification_open(request, pk):
    note = get_object_or_404(Notification, pk=pk, recipient=request.user)
    if not note.is_read:
        note.is_read = True
        note.save(update_fields=["is_read"])
    if note.url and url_has_allowed_host_and_scheme(note.url, allowed_hosts={request.get_host()}):
        return redirect(note.url)
    return redirect("notifications")


@login_required
@require_POST
def notifications_read_all(request):
    request.user.notifications.filter(is_read=False).update(is_read=True)
    return redirect(request.POST.get("next") or "notifications")

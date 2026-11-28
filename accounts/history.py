"""
What a profile page shows, and to whom.

Visibility levels (who is looking at the profile):

    PUBLIC  guest (not signed in)       name, picture, role, published posts
    MEMBER  any signed-in user          + bio, organisation, joined date, comment count
    STAFF   staff roles                 + job title, assigned location/region, work summary (counts)
    FULL    the owner, or an admin      + email, phone, staff ID, access requests,
                                          full work history, account activity, saved posts

Work history comes from the real tables, and each role has its own:

    Inventory Manager      stock transactions they recorded
    Logistics Officer      transfers and dispatches they carried out
    Emergency Coordinator  emergencies they created, procurement they raised
    Procurement Officer    procurement requests they handled
    Viewer / Analyst       data exports
    Admin                  access requests reviewed, posts moderated, invite codes created
    Community member       comments and saved posts
"""
from dataclasses import dataclass, field

from django.db.models import Count, Q, Sum

from . import roles
from .models import ActivityLog, InviteCode, RoleRequest

PUBLIC, MEMBER, STAFF, FULL = 0, 1, 2, 3
LEVEL_NAMES = {PUBLIC: "Guest view", MEMBER: "Member view", STAFF: "Staff view", FULL: "Full view"}


def visibility_level(viewer, subject):
    if viewer is not None and viewer.is_authenticated:
        if viewer.pk == subject.pk or roles.can(viewer, "manage_users"):
            return FULL
        if roles.get_role(viewer) in roles.STAFF_ROLES:
            return STAFF
        return MEMBER
    return PUBLIC


@dataclass
class Section:
    title: str
    count: int
    columns: list = field(default_factory=list)
    rows: list = field(default_factory=list)   # list of lists (already formatted for display)
    empty: str = "Nothing here yet."
    summary: list = field(default_factory=list)  # [(label, value)] shown as small facts


def _date(value):
    return value.strftime("%d %b %Y") if value else "—"


def _stock_section(user, title, types, full):
    from inventory.models import StockTransaction

    qs = StockTransaction.objects.filter(performed_by=user)
    if types:
        qs = qs.filter(transaction_type__in=types)
    by_type = qs.order_by().values("transaction_type").annotate(n=Count("id"), units=Sum("quantity"))
    labels = dict(StockTransaction.Type.choices)
    section = Section(
        title=title,
        count=qs.count(),
        columns=["When", "Type", "Supply", "Qty", "From", "To", "Emergency"],
        summary=[(labels[row["transaction_type"]], row["n"]) for row in by_type],
        empty="No stock movements recorded yet.",
    )
    if full:
        for t in qs.select_related("supply", "from_location", "to_location", "emergency_event")[:25]:
            section.rows.append([
                t.created_at.strftime("%d %b %Y, %H:%M"), t.get_transaction_type_display(), t.supply.name,
                t.quantity, t.from_location.code if t.from_location else "—",
                t.to_location.code if t.to_location else "—",
                t.emergency_event.name if t.emergency_event else "—",
            ])
    return section


def _events_section(user, full):
    from emergencies.models import EmergencyEvent

    qs = EmergencyEvent.objects.filter(created_by=user).select_related("response_location")
    section = Section(
        title="Emergencies created", count=qs.count(),
        columns=["Emergency", "Type", "Severity", "Status", "Response location", "Started"],
        summary=[(row["status"].title(), row["n"]) for row in qs.order_by().values("status").annotate(n=Count("id"))],
        empty="No emergencies created yet.",
    )
    if full:
        for e in qs[:25]:
            section.rows.append([e.name, e.get_event_type_display(), e.get_severity_display(),
                                 e.get_status_display(), e.response_location.name, _date(e.start_date)])
    return section


def _procurement_section(user, title, lookup, full):
    from procurement.models import ProcurementRequest

    qs = ProcurementRequest.objects.filter(**{lookup: user}).select_related("supply", "deliver_to")
    section = Section(
        title=title, count=qs.count(),
        columns=["Reference", "Supply", "Qty", "Deliver to", "Status", "Raised"],
        summary=[(dict(ProcurementRequest.Status.choices)[r["status"]], r["n"])
                 for r in qs.order_by().values("status").annotate(n=Count("id"))],
        empty="No procurement requests yet.",
    )
    if full:
        for p in qs[:25]:
            section.rows.append([p.reference, p.supply.name, p.quantity, p.deliver_to.name,
                                 p.get_status_display(), _date(p.created_at)])
    return section


def _activity_section(user, title, actions, full):
    qs = ActivityLog.objects.filter(user=user, action__in=actions)
    section = Section(title=title, count=qs.count(), columns=["When", "Action", "Detail"],
                      empty="Nothing recorded yet.")
    if full:
        for a in qs[:25]:
            section.rows.append([a.created_at.strftime("%d %b %Y, %H:%M"), a.get_action_display(), a.detail or "—"])
    return section


def _admin_sections(user, full):
    reviewed = RoleRequest.objects.filter(reviewed_by=user).select_related("user")
    s1 = Section(
        title="Access requests reviewed", count=reviewed.count(),
        columns=["Person", "Role", "Decision", "When"],
        summary=[("Approved", reviewed.filter(status=RoleRequest.Status.APPROVED).count()),
                 ("Declined", reviewed.filter(status=RoleRequest.Status.REJECTED).count())],
    )
    if full:
        for r in reviewed[:25]:
            s1.rows.append([r.user.username, r.get_role_display(), r.get_status_display(), _date(r.reviewed_at)])
    invites = InviteCode.objects.filter(created_by=user)
    s2 = Section(title="Invite codes created", count=invites.count(),
                 columns=["Code", "Role", "Status", "Created"])
    if full:
        for i in invites[:25]:
            s2.rows.append([i.code, i.get_role_display(), i.status, _date(i.created_at)])
    from blog.models import Post

    moderated = Post.objects.filter(reviewed_by=user)
    s3 = Section(title="Posts moderated", count=moderated.count(), columns=["Post", "Decision", "Updated"])
    if full:
        for p in moderated[:25]:
            s3.rows.append([p.title, p.get_status_display(), _date(p.updated_at)])
    return [s1, s2, s3]


def work_history(subject, level):
    """Role-specific history sections. Counts for STAFF level, full rows for FULL level."""
    from inventory.models import StockTransaction

    if level < STAFF:
        return []
    T = StockTransaction.Type
    full = level >= FULL
    role = roles.get_role(subject) or subject.role
    if role == roles.MANAGER:
        return [_stock_section(subject, "Stock transactions recorded", None, full)]
    if role == roles.LOGISTICS:
        return [_stock_section(subject, "Transfers and dispatches", [T.TRANSFERRED, T.DISPATCHED], full)]
    if role == roles.COORDINATOR:
        return [_events_section(subject, full),
                _procurement_section(subject, "Procurement raised", "created_by", full)]
    if role == roles.PROCUREMENT:
        return [_procurement_section(subject, "Procurement handled", "handled_by", full),
                _procurement_section(subject, "Procurement raised", "created_by", full)]
    if role == roles.ANALYST:
        return [_activity_section(subject, "Data exports", [ActivityLog.Action.EXPORT], full)]
    if role == roles.ADMIN:
        return _admin_sections(subject, full) + [_stock_section(subject, "Stock transactions recorded", None, full)]
    return []


def community_stats(subject):
    from blog.models import Comment, Post

    return {
        "posts": Post.objects.filter(author=subject, status=Post.Status.PUBLISHED).count(),
        "comments": Comment.objects.filter(author=subject, is_removed=False).count(),
        "replies_received": Comment.objects.filter(parent__author=subject, is_removed=False)
        .exclude(author=subject).count(),
    }


def account_activity(subject, limit=20):
    return ActivityLog.objects.filter(Q(user=subject) | Q(target_user=subject)).select_related("user")[:limit]

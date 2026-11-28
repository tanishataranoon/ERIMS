"""
Roles and what each role may do.

The role is stored on the user row (accounts_user.role). Pages are protected by
*capabilities* ("move_stock", "manage_emergencies", ...) rather than by role names,
so the table below is the single place to read or change who can do what.

    Role                    Typical work
    ----------------------  -----------------------------------------------------------
    Admin                   everything, approves users and blog posts
    Inventory Manager       receive, adjust and write off stock; transfers and dispatches
    Emergency Coordinator   create emergencies and their requirements; raise procurement
    Logistics Officer       transfers, dispatches, executes readiness plans
    Procurement Officer     handles procurement requests
    Viewer / Analyst        read-only access to stock and reports, CSV exports
    Community member        public visitor with an account: comments, bookmarks

Nobody can pick Admin at sign-up. Staff roles at sign-up are only granted after an
admin approves the request, or straight away with a valid invite code.
"""
from functools import wraps

from django.core.exceptions import PermissionDenied

ADMIN = "ADMIN"
MANAGER = "MANAGER"
COORDINATOR = "COORDINATOR"
LOGISTICS = "LOGISTICS"
PROCUREMENT = "PROCUREMENT"
ANALYST = "ANALYST"
COMMUNITY = "COMMUNITY"

CHOICES = [
    (ADMIN, "Admin"),
    (MANAGER, "Inventory Manager"),
    (COORDINATOR, "Emergency Coordinator"),
    (LOGISTICS, "Logistics Officer"),
    (PROCUREMENT, "Procurement Officer"),
    (ANALYST, "Viewer / Analyst"),
    (COMMUNITY, "Community member"),
]
LABELS = dict(CHOICES)

STAFF_ROLES = (ADMIN, MANAGER, COORDINATOR, LOGISTICS, PROCUREMENT, ANALYST)
SIGNUP_STAFF_ROLES = (MANAGER, COORDINATOR, LOGISTICS, PROCUREMENT, ANALYST)
ALL_ROLES = STAFF_ROLES  # everyone who may open the staff (inventory) pages

CAPABILITIES = {
    "view_stock": STAFF_ROLES,
    "edit_stock": (ADMIN, MANAGER),                       # receive, adjust, write off
    "move_stock": (ADMIN, MANAGER, LOGISTICS),            # transfer, dispatch, execute plans
    "manage_emergencies": (ADMIN, COORDINATOR),           # create/edit events and requirements
    "raise_procurement": (ADMIN, MANAGER, COORDINATOR, PROCUREMENT),
    "manage_procurement": (ADMIN, PROCUREMENT),           # order / cancel requests
    "receive_procurement": (ADMIN, MANAGER),              # book a delivery into stock
    "export": STAFF_ROLES,
    "write_blog": STAFF_ROLES,
    "comment": STAFF_ROLES + (COMMUNITY,),
    "manage_users": (ADMIN,),
    "moderate_blog": (ADMIN,),
}

# Short descriptions used on the sign-up page and the public home page.
DESCRIPTIONS = {
    COMMUNITY: "Read and comment on field updates, save posts. Available to anyone.",
    MANAGER: "Runs a warehouse: receives, counts and writes off stock, and moves it between sites.",
    COORDINATOR: "Leads a response: records emergencies and the supplies each one needs.",
    LOGISTICS: "Moves stock: carries out transfers, dispatches and readiness plans.",
    PROCUREMENT: "Buys what transfers cannot cover and tracks each order until it arrives.",
    ANALYST: "Reads stock, alerts and reports, and exports data for analysis.",
    ADMIN: "Approves people and posts and manages the system.",
}

# Django groups mirror the role so Django Admin permissions work too (see setup_roles).
GROUP_NAMES = {role: LABELS[role] for role in STAFF_ROLES}


def get_role(user):
    """Return the user's role code, or None for anonymous or deleted users."""
    if user is None or not user.is_authenticated or not user.is_active:
        return None
    if user.is_superuser:
        return ADMIN
    return getattr(user, "role", None) or COMMUNITY


def role_label(role):
    return LABELS.get(role, "")


def has_role(user, *roles):
    return get_role(user) in roles


def can(user, capability):
    return get_role(user) in CAPABILITIES[capability]


def capabilities_for(user):
    role = get_role(user)
    return {name: role in roles for name, roles in CAPABILITIES.items()}


def _guard(test):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                from django.contrib.auth.views import redirect_to_login

                return redirect_to_login(request.get_full_path())
            if not test(request.user):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


def role_required(*roles):
    """For function views:  @role_required(ADMIN, MANAGER)"""
    return _guard(lambda user: has_role(user, *roles))


def capability_required(capability):
    """For function views:  @capability_required("move_stock")"""
    if capability not in CAPABILITIES:
        raise ValueError(f"Unknown capability {capability!r}")
    return _guard(lambda user: can(user, capability))

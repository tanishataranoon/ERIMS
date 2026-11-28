from . import roles


def role(request):
    """Makes the user's role and capabilities available in every template as {{ user_role }} and {{ caps }}."""
    user = getattr(request, "user", None)
    user_role = roles.get_role(user) if user is not None else None
    return {
        "user_role": user_role,
        "user_role_label": roles.role_label(user_role),
        "caps": roles.capabilities_for(user) if user is not None else {},
        "is_admin_role": user_role == roles.ADMIN,
        "is_staff_member": user_role in roles.STAFF_ROLES,
    }

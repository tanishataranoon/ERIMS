"""
Create one Django group per staff role and give it model permissions.

The ERIMS pages check the role stored on each user (accounts/roles.py). These groups
mirror that role so Django Admin and the auth_group tables tell the same story.
Run after `migrate`; safe to run again.
"""
from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand, CommandError

from accounts import roles

INVENTORY = ["location", "category", "supply", "stockbatch", "stocktransaction"]
EMERGENCY = ["emergencyevent", "eventrequirement"]


def perms(app, actions, models):
    return [f"{app}.{a}_{m}" for m in models for a in actions]


VIEW_ALL = (perms("inventory", ["view"], INVENTORY) + perms("emergencies", ["view"], EMERGENCY)
            + perms("procurement", ["view"], ["procurementrequest"]) + perms("blog", ["view", "add"], ["post"]))

ROLE_PERMISSIONS = {
    roles.ANALYST: VIEW_ALL,
    roles.MANAGER: VIEW_ALL + ["inventory.record_transaction"]
    + perms("inventory", ["add", "change"], ["location", "category", "supply"]),
    roles.LOGISTICS: VIEW_ALL + ["inventory.record_transaction"],
    roles.COORDINATOR: VIEW_ALL + perms("emergencies", ["add", "change", "delete"], EMERGENCY)
    + perms("procurement", ["add"], ["procurementrequest"]),
    roles.PROCUREMENT: VIEW_ALL + perms("procurement", ["add", "change"], ["procurementrequest"]),
    roles.ADMIN: VIEW_ALL + ["inventory.record_transaction"]
    + perms("inventory", ["add", "change", "delete"], ["location", "category", "supply"])
    + perms("emergencies", ["add", "change", "delete"], EMERGENCY)
    + perms("procurement", ["add", "change", "delete"], ["procurementrequest"])
    + perms("blog", ["change", "delete"], ["post", "comment"]) + perms("blog", ["view", "add", "change"], ["category"])
    + perms("accounts", ["view", "add", "change"], ["user", "rolerequest", "invitecode"])
    + perms("accounts", ["view"], ["activitylog"]) + perms("core", ["view", "add", "change", "delete"], ["milestone"])
    + perms("auth", ["view"], ["group"]),
}


class Command(BaseCommand):
    help = "Create the ERIMS role groups and assign their permissions."

    def handle(self, *args, **options):
        for role, perm_names in ROLE_PERMISSIONS.items():
            permissions = []
            for full_name in perm_names:
                app_label, codename = full_name.split(".", 1)
                try:
                    permissions.append(Permission.objects.get(content_type__app_label=app_label, codename=codename))
                except Permission.DoesNotExist as exc:
                    raise CommandError(
                        f"Permission '{full_name}' not found. Did you run 'python manage.py migrate' first?"
                    ) from exc
            group, created = Group.objects.get_or_create(name=roles.GROUP_NAMES[role])
            group.permissions.set(permissions)
            verb = "Created" if created else "Updated"
            self.stdout.write(self.style.SUCCESS(f"{verb} group '{group.name}' with {len(permissions)} permissions"))

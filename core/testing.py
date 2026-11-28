"""Helpers shared by the test files."""
from django.contrib.auth import get_user_model

from accounts import services

PASSWORD = "Pass-word-123"


def make_user(username, role, **extra):
    user = get_user_model().objects.create_user(username, password=PASSWORD, email=f"{username}@test.example",
                                                **extra)
    services.set_role(user, role)
    return user

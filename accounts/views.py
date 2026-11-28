from django.contrib import messages
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST

from core.files import store_upload
from core.models import StoredFile

from . import history, roles, services
from .forms import (
    ROLE_RULES,
    VERIFICATION_FIELDS,
    DeleteAccountForm,
    ProfileForm,
    RoleVerificationForm,
    SignInForm,
    SignUpForm,
    StyledPasswordChangeForm,
)
from .models import ActivityLog, RoleRequest, User

A = ActivityLog.Action


def _role_cards(include_community):
    keys = ([roles.COMMUNITY] if include_community else []) + list(roles.SIGNUP_STAFF_ROLES)
    return [
        {
            "value": key,
            "label": roles.LABELS[key],
            "description": roles.DESCRIPTIONS[key],
            "needs_review": key != roles.COMMUNITY,
            "rules": ROLE_RULES.get(key),
        }
        for key in keys
    ]


def _role_rules_for_js():
    return {
        role: {
            "required": rules["required"] + (["document"] if rules["document"] else []),
            "optional": rules["optional"],
            "labels": rules["labels"],
        }
        for role, rules in ROLE_RULES.items()
    }


# ---------------------------------------------------------------------------
# Sign in / sign up / sign out
# ---------------------------------------------------------------------------
class SignInView(LoginView):
    template_name = "accounts/signin.html"
    authentication_form = SignInForm
    redirect_authenticated_user = True


@require_POST
def sign_out(request):
    logout(request)
    messages.info(request, "You're signed out.")
    return redirect("home")


def sign_up(request):
    if request.user.is_authenticated:
        return redirect("dashboard")
    form = SignUpForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        with transaction.atomic():
            first, _, last = data["full_name"].strip().partition(" ")
            user = User.objects.create_user(
                username=data["username"], email=data["email"], password=data["password1"],
                first_name=first, last_name=last,
            )
            services.log(user, A.SIGN_UP, request=request)
            req = None
            if form.wants_staff_role:
                document = None
                if data.get("document"):
                    document = store_upload(data["document"], kind=StoredFile.Kind.DOCUMENT, user=user)
                req = services.submit_role_request(
                    user, role=data["role"], details=form.verification_details(), document=document,
                    invite_code=data.get("invite_code", ""), request=request,
                )
        login(request, user, backend="django.contrib.auth.backends.ModelBackend")
        if req is None:
            messages.success(request, f"Welcome, {user.username}. Your account is ready.")
        elif req.status == RoleRequest.Status.APPROVED:
            messages.success(request, f"Welcome, {user.username}. Your invite code was accepted: "
                                      f"you are now {req.get_role_display()}.")
        else:
            messages.info(request, f"Welcome, {user.username}. Your {req.get_role_display()} request is waiting "
                                   "for an admin. Until then you can read and comment as a Community member.")
        return redirect("dashboard")
    return render(request, "accounts/signup.html", {
        "form": form,
        "role_cards": _role_cards(include_community=True),
        "role_rules": _role_rules_for_js(),
        "verification_fields": VERIFICATION_FIELDS + ["document", "invite_code"],
    })


@require_GET
def check_username(request):
    """Live check used by the sign-up page."""
    username = request.GET.get("username", "").strip()
    form = SignUpForm(data={"username": username})
    form.is_valid()
    errors = form.errors.get("username")
    return JsonResponse({"username": username, "available": not errors, "message": errors[0] if errors else
                         "This username is available."})


# ---------------------------------------------------------------------------
# Profiles
# ---------------------------------------------------------------------------
def profile_detail(request, username):
    from blog.models import Bookmark, Post

    subject = get_object_or_404(User.objects.select_related("profile", "profile__assigned_location",
                                                           "profile__avatar"), username__iexact=username)
    if subject.is_deleted:
        raise Http404("This account was deleted.")
    level = history.visibility_level(request.user, subject)
    posts = Post.objects.filter(author=subject, status=Post.Status.PUBLISHED).select_related("category", "cover")
    if level == history.PUBLIC and not posts.exists():
        # Guests may only see profiles of people who publish.
        from django.contrib.auth.views import redirect_to_login

        return redirect_to_login(request.get_full_path())

    context = {
        "subject": subject,
        "profile": subject.profile,
        "level": level,
        "level_name": history.LEVEL_NAMES[level],
        "levels": {"PUBLIC": history.PUBLIC, "MEMBER": history.MEMBER, "STAFF": history.STAFF,
                   "FULL": history.FULL},
        "is_owner": request.user.is_authenticated and request.user.pk == subject.pk,
        "posts": posts[:6],
        "stats": history.community_stats(subject),
        "sections": history.work_history(subject, level),
    }
    if level >= history.FULL:
        context["role_requests"] = subject.role_requests.select_related("reviewed_by", "assigned_location")[:10]
        context["activity"] = history.account_activity(subject)
        context["bookmarks"] = Bookmark.objects.filter(user=subject).select_related("post")[:10]
        context["drafts"] = Post.objects.filter(author=subject).exclude(status=Post.Status.PUBLISHED)[:10]
        context["can_request_role"] = (
            context["is_owner"] and roles.get_role(subject) == roles.COMMUNITY
            and not subject.role_requests.filter(status=RoleRequest.Status.PENDING).exists()
        )
        context["pending_request"] = subject.role_requests.filter(status=RoleRequest.Status.PENDING).first()
    if level >= history.MEMBER:
        from blog.models import Comment

        context["recent_comments"] = (
            Comment.objects.filter(author=subject, is_removed=False, post__status=Post.Status.PUBLISHED)
            .select_related("post")[:5]
        )
    return render(request, "accounts/profile_detail.html", context)


@login_required
def profile_edit(request):
    user = request.user
    profile = user.profile
    form = ProfileForm(request.POST or None, request.FILES or None, instance=profile, user=user)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            profile = form.save(commit=False)
            old_avatar = profile.avatar
            if form.cleaned_data.get("avatar_upload"):
                profile.avatar = store_upload(form.cleaned_data["avatar_upload"], kind=StoredFile.Kind.AVATAR,
                                              user=user)
            elif form.cleaned_data.get("remove_avatar"):
                profile.avatar = None
            profile.save()
            if old_avatar is not None and old_avatar != profile.avatar:
                old_avatar.delete()
            user.first_name = form.cleaned_data["first_name"]
            user.last_name = form.cleaned_data["last_name"]
            user.email = form.cleaned_data["email"]
            user.save(update_fields=["first_name", "last_name", "email"])
            services.log(user, A.PROFILE_UPDATED, ", ".join(form.changed_data)[:255], request=request)
        messages.success(request, "Profile saved.")
        return redirect("profile_detail", username=user.username)
    return render(request, "accounts/profile_edit.html", {"form": form})


@login_required
def password_change(request):
    form = StyledPasswordChangeForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        services.log(user, A.PASSWORD_CHANGED, request=request)
        messages.success(request, "Password changed.")
        return redirect("profile_detail", username=user.username)
    return render(request, "accounts/simple_form.html", {
        "form": form, "title": "Change password", "submit_label": "Change password",
        "back_url": reverse("profile_detail", args=[request.user.username]),
    })


@login_required
def account_delete(request):
    form = DeleteAccountForm(request.POST or None, user=request.user)
    if request.method == "POST" and form.is_valid():
        user = request.user
        if user.is_superuser:
            messages.error(request, "Superuser accounts can't be deleted here. Use Django Admin.")
            return redirect("profile_detail", username=user.username)
        logout(request)
        services.delete_account(user, request=request)
        messages.info(request, "Your account was deleted. Your personal details have been removed.")
        return redirect("home")
    return render(request, "accounts/account_delete.html", {"form": form})


@login_required
def role_request_create(request):
    if roles.get_role(request.user) != roles.COMMUNITY:
        messages.info(request, "You already have a staff role. Ask an admin if it needs to change.")
        return redirect("profile_detail", username=request.user.username)
    initial = {
        "organization": request.user.profile.organization,
        "designation": request.user.profile.designation,
    }
    form = RoleVerificationForm(request.POST or None, request.FILES or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        document = None
        if form.cleaned_data.get("document"):
            document = store_upload(form.cleaned_data["document"], kind=StoredFile.Kind.DOCUMENT, user=request.user)
        req = services.submit_role_request(
            request.user, role=form.cleaned_data["role"], details=form.verification_details(), document=document,
            invite_code=form.cleaned_data.get("invite_code", ""), request=request,
        )
        if req.status == RoleRequest.Status.APPROVED:
            messages.success(request, f"Invite code accepted. You are now {req.get_role_display()}.")
            return redirect("dashboard")
        messages.success(request, "Request sent. An admin will review it.")
        return redirect("profile_detail", username=request.user.username)
    return render(request, "accounts/role_request.html", {
        "form": form,
        "role_cards": _role_cards(include_community=False),
        "role_rules": _role_rules_for_js(),
        "verification_fields": VERIFICATION_FIELDS + ["document", "invite_code"],
    })


@login_required
@require_POST
def role_request_withdraw(request, pk):
    req = get_object_or_404(RoleRequest, pk=pk, user=request.user, status=RoleRequest.Status.PENDING)
    req.status = RoleRequest.Status.WITHDRAWN
    req.save(update_fields=["status"])
    messages.info(request, "Request withdrawn.")
    return redirect("profile_detail", username=request.user.username)

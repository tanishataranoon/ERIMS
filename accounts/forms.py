from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError

from core.files import validate_document, validate_image
from inventory.models import Location

from . import roles
from .models import InviteCode, Profile, User


class StyledFormMixin:
    """Adds Bootstrap classes to every widget."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, (forms.CheckboxInput, forms.RadioSelect)):
                continue
            css = "form-select" if isinstance(widget, forms.Select) else "form-control"
            widget.attrs["class"] = f"{widget.attrs.get('class', '')} {css}".strip()


# ---------------------------------------------------------------------------
# Which work details each staff role must give to be verified.
# These are about the job, not the person: who employs them, where they work,
# who can confirm it, and what authorises them.
# ---------------------------------------------------------------------------
ROLE_RULES = {
    roles.MANAGER: {
        "required": ["organization", "designation", "staff_id", "assigned_location", "supervisor_name",
                     "supervisor_contact"],
        "optional": [],
        "document": False,
        "labels": {"assigned_location": "Warehouse or depot you manage"},
    },
    roles.COORDINATOR: {
        "required": ["organization", "designation", "staff_id", "region", "authority_reference"],
        "optional": ["supervisor_name", "supervisor_contact"],
        "document": True,
        "labels": {
            "region": "District or region you coordinate",
            "authority_reference": "Deployment order or authority letter number",
            "document": "Authority letter (PDF or photo)",
        },
    },
    roles.LOGISTICS: {
        "required": ["organization", "designation", "staff_id", "assigned_location", "supervisor_name",
                     "supervisor_contact"],
        "optional": ["fleet_reference"],
        "document": False,
        "labels": {"assigned_location": "Depot or fleet base you work from"},
    },
    roles.PROCUREMENT: {
        "required": ["organization", "designation", "staff_id", "authority_reference", "supervisor_name",
                     "supervisor_contact"],
        "optional": [],
        "document": True,
        "labels": {
            "authority_reference": "Purchasing authority or supplier-approval reference",
            "document": "Purchasing authority letter (PDF or photo)",
        },
    },
    roles.ANALYST: {
        "required": ["organization", "designation", "purpose"],
        "optional": [],
        "document": False,
        "labels": {"purpose": "What will you use the data for?"},
    },
}
VERIFICATION_FIELDS = [
    "organization", "designation", "staff_id", "assigned_location", "region", "supervisor_name",
    "supervisor_contact", "authority_reference", "fleet_reference", "purpose",
]


class RoleVerificationForm(StyledFormMixin, forms.Form):
    """Role choice + work details + optional invite code. Used at sign-up and later from the profile."""

    role = forms.ChoiceField(
        choices=[(r, roles.LABELS[r]) for r in roles.SIGNUP_STAFF_ROLES],
        widget=forms.RadioSelect,
    )
    organization = forms.CharField(required=False, max_length=120, label="Organisation you work for")
    designation = forms.CharField(required=False, max_length=80, label="Job title")
    staff_id = forms.CharField(required=False, max_length=40, label="Staff ID")
    assigned_location = forms.ModelChoiceField(
        required=False, queryset=Location.objects.filter(is_active=True), label="Assigned location"
    )
    region = forms.CharField(required=False, max_length=80, label="District or region")
    supervisor_name = forms.CharField(required=False, max_length=80, label="Supervisor's name")
    supervisor_contact = forms.CharField(
        required=False, max_length=80, label="Supervisor's official phone or email",
        help_text="An admin may contact them to confirm your role.",
    )
    authority_reference = forms.CharField(required=False, max_length=80, label="Authority reference")
    fleet_reference = forms.CharField(required=False, max_length=80, label="Vehicle or fleet ID (optional)")
    purpose = forms.CharField(required=False, max_length=600, widget=forms.Textarea(attrs={"rows": 3}),
                              label="Purpose")
    document = forms.FileField(required=False, label="Supporting letter",
                               help_text="PDF, JPG or PNG up to 5 MB. Only admins can see it.")
    invite_code = forms.CharField(
        required=False, max_length=12, label="Invite code (optional)",
        help_text="If an admin gave you a code, your role is approved straight away.",
    )

    def clean_document(self):
        upload = self.cleaned_data.get("document")
        return validate_document(upload) if upload else upload

    def clean_invite_code(self):
        return (self.cleaned_data.get("invite_code") or "").strip().upper()

    def role_value(self):
        return self.cleaned_data.get("role")

    def clean(self):
        cleaned = super().clean()
        self.invite = None
        role = self.role_value()
        rules = ROLE_RULES.get(role)
        if not rules:
            return cleaned
        for name in rules["required"]:
            value = cleaned.get(name)
            if value in (None, "") or (isinstance(value, str) and not value.strip()):
                label = rules["labels"].get(name, self.fields[name].label)
                self.add_error(name, f"{label} is required for this role.")

        code = cleaned.get("invite_code")
        invite = None
        if code:
            invite = InviteCode.objects.filter(code=code).first()
            if invite is None or not invite.is_usable:
                self.add_error("invite_code", "This invite code is not valid, has expired or was already used.")
                invite = None
            elif invite.role != role:
                self.add_error("invite_code", f"This code is for the {invite.get_role_display()} role.")
                invite = None
        if rules["document"] and not cleaned.get("document") and invite is None:
            self.add_error("document", "Upload the letter, or enter an invite code from an admin.")
        self.invite = invite
        return cleaned

    def verification_details(self):
        """Only the fields that apply to the chosen role."""
        rules = ROLE_RULES[self.role_value()]
        keep = set(rules["required"]) | set(rules["optional"])
        details = {}
        for name in VERIFICATION_FIELDS:
            value = self.cleaned_data.get(name)
            if name == "assigned_location":
                details[name] = value if name in keep else None
            else:
                details[name] = (value or "").strip() if name in keep else ""
        return details


class SignUpForm(RoleVerificationForm):
    """Create an account. The username chosen here is permanent."""

    username = forms.CharField(
        max_length=30, min_length=3,
        help_text="3–30 letters, numbers or . _ -. You can't change it later.",
        validators=[UnicodeUsernameValidator()],
        widget=forms.TextInput(attrs={"autocomplete": "username", "autocapitalize": "none", "spellcheck": "false"}),
    )
    full_name = forms.CharField(max_length=80, label="Full name")
    email = forms.EmailField(label="Email", widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    password1 = forms.CharField(label="Password", strip=False,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    password2 = forms.CharField(label="Repeat password", strip=False,
                                widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    agree = forms.BooleanField(
        label="The work details I give are true. I understand an admin may check them.", required=False
    )

    field_order = ["role", "username", "full_name", "email", "password1", "password2"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["role"].choices = [(roles.COMMUNITY, roles.LABELS[roles.COMMUNITY])] + list(
            self.fields["role"].choices
        )
        self.fields["role"].initial = roles.COMMUNITY

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if "@" in username or "+" in username:
            raise ValidationError("Use only letters, numbers, dots, dashes and underscores.")
        if username.lower().startswith("deleted"):
            raise ValidationError("This username is reserved. Choose another.")
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("This username is taken. Usernames are unique regardless of capital letters.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("An account with this email already exists. Sign in instead.")
        return email

    def clean(self):
        cleaned = super().clean()
        p1, p2 = cleaned.get("password1"), cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "The two passwords don't match.")
        if p1:
            temp_user = User(username=cleaned.get("username", ""), email=cleaned.get("email", ""),
                             first_name=cleaned.get("full_name", ""))
            try:
                password_validation.validate_password(p1, temp_user)
            except ValidationError as exc:
                self.add_error("password1", exc)
        if cleaned.get("role") in roles.SIGNUP_STAFF_ROLES and not cleaned.get("agree"):
            self.add_error("agree", "Confirm that your work details are true.")
        return cleaned

    @property
    def wants_staff_role(self):
        return self.cleaned_data.get("role") in roles.SIGNUP_STAFF_ROLES


class SignInForm(StyledFormMixin, AuthenticationForm):
    error_messages = {
        "invalid_login": "That username and password don't match. Usernames ignore capital letters; passwords don't.",
        "inactive": "This account is not active.",
    }


class ProfileForm(StyledFormMixin, forms.ModelForm):
    first_name = forms.CharField(max_length=80, required=False, label="First name")
    last_name = forms.CharField(max_length=80, required=False, label="Last name")
    email = forms.EmailField(label="Email")
    avatar_upload = forms.ImageField(required=False, label="Profile picture",
                                     help_text="JPG, PNG or WebP up to 5 MB. It is cropped to a square.")
    remove_avatar = forms.BooleanField(required=False, label="Remove current picture")

    class Meta:
        model = Profile
        fields = ["display_name", "bio", "organization", "designation", "phone", "region"]
        labels = {"display_name": "Display name", "region": "District or region"}
        widgets = {"bio": forms.Textarea(attrs={"rows": 4})}
        help_texts = {
            "display_name": "Shown instead of your username on posts and comments.",
            "phone": "Only you and admins can see this.",
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["first_name"].initial = user.first_name
        self.fields["last_name"].initial = user.last_name
        self.fields["email"].initial = user.email
        self.order_fields(["avatar_upload", "remove_avatar", "display_name", "first_name", "last_name", "email",
                           "bio", "organization", "designation", "region", "phone"])

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.user.pk).exists():
            raise ValidationError("Another account already uses this email.")
        return email

    def clean_avatar_upload(self):
        upload = self.cleaned_data.get("avatar_upload")
        return validate_image(upload) if upload else upload


class DeleteAccountForm(StyledFormMixin, forms.Form):
    confirm_username = forms.CharField(label="Type your username to confirm")
    password = forms.CharField(widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}))

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_confirm_username(self):
        value = self.cleaned_data["confirm_username"].strip()
        if value.lower() != self.user.username.lower():
            raise ValidationError("That isn't your username.")
        return value

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.user.check_password(password):
            raise ValidationError("Wrong password.")
        return password


class StyledPasswordChangeForm(StyledFormMixin, PasswordChangeForm):
    pass


class ReviewForm(StyledFormMixin, forms.Form):
    note = forms.CharField(required=False, max_length=255, label="Note to the applicant",
                           widget=forms.TextInput(attrs={"placeholder": "Optional for approval, helpful when declining"}))


class InviteForm(StyledFormMixin, forms.Form):
    role = forms.ChoiceField(choices=[(r, roles.LABELS[r]) for r in roles.SIGNUP_STAFF_ROLES])
    note = forms.CharField(required=False, max_length=150, label="Who is it for?")
    valid_days = forms.IntegerField(min_value=1, max_value=60, initial=7, label="Valid for (days)")


class ChangeRoleForm(StyledFormMixin, forms.Form):
    role = forms.ChoiceField(choices=roles.CHOICES)
    reason = forms.CharField(required=False, max_length=120)

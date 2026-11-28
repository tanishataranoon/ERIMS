"""Tests for roles, sign-up and verification, profiles and account deletion."""
from datetime import timedelta
from io import BytesIO
from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.utils import DatabaseError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from core.models import Notification, StoredFile
from core.testing import PASSWORD, make_user
from inventory.models import Location

from . import history, roles, services
from .models import ActivityLog, InviteCode, RoleRequest

User = get_user_model()


def png_upload(name="photo.png", size=(600, 400)):
    buf = BytesIO()
    Image.new("RGB", size, (30, 90, 200)).save(buf, "PNG")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/png")


class RoleTests(TestCase):
    def test_setup_roles_creates_one_group_per_staff_role(self):
        call_command("setup_roles", stdout=StringIO())
        call_command("setup_roles", stdout=StringIO())  # repeatable
        self.assertEqual(set(Group.objects.values_list("name", flat=True)), set(roles.GROUP_NAMES.values()))

    def test_capabilities(self):
        manager = make_user("m", roles.MANAGER)
        coordinator = make_user("c", roles.COORDINATOR)
        logistics = make_user("l", roles.LOGISTICS)
        community = make_user("p", roles.COMMUNITY)
        self.assertTrue(roles.can(manager, "edit_stock"))
        self.assertFalse(roles.can(coordinator, "edit_stock"))
        self.assertTrue(roles.can(coordinator, "manage_emergencies"))
        self.assertFalse(roles.can(manager, "manage_emergencies"))
        self.assertTrue(roles.can(logistics, "move_stock"))
        self.assertFalse(roles.can(logistics, "edit_stock"))
        self.assertTrue(roles.can(community, "comment"))
        self.assertFalse(roles.can(community, "view_stock"))

    def test_superuser_is_admin_and_inactive_user_has_no_role(self):
        su = User.objects.create_superuser("root", password=PASSWORD)
        self.assertEqual(roles.get_role(su), roles.ADMIN)
        gone = make_user("gone", roles.MANAGER)
        gone.is_active = False
        self.assertIsNone(roles.get_role(gone))

    def test_set_role_syncs_group_and_staff_flag(self):
        call_command("setup_roles", stdout=StringIO())
        user = make_user("u", roles.ADMIN)
        self.assertTrue(user.is_staff)
        self.assertEqual(list(user.groups.values_list("name", flat=True)), ["Admin"])
        services.set_role(user, roles.ANALYST)
        self.assertFalse(user.is_staff)
        self.assertEqual(list(user.groups.values_list("name", flat=True)), ["Viewer / Analyst"])


class UsernameRuleTests(TestCase):
    def test_usernames_are_unique_ignoring_case(self):
        User.objects.create_user("Tanisha", password=PASSWORD)
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user("tanisha", password=PASSWORD)

    def test_database_blocks_username_change(self):
        user = User.objects.create_user("fixed", password=PASSWORD)
        with self.assertRaises(DatabaseError), transaction.atomic():
            User.objects.filter(pk=user.pk).update(username="changed")

    def test_sign_in_ignores_username_case(self):
        User.objects.create_user("Mixed", password=PASSWORD)
        self.assertTrue(self.client.login(username="mIXED", password=PASSWORD))

    def test_profile_created_automatically(self):
        self.assertTrue(hasattr(User.objects.create_user("p", password=PASSWORD), "profile"))


class SignUpTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.depot = Location.objects.create(code="KHL", name="Khulna Depot", location_type="DEPOT", district="Khulna")
        cls.admin = make_user("boss", roles.ADMIN)

    def base(self, **extra):
        data = {
            "role": roles.COMMUNITY, "username": "newbie", "full_name": "New Person", "email": "new@test.example",
            "password1": "Strong-pass-42", "password2": "Strong-pass-42",
        }
        data.update(extra)
        return data

    def manager_fields(self, **extra):
        return self.base(role=roles.MANAGER, organization="DDM", designation="Storekeeper", staff_id="S-1",
                         assigned_location=self.depot.pk, supervisor_name="Boss", supervisor_contact="boss@ddm",
                         agree="on", **extra)

    def test_community_sign_up_logs_in(self):
        response = self.client.post(reverse("signup"), self.base())
        self.assertRedirects(response, reverse("dashboard"))
        user = User.objects.get(username="newbie")
        self.assertEqual(user.role, roles.COMMUNITY)
        self.assertEqual(user.first_name, "New")
        self.assertTrue(ActivityLog.objects.filter(user=user, action="SIGN_UP").exists())

    def test_taken_username_with_other_case_is_rejected(self):
        make_user("Newbie", roles.COMMUNITY)
        response = self.client.post(reverse("signup"), self.base())
        self.assertContains(response, "This username is taken")

    def test_live_username_check(self):
        make_user("taken", roles.COMMUNITY)
        self.assertFalse(self.client.get(reverse("check_username"), {"username": "TAKEN"}).json()["available"])
        self.assertTrue(self.client.get(reverse("check_username"), {"username": "free_name"}).json()["available"])

    def test_staff_role_needs_its_work_details(self):
        response = self.client.post(reverse("signup"), self.base(role=roles.MANAGER, agree="on"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "is required for this role")
        self.assertFalse(User.objects.filter(username="newbie").exists())

    def test_staff_request_waits_for_admin(self):
        self.client.post(reverse("signup"), self.manager_fields())
        user = User.objects.get(username="newbie")
        self.assertEqual(user.role, roles.COMMUNITY)
        req = RoleRequest.objects.get(user=user)
        self.assertEqual(req.status, RoleRequest.Status.PENDING)
        self.assertEqual(user.profile.assigned_location, self.depot)
        self.assertTrue(Notification.objects.filter(recipient=self.admin, verb="ROLE_PENDING").exists())

    def test_coordinator_needs_letter_or_invite(self):
        data = self.base(role=roles.COORDINATOR, organization="DRO", designation="Coordinator", staff_id="C-1",
                         region="Cox's Bazar", authority_reference="ORD-9", agree="on")
        response = self.client.post(reverse("signup"), data)
        self.assertContains(response, "Upload the letter")
        data["document"] = png_upload("letter.png")
        self.client.post(reverse("signup"), data)
        req = RoleRequest.objects.get(user__username="newbie")
        self.assertEqual(req.document.kind, StoredFile.Kind.DOCUMENT)
        self.assertFalse(req.document.is_public)

    def test_valid_invite_code_approves_immediately(self):
        invite = InviteCode.objects.create(role=roles.MANAGER, created_by=self.admin,
                                           expires_at=timezone.now() + timedelta(days=3))
        self.client.post(reverse("signup"), self.manager_fields(invite_code=invite.code.lower()))
        user = User.objects.get(username="newbie")
        self.assertEqual(user.role, roles.MANAGER)
        invite.refresh_from_db()
        self.assertEqual(invite.used_by, user)
        self.assertEqual(invite.status, "Used")

    def test_invite_for_another_role_or_expired_is_refused(self):
        other = InviteCode.objects.create(role=roles.LOGISTICS, created_by=self.admin,
                                          expires_at=timezone.now() + timedelta(days=3))
        response = self.client.post(reverse("signup"), self.manager_fields(invite_code=other.code))
        self.assertContains(response, "This code is for the Logistics Officer role")
        old = InviteCode.objects.create(role=roles.MANAGER, created_by=self.admin,
                                        expires_at=timezone.now() - timedelta(days=1))
        response = self.client.post(reverse("signup"), self.manager_fields(invite_code=old.code))
        self.assertContains(response, "not valid")

    def test_admin_role_cannot_be_chosen(self):
        response = self.client.post(reverse("signup"), self.base(role=roles.ADMIN))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="newbie").exists())


class ReviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = make_user("boss", roles.ADMIN)
        cls.applicant = make_user("app", roles.COMMUNITY)

    def request(self):
        return services.submit_role_request(self.applicant, role=roles.ANALYST, details={
            "organization": "Uni", "designation": "Researcher", "purpose": "Thesis", "staff_id": "",
            "assigned_location": None, "region": "", "supervisor_name": "", "supervisor_contact": "",
            "authority_reference": "", "fleet_reference": "",
        })

    def test_admin_approves(self):
        req = self.request()
        self.client.login(username="boss", password=PASSWORD)
        self.client.post(reverse("access_request_detail", args=[req.pk]), {"decision": "approve", "note": "ok"})
        self.applicant.refresh_from_db()
        self.assertEqual(self.applicant.role, roles.ANALYST)
        self.assertTrue(Notification.objects.filter(recipient=self.applicant, verb="ROLE_APPROVED").exists())

    def test_admin_declines_with_note(self):
        req = self.request()
        self.client.login(username="boss", password=PASSWORD)
        self.client.post(reverse("access_request_detail", args=[req.pk]), {"decision": "reject", "note": "Unknown org"})
        req.refresh_from_db()
        self.assertEqual(req.status, RoleRequest.Status.REJECTED)
        self.applicant.refresh_from_db()
        self.assertEqual(self.applicant.role, roles.COMMUNITY)

    def test_only_one_pending_request(self):
        self.request()
        self.request()  # the first is withdrawn automatically
        self.assertEqual(RoleRequest.objects.filter(user=self.applicant, status="PENDING").count(), 1)

    def test_non_admin_cannot_review(self):
        req = self.request()
        make_user("mgr", roles.MANAGER)
        self.client.login(username="mgr", password=PASSWORD)
        self.assertEqual(self.client.get(reverse("access_request_detail", args=[req.pk])).status_code, 403)

    def test_private_document_only_for_owner_and_admin(self):
        from core.files import store_upload

        doc = store_upload(png_upload(), kind=StoredFile.Kind.DOCUMENT, user=self.applicant)
        url = reverse("stored_file", args=[doc.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        make_user("other", roles.MANAGER)
        self.client.login(username="other", password=PASSWORD)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.login(username="boss", password=PASSWORD)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_admin_changes_role_and_it_is_logged(self):
        self.client.login(username="boss", password=PASSWORD)
        self.client.post(reverse("user_change_role", args=[self.applicant.pk]), {"role": roles.LOGISTICS})
        self.applicant.refresh_from_db()
        self.assertEqual(self.applicant.role, roles.LOGISTICS)
        self.assertTrue(ActivityLog.objects.filter(action="ROLE_CHANGED", target_user=self.applicant).exists())

    def test_invite_page_creates_code(self):
        self.client.login(username="boss", password=PASSWORD)
        self.client.post(reverse("invite_codes"), {"role": roles.MANAGER, "note": "x", "valid_days": 5})
        self.assertEqual(InviteCode.objects.get().status, "Active")


class ProfileTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.manager = make_user("kamal", roles.MANAGER)
        cls.manager.profile.phone = "01700000000"
        cls.manager.profile.organization = "DDM"
        cls.manager.profile.designation = "Warehouse manager"
        cls.manager.profile.save()
        cls.member = make_user("rumana", roles.COMMUNITY)
        cls.analyst = make_user("tanvir", roles.ANALYST)
        cls.admin = make_user("boss", roles.ADMIN)

    def test_visibility_levels(self):
        self.assertEqual(history.visibility_level(self.manager, self.manager), history.FULL)
        self.assertEqual(history.visibility_level(self.admin, self.manager), history.FULL)
        self.assertEqual(history.visibility_level(self.analyst, self.manager), history.STAFF)
        self.assertEqual(history.visibility_level(self.member, self.manager), history.MEMBER)

    def test_member_sees_less_than_staff(self):
        url = reverse("profile_detail", args=["kamal"])
        self.client.login(username="rumana", password=PASSWORD)
        r = self.client.get(url)
        self.assertContains(r, "DDM")
        self.assertNotContains(r, "Warehouse manager")
        self.assertNotContains(r, "01700000000")
        self.client.login(username="tanvir", password=PASSWORD)
        r = self.client.get(url)
        self.assertContains(r, "Warehouse manager")
        self.assertContains(r, "Stock transactions recorded")
        self.assertNotContains(r, "01700000000")
        self.client.login(username="kamal", password=PASSWORD)
        self.assertContains(self.client.get(url), "01700000000")

    def test_guest_sees_only_people_who_publish(self):
        r = self.client.get(reverse("profile_detail", args=["kamal"]))
        self.assertEqual(r.status_code, 302)

    def test_profile_url_ignores_case_and_joined_date_shows(self):
        self.client.login(username="rumana", password=PASSWORD)
        self.assertContains(self.client.get("/u/KAMAL/"), "Joined")

    def test_edit_profile_with_picture(self):
        self.client.login(username="rumana", password=PASSWORD)
        r = self.client.post(reverse("profile_edit"), {
            "display_name": "Rumana A.", "email": "rumana@test.example", "bio": "Hello", "avatar_upload": png_upload(),
        })
        self.assertRedirects(r, reverse("profile_detail", args=["rumana"]))
        self.member.profile.refresh_from_db()
        self.assertEqual(self.member.profile.avatar.width, 400)  # cropped to a square
        self.assertEqual(self.member.profile.avatar.height, 400)
        self.assertEqual(self.client.get(self.member.profile.avatar.url)["Content-Type"], "image/jpeg")

    def test_edit_page_never_offers_username(self):
        self.client.login(username="rumana", password=PASSWORD)
        self.assertNotContains(self.client.get(reverse("profile_edit")), 'name="username"')

    def test_delete_account_anonymises(self):
        from inventory import services as stock
        from inventory.models import Category, StockTransaction, Supply

        loc = Location.objects.create(code="L", name="L", location_type="DEPOT", district="D")
        sup = Supply.objects.create(sku="B", name="Blanket", category=Category.objects.create(name="S"),
                                    unit="PIECE", tracks_expiry=False)
        stock.receive_stock(supply=sup, location=loc, quantity=5, user=self.manager)
        self.client.login(username="kamal", password=PASSWORD)
        r = self.client.post(reverse("account_delete"), {"confirm_username": "Kamal", "password": PASSWORD})
        self.assertRedirects(r, reverse("home"))
        self.manager.refresh_from_db()
        self.assertFalse(self.manager.is_active)
        self.assertEqual(self.manager.email, "")
        self.assertEqual(self.manager.profile.phone, "")
        self.assertEqual(self.manager.public_name, "Deleted user")
        self.assertEqual(StockTransaction.objects.get().performed_by, self.manager)  # audit trail kept
        self.assertFalse(self.client.login(username="kamal", password=PASSWORD))
        # The username stays reserved.
        r = self.client.post(reverse("signup"), {"role": roles.COMMUNITY, "username": "kamal", "full_name": "X",
                                                 "email": "x@test.example", "password1": "Strong-pass-42",
                                                 "password2": "Strong-pass-42"})
        self.assertContains(r, "This username is taken")

    def test_delete_needs_correct_password(self):
        self.client.login(username="kamal", password=PASSWORD)
        self.client.post(reverse("account_delete"), {"confirm_username": "kamal", "password": "wrong"})
        self.manager.refresh_from_db()
        self.assertTrue(self.manager.is_active)

    def test_failed_sign_in_is_logged(self):
        self.client.post(reverse("login"), {"username": "kamal", "password": "nope"})
        self.assertTrue(ActivityLog.objects.filter(action="SIGN_IN_FAILED", user=self.manager).exists())


class PageTests(TestCase):
    def test_public_pages_need_no_login(self):
        for name in ["home", "about", "post_list", "login", "signup"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_dashboard_requires_login(self):
        response = self.client.get(reverse("dashboard"))
        self.assertRedirects(response, f"{reverse('login')}?next=/dashboard/")

    def test_each_role_gets_a_dashboard(self):
        for i, (role, _) in enumerate(roles.CHOICES):
            make_user(f"user{i}", role)
            self.client.login(username=f"user{i}", password=PASSWORD)
            self.assertEqual(self.client.get(reverse("dashboard")).status_code, 200, role)

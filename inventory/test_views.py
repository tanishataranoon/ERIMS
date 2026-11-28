"""Smoke and permission tests for the inventory pages."""
from datetime import timedelta
from io import StringIO

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts import roles
from core.testing import PASSWORD, make_user

from . import services
from .models import Category, Location, StockBatch, StockTransaction, Supply


class InventoryPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_roles", stdout=StringIO())
        cls.manager = make_user("m", roles.MANAGER)
        cls.viewer = make_user("v", roles.ANALYST)
        cls.nobody = make_user("n", roles.COMMUNITY)
        cls.logistics = make_user("l", roles.LOGISTICS)
        cls.loc = Location.objects.create(code="L1", name="Loc One", location_type="DEPOT", district="D")
        cls.loc2 = Location.objects.create(code="L2", name="Loc Two", location_type="DEPOT", district="D")
        cat = Category.objects.create(name="Food")
        cls.rice = Supply.objects.create(sku="R1", name="Rice", category=cat, unit="KG", reorder_level=100)
        cls.expiry = timezone.localdate() + timedelta(days=10)
        services.receive_stock(supply=cls.rice, location=cls.loc, quantity=50, expiry_date=cls.expiry)

    def login(self, name):
        self.client.login(username=name, password=PASSWORD)

    def test_read_pages_load_for_viewer(self):
        self.login("v")
        for name, args in [
            ("stock_overview", []),
            ("transactions", []),
            ("alerts", []),
            ("supply_detail", [self.rice.pk]),
        ]:
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 200, name)

    def test_community_member_is_denied(self):
        self.login("n")
        self.assertEqual(self.client.get(reverse("stock_overview")).status_code, 403)

    def test_viewer_cannot_open_stock_forms(self):
        self.login("v")
        for name in ["receive_stock", "dispatch_stock", "transfer_stock", "adjust_stock", "write_off_stock"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 403, name)

    def test_manager_can_open_stock_forms(self):
        self.login("m")
        for name in ["receive_stock", "dispatch_stock", "transfer_stock", "adjust_stock", "write_off_stock"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)

    def test_manager_receives_stock(self):
        self.login("m")
        response = self.client.post(
            reverse("receive_stock"),
            {
                "supply": self.rice.pk,
                "location": self.loc2.pk,
                "quantity": 200,
                "expiry_date": (timezone.localdate() + timedelta(days=90)).isoformat(),
            },
        )
        self.assertRedirects(response, reverse("transactions"))
        self.assertEqual(services.available_quantity(self.rice, self.loc2), 200)

    def test_too_large_dispatch_shows_error_and_changes_nothing(self):
        self.login("m")
        response = self.client.post(
            reverse("dispatch_stock"), {"supply": self.rice.pk, "location": self.loc.pk, "quantity": 9999}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Not enough usable")
        self.assertEqual(services.available_quantity(self.rice, self.loc), 50)

    def test_alerts_show_low_stock_and_expiring(self):
        self.login("v")
        response = self.client.get(reverse("alerts"))
        self.assertContains(response, "Loc One")
        self.assertContains(response, "Rice")

    def test_transactions_filter_by_type(self):
        self.login("v")
        response = self.client.get(reverse("transactions") + "?type=RECEIVED")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(StockTransaction.objects.filter(transaction_type="RECEIVED").count(), 1)

    def test_logistics_can_move_but_not_receive(self):
        self.login("l")
        self.assertEqual(self.client.get(reverse("transfer_stock")).status_code, 200)
        self.assertEqual(self.client.get(reverse("dispatch_stock")).status_code, 200)
        self.assertEqual(self.client.get(reverse("receive_stock")).status_code, 403)
        self.assertEqual(self.client.get(reverse("adjust_stock")).status_code, 403)

    def test_map_loads(self):
        self.login("v")
        self.assertContains(self.client.get(reverse("stock_map")), "Supply map")

    def test_csv_exports_and_are_logged(self):
        from accounts.models import ActivityLog

        self.login("v")
        response = self.client.get(reverse("export_stock"))
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        self.assertIn("Rice", response.content.decode("utf-8"))
        response = self.client.get(reverse("export_transactions") + "?type=RECEIVED")
        self.assertIn("Received", response.content.decode("utf-8"))
        self.assertEqual(ActivityLog.objects.filter(user=self.viewer, action="EXPORT").count(), 2)

    def test_community_member_cannot_export(self):
        self.login("n")
        self.assertEqual(self.client.get(reverse("export_stock")).status_code, 403)

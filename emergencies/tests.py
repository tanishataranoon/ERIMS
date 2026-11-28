"""Tests for the readiness check, transfer execution and the emergency pages."""
from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts import roles
from core.testing import PASSWORD, make_user
from inventory import services
from inventory.models import Category, Location, StockBatch, StockTransaction, Supply

from . import readiness
from .models import EmergencyEvent, EventRequirement


class ReadinessTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user("tester", password="x")
        cls.target = Location.objects.create(code="T", name="Target", location_type="RELIEF_CENTER", district="D")
        cls.depot_a = Location.objects.create(code="A", name="Depot A", location_type="DEPOT", district="D")
        cls.depot_b = Location.objects.create(code="B", name="Depot B", location_type="DEPOT", district="D")
        cat = Category.objects.create(name="Water")
        cls.water = Supply.objects.create(sku="W1", name="Water", category=cat, unit="LITRE", reorder_level=100)
        today = timezone.localdate()
        cls.soon = today + timedelta(days=20)
        cls.later = today + timedelta(days=200)
        services.receive_stock(supply=cls.water, location=cls.target, quantity=1000, expiry_date=cls.later)
        services.receive_stock(supply=cls.water, location=cls.depot_a, quantity=2000, expiry_date=cls.later)
        services.receive_stock(supply=cls.water, location=cls.depot_b, quantity=1500, expiry_date=cls.soon)
        cls.event = EmergencyEvent.objects.create(
            name="Test cyclone", event_type="CYCLONE", status="ACTIVE", response_location=cls.target
        )
        cls.req = EventRequirement.objects.create(event=cls.event, supply=cls.water, quantity_required=4000)

    def test_gap_and_plan(self):
        row = readiness.evaluate(self.event).rows[0]
        self.assertEqual(row.plan.at_target, 1000)
        self.assertEqual(row.plan.gap, 3000)
        # Depot B holds the earliest-expiring stock, so it is used first.
        self.assertEqual(row.moves[0]["location"], self.depot_b)
        # Each depot keeps its reorder level (100): B can give 1400, A gives the rest.
        self.assertEqual(row.plan.covered, 3000)
        self.assertEqual(row.status, "TRANSFER")

    def test_shortage_needs_procurement(self):
        self.req.quantity_required = 20000
        self.req.save()
        row = readiness.evaluate(self.event).rows[0]
        self.assertEqual(row.status, "PROCURE")
        self.assertGreater(row.plan.missing, 0)

    def test_expired_stock_is_ignored(self):
        StockBatch.objects.filter(location=self.depot_b).update(expiry_date=timezone.localdate() - timedelta(days=1))
        row = readiness.evaluate(self.event).rows[0]
        self.assertTrue(all(m["location"] != self.depot_b for m in row.moves))

    def test_execute_transfers_moves_stock_and_reaches_ready(self):
        done = readiness.execute_transfers(self.event, self.user)
        self.assertTrue(done)
        self.assertEqual(services.available_quantity(self.water, self.target), 4000)
        self.assertEqual(readiness.evaluate(self.event).rows[0].status, "READY")
        txns = StockTransaction.objects.filter(emergency_event=self.event, transaction_type="TRANSFERRED")
        self.assertTrue(txns.exists())

    def test_execute_when_nothing_to_do(self):
        readiness.execute_transfers(self.event, self.user)
        self.assertEqual(readiness.execute_transfers(self.event, self.user), [])


class EmergencyPageTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("setup_roles", stdout=StringIO())
        cls.coordinator = make_user("c", roles.COORDINATOR)
        cls.manager = make_user("m", roles.MANAGER)
        cls.viewer = make_user("v", roles.ANALYST)
        cls.target = Location.objects.create(code="T", name="Target", location_type="RELIEF_CENTER", district="D")
        cat = Category.objects.create(name="Food")
        cls.rice = Supply.objects.create(sku="R1", name="Rice", category=cat, unit="KG", reorder_level=10)
        cls.event = EmergencyEvent.objects.create(
            name="Flood", event_type="FLOOD", status="ACTIVE", response_location=cls.target
        )

    def test_list_and_detail_load_for_viewer(self):
        self.client.login(username="v", password=PASSWORD)
        self.assertEqual(self.client.get(reverse("emergency_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("emergency_detail", args=[self.event.pk])).status_code, 200)

    def test_viewer_cannot_add_requirement(self):
        self.client.login(username="v", password=PASSWORD)
        url = reverse("requirement_add", args=[self.event.pk])
        response = self.client.post(url, {"supply": self.rice.pk, "quantity_required": 50, "priority": 2})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(EventRequirement.objects.exists())

    def test_coordinator_can_add_requirement_once(self):
        self.client.login(username="c", password=PASSWORD)
        url = reverse("requirement_add", args=[self.event.pk])
        data = {"supply": self.rice.pk, "quantity_required": 50, "priority": 2}
        self.client.post(url, data)
        self.client.post(url, data)  # duplicate is rejected
        self.assertEqual(EventRequirement.objects.filter(event=self.event).count(), 1)

    def test_manager_cannot_create_event(self):
        self.client.login(username="m", password=PASSWORD)
        self.assertEqual(self.client.get(reverse("emergency_create")).status_code, 403)

    def test_coordinator_can_create_event_with_location(self):
        self.client.login(username="c", password=PASSWORD)
        response = self.client.post(
            reverse("emergency_create"),
            {
                "name": "Cyclone X",
                "event_type": "CYCLONE",
                "severity": "HIGH",
                "status": "ACTIVE",
                "response_location": self.target.pk,
                "start_date": timezone.localdate().isoformat(),
                "latitude": "21.5", "longitude": "92.0",
            },
        )
        self.assertEqual(response.status_code, 302)
        event = EmergencyEvent.objects.get(name="Cyclone X")
        self.assertTrue(event.has_coordinates)
        self.assertEqual(event.created_by, self.coordinator)

    def test_half_coordinates_are_rejected(self):
        self.client.login(username="c", password=PASSWORD)
        response = self.client.post(reverse("emergency_create"), {
            "name": "Half", "event_type": "FLOOD", "severity": "LOW", "status": "PLANNED",
            "response_location": self.target.pk, "start_date": timezone.localdate().isoformat(), "latitude": "21.5",
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(EmergencyEvent.objects.filter(name="Half").exists())

    def test_closed_event_requirements_are_locked(self):
        self.event.status = "CLOSED"
        self.event.save()
        self.client.login(username="c", password=PASSWORD)
        self.client.post(reverse("requirement_add", args=[self.event.pk]),
                         {"supply": self.rice.pk, "quantity_required": 5, "priority": 2})
        self.assertFalse(EventRequirement.objects.exists())

    def test_readiness_csv(self):
        self.client.login(username="v", password=PASSWORD)
        response = self.client.get(reverse("emergency_export", args=[self.event.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertIn("Still missing", response.content.decode("utf-8"))

    def test_viewer_cannot_execute_transfers(self):
        self.client.login(username="v", password=PASSWORD)
        response = self.client.post(reverse("emergency_execute", args=[self.event.pk]))
        self.assertEqual(response.status_code, 403)

from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts import roles
from core.models import Notification
from core.testing import PASSWORD, make_user
from emergencies.models import EmergencyEvent, EventRequirement
from inventory import services
from inventory.models import Category, Location, Supply

from .models import ProcurementRequest

S = ProcurementRequest.Status


class ProcurementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.coordinator = make_user("c", roles.COORDINATOR)
        cls.buyer = make_user("p", roles.PROCUREMENT)
        cls.manager = make_user("m", roles.MANAGER)
        cls.logistics = make_user("l", roles.LOGISTICS)
        cls.hub = Location.objects.create(code="H", name="Hub", location_type="RELIEF_CENTER", district="D")
        cls.depot = Location.objects.create(code="D", name="Depot", location_type="DEPOT", district="D")
        cat = Category.objects.create(name="Medical")
        cls.ors = Supply.objects.create(sku="ORS", name="ORS", category=cat, unit="PACK", reorder_level=100)
        services.receive_stock(supply=cls.ors, location=cls.depot, quantity=300,
                               expiry_date=timezone.localdate() + timedelta(days=100))
        cls.event = EmergencyEvent.objects.create(name="Cyclone", event_type="CYCLONE", status="ACTIVE",
                                                  response_location=cls.hub)
        EventRequirement.objects.create(event=cls.event, supply=cls.ors, quantity_required=1000)

    def login(self, name):
        self.client.login(username=name, password=PASSWORD)

    def test_raise_from_event_creates_missing_quantity_once(self):
        self.login("c")
        self.client.post(reverse("procurement_from_event", args=[self.event.pk]))
        self.client.post(reverse("procurement_from_event", args=[self.event.pk]))  # no duplicate
        req = ProcurementRequest.objects.get()
        # 1000 needed, depot can give 200 (keeps 100 for its reorder level) -> 800 missing
        self.assertEqual(req.quantity, 800)
        self.assertEqual(req.deliver_to, self.hub)
        self.assertTrue(Notification.objects.filter(recipient=self.buyer, verb="PROCUREMENT").exists())

    def test_full_lifecycle_books_stock(self):
        req = ProcurementRequest.objects.create(supply=self.ors, quantity=800, deliver_to=self.hub,
                                                emergency_event=self.event, created_by=self.coordinator)
        self.login("p")
        self.client.post(reverse("procurement_order", args=[req.pk]), {"supplier": "Padma Ltd"})
        req.refresh_from_db()
        self.assertEqual(req.status, S.ORDERED)
        self.assertEqual(req.handled_by, self.buyer)
        # Procurement officers can't book stock; managers can.
        self.assertEqual(self.client.post(reverse("procurement_receive", args=[req.pk]), {"quantity": 800}).status_code, 403)
        self.login("m")
        self.client.post(reverse("procurement_receive", args=[req.pk]), {
            "quantity": 800, "expiry_date": (timezone.localdate() + timedelta(days=200)).isoformat()})
        req.refresh_from_db()
        self.assertEqual(req.status, S.RECEIVED)
        self.assertEqual(services.available_quantity(self.ors, self.hub), 800)
        self.assertTrue(self.ors.transactions.filter(reference=req.reference, transaction_type="RECEIVED").exists())

    def test_receive_without_expiry_fails_cleanly(self):
        req = ProcurementRequest.objects.create(supply=self.ors, quantity=10, deliver_to=self.hub,
                                                created_by=self.coordinator)
        self.login("m")
        self.client.post(reverse("procurement_receive", args=[req.pk]), {"quantity": 10})
        req.refresh_from_db()
        self.assertEqual(req.status, S.OPEN)
        self.assertEqual(services.available_quantity(self.ors, self.hub), 0)

    def test_logistics_cannot_raise_but_can_view(self):
        self.login("l")
        self.assertEqual(self.client.get(reverse("procurement_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("procurement_create")).status_code, 403)

    def test_logistics_can_execute_transfer_plan(self):
        self.login("l")
        self.client.post(reverse("emergency_execute", args=[self.event.pk]))
        self.assertEqual(services.available_quantity(self.ors, self.hub), 200)

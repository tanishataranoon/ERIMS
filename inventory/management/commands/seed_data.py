"""
Load realistic demo data: 5 sites (with map coordinates), 5 categories, 12 supplies,
stock batches (some low, some expiring, one expired), 2 emergencies, 30 days of
stock movements, procurement requests, and (with --with-users) one demo user per
role plus blog posts, threaded comments, milestones and invite codes.

    python manage.py seed_data                 # stock data only
    python manage.py seed_data --with-users    # also demo users, blog and community data
    python manage.py seed_data --reset         # wipe stock, transactions, events and procurement first

Safe to run more than once: stock is only loaded if there are no batches yet,
and blog content only if there are no posts yet.
"""
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts import roles
from emergencies.models import EmergencyEvent, EventRequirement
from procurement.models import ProcurementRequest

from ._demo_content import load_community_content, load_demo_users
from inventory import services
from inventory.models import Category, Location, StockBatch, StockTransaction, Supply

LOCATIONS = [
    # code, name, type, district, latitude, longitude
    ("DHK-CW", "Dhaka Central Warehouse", "WAREHOUSE", "Dhaka", 23.7639, 90.3889),
    ("CTG-RD", "Chattogram Regional Depot", "DEPOT", "Chattogram", 22.3569, 91.7832),
    ("KHL-RD", "Khulna Regional Depot", "DEPOT", "Khulna", 22.8456, 89.5403),
    ("SYL-RD", "Sylhet Regional Depot", "DEPOT", "Sylhet", 24.8949, 91.8687),
    ("CXB-RC", "Cox's Bazar Relief Center", "RELIEF_CENTER", "Cox's Bazar", 21.4272, 92.0058),
]

CATEGORIES = [
    ("Water", "Drinking water and purification"),
    ("Food", "Dry rations and staple food"),
    ("Medical", "Medicine and first aid"),
    ("Shelter", "Tarpaulins, tents and blankets"),
    ("Hygiene", "Hygiene and sanitation kits"),
]

SUPPLIES = [
    # sku, name, category, unit, reorder_level, tracks_expiry
    ("WAT-001", "Drinking Water", "Water", "LITRE", 2000, True),
    ("WAT-002", "Water Purification Tablets", "Water", "PACK", 500, True),
    ("FOD-001", "Rice", "Food", "KG", 1000, True),
    ("FOD-002", "Lentils (Dal)", "Food", "KG", 400, True),
    ("FOD-003", "Dry Food Pack", "Food", "PACK", 500, True),
    ("MED-001", "First Aid Kit", "Medical", "PIECE", 100, True),
    ("MED-002", "Oral Rehydration Salts (ORS)", "Medical", "PACK", 1000, True),
    ("MED-003", "Paracetamol 500mg (strip)", "Medical", "PACK", 500, True),
    ("SHL-001", "Tarpaulin Sheet", "Shelter", "PIECE", 200, False),
    ("SHL-002", "Blanket", "Shelter", "PIECE", 300, False),
    ("SHL-003", "Family Tent", "Shelter", "PIECE", 50, False),
    ("HYG-001", "Hygiene Kit", "Hygiene", "PIECE", 150, False),
]

# location code -> list of (sku, quantity, days until expiry or None)
STOCK = {
    "DHK-CW": [
        ("WAT-001", 6000, 300), ("WAT-002", 2000, 400), ("FOD-001", 4000, 240), ("FOD-002", 1500, 200),
        ("FOD-003", 1500, 25), ("FOD-003", 1000, 150), ("MED-001", 300, 500), ("MED-002", 4000, 365),
        ("MED-003", 1500, 18), ("SHL-001", 800, None), ("SHL-002", 900, None), ("SHL-003", 150, None),
        ("HYG-001", 500, None),
    ],
    "CTG-RD": [
        ("WAT-001", 4000, 200), ("FOD-001", 2500, 180), ("FOD-002", 600, 160), ("FOD-003", 900, 90),
        ("MED-001", 200, 400), ("MED-002", 2500, 10), ("SHL-001", 400, None), ("SHL-002", 500, None),
        ("HYG-001", 250, None),
    ],
    "KHL-RD": [
        ("WAT-001", 2500, 150), ("FOD-001", 1800, 120), ("FOD-003", 300, 60), ("MED-001", 80, 300),
        ("MED-002", 900, 200), ("SHL-001", 150, None), ("SHL-002", 350, None),
    ],
    "SYL-RD": [
        ("WAT-001", 1500, 220), ("WAT-002", 300, 28), ("FOD-001", 1200, 200), ("MED-001", 60, 250),
        ("SHL-002", 200, None), ("SHL-003", 40, None),
    ],
    # The cyclone-hit relief center is short on several items.
    # Numbers match the readiness example in the proposal slides:
    # water 7,500 / 10,000 (short), rice 5,500 / 5,000 (ready),
    # first aid kits 320 / 500 (short), blankets 700 + 200 transferred = 900 / 800 (ready).
    "CXB-RC": [
        ("WAT-001", 5000, 120), ("WAT-001", 2500, 60), ("FOD-001", 3000, 90), ("FOD-001", 2500, 150),
        ("FOD-003", 200, 12), ("MED-001", 320, 180), ("MED-002", 600, 150), ("SHL-001", 120, None),
        ("SHL-002", 700, None),
    ],
}

# One already-expired batch so expiry alerts have something to show.
EXPIRED_STOCK = [("KHL-RD", "MED-003", 200, -5)]

EVENTS = [
    {
        "name": "Cyclone Response — Cox's Bazar",
        "event_type": "CYCLONE",
        "severity": "HIGH",
        "status": "ACTIVE",
        "location": "CXB-RC",
        "affected_area": "Cox's Bazar Sadar, Teknaf, Ukhia",
        "coords": (20.9500, 92.2300),
        "description": "Cyclone landfall expected within 48 hours. Pre-positioning relief supplies.",
        "requirements": [
            ("WAT-001", 10000, 1), ("FOD-001", 5000, 1), ("MED-001", 500, 1), ("SHL-002", 800, 2),
            ("MED-002", 6000, 1), ("SHL-001", 1400, 2), ("FOD-003", 2000, 2), ("HYG-001", 300, 3),
        ],
    },
    {
        "name": "Flash Flood Preparedness — Sylhet",
        "event_type": "FLOOD",
        "severity": "MEDIUM",
        "status": "PLANNED",
        "location": "SYL-RD",
        "affected_area": "Sunamganj, Companiganj",
        "coords": (25.0658, 91.3950),
        "description": "Monsoon flash-flood preparedness stock target.",
        "requirements": [
            ("WAT-001", 4000, 1), ("WAT-002", 1000, 1), ("FOD-001", 2000, 1), ("MED-001", 150, 2),
            ("SHL-003", 100, 2),
        ],
    },
]

class Command(BaseCommand):
    help = "Load demo data for ERIMS."

    def add_arguments(self, parser):
        parser.add_argument("--with-users", action="store_true",
                            help="Create one demo user per role, plus blog posts, comments and invite codes.")
        parser.add_argument("--password", default="Erims@2026", help="Password for demo users.")
        parser.add_argument("--reset", action="store_true",
                            help="Delete stock, transactions, events and procurement first.")

    @transaction.atomic
    def handle(self, *args, **opts):
        if opts["reset"]:
            ProcurementRequest.objects.all().delete()
            StockTransaction.objects.all().delete()
            StockBatch.objects.all().delete()
            EmergencyEvent.objects.all().delete()
            self.stdout.write(self.style.WARNING("Deleted existing stock, transactions, events and procurement."))

        call_command("setup_roles", stdout=self.stdout)

        locations = {}
        for code, name, ltype, district, lat, lng in LOCATIONS:
            locations[code], _ = Location.objects.get_or_create(
                code=code, defaults={"name": name, "location_type": ltype, "district": district}
            )
            if locations[code].latitude is None:
                Location.objects.filter(pk=locations[code].pk).update(latitude=lat, longitude=lng)

        categories = {}
        for name, desc in CATEGORIES:
            categories[name], _ = Category.objects.get_or_create(name=name, defaults={"description": desc})

        supplies = {}
        for sku, name, cat, unit, reorder, expiry in SUPPLIES:
            supplies[sku], _ = Supply.objects.get_or_create(
                sku=sku,
                defaults={
                    "name": name,
                    "category": categories[cat],
                    "unit": unit,
                    "reorder_level": reorder,
                    "tracks_expiry": expiry,
                },
            )
        self.stdout.write(self.style.SUCCESS(f"{len(locations)} locations, {len(supplies)} supplies ready."))

        users = load_demo_users(self.stdout, opts["password"], locations) if opts["with_users"] else {}
        manager = users.get("manager") or users.get("admin")
        coordinator = users.get("coordinator") or users.get("admin")
        logistics = users.get("logistics") or users.get("admin")

        if StockBatch.objects.exists():
            self.stdout.write("Stock already exists, so stock and events were skipped (use --reset to reload).")
        else:
            self._load_stock(locations, supplies, manager)
            events = self._load_events(locations, supplies, coordinator)
            self._load_history(locations, supplies, manager, logistics)
            self._load_sample_movements(locations, supplies, events, manager, logistics)
            self._load_procurement(events, users)

        if users:
            load_community_content(self.stdout, users)

        self.stdout.write(
            self.style.SUCCESS(
                f"Database now holds {StockBatch.objects.count()} batches, "
                f"{StockTransaction.objects.count()} transactions, "
                f"{EmergencyEvent.objects.count()} emergency events."
            )
        )

    # ------------------------------------------------------------------
    def _load_stock(self, locations, supplies, user):
        today = timezone.localdate()
        for code, items in STOCK.items():
            for i, (sku, qty, days) in enumerate(items, start=1):
                supply = supplies[sku]
                services.receive_stock(
                    supply=supply,
                    location=locations[code],
                    quantity=qty,
                    user=user,
                    expiry_date=today + timedelta(days=days) if days is not None else None,
                    batch_number=f"{code}-{sku}-{i:02d}",
                    reference="Opening stock",
                )

        # Expired stock can't be "received", so create it as historical opening stock.
        for code, sku, qty, days in EXPIRED_STOCK:
            batch = StockBatch.objects.create(
                supply=supplies[sku],
                location=locations[code],
                batch_number=f"{code}-{sku}-OLD",
                quantity=qty,
                expiry_date=today + timedelta(days=days),
                received_date=today - timedelta(days=365),
            )
            StockTransaction.objects.create(
                transaction_type=StockTransaction.Type.RECEIVED,
                supply=supplies[sku],
                batch=batch,
                quantity=qty,
                to_location=locations[code],
                reference="Opening stock (historical)",
                performed_by=user,
            )

    def _load_events(self, locations, supplies, user):
        events = {}
        for data in EVENTS:
            event = EmergencyEvent.objects.create(
                name=data["name"],
                event_type=data["event_type"],
                severity=data["severity"],
                status=data["status"],
                response_location=locations[data["location"]],
                affected_area=data["affected_area"],
                latitude=data["coords"][0],
                longitude=data["coords"][1],
                description=data["description"],
                created_by=user,
            )
            EventRequirement.objects.bulk_create(
                EventRequirement(event=event, supply=supplies[sku], quantity_required=qty, priority=prio)
                for sku, qty, prio in data["requirements"]
            )
            events[data["location"]] = event
        return events

    def _load_history(self, locations, supplies, manager, logistics):
        """A month of everyday movements at the depots, so the charts have a history to show."""
        today = timezone.localdate()
        plan = [
            # days ago, kind, location, sku, quantity
            (27, "dispatch", "DHK-CW", "FOD-002", 60), (25, "dispatch", "SYL-RD", "FOD-001", 40),
            (24, "receive", "DHK-CW", "HYG-001", 120), (22, "dispatch", "CTG-RD", "SHL-002", 25),
            (21, "transfer", "DHK-CW", "FOD-002", 150), (19, "dispatch", "KHL-RD", "SHL-002", 30),
            (18, "receive", "CTG-RD", "FOD-002", 200), (16, "dispatch", "DHK-CW", "HYG-001", 45),
            (15, "transfer", "DHK-CW", "SHL-001", 80), (13, "dispatch", "SYL-RD", "FOD-001", 35),
            (12, "receive", "DHK-CW", "MED-002", 500), (10, "dispatch", "CTG-RD", "FOD-002", 50),
            (9, "dispatch", "DHK-CW", "SHL-002", 40), (8, "transfer", "DHK-CW", "HYG-001", 60),
            (6, "receive", "SYL-RD", "SHL-002", 100), (5, "dispatch", "KHL-RD", "FOD-001", 55),
            (4, "dispatch", "DHK-CW", "FOD-002", 30), (3, "transfer", "DHK-CW", "SHL-003", 20),
            (2, "dispatch", "CTG-RD", "HYG-001", 25), (1, "receive", "KHL-RD", "HYG-001", 80),
        ]
        targets = {"FOD-002": "CTG-RD", "SHL-001": "KHL-RD", "HYG-001": "SYL-RD", "SHL-003": "SYL-RD"}
        for days, kind, code, sku, qty in plan:
            supply, location = supplies[sku], locations[code]
            when = timezone.now() - timedelta(days=days, hours=(days * 5) % 9)
            if kind == "receive":
                services.receive_stock(
                    supply=supply, location=location, quantity=qty, user=manager,
                    expiry_date=today + timedelta(days=200) if supply.tracks_expiry else None,
                    batch_number=f"{code}-{sku}-R{days:02d}", reference=f"DN-{1000 + days}",
                    reason="Routine replenishment",
                )
                rows = StockTransaction.objects.filter(reference=f"DN-{1000 + days}")
            elif kind == "transfer":
                rows = services.transfer_stock(
                    supply=supply, from_location=location, to_location=locations[targets[sku]], quantity=qty,
                    user=logistics, reference=f"TR-{2000 + days}", reason="Routine rebalancing between depots",
                )
                rows = StockTransaction.objects.filter(pk__in=[r.pk for r in rows])
            else:
                rows = services.dispatch_stock(
                    supply=supply, location=location, quantity=qty, user=logistics,
                    reference=f"DS-{3000 + days}", reason="Distribution to local partners",
                )
                rows = StockTransaction.objects.filter(pk__in=[r.pk for r in rows])
            rows.update(created_at=when)
        # Opening stock arrived before the 30-day window shown on the dashboard.
        StockTransaction.objects.filter(reference__startswith="Opening stock").update(
            created_at=timezone.now() - timedelta(days=40)
        )

    def _load_procurement(self, events, users):
        from emergencies import readiness

        coordinator = users.get("coordinator")
        procurement = users.get("procurement")
        for code, event in events.items():
            report = readiness.evaluate(event)
            short = [row for row in report.rows if row.plan.missing]
            for i, row in enumerate(short[:2]):
                req = ProcurementRequest.objects.create(
                    supply=row.supply, quantity=row.plan.missing, deliver_to=event.response_location,
                    emergency_event=event, priority=row.requirement.priority, created_by=coordinator,
                    needed_by=timezone.localdate() + timedelta(days=5 + i * 3),
                    notes=f"Shortfall from the readiness check for {event.name}.",
                )
                if i == 1 and procurement is not None:
                    req.status = ProcurementRequest.Status.ORDERED
                    req.supplier = "Padma Relief Supplies Ltd."
                    req.expected_date = timezone.localdate() + timedelta(days=4)
                    req.handled_by = procurement
                    req.ordered_at = timezone.now() - timedelta(days=1)
                    req.save()
        self.stdout.write(f"{ProcurementRequest.objects.count()} procurement requests.")

    def _load_sample_movements(self, locations, supplies, events, user, logistics=None):
        cyclone = events["CXB-RC"]
        logistics = logistics or user
        services.transfer_stock(
            supply=supplies["SHL-002"],
            from_location=locations["DHK-CW"],
            to_location=locations["CXB-RC"],
            quantity=200,
            user=logistics,
            emergency_event=cyclone,
            reference="TR-0001",
            reason="Pre-positioning blankets for cyclone response",
        )
        services.dispatch_stock(
            supply=supplies["FOD-003"],
            location=locations["CXB-RC"],
            quantity=50,
            user=logistics,
            emergency_event=cyclone,
            reference="DS-0001",
            reason="Distributed at Teknaf shelter",
        )
        services.write_off_stock(
            batch=StockBatch.objects.get(batch_number="CTG-RD-SHL-001-07"),
            quantity=10,
            transaction_type=StockTransaction.Type.DAMAGED,
            user=user,
            reason="Water damage in storage",
        )

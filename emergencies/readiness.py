"""
Readiness check: compares what an emergency needs with the usable stock at its
response location, then plans transfers from other locations (see planning.py).
"""
from dataclasses import dataclass, field
from collections import defaultdict

from django.db import transaction

from inventory import services
from inventory.models import StockBatch

from . import planning

BADGES = {
    planning.READY: ("Ready", "success"),
    planning.TRANSFER: ("Transfer needed", "warning"),
    planning.PROCURE: ("Procurement needed", "danger"),
}


@dataclass
class RequirementResult:
    requirement: object
    plan: planning.SupplyPlan
    locations: dict                      # {location_id: Location} for every source used
    moves: list = field(default_factory=list)       # one dict per batch to move (for display)
    transfers: list = field(default_factory=list)   # [(Location, quantity)] aggregated per location

    @property
    def supply(self):
        return self.requirement.supply

    @property
    def status(self):
        return self.plan.status

    @property
    def status_label(self):
        return BADGES[self.status][0]

    @property
    def badge(self):
        return BADGES[self.status][1]

    def _pct(self, value):
        required = self.plan.required
        return min(100, round(value * 100 / required)) if required else 100

    @property
    def ready_pct(self):
        return self._pct(self.plan.at_target)

    @property
    def after_pct(self):
        return self._pct(self.plan.at_target + self.plan.covered)

    @property
    def transfer_pct(self):
        return self.after_pct - self.ready_pct

    @property
    def missing_pct(self):
        return 100 - self.after_pct


@dataclass
class ReadinessReport:
    event: object
    rows: list

    @property
    def total(self):
        return len(self.rows)

    @property
    def ready_now(self):
        return sum(1 for r in self.rows if r.status == planning.READY)

    @property
    def ready_after(self):
        return sum(1 for r in self.rows if r.status in (planning.READY, planning.TRANSFER))

    @property
    def pct_now(self):
        return round(self.ready_now * 100 / self.total) if self.total else 0

    @property
    def pct_after(self):
        return round(self.ready_after * 100 / self.total) if self.total else 0

    @property
    def pct_transfer(self):
        return self.pct_after - self.pct_now

    @property
    def needs_procurement(self):
        return sum(1 for r in self.rows if r.status == planning.PROCURE)

    @property
    def has_transfers(self):
        return any(r.transfers for r in self.rows)

    def chart_data(self):
        """Unit-free percentages, so litres, kilograms and pieces can share one chart."""
        return {
            "labels": [r.supply.name for r in self.rows],
            "ready": [r.ready_pct for r in self.rows],
            "transfer": [r.transfer_pct for r in self.rows],
            "missing": [r.missing_pct for r in self.rows],
        }


def evaluate(event):
    """Build the readiness report for one emergency event."""
    requirements = list(event.requirements.select_related("supply"))
    batches = (
        StockBatch.objects.usable()
        .filter(supply_id__in=[r.supply_id for r in requirements], location__is_active=True)
        .select_related("location")
    )
    by_supply = defaultdict(list)
    locations = {}
    for batch in batches:
        by_supply[batch.supply_id].append(batch)
        locations[batch.location_id] = batch.location

    rows = []
    for requirement in requirements:
        stock = by_supply.get(requirement.supply_id, [])
        target_id = event.response_location_id
        at_target = sum(b.quantity for b in stock if b.location_id == target_id)
        sources = [
            planning.BatchInfo(b.id, b.location_id, b.quantity, b.expiry_date)
            for b in stock
            if b.location_id != target_id
        ]
        plan = planning.build_plan(
            required=requirement.quantity_required,
            at_target=at_target,
            batches=sources,
            reorder_level=requirement.supply.reorder_level,
        )
        rows.append(
            RequirementResult(
                requirement=requirement,
                plan=plan,
                locations=locations,
                moves=[
                    {"location": locations[m.location_id], "quantity": m.quantity, "expiry_date": m.expiry_date}
                    for m in plan.moves
                ],
                transfers=[(locations[loc], qty) for loc, qty in plan.transfers_by_location().items()],
            )
        )
    return ReadinessReport(event=event, rows=rows)


@transaction.atomic
def execute_transfers(event, user):
    """
    Carry out the planned transfers. The plan is recalculated at this moment, so it always
    reflects the stock that exists now. All-or-nothing: if any move fails, none are saved.
    Returns a list of (supply, from_location, quantity).
    """
    report = evaluate(event)
    done = []
    for row in report.rows:
        for location, quantity in row.transfers:
            services.transfer_stock(
                supply=row.supply,
                from_location=location,
                to_location=event.response_location,
                quantity=quantity,
                user=user,
                emergency_event=event,
                reason=f"Readiness plan for {event.name}",
            )
            done.append((row.supply, location, quantity))
    return done

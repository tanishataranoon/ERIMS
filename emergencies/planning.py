"""
Transfer planning rules, written in plain Python (no Django imports) so they are
easy to read and to test.

For one required supply at an emergency's response location:

    gap = required - usable stock already at the response location

The plan covers the gap using usable stock at OTHER locations, following three rules:

1. Expired stock is never used (callers only pass usable batches).
2. A source location never gives away stock that would take it below the
   supply's reorder level.
3. Batches are used earliest-expiry first (stock without expiry last), then
   largest batch first, which keeps the number of moves small.

Whatever the plan cannot cover is "missing" and needs procurement.
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

READY = "READY"          # response location already holds enough
TRANSFER = "TRANSFER"    # gap can be fully covered by transfers
PROCURE = "PROCURE"      # gap cannot be covered; more stock must be bought or donated


@dataclass(frozen=True)
class BatchInfo:
    batch_id: int
    location_id: int
    quantity: int
    expiry_date: Optional[date] = None


@dataclass(frozen=True)
class Move:
    batch_id: int
    location_id: int
    quantity: int
    expiry_date: Optional[date] = None


@dataclass
class SupplyPlan:
    required: int
    at_target: int
    gap: int
    moves: list = field(default_factory=list)
    covered: int = 0
    missing: int = 0
    held_back: int = 0  # stock elsewhere that was kept back to protect source reorder levels

    @property
    def status(self):
        if self.gap == 0:
            return READY
        if self.missing == 0:
            return TRANSFER
        return PROCURE

    def transfers_by_location(self):
        """{location_id: quantity}, in the order the locations are first used."""
        totals = {}
        for move in self.moves:
            totals[move.location_id] = totals.get(move.location_id, 0) + move.quantity
        return totals


def _priority(batch):
    return (
        batch.expiry_date is None,          # batches with an expiry date first
        batch.expiry_date or date.max,      # earliest expiry first
        -batch.quantity,                    # then the biggest batch
        batch.batch_id,
    )


def build_plan(*, required, at_target, batches, reorder_level=0):
    """
    required       quantity the emergency needs at the response location
    at_target      usable quantity already at the response location
    batches        usable BatchInfo objects at OTHER locations
    reorder_level  the supply's reorder level (protected at every source location)
    """
    gap = max(required - at_target, 0)

    stock_at = {}
    for batch in batches:
        stock_at[batch.location_id] = stock_at.get(batch.location_id, 0) + batch.quantity
    giveable = {loc: max(total - reorder_level, 0) for loc, total in stock_at.items()}
    protected = sum(stock_at.values()) - sum(giveable.values())

    plan = SupplyPlan(required=required, at_target=at_target, gap=gap)
    remaining = gap
    for batch in sorted(batches, key=_priority):
        if remaining <= 0:
            break
        take = min(batch.quantity, remaining, giveable[batch.location_id])
        if take <= 0:
            continue
        plan.moves.append(Move(batch.batch_id, batch.location_id, take, batch.expiry_date))
        giveable[batch.location_id] -= take
        remaining -= take

    plan.covered = gap - remaining
    plan.missing = remaining
    plan.held_back = min(remaining, protected)
    return plan

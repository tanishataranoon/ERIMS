"""Tests for the transfer planning rules. These need no database."""
import unittest
from datetime import date, timedelta

from emergencies.planning import PROCURE, READY, TRANSFER, BatchInfo, build_plan

TODAY = date(2026, 10, 15)


def d(n):
    return TODAY + timedelta(days=n)


class BuildPlanTests(unittest.TestCase):
    def test_ready_when_target_already_has_enough(self):
        plan = build_plan(required=500, at_target=600, batches=[BatchInfo(1, 2, 900, d(30))])
        self.assertEqual(plan.status, READY)
        self.assertEqual(plan.gap, 0)
        self.assertEqual(plan.moves, [])

    def test_earliest_expiry_is_used_first(self):
        batches = [BatchInfo(1, 2, 1000, d(200)), BatchInfo(2, 3, 1000, d(20))]
        plan = build_plan(required=1000, at_target=0, batches=batches)
        self.assertEqual([m.batch_id for m in plan.moves], [2])
        self.assertEqual(plan.status, TRANSFER)

    def test_stock_without_expiry_is_used_last(self):
        batches = [BatchInfo(1, 2, 500, None), BatchInfo(2, 3, 500, d(300))]
        plan = build_plan(required=500, at_target=0, batches=batches)
        self.assertEqual([m.batch_id for m in plan.moves], [2])

    def test_same_expiry_uses_the_larger_batch_first(self):
        batches = [BatchInfo(1, 2, 100, d(50)), BatchInfo(2, 3, 400, d(50))]
        plan = build_plan(required=300, at_target=0, batches=batches)
        self.assertEqual([(m.batch_id, m.quantity) for m in plan.moves], [(2, 300)])

    def test_partial_take_from_last_batch(self):
        batches = [BatchInfo(1, 2, 300, d(10)), BatchInfo(2, 3, 900, d(60))]
        plan = build_plan(required=1000, at_target=0, batches=batches)
        self.assertEqual([(m.batch_id, m.quantity) for m in plan.moves], [(1, 300), (2, 700)])
        self.assertEqual(plan.covered, 1000)
        self.assertEqual(plan.missing, 0)

    def test_gap_is_reduced_by_stock_already_at_target(self):
        plan = build_plan(required=1000, at_target=400, batches=[BatchInfo(1, 2, 5000, d(90))])
        self.assertEqual(plan.gap, 600)
        self.assertEqual(plan.moves[0].quantity, 600)

    def test_missing_stock_needs_procurement(self):
        plan = build_plan(required=10000, at_target=1000, batches=[BatchInfo(1, 2, 6500, d(90))])
        self.assertEqual(plan.gap, 9000)
        self.assertEqual(plan.covered, 6500)
        self.assertEqual(plan.missing, 2500)
        self.assertEqual(plan.status, PROCURE)

    def test_no_sources_at_all(self):
        plan = build_plan(required=50, at_target=0, batches=[])
        self.assertEqual(plan.missing, 50)
        self.assertEqual(plan.status, PROCURE)

    def test_source_location_keeps_its_reorder_level(self):
        # Location 2 holds 1000 and must keep 400, so it can give at most 600.
        plan = build_plan(required=1000, at_target=0, batches=[BatchInfo(1, 2, 1000, d(30))], reorder_level=400)
        self.assertEqual(plan.covered, 600)
        self.assertEqual(plan.missing, 400)
        self.assertEqual(plan.held_back, 400)
        self.assertEqual(plan.status, PROCURE)

    def test_reorder_level_applies_per_location_across_batches(self):
        batches = [BatchInfo(1, 2, 300, d(10)), BatchInfo(2, 2, 300, d(20))]
        plan = build_plan(required=1000, at_target=0, batches=batches, reorder_level=200)
        self.assertEqual(plan.transfers_by_location(), {2: 400})

    def test_transfers_by_location_adds_up_batches(self):
        batches = [BatchInfo(1, 2, 300, d(10)), BatchInfo(2, 3, 300, d(20)), BatchInfo(3, 2, 300, d(30))]
        plan = build_plan(required=800, at_target=0, batches=batches)
        self.assertEqual(plan.transfers_by_location(), {2: 500, 3: 300})

    def test_demo_scenario_numbers(self):
        # Mirrors the proposal's cyclone example: water 7,500 of 10,000 -> short.
        batches = [BatchInfo(1, 2, 2500, d(240)), BatchInfo(2, 3, 2000, d(45)), BatchInfo(3, 4, 1500, d(20))]
        plan = build_plan(required=10000, at_target=1000, batches=batches)
        self.assertEqual(plan.covered, 6000)
        self.assertEqual(plan.missing, 3000)
        self.assertEqual([m.batch_id for m in plan.moves], [3, 2, 1])


if __name__ == "__main__":
    unittest.main()

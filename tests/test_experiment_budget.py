"""Budget reservations: caps, in-flight calls and exactly-once settlement."""
import tempfile
import unittest
from pathlib import Path

from supervisor.experiment.budget import (
    Budget, BudgetCaps, BudgetExhausted, LiveRefused, SettlementError,
)
from supervisor.experiment.persistence import Store
from supervisor.experiment.util import FixedClock


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        self.clock = FixedClock()
        self.store = Store(root / "run.sqlite3", artifact_root=root / "objects",
                           clock=self.clock)
        self.store.create_run("run-1", {"schema": "test/v1"}, "FROZEN")

    def tearDown(self):
        self.store.close()
        self.directory.cleanup()

    def budget(self, **caps):
        caps.setdefault("max_concurrent", None)
        return Budget(self.store, "run-1", caps=BudgetCaps(**caps),
                      clock=self.clock)

    def test_calls_include_settled_and_in_flight(self):
        budget = self.budget(max_calls=2)
        first = budget.reserve(10, 5)
        second = budget.reserve(10, 5)
        with self.assertRaises(BudgetExhausted):
            budget.reserve(1, 1)
        budget.settle(first, 8, 3)
        with self.assertRaises(BudgetExhausted):
            budget.reserve(1, 1)
        budget.release(second, reason="429")
        budget.reserve(1, 1)  # released work frees its slot

    def test_settlement_is_exactly_once(self):
        budget = self.budget(max_calls=1)
        reservation = budget.reserve(10, 5)
        budget.settle(reservation, 8, 3, usd=0.01)
        self.assertEqual(budget.settle(reservation, 8, 3, usd=0.01)["status"],
                         "settled")
        with self.assertRaises(SettlementError):
            budget.settle(reservation, 9, 3)

    def test_released_reservation_cannot_be_settled(self):
        budget = self.budget()
        reservation = budget.reserve(10, 5)
        budget.release(reservation, reason="confirmed 429")
        with self.assertRaises(SettlementError):
            budget.settle(reservation, 1, 1)
        self.assertEqual(budget.release(reservation)["status"], "released")

    def test_uncertain_reservation_is_kept_until_reconciled(self):
        budget = self.budget(max_calls=1)
        reservation = budget.reserve(100, 20)
        budget.mark_uncertain(reservation)
        with self.assertRaises(BudgetExhausted):
            budget.reserve(1, 1)
        snapshot = budget.snapshot()
        self.assertEqual(snapshot["used"]["in_flight"], 1)
        self.assertEqual(snapshot["used"]["input_tokens"], 100)
        budget.reconcile(reservation, 90, 12)
        self.assertEqual(budget.snapshot()["used"]["input_tokens"], 90)
        with self.assertRaises(BudgetExhausted):
            budget.reserve(1, 1)

    def test_one_large_request_at_a_time_by_default(self):
        budget = Budget(self.store, "run-1", caps=BudgetCaps(), clock=self.clock)
        first = budget.reserve(10, 5)
        with self.assertRaises(BudgetExhausted):
            budget.reserve(10, 5)
        budget.settle(first, 10, 5)

    def test_token_and_spend_caps(self):
        budget = self.budget(max_input_tokens=100, max_output_tokens=50,
                             max_usd=1.0)
        budget.reserve(60, 20, estimated_usd=0.4)
        with self.assertRaises(BudgetExhausted):
            budget.reserve(50, 10, estimated_usd=0.1)
        with self.assertRaises(BudgetExhausted):
            budget.reserve(10, 40, estimated_usd=0.1)
        with self.assertRaises(BudgetExhausted):
            budget.reserve(10, 10, estimated_usd=0.7)

    def test_deadline_blocks_new_reservations(self):
        budget = self.budget(stop_at_utc="2026-12-16T00:00:00Z")
        with self.assertRaises(BudgetExhausted):
            budget.reserve(1, 1)

    def test_live_call_requires_an_authorized_envelope(self):
        budget = Budget(self.store, "run-1", caps=BudgetCaps(max_calls=1),
                        live=True, allow_live=False, clock=self.clock)
        with self.assertRaises(LiveRefused):
            budget.reserve(1, 1)
        allowed = Budget(self.store, "run-1", caps=BudgetCaps(max_calls=1),
                         live=True, allow_live=True, clock=self.clock)
        self.assertTrue(allowed.reserve(1, 1))

    def test_negative_reservation_is_refused(self):
        with self.assertRaises(Exception):
            self.budget().reserve(-1, 1)


if __name__ == "__main__":
    unittest.main()

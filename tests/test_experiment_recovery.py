"""Recovery: condition classification, policy and idempotent application."""
import unittest

from supervisor.experiment.manifest import freeze_manifest
from supervisor.experiment.recovery import (
    MissingCacheEntry, OutboundRefused, RecoveryController, RecoveryError,
    RecoveryPorts, ReplayGuard, RetriesExhausted, classify, decide,
)

from experiment_helpers import tiny_plan


class ClassifyTests(unittest.TestCase):
    def test_each_recorded_failure_maps_to_a_condition(self):
        cases = [
            ({"http_status": 429}, "confirmed_429"),
            ({"usage_missing": True}, "transport_uncertain"),
            ({"transport_lost": True}, "transport_uncertain"),
            ({"finish_reason": "length"}, "truncated_output"),
            ({"malformed": True}, "malformed_output"),
            ({"citation_valid": False}, "invalid_citation"),
            ({"secret_leaked": True}, "hidden_state_exposure"),
            ({"candidate_changed": True}, "candidate_advanced"),
            ({"worker_alive": False}, "worker_crash"),
            ({"lease_expired": True}, "stale_lease"),
            ({"deadline_reached": True}, "deadline"),
            ({"budget_exhausted": True}, "budget_exhausted"),
            ({"stopped": True}, "stop"),
        ]
        for record, condition in cases:
            self.assertEqual(classify(record), condition, record)

    def test_priority_puts_leakage_before_everything(self):
        self.assertEqual(classify({"secret_leaked": True, "citation_valid": False,
                                   "deadline_reached": True}),
                         "hidden_state_exposure")
        self.assertEqual(classify({"http_status": 429, "finish_reason": "length"}),
                         "confirmed_429")

    def test_an_unrecorded_failure_is_an_error(self):
        with self.assertRaises(RecoveryError):
            classify({"status": "mystery"})
        with self.assertRaises(RecoveryError):
            decide("mystery")


class PolicyTests(unittest.TestCase):
    def test_429_releases_and_allows_a_bounded_retry(self):
        decision = decide("confirmed_429")
        self.assertTrue(decision.release_reservation)
        self.assertTrue(decision.retry_allowed)
        self.assertEqual(decision.max_retries, 2)
        self.assertFalse(decision.keep_reservation)

    def test_transport_loss_keeps_the_reservation(self):
        decision = decide("transport_uncertain")
        self.assertTrue(decision.keep_reservation)
        self.assertFalse(decision.release_reservation)
        self.assertFalse(decision.retry_allowed)

    def test_leakage_freezes_dispatch_and_quarantines(self):
        decision = decide("hidden_state_exposure")
        self.assertTrue(decision.quarantine)
        self.assertTrue(decision.freeze_dispatch)
        self.assertFalse(decision.admit_new)

    def test_deadline_and_stop_archive_partial_work(self):
        for condition in ("deadline", "budget_exhausted", "stop"):
            decision = decide(condition)
            self.assertFalse(decision.admit_new)
            self.assertTrue(decision.archive)

    def test_candidate_advance_suppresses_the_stale_delivery(self):
        decision = decide("candidate_advanced")
        self.assertTrue(decision.suppress_delivery)
        self.assertTrue(decision.archive)


class ApplyTests(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.ports = RecoveryPorts(
            release_reservation=lambda subject: self.log.append(("release", subject)),
            mark_uncertain=lambda subject: self.log.append(("uncertain", subject)),
            archive_result=lambda subject: self.log.append(("archive", subject)),
            reschedule=lambda subject: self.log.append(("reschedule", subject)),
            quarantine=lambda subject: self.log.append(("quarantine", subject)),
            freeze_dispatch=lambda subject: self.log.append(("freeze", subject)),
            stop_admission=lambda subject: self.log.append(("stop", subject)),
            suppress_delivery=lambda subject: self.log.append(("suppress", subject)),
            record_incomplete=lambda subject: self.log.append(("incomplete", subject)),
            reconcile=lambda subject: self.log.append(("reconcile", subject)),
        )
        self.controller = RecoveryController()

    def test_applying_a_decision_twice_has_one_effect(self):
        decision = decide("confirmed_429")
        first = self.controller.apply(decision, self.ports, "req-1")
        second = self.controller.apply(decision, self.ports, "req-1")
        self.assertTrue(first["applied"])
        self.assertFalse(second["applied"])
        self.assertEqual(self.log, [("release", "req-1")])

    def test_transport_loss_reconciles_without_resending(self):
        self.controller.handle({"transport_lost": True}, self.ports, "req-2")
        self.assertEqual(self.log, [("uncertain", "req-2"),
                                    ("reconcile", "req-2")])

    def test_retry_allowance_is_per_request_hash(self):
        self.assertEqual(self.controller.register_retry("hash"), 1)
        self.assertEqual(self.controller.register_retry("hash"), 2)
        with self.assertRaises(RetriesExhausted):
            self.controller.register_retry("hash")
        self.assertEqual(self.controller.register_retry("other"), 1)
        self.assertEqual(self.controller.retries_used("hash"), 2)

    def test_resume_is_checked_against_the_frozen_manifest(self):
        frozen = freeze_manifest(tiny_plan())
        self.assertTrue(self.controller.resume(frozen.canonical_bytes, frozen))
        other = freeze_manifest(tiny_plan(seeds=(42,)))
        with self.assertRaises(Exception):
            self.controller.resume(other.canonical_bytes, frozen)


class ReplayGuardTests(unittest.TestCase):
    def test_outbound_is_refused(self):
        guard = ReplayGuard()
        with self.assertRaises(OutboundRefused):
            guard.outbound("provider-call")
        self.assertEqual(guard.refused, ["provider-call"])

    def test_missing_cache_entry_fails_visibly(self):
        guard = ReplayGuard()
        with self.assertRaises(MissingCacheEntry):
            guard.call("prompt-1", {})
        self.assertEqual(guard.call("prompt-1", {"prompt-1": "saved"}), "saved")
        self.assertEqual(guard.served, ["prompt-1"])


if __name__ == "__main__":
    unittest.main()

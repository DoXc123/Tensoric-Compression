"""Metered attempts: canonical digests, reservations, retries and recovery."""
import json
import tempfile
import unittest
from pathlib import Path

from supervisor.experiment.budget import BudgetCaps
from supervisor.experiment.metered import (
    AdmissionClosed, AttemptLimit, LockHeld, MalformedCompletion,
    MeteredClient, MeteredExtractorClient, MissingUsage, ModelMismatch,
    ProcessLock, ReplayObjectError, TruncatedCompletion, UncertainDispatch,
    calibration_budget, estimated_usd,
)
from supervisor.experiment.persistence import Store
from supervisor.experiment.util import FixedClock
from supervisor.provider import RateLimit, TransportFailure, chat_body


def counter(text):
    return max(1, len(text) // 4)


def success(content='{"ok": true}', usage=None, finish="stop",
            model="subq-savant-1.4", seconds=0.1, request_id="srv-1"):
    if usage is None:
        usage = {"prompt_tokens": 10, "completion_tokens": 2}
    return {"content": content, "finish_reason": finish, "usage": usage,
            "model": model, "seconds": seconds, "id": request_id}


class Scripted:
    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def __call__(self, body):
        self.calls.append(body)
        if not self.outcomes:
            raise AssertionError("transport called more often than scripted")
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class Forbidden:
    def __init__(self):
        self.calls = 0

    def __call__(self, body):
        self.calls += 1
        raise AssertionError("transport must not be called")


class MeteredFixture:
    """Shared setup; not a TestCase on its own."""
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.clock = FixedClock()
        self.store = Store(self.root / "run.sqlite3",
                           artifact_root=self.root / "objects", clock=self.clock)
        self.store.create_run("run-1", {"schema": "test/v1"}, "FROZEN")
        self.receipts = self.root / "receipts"

    def tearDown(self):
        self.store.close()
        self.directory.cleanup()

    def client(self, transport, **caps):
        defaults = {"max_calls": 16, "max_input_tokens": 262144,
                    "max_output_tokens": 81920, "max_usd": 0.10,
                    "max_concurrent": 1,
                    "stop_at_utc": "2026-12-18T05:00:00Z"}
        defaults.update(caps)
        budget = calibration_budget(self.store, "run-1", {
            "max_live_calls": defaults["max_calls"],
            "max_live_input_tokens": defaults["max_input_tokens"],
            "max_live_output_tokens": defaults["max_output_tokens"],
            "max_estimated_usd": defaults["max_usd"],
            "max_concurrent_live_requests": defaults["max_concurrent"],
            "stop_at_utc": defaults["stop_at_utc"],
        }, clock=self.clock)
        return MeteredClient(self.store, "run-1", budget, transport,
                             self.receipts, clock=self.clock, counter=counter,
                             sleep=lambda _: None, jitter=lambda: 0.5)

    def body(self, text='{"packet": 1}', **extra):
        return chat_body("system", text, stream=False, **extra)


class MeteredTests(MeteredFixture, unittest.TestCase):

    def test_success_is_dispatched_once_and_replayed_after_restart(self):
        transport = Scripted(success())
        first = self.client(transport).complete(self.body())
        self.assertFalse(first["replayed"])
        self.assertEqual(len(transport.calls), 1)
        forbidden = Forbidden()
        again = self.client(forbidden).complete(self.body())
        self.assertTrue(again["replayed"])
        self.assertEqual(again["request_sha256"], first["request_sha256"])
        self.assertEqual(forbidden.calls, 0)
        reservations = self.store.list_reservations("run-1")
        self.assertEqual([row["status"] for row in reservations], ["settled"])

    def test_digest_covers_settings_and_output_cap(self):
        from supervisor.contracts import digest
        short = self.body(max_tokens=100)
        long = self.body(max_tokens=200)
        self.assertNotEqual(digest(short), digest(long))
        first = self.client(Scripted(success())).complete(short)
        self.assertNotEqual(first["request_sha256"], digest(long))

    def test_confirmed_429_releases_and_retries_with_backoff(self):
        delays = []
        transport = Scripted(RateLimit("busy"), RateLimit("busy"), success())
        client = self.client(transport)
        client._sleep = delays.append
        response = client.complete(self.body())
        self.assertEqual(len(transport.calls), 3)
        self.assertEqual(response["finish_reason"], "stop")
        self.assertEqual(len(delays), 2)
        rows = client.attempts(response["request_sha256"])
        self.assertEqual([row["status"] for row in rows],
                         ["rate_limited", "rate_limited", "completed"])
        self.assertEqual([row["status"] for row in
                          self.store.list_reservations("run-1")],
                         ["released", "released", "settled"])

    def test_retry_limit_persists_across_restart(self):
        transport = Scripted(RateLimit(), RateLimit(), RateLimit())
        with self.assertRaises(RateLimit):
            self.client(transport).complete(self.body())
        forbidden = Forbidden()
        with self.assertRaises(AttemptLimit):
            self.client(forbidden).complete(self.body())
        self.assertEqual(forbidden.calls, 0)

    def test_overall_attempt_limit(self):
        client = self.client(Forbidden(), max_calls=100)
        client.max_attempts_total = 1
        client.transport = Scripted(RateLimit())
        with self.assertRaises(AttemptLimit):
            client.complete(self.body())
        self.assertEqual(len(self.store.requests_for("run-1")), 1)
        with self.assertRaises(AttemptLimit):
            client.complete(self.body())

    def test_transport_loss_is_uncertain_and_never_resent(self):
        with self.assertRaises(UncertainDispatch):
            self.client(Scripted(TransportFailure("reset"))).complete(self.body())
        forbidden = Forbidden()
        with self.assertRaises(UncertainDispatch):
            self.client(forbidden).complete(self.body())
        self.assertEqual(forbidden.calls, 0)
        self.assertEqual(self.store.list_reservations("run-1")[0]["status"],
                         "uncertain")

    def test_missing_usage_is_uncertain(self):
        with self.assertRaises(MissingUsage):
            self.client(Scripted(success(usage={}))).complete(self.body())
        self.assertEqual(self.store.list_reservations("run-1")[0]["status"],
                         "uncertain")
        forbidden = Forbidden()
        with self.assertRaises(MissingUsage):
            self.client(forbidden).complete(self.body())
        self.assertEqual(forbidden.calls, 0)

    def test_model_mismatch_is_preserved_not_replaced(self):
        with self.assertRaises(ModelMismatch):
            self.client(Scripted(success(model="other"))).complete(self.body())
        key = self.client(Forbidden())
        with self.assertRaises(ModelMismatch):
            key.complete(self.body())
        receipt = next(self.receipts.rglob("*.json"))
        self.assertEqual(json.loads(receipt.read_bytes())["model_returned"],
                         "other")

    def test_absent_model_is_a_mismatch(self):
        with self.assertRaises(ModelMismatch):
            self.client(Scripted(success(model=None))).complete(self.body())

    def test_truncated_output_is_stored_as_a_failure(self):
        with self.assertRaises(TruncatedCompletion):
            self.client(Scripted(success(finish="length"))).complete(self.body())
        rows = [row for row in self.store.requests_for("run-1")]
        self.assertEqual(rows[0]["status"], "truncated")
        self.assertEqual(self.store.list_reservations("run-1")[0]["status"],
                         "settled")

    def test_receipt_saved_before_settlement_recovers_once(self):
        body = self.body()
        reserved = self.client(Scripted(success())).complete(body)
        # Simulate the crash window: receipt exists, reservation reserved.
        from supervisor.experiment.metered import response_digest
        receipt_path = self.receipts / reserved["request_sha256"][:2] / \
            f"{reserved['request_sha256']}.json"
        receipt = json.loads(receipt_path.read_bytes())
        reservation = self.store.list_reservations("run-1")[0]
        self.store.update_reservation(reservation["reservation_id"],
                                      status="reserved", actual_input=None,
                                      actual_output=None, actual_usd=None)
        self.store._connection.execute(
            "UPDATE requests SET status='reserved', response_sha256=NULL")
        self.store._connection.commit()
        recovered = self.client(Forbidden()).complete(body)
        self.assertTrue(recovered["replayed"])
        self.assertEqual(self.store.list_reservations("run-1")[0]["status"],
                         "settled")
        # A second recovery is a no-op replay.
        self.assertTrue(self.client(Forbidden()).complete(body)["replayed"])

    def test_corrupt_receipt_fails_offline(self):
        body = self.body()
        self.client(Scripted(success())).complete(body)
        receipt = next(self.receipts.rglob("*.json"))
        receipt.write_bytes(b'{"schema": "broken"}')
        with self.assertRaises(ReplayObjectError):
            self.client(Forbidden()).complete(body)

    def test_paused_or_stopped_run_admits_nothing(self):
        self.store.set_run_control("run-1", "paused")
        with self.assertRaises(AdmissionClosed):
            self.client(Scripted(success())).complete(self.body())
        self.store.set_run_control("run-1", "stopped")
        with self.assertRaises(AdmissionClosed):
            self.client(Scripted(success())).complete(self.body())

    def test_expired_deadline_admits_nothing(self):
        client = self.client(Scripted(success()),
                             stop_at_utc="2026-12-17T00:00:00Z")
        with self.assertRaises(AdmissionClosed):
            client.complete(self.body())

    def test_short_remaining_window_refuses_to_start(self):
        client = self.client(Scripted(success()),
                             stop_at_utc="2026-12-17T00:01:00Z")
        with self.assertRaises(AdmissionClosed):
            client.complete(self.body())

    def test_attempt_wall_limit_marks_uncertain(self):
        import threading
        gate = threading.Event()

        def slow(body):
            gate.wait(2)
            return success()

        client = self.client(slow)
        client.attempt_wall_seconds = 0.01
        try:
            with self.assertRaises(UncertainDispatch):
                client.complete(self.body())
            self.assertEqual(
                self.store.list_reservations("run-1")[0]["status"], "uncertain")
        finally:
            gate.set()

    def test_exhausted_cap_admits_nothing(self):
        client = self.client(Scripted(success()), max_calls=1)
        client.complete(self.body("a"))
        with self.assertRaises(Exception):
            client.complete(self.body("b"))

    def test_process_lock_is_exclusive(self):
        path = self.root / "run.lock"
        first = ProcessLock(path).acquire()
        try:
            with self.assertRaises(LockHeld):
                ProcessLock(path).acquire()
        finally:
            first.release()
        ProcessLock(path).acquire().release()

    def test_estimated_cost_matches_the_frozen_allowance(self):
        self.assertAlmostEqual(
            estimated_usd(262144, 81920), 0.0671744, places=10)


class AdapterTests(MeteredFixture, unittest.TestCase):
    def test_adapter_requires_model_usage_and_json(self):
        client = self.client(Scripted(success(content='{"claims": []}')))
        value, response = MeteredExtractorClient(client).complete_json(self.body())
        self.assertEqual(value, {"claims": []})
        self.assertEqual(response["request_sha256"],
                         self.client(Forbidden()).attempts(
                             response["request_sha256"])[0]["logical_key"])

    def test_adapter_rejects_malformed_json_after_saving_it(self):
        client = self.client(Scripted(success(content="{not json")))
        with self.assertRaises(MalformedCompletion):
            MeteredExtractorClient(client).complete_json(self.body())
        receipt = next(self.receipts.rglob("*.json"))
        self.assertEqual(json.loads(receipt.read_bytes())["content"],
                         "{not json")

    def test_adapter_dispatches_a_nonstreaming_body(self):
        seen = []

        def transport(body):
            seen.append(body)
            return success(content='{"claims": []}')

        MeteredExtractorClient(self.client(transport)).complete_json(self.body())
        self.assertEqual(len(seen), 1)
        self.assertNotIn("stream", seen[0])
        self.assertNotIn("stream_options", seen[0])


if __name__ == "__main__":
    unittest.main()

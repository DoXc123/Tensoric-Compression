"""E1 acceptance: journal ingestion, duplicates, conflicts, cutoffs and prefixes."""
from hashlib import sha256
import json
import random
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from supervisor.contracts import canonical_bytes
from supervisor.journal import (
    Journal, JournalConflict, JournalError, PayloadStore,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures/supervisor"
RUN, PROJECT = "run-18", "divergence-eye"


def load(name):
    return json.loads((FIXTURES / name).read_bytes())


def owner_events():
    return [{"source_id": "eye-owner-log", "seq": row["seq"], "kind": "decision",
             "actor": "owner", "session_id": "owner-history-18",
             "observed_at": "2026-12-16T00:00:00Z", "payload": row["text"]}
            for row in load("history-18-owner.json")]


def worker_events():
    return load("worker-events.json")


def event(source_id, seq, kind, payload, **fields):
    return {"source_id": source_id, "seq": seq, "kind": kind, "actor": "worker",
            "observed_at": "2026-12-16T00:00:00Z", "payload": payload, **fields}


def build(events, high_water=None):
    journal = Journal(RUN, PROJECT)
    journal.ingest_many(events)
    return journal, journal.freeze(high_water)


class OwnerLogTests(unittest.TestCase):
    def test_owner_log_is_the_sparse_61_instruction_export(self):
        events = owner_events()
        self.assertEqual(len(events), 61)
        journal, prefix = build(events)
        stream = prefix.cutoff["streams"]["eye-owner-log"]
        self.assertEqual(stream["events"], 61)
        self.assertEqual(stream["last_seq"], 29746)
        self.assertEqual(stream["last_eligible_seq"], 29746)
        self.assertGreater(prefix.cutoff["coverage"]["missing_events"], 0)
        self.assertTrue(stream["missing_intervals"])

    def test_prefix_receipt_matches_export(self):
        _, prefix = build(owner_events())
        receipt = prefix.receipt
        self.assertEqual(receipt["prefix_sha256"], sha256(prefix.export).hexdigest())
        self.assertEqual(receipt["prefix_bytes"], len(prefix.export))
        self.assertEqual(receipt["event_count"], 61)
        self.assertEqual(receipt["cutoff_sha256"], sha256(prefix.cutoff_bytes).hexdigest())


class ReplayStabilityTests(unittest.TestCase):
    def test_replay_is_stable_across_arrival_orders(self):
        events = owner_events() + worker_events() + [worker_events()[1]]
        high = {"worker-a": 31, "worker-b": 8}
        orders = [events, list(reversed(events))]
        shuffled = list(events)
        random.Random(7).shuffle(shuffled)
        orders.append(shuffled)
        results = []
        for order in orders:
            journal, prefix = build(order, high)
            self.assertEqual(journal.stats()["duplicates"], 1)
            results.append((prefix.export, prefix.receipt, prefix.cutoff))
        for export, receipt, cutoff in results[1:]:
            self.assertEqual(export, results[0][0])
            self.assertEqual(receipt, results[0][1])
            self.assertEqual(cutoff, results[0][2])

    def test_exact_duplicate_is_counted_once(self):
        journal = Journal(RUN, PROJECT)
        first = journal.ingest(worker_events()[1])
        second = journal.ingest(worker_events()[1])
        self.assertFalse(first.duplicate)
        self.assertTrue(second.duplicate)
        self.assertEqual(len(journal), 1)
        stats = journal.stats()
        self.assertEqual(stats["duplicates"], 1)
        self.assertEqual(stats["repeated_payload_bytes"], len(canonical_bytes({"status": "ok", "path": "release/table.null.json"})))
        self.assertEqual(journal.freeze().receipt["event_count"], 1)


class ConflictTests(unittest.TestCase):
    def test_changed_payload_under_same_id_is_rejected(self):
        journal = Journal(RUN, PROJECT)
        original = worker_events()[1]
        journal.ingest(original)
        changed = {**original, "payload": {"status": "ok", "path": "release/other.json"}}
        with self.assertRaises(JournalConflict):
            journal.ingest(changed)
        self.assertEqual(len(journal), 1)
        self.assertEqual(journal.stats()["conflicts"], 1)
        entry = journal.freeze().events[0]
        self.assertEqual(journal.store.get(entry["payload_ref"]),
                         canonical_bytes(original["payload"]))

    def test_changed_metadata_under_same_id_is_rejected(self):
        journal = Journal(RUN, PROJECT)
        original = worker_events()[1]
        journal.ingest(original)
        with self.assertRaises(JournalConflict):
            journal.ingest({**original, "observed_at": "2026-12-16T11:00:00Z"})

    def test_other_stream_may_reuse_a_sequence_number(self):
        journal = Journal(RUN, PROJECT)
        journal.ingest(event("stream-a", 1, "message", "a"))
        journal.ingest(event("stream-b", 1, "message", "b"))
        self.assertEqual(len(journal), 2)


class CallPairingTests(unittest.TestCase):
    def setUp(self):
        self.journal = Journal(RUN, PROJECT)
        self.journal.ingest_many(worker_events())
        self.calls = {row["call_id"]: row for row in self.journal.call_summary()}

    def test_missing_result_stays_unknown(self):
        row = self.calls["call-2"]
        self.assertEqual(row["status"], "unknown")
        self.assertEqual(row["effects"], [])
        self.assertFalse(row["verified_effect"])

    def test_failed_result_never_becomes_a_successful_effect(self):
        row = self.calls["call-4"]
        self.assertEqual(row["status"], "failed")
        self.assertEqual(row["effects"], ["worker-b:8"])
        self.assertFalse(row["verified_effect"])

    def test_orphan_result_is_reported(self):
        self.assertEqual(self.calls["call-3"]["status"], "orphan")

    def test_verified_effect_requires_a_completed_result(self):
        row = self.calls["call-1"]
        self.assertEqual(row["status"], "completed")
        self.assertTrue(row["verified_effect"])


class CutoffTests(unittest.TestCase):
    def test_removed_closing_event_leaves_an_explicit_gap(self):
        events = [e for e in worker_events() if not (e["source_id"] == "worker-a" and e["seq"] == 31)]
        journal, prefix = build(events, {"worker-a": 31, "worker-b": 8})
        stream = prefix.cutoff["streams"]["worker-a"]
        self.assertIn([31, 31], stream["missing_intervals"])
        self.assertEqual(prefix.cutoff["coverage"]["missing_events"], 30)
        self.assertNotIn(31, [e["seq"] for e in prefix.events if e["source_id"] == "worker-a"])
        row = {r["call_id"]: r for r in journal.call_summary()}["call-5"]
        self.assertEqual(row["status"], "unknown")
        self.assertEqual(row["effects"], [])

    def test_declared_high_water_must_cover_observed_events(self):
        with self.assertRaises(JournalError):
            build(worker_events(), {"worker-a": 9})

    def test_ineligible_events_are_retained_but_excluded(self):
        journal = Journal(RUN, PROJECT)
        journal.ingest(event("stream-a", 1, "message", "later", eligibility="ineligible"))
        prefix = journal.freeze()
        self.assertEqual(prefix.receipt["event_count"], 0)
        stream = prefix.cutoff["streams"]["stream-a"]
        self.assertEqual(stream["events"], 1)
        self.assertEqual(stream["eligible"], 0)
        self.assertIsNone(stream["last_eligible_seq"])

    def test_frozen_prefix_cannot_be_rewritten(self):
        journal = Journal(RUN, PROJECT)
        journal.ingest_many(owner_events())
        before = journal.freeze()
        saved = before.export
        journal.ingest(event("eye-owner-log", 40000, "decision", "A later write."))
        after = journal.freeze()
        self.assertEqual(before.export, saved)
        self.assertEqual(before.receipt["prefix_sha256"], sha256(saved).hexdigest())
        self.assertNotEqual(before.export, after.export)
        self.assertEqual(after.receipt["event_count"], 62)


class PayloadTests(unittest.TestCase):
    def test_original_bytes_are_addressable_and_absent_from_the_export(self):
        text = owner_events()[0]["payload"]
        journal = Journal(RUN, PROJECT)
        result = journal.ingest(owner_events()[0])
        ref = result.event["payload_ref"]
        self.assertEqual(journal.store.get(ref), text.encode())
        self.assertNotIn(text.encode(), journal.freeze().export)

    def test_rooted_store_round_trips_and_matches_memory(self):
        events = owner_events()[:3]
        memory = Journal(RUN, PROJECT)
        memory.ingest_many(events)
        with TemporaryDirectory() as directory:
            store = PayloadStore(Path(directory))
            rooted = Journal(RUN, PROJECT, store)
            rooted.ingest_many(events)
            self.assertEqual(rooted.freeze().export, memory.freeze().export)
            entry = rooted.freeze().events[0]
            self.assertTrue(store.has(entry["payload_ref"]))
            self.assertEqual(store.get(entry["payload_ref"]),
                             memory.store.get(entry["payload_ref"]))


class ContractTests(unittest.TestCase):
    def test_canonical_bytes_sort_keys_and_keep_utf8(self):
        self.assertEqual(canonical_bytes({"b": 1, "a": "é"}),
                         b'{"a":"\xc3\xa9","b":1}')

    def test_invalid_events_are_rejected(self):
        journal = Journal(RUN, PROJECT)
        good = worker_events()[0]
        cases = [
            {k: v for k, v in good.items() if k != "actor"},
            {**good, "seq": 0},
            {**good, "seq": True},
            {**good, "eligibility": "later"},
            {**good, "extra": 1},
            {**good, "payload_sha256": "0" * 64},
            {**good, "run_id": "another-run"},
            {k: v for k, v in good.items() if k != "payload"},
        ]
        for case in cases:
            with self.assertRaises((ValueError, JournalError), msg=repr(case)):
                journal.ingest(case)
        self.assertEqual(len(journal), 0)

    def test_causal_parents_are_sorted_and_checked(self):
        journal = Journal(RUN, PROJECT)
        result = journal.ingest(event("stream-a", 2, "message", "x",
                                      causal_parents=["b:1", "a:1"]))
        self.assertEqual(result.event["causal_parents"], ["a:1", "b:1"])
        with self.assertRaises(ValueError):
            journal.ingest(event("stream-a", 3, "message", "y",
                                 causal_parents=["a:1", "a:1"]))


if __name__ == "__main__":
    unittest.main()

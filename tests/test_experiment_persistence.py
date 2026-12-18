"""Durable store: atomic commits, immutable artifacts and attempt numbering."""
import tempfile
import unittest
from pathlib import Path

from supervisor.experiment.persistence import (
    DuplicateRequest, ImmutabilityError, Store, StoreError,
)
from supervisor.experiment.util import FixedClock

MANIFEST = {"schema": "test/v1", "name": "durable"}


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.clock = FixedClock()
        self.store = Store(self.root / "run.sqlite3",
                           artifact_root=self.root / "objects", clock=self.clock)
        self.store.create_run("run-1", MANIFEST, "DRAFT")

    def tearDown(self):
        self.store.close()
        self.directory.cleanup()

    def test_run_roundtrip_and_state(self):
        run = self.store.get_run("run-1")
        self.assertEqual(run["state"], "DRAFT")
        self.assertEqual(run["control"], "running")
        self.store.set_run_state("run-1", "FROZEN")
        self.store.set_run_control("run-1", "paused")
        run = self.store.get_run("run-1")
        self.assertEqual((run["state"], run["control"]), ("FROZEN", "paused"))
        with self.assertRaises(StoreError):
            self.store.set_run_control("run-1", "later")

    def test_same_run_cannot_change_its_manifest(self):
        self.store.create_run("run-1", MANIFEST, "DRAFT")
        with self.assertRaises(ImmutabilityError):
            self.store.create_run("run-1", {"schema": "test/v1", "name": "other"},
                                  "DRAFT")

    def test_artifact_is_content_addressed_and_immutable(self):
        first = self.store.put_artifact("test/v1", {"b": 2, "a": 1})
        second = self.store.put_artifact("test/v1", {"a": 1, "b": 2})
        self.assertEqual(first, second)
        self.assertEqual(self.store.artifact_json(first), {"a": 1, "b": 2})
        path = self.store.artifact_root / self.store.get_artifact(first)["location"][len("objects/"):]
        path.write_bytes(b'{"a":9}')
        with self.assertRaises(StoreError):
            self.store.artifact_bytes(first)
        self.assertEqual(self.store.check_artifacts(),
                         [{"sha256": first, "reason": "digest mismatch"}])

    def test_successful_job_commits_artifact_and_state_together(self):
        spec = {"role": "capture", "depends_on": []}
        self.store.add_job("run-1", "job-1", spec)
        self.store.start_attempt("job-1", "holder", "2026-12-17T01:00:00Z")
        artifact = self.store.commit_job_success(
            "job-1", "test/v1", {"value": 1}, next_state="FROZEN")
        job = self.store.get_job("job-1")
        self.assertEqual(job["state"], "succeeded")
        self.assertEqual(job["artifact_sha256"], artifact)
        self.assertEqual(self.store.get_run("run-1")["state"], "FROZEN")
        attempt = self.store._connection.execute(
            "SELECT * FROM attempts WHERE job_key='job-1' AND attempt=1").fetchone()
        self.assertEqual(attempt["state"], "succeeded")
        self.assertEqual(attempt["artifact_sha256"], artifact)

    def test_job_spec_cannot_be_rewritten(self):
        self.store.add_job("run-1", "job-1", {"role": "capture"})
        self.assertFalse(self.store.add_job("run-1", "job-1", {"role": "capture"}))
        with self.assertRaises(ImmutabilityError):
            self.store.add_job("run-1", "job-1", {"role": "review"})

    def test_request_attempts_are_unique(self):
        self.store.record_request("req-1", "run-1", "logical", 1, "a" * 64,
                                  "model", {"temperature": 0})
        with self.assertRaises(DuplicateRequest):
            self.store.record_request("req-1b", "run-1", "logical", 1, "a" * 64,
                                      "model", {"temperature": 0})
        self.store.record_request("req-2", "run-1", "logical", 2, "a" * 64,
                                  "model", {"temperature": 0})
        self.assertEqual(len(self.store.requests_for("run-1")), 2)
        self.store.finish_request("req-1", "completed", usage_input=10,
                                  usage_output=5, finish_reason="stop")
        self.assertEqual(self.store.get_request("req-1")["status"], "completed")
        with self.assertRaises(StoreError):
            self.store.finish_request("req-1", "completed")

    def test_transaction_rolls_back_everything(self):
        with self.assertRaises(RuntimeError):
            with self.store.transaction():
                self.store.add_job("run-1", "job-x", {"role": "capture"})
                self.store.put_artifact("test/v1", {"rolled": "back"})
                raise RuntimeError("boom")
        with self.assertRaises(StoreError):
            self.store.get_job("job-x")
        self.assertEqual(self.store._connection.execute(
            "SELECT COUNT(*) FROM artifacts").fetchone()[0], 0)

    def test_reopening_sees_durable_state(self):
        self.store.add_job("run-1", "job-1", {"role": "capture"})
        self.store.close()
        self.store = Store(self.root / "run.sqlite3",
                           artifact_root=self.root / "objects", clock=self.clock)
        self.assertEqual(self.store.get_job("job-1")["state"], "pending")


if __name__ == "__main__":
    unittest.main()

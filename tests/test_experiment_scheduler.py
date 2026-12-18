"""Scheduler: state machine, leases, dependencies, barriers and controls."""
import tempfile
import unittest
from pathlib import Path

from supervisor.experiment.persistence import Store
from supervisor.experiment.scheduler import (
    DependencyNotMet, InvalidTransition, JobSpec, LeaseHeld, LeaseLost,
    RunPaused, RunStopped, Scheduler, SchedulerError,
)
from supervisor.experiment.util import FixedClock


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        root = Path(self.directory.name)
        self.clock = FixedClock()
        self.store = Store(root / "run.sqlite3", artifact_root=root / "objects",
                           clock=self.clock)
        self.store.create_run("run-1", {"schema": "test/v1"}, "DRAFT")
        self.scheduler = Scheduler(self.store, "run-1", self.clock)

    def tearDown(self):
        self.store.close()
        self.directory.cleanup()

    def spec(self, key, role="capture", depends=()):
        return JobSpec(key, role, depends_on=tuple(depends))

    def test_state_machine_is_linear(self):
        self.assertEqual(self.scheduler.transition("FROZEN"), "FROZEN")
        self.assertEqual(self.scheduler.transition("FROZEN"), "FROZEN")
        with self.assertRaises(InvalidTransition):
            self.scheduler.transition("BUILDING")
        with self.assertRaises(InvalidTransition):
            self.scheduler.transition("DRAFT")
        self.scheduler.transition("CAPTURING")
        self.scheduler.transition("PREFIX_SEALED")
        self.assertEqual(self.scheduler.state, "PREFIX_SEALED")

    def test_jobs_are_idempotent_but_not_rewritable(self):
        self.assertTrue(self.scheduler.add_job(self.spec("job-1")))
        self.assertFalse(self.scheduler.add_job(self.spec("job-1")))
        with self.assertRaises(Exception):
            self.scheduler.add_job(self.spec("job-1", role="review"))

    def test_dependencies_gate_claims(self):
        self.scheduler.add_job(self.spec("a"))
        self.scheduler.add_job(self.spec("b", depends=["a"]))
        with self.assertRaises(DependencyNotMet):
            self.scheduler.claim("b", "holder")
        self.scheduler.claim("a", "holder")
        self.scheduler.complete("a", "holder", "test/v1", {"ok": True})
        self.assertEqual(self.scheduler.claim("b", "holder"), 1)

    def test_lease_is_exclusive_until_expiry(self):
        self.scheduler.add_job(self.spec("a"))
        self.scheduler.claim("a", "first", ttl_seconds=10)
        with self.assertRaises(LeaseHeld):
            self.scheduler.claim("a", "second")
        self.clock.advance(11)
        self.assertEqual(self.scheduler.claim("a", "second"), 2)
        attempt = self.store._connection.execute(
            "SELECT state, error FROM attempts WHERE job_key='a' ORDER BY attempt"
        ).fetchall()
        self.assertEqual([row["state"] for row in attempt], ["failed", "running"])
        self.assertEqual(attempt[0]["error"], "stale lease")

    def test_completion_checks_the_lease_holder(self):
        self.scheduler.add_job(self.spec("a"))
        self.scheduler.claim("a", "holder")
        with self.assertRaises(LeaseLost):
            self.scheduler.complete("a", "someone-else", "test/v1", {"ok": True})
        artifact = self.scheduler.complete("a", "holder", "test/v1", {"ok": True})
        self.assertEqual(self.scheduler.job("a")["artifact_sha256"], artifact)
        self.assertEqual(self.scheduler.job("a")["state"], "succeeded")

    def test_a_failure_closes_the_barrier(self):
        self.scheduler.add_job(self.spec("a"))
        self.scheduler.add_job(self.spec("b", depends=["a"]))
        self.scheduler.add_job(self.spec("c"))
        self.scheduler.claim("a", "holder")
        self.scheduler.fail("a", "holder", "boom")
        self.scheduler.skip("b", "dependency a failed")
        self.scheduler.claim("c", "holder")
        self.scheduler.complete("c", "holder", "test/v1", {"ok": True})
        barrier = self.scheduler.barrier(["a", "b", "c"])
        self.assertTrue(barrier["closed"])
        self.assertEqual(barrier["failed"], ["a", "b"])
        self.assertEqual(barrier["succeeded"], ["c"])

    def test_barrier_deadline_forces_closure(self):
        self.scheduler.add_job(self.spec("a"))
        self.scheduler.add_job(self.spec("b"))
        self.scheduler.claim("a", "holder")
        barrier = self.scheduler.barrier(["a", "b"],
                                         deadline="2026-12-16T00:00:00Z")
        self.assertTrue(barrier["closed"])
        self.assertEqual(self.scheduler.job("a")["state"], "failed")
        self.assertEqual(self.scheduler.job("b")["error"], "barrier deadline")

    def test_pause_resume_and_stop(self):
        self.scheduler.add_job(self.spec("a"))
        self.scheduler.pause()
        with self.assertRaises(RunPaused):
            self.scheduler.claim("a", "holder")
        self.scheduler.resume()
        self.scheduler.claim("a", "holder")
        self.scheduler.stop()
        self.scheduler.add_job(self.spec("b"))
        with self.assertRaises(RunStopped):
            self.scheduler.claim("b", "holder")

    def test_resume_requires_a_paused_run(self):
        with self.assertRaises(SchedulerError):
            self.scheduler.resume()

    def test_status_reports_checkpoint_and_counts(self):
        self.scheduler.add_job(self.spec("a"))
        self.scheduler.claim("a", "holder")
        self.scheduler.complete("a", "holder", "test/v1", {"ok": True})
        status = self.scheduler.status()
        self.assertEqual(status["job_states"], {"succeeded": 1})
        self.assertEqual(status["last_confirmed_checkpoint"]["kind"],
                         "job_succeeded")


if __name__ == "__main__":
    unittest.main()

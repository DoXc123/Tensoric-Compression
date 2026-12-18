"""Durable job scheduling and the run state machine.

The run moves through the linear states in ``competition/AUTOMATION.md``
section 6. A job is one unit of work for a run, family, seed, checkpoint,
repeat, role, arm and branch; attempts are numbered separately from the
logical job key.

A barrier closes only when every required child has a result or an explicit
failure record. A deadline closes it anyway and marks the stragglers failed,
so one missing arm never blocks the others.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .util import Clock, parse_utc

RUN_STATES = (
    "DRAFT", "FROZEN", "CAPTURING", "PREFIX_SEALED", "BUILDING",
    "REGISTERS_SEALED", "CANDIDATES_RELEASED", "REVIEWED", "FORKED",
    "VERIFIED", "SCORED", "ARCHIVED",
)
_NEXT = dict(zip(RUN_STATES, RUN_STATES[1:]))

JOB_STATES = ("pending", "running", "succeeded", "failed", "skipped")
TERMINAL_JOB_STATES = frozenset({"succeeded", "failed", "skipped"})


class SchedulerError(RuntimeError):
    """Invalid scheduling operation."""


class InvalidTransition(SchedulerError):
    """The run state machine has no such edge."""


class DependencyNotMet(SchedulerError):
    """A job was claimed before its dependencies succeeded."""


class LeaseHeld(SchedulerError):
    """Another holder owns a live lease."""


class LeaseLost(SchedulerError):
    """The caller no longer owns the job's lease."""


class RunPaused(SchedulerError):
    """The run is paused; no new work may start."""


class RunStopped(SchedulerError):
    """The run was stopped; no new work may start."""


@dataclass(frozen=True)
class JobSpec:
    job_key: str
    role: str
    depends_on: tuple = ()
    arm: str | None = None
    branch: str | None = None
    family: str | None = None
    seed: int | None = None
    checkpoint: str | None = None
    repeat: int = 0
    metadata: dict = field(default_factory=dict)

    def to_json(self):
        return {
            "job_key": self.job_key,
            "role": self.role,
            "depends_on": list(self.depends_on),
            "arm": self.arm,
            "branch": self.branch,
            "family": self.family,
            "seed": self.seed,
            "checkpoint": self.checkpoint,
            "repeat": self.repeat,
            "metadata": self.metadata,
        }


def job_key(run_id, role, family=None, seed=None, checkpoint=None, repeat=0,
            arm=None, branch=None, extra=None):
    """One stable logical key. Attempts are tracked separately."""
    parts = [run_id, family or "-",
             "-" if seed is None else f"seed{seed}", checkpoint or "-",
             f"r{repeat}", role, arm or "-", branch or "-"]
    if extra:
        parts.append(str(extra))
    return "|".join(parts)


class Scheduler:
    def __init__(self, store, run_id, clock=None):
        self.store = store
        self.run_id = run_id
        self.clock = clock if clock is not None else Clock()

    # -- run state ---------------------------------------------------------
    def run(self):
        return self.store.get_run(self.run_id)

    @property
    def state(self):
        return self.run()["state"]

    @property
    def control(self):
        return self.run()["control"]

    def transition(self, next_state):
        current = self.state
        if next_state == current:
            return current
        if _NEXT.get(current) != next_state:
            raise InvalidTransition(f"{current} -> {next_state} is not an edge")
        self.store.set_run_state(self.run_id, next_state)
        return next_state

    def assert_admitting(self):
        run = self.run()
        if run["control"] == "stopped":
            raise RunStopped("the run is stopped")
        if run["control"] == "paused":
            raise RunPaused("the run is paused")
        if run["state"] == "ARCHIVED":
            raise RunStopped("the run is archived")

    def pause(self):
        self.store.set_run_control(self.run_id, "paused")

    def resume(self):
        if self.control != "paused":
            raise SchedulerError("only a paused run can resume")
        self.store.set_run_control(self.run_id, "running")

    def stop(self):
        self.store.set_run_control(self.run_id, "stopped")

    # -- jobs --------------------------------------------------------------
    def add_job(self, spec: JobSpec):
        return self.store.add_job(self.run_id, spec.job_key, spec.to_json())

    def add_jobs(self, specs):
        return [self.add_job(spec) for spec in specs]

    def job(self, key):
        return self.store.get_job(key)

    def jobs(self, state=None):
        return self.store.list_jobs(self.run_id, state)

    def dependencies_satisfied(self, job):
        import json
        for dependency in json.loads(job["depends_on"]):
            other = self.store.get_job(dependency)
            if other["state"] != "succeeded":
                return False
        return True

    def claim(self, key, holder, ttl_seconds=3600):
        """Start the next attempt, reclaiming an expired lease first."""
        self.assert_admitting()
        now = self.clock.now()
        job = self.job(key)
        if job["state"] in TERMINAL_JOB_STATES:
            raise SchedulerError(f"job {key!r} is already {job['state']}")
        if job["state"] == "running":
            expires = parse_utc(job["lease_expires_at"])
            if expires is not None and expires > now:
                raise LeaseHeld(
                    f"job {key!r} is leased to {job['lease_holder']!r}")
            self._reclaim(job, now)
            job = self.job(key)
        if not self.dependencies_satisfied(job):
            raise DependencyNotMet(f"job {key!r} has unfinished dependencies")
        expires = self.clock.after(ttl_seconds)
        return self.store.start_attempt(key, holder, expires)

    def _reclaim(self, job, now):
        self.store.finish_attempt(job["job_key"], "failed",
                                  error="stale lease", now=self.clock.iso())
        self.store.update_job(job["job_key"], now=self.clock.iso(),
                              state="pending", lease_holder=None,
                              lease_expires_at=None, error="stale lease")

    def complete(self, key, holder, schema, value, next_state=None,
                 token_method=None, coverage_gaps=(), parent_ids=()):
        """Commit the artifact and the succeeded state atomically."""
        job = self.job(key)
        if job["state"] != "running":
            raise SchedulerError(f"job {key!r} is {job['state']}, not running")
        if job["lease_holder"] != holder:
            raise LeaseLost(f"job {key!r} is leased to {job['lease_holder']!r}")
        return self.store.commit_job_success(
            key, schema, value, next_state=next_state,
            token_method=token_method, coverage_gaps=coverage_gaps,
            parent_ids=parent_ids)

    def fail(self, key, holder, error, retry=False):
        job = self.job(key)
        if job["state"] != "running":
            raise SchedulerError(f"job {key!r} is {job['state']}, not running")
        if job["lease_holder"] != holder:
            raise LeaseLost(f"job {key!r} is leased to {job['lease_holder']!r}")
        now = self.clock.iso()
        with self.store.transaction():
            self.store.finish_attempt(key, "failed", error=error, now=now)
            self.store.update_job(
                key, now=now, state="pending" if retry else "failed",
                lease_holder=None, lease_expires_at=None, error=error)
            self.store.append_event(self.run_id, "job_failed",
                                    {"job_key": key, "error": error,
                                     "retry": retry}, now)

    def skip(self, key, reason):
        """Close a job that can never run because a dependency failed."""
        job = self.job(key)
        if job["state"] in TERMINAL_JOB_STATES:
            return False
        now = self.clock.iso()
        with self.store.transaction():
            if job["state"] == "running":
                self.store.finish_attempt(key, "skipped", error=reason, now=now)
            self.store.update_job(key, now=now, state="skipped",
                                  lease_holder=None, lease_expires_at=None,
                                  error=reason)
            self.store.append_event(self.run_id, "job_skipped",
                                    {"job_key": key, "reason": reason}, now)
        return True

    def expire_leases(self, force=False):
        """Reclaim expired leases. ``force`` also reclaims live ones.

        Forcing is for a resume after a process restart, where the old lease
        holder cannot still be running. Reclaiming a lease never proves the
        remote operation failed; the recovery policy records that separately.
        """
        now = self.clock.now()
        expired = []
        for job in self.jobs("running"):
            expires = parse_utc(job["lease_expires_at"])
            if force or (expires is not None and expires <= now):
                with self.store.transaction():
                    self._reclaim(job, now)
                expired.append(job["job_key"])
        return expired

    def ready(self):
        return [job for job in self.jobs("pending")
                if self.dependencies_satisfied(job)]

    def barrier(self, keys, deadline=None):
        """Report whether required children are terminal, or force closure."""
        import json
        keys = list(keys)
        if deadline is not None and parse_utc(deadline) <= self.clock.now():
            for key in keys:
                job = self.job(key)
                if job["state"] not in TERMINAL_JOB_STATES:
                    now = self.clock.iso()
                    with self.store.transaction():
                        if job["state"] == "running":
                            self.store.finish_attempt(
                                key, "failed", error="barrier deadline", now=now)
                        self.store.update_job(
                            key, now=now, state="failed",
                            lease_holder=None, lease_expires_at=None,
                            error="barrier deadline")
                        self.store.append_event(
                            self.run_id, "barrier_timeout",
                            {"job_key": key}, now)
        rows = [self.job(key) for key in keys]
        counts = {}
        for row in rows:
            counts[row["state"]] = counts.get(row["state"], 0) + 1
        return {
            "closed": all(row["state"] in TERMINAL_JOB_STATES for row in rows),
            "keys": keys,
            "counts": counts,
            "failed": [row["job_key"] for row in rows
                       if row["state"] in ("failed", "skipped")],
            "succeeded": [row["job_key"] for row in rows
                          if row["state"] == "succeeded"],
        }

    # -- reporting ---------------------------------------------------------
    def status(self):
        run = self.run()
        jobs = self.jobs()
        counts = {}
        for job in jobs:
            counts[job["state"]] = counts.get(job["state"], 0) + 1
        last = self.store.events(self.run_id)
        checkpoint = None
        for event in reversed(last):
            if event["kind"] in ("job_succeeded", "run_state"):
                checkpoint = {"kind": event["kind"], "payload": event["payload"],
                              "at": event["created_at"]}
                break
        return {
            "run_id": self.run_id,
            "state": run["state"],
            "control": run["control"],
            "jobs": len(jobs),
            "job_states": counts,
            "last_confirmed_checkpoint": checkpoint,
            "updated_at": run["updated_at"],
        }

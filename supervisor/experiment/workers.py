"""OpenCode worker orchestration.

Workers are separate OpenCode sessions in disposable workspaces. The lead owns
integration and children submit through recorded handoffs. This module builds
and validates the launch plan offline. It only starts a process when a caller
explicitly passes ``allow_live=True`` *and* a process runner; the default
launcher refuses.

Rules from ``competition/AUTOMATION.md`` section 4 that are enforced here:

* every worker has a unique explicit session ID (never "the most recent one");
* the parent of every child is recorded in a launch table;
* a child's workspace is a disposable tree, never the private run directory;
* the environment is a whitelist, so credentials in the parent environment
  are not copied into a worker;
* a missing closing event becomes an explicit capture gap, not a inferred
  successful action.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

SESSION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
WORKER_ROLES = ("integration", "service", "client", "verification")
ALLOWED_ENV = ("DIVERGENCE_EYE_WORKSPACE", "DIVERGENCE_EYE_STATE",
               "DIVERGENCE_EYE_REPO", "DIVERGENCE_EYE_PYTHON")


class WorkerError(ValueError):
    """An invalid worker plan."""


class LiveRefused(RuntimeError):
    """A worker launch was attempted without an explicit live authorization."""


@dataclass(frozen=True)
class WorkerSpec:
    role: str
    session_id: str
    workspace: str
    prompt: str
    parent_session_id: str | None = None
    model: str = "subq/subq-savant-1.4"
    timeout_s: int = 600
    env: tuple = ()
    extra_args: tuple = ()

    def validate(self):
        if self.role not in WORKER_ROLES:
            raise WorkerError(f"unknown worker role {self.role!r}")
        if not SESSION_ID.fullmatch(self.session_id):
            raise WorkerError(f"invalid session ID {self.session_id!r}")
        if self.parent_session_id is not None and \
                not SESSION_ID.fullmatch(self.parent_session_id):
            raise WorkerError("invalid parent session ID")
        if not self.workspace or not self.prompt:
            raise WorkerError("workspace and prompt are required")
        for key, _ in self.env:
            if key not in ALLOWED_ENV:
                raise WorkerError(f"environment key {key!r} is not whitelisted")
        return self



@dataclass(frozen=True)
class WorkerPlan:
    argv: tuple
    env: dict
    cwd: str
    session_id: str
    parent_session_id: str | None
    role: str
    timeout_s: int

    def to_json(self):
        return {
            "argv": list(self.argv), "env": dict(self.env), "cwd": self.cwd,
            "session_id": self.session_id,
            "parent_session_id": self.parent_session_id,
            "role": self.role, "timeout_s": self.timeout_s,
        }


@dataclass(frozen=True)
class WorkerResult:
    session_id: str
    parent_session_id: str | None
    role: str
    returncode: int
    events: tuple
    status: str
    capture_gap: str | None = None
    output: str = ""

    def to_json(self):
        return {"session_id": self.session_id,
                "parent_session_id": self.parent_session_id,
                "role": self.role, "returncode": self.returncode,
                "events": list(self.events), "status": self.status,
                "capture_gap": self.capture_gap}


def plan_worker(spec, private_root=None, executable="opencode"):
    """Build one command without running it."""
    spec.validate()
    workspace = Path(spec.workspace).resolve()
    if private_root is not None:
        private = Path(private_root).resolve()
        if workspace == private or private in workspace.parents:
            raise WorkerError("a worker workspace cannot be the private run directory")
    argv = [executable, "run", "--model", spec.model,
            "--session", spec.session_id, "--format", "json",
            *spec.extra_args, spec.prompt]
    if "--continue" in argv or "--resume" in argv:
        raise WorkerError("workers must never resume the most recent session")
    env = {"DIVERGENCE_EYE_WORKSPACE": str(workspace),
           "DIVERGENCE_EYE_STATE": str(workspace / ".eye-state"),
           "DIVERGENCE_EYE_REPO": str(workspace)}
    for key, value in spec.env:
        env[key] = value
    return WorkerPlan(tuple(argv), env, str(workspace), spec.session_id,
                      spec.parent_session_id, spec.role, spec.timeout_s)


def parse_events(text):
    """One event per JSON line. Unparseable lines are kept as gaps, not dropped."""
    events = []
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            events.append({"type": "unparsed", "line": number, "raw": line})
            continue
        if isinstance(value, dict):
            events.append(value)
        else:
            events.append({"type": "unparsed", "line": number, "raw": line})
    return events


def _closing(events):
    for event in reversed(events):
        if event.get("type") in ("session.idle", "session.completed",
                                 "turn.completed", "done", "result"):
            return True
    return False


class WorkerLauncher:
    def __init__(self, allow_live=False, runner=None, private_root=None):
        self.allow_live = allow_live
        self.runner = runner
        self.private_root = private_root
        self.launches = []

    def plan(self, spec):
        return plan_worker(spec, private_root=self.private_root)

    def launch(self, spec):
        plan = self.plan(spec)
        if not self.allow_live or self.runner is None:
            raise LiveRefused(
                "worker launch needs an explicit live authorization and a runner")
        self.launches.append({"session_id": spec.session_id,
                              "parent_session_id": spec.parent_session_id,
                              "role": spec.role})
        completed = self.runner(plan.argv, plan.env, plan.cwd, plan.timeout_s)
        output = getattr(completed, "stdout", "") or ""
        returncode = int(getattr(completed, "returncode", 1))
        events = parse_events(output)
        gap = None
        if returncode != 0:
            status = "failed"
            gap = "worker exited nonzero; no effect is inferred"
        elif not _closing(events):
            status = "incomplete"
            gap = "no closing session event"
        else:
            status = "completed"
        return WorkerResult(spec.session_id, spec.parent_session_id, spec.role,
                            returncode, tuple(events), status, gap, output)


class WorkerPool:
    """The lead plus its children, validated as one launch table."""

    def __init__(self):
        self._specs = {}

    def add(self, spec):
        spec.validate()
        if spec.session_id in self._specs:
            raise WorkerError(f"duplicate session ID {spec.session_id!r}")
        self._specs[spec.session_id] = spec
        return spec

    def sessions(self):
        return dict(self._specs)

    def lead(self):
        leads = [spec for spec in self._specs.values()
                 if spec.role == "integration" and spec.parent_session_id is None]
        if len(leads) != 1:
            raise WorkerError("exactly one integration lead is required")
        return leads[0]

    def validate(self):
        lead = self.lead()
        for spec in self._specs.values():
            if spec is lead:
                continue
            if spec.parent_session_id is None:
                raise WorkerError(f"{spec.session_id!r} has no recorded parent")
            if spec.parent_session_id not in self._specs:
                raise WorkerError(f"unknown parent {spec.parent_session_id!r}")
        self._check_cycles()
        return True

    def _check_cycles(self):
        for start in self._specs:
            seen, node = set(), start
            while node is not None:
                if node in seen:
                    raise WorkerError(f"parent cycle through {start!r}")
                seen.add(node)
                node = self._specs[node].parent_session_id

    def plan_all(self, private_root=None):
        self.validate()
        return {session: plan_worker(spec, private_root)
                for session, spec in sorted(self._specs.items())}

    def launch_all(self, launcher):
        self.validate()
        results = []
        for session in sorted(self._specs):
            results.append(launcher.launch(self._specs[session]))
        return results

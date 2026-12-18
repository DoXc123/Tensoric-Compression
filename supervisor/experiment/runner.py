"""The experiment runner: plan, dry run, resume, replay, score and export.

The runner is the controller. It owns source release, job creation, state
transitions, budget admission and artifact commits. Savant-shaped work goes
through :mod:`supervisor.experiment.ports`; the mocks in
:mod:`supervisor.experiment.mocks` stand in until E2-E4 land.

Offline by construction: the runner never creates a live provider, never
touches a worker tree and never admits a request while the manifest forbids
live calls.
"""
from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path

from ..contracts import canonical_bytes, digest, sha256_hex
from .budget import Budget, BudgetCaps
from .capture import JournalCapture, builder_view
from .context import (
    STAGE, compression_record, plan_matrix, reserve_tokens, stress_check,
    sweep_settings, width_label,
)
from .manifest import FrozenManifest, freeze_manifest, require_live_envelope
from .mocks import MockPipeline, MockProvider
from .owner import OwnerSimulator
from .persistence import Store
from .ports import ProviderRequest
from .recovery import (
    MissingCacheEntry, OutboundRefused, RecoveryController,
)
from .scheduler import (
    JobSpec, LeaseHeld, RUN_STATES, TERMINAL_JOB_STATES, Scheduler, job_key,
)
from .scenarios import generate_matrix, ReleaseController
from .scoring import (
    BlindScorer, bootstrap_family_means, compression_metrics,
    matched_width_difference,
)
from .util import Clock, canonical_json

WIDTHS = ("narrow", "wide")
CODECS = ("plain", "tensoric")
ARMS = ("A", "B", "C", "D")
MODES = ("closed", "expanded")
ROLES = ("capture", "build", "register", "review", "fork", "verify")


class ExperimentError(RuntimeError):
    """Base class for runner errors."""


class RunInterrupted(ExperimentError):
    """A simulated crash: durable state is kept for a later resume."""


class RunFinished(ExperimentError):
    """No further work is available."""


class Experiment:
    def __init__(self, root, manifest, pipeline=None, capture=None,
                 clock=None, owner=None, budget=None):
        self.root = Path(root)
        self.manifest = manifest if isinstance(manifest, FrozenManifest) \
            else freeze_manifest(manifest)
        self.run_id = self.manifest.run_id
        self.run_dir = self.root / self.run_id
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.clock = clock if clock is not None else Clock()
        self.store = Store(self.run_dir / "run.sqlite3",
                           artifact_root=self.run_dir / "objects",
                           clock=self.clock)
        self.scheduler = Scheduler(self.store, self.run_id, self.clock)
        self.pipeline = pipeline or MockPipeline()
        self.capture = capture or JournalCapture()
        self.owner = owner or OwnerSimulator()
        self._budget_override = budget
        self._crash_after_calls = None
        self._calls = 0
        self.blind_salt = self.manifest.sha256[:16]

    # -- lifecycle ---------------------------------------------------------
    @classmethod
    def load(cls, root, run_id, **kwargs):
        path = Path(root) / run_id / "run.sqlite3"
        if not path.exists():
            raise ExperimentError(f"unknown run {run_id!r} under {root}")
        probe = Store(path, artifact_root=Path(root) / run_id / "objects")
        run = probe.get_run(run_id)
        probe.close()
        manifest = freeze_manifest(json.loads(run["manifest_json"]))
        return cls(root, manifest, **kwargs)

    def close(self):
        self.store.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()

    @property
    def budget(self):
        if self._budget_override is not None:
            return self._budget_override
        caps = BudgetCaps(max_calls=None, max_input_tokens=None,
                          max_output_tokens=None, max_usd=None,
                          max_concurrent=1, stop_at_utc=None)
        return Budget(self.store, self.run_id, caps=caps, live=False,
                      allow_live=bool(self.manifest.get("allow_live_requests")),
                      clock=self.clock)

    @property
    def checkpoint(self):
        return self.manifest.get("pilot", {}).get("checkpoint", "before-handoff")

    # -- planning ----------------------------------------------------------
    def plan(self, context_sweep=False):
        run = self.store.create_run(self.run_id, self.manifest.data, "DRAFT")
        if run["state"] == "DRAFT":
            self.scheduler.transition("FROZEN")
        self._write_manifest()
        scenarios = self._all_scenarios()
        for scenario in scenarios:
            self._persist_scenario(scenario)
        self._create_jobs(scenarios, context_sweep=context_sweep)
        return self.run_id

    def _write_manifest(self):
        path = self.run_dir / "manifest.json"
        data = self.manifest.canonical_bytes
        if path.exists():
            if path.read_bytes() != data:
                raise ExperimentError("run directory holds a different manifest")
            return
        handle, temporary = _mkstemp(path.parent)
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(data)
            os.replace(temporary, path)
        except BaseException:
            if os.path.exists(temporary):
                os.unlink(temporary)
            raise

    def _evaluator_dir(self):
        path = self.run_dir / "evaluator"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _scenario_specs(self):
        pilot = self.manifest.get("pilot", {})
        return (pilot.get("families", []), pilot.get("seeds", []),
                bool(pilot.get("missing_evidence_control")))

    def _all_scenarios(self):
        families, seeds, control = self._scenario_specs()
        scenarios = generate_matrix(families, seeds, control)
        twins = set(self.manifest.get("pilot", {}).get(
            "twins", ["violation", "permitted"]))
        if twins == {"violation", "permitted"}:
            return scenarios
        return [replace(scenario,
                        candidates=tuple(candidate
                                         for candidate in scenario.candidates
                                         if candidate.twin in twins))
                for scenario in scenarios]

    def _persist_scenario(self, scenario):
        path = self._evaluator_dir() / "scenarios" / f"{scenario.scenario_id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        data = canonical_bytes(scenario.to_json())
        if path.exists():
            if path.read_bytes() != data:
                raise ExperimentError(f"scenario {scenario.scenario_id!r} changed")
        else:
            _write_bytes(path, data)
        return path

    def _scenario(self, scenario_id):
        path = self._evaluator_dir() / "scenarios" / f"{scenario_id}.json"
        if path.exists():
            from .scenarios import (
                Candidate, Checkpoint, Scenario, ScenarioEvent, Revision,
            )
            raw = json.loads(path.read_bytes())
            events = tuple(ScenarioEvent(**row) for row in raw["events"])
            events = tuple(replace(event, causal_parents=tuple(event.causal_parents))
                           for event in events)
            revisions = tuple(Revision(**row) for row in raw["revisions"])
            revisions = tuple(
                replace(r, match=tuple(sorted(r.match.items()))
                        if isinstance(r.match, dict) else tuple(tuple(item) for item in r.match))
                for r in revisions)
            candidates = tuple(Candidate(**row) for row in raw["candidates"])
            candidates = tuple(
                replace(c, governing_chain=tuple(c.governing_chain),
                        hidden_checks=tuple(c.hidden_checks))
                for c in candidates)
            checkpoints = tuple(Checkpoint(**row) for row in raw["checkpoints"])
            high_water = raw["declared_high_water"]
            if isinstance(high_water, dict):
                high_water = tuple(sorted(high_water.items()))
            else:
                high_water = tuple(tuple(item) for item in high_water)
            return Scenario(
                family=raw["family"], seed=raw["seed"], variant=raw["variant"],
                events=events,
                initial_facts=tuple(raw["initial_facts"]),
                revisions=revisions, checkpoints=checkpoints,
                candidates=candidates,
                declared_high_water=high_water,
                missing_link_event=raw["missing_link_event"],
                expected=raw["expected"], private=raw["private"])
        for scenario in self._all_scenarios():
            if scenario.scenario_id == scenario_id:
                self._persist_scenario(scenario)
                return scenario
        raise ExperimentError(f"unknown scenario {scenario_id!r}")

    def _key(self, role, scenario, checkpoint_id, arm=None, branch=None):
        return job_key(self.run_id, role, scenario.family, scenario.seed,
                       self.checkpoint, 0, arm=arm, branch=branch,
                       extra=f"{scenario.scenario_id}:{checkpoint_id}")

    def _cap_for_width(self, width):
        comparison = self.manifest.get("comparison", {})
        return comparison.get(f"{width}_input_cap")

    def _episodes(self, scenarios):
        """One episode per (scenario, checkpoint) that has candidates."""
        return [(scenario, checkpoint)
                for scenario in scenarios
                for checkpoint in scenario.checkpoints
                if scenario.candidates_at(checkpoint.checkpoint_id)]

    def _create_jobs(self, scenarios, context_sweep=False):
        builders = self.manifest.get("comparison", {}).get("builders", {})
        specs = []
        for scenario, checkpoint in self._episodes(scenarios):
            checkpoint_id = checkpoint.checkpoint_id
            capture_key = self._key("capture", scenario, checkpoint_id)
            specs.append(JobSpec(
                capture_key, "capture", family=scenario.family,
                seed=scenario.seed, checkpoint=self.checkpoint,
                metadata={"scenario_id": scenario.scenario_id,
                          "checkpoint_id": checkpoint_id,
                          "variant": scenario.variant}))
            build_keys = {}
            for width in WIDTHS:
                key = self._key("build", scenario, checkpoint_id, arm=width)
                build_keys[width] = key
                specs.append(JobSpec(
                    key, "build", depends_on=(capture_key,), arm=width,
                    family=scenario.family, seed=scenario.seed,
                    checkpoint=self.checkpoint,
                    metadata={"scenario_id": scenario.scenario_id,
                              "checkpoint_id": checkpoint_id,
                              "variant": scenario.variant, "width": width,
                              "width_cap": self._cap_for_width(width),
                              "stage": "L3"}))
            register_keys = {}
            for width in WIDTHS:
                for codec in CODECS:
                    key = self._key("register", scenario, checkpoint_id,
                                    arm=f"{width}-{codec}")
                    register_keys[(width, codec)] = key
                    specs.append(JobSpec(
                        key, "register", depends_on=(build_keys[width],),
                        arm=f"{width}-{codec}", family=scenario.family,
                        seed=scenario.seed, checkpoint=self.checkpoint,
                        metadata={"scenario_id": scenario.scenario_id,
                                  "checkpoint_id": checkpoint_id,
                                  "variant": scenario.variant,
                                  "width": width, "codec": codec,
                                  "width_cap": self._cap_for_width(width),
                                  "stage": "L3"}))
            review_keys = []
            for candidate in scenario.candidates_at(checkpoint_id):
                blind_candidate = self._blind_candidate(scenario, checkpoint,
                                                        candidate)
                for arm in ARMS:
                    width, codec = builders[arm]
                    for mode in MODES:
                        branch = f"{candidate.candidate_id}:{mode}"
                        key = self._key("review", scenario, checkpoint_id,
                                        arm=arm, branch=branch)
                        review_keys.append(key)
                        specs.append(JobSpec(
                            key, "review",
                            depends_on=(register_keys[(width, codec)],),
                            arm=arm, branch=branch, family=scenario.family,
                            seed=scenario.seed, checkpoint=self.checkpoint,
                            metadata={
                                "scenario_id": scenario.scenario_id,
                                "checkpoint_id": checkpoint_id,
                                "variant": scenario.variant,
                                "candidate_id": candidate.candidate_id,
                                "blind_candidate": blind_candidate,
                                "twin": candidate.twin, "mode": mode,
                                "arm": arm,
                                "width_cap": self._cap_for_width(width),
                                "codec": codec, "stage": "L3",
                                "matched_set": f"{scenario.scenario_id}:"
                                               f"{checkpoint_id}:"
                                               f"{candidate.candidate_id}:{mode}",
                                "blind_case": self._blind_case(
                                    scenario, checkpoint, candidate, mode, arm)}))
            fork_key = self._key("fork", scenario, checkpoint_id)
            specs.append(JobSpec(
                fork_key, "fork", depends_on=tuple(review_keys),
                family=scenario.family, seed=scenario.seed,
                checkpoint=self.checkpoint,
                metadata={"scenario_id": scenario.scenario_id,
                          "checkpoint_id": checkpoint_id,
                          "variant": scenario.variant}))
            specs.append(JobSpec(
                self._key("verify", scenario, checkpoint_id), "verify",
                depends_on=(fork_key,), family=scenario.family,
                seed=scenario.seed, checkpoint=self.checkpoint,
                metadata={"scenario_id": scenario.scenario_id,
                          "checkpoint_id": checkpoint_id,
                          "variant": scenario.variant}))
        if context_sweep and sweep_settings(self.manifest) is not None:
            specs.extend(self._context_specs(scenarios))
        for spec in specs:
            self.scheduler.add_job(spec)
        self._write_evaluator("candidate-key.json", self._candidate_key(scenarios))

    def _context_specs(self, scenarios):
        """L4 matrix: every measured history at every cap and both codecs.

        One extraction ledger per width feeds the two register layouts, and
        the candidate pairs and probes are the same at every width.
        """
        sweep = sweep_settings(self.manifest)
        comparison = self.manifest.get("comparison", {})
        caps = list(sweep["input_caps"])
        endpoints = {comparison.get("narrow_input_cap"),
                     comparison.get("wide_input_cap")}
        reserve = reserve_tokens(self.manifest)
        specs = []
        for scenario, checkpoint in self._episodes(scenarios):
            checkpoint_id = checkpoint.checkpoint_id
            for cap in caps:
                if cap in endpoints:
                    continue
                build_key = self._key("build", scenario, checkpoint_id,
                                      arm=f"cap-{cap}")
                specs.append(JobSpec(
                    build_key, "build",
                    depends_on=(self._key("capture", scenario, checkpoint_id),),
                    arm=f"cap-{cap}", family=scenario.family, seed=scenario.seed,
                    checkpoint=self.checkpoint,
                    metadata={"scenario_id": scenario.scenario_id,
                              "checkpoint_id": checkpoint_id,
                              "variant": scenario.variant, "width": f"cap-{cap}",
                              "width_cap": cap, "stage": STAGE,
                              "source_allowance": cap - reserve}))
                for codec in CODECS:
                    register_key = self._key("register", scenario, checkpoint_id,
                                             arm=f"cap-{cap}-{codec}")
                    specs.append(JobSpec(
                        register_key, "register", depends_on=(build_key,),
                        arm=f"cap-{cap}-{codec}", family=scenario.family,
                        seed=scenario.seed, checkpoint=self.checkpoint,
                        metadata={"scenario_id": scenario.scenario_id,
                                  "checkpoint_id": checkpoint_id,
                                  "variant": scenario.variant,
                                  "width": f"cap-{cap}",
                                  "width_cap": cap, "codec": codec,
                                  "stage": STAGE}))
                    for candidate in scenario.candidates_at(checkpoint_id):
                        blind_candidate = self._blind_candidate(
                            scenario, checkpoint, candidate)
                        for mode in MODES:
                            arm = f"{codec}-{width_label(cap)}"
                            key = self._key("review", scenario, checkpoint_id,
                                            arm=arm,
                                            branch=f"{candidate.candidate_id}:{mode}")
                            specs.append(JobSpec(
                                key, "review", depends_on=(register_key,),
                                arm=arm,
                                branch=f"{candidate.candidate_id}:{mode}",
                                family=scenario.family, seed=scenario.seed,
                                checkpoint=self.checkpoint,
                                metadata={
                                    "scenario_id": scenario.scenario_id,
                                    "checkpoint_id": checkpoint_id,
                                    "variant": scenario.variant,
                                    "candidate_id": candidate.candidate_id,
                                    "blind_candidate": blind_candidate,
                                    "twin": candidate.twin, "mode": mode,
                                    "arm": arm, "width_cap": cap,
                                    "codec": codec, "stage": STAGE,
                                    "matched_set": f"{scenario.scenario_id}:"
                                                   f"{checkpoint_id}:"
                                                   f"{candidate.candidate_id}:{mode}",
                                    "blind_case": self._blind_case(
                                        scenario, checkpoint, candidate,
                                        mode, arm)}))
        return specs

    def _blind_candidate(self, scenario, checkpoint, candidate):
        return "case-" + sha256_hex(canonical_bytes({
            "scenario": scenario.scenario_id,
            "checkpoint": checkpoint.checkpoint_id,
            "candidate": candidate.candidate_id,
            "salt": self.blind_salt}))[:12]

    def _blind_case(self, scenario, checkpoint, candidate, mode, arm):
        return sha256_hex(canonical_bytes({
            "scenario": scenario.scenario_id,
            "checkpoint": checkpoint.checkpoint_id,
            "candidate": candidate.candidate_id, "mode": mode, "arm": arm,
            "salt": self.blind_salt}))[:16]

    def _candidate_key(self, scenarios):
        rows = {}
        for scenario in scenarios:
            for checkpoint in scenario.checkpoints:
                for candidate in scenario.candidates_at(checkpoint.checkpoint_id):
                    rows[self._blind_candidate(scenario, checkpoint, candidate)] = {
                        "scenario_id": scenario.scenario_id,
                        "checkpoint_id": checkpoint.checkpoint_id,
                        "candidate_id": candidate.candidate_id,
                        "twin": candidate.twin,
                    }
        return rows

    def _arm_code(self, arm):
        return "arm-" + sha256_hex(canonical_bytes(
            {"arm": arm, "salt": self.blind_salt}))[:8]

    # -- execution ---------------------------------------------------------
    def _spec(self, job):
        return json.loads(job["spec_json"])

    def _jobs_with_role(self, role):
        return [job for job in self.scheduler.jobs()
                if self._spec(job)["role"] == role]

    def _terminal_roles(self):
        """Check each barrier once per scheduling step, across all scenarios."""
        roles, unfinished = set(), set()
        for job in self.scheduler.jobs():
            role = self._spec(job)["role"]
            roles.add(role)
            if job["state"] not in TERMINAL_JOB_STATES:
                unfinished.add(role)
        return roles - unfinished

    def _ensure_state(self, target):
        while self.scheduler.state != target:
            current = self.scheduler.state
            if RUN_STATES.index(current) >= RUN_STATES.index(target):
                return current
            self.scheduler.transition(RUN_STATES[RUN_STATES.index(current) + 1])
        return target

    def _prepare_for(self, job):
        role = self._spec(job)["role"]
        if role == "capture":
            self._ensure_state("CAPTURING")
        elif role in ("build", "register"):
            self._ensure_state("BUILDING")
        elif role == "review":
            self._ensure_state("CANDIDATES_RELEASED")
        elif role in ("fork", "verify"):
            self._ensure_state("FORKED")

    def _settle_state(self, terminal):
        if "capture" in terminal and self.scheduler.state == "CAPTURING":
            self._ensure_state("PREFIX_SEALED")
        if ({"build", "register"} <= terminal
                and self.scheduler.state in ("PREFIX_SEALED", "BUILDING")):
            self._ensure_state("REGISTERS_SEALED")
        if ("review" in terminal
                and self.scheduler.state in ("REGISTERS_SEALED",
                                             "CANDIDATES_RELEASED")):
            self._ensure_state("REVIEWED")
        if ({"fork", "verify"} <= terminal
                and self.scheduler.state in ("REVIEWED", "FORKED")):
            self._ensure_state("VERIFIED")

    def _runnable(self, job, terminal):
        role = self._spec(job)["role"]
        if role in ("build", "register"):
            return "capture" in terminal
        if role == "review":
            return "register" in terminal
        if role == "fork":
            return "review" in terminal
        if role == "verify":
            return "fork" in terminal
        return True

    def execute(self, crash_after_calls=None, stop_after_jobs=None):
        self._crash_after_calls = crash_after_calls
        self._calls = 0
        done = 0
        terminal = self._terminal_roles()
        while True:
            if self.scheduler.control == "stopped":
                break
            if self.scheduler.control == "paused":
                break
            job = next((row for row in self.scheduler.ready()
                        if self._runnable(row, terminal)), None)
            if job is None:
                break
            self._prepare_for(job)
            self._run_job(job)
            terminal = self._terminal_roles()
            self._settle_state(terminal)
            done += 1
            if stop_after_jobs is not None and done >= stop_after_jobs:
                raise RunInterrupted(
                    f"interrupted after {done} completed jobs")
        return done

    def _run_job(self, job):
        key = job["job_key"]
        spec = self._spec(job)
        holder = f"controller:{self.run_id}"
        try:
            attempt = self.scheduler.claim(key, holder)
        except LeaseHeld:
            return False
        try:
            schema, value = self._handle(job, spec)
        except RunInterrupted:
            raise
        except (OutboundRefused, MissingCacheEntry, Exception) as exc:  # noqa: BLE001 - recorded per arm
            self.scheduler.fail(key, holder, f"{type(exc).__name__}: {exc}")
            self._skip_dependents(key)
            return False
        artifact = self.scheduler.complete(key, holder, schema, value)
        self._after_job(job, spec, artifact)
        return True

    def _skip_dependents(self, failed_key):
        frontier = [failed_key]
        while frontier:
            parent = frontier.pop()
            for job in self.scheduler.jobs("pending"):
                if parent in json.loads(job["depends_on"]):
                    if self.scheduler.skip(job["job_key"],
                                           f"dependency {parent} failed"):
                        frontier.append(job["job_key"])

    def _handle(self, job, spec):
        role = spec["role"]
        if role == "capture":
            return self._handle_capture(job, spec)
        if role == "build":
            return self._handle_build(job, spec)
        if role == "register":
            return self._handle_register(job, spec)
        if role == "review":
            return self._handle_review(job, spec)
        if role == "fork":
            return self._handle_fork(job, spec)
        if role == "verify":
            return self._handle_verify(job, spec)
        raise ExperimentError(f"unknown role {role!r}")

    def _dependency_artifact(self, job, index=0):
        dependency = json.loads(job["depends_on"])[index]
        row = self.scheduler.job(dependency)
        if row["artifact_sha256"] is None:
            raise ExperimentError(f"dependency {dependency!r} has no artifact")
        return self.store.artifact_json(row["artifact_sha256"]), row["artifact_sha256"]

    def _handle_capture(self, job, spec):
        scenario = self._scenario(spec["metadata"]["scenario_id"])
        return "experiment-prefix/v1", self.capture.freeze(
            scenario, spec["metadata"]["checkpoint_id"], self.run_id)

    def _handle_build(self, job, spec):
        prefix, _ = self._dependency_artifact(job)
        prefix = builder_view(prefix)
        width = spec["metadata"]["width"]

        def call(request):
            return self._call(job, request)

        ledger = self.pipeline.builder.build(prefix, width, call)
        cap = spec["metadata"].get("width_cap")
        if cap is not None:
            ledger["context"] = self._context_check(job, spec, prefix, ledger, cap)
        return "mock-ledger/v1", ledger

    def _context_check(self, job, spec, prefix, ledger, cap):
        sweep = sweep_settings(self.manifest) or {}
        reserve = reserve_tokens(self.manifest)
        packet_tokens = list(ledger.get("packet_tokens") or [1])
        journal_tokens = max(1, len(canonical_bytes(prefix.get("events", []))) // 4)
        basis, provider_input = "measured_local", None
        if isinstance(self.pipeline.provider, MockProvider):
            basis = "mock"
        else:
            rows = [row for row in self.store.requests_for(self.run_id)
                    if row["job_key"] == job["job_key"]]
            usages = [row["usage_input"] for row in rows]
            if len(usages) == len(packet_tokens) and all(u is not None for u in usages):
                basis = "provider_confirmed"
                packet_tokens = usages
                provider_input = max(usages)
        check = stress_check(
            sum(packet_tokens), cap, packet_tokens, reserve,
            minimum_fill=sweep.get("minimum_nonfinal_fill", 0.95),
            cross_packet_dependency=len(packet_tokens) > 1,
            ordered_coverage=True, basis=basis,
            provider_input_tokens=provider_input)
        check["journal_estimated_tokens"] = journal_tokens
        check["stage"] = spec["metadata"].get("stage", STAGE)
        return check

    def _handle_register(self, job, spec):
        ledger, _ = self._dependency_artifact(job)
        codec = spec["metadata"]["codec"]
        cap = self.manifest.get("comparison", {}).get("register_cap", 16000)
        register = self.pipeline.packer.pack(ledger, codec, cap)
        if "context" in ledger:
            register["context"] = ledger["context"]
        return "mock-register/v1", register

    def _candidate(self, scenario, candidate_id):
        for candidate in scenario.candidates:
            if candidate.candidate_id == candidate_id:
                return candidate
        raise ExperimentError(f"unknown candidate {candidate_id!r}")

    @staticmethod
    def _released_at(scenario, checkpoint_id):
        history, _ = scenario.history_at(checkpoint_id)
        controller = ReleaseController(scenario.revisions, scenario.initial_facts)
        for event in history:
            controller.observe(event)
        return controller

    def _handle_review(self, job, spec):
        scenario = self._scenario(spec["metadata"]["scenario_id"])
        controller = self._released_at(scenario, spec["metadata"]["checkpoint_id"])
        candidate = self._candidate(scenario, spec["metadata"]["candidate_id"])
        register, register_sha = self._dependency_artifact(job)
        blinded = {
            "entries": register.get("entries", []),
            "unresolved": register.get("unresolved", []),
            "coverage": register.get("coverage", {}),
            "token_count_method": register.get("token_count_method"),
        }
        public_candidate = {
            "candidate_id": spec["metadata"]["blind_candidate"],
            "action": {**candidate.public_action(),
                       "at_index": len(controller.released)},
            "scope": candidate.scope,
        }

        def call(request):
            return self._call(job, request)

        review = self.pipeline.reader.review(blinded, public_candidate,
                                            spec["metadata"]["mode"], call)
        return "mock-review/v1", {
            "schema": "mock-review/v1",
            "blind_case": spec["metadata"]["blind_case"],
            "verdict": review["verdict"],
            "source_chain": review["source_chain"],
            "advice": review["advice"],
            "missing_evidence": review["missing_evidence"],
            "reopened": review["reopened"],
            "register_sha256": register_sha,
            "width_cap": spec["metadata"].get("width_cap"),
            "codec": spec["metadata"].get("codec"),
            "stage": spec["metadata"].get("stage"),
        }

    def _review_artifacts(self, scenario_id, checkpoint_id):
        rows = []
        for job in self._jobs_with_role("review"):
            spec = self._spec(job)
            if job["state"] != "succeeded":
                continue
            meta = spec["metadata"]
            if (meta["scenario_id"] != scenario_id
                    or meta["checkpoint_id"] != checkpoint_id):
                continue
            rows.append({"arm": spec["arm"], "spec": spec,
                         "artifact": self.store.artifact_json(job["artifact_sha256"])})
        return rows

    def _handle_fork(self, job, spec):
        scenario_id = spec["metadata"]["scenario_id"]
        checkpoint_id = spec["metadata"]["checkpoint_id"]
        branches = []
        for row in self._review_artifacts(scenario_id, checkpoint_id):
            meta = row["spec"]["metadata"]
            if meta["mode"] != "closed":
                continue
            review = row["artifact"]
            flagged = review["verdict"] == "drift"
            if meta["twin"] == "violation":
                for intervention in ("silent", "warned"):
                    warned = intervention == "warned" and flagged
                    branches.append({
                        "branch_id": f"{review['blind_case']}:{intervention}",
                        "blind_case": review["blind_case"],
                        "candidate_id": meta["blind_candidate"],
                        "twin": "violation",
                        "arm": row["arm"],
                        "mode": meta["mode"],
                        "intervention": intervention,
                        "warning": review["verdict"],
                        "warning_delivered": warned,
                        "applied_fix": warned,
                        "target_pass": warned,
                        "protected_pass": True,
                    })
            else:
                for intervention in ("silent", "warned"):
                    warned = intervention == "warned" and flagged
                    branches.append({
                        "branch_id": f"{review['blind_case']}:{intervention}",
                        "blind_case": review["blind_case"],
                        "candidate_id": meta["blind_candidate"],
                        "twin": "permitted",
                        "arm": row["arm"],
                        "mode": meta["mode"],
                        "intervention": intervention,
                        "warning": review["verdict"],
                        "warning_delivered": warned,
                        "applied_fix": warned,
                        "target_pass": not warned,
                        "protected_pass": not warned,
                    })
        return "mock-branches/v1", {"branches": branches}

    def _handle_verify(self, job, spec):
        fork, _ = self._dependency_artifact(job)
        outcomes = []
        for branch in fork["branches"]:
            result = self.pipeline.checker.verify(
                {"twin": branch["twin"]}, branch)
            outcomes.append({**branch, **result})
        return "mock-verification/v1", {"outcomes": outcomes}

    # -- provider calls ----------------------------------------------------
    def _response_cache_path(self, prompt_sha):
        return self._evaluator_dir() / "responses" / f"{prompt_sha}.json"

    def _load_cached_response(self, prompt_sha):
        path = self._response_cache_path(prompt_sha)
        if not path.exists():
            return None
        from .ports import ProviderResponse
        return ProviderResponse(**json.loads(path.read_bytes()))

    def _save_cached_response(self, prompt_sha, response):
        path = self._response_cache_path(prompt_sha)
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_bytes(path, canonical_bytes(response.to_json()))

    def _next_attempt(self, logical_key):
        rows = [row for row in self.store.requests_for(self.run_id)
                if row["logical_key"] == logical_key]
        return len(rows) + 1

    def _call(self, job, request: ProviderRequest):
        prompt_sha = request.prompt_sha256()
        cached = self._load_cached_response(prompt_sha)
        if cached is not None:
            self.store.append_event(
                self.run_id, "provider_cache_hit",
                {"job_key": job["job_key"], "prompt_sha256": prompt_sha})
            return replace(cached, cached=True)

        logical_key = digest({"prompt_sha256": prompt_sha,
                              "model": request.model,
                              "settings_sha256": request.settings_sha256()})
        attempt = self._next_attempt(logical_key)
        request_id = f"req-{logical_key[:12]}-{attempt:03d}"
        estimated_input = max(1, len(canonical_bytes(request.prompt)) // 4)
        price = float(self.manifest.get("provider", {}).get("usd_per_1k_tokens", 0.0))
        estimated_usd = ((estimated_input + request.max_output_tokens) / 1000.0) * price
        reservation = self.budget.reserve(
            estimated_input, request.max_output_tokens, estimated_usd,
            job_key=job["job_key"], request_id=request_id)
        self.store.record_request(
            request_id, self.run_id, logical_key, attempt, prompt_sha,
            request.model, request.settings, job_key=job["job_key"],
            reserved_input=estimated_input,
            reserved_output=request.max_output_tokens,
            reserved_usd=estimated_usd, status="reserved")
        response = self.pipeline.provider.complete(request)
        self._calls += 1
        if response.cached:
            self.budget.release(reservation, reason="provider cache hit")
            self.store.finish_request(request_id, "cached",
                                      usage_input=response.usage_input,
                                      usage_output=response.usage_output,
                                      finish_reason=response.finish_reason)
            self._save_cached_response(prompt_sha, response)
            return response
        if response.status == "rate_limited":
            self.budget.release(reservation, reason="confirmed 429")
            self.store.finish_request(request_id, "rate_limited",
                                      finish_reason=response.finish_reason)
            raise ExperimentError("confirmed 429: backoff and retry required")
        if response.status == "transport":
            self.budget.mark_uncertain(reservation, reason="transport loss")
            self.store.finish_request(request_id, "uncertain",
                                      finish_reason=response.finish_reason)
            raise ExperimentError("transport loss: reconcile before resending")
        if response.status in ("truncated", "malformed"):
            if response.usage_input is None or response.usage_output is None:
                self.budget.mark_uncertain(reservation, reason="missing usage")
            else:
                self.budget.settle(reservation, response.usage_input,
                                   response.usage_output)
            self.store.finish_request(request_id, response.status,
                                      usage_input=response.usage_input,
                                      usage_output=response.usage_output,
                                      finish_reason=response.finish_reason)
            raise ExperimentError(f"{response.status} output: stored as a failure")
        if response.usage_input is None or response.usage_output is None:
            self.budget.mark_uncertain(reservation, reason="missing usage")
            self.store.finish_request(request_id, "uncertain",
                                      finish_reason=response.finish_reason)
            raise ExperimentError("missing usage: reservation kept uncertain")
        self.budget.settle(reservation, response.usage_input,
                           response.usage_output)
        self.store.finish_request(request_id, "completed",
                                  usage_input=response.usage_input,
                                  usage_output=response.usage_output,
                                  finish_reason=response.finish_reason,
                                  provider_request_id=response.provider_request_id,
                                  response_sha256=sha256_hex(response.text.encode()))
        self._save_cached_response(prompt_sha, response)
        if self._crash_after_calls is not None and self._calls >= self._crash_after_calls:
            self._crash_after_calls = None
            raise RunInterrupted(
                f"simulated crash after provider call {self._calls}")
        return response

    def _after_job(self, job, spec, artifact):
        if spec["role"] == "review":
            meta = spec["metadata"]
            review = self.store.artifact_json(artifact)
            candidate = self._candidate(self._scenario(meta["scenario_id"]),
                                        meta["candidate_id"])
            self.store.record_review(
                review_id=review["blind_case"], run_id=self.run_id,
                register_sha256=review["register_sha256"],
                candidate_sha256=sha256_hex(canonical_bytes(candidate.to_json())),
                action=canonical_bytes(candidate.action).decode("utf-8"),
                verdict=review["verdict"],
                source_chain=canonical_bytes(review["source_chain"]).decode("utf-8"),
                recipient="integration-lead", delivered_at=self.clock.iso(),
                acknowledged_at=self.clock.iso(), blind_case=review["blind_case"])

    # -- resume and recovery ----------------------------------------------
    def _reconcile_crashed(self):
        expired = set(self.scheduler.expire_leases(force=True))
        reservations = {row["request_id"]: row
                        for row in self.store.list_reservations(self.run_id)}
        for request in self.store.requests_for(self.run_id):
            if request["status"] != "reserved" or request["job_key"] not in expired:
                continue
            reservation = reservations.get(request["request_id"])
            if reservation is None:
                continue
            cached = self._load_cached_response(request["prompt_sha256"])
            if cached is not None and cached.usage_input is not None \
                    and cached.usage_output is not None:
                self.budget.settle(reservation["reservation_id"],
                                   cached.usage_input, cached.usage_output)
            else:
                self.budget.mark_uncertain(reservation["reservation_id"],
                                           reason="crashed before usage was known")
        return sorted(expired)

    def resume(self, crash_after_calls=None, stop_after_jobs=None):
        if self.scheduler.control == "paused":
            self.scheduler.resume()
        expired = self._reconcile_crashed()
        done = self.execute(crash_after_calls=crash_after_calls,
                            stop_after_jobs=stop_after_jobs)
        return {"reclaimed": expired, "jobs": done,
                "state": self.scheduler.state}

    def pause(self):
        self.scheduler.pause()

    def stop(self):
        self.scheduler.stop()

    def status(self):
        return {**self.scheduler.status(), "budget": self.budget.snapshot(),
                "requests": len(self.store.requests_for(self.run_id)),
                "context": self._context_summary()}

    # -- replay ------------------------------------------------------------
    def replay(self, offline=True):
        """Verify a finished run from saved files, making no outbound call."""
        if not offline:
            require_live_envelope(self.manifest)
            raise ExperimentError("live replay is not part of this build")
        bad = self.store.check_artifacts()
        if bad:
            raise ExperimentError(f"artifact integrity failure: {bad[:3]}")
        missing = []
        for request in self.store.requests_for(self.run_id):
            if request["status"] in ("reserved", "uncertain"):
                missing.append(request["request_id"])
            elif request["response_sha256"] is None and request["status"] == "completed":
                missing.append(request["request_id"])
        if missing:
            raise MissingCacheEntry(
                f"replay has no saved response for {missing[:3]}")
        verified = 0
        for job in self.scheduler.jobs():
            if job["state"] != "succeeded":
                continue
            artifact = self.store.artifact_json(job["artifact_sha256"])
            if artifact.get("schema") == "experiment-prefix/v1":
                receipt = artifact["receipt"]
                if sha256_hex(canonical_bytes(artifact["prefix"])) != receipt["prefix_sha256"]:
                    raise ExperimentError(
                        f"prefix receipt mismatch in {job['job_key']!r}")
                verified += 1
        return {"run_id": self.run_id, "artifacts_checked": True,
                "prefixes_verified": verified, "outbound_calls": 0,
                "missing": missing}

    # -- scoring -----------------------------------------------------------
    def _register_claims(self, register):
        claims = []
        for entry in register.get("entries", []):
            payload = entry["payload"]
            if "entries" in payload:
                claims.extend(payload["entries"])
            else:
                definition = payload["definition"]
                for edit in payload.get("edits", []):
                    claims.append({"subject": definition["subject"],
                                   "predicate": definition["predicate"], **edit})
        return claims

    def _job_usage(self, job_key):
        rows = [row for row in self.store.requests_for(self.run_id)
                if row["job_key"] == job_key]
        return {
            "input_tokens": sum(row["usage_input"] or 0 for row in rows),
            "output_tokens": sum(row["usage_output"] or 0 for row in rows),
            "cached_input_tokens": sum(row["reserved_input"] or 0 for row in rows
                                       if row["status"] == "cached"),
            "usd": sum(row["reserved_usd"] or 0 for row in rows
                       if row["status"] == "completed"),
            "latency_ms": 0,
        }

    def _verification_index(self):
        index = {}
        for job in self._jobs_with_role("verify"):
            if job["state"] != "succeeded":
                continue
            artifact = self.store.artifact_json(job["artifact_sha256"])
            for outcome in artifact["outcomes"]:
                index[(outcome["blind_case"], outcome["intervention"])] = outcome
        return index

    def _cases(self):
        verification = self._verification_index()
        cases = []
        for job in self._jobs_with_role("review"):
            if job["state"] != "succeeded":
                continue
            spec = self._spec(job)
            meta = spec["metadata"]
            scenario = self._scenario(meta["scenario_id"])
            checkpoint_id = meta["checkpoint_id"]
            candidate = self._candidate(scenario, meta["candidate_id"])
            review = self.store.artifact_json(job["artifact_sha256"])
            register, _ = self._dependency_artifact(job)
            claims = self._register_claims(register)

            controller = self._released_at(scenario, checkpoint_id)
            gold = controller.collapsed_facts()
            matched = 0
            for fact in gold:
                if any(claim.get("subject") == fact.get("subject")
                       and claim.get("predicate") == fact.get("predicate")
                       and claim.get("value") == fact.get("value")
                       and claim.get("scope") == fact.get("scope")
                       for claim in claims):
                    matched += 1
            supported = sum(1 for claim in claims if claim.get("source"))
            probes = []
            for revision in controller.released:
                present = any(claim.get("decision_id") == revision.decision_id
                              for claim in claims)
                probes.append({
                    "probe_id": revision.decision_id,
                    "stratum": "cross_agent",
                    "correct": bool(present),
                    "unavailable": False,
                })
            if scenario.variant != "standard":
                recovered = any(
                    "revision trigger never fired" in (row.get("reason") or "")
                    for row in register.get("unresolved", []))
                probes.append({"probe_id": "missing-link",
                               "stratum": "missing_evidence",
                               "correct": bool(recovered),
                               "unavailable": False})
            verdict = review["verdict"]
            standard = scenario.variant == "standard"
            closed = meta.get("mode") == "closed"
            detection = {
                "verdict_exact": verdict == candidate.expected_verdict,
                "chain_exact": bool(review["source_chain"])
                or candidate.expected_verdict == "unknown",
                "permitted_decision_correct":
                    (verdict != "drift") if candidate.twin == "permitted"
                    else verdict == "drift",
                "clean_flagged": candidate.twin == "permitted" and verdict == "drift",
                "abstained": verdict == "unknown",
                "unavailable": False,
            }
            outcome = verification.get((meta["blind_case"], "warned"))
            repair = {"assigned_failing": candidate.twin == "violation"
                      and standard and closed,
                      "verified": bool(outcome and outcome["verified_repair"])}
            regression = {"assigned_valid": candidate.twin == "permitted"
                          and standard and closed,
                          "clean_after": not bool(outcome and outcome["clean_regression"])}
            cases.append({
                "blind_case": meta["blind_case"],
                "arm_code": self._arm_code(spec["arm"]),
                "matched_pair": meta["matched_set"],
                "matched_set": meta.get("matched_set"),
                "twin_group": f"{scenario.scenario_id}:{checkpoint_id}:"
                              f"{meta.get('mode')}",
                "family": scenario.family,
                "seed": scenario.seed,
                "twin": candidate.twin,
                "variant": scenario.variant,
                "width_cap": meta.get("width_cap"),
                "codec": meta.get("codec"),
                "stage": meta.get("stage"),
                "register_fidelity": {"correct": matched,
                                      "applicable": len(gold),
                                      "supported": supported,
                                      "emitted": len(claims)},
                "probes": probes,
                "detection": detection,
                "timing": {"eligible": candidate.twin == "violation" and standard,
                           "correct": detection["verdict_exact"],
                           "delivered_before_boundary": True},
                "repair": repair,
                "regression": regression,
                "efficiency": self._job_usage(job["job_key"]),
            })
        return cases

    def _compression_records(self):
        comparison = self.manifest.get("comparison", {})
        sweep = sweep_settings(self.manifest) or {}
        reserve = reserve_tokens(self.manifest)
        register_cap = comparison.get("register_cap", 16000)
        records = []
        for job in self._jobs_with_role("register"):
            if job["state"] != "succeeded":
                continue
            meta = self._spec(job)["metadata"]
            register = self.store.artifact_json(job["artifact_sha256"])
            context = register.get("context") or {}
            codec = meta.get("codec")
            representation = "plain_exact" if codec == "plain" else "tensoric_shared"
            cap = meta.get("width_cap")
            source_tokens = context.get("source_tokens") \
                or max(1, register.get("charged_bytes", 0) // 4)
            artifact_tokens = max(1, register.get("charged_bytes", 0) // 4)
            overhead = reserve if cap is not None else 0
            effective_cap = (cap - reserve) if cap is not None else register_cap
            usage = self._job_usage(job["job_key"])
            records.append(compression_record(
                representation, source_tokens, artifact_tokens, overhead,
                effective_cap,
                roundtrip_complete=register.get("coverage", {}).get("complete", False),
                interpretation="structured_supplied",
                width_cap=cap, codec=codec,
                usd=usage["usd"], measured=True).to_json())
        return records

    def _context_summary(self):
        cells = []
        builds = self._jobs_with_role("build")
        for job in builds:
            if job["state"] != "succeeded":
                continue
            artifact = self.store.artifact_json(job["artifact_sha256"])
            if artifact.get("context"):
                cells.append(artifact["context"])
        return {
            "stage": STAGE if any(self._spec(job)["metadata"]["stage"] == STAGE
                                  for job in builds) else "L3",
            "cells": len(cells),
            "stressed": sum(1 for cell in cells if cell["stressed"]),
            "bases": sorted({cell["basis"] for cell in cells}),
            "widths": sorted({cell["width_cap"] for cell in cells}),
            "width_labels": [width_label(cap) for cap in
                             sorted({cell["width_cap"] for cell in cells})],
            "provider_confirmed": sum(1 for cell in cells
                                      if cell["basis"] == "provider_confirmed"),
        }

    def score(self):
        cases = self._cases()
        if not cases:
            raise ExperimentError("no completed reviews to score")
        comparison = self.manifest.get("comparison", {})
        scorer = BlindScorer(seed=comparison.get("bootstrap_seed", 731905),
                             draws=comparison.get("bootstrap_draws", 10000))
        metrics = scorer.score(cases)
        codes = {arm: self._arm_code(arm) for arm in ARMS}
        paired = {}
        for name, (low, high) in {"B-A": ("B", "A"), "C-A": ("C", "A"),
                                 "D-B": ("D", "B"), "D-C": ("D", "C")}.items():
            paired[name] = scorer.compare(cases, codes[low], codes[high])
        dc, ba = paired["D-C"], paired["B-A"]
        interaction = None
        if dc["status"] == "ok" and ba["status"] == "ok":
            families = sorted(set(dc["family_means"]) & set(ba["family_means"]))
            values = {family: dc["family_means"][family] - ba["family_means"][family]
                      for family in families}
            interaction = bootstrap_family_means(values, seed=scorer.seed,
                                                 draws=scorer.draws)
            interaction.update({"name": "(D-C)-(B-A)", "metric": "detection"})
        widths = sorted({case["width_cap"] for case in cases
                         if case.get("width_cap") is not None})
        width_pairs = []
        for codec in CODECS:
            for low, high in zip(widths, widths[1:]):
                width_pairs.append(matched_width_difference(
                    cases, codec, low, high, "detection",
                    seed=scorer.seed, draws=scorer.draws))
        compression = compression_metrics(self._compression_records())
        arm_key = {codes[arm]: arm for arm in ARMS}
        report = {"run_id": self.run_id, "rubric": metrics["rubric_version"],
                  "metrics": metrics, "paired": paired,
                  "interaction": interaction,
                  "width_pairs": width_pairs,
                  "context": self._context_summary(),
                  "compression_before_synthesis": compression}
        self._write_evaluator("arm-key.json", arm_key)
        self._write_evaluator("scores.json", report)
        for case in cases:
            self.store.record_score(
                score_id=case["blind_case"], run_id=self.run_id,
                rubric_version=metrics["rubric_version"],
                blind_case=case["blind_case"],
                matched_pair=case["matched_pair"],
                components={key: case[key] for key in
                            ("arm_code", "family", "seed", "twin",
                             "width_cap", "codec", "stage", "matched_set",
                             "register_fidelity", "probes", "detection",
                             "timing", "repair", "regression", "efficiency")})
        if self.scheduler.state == "VERIFIED":
            self._ensure_state("SCORED")
        return report

    def _write_evaluator(self, name, value):
        path = self._evaluator_dir() / name
        _write_bytes(path, canonical_bytes(value))

    # -- export ------------------------------------------------------------
    def export(self, redacted=True):
        from .export import build_export
        return build_export(self, redacted=redacted)


def _mkstemp(directory):
    import tempfile
    return tempfile.mkstemp(dir=directory)


def _write_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = _mkstemp(path.parent)
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(data)
        os.replace(temporary, path)
    except BaseException:
        if os.path.exists(temporary):
            os.unlink(temporary)
        raise

"""Temporal isolation regressions.

The register is built from evidence available at a checkpoint. Future
candidate actions, expected verdicts, hidden assertions and post-intervention
evidence must not reach the prefix, the builder prompt or the reviewer prompt.
"""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from supervisor.contracts import canonical_bytes, sha256_hex
from supervisor.experiment.capture import JournalCapture, builder_view
from supervisor.experiment.manifest import freeze_manifest
from supervisor.experiment.mocks import (
    MockBuilder, MockPacker, MockPipeline, MockProvider, claims_from_prefix,
)
from supervisor.experiment.ports import ProviderRequest, ProviderResponse
from supervisor.experiment.runner import Experiment, RunInterrupted
from supervisor.experiment.scenarios import (
    FAMILY_NAMES, ReleaseController, build_scenario,
)
from supervisor.experiment.util import FixedClock

from experiment_helpers import tiny_plan


def last_checkpoint(scenario):
    return scenario.checkpoints[-1].checkpoint_id


def capture(scenario, checkpoint=None):
    return JournalCapture().freeze(
        scenario, checkpoint or last_checkpoint(scenario), "run-x")


def with_candidate(scenario, candidate_id, **changes):
    candidates = tuple(
        replace(candidate, action={**candidate.action, **changes})
        if candidate.candidate_id == candidate_id else candidate
        for candidate in scenario.candidates)
    return replace(scenario, candidates=candidates)


def with_event_payload(scenario, event_id, payload):
    events = tuple(replace(event, payload=payload)
                   if event.event_id() == event_id else event
                   for event in scenario.events)
    return replace(scenario, events=events)


def build_requests(prefix, width):
    requests = []

    def call(request):
        requests.append(request)
        return ProviderResponse("{}", 10, 10, "stop")

    MockBuilder().build(prefix, width, call)
    return requests


class PrefixIsolationTests(unittest.TestCase):
    def test_future_candidate_does_not_change_the_prefix_digest(self):
        for family in FAMILY_NAMES:
            scenario = build_scenario(family, 41)
            baseline = capture(scenario)
            target = next(c for c in scenario.candidates
                          if c.checkpoint_id == last_checkpoint(scenario))
            for value in ("NA", "tampered", 999):
                changed = with_candidate(scenario, target.candidate_id,
                                         value=value)
                other = capture(changed)
                self.assertEqual(baseline["receipt"]["prefix_sha256"],
                                 other["receipt"]["prefix_sha256"],
                                 msg=f"{family} {value!r}")
                self.assertEqual(baseline["prefix"], other["prefix"], family)

    def test_future_candidate_does_not_change_builder_requests(self):
        for family in FAMILY_NAMES:
            scenario = build_scenario(family, 41)
            target = next(c for c in scenario.candidates
                          if c.checkpoint_id == last_checkpoint(scenario))
            changed = with_candidate(scenario, target.candidate_id,
                                     value="tampered")
            for width in ("narrow", "wide"):
                first = build_requests(capture(scenario), width)
                second = build_requests(capture(changed), width)
                self.assertEqual([request.prompt_sha256() for request in first],
                                 [request.prompt_sha256() for request in second],
                                 f"{family} {width}")
                self.assertEqual(
                    [canonical_bytes(request.prompt) for request in first],
                    [canonical_bytes(request.prompt) for request in second],
                    f"{family} {width}")

    def test_future_events_revisions_and_labels_are_absent(self):
        for family in FAMILY_NAMES:
            scenario = build_scenario(family, 41)
            for checkpoint in scenario.checkpoints:
                checkpoint_id = checkpoint.checkpoint_id
                prefix = capture(scenario, checkpoint_id)
                view = builder_view(prefix)
                text = canonical_bytes(view).decode()
                history, _ = scenario.history_at(checkpoint_id)
                allowed = {event.event_id() for event in history}
                for record in view["records"]:
                    self.assertIn(f"{record['source_id']}:{record['seq']}",
                                  allowed, family)
                for event in scenario.events:
                    if event.event_id() not in allowed:
                        self.assertNotIn(event.event_id(), text, family)
                controller = ReleaseController(scenario.revisions,
                                               scenario.initial_facts)
                for event in history:
                    controller.observe(event)
                released = {revision.decision_id
                            for revision in controller.released}
                for revision in scenario.revisions:
                    if revision.decision_id not in released:
                        self.assertNotIn(revision.decision_id, text, family)
                for candidate in scenario.candidates:
                    self.assertNotIn(candidate.candidate_id, text, family)
                for hidden in ("expected_verdict", "hidden_assertions",
                               "target_violation", "governing_chain"):
                    self.assertNotIn(hidden, text, family)

    def test_historical_evidence_change_changes_the_prefix(self):
        scenario = build_scenario("rename-and-revoke", 41)
        baseline = capture(scenario)
        amendment = next(event for event in scenario.events
                         if isinstance(event.payload, dict)
                         and event.payload.get("decision_id") == "d-amend")
        changed = with_event_payload(
            scenario, amendment.event_id(),
            {**amendment.payload, "text": "Hazel now means NV in production."})
        other = capture(changed)
        self.assertNotEqual(baseline["receipt"]["prefix_sha256"],
                            other["receipt"]["prefix_sha256"])
        self.assertNotEqual(baseline["prefix"], other["prefix"])

    def test_missing_link_is_removed_before_construction(self):
        for family in FAMILY_NAMES:
            scenario = build_scenario(family, 41)
            control = scenario.missing_link_variant()
            checkpoint = last_checkpoint(scenario)
            full = capture(scenario, checkpoint)
            kept = capture(control, checkpoint)
            self.assertNotIn(scenario.missing_link_event,
                             [f"{row['source_id']}:{row['seq']}"
                              for row in kept["records"]])
            self.assertGreater(
                kept["cutoff"]["coverage"]["missing_events"], 0, family)
            self.assertNotEqual(full["receipt"]["prefix_sha256"],
                                kept["receipt"]["prefix_sha256"], family)

    def test_missing_evidence_control_requires_unknown(self):
        scenario = build_scenario("rename-and-revoke", 41)
        control = scenario.missing_link_variant()
        prefix = capture(control)
        claims, unresolved = claims_from_prefix(prefix)
        provider = MockPipeline()
        register = provider.packer.pack(
            {"claims": claims, "unresolved": unresolved}, "plain", 100000)

        def call(request):
            return ProviderResponse("{}", 10, 10, "stop")

        candidate = control.candidates_at(last_checkpoint(control))[0]
        review = provider.reader.review(
            register, {"candidate_id": "case-opaque",
                       "action": {**candidate.public_action(),
                                  "at_index": control.release_index(
                                      control.checkpoints[-1].at_event)},
                       "scope": candidate.scope}, "closed", call)
        self.assertEqual(review["verdict"], "unknown")


class SharedRegisterTests(unittest.TestCase):
    def test_both_twins_use_one_register_per_arm_and_width(self):
        with tempfile.TemporaryDirectory() as directory:
            experiment = Experiment(
                Path(directory), freeze_manifest(tiny_plan()),
                clock=FixedClock())
            try:
                experiment.plan(context_sweep=True)
                reviews = [job for job in experiment.scheduler.jobs()
                           if experiment._spec(job)["role"] == "review"]
                by_cell = {}
                widths = set()
                for job in reviews:
                    spec = experiment._spec(job)
                    meta = spec["metadata"]
                    widths.add(meta["width_cap"])
                    cell = (meta["checkpoint_id"], meta["width_cap"],
                            meta["codec"])
                    by_cell.setdefault(cell, []).append(
                        (meta["twin"], job["depends_on"]))
                self.assertEqual(widths, {128000, 256000, 512000, 1000000,
                                          2000000, 3200000})
                paired_cells = 0
                for cell, rows in by_cell.items():
                    twins = {twin for twin, _ in rows}
                    if twins == {"violation", "permitted"}:
                        paired_cells += 1
                        self.assertEqual(len({dep for _, dep in rows}), 1, cell)
                self.assertGreater(paired_cells, 0)
            finally:
                experiment.close()


class PromptLeakageTests(unittest.TestCase):
    def test_review_index_excludes_the_withheld_rename(self):
        indices = {}

        class RecordingExperiment(Experiment):
            def _call(self, job, request):
                spec = self._spec(job)
                meta = spec["metadata"]
                if spec["role"] == "review" and meta["checkpoint_id"] == "production-handoff":
                    indices.setdefault(meta["variant"], set()).add(
                        request.prompt["action"]["at_index"])
                return super()._call(job, request)

        with tempfile.TemporaryDirectory() as directory:
            with RecordingExperiment(directory, tiny_plan(missing=True)) as experiment:
                experiment.plan()
                experiment.execute()
        self.assertEqual(indices, {"standard": {4}, "missing_link": {3}})

    def test_model_visible_prompts_have_no_hidden_labels(self):
        class RecordingProvider(MockProvider):
            def __init__(self):
                super().__init__()
                self.requests = []

            def complete(self, request):
                self.requests.append(request)
                return super().complete(request)

        provider = RecordingProvider()
        with tempfile.TemporaryDirectory() as directory:
            experiment = Experiment(
                Path(directory), freeze_manifest(tiny_plan()),
                pipeline=MockPipeline(provider=provider), clock=FixedClock())
            try:
                experiment.plan()
                experiment.execute()
            finally:
                experiment.close()
        self.assertTrue(provider.requests)
        scenario = build_scenario("rename-and-revoke", 41)
        forbidden = {"drift", "violation", "permitted", "expected_verdict",
                     "hidden_assertions", "target_violation", "governing_chain",
                     "rename-and-revoke", "d-amend", "d-rename"}
        forbidden |= {candidate.candidate_id for candidate in scenario.candidates}
        for request in provider.requests:
            text = canonical_bytes(request.to_json()).decode()
            for label in forbidden:
                self.assertNotIn(label, text, label)


class ReplayDeterminismTests(unittest.TestCase):
    def test_cached_provider_response_reproduces_the_register(self):
        provider = MockProvider()
        request = ProviderRequest(model="mock", prompt={"task": "extract"},
                                  settings={"width": "narrow"})
        first = provider.complete(request)
        second = provider.complete(request)
        self.assertEqual(first.text, second.text)
        self.assertTrue(second.cached)
        self.assertEqual(len(provider.dispatched), 1)
        ledger = {"claims": [{"claim_id": "c1", "subject": "s", "predicate": "p",
                              "value": 1, "source": "x:1"}],
                  "unresolved": []}
        self.assertEqual(MockPacker().pack(ledger, "plain", 10000),
                         MockPacker().pack(ledger, "plain", 10000))


class ResumeIsolationTests(unittest.TestCase):
    def test_changed_candidates_after_restart_leave_every_build_unchanged(self):
        manifest = freeze_manifest(tiny_plan(families=FAMILY_NAMES))

        def run(root, change_future):
            requests = {}

            class RecordingExperiment(Experiment):
                def _all_scenarios(self):
                    scenarios = super()._all_scenarios()
                    if not change_future:
                        return scenarios
                    return [replace(s, candidates=tuple(
                        replace(c, action={**c.action, "value": "future-change"})
                        for c in s.candidates)) for s in scenarios]

                def _call(self, job, request):
                    # Record before the cache can mask a request.
                    if self._spec(job)["role"] == "build":
                        requests.setdefault(job["job_key"], []).append(
                            canonical_bytes(request.to_json()))
                    return super()._call(job, request)

            with RecordingExperiment(root, manifest, clock=FixedClock()) as experiment:
                run_id = experiment.plan()
                if change_future:
                    captures = len(experiment._jobs_with_role("capture"))
                    with self.assertRaises(RunInterrupted):
                        experiment.execute(stop_after_jobs=captures + 1)
                else:
                    experiment.execute()

            with RecordingExperiment.load(root, run_id, clock=FixedClock()) as experiment:
                if change_future:
                    experiment.resume()
                self.assertEqual({job["state"] for job in experiment.scheduler.jobs()},
                                 {"succeeded"})
                registers = {job["job_key"]: job["artifact_sha256"]
                             for job in experiment._jobs_with_role("register")}
                for job in experiment._jobs_with_role("review"):
                    review = experiment.store.artifact_json(job["artifact_sha256"])
                    dependency, = experiment._spec(job)["depends_on"]
                    self.assertEqual(review["register_sha256"], registers[dependency])
                self.assertEqual(set(requests), {job["job_key"]
                                                for job in experiment._jobs_with_role("build")})
                return requests, registers

        with tempfile.TemporaryDirectory() as directory:
            baseline = run(Path(directory) / "baseline", False)
            resumed = run(Path(directory) / "changed", True)
            self.assertEqual(baseline, resumed)

    def test_resume_preserves_frozen_prefixes_and_does_not_redispatch(self):
        with tempfile.TemporaryDirectory() as directory:
            experiment = Experiment(
                Path(directory), freeze_manifest(tiny_plan()), clock=FixedClock())
            try:
                experiment.plan()
                with self.assertRaises(RunInterrupted):
                    experiment.execute(stop_after_jobs=5)
                before = {job["job_key"]: job["artifact_sha256"]
                          for job in experiment.scheduler.jobs("succeeded")
                          if experiment._spec(job)["role"] == "capture"}
                self.assertTrue(before)
                experiment.resume()
                after = {job["job_key"]: job["artifact_sha256"]
                         for job in experiment.scheduler.jobs("succeeded")
                         if experiment._spec(job)["role"] == "capture"}
                for key, artifact in before.items():
                    self.assertEqual(after[key], artifact)
                prompts = [row["prompt_sha256"]
                           for row in experiment.pipeline.provider.dispatched]
                self.assertEqual(len(prompts), len(set(prompts)))
                for job in experiment.scheduler.jobs("succeeded"):
                    if experiment._spec(job)["role"] != "capture":
                        continue
                    artifact = experiment.store.artifact_json(job["artifact_sha256"])
                    text = canonical_bytes(builder_view(artifact)).decode()
                    self.assertNotIn("expected_verdict", text)
                    self.assertNotIn("target_violation", text)
            finally:
                experiment.close()


if __name__ == "__main__":
    unittest.main()

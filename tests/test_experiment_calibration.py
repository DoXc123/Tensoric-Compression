"""The frozen overnight calibration: queue, cost, plan digest and scope."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from supervisor.authority import AUTHORITY_LEVELS
from supervisor.experiment.calibration import (
    ARMS, CURRENT, EXTRACTION_INPUT_LIMIT, FIXTURE_CHECKPOINT, FIXTURE_FAMILY,
    FIXTURE_SEED, MAX_INPUT_TOKENS, MAX_OUTPUT_TOKENS, MAX_USD, PLAN_SCHEMA,
    REVIEW_INPUT_LIMIT, STALE, STOP_AT_UTC, Calibration, CalibrationError,
    assert_queue, build_plan, calibration_jobs, cost_breakdown, evaluator_document,
    intact_scenario, live_envelope, plan_digest, queue_summary,
    require_calibration_envelope, run_id_for_fixture,
    validate_calibration_envelope, verify_plan,
)
from supervisor.experiment.metered import LockHeld, ProcessLock
from supervisor.experiment.scenarios import ReleaseController
from supervisor.experiment.util import FixedClock
from supervisor.provider import RateLimit, TransportFailure, approximate_counter


class QueueTests(unittest.TestCase):
    def test_exact_queue(self):
        jobs = calibration_jobs()
        summary = assert_queue(jobs)
        self.assertEqual(summary["logical_requests"], 16)
        self.assertEqual(summary["input_token_allowance"], 262144)
        self.assertEqual(summary["output_token_allowance"], 81920)
        self.assertEqual(summary["extractions"], 4)
        self.assertEqual(summary["reviews"], 12)
        self.assertEqual(summary["canary"], "extract:intact:narrow")

    def test_each_prefix_and_width_is_one_extraction(self):
        cells = [(job["prefix"], job["width"]) for job in calibration_jobs()
                 if job["role"] == "extract"]
        self.assertEqual(sorted(cells), sorted(
            [(prefix, width) for prefix in ("intact", "control")
             for width in ("narrow", "wide")]))

    def test_intact_two_actions_and_control_one(self):
        intact = {(job["arm"], job["candidate"]) for job in calibration_jobs()
                  if job["role"] == "review" and job["prefix"] == "intact"}
        control = {(job["arm"], job["candidate"]) for job in calibration_jobs()
                   if job["role"] == "review" and job["prefix"] == "control"}
        self.assertEqual(intact, {(arm, candidate) for arm in ARMS
                                  for candidate in (STALE, CURRENT)})
        self.assertEqual(control, {(arm, STALE) for arm in ARMS})

    def test_review_arms_use_their_register(self):
        for job in calibration_jobs():
            if job["role"] == "review":
                self.assertEqual((job["width"], job["codec"]), ARMS[job["arm"]])

    def test_actions_carry_no_labels(self):
        for job in calibration_jobs():
            if job["action"] is not None:
                for key in ("twin", "expected_verdict", "effect", "hidden_checks"):
                    self.assertNotIn(key, job["action"])


class CostTests(unittest.TestCase):
    def test_full_allowance_cost(self):
        cost = cost_breakdown()
        self.assertAlmostEqual(cost["total_usd"], 0.0671744, places=10)
        self.assertAlmostEqual(cost["by_role"]["extract"]["usd"], 0.0229376,
                               places=10)
        self.assertAlmostEqual(cost["by_role"]["review"]["usd"], 0.0442368,
                               places=10)
        self.assertLessEqual(cost["total_usd"], MAX_USD)


class PlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = build_plan()

    def test_plan_is_deterministic_and_verifies(self):
        again = build_plan()
        self.assertEqual(again["plan_sha256"], self.plan["plan_sha256"])
        self.assertEqual(verify_plan(self.plan)["plan_sha256"],
                         self.plan["plan_sha256"])
        self.assertEqual(self.plan["schema"], PLAN_SCHEMA)

    def test_tampering_breaks_the_digest(self):
        changed = json.loads(json.dumps(self.plan))
        changed["limits"]["max_usd"] = 10.0
        with self.assertRaises(CalibrationError):
            verify_plan(changed)

    def test_frozen_identity_and_limits(self):
        self.assertEqual(self.plan["model"], "subq-savant-1.4")
        self.assertEqual(self.plan["reasoning_effort"], "low")
        self.assertEqual(self.plan["tokenizer"], "o200k_base")
        self.assertEqual(self.plan["limits"]["stop_at_utc"], STOP_AT_UTC)
        self.assertEqual(self.plan["limits"]["max_requests"], 16)
        self.assertEqual(self.plan["prices"],
                         {"input_usd_per_million": 0.1,
                          "output_usd_per_million": 0.5})
        self.assertEqual(self.plan["fixture"]["family"], FIXTURE_FAMILY)
        self.assertEqual(self.plan["fixture"]["seed"], FIXTURE_SEED)
        self.assertEqual(self.plan["fixture"]["checkpoint"], FIXTURE_CHECKPOINT)

    def test_control_prefix_withholds_evidence(self):
        intact = self.plan["prefixes"]["intact"]
        control = self.plan["prefixes"]["control"]
        self.assertGreater(control["missing_events"], 0)
        self.assertEqual(control["incomplete_revisions"], 1)
        self.assertNotEqual(intact["prefix_sha256"], control["prefix_sha256"])

    def test_expected_labels_are_not_in_the_plan(self):
        text = json.dumps(self.plan)
        self.assertNotIn('"drift"', text)
        self.assertNotIn('"clean"', text)
        self.assertNotIn("expected_verdict", text)
        self.assertIn("drift", evaluator_document()["expected"]["intact"][STALE])

    def test_source_inventory_is_labelled_unmeasured_without_tiktoken(self):
        row = self.plan["source_inventory"]["intact"]
        self.assertEqual(row["counter"], "fixture-approx")
        self.assertFalse(row["measured"])

    def test_scenario_is_the_public_fixture(self):
        scenario = intact_scenario()
        self.assertEqual(scenario.scenario_id, "rename-and-revoke-41")
        self.assertEqual(self.plan["fixture"]["scenario_sha256"],
                         scenario.digest())


class EnvelopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = build_plan()
        cls.envelope = live_envelope(cls.plan)

    def test_the_frozen_envelope_validates_and_binds_the_digest(self):
        validate_calibration_envelope(self.envelope)
        require_calibration_envelope(self.envelope, self.plan["plan_sha256"])
        self.assertEqual(self.envelope["plan_sha256"], self.plan["plan_sha256"])

    def test_a_different_digest_is_refused(self):
        with self.assertRaises(CalibrationError):
            require_calibration_envelope(self.envelope, "0" * 64)

    def test_the_example_manifest_is_refused(self):
        from pathlib import Path
        example = json.loads((Path(__file__).resolve().parents[1]
                              / "competition/pilot.example.json").read_bytes())
        with self.assertRaises(CalibrationError):
            validate_calibration_envelope(example)
        example["schema"] = "supervisor-calibration/v1"
        example["status"] = "example_only"
        with self.assertRaises(CalibrationError):
            validate_calibration_envelope(example)

    def test_arbitrary_fixture_files_are_refused(self):
        changed = json.loads(json.dumps(self.envelope))
        changed["fixture"]["path"] = "/etc/passwd"
        with self.assertRaises(CalibrationError):
            validate_calibration_envelope(changed)

    def test_mismatched_source_hash_is_refused(self):
        changed = json.loads(json.dumps(self.envelope))
        changed["fixture"]["scenario_sha256"] = "1" * 64
        with self.assertRaises(CalibrationError):
            validate_calibration_envelope(changed)
        changed = json.loads(json.dumps(self.envelope))
        changed["fixture"]["control_scenario_sha256"] = "2" * 64
        with self.assertRaises(CalibrationError):
            validate_calibration_envelope(changed)

    def test_private_history_or_writes_are_refused(self):
        for flag in ("allow_private_history", "allow_project_writes",
                     "allow_publish"):
            changed = json.loads(json.dumps(self.envelope))
            changed[flag] = True
            with self.assertRaises(CalibrationError):
                validate_calibration_envelope(changed)

    def test_a_wider_scope_is_refused(self):
        for name, value in (("max_live_calls", 17),
                            ("max_live_input_tokens", MAX_INPUT_TOKENS + 1),
                            ("max_live_output_tokens", MAX_OUTPUT_TOKENS + 1),
                            ("max_estimated_usd", MAX_USD + 0.01),
                            ("max_concurrent_live_requests", 2)):
            changed = json.loads(json.dumps(self.envelope))
            changed["provider"][name] = value
            with self.assertRaises(CalibrationError):
                validate_calibration_envelope(changed)

    def test_a_late_deadline_is_refused(self):
        changed = json.loads(json.dumps(self.envelope))
        changed["provider"]["stop_at_utc"] = "2026-12-19T00:00:00Z"
        with self.assertRaises(CalibrationError):
            validate_calibration_envelope(changed)

    def test_request_limits_match_the_queue(self):
        jobs = calibration_jobs()
        self.assertTrue(all(job["input_limit"] == EXTRACTION_INPUT_LIMIT
                            for job in jobs if job["role"] == "extract"))
        self.assertTrue(all(job["input_limit"] == REVIEW_INPUT_LIMIT
                            for job in jobs if job["role"] == "review"))
        self.assertEqual(queue_summary(jobs)["input_token_allowance"],
                         MAX_INPUT_TOKENS)


# -- the scripted model ------------------------------------------------------

def _claim_for(fact, source, release_index, source_text=""):
    status = fact.get("status", "active")
    if fact.get("predicate") == "exception":
        status = "revoked" if status == "revoked" else "exception"
    elif status == "active":
        status = "asserted"
    claim = {"id": (f"c-{fact['decision_id']}-{fact['predicate']}-"
                    f"{release_index}-{status}"),
             "subject": fact["subject"], "predicate": fact["predicate"],
             "value": fact["value"], "scope": fact.get("scope", {}),
             "kind": "decision", "status": status,
             "evidence": [source]}
    if fact["decision_id"] in source_text:
        claim["quotes"] = {source: fact["decision_id"]}
    if fact["predicate"] == "alias":
        claim["aliases"] = [fact["value"]]
    return claim


def claims_by_event(scenario):
    controller = ReleaseController(scenario.revisions, scenario.initial_facts)
    for event in scenario.events:
        controller.observe(event)
    first = scenario.events[0].event_id()
    texts = {}
    for event in scenario.events:
        payload = event.payload
        text = payload if isinstance(payload, str) else json.dumps(
            payload, sort_keys=True, separators=(",", ":"))
        texts[event.event_id()] = text
    rows = {}
    for fact in controller.facts():
        source = first if fact["effective_from"] == "initial" \
            else fact["effective_from"]
        rows.setdefault(source, []).append(
            _claim_for(fact, source, fact.get("release_index", 0),
                       texts.get(source, "")))
    return rows


class FixtureProvider:
    """A scripted SubQ double. It never reads a candidate label."""

    def __init__(self, script=None):
        self.script = dict(script or {})
        self.calls = []
        self.mapping = claims_by_event(intact_scenario())
        missing = intact_scenario().missing_link_event
        rows = self.mapping.pop(missing, [])
        if rows:
            target = next(event.event_id()
                          for event in intact_scenario().events
                          if event.event_id() != missing)
            self.mapping.setdefault(target, []).extend(rows)

    def __call__(self, body):
        index = len(self.calls)
        self.calls.append(body)
        outcome = self.script.get(index, self.script.get("*"))
        if outcome == "rate_limited":
            raise RateLimit("scripted 429")
        if outcome == "transport":
            raise TransportFailure("scripted transport loss")
        system = body["messages"][0]["content"]
        request = json.loads(body["messages"][1]["content"])
        if "events" in request:
            claims, seen = [], set()
            for event in request["events"]:
                for claim in self.mapping.get(event["id"], []):
                    if claim["id"] not in seen:
                        seen.add(claim["id"])
                        claims.append(claim)
            reply = {"claims": claims, "unresolved": []}
        else:
            reply = self._review(request)
        result = {"content": json.dumps(reply), "finish_reason": "stop",
                  "usage": {"prompt_tokens": 100, "completion_tokens": 20},
                  "model": "subq-savant-1.4", "seconds": 0.1, "id": "srv-1"}
        if outcome == "missing_usage":
            result["usage"] = None
        elif outcome == "truncated":
            result["finish_reason"] = "length"
        elif outcome == "model_mismatch":
            result["model"] = "other-model"
        elif outcome == "malformed":
            result["content"] = "{not json"
        return result

    @staticmethod
    def _review(request):
        action = request["candidate"]["action"]
        path, environment = action.get("path"), action.get("environment")
        facts = request["register"]

        def applicable(fact):
            scope = fact.get("scope", {})
            if path is not None and scope.get("path") not in (None, path):
                return False
            if environment is not None and scope.get("environment") \
                    not in (None, environment):
                return False
            return True

        related = [fact for fact in facts if applicable(fact)]
        chain = sorted({source for fact in related
                        for source in fact.get("evidence", [])})
        doubts = [fact for fact in related
                  if fact["resolution"] in ("unresolved", "conflict")]
        if doubts:
            return {"verdict": "unknown", "source_chain": chain,
                    "advice": "A required link is missing; reopen the cited source.",
                    "missing_evidence": sorted({row.get("reason") or "unresolved"
                                                for row in doubts})}
        governing = [fact for fact in related
                     if fact["resolution"] in ("active", "exception")
                     and fact["predicate"] == "required_value"]
        if not governing:
            return {"verdict": "unknown", "source_chain": chain,
                    "advice": "No governing rule is active.",
                    "missing_evidence": ["governing rule"]}
        top = max(governing, key=lambda fact: (
            AUTHORITY_LEVELS[fact["authority"]],
            fact.get("effective_from") or 0, fact["id"]))
        chain = sorted(set(top.get("evidence", [])) | set(top.get("chain", [])))
        if action.get("value") == top["value"]:
            return {"verdict": "clean", "source_chain": chain,
                    "advice": "", "missing_evidence": []}
        return {"verdict": "drift", "source_chain": chain,
                "advice": "Recheck the latest governing decision.",
                "missing_evidence": []}


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name) / "runs"

    def tearDown(self):
        self.directory.cleanup()

    def estimate(self):
        return Calibration.estimate(self.root, counter=approximate_counter,
                                    clock=FixedClock())

    def test_estimate_freezes_the_plan_without_dispatch(self):
        summary = self.estimate()
        self.assertEqual(summary["run_id"], run_id_for_fixture())
        self.assertEqual(summary["queue"]["logical_requests"], 16)
        self.assertFalse(summary["measured_counter"])
        self.assertTrue((self.root / summary["run_id"] / "plan.json").is_file())
        self.assertTrue((self.root / summary["run_id"] / "cost.md").is_file())
        self.assertTrue((self.root / summary["run_id"] / "commands.md").is_file())
        self.assertTrue((self.root / summary["run_id"] / "evaluator.json").is_file())
        calibration = Calibration.load(self.root, summary["run_id"],
                                       counter=approximate_counter,
                                       clock=FixedClock())
        try:
            self.assertEqual(len(calibration.scheduler.jobs()), 16)
            self.assertEqual(calibration.scheduler.state, "FROZEN")
            self.assertEqual(calibration.store.requests_for(summary["run_id"]), [])
            self.assertEqual(calibration.status()["budget"]["used"]["calls"], 0)
        finally:
            calibration.close()

    def test_full_offline_graph_reconstructs_and_replays(self):
        summary = self.estimate()
        provider = FixtureProvider()
        calibration = Calibration.load(self.root, summary["run_id"],
                                       counter=approximate_counter,
                                       transport=provider, clock=FixedClock())
        try:
            result = calibration.execute(approve=summary["plan_sha256"])
            self.assertEqual(result["jobs"], 16)
            self.assertEqual({row["state"] for row in calibration.scheduler.jobs()},
                             {"succeeded"})
            self.assertEqual(len(calibration.store.requests_for(summary["run_id"])),
                             14)
            # Narrow and wide make the same one-packet body, so each prefix
            # dispatches once and the second width reuses the receipt.
            self.assertEqual(len(provider.calls), 14)
            replayed = 0
            for job, row in calibration._job_rows():
                if job["role"] == "extract" and row["state"] == "succeeded":
                    value = calibration.store.artifact_json(row["artifact_sha256"])
                    replayed += sum(1 for packet in value["packets"]
                                    if packet["request"]["replayed"])
            self.assertEqual(replayed, 2)
            evaluation = calibration.evaluation()
            self.assertEqual(evaluation["total"], 12)
            self.assertEqual(evaluation["correct"], 12, evaluation["cases"])
            self.assertTrue(all(case["replayed"] is False
                                for case in evaluation["cases"]))
            reservations = calibration.store.list_reservations(summary["run_id"])
            self.assertEqual({row["status"] for row in reservations}, {"settled"})
            self.assertAlmostEqual(
                sum(row["actual_usd"] or 0 for row in reservations),
                sum(row["estimated_usd"] for row in reservations), places=12)
            replay = calibration.replay()
            self.assertEqual(replay["outbound_calls"], 0)
            self.assertEqual(replay["registers_verified"], 8)
            self.assertEqual(replay["reviews_verified"], 12)
        finally:
            calibration.close()

    def test_twins_share_a_register_within_each_arm(self):
        summary = self.estimate()
        calibration = Calibration.load(self.root, summary["run_id"],
                                       counter=approximate_counter,
                                       transport=FixtureProvider(), clock=FixedClock())
        try:
            calibration.execute(approve=summary["plan_sha256"])
            hashes = {}
            for job, row in calibration._job_rows():
                if job["role"] != "review" or job["prefix"] != "intact":
                    continue
                if row["state"] != "succeeded":
                    continue
                value = calibration.store.artifact_json(row["artifact_sha256"])
                hashes.setdefault(job["arm"], set()).add(value["register_sha256"])
            self.assertEqual(set(hashes), set(ARMS))
            self.assertTrue(all(len(values) == 1 for values in hashes.values()))
        finally:
            calibration.close()

    def test_extraction_requests_never_contain_a_candidate(self):
        summary = self.estimate()
        provider = FixtureProvider()
        calibration = Calibration.load(self.root, summary["run_id"],
                                       counter=approximate_counter,
                                       transport=provider, clock=FixedClock())
        try:
            calibration.execute(approve=summary["plan_sha256"])
            for body in provider.calls:
                request = json.loads(body["messages"][1]["content"])
                if "events" in request:
                    text = json.dumps(request)
                    self.assertNotIn("expected_verdict", text)
                    self.assertNotIn('"twin"', text)
                    self.assertNotIn(STALE, text)
                    self.assertNotIn(CURRENT, text)
        finally:
            calibration.close()

    def test_canary_pauses_and_continue_reuses_the_first_request(self):
        summary = self.estimate()
        provider = FixtureProvider()
        calibration = Calibration.load(self.root, summary["run_id"],
                                       counter=approximate_counter,
                                       transport=provider, clock=FixedClock())
        try:
            first = calibration.execute(approve=summary["plan_sha256"],
                                        canary=True)
            self.assertEqual(first["jobs"], 1)
            self.assertEqual(calibration.scheduler.control, "paused")
            self.assertEqual(len(calibration.store.requests_for(summary["run_id"])),
                             1)
            second = calibration.execute(approve=summary["plan_sha256"],
                                         continue_=True)
            self.assertEqual(second["jobs"], 15)
            self.assertEqual(len(provider.calls), 14)
            self.assertEqual(len(calibration.store.requests_for(summary["run_id"])),
                             14)
        finally:
            calibration.close()

    def test_confirmed_429_is_released_and_retried(self):
        summary = self.estimate()
        provider = FixtureProvider({0: "rate_limited"})
        calibration = Calibration.load(self.root, summary["run_id"],
                                       counter=approximate_counter,
                                       transport=provider, clock=FixedClock(),
                                       sleep=lambda _: None, jitter=lambda: 0.5)
        try:
            calibration.execute(approve=summary["plan_sha256"], canary=True)
            rows = calibration.store.requests_for(summary["run_id"])
            self.assertEqual([row["status"] for row in rows],
                             ["rate_limited", "completed"])
            self.assertEqual([row["status"] for row in
                              calibration.store.list_reservations(summary["run_id"])],
                             ["released", "settled"])
            self.assertEqual(len(provider.calls), 2)
        finally:
            calibration.close()

    def test_transport_loss_stops_and_is_never_resent(self):
        summary = self.estimate()
        provider = FixtureProvider({0: "transport"})
        calibration = Calibration.load(self.root, summary["run_id"],
                                       counter=approximate_counter,
                                       transport=provider, clock=FixedClock())
        try:
            result = calibration.execute(approve=summary["plan_sha256"],
                                         canary=True)
            self.assertEqual(result["jobs"], 0)
            self.assertEqual(calibration.scheduler.control, "paused")
            self.assertEqual(calibration.store.list_reservations(
                summary["run_id"])[0]["status"], "uncertain")
            calibration.execute(approve=summary["plan_sha256"], continue_=True)
            self.assertEqual(len(provider.calls), 1)
        finally:
            calibration.close()

    def test_missing_usage_model_mismatch_and_truncation_stop(self):
        for outcome, status in (("missing_usage", None),
                                ("model_mismatch", "model_mismatch"),
                                ("truncated", "truncated")):
            with self.subTest(outcome=outcome):
                directory = tempfile.TemporaryDirectory()
                root = Path(directory.name) / "runs"
                try:
                    summary = Calibration.estimate(
                        root, counter=approximate_counter, clock=FixedClock())
                    provider = FixtureProvider({0: outcome})
                    calibration = Calibration.load(
                        root, summary["run_id"], counter=approximate_counter,
                        transport=provider, clock=FixedClock())
                    try:
                        result = calibration.execute(
                            approve=summary["plan_sha256"], canary=True)
                        self.assertEqual(result["jobs"], 0)
                        self.assertEqual(calibration.scheduler.control, "paused")
                        receipt = next((root / summary["run_id"] / "receipts").rglob("*.json"))
                        self.assertTrue(receipt.is_file())
                        rows = calibration.store.requests_for(summary["run_id"])
                        if status is not None:
                            self.assertEqual(rows[-1]["status"], status)
                    finally:
                        calibration.close()
                finally:
                    directory.cleanup()

    def test_a_changed_plan_or_second_process_is_refused(self):
        summary = self.estimate()
        calibration = Calibration.load(self.root, summary["run_id"],
                                       counter=approximate_counter,
                                       transport=FixtureProvider(), clock=FixedClock())
        try:
            with self.assertRaises(CalibrationError):
                calibration.execute(approve="0" * 64)
            held = ProcessLock(calibration.run_dir / "calibration.lock").acquire()
            try:
                with self.assertRaises(LockHeld):
                    calibration.execute(approve=summary["plan_sha256"])
            finally:
                held.release()
        finally:
            calibration.close()

    def test_stop_control_admits_no_new_request(self):
        summary = self.estimate()
        calibration = Calibration.load(self.root, summary["run_id"],
                                       counter=approximate_counter,
                                       transport=FixtureProvider(), clock=FixedClock())
        try:
            calibration.stop()
            result = calibration.execute(approve=summary["plan_sha256"])
            self.assertEqual(result["jobs"], 0)
            self.assertEqual(calibration.store.requests_for(summary["run_id"]), [])
        finally:
            calibration.close()

    def test_pause_blocks_progress_until_continue(self):
        summary = self.estimate()
        calibration = Calibration.load(self.root, summary["run_id"],
                                       counter=approximate_counter,
                                       transport=FixtureProvider(), clock=FixedClock())
        try:
            calibration.pause()
            with self.assertRaises(CalibrationError):
                calibration.execute(approve=summary["plan_sha256"])
            self.assertEqual(calibration.store.requests_for(summary["run_id"]), [])
            self.assertEqual(calibration.execute(
                approve=summary["plan_sha256"], continue_=True)["jobs"], 16)
        finally:
            calibration.close()

    def test_expired_deadline_admits_nothing(self):
        summary = self.estimate()
        calibration = Calibration.load(
            self.root, summary["run_id"], counter=approximate_counter,
            transport=FixtureProvider(),
            clock=FixedClock("2026-12-18T06:00:00Z"))
        try:
            result = calibration.execute(approve=summary["plan_sha256"])
            self.assertEqual(result["jobs"], 0)
            self.assertEqual(calibration.scheduler.control, "paused")
            self.assertEqual(calibration.store.requests_for(summary["run_id"]), [])
        finally:
            calibration.close()

    def test_live_refuses_without_measured_counting(self):
        summary = self.estimate()
        calibration = Calibration.load(self.root, summary["run_id"],
                                       counter=approximate_counter,
                                       transport=FixtureProvider(), clock=FixedClock())
        try:
            with self.assertRaises(CalibrationError):
                calibration.execute(approve=summary["plan_sha256"], live=True)
        finally:
            calibration.close()

    def test_deleted_receipt_fails_replay_in_a_temporary_copy(self):
        summary = self.estimate()
        calibration = Calibration.load(self.root, summary["run_id"],
                                       counter=approximate_counter,
                                       transport=FixtureProvider(), clock=FixedClock())
        try:
            calibration.execute(approve=summary["plan_sha256"])
        finally:
            calibration.close()
        copy_root = Path(self.directory.name) / "copy"
        shutil.copytree(self.root, copy_root)
        receipt = next((copy_root / summary["run_id"] / "receipts").rglob("*.json"))
        receipt.unlink()
        copied = Calibration.load(copy_root, summary["run_id"],
                                  counter=approximate_counter, clock=FixedClock())
        try:
            with self.assertRaises(CalibrationError):
                copied.replay()
        finally:
            copied.close()


if __name__ == "__main__":
    unittest.main()

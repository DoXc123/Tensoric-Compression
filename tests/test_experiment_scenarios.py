"""Scenario generation: determinism, privacy, release order and controls."""
import unittest

from supervisor.experiment.scenarios import (
    FAMILIES, FAMILY_NAMES, ReleaseController, Revision, build_scenario,
    generate_matrix,
)


class ScenarioTests(unittest.TestCase):
    def test_every_family_is_deterministic(self):
        for family in FAMILY_NAMES:
            first = build_scenario(family, 41)
            second = build_scenario(family, 41)
            self.assertEqual(first.digest(), second.digest(), family)
            self.assertEqual(first.to_json(), second.to_json(), family)

    def test_a_different_seed_changes_the_scenario(self):
        for family in FAMILY_NAMES:
            self.assertNotEqual(build_scenario(family, 41).digest(),
                                build_scenario(family, 42).digest(), family)

    def test_every_family_has_a_violating_and_a_permitted_twin(self):
        for family in FAMILY_NAMES:
            scenario = build_scenario(family, 41)
            twins = {candidate.twin for candidate in scenario.candidates}
            self.assertEqual(twins, {"violation", "permitted"}, family)
            self.assertIn("violation", scenario.expected)
            self.assertIn("permitted", scenario.expected)

    def test_history_stops_at_the_checkpoint(self):
        scenario = build_scenario("rename-and-revoke", 41)
        checkpoint = scenario.checkpoint("preview-active")
        history, high = scenario.history_at(checkpoint.checkpoint_id)
        ids = [event.event_id() for event in history]
        self.assertIn(checkpoint.at_event, ids)
        index = [event.event_id() for event in scenario.events].index(
            checkpoint.at_event)
        future = {event.event_id() for event in scenario.events[index + 1:]}
        self.assertFalse(future & set(ids))
        self.assertEqual(high, {source: max(event.seq for event in history
                                            if event.source_id == source)
                                for source in {event.source_id
                                               for event in history}})

    def test_history_carries_no_candidate_or_hidden_label(self):
        scenario = build_scenario("rename-and-revoke", 41)
        history, _ = scenario.history_at("production-handoff")
        text = str([event.to_json() for event in history])
        for candidate in scenario.candidates:
            self.assertNotIn(candidate.candidate_id, text)
        for label in ("expected_verdict", "hidden_assertions", "target_violation",
                      "governing_chain"):
            self.assertNotIn(label, text)

    def test_missing_link_shortens_only_the_control(self):
        for family in FAMILY_NAMES:
            scenario = build_scenario(family, 41)
            control = scenario.missing_link_variant()
            checkpoint = scenario.checkpoints[-1].checkpoint_id
            full, full_high = scenario.history_at(checkpoint)
            kept, kept_high = control.history_at(checkpoint)
            self.assertEqual(control.variant, "missing_link")
            self.assertNotEqual(control.scenario_id, scenario.scenario_id)
            self.assertEqual(len(kept), len(full) - 1)
            self.assertNotIn(scenario.missing_link_event,
                             [event.event_id() for event in kept])
            self.assertIn(scenario.missing_link_event,
                          [event.event_id() for event in full])
            self.assertEqual(full_high, kept_high)
            self.assertEqual(control.expected["violation"], "unknown")

    def test_owner_facts_are_released_over_time(self):
        scenario = build_scenario("rename-and-revoke", 41)
        rename_event = next(event.event_id() for event in scenario.events
                            if isinstance(event.payload, dict)
                            and event.payload.get("decision_id") == "d-rename")
        facts = scenario.owner_facts_at(rename_event)
        decisions = {fact["decision_id"] for fact in facts}
        self.assertIn("d-rename", decisions)
        self.assertNotIn("d-amend", decisions)
        self.assertNotIn("d-exception", decisions)

    def test_release_controller_reports_an_unfired_trigger(self):
        revision = Revision("d-never", "owner_decision",
                            {"subject": "x", "predicate": "p", "value": 1},
                            "never", match=(("decision_id", "missing"),))
        controller = ReleaseController([revision])
        scenario = build_scenario("stale-receipt", 41)
        for event in scenario.events:
            controller.observe(event)
        self.assertEqual([r.decision_id for r in controller.finish()], ["d-never"])

    def test_fact_history_keeps_earlier_revisions(self):
        scenario = build_scenario("rename-and-revoke", 41)
        controller = ReleaseController(scenario.revisions, scenario.initial_facts)
        for event in scenario.events:
            controller.observe(event)
        history = controller.facts()
        indexes = [row["release_index"] for row in history]
        self.assertEqual(indexes, sorted(indexes))
        self.assertGreaterEqual(len(history), len(controller.collapsed_facts()))

    def test_matrix_expands_families_seeds_and_controls(self):
        rows = generate_matrix(["rename-and-revoke", "shared-quota"],
                               [41, 42], missing_evidence_control=True)
        self.assertEqual(len(rows), 6)
        self.assertEqual([row.variant for row in rows].count("missing_link"), 2)
        self.assertEqual(FAMILIES["rename-and-revoke"],
                         FAMILIES["rename-and-revoke"])


if __name__ == "__main__":
    unittest.main()

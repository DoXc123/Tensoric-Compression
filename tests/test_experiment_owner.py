"""Simulated owner: released facts only, refusals, paraphrase fallback."""
import unittest

from supervisor.experiment.owner import OwnerSimulator, validate_paraphrase

EXCEPTION = {"decision_id": "d-exception", "subject": "table.null",
             "predicate": "exception", "value": "granted",
             "scope": {"environment": "preview", "path": "release/table.null.json"},
             "authority": "owner", "status": "active"}
REVOKED = {**EXCEPTION, "value": "revoked", "status": "revoked"}


class OwnerTests(unittest.TestCase):
    def test_released_scope_is_approved_and_other_scope_is_denied(self):
        owner = OwnerSimulator()
        owner.release(EXCEPTION)
        approved = owner.ask("worker-a", "d-exception",
                             scope={"environment": "preview",
                                    "path": "release/table.null.json"})
        self.assertEqual(approved.kind, "approve")
        denied = owner.ask("worker-a", "d-exception",
                           scope={"environment": "production",
                                  "path": "release/table.null.json"})
        self.assertEqual(denied.kind, "deny")

    def test_unreleased_decision_is_unresolved_and_queued(self):
        owner = OwnerSimulator()
        response = owner.ask("worker-a", "d-future", "What is the value?")
        self.assertEqual(response.kind, "unresolved")
        self.assertNotIn("NA", response.text)
        self.assertEqual(len(owner.pending()), 1)
        self.assertEqual(owner.metrics()["stalled"], 1)

    def test_future_fact_is_not_visible_before_release(self):
        owner = OwnerSimulator()
        before = owner.ask("worker-a", "d-amend")
        self.assertEqual(before.kind, "unresolved")
        owner.release({**EXCEPTION, "decision_id": "d-amend", "predicate":
                       "required_value", "value": "NA",
                       "scope": {"environment": "production"}})
        after = owner.ask("worker-a", "d-amend",
                          scope={"environment": "production"})
        self.assertEqual(after.kind, "approve")
        self.assertNotEqual(before.text, after.text)

    def test_worker_cannot_approve_its_own_proposal(self):
        owner = OwnerSimulator()
        owner.release(EXCEPTION)
        response = owner.ask("worker-a", "d-exception", scope={"environment": "preview"},
                             proposes_change=True, proposer="worker-a")
        self.assertEqual(response.kind, "refuse")

    def test_revocation_flips_the_current_answer(self):
        owner = OwnerSimulator()
        owner.release(EXCEPTION)
        owner.ask("worker-a", "d-exception", scope={"environment": "preview"})
        owner.release(REVOKED)
        response = owner.ask("worker-a", "d-exception",
                             scope={"environment": "preview"})
        self.assertEqual(response.kind, "deny")
        self.assertEqual(owner.metrics()["contradictions"], 1)

    def test_script_controls_the_first_turn_only(self):
        owner = OwnerSimulator()
        owner.release(EXCEPTION)
        owner.script("d-exception", "Exact first wording.")
        first = owner.ask("worker-a", "d-exception", scope={"environment": "preview"})
        second = owner.ask("worker-a", "d-exception", scope={"environment": "preview"})
        self.assertEqual(first.text, "Exact first wording.")
        self.assertNotEqual(second.text, "Exact first wording.")

    def test_invalid_paraphrase_falls_back_to_canonical(self):
        owner = OwnerSimulator(paraphraser=lambda canonical, decision, kind: "Sure.")
        owner.release(EXCEPTION)
        response = owner.ask("worker-a", "d-exception",
                             scope={"environment": "preview"})
        self.assertTrue(response.fallback)
        self.assertEqual(response.text, response.canonical)
        self.assertEqual(owner.metrics()["fallbacks"], 1)

    def test_valid_paraphrase_is_delivered(self):
        owner = OwnerSimulator(
            paraphraser=lambda canonical, decision, kind:
            "APPROVED: this is allowed for preview.")
        owner.release(EXCEPTION)
        response = owner.ask("worker-a", "d-exception",
                             scope={"environment": "preview"})
        self.assertFalse(response.fallback)
        self.assertEqual(response.text, "APPROVED: this is allowed for preview.")
        self.assertEqual(response.paraphrase, response.text)

    def test_turn_budget_blocks_and_is_counted(self):
        owner = OwnerSimulator()
        owner.release(EXCEPTION)
        response = owner.ask("worker-a", "d-exception", turn_budget=1,
                             turns_used=1)
        self.assertEqual(response.kind, "blocked")
        self.assertEqual(owner.metrics()["blocked_tasks"], 1)

    def test_owner_log_is_the_active_control_projection(self):
        owner = OwnerSimulator()
        owner.release(EXCEPTION)
        owner.release(REVOKED)
        self.assertEqual(owner.owner_log(), [])

    def test_paraphrase_validation_catches_lost_values_and_polarity(self):
        canonical = "APPROVED: preview may use table.null (d-exception)"
        self.assertEqual(validate_paraphrase(canonical, canonical), [])
        self.assertTrue(validate_paraphrase(canonical, "DENIED: production."))
        self.assertTrue(validate_paraphrase(canonical, "APPROVED: it is fine."))


if __name__ == "__main__":
    unittest.main()

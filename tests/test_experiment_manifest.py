"""Manifest validation and freezing for the experiment loop."""
import copy
import unittest

from supervisor.experiment.manifest import (
    FrozenManifest, LiveRefused, ManifestError, freeze_manifest, load_manifest,
    require_live_envelope, verify_frozen_manifest,
)

from experiment_helpers import ROOT, example_plan, tiny_plan


class FreezeTests(unittest.TestCase):
    def test_example_manifest_is_valid_and_deterministic(self):
        first = load_manifest(ROOT / "competition/pilot.example.json")
        second = freeze_manifest(example_plan())
        self.assertEqual(first.sha256, second.sha256)
        self.assertEqual(first.run_id, "run-" + first.sha256[:12])
        self.assertEqual(first.canonical_bytes, second.canonical_bytes)
        self.assertEqual(first.data, second.data)

    def test_data_is_a_fresh_copy(self):
        frozen = freeze_manifest(example_plan())
        frozen.data["pilot"]["seeds"].append(999)
        self.assertNotIn(999, frozen["pilot"]["seeds"])

    def test_resume_requires_the_same_manifest(self):
        frozen = freeze_manifest(tiny_plan())
        frozen.canonical_bytes  # unchanged
        other = freeze_manifest(tiny_plan(seeds=(42,)))
        self.assertTrue(verify_frozen_manifest(
            frozen.canonical_bytes.decode(), frozen))
        with self.assertRaises(ManifestError):
            verify_frozen_manifest(other.canonical_bytes.decode(), frozen)


class OfflineEnvelopeTests(unittest.TestCase):
    def test_offline_manifest_cannot_allow_live_requests(self):
        plan = tiny_plan()
        plan["allow_live_requests"] = True
        with self.assertRaises(ManifestError):
            freeze_manifest(plan)

    def test_offline_manifest_needs_a_zero_live_budget(self):
        plan = tiny_plan()
        plan["provider"]["max_live_calls"] = 5
        with self.assertRaises(ManifestError):
            freeze_manifest(plan)

    def test_example_is_never_a_live_envelope(self):
        frozen = freeze_manifest(example_plan())
        with self.assertRaises(LiveRefused):
            require_live_envelope(frozen)

    def test_live_envelope_needs_positive_limits_and_a_deadline(self):
        plan = tiny_plan()
        plan["mode"] = "live"
        plan["status"] = "frozen"
        plan["source"] = "disposable-project"
        plan["allow_live_requests"] = True
        plan["allow_private_history"] = False
        plan["provider"].update({
            "max_live_calls": 4, "max_live_input_tokens": 10000,
            "max_live_output_tokens": 2000, "max_estimated_usd": 1.5,
            "stop_at_utc": "2026-12-20T00:00:00Z"})
        frozen = freeze_manifest(plan)
        self.assertIs(frozen, require_live_envelope(frozen))
        plan["provider"]["stop_at_utc"] = None
        with self.assertRaises(LiveRefused):
            require_live_envelope(freeze_manifest(plan))


class PilotValidationTests(unittest.TestCase):
    def test_unknown_family_is_rejected(self):
        plan = tiny_plan(families=("no-such-family",))
        with self.assertRaises(ManifestError):
            freeze_manifest(plan)

    def test_duplicate_seeds_are_rejected(self):
        with self.assertRaises(ManifestError):
            freeze_manifest(tiny_plan(seeds=(41, 41)))

    def test_arms_must_be_the_four_distinct_pairs(self):
        plan = tiny_plan()
        plan["comparison"]["builders"]["D"] = plan["comparison"]["builders"]["C"]
        with self.assertRaises(ManifestError):
            freeze_manifest(plan)

    def test_narrow_reserve_must_fit_the_cap(self):
        plan = tiny_plan()
        plan["comparison"]["narrow_carry_cap"] = 40000
        with self.assertRaises(ManifestError):
            freeze_manifest(plan)

    def test_target_sizes_must_increase(self):
        plan = tiny_plan(targets=(2000000, 300000))
        with self.assertRaises(ManifestError):
            freeze_manifest(plan)


class ContextSweepValidationTests(unittest.TestCase):
    def test_example_sweep_is_consistent(self):
        plan = tiny_plan()
        sweep = plan["comparison"]["context_sweep"]
        reserve = plan["comparison"]["narrow_carry_cap"] + sweep["prompt_reserve"]
        self.assertEqual(reserve, 32000)
        self.assertEqual(sweep["input_caps"][0] - reserve,
                         plan["comparison"]["narrow_source_target"])
        freeze_manifest(plan)

    def test_caps_must_span_the_endpoints(self):
        plan = tiny_plan(context_caps=(128000, 256000, 2000000))
        with self.assertRaises(ManifestError):
            freeze_manifest(plan)

    def test_overflow_target_must_exceed_every_cap(self):
        plan = tiny_plan(targets=(300000, 3000000, 4800000, 8000000))
        plan["comparison"]["context_sweep"]["overflow_targets"] = [3000000]
        with self.assertRaises(ManifestError):
            freeze_manifest(plan)

    def test_sweep_needs_a_full_width_only_case(self):
        plan = tiny_plan(targets=(300000, 4800000, 8000000))
        with self.assertRaises(ManifestError):
            freeze_manifest(plan)

    def test_fill_must_be_a_fraction(self):
        for bad in (0, 1.5, "95%"):
            plan = copy.deepcopy(example_plan())
            plan["comparison"]["context_sweep"]["minimum_nonfinal_fill"] = bad
            with self.assertRaises(ManifestError, msg=repr(bad)):
                freeze_manifest(plan)

    def test_shared_fields_must_fit_the_fixture(self):
        plan = tiny_plan()
        plan["comparison"]["context_sweep"]["peer_shared_fields"] = [48]
        with self.assertRaises(ManifestError):
            freeze_manifest(plan)


if __name__ == "__main__":
    unittest.main()

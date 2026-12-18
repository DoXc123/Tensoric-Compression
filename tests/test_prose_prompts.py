"""The updated prose instructions stay frozen and consistent with the packet plans."""
import unittest

from competition.semantic import prose_packets as pp
from competition.semantic import prose_prompts as pr


class ProsePromptTests(unittest.TestCase):
    def test_five_documented_instructions(self):
        rows = pr.prompts()
        self.assertEqual(list(rows), list(pr.NAMES))
        self.assertTrue(all(rows.values()))
        self.assertEqual(len(set(rows.values())), len(rows))
        self.assertIn("shared meaning", rows["tensoric"])
        self.assertIn("strongest scientific synthesis", rows["conventional"])
        self.assertIn("self-contained account", rows["final"])

    def test_settings_match_packet_planner_and_splits(self):
        self.assertEqual(pr.SETTINGS["pilot_input_cap"], pp.PILOT_CAP)
        self.assertEqual(pr.SETTINGS["large_input_cap"], pp.LARGE_CAP)
        self.assertEqual(pr.SETTINGS["carry_max"], pp.CARRY)
        self.assertEqual(pr.SETTINGS["framing_reserve"], pp.FRAMING)
        for values in pr.SETTINGS["notes_split"].values():
            self.assertEqual(sum(values), pr.SETTINGS["notes_allowance"])
        self.assertEqual(len(pr.SETTINGS["notes_split"]["pilot"]), 8)
        self.assertEqual(len(pr.SETTINGS["notes_split"]["large"]), 10)

    def test_manifest_is_deterministic_and_passes(self):
        first = pr.manifest()
        second = pr.manifest()
        self.assertEqual(first, second)
        self.assertTrue(first["ok"])
        self.assertEqual(set(first["prompts"]), set(pr.NAMES))


if __name__ == "__main__":
    unittest.main()

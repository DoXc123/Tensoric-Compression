"""Offline checks for the live prose runner's prompt construction."""
import unittest

from competition.semantic import prose_live as pl


class ProseLiveTests(unittest.TestCase):
    def test_carry_keeps_newest_notes_that_fit(self):
        notes = ["aaaa", "bbbb", "cccc"]
        self.assertEqual(pl.carry(notes, len, 8), "bbbb\n\ncccc")
        self.assertEqual(pl.carry(notes, len, 100), "aaaa\n\nbbbb\n\ncccc")
        self.assertEqual(pl.carry(notes, len, 0), "")

    def test_prompt_has_previous_notes_source_and_envelope(self):
        prompt = pl.build_prompt("COMMON", "METHOD", "STAGE", "SOURCE", "notes", "EARLIER")
        self.assertIn("COMMON", prompt)
        self.assertIn("METHOD", prompt)
        self.assertIn("EARLIER", prompt)
        self.assertIn("SOURCE", prompt)
        self.assertIn('{"notes"', prompt)
        self.assertNotIn('{"account"', prompt)
        self.assertIn("(none)", pl.build_prompt("C", "M", "S", "X", "account"))

    def test_pilot_and_large_splits_sum_to_allowance(self):
        for cap in (70_000, 200_000):
            _, split = pl.parts(cap)
            self.assertEqual(sum(split), 24_576)
        self.assertEqual(len(pl.parts(70_000)[1]), 8)
        self.assertEqual(len(pl.parts(200_000)[1]), 10)


if __name__ == "__main__":
    unittest.main()

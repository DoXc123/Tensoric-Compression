import unittest

from budget_trial import run


class BudgetTrialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = run(20, 4, (0.2, 0.5), False)

    def test_rows_respect_the_budget_and_are_hashed(self):
        self.assertTrue(self.report["rows"])
        for row in self.report["rows"]:
            self.assertLessEqual(row["bytes"], row["budget"])
            self.assertEqual(len(row["artifact_sha256"]), 64)
            self.assertEqual(row["kept_studies"] + row["omitted_studies"],
                             self.report["studies"])
            self.assertGreater(row["kept_rules"], 0)
            self.assertLessEqual(row["checks_correct"], row["checks"])
            self.assertLessEqual(row["paired_correct"], row["paired_total"])
            self.assertEqual(row["false_equivalences"], 0)

    def test_more_budget_never_keeps_fewer_studies(self):
        by_layout = {}
        for row in self.report["rows"]:
            by_layout.setdefault(row["layout"], []).append((row["budget"], row["kept_studies"]))
        for rows in by_layout.values():
            rows.sort()
            self.assertTrue(all(left[1] <= right[1] for left, right in zip(rows, rows[1:])))

    def test_every_layout_uses_the_same_budgets(self):
        budgets = {row["budget"] for row in self.report["rows"]}
        self.assertEqual(len(budgets), 2)
        for layout in {row["layout"] for row in self.report["rows"]}:
            self.assertEqual({row["budget"] for row in self.report["rows"]
                              if row["layout"] == layout}, budgets)
        self.assertEqual(len(self.report["sampled_families"]), 4)

    def test_compact_scoring_preserves_original_source_ids(self):
        report = run(20, 20, (1.0,), True)
        for row in report["rows"]:
            self.assertLessEqual(row["bytes"], row["budget"])
            if row["layout"] == "full-compact":
                continue
            self.assertEqual(row["omitted_studies"], 0)
            self.assertEqual(row["checks_correct"], 1320)
            self.assertEqual(row["paired_correct"], 120)


if __name__ == "__main__":
    unittest.main()

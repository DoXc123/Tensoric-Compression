import unittest

from compressor import UNKNOWN
from retrieval_archive import DeadlineReader, freeze, run
from savant_archive import build_plan


class RetrievalArchiveTests(unittest.TestCase):
    def setUp(self):
        self.spec = build_plan()["development"]
        self.records = {source: card["required_clause"] for source, card in self.spec["cards"].items()}
        self.reader = DeadlineReader(freeze(self.records, self.spec))
        self.source, claim = next((source, claim) for source, claim in self.spec["truth"].items()
                                  if claim["kind"] == "amendment")
        self.question = {"type": "definition", "id": claim["amends"], "cohort": claim["cohort"]}
        self.gaps = self.reader.gaps(self.question)
        self.clause = self.records[self.source]

    def test_deadline_is_read_from_the_passage_and_offsets_are_exact(self):
        text = "Pilot bulletin. " + self.clause
        answer, (evidence,), reason = self.reader.answer(self.question, self.gaps, [(self.source, text)])
        self.assertIsNone(reason)
        self.assertEqual(answer[1][2], self.spec["truth"][self.source]["hours"])
        self.assertEqual(answer[2], [self.question["id"], self.source])
        self.assertEqual(text[evidence["start"]:evidence["end"]], self.clause)
        altered = text.replace(f"{answer[1][2]} hours", "999 hours")
        changed, _, _ = self.reader.answer(self.question, self.gaps, [(self.source, altered)])
        self.assertEqual(changed[1][2], 999)
        self.assertEqual(self.reader.answer(self.question, self.gaps, [])[0], UNKNOWN)

    def test_copy_wrong_scope_wrong_study_and_conflicts(self):
        text = self.clause
        distractors = [("copy", "This copy does not amend the study. " + text),
                       ("other-cohort", text.replace("pilot", "regular")),
                       ("other-study", text.replace(self.question["id"], "R000000000000"))]
        self.assertEqual(self.reader.answer(self.question, self.gaps, distractors), (UNKNOWN, [], "missing_passage"))
        valid = [(self.source, text)]
        self.assertEqual(self.reader.answer(self.question, self.gaps, [*distractors, *valid]),
                         self.reader.answer(self.question, self.gaps, valid))
        hours = self.spec["truth"][self.source]["hours"]
        conflict = ("conflicting-amendment", text.replace(f"{hours} hours", f"{hours + 1} hours"))
        self.assertEqual(self.reader.answer(self.question, self.gaps, [*valid, conflict]),
                         (UNKNOWN, [], "conflicting_passages"))

    def test_matched_budgets_and_counterbalanced_orders(self):
        _, report = run(self.records, self.spec)
        self.assertEqual(report["smallest_complete_oracle_budget"], 64)
        for order in report["orders"].values():
            for arm in order["budgets"][0].values():
                self.assertEqual(arm["correct_with_sources"], 324)
                self.assertEqual(arm["source_whitespace_tokens"], 0)
            arms = order["budgets"][64]
            for name in ("lexical", "scoped", "oracle"):
                self.assertEqual(arms[name]["correct_with_sources"], 396)
                self.assertEqual(arms[name]["paired_correct"], 36)
                self.assertEqual(arms[name]["wrong_scope_citations"], 0)
            self.assertLess(arms["document_order"]["correct_with_sources"], 396)

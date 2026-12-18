import unittest

from retrieval_pilot import Archive, DEFAULT_BUDGET, EXAMPLES, Reader, benchmark, build_artifact, load_json


class RetrievalPilotTests(unittest.TestCase):
    def setUp(self):
        self.packet = load_json((EXAMPLES / "retrieval-sources.json").read_bytes())
        self.archive = Archive(self.packet)
        self.profiles = load_json((EXAMPLES / "retrieval-profiles.json").read_bytes())
        self.artifact = build_artifact(self.profiles, self.archive.source_hash)
        self.reference = load_json((EXAMPLES / "retrieval-reference.json").read_bytes())
        self.boundary = self.reference[1]["question"]

    def test_matched_comparison_and_exact_evidence(self):
        arms = benchmark(self.artifact, self.archive, self.reference, DEFAULT_BUDGET)["arms"]
        self.assertEqual([arm["correct_with_sources"] for arm in arms.values()], [5, 10, 5, 10])
        scoped, baseline = arms["scoped"], arms["document_order"]
        self.assertEqual(scoped["recovered_answers"], 5)
        self.assertEqual(scoped["source_whitespace_tokens"], baseline["source_whitespace_tokens"])
        self.assertEqual(baseline["wrong_scope_reads"], 7)
        for arm in arms.values():
            self.assertEqual(arm["correct_abstentions"], 3)
            self.assertEqual(arm["wrong_scope_evidence"], 0)
            self.assertEqual(arm["false_equivalences"], 0)
            self.assertLessEqual(max(row["source_whitespace_tokens"] for row in arm["answers"]),
                                 DEFAULT_BUDGET)
        evidence, = scoped["answers"][1]["evidence"]
        self.assertEqual(evidence["source"], "D5")
        passage = self.archive.texts[evidence["source"]]
        self.assertEqual(evidence["quote"], passage[evidence["start"]:evidence["end"]])
        self.assertEqual(scoped["answers"][-1]["read_sources"], [])

    def test_zero_and_insufficient_budgets_leave_the_gap_open(self):
        for budget in (0, DEFAULT_BUDGET - 1):
            with self.subTest(budget=budget):
                arms = benchmark(self.artifact, self.archive, self.reference, budget)["arms"]
                for arm in arms.values():
                    self.assertEqual(arm["source_whitespace_tokens"], 0)
                    self.assertEqual(arm["correct_with_sources"], 5)

    def test_document_order_can_recover_when_it_reaches_the_passage(self):
        arms = benchmark(self.artifact, self.archive, self.reference, 141)["arms"]
        baseline = arms["document_order"]
        self.assertEqual(baseline["correct_with_sources"], 10)
        self.assertGreater(baseline["wrong_scope_reads"], 0)
        self.assertEqual(baseline["wrong_scope_evidence"], 0)
        self.assertEqual(baseline["answers"][7]["answer"], "unknown")

    def test_passage_text_controls_answer_and_conflicts_abstain(self):
        edited = [{**row, "text": row["text"].replace("48 hours", "36 hours")}
                  if row["id"] == "D5" else row for row in self.packet]
        archive = Archive(edited)
        reader = Reader(build_artifact(self.profiles, archive.source_hash))
        gaps = reader.gaps(self.boundary)
        passages = archive.read(gaps, "scoped", DEFAULT_BUDGET, ())
        self.assertEqual(reader.answer(self.boundary, passages)["answer"], "no")
        competing = self.archive.read(gaps, "scoped", DEFAULT_BUDGET, ())[0]
        competing = {**competing, "source": "conflicting-current-clause"}
        self.assertEqual(reader.answer(self.boundary, [*passages, competing]),
                         {"answer": "unknown", "sources": [], "evidence": []})
        self.assertEqual(reader.answer(self.boundary)["answer"], "unknown")

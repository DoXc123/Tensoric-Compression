import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from savant_cases import CASES
from savant_compressor import CORPUS, evaluate, load_corpus, payload, reference_claims


class SavantCompressorTests(unittest.TestCase):
    def setUp(self):
        self.records = load_corpus(CORPUS)["kiln"]
        self.reference = CASES["kiln"]
        self.claims = reference_claims(self.records, self.reference[0])

    def evaluate(self, output=None):
        return evaluate("kiln", self.records, self.claims, self.reference, output, "request-id")

    def test_request_has_source_prose_and_writes_replayable_artifacts(self):
        body = payload(self.records)
        self.assertEqual(json.loads(body["messages"][1]["content"]), self.records)
        with TemporaryDirectory() as output:
            result = self.evaluate(Path(output))
            directory = Path(result["output"])
            evidence_path = directory / "evidence.json"
            evidence = json.loads(evidence_path.read_bytes())
            self.assertEqual(result["evidence_bytes"], evidence_path.stat().st_size)
            self.assertEqual(evidence["sources"]["V"]["quote"], self.records["V"])
            self.assertEqual(evidence["request_sha256"], "request-id")
            for name, row in result["artifacts"].items():
                self.assertEqual(row["scores"]["all"], [17, 17])
                self.assertEqual((directory / f"{name}.json").stat().st_size, row["bytes"])
            self.assertLess(result["artifacts"]["differential"]["bytes"],
                            result["artifacts"]["exact"]["bytes"])

    def test_valid_but_wrong_scope_loses_answers(self):
        self.claims["V"]["cohort"] = "regular"
        result = self.evaluate()
        self.assertEqual(result["verified_quotes"], 10)
        self.assertEqual(result["extraction"]["scores"]["all"], [9, 10])
        for row in result["artifacts"].values():
            self.assertLess(row["scores"]["family/scope"][0], 3)

    def test_wrong_source_quote_is_rejected(self):
        self.claims["V"]["quote"] = self.records["S5"]
        with self.assertRaisesRegex(ValueError, "V: quote must match its source verbatim"):
            self.evaluate()

    def test_unresolved_amendment_prevents_artifact_publication(self):
        self.claims["V"] = {"kind": "unresolved", "quote": self.records["V"],
                            "reason": "unclear scope"}
        with TemporaryDirectory() as output:
            result = self.evaluate(Path(output))
            self.assertIn("V", result["unresolved"])
            self.assertNotIn("artifacts", result)
            self.assertEqual(list(Path(output).iterdir()), [])

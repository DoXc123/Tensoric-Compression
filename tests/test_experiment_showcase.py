"""Audit the self-contained scientific replay without the private run directory."""
import json
from pathlib import Path
import unittest

from competition.semantic import width_harness as harness


class ExperimentShowcaseTests(unittest.TestCase):
    def test_published_accounts_and_answers(self):
        root = Path(__file__).resolve().parents[1]
        html = (root / "competition/experiments.html").read_text(encoding="utf-8")
        data, _ = json.JSONDecoder().raw_decode(html.split("const data=", 1)[1])
        summary = json.loads((root / "examples/width-v3-summary.json").read_bytes())
        self.assertEqual(data["failures"], summary["failures"])
        self.assertEqual(data["contrasts"], summary["contrasts"])
        self.assertEqual(set(data["rows"]), set(summary["screens"]))
        self.assertEqual(set(data["spans"]), set(data["origin"]))
        self.assertEqual(len(data["spans"]), 460)
        self.assertEqual(len(data["papers"]), 10)
        cases = harness.questions({ref: code for code, ref in data["origin"].items()})
        self.assertEqual(list(data["questions"].items()), list(cases.items()))
        for name, row in data["rows"].items():
            with self.subTest(account=name):
                if "text" in row:
                    evidence = row["text"]
                    self.assertEqual(harness.digest(evidence), row["sha"])
                    for field, value in summary["edits"][name].items():
                        self.assertEqual(row[field], value)
                else:
                    evidence = " ".join(row["codes"])
                answers = {f"Q{i}": row["answers"][key] for i, key in enumerate(cases, 1)}
                result = harness.screen({"answers": answers, "facts": row["numbers"]},
                                        evidence, cases)
                self.assertEqual(result, summary["screens"][name])
                for field in ("strict", "verdicts", "facts"):
                    self.assertEqual(row[field], result[field])
                for key, decision in result["decisions"].items():
                    shown = row["answers"][key]
                    self.assertEqual(shown["missing"], decision["missing"])
                    self.assertEqual(shown["matches"], decision["verdict_matches"])
                    numeric = key in ("clinical-skills.base", "clinical-skills.twin")
                    self.assertEqual(shown["passed"], decision["passed_screen"]
                                     and (not numeric or result["facts"]))

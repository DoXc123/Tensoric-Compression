"""Public v2 development checks, no network or data downloads."""
import copy
import unittest

from competition.semantic import experiment as ex, pilot, screen


class EvidenceScreen(unittest.TestCase):
    def setUp(self):
        questions = ex.read_json(pilot.KEY)
        self.groups = {g["id"]: g for g in questions["groups"]}

    def evaluate(self, gid, key, cited, verdict=None, **extra):
        g = self.groups[gid]
        row = dict(verdict=verdict or g["acceptable"][key][0], citations=cited,
                   scope="within the study", rationale="evidence present", **extra)
        return screen.screen_group(g, {key: row}, set(cited))["decisions"][key]

    def test_findings_can_replace_abstract(self):
        for gid, ref in [("G1", "A.45"), ("G1", "A.0"), ("G2", "B.37")]:
            self.assertTrue(self.evaluate(gid, "base", [ref])["passed_screen"])
        self.assertFalse(self.evaluate("G2", "base", ["B.34"])["passed_screen"])

    def test_both_directions_require_limitation(self):
        for key in ["base", "twin"]:
            for last, ok in [("C.23", False), ("C.63", True)]:
                result = self.evaluate("G3", key, ["B.11", "C.20", last])
                self.assertEqual(result["passed_screen"], ok)
            self.assertFalse(self.evaluate("G3", key, ["C.20", "C.63"])["passed_screen"])

    def test_student_inference_separate_from_dimensions(self):
        self.assertTrue(self.evaluate("G5", "base", ["C.20"])["passed_screen"])
        self.assertFalse(self.evaluate("G5", "twin", ["C.20"])["passed_screen"])
        self.assertTrue(self.evaluate("G5", "twin", ["A.0", "B.11", "C.63"])["passed_screen"])
        self.assertFalse(self.evaluate("G5", "twin", ["A.0", "B.11", "C.63"],
                                       verdict="supported")["passed_screen"])

    def test_empty_transfer_set_needs_explicit_list_and_limitations(self):
        evidence = [clause[0] for clause in self.groups["G6"]["required"]["base"]]
        reasons = {k: "Missing joint calibration" for k in ("A-B", "A-C", "B-C")}
        for fields, ok in [({}, False), (dict(transfers=[]), False),
                           (dict(transfers=["A->B"], limitations=reasons), False),
                           (dict(transfers=[], limitations=reasons), True)]:
            row = self.evaluate("G6", "base", evidence, **fields)
            self.assertEqual(row["passed_screen"], ok)
            self.assertIsNone(row["transfer_check"]["recall"])
        self.assertIsNone(row["transfer_check"]["precision"])

    def test_incomplete_stub_and_invisible_citations_fail(self):
        group = self.groups["G1"]
        answers = {k: dict(verdict=group["acceptable"][k][0], citations=[req[0][0]])
                   for k, req in group["required"].items()}
        visible = {v["citations"][0] for v in answers.values()}
        self.assertFalse(screen.screen_group(group, answers, visible)["passed_screen"])
        for row in answers.values():
            row.update(scope="sample", rationale="comparison")
        self.assertTrue(screen.screen_group(group, answers, visible)["passed_screen"])
        for bad in [None, [], ["A.45", "A.999"], "A.45", [{}]]:
            changed = copy.deepcopy(answers)
            changed["base"]["citations"] = bad
            self.assertFalse(screen.screen_group(group, changed, visible)["passed_screen"])
        del answers["control"]
        self.assertFalse(screen.screen_group(group, answers, visible)["passed_screen"])

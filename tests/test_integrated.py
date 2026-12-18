from collections import Counter
from copy import deepcopy
from hashlib import sha256
from itertools import combinations
import json
import unittest

from compressor import (LAYOUTS, Reader, compress, evidence, ground, meanings, perspectives,
                        relation, relative, unpack, wire, witness)
from integrated import CASE, fit, report
from integrated_cases import episodes, questions
from semantic_anchors import expand, solve


def episode(key, hour, notice=0, goal=True, cohort="regular"):
    return dict(type="episode", id=key, hour=hour, notice=notice, goal=goal, cohort=cohort)


class IntegratedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = json.loads(CASE.read_bytes())
        cls.message = compress(cls.case)
        cls.reader = Reader(cls.message)
        cls.relative = relative(compress(cls.case, "shared"))
        cls.values = evidence(unpack(cls.message)[0])
        cls.results = report(cls.case)

    def test_round_trip_every_question_from_bytes(self):
        tests = list(questions())
        for mode in LAYOUTS:
            message = compress(self.case, mode)
            row = self.results["natural"][mode]
            self.assertEqual(len(message), row["bytes"])
            self.assertEqual(sha256(message).hexdigest(), row["sha256"])
            reader = Reader(message)
            for question, expected in tests:
                self.assertEqual(reader.answer(question), expected, (mode, question))
        self.assertLess(len(self.message), len(compress(self.case, "exact")))

    def test_local_distinctions(self):
        def read(keys, *args, **kwargs):
            return [self.reader.answer(episode(k, *args, **kwargs)) for k in keys]
        self.assertEqual(read("ADE", 24), ["yes", "no", "yes"])
        self.assertEqual(read("ABCF", 48, None), ["no", "yes", "yes", "unknown"])
        self.assertEqual(read("ACF", 30, 10), ["no", "yes", "yes"])
        self.assertEqual(read("ACF", 30, 10, False), ["no", "no", "yes"])
        self.assertEqual(read("F", 24, None), ["yes"])
        self.assertEqual(read("AC", None), ["unknown", "yes"])
        self.assertEqual(read("B", 96), ["yes"])
        self.assertEqual(read("B", 96, cohort="pilot"), ["no"])

    def test_provenance_and_views(self):
        doc, _ = unpack(self.message)
        self.assertEqual(doc["sources"], sha256(wire(self.case)).hexdigest())
        views = perspectives(self.case)
        self.assertEqual(views["term/commitment"], ["A", "C"])
        self.assertIn("E", views["event/return"])
        self.assertEqual(views["clock/notice"], ["F"])
        self.assertEqual(views["history/B"], ["B", "R", "K"])
        self.assertEqual(views["cohort/pilot"], ["R"])
        self.assertFalse(any(k == "K" for k, field in self.values))
        self.assertEqual(self.reader.answer(dict(type="definition", id="E", cohort="pilot"))[-1], ["E"])
        self.assertEqual(self.reader.answer(dict(type="definition", id="B", cohort="pilot"))[-1], ["B", "R"])

    def test_changed_rule_and_cohort_are_in_the_message(self):
        case = deepcopy(self.case)
        case["studies"]["D"].update(rule=["return", "setback", 24, "<="],
                                    text="Persistence includes hour 24 after the setback.")
        case["amendments"]["R"].update(cohort="regular", text="B ends at 72 hours for regular only.")
        for mode in LAYOUTS:
            reader = Reader(compress(case, mode))
            self.assertEqual(reader.answer(episode("D", 24)), "yes")
            self.assertEqual(reader.answer(episode("B", 96)), "no")
            self.assertEqual(reader.answer(episode("B", 96, cohort="pilot")), "yes")
            self.assertEqual(reader.answer(episode("C", 96)), "yes")

    def test_joint_condition_survives_matching_pairwise_counts(self):
        left, right = self.case["archives"].values()
        for i, j in combinations(range(3), 2):
            self.assertEqual(*(Counter((r[i], r[j]) for r in rows) for rows in (left, right)))
        for a, b, y in left:
            q = dict(type="joint", feedback=a, change=b)
            self.assertEqual(self.reader.answer(dict(q, archive="X")), y)
            self.assertEqual(self.reader.answer(dict(q, archive="Y")), 1 - y)

    def test_wrong_merge_and_failed_search(self):
        wrong = self.results["wrong_merge"]
        self.assertEqual((wrong["original"], wrong["merged"]), ("no", "yes"))
        self.assertEqual(wrong["scores"]["false_equivalences"], 4)
        links = {tuple(p["pair"]): p for p in self.results["proposals"]}
        self.assertEqual(links["A", "D"]["witness"]["episode"]["hour"], 24)
        self.assertEqual(links["A", "E"]["relation"], "equivalent")
        self.assertEqual(links["A", "B"]["relation"], "left_implies_right")
        rules = unpack(self.message)[0]["rules"]
        self.assertIsNone(witness(rules["A"], rules["F"], [episode("A", 12)]))
        self.assertEqual(relation(rules["A"], rules["F"]), "unresolved")

    def test_budget_and_missing_study(self):
        for cap, runs in self.results["budgets"].items():
            for mode, row in runs.items():
                self.assertLessEqual(row["bytes"], int(cap))
                if "B" not in row["kept"]:
                    self.assertEqual(row["scores"]["override"][0], 0)
                    self.assertEqual(row["scores"]["copy"][0], 0)
        limited = Reader(fit(self.case, "exact", 480))
        self.assertIsNone(limited.answer(episode("F", None)))
        with self.assertRaises(ValueError):
            fit(self.case, "full", 1)

    def test_anchor_minima_by_direct_projection(self):
        # Independent check. Does each possible reading have a different tuple
        # of selected original values? Enumerate all 2^11 choices.
        worlds = [evidence(w) for w in meanings(self.relative)]
        self.assertEqual(len(worlds), 8)
        valid = []
        for n in range(len(self.values) + 1):
            for keys in combinations(self.values, n):
                if len({tuple(w[k] for k in keys) for w in worlds}) == len(worlds):
                    anchors = [[*k, self.values[k]] for k in keys]
                    valid.append((n, len(ground(self.relative, anchors)), keys))
        solved = self.results["anchor_solver"]
        self.assertEqual(len(solved["pairs"]), 28)
        self.assertEqual(solved["count_optima"], [k for n, _, k in valid if n == min(valid)[0]])
        best = min(size for _, size, _ in valid)
        self.assertEqual(solved["byte_optima"], [k for _, s, k in valid if s == best])
        self.assertEqual(solved["minimum_added_bytes"], best - len(self.relative))

    def test_anchor_removal_and_expansion(self):
        rows = self.results["anchors"]
        for name in ("random", "central"):
            self.assertEqual(rows[name]["bytes"], rows["minimum_count"]["bytes"])
            self.assertEqual(len(rows[name]["selected"]), len(rows["minimum_count"]["selected"]))
        for field, q in [("edge", episode("D", 24)), ("clock", episode("F", 30, 10)),
                         ("cohort", episode("B", 96, cohort="pilot"))]:
            row = rows["without_" + field]
            message = ground(self.relative, row["selected"])
            self.assertEqual(row["worlds"], 2)
            self.assertEqual(Reader(message).answer(q), "unknown")
            cap = row["packet_bytes"]
            self.assertEqual(expand(message, self.case, cap - 1), (message, b""))
            restored, packet = expand(message, self.case, cap)
            self.assertEqual(json.loads(packet)["anchor"][1], field)
            self.assertEqual(Reader(restored).answer(q), self.reader.answer(q))
            self.assertEqual(row["expanded"]["all"], [1635, 1635])

    def test_unresolvable_and_inconsistent_anchors(self):
        with self.assertRaisesRegex(ValueError, "unresolvable"):
            solve(self.relative, {k: v for k, v in self.values.items() if k[1] != "edge"})
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            Reader(ground(self.relative, [["A", "edge", "<"], ["E", "edge", "<="]]))
        changed = deepcopy(self.case)
        changed["studies"]["A"]["text"] += "!"
        with self.assertRaisesRegex(ValueError, "mismatch"):
            expand(self.relative, changed, 500)

    def test_invalid_inputs(self):
        for q in (episode("A", -1), episode("F", 9, 10), episode("B", 80, cohort="other")):
            with self.assertRaises(ValueError):
                self.reader.answer(q)
        self.assertTrue(all(e["notice"] is None or e["hour"] is None or e["notice"] <= e["hour"]
                            for e in episodes()))
        for bad in (["return", "setback", -1, "<="], ["A", {"edge": ">"}], ["C", {"hours": 3}]):
            doc = json.loads(self.message)
            doc["rules"]["D"] = bad
            with self.assertRaises(ValueError):
                Reader(wire(doc))
        for parent in ("E", "absent"):
            doc = json.loads(self.message)
            doc["rules"]["A"] = parent
            with self.assertRaises(ValueError):
                Reader(wire(doc))
        changed = deepcopy(self.case)
        changed["amendments"]["S"] = changed["amendments"]["R"]
        with self.assertRaises(ValueError):
            compress(changed)

    def test_snapshot(self):
        saved = json.loads(CASE.with_name("integrated-results.json").read_bytes())
        self.assertEqual(json.loads(wire(self.results)), saved)
        self.assertEqual(self.message, CASE.with_name("differential.json").read_bytes())


if __name__ == "__main__":
    unittest.main()

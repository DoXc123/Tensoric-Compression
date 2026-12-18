import json
from itertools import permutations
from pathlib import Path
import unittest

import relational as r


class RelationalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = r.report()

    def test_alignment_independent_constraint(self):
        # Directly check that the proposed correspondence commutes with both successors.
        first, second = r.ring(r.NODES), r.ring((0, 2, 5, 3, 1, 4))
        index = r.alignments(first, second)
        self.assertEqual(len(index), 720)
        for (u, v), keys in index.items():
            self.assertEqual(len(keys), 1)
            key = keys[0]
            for i in r.NODES:
                self.assertEqual(u[key[i]], key[first[i]])
                self.assertEqual(v[key[i]], key[second[i]])
        self.assertEqual({k[0] for k in index.values()}, set(permutations(r.NODES)))

    def test_redundant_perspective_and_rewiring(self):
        view = r.ring(r.NODES)
        duplicated = r.alignments(view, view)
        self.assertEqual(len(duplicated[view, view]), 6)
        counts = self.report["alignment"]
        self.assertEqual(counts["second_rings_by_number_of_valid_maps"],
                         {1: 108, 2: 6, 3: 4, 6: 2})
        self.assertEqual(counts["rejected_single_relation_swaps"], 15)

    def test_search_space_and_frontier(self):
        partitions = list(r.partitions(8, 4))
        self.assertEqual(len(set(partitions)), 2795)
        # Reintroducing symbol names must cover all functions into four symbols exactly once.
        multiplicity = {1: 4, 2: 12, 3: 24, 4: 24}
        self.assertEqual(sum(multiplicity[len(set(p))] for p in partitions), 4 ** 8)
        report = self.report["compression"]
        costs = [(p["comparison_errors"], p["anchor_errors"]) for p in report["pareto_frontier"]]
        self.assertEqual(costs, [(0, 4), (2, 3), (4, 2), (5, 1), (6, 0)])
        self.assertEqual(report["pareto_frontier"][0]["partitions"], 1)
        self.assertEqual(report["best_raw_two_flag_comparison_errors"], 8)

    def test_explicit_code_and_anchor(self):
        code = tuple(2 * (a ^ b) + (b ^ c) for a, b, c in r.WORLDS)
        self.assertEqual(r.mistakes(code), (0, 0, 0, 4))
        for (a, b, c), symbol in zip(r.WORLDS, code):
            ab, bc = divmod(symbol, 2)
            self.assertEqual(ab ^ bc, a ^ c)
            self.assertEqual((a, a ^ ab, a ^ ab ^ bc), (a, b, c))
        info = self.report["compression"]["mutual_information_for_A_xor_B"]
        self.assertEqual(info, {"A": 0, "B": 0, "joint": 1})

    def test_holdout_and_ties(self):
        self.assertEqual(len(r.TEST), 7)
        with self.assertRaises(ValueError):
            r.transfer_report(r.LOOP, 0, ((1, 0),))
        self.assertEqual(len(r.fit(r.ISLANDS, (0,) * 6)), 2)
        self.assertEqual(len(r.fit(r.LOOP, (0,) * 6)), 1)
        transfer = self.report["transfer"]
        self.assertEqual(transfer["two_triangles"]["0_flipped"]["abstained"], 224)
        self.assertEqual(transfer["one_ring"]["0_flipped"]["correct"], 224)
        self.assertEqual(transfer["one_ring"]["1_flipped"]["abstained"], 1344)
        self.assertEqual(transfer["one_ring"]["2_flipped"]["wrong"], 1888)

    def test_redundancy_and_correlated_failure(self):
        audit = self.report["equal_cost_audit"]
        for name, expected in (("repeat_ring", 2304), ("distinct_pairs", 5184)):
            case = audit[name]["2_flipped"]
            self.assertEqual(case["correct"], expected)
            self.assertEqual(case["wrong"], 0)
            self.assertEqual(case["correct"] + case["abstained"], 6336)
        self.assertEqual(self.report["systematic_error"], {
            "perfect_fits": 192, "affected_trials": 192, "affected_wrong": 192,
            "unaffected_trials": 384, "unaffected_wrong": 0,
        })

    def test_saved_results(self):
        path = Path(__file__).resolve().parents[1] / "examples" / "relational-results.json"
        self.assertEqual(json.loads(path.read_text()), json.loads(json.dumps(self.report)))


if __name__ == "__main__":
    unittest.main()

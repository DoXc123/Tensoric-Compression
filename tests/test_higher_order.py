import json
from pathlib import Path
import unittest

import higher_order as h

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class HigherOrderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = h.report()

    def test_subset_and_streaming(self):
        for n in (3, 4, 6, 8):
            rows = self.result["perspectives"][f"parity_{n}"]
            self.assertEqual(sum(r["subsets"] for r in rows), 1 << n)
            for row in rows[:-1]:
                self.assertEqual(row["max_information_bits"], 0)
                self.assertEqual(row["best_correct"], 1 << (n - 1))
            self.assertEqual(rows[-1]["max_information_bits"], 1)
            for world in range(1 << n):
                running = 0
                for i in range(n):
                    running ^= (world >> i) & 1
                self.assertEqual(running, h.parity(world))

    def test_disjoint_archives_agree_on_all_proper_marginals(self):
        for n, result in self.result["twins"].items():
            self.assertEqual(result["identical_marginals_including_empty"], (1 << n) - 1)
            self.assertEqual(result["shared_rows"], 0)
            self.assertEqual(result["rows_each"], 1 << (n - 1))

    def test_nonparity_controls(self):
        profiles = self.result["perspectives"]
        self.assertEqual(profiles["majority_7"][3]["best_correct"], 96)
        self.assertEqual(profiles["and_8"][0]["best_correct"], 255)
        self.assertGreater(profiles["and_8"][1]["max_information_bits"], 0)

    def test_minimum_sets_against_independent_decoder(self):
        for n, checks in [(6, h.triples(6)), (8, h.triples(8)), (8, h.chain(8)),
                          (8, (255,)), (8, h.star(8))]:
            worlds = range(1 << n)
            messages = [h.project(x, checks) for x in worlds]
            valid = [s for s in worlds
                     if len({(messages[x], x & s) for x in worlds}) == len(worlds)]
            minimum = min(map(int.bit_count, valid))
            self.assertEqual(set(h.minimum_anchors(n, messages, worlds)),
                             {s for s in valid if s.bit_count() == minimum})

    def test_query_and_context_dependence(self):
        rows = self.result["anchors"]
        self.assertEqual(rows["chain_8"]["minimum_fixed"], 1)
        self.assertEqual(rows["chain_8_endpoint_difference_only"]["minimum_fixed"], 0)
        self.assertEqual(rows["two_chains_8"]["optimal_sets"], 16)
        mode = rows["mode_dependent"]
        self.assertEqual(mode["minimum_fixed"], 4)
        self.assertEqual(mode["adaptive_distinct_messages"], 64)
        self.assertEqual(mode["largest_group"], 2)

    def test_snapshot(self):
        saved = json.loads((EXAMPLES / "higher-order-results.json").read_text())
        self.assertEqual(saved, json.loads(json.dumps(self.result)))

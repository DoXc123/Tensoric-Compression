import importlib.util
import json
from pathlib import Path
import unittest

from higher_order import chain, project, star

RESULTS = Path(__file__).resolve().parents[1] / "examples" / "neural-results.json"
HAS_NUMPY = importlib.util.find_spec("numpy") is not None
if HAS_NUMPY:
    import neural_decoder as net
    import numpy as np


class ComparisonTests(unittest.TestCase):
    def test_exact_seven_bit_compression(self):
        for checks in (chain(8), star(8)):
            answers = {}
            for x in range(256):
                code = project(x, checks)
                pairs = tuple(((x >> i) ^ (x >> j)) & 1 for i in range(8) for j in range(i+1, 8))
                self.assertEqual(pairs, answers.setdefault(code, pairs))
            self.assertEqual(len(answers), 128)
            self.assertEqual(len(set(answers.values())), 128)

    def test_report_counts(self):
        data = json.loads(RESULTS.read_text())
        for part in (data, data["longer"], data["comparisons"]):
            for entry in part["summary"].values():
                for metrics in entry.values():
                    self.assertEqual(sum(metrics["by_position"]), metrics["correct_bits"])
                    self.assertLessEqual(metrics["correct_worlds"], min(metrics["by_position"]))
        for name, result in data["summary"].items():
            if name != "unanchored_chain":
                self.assertEqual(result["xor_fit"]["correct_worlds"], 1024)


@unittest.skipUnless(HAS_NUMPY, "neural experiments require NumPy")
class NeuralTests(unittest.TestCase):
    def test_splits(self):
        for seed in net.SEEDS:
            held = []
            for train, test in net.folds(seed):
                self.assertEqual(len(train), 192)
                self.assertEqual(len(test), 64)
                self.assertFalse(set(test) & set(train))
                self.assertEqual(set(test), set(255 - test))
                held.extend(test.tolist())
            self.assertEqual(sorted(held), list(range(256)))

    def test_derived_metrics_and_all_folds(self):
        data = json.loads(RESULTS.read_text())
        for part in (data, data["longer"], data["comparisons"]):
            self.assertEqual(net.summary(part["runs"]), part["summary"])
            folds = {(r["case"], r["seed"], r["fold"]) for r in part["runs"]}
            seeds = [net.SEEDS[0]] if part is data["longer"] else net.SEEDS
            self.assertEqual(folds, {(c, s, f) for c in part["summary"] for s in seeds
                                     for f in range(4)})
            self.assertEqual(len(folds), len(part["runs"]))

    def test_learned_local_rule(self):
        train, test = next(net.folds(13))
        words = [project(x, net.CASES["chain_0"]) for x in range(256)]
        x, y = net.signs(words), net.signs(range(256))
        actual = net.shared_step(x, y, train, test, 130)
        self.assertTrue(np.array_equal(actual, y[test]))

    def test_symbolic_fit_and_abstention(self):
        train, test = next(net.folds(13))
        y = net.signs(range(256))
        for name, checks in net.CASES.items():
            words = [project(x, checks) for x in range(256)]
            predicted, degrees = net.xor_reader(words, y, train, test)
            if name == "unanchored_chain":
                self.assertEqual(degrees, [None] * 8)
                self.assertTrue((predicted == 0).all())
            else:
                self.assertTrue(np.array_equal(predicted, y[test]))

    def test_paired_network_smoke(self):
        runs = net.evaluate({"star": star(8)}, seeds=(13,), steps=4, targets=net.PAIR_TASKS)
        self.assertEqual(len(runs), 4)
        for run in runs:
            self.assertEqual(run["xor_fit"]["worlds"], 64)
            self.assertEqual(len(run["test"]["by_position"]), 28)

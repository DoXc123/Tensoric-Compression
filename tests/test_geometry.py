import importlib.util
import json
from pathlib import Path
import unittest

from higher_order import project

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
HAS_NUMPY = importlib.util.find_spec("numpy") is not None
if HAS_NUMPY:
    import numpy as np
    import geometry as g
    import attention


class StoredTest(unittest.TestCase):
    def test_forest_codes(self):
        data = json.loads((EXAMPLES / "anchor-sweep.json").read_text())
        for checks in data["codes"].values():
            self.assertEqual(len(checks), 8)
            self.assertEqual(len({project(x, checks) for x in range(256)}), 256)


@unittest.skipUnless(HAS_NUMPY, "NumPy required")
class GeometryTest(unittest.TestCase):
    def test_free_trees(self):
        self.assertEqual([len(g.trees(n)) for n in range(2, 9)], [1, 1, 2, 3, 6, 11, 23])
        for edges in g.trees():
            self.assertEqual(g.shape(edges), g.shape([(7-u, 7-v) for u, v in edges]))
            info = g.describe(edges)
            self.assertEqual(info["paths"].count(1), 7)
            self.assertEqual(info["centers"][0]["radius"], (info["diameter"]+1)//2)
            checks = tuple((1 << u) | (1 << v) for u, v in edges)
            self.assertEqual(len({project(x, checks) for x in range(256)}), 128)

    def test_aggregate(self):
        data = json.loads((EXAMPLES / "geometry.json").read_text())
        self.assertEqual(len(data["runs"]), 23 * 4 * 4)
        self.assertEqual(len({(r["id"], r["seed"], r["fold"]) for r in data["runs"]}), 368)
        expected = sorted(map(g.describe, g.trees()), key=lambda x:(x["mean"], x["diameter"]))
        self.assertEqual(data["graphs"], json.loads(json.dumps(expected)))
        for r in data["runs"]:
            for name in ("mlp", "transformer"):
                metrics = r[name]
                self.assertEqual(sum(metrics["by_pair"]), metrics["correct"])
                self.assertLessEqual(metrics["exact"], min(metrics["by_pair"]))
        for model, result in g.summarize(expected, data["runs"]).items():
            for key, value in result.items():
                saved = data["summary"][model][key]
                if key.endswith("_r"):
                    self.assertAlmostEqual(value, saved)
                else:
                    self.assertEqual(json.loads(json.dumps(value)), saved)

    def test_transformer_gradients(self):
        p = attention.initialize(1)
        x = g.signs(range(13), 7)
        logits, backward = attention.forward(p, x)
        gradient = np.random.default_rng(42).normal(size=logits.shape)
        exact = backward(gradient)
        for k in p:
            h = np.random.default_rng(42).normal(size=p[k].shape)
            def value(t):
                return (gradient * attention.forward({**p, k:p[k]+t*h}, x)[0]).sum()
            self.assertAlmostEqual((value(1e-6)-value(-1e-6))/2e-6,
                                   (h*exact[k]).sum(), places=5)

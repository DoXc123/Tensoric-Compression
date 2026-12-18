"""Offline tests for the thin-slice live pipeline (planted.py, slice_live.py, slice_fake.py)."""
import json
import tempfile
import unittest
from pathlib import Path

import planted
import slice_live as L
from slice_fake import FakeSavant


class PlantedCorpus(unittest.TestCase):
    def test_deterministic_and_complete(self):
        a, b = planted.generate(5), planted.generate(5)
        self.assertEqual(a, b)
        self.assertEqual(len(a["documents"]), planted.SLOTS)
        classes = {q["class"] for q in a["questions"]}
        self.assertEqual(classes, {"factual", "contextual", "definitional", "epistemic",
                                   "inferential", "relational"})
        self.assertTrue(any(q.get("exception") for q in a["questions"]))

    def test_placement_controls_windows(self):
        c = planted.generate(7)
        for concept in c["truth"]["concepts"]:
            slots = [s["slot"] for s in concept["sources"] if "copy_of" not in s]
            narrow = {planted.window_of(s, 2) for s in slots}
            mid = {planted.window_of(s, 8) for s in slots}
            if concept["place"] == "near":
                self.assertEqual(len(narrow), 1)
            elif concept["place"] == "mid":
                self.assertGreater(len(narrow), 1)
                self.assertEqual(len(mid), 1)
            else:
                self.assertEqual(len(mid), len(slots))


class Compile(unittest.TestCase):
    def setUp(self):
        self.claims = [
            {"id": "c0", "source": "A", "local_label": "x", "definition": "d", "cohort": "all",
             "hours": 24, "span": [0, 5]},
            {"id": "c1", "source": "B", "local_label": "y", "definition": "d2", "cohort": "all",
             "hours": 24, "span": [0, 5]},
            {"id": "c2", "source": "C", "local_label": "z", "definition": "d3", "cohort": "pilot",
             "hours": 72, "span": [0, 5]},
            {"id": "c3", "source": "D", "local_label": "w", "definition": "d4", "cohort": "all",
             "hours": 24, "span": [0, 5]},
        ]

    def synth(self, **over):
        out = {"bases": [{"id": "b", "key": "k", "definition": "shared", "cohort": "all",
                          "hours": 24}],
               "bindings": [{"claim": c, "base": "b", "override_hours": -2,
                             "override_cohort": "none"} for c in ("c0", "c1", "c2", "c3")],
               "conflicts": []}
        out.update(over)
        return out

    def test_repair_restores_wrong_binding(self):
        art, st, _ = L.compile_artifact(self.claims, {}, [], [self.synth()])
        self.assertGreaterEqual(st["repairs"], 1)
        body = art["claims"]["c2"]["body"]
        if isinstance(body, list):
            self.assertEqual(body[1], {"cohort": "pilot", "hours": 72})

    def test_reprint_is_not_second_root(self):
        claims = self.claims[:2]
        art, st, _ = L.compile_artifact(claims, {"B": "A"}, [], [self.synth()])
        self.assertEqual(st["unsupported_bases"], 1)
        self.assertNotIn("base", art)

    def test_base_dropped_when_not_cheaper(self):
        claims = [dict(c, definition="d") for c in self.claims[:2]]
        art, st, _ = L.compile_artifact(claims, {}, [], [self.synth()])
        no_base, _, _ = L.compile_artifact(claims, {}, [], [])
        self.assertLessEqual(len(L.wire(art)), len(L.wire(no_base)))


class Pipeline(unittest.TestCase):
    def test_locate_and_score(self):
        doc = 'He said "hi".  It counts\nonly then.'
        self.assertIsNotNone(L.locate(doc, "It counts only then."))
        self.assertIsNone(L.locate(doc, "not there"))
        qs = [{"id": "q0", "status": "answered", "value": "72", "class": "factual",
               "cross": False, "place": "near"}]
        self.assertTrue(L.score_answers(qs, [{"id": "q0", "status": "answered",
                                              "value": "72 hours"}])[0]["ok"])

    def test_dry_seed_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            calls = []

            def log(event, **kw):
                calls.append(event)
            out = L.run_seed(3, tmp, L.Caller(Path(tmp) / "seed-003", FakeSavant(), log),
                             workers=2, log=log)
            t2, t40 = out["arms"]["T2"]["build"], out["arms"]["T40"]["build"]
            self.assertEqual(t40["extraction_recall"], 1.0)
            self.assertEqual(t40["false_merges"], 0)
            self.assertGreater(t40["redundant_share"], t2["redundant_share"])
            self.assertLess(t40["bytes"], out["arms"]["NB"]["build"]["bytes"])
            saved = json.loads((Path(tmp) / "seed-003" / "result.json").read_text())
            self.assertEqual(set(saved["arms"]), set(L.ARMS))


if __name__ == "__main__":
    unittest.main()

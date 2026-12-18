import json
import unittest

from compressor import Reader, compress, unpack, wire
from encoder_trial import build, field_bytes, rule_stats, stable
from integrated import CASE

VARIANTS = ("full", "exact", "differential", "exact-cost", "differential-cost")


def episode(key, hour, notice=0, goal=True, cohort="regular"):
    return dict(type="episode", id=key, hour=hour, notice=notice, goal=goal, cohort=cohort)


class EncoderTrialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = json.loads(CASE.read_bytes())

    def messages(self):
        for compact in (False, True):
            for variant in VARIANTS:
                yield variant + ("-compact" if compact else ""), build(self.case, variant, compact), compact

    def test_counts_reconcile_with_serialized_size(self):
        for name, message, _ in self.messages():
            doc = json.loads(message)
            fields, overhead = field_bytes(doc)
            self.assertEqual(sum(fields.values()) + overhead, len(message), name)
            counts, sizes = rule_stats(doc["rules"])
            self.assertEqual(sum(counts.values()), len(doc["rules"]))
            entries = len(doc["rules"])
            # Braces, one colon per entry and the commas between entries.
            self.assertEqual(2 + sum(sizes.values()) + entries + entries - 1,
                             len(wire(doc["rules"])), name)

    def test_cost_aware_never_larger(self):
        for compact in (False, True):
            self.assertLessEqual(len(build(self.case, "exact-cost", compact)),
                                 len(build(self.case, "exact", compact)))
            self.assertLessEqual(len(build(self.case, "differential-cost", compact)),
                                 len(build(self.case, "differential", compact)))

    def test_variants_decode_to_the_same_content(self):
        reference = unpack(build(self.case, "full", False))[0]
        sources = sum(len(self.case[group]) for group in ("studies", "amendments", "copies"))
        for name, message, compact in self.messages():
            doc, _ = unpack(message)
            self.assertEqual(doc["sources"], reference["sources"], name)
            restored = stable(doc)
            for key in ("terms", "rules", "amends", "copies", "joint"):
                self.assertEqual(restored[key], reference[key], (name, key))
            if compact:
                self.assertEqual(len(doc["ids"]), sources, name)
            else:
                self.assertNotIn("ids", doc, name)

    def test_every_rule_link_and_term(self):
        for name, message, _ in self.messages():
            restored = stable(unpack(message)[0])
            self.assertEqual(restored["terms"],
                             {k: row["term"] for k, row in self.case["studies"].items()}, name)
            self.assertEqual(restored["amends"],
                             {k: [row["amends"], row["cohort"]]
                              for k, row in self.case["amendments"].items()}, name)
            self.assertEqual(restored["copies"],
                             {k: row["copies"] for k, row in self.case["copies"].items()}, name)
            for key, row in self.case["studies"].items():
                self.assertEqual(restored["rules"][key], row["rule"], (name, key))
            for key, row in self.case["amendments"].items():
                parent = self.case["studies"][row["amends"]]["rule"]
                self.assertEqual(restored["rules"][key],
                                 [*parent[:2], row["hours"], parent[3]], (name, key))

    def test_removing_a_patch_changes_the_prediction(self):
        message = compress(self.case)
        doc = json.loads(message)
        self.assertEqual(doc["rules"]["B"], ["A", {"hours": 168}])
        target, control = episode("B", 96), episode("C", 96)
        self.assertEqual(Reader(message).answer(target), "yes")
        modified = wire({**doc, "rules": {**doc["rules"], "B": "A"}})
        self.assertEqual(Reader(modified).answer(target), "no")
        self.assertEqual(Reader(modified).answer(control), Reader(message).answer(control))


if __name__ == "__main__":
    unittest.main()

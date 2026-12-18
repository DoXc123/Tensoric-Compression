import unittest

from compressor import decode_rules, encode_rules, wire
from extended_trial import FIELDS, LAYOUTS, compact_rules, evaluate, generate, run, validate


class ExtendedTrialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules, cls.labels = generate(families=12, changes=4)
        cls.report = run(120, 12, 4)

    def test_every_layout_decodes_to_the_same_rules(self):
        local, names = compact_rules(self.rules)
        for compact, rules in ((False, self.rules), (True, local)):
            for layout in LAYOUTS:
                cost = layout.endswith("-cost")
                nodes = encode_rules(rules, layout[:-5] if cost else layout,
                                     fields=FIELDS, cost_aware=cost)
                decoded, _ = decode_rules(nodes, validate, fields=FIELDS)
                self.assertEqual(decoded, rules, (layout, compact))
            if compact:
                self.assertEqual(len(names), len(rules))

    def test_cost_aware_never_larger(self):
        rows = self.report["variants"]
        self.assertLessEqual(rows["exact-cost"]["total_bytes"], rows["exact"]["total_bytes"])
        self.assertLessEqual(rows["differential-cost"]["total_bytes"],
                             rows["differential"]["total_bytes"])

    def test_totals_reconcile_and_patches_are_attributed(self):
        rows = self.report["variants"]
        for name, row in rows.items():
            self.assertEqual(row["total_bytes"], row["rules_bytes"] + row["id_map_bytes"], name)
            if name == "full":
                self.assertEqual(row["saved_vs_full"], 0, name)
            elif name == "full-compact":
                self.assertLessEqual(row["saved_vs_full"], 0, name)
            else:
                self.assertGreater(row["saved_vs_full"], 0, name)
        groups = self.report["patch_groups"]
        self.assertTrue(groups)
        self.assertEqual(sum(group["patches"] for group in groups),
                         rows["differential-cost"]["nodes"].get("patch", 0))
        self.assertTrue(all(group["saved"] > 0 for group in groups))

    def test_evaluator_reads_each_field(self):
        base = ["return", "setback", 24, "<=", "all", "none", 1]
        episode = {"hour": 24, "notice": 0, "goal": False, "cohort": "regular"}
        self.assertEqual(evaluate(base, episode), "yes")
        self.assertEqual(evaluate([*base[:3], "<", *base[4:]], episode), "no")
        self.assertEqual(evaluate([*base[:4], "pilot", *base[5:]], episode), "unknown")
        self.assertEqual(evaluate([*base[:5], "goal", *base[6:]], {**episode, "goal": True}), "unknown")
        self.assertEqual(evaluate([*base[:6], 2], episode), "yes")
        self.assertEqual(evaluate(["goal"], {**episode, "goal": None}), "unknown")

    def test_patch_removal_can_change_the_prediction(self):
        rules, _ = generate(families=6, changes=4)
        with self.assertRaises(ValueError):
            encode_rules(rules, "differential-cost", fields=FIELDS, cost_aware=True)
        nodes = encode_rules(rules, "differential", fields=FIELDS, cost_aware=True)
        decoded, _ = decode_rules(nodes, validate, fields=FIELDS)
        key = next(k for k, node in nodes.items()
                   if len(node) == 2 and isinstance(node[0], str) and len(node[1]) >= 1)
        field = next(iter(nodes[key][1]))
        parent, edits = nodes[key]
        remaining = {k: v for k, v in edits.items() if k != field}
        broken = {**nodes, key: [parent, remaining] if remaining else parent}
        modified, _ = decode_rules(broken, validate, fields=FIELDS)
        points = [{"hour": hour, "notice": 0, "goal": False, "cohort": cohort}
                  for hour in range(0, 130) for cohort in ("regular", "pilot")]
        witness = next(point for point in points
                       if evaluate(decoded[key], point) != evaluate(modified[key], point))
        control = parent
        self.assertNotEqual(evaluate(decoded[key], witness), evaluate(modified[key], witness))
        self.assertEqual(evaluate(decoded[control], witness), evaluate(modified[control], witness))


if __name__ == "__main__":
    unittest.main()

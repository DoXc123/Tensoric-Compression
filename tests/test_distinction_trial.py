import json
from random import Random
import unittest

from compressor import encode_rules, patch, wire
from distinction_summary import paired_interval, pooled
from distinction_trial import (LAYOUTS, WIDTHS, answers, assess, decode, encode,
                               generate_studies, pack, trial)


class DistinctionTests(unittest.TestCase):
    def test_summary_preserves_matching_and_denominators(self):
        cases = [{"seed": 1, "budgets": [
            {"unit": "tokens", "fraction": .5, "cap": 10, "layout": layout,
             "paired": 2*n, "groups": 8, "exceptions": 4, "exceptions_kept": n,
             "false_equivalences": 0, "family_paired": [n, n]}
            for layout, n in (("mask", 1), ("shared", 2))]}]
        self.assertEqual(paired_interval(cases, repeats=100), (25, 25, 25))
        self.assertEqual(pooled(cases, "tokens", .5)["mask"]["paired"], 2)
        cases[0]["budgets"][0]["cap"] = 9
        with self.assertRaises(ValueError):
            paired_interval(cases)

    def test_wide_encoder_matches_exhaustive_search(self):
        for width in WIDTHS:
            rng = Random(23)
            fields = tuple(map(str, range(width)))
            rules = {}
            for i in range(24):
                rule = [0] + [rng.randrange(4) for _ in range(width - 1)]
                if i % 3:
                    rule = list(rules[next(reversed(rules))])
                    rule[1] = i % 2
                rules["row" * (i % 3) + str(i)] = rule
            nodes = encode_rules(rules, "differential", fields, cost_aware=True)
            earlier = {}
            for key, rule in rules.items():
                candidates = [rule] + [patch(k, v, rule, fields) for k, v in earlier.items()]
                self.assertEqual(nodes[key], min(candidates, key=lambda x: len(wire(x))))
                earlier[key] = rule

    def test_factors_change_independently(self):
        def generate(card=4, overlap=.9, rate=.4):
            return generate_studies(123, 4, 48, card, overlap, rate)

        studies = generate()
        self.assertEqual(studies, generate())
        for i, (a, b, base, pilot) in enumerate(studies):
            self.assertEqual([a, b, base], generate(rate=.05)[i][:3])
            self.assertEqual([a, b], generate(card=32)[i][:2])
            self.assertEqual(sum(x != y for x, y in zip(base, pilot)), 19)
            if i % 2 == 0:
                self.assertEqual(studies[i], generate(overlap=.25)[i])
                self.assertEqual(sum(x == y for x, y in zip(base, studies[i+1][2])), 42)

    def test_every_layout_recovers_all_witnesses_and_sources(self):
        for width in WIDTHS:
            studies = generate_studies(23, 3, width, 32, .9, .4)
            for layout in LAYOUTS:
                data = wire(encode(studies, 32, layout))
                measured = assess(studies, data)
                self.assertEqual(measured["paired"], 6 * (width - 1))
                self.assertEqual(measured["exceptions"], measured["exceptions_kept"])
                self.assertEqual(measured["false_equivalences"], 0)

    def test_omitted_amendment_never_inherits_a_base_deadline(self):
        studies = [["base", "pilot", [12, 12, 6, 6, 6, 6], [6, 18, 6, 6, 6, 6]]]
        doc = encode(studies, 4, "shared")
        data = pack(doc, len(wire(doc)) - 1, len, partial=True)
        result = decode(data)
        self.assertEqual(result["pilot"], ([6, None, 6, 6, 6, 6], ["base", "pilot"]))
        self.assertIsNone(answers(result, "base", "pilot", 1, 13))
        self.assertEqual(answers(result, "base", "pilot", 0, 7)[:2], (True, False))
        measured = assess(studies, data)
        self.assertEqual(measured["paired"], 5)
        self.assertEqual(measured["withheld_edits"], 1)
        self.assertEqual(measured["exceptions_kept"], 1)
        self.assertEqual(measured["false_equivalences"], 0)
        self.assertEqual(json.loads(wire(doc))["records"][0][3], [3, [1, 3]])

    def test_caps_and_priority_include_all_metadata(self):
        # A deterministic stand-in makes the suite independent of tiktoken's cache.
        def counter(data):
            return len(data) + data.count(b',')
        studies = generate_studies(23, 8, 12, 4, .9, .4)
        result = trial(studies, 4, counter)
        for row in result["budgets"]:
            unit = row["unit"]
            self.assertEqual(row["cap"], int(row["fraction"] * result["full"]["exact"][unit]))
            self.assertLessEqual(row[unit], row["cap"])
            self.assertEqual(sum(row["family_paired"]), row["paired"])
            self.assertEqual(row["false_equivalences"], 0)
            self.assertEqual(len(row["sha256"]), 64)
            if row["layout"] != "selective":
                self.assertEqual(row["withheld_edits"], 0)
                self.assertEqual(row["paired"], row["complete_studies"] * 11)
        with self.assertRaises(ValueError):
            pack(encode(studies, 4, "shared"), 1, len)


if __name__ == "__main__":
    unittest.main()

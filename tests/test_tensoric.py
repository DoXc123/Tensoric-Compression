import json
from pathlib import Path
import unittest

from tensoric import (CASES, FIELDS, POLICIES, conditional_entropy, decode,
                      encode, errors, fixture)


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class FoundationTests(unittest.TestCase):
    def test_round_trip(self):
        for case in CASES:
            for n in (8, 24, 128, 256, 504):
                for seed in range(6):
                    table = fixture(case, n, seed)
                    for policy in POLICIES:
                        with self.subTest(case=case, n=n, policy=policy, seed=seed):
                            self.assertEqual(decode(encode(table, policy)), table)

    def test_actual_payload_lengths(self):
        for case, counts in {
            "shared": [1558, 1558, 858, 858],
            "independent": [1558] * 4,
            "confounded": [1558, 1314, 858, 614],
        }.items():
            self.assertEqual([len(encode(fixture(case), p)) for p in POLICIES], counts)

    def test_rare_exceptions(self):
        table = fixture()
        early, _, week, *_ = table
        self.assertTrue(all(a <= b for a, b in zip(early, week)))
        late = {i for i in range(len(week)) if week[i] and not early[i]}
        self.assertEqual(late, {38, 39, 103, 143})
        lost = decode(encode(table), drop_residuals=True)
        self.assertEqual(errors(table, lost), 4)
        self.assertFalse(any(lost[2][i] for i in late))

    def test_conditional_entropy_does_not_identify_a_definition(self):
        early, goal, week, *_ = fixture()
        self.assertAlmostEqual(conditional_entropy(goal, early), 1)
        self.assertAlmostEqual(conditional_entropy(week, early), 0.100311, places=5)
        early, goal, *_ = fixture("confounded")
        self.assertEqual(conditional_entropy(goal, early), 0)
        self.assertNotEqual(FIELDS[0].predicate, FIELDS[4].predicate)
        self.assertEqual(FIELDS[0].label, FIELDS[4].label)

    def test_relation_sources_and_witnesses(self):
        sources = json.loads((EXAMPLES / "frames.json").read_text())["sources"]
        gold = json.loads((EXAMPLES / "relations.json").read_text())
        data = {f"{f.frame}.{f.label}": col for f, col in zip(FIELDS, fixture())}
        for pair in gold:
            for side in ("left", "right"):
                frame = pair[side].split(".")[0]
                self.assertIn(pair[side + "_quote"], sources[frame])
            left, right = data[pair["left"]], data[pair["right"]]
            pairs = set(zip(left, right))
            if pair["relation"] == "equivalent_in_scope":
                self.assertEqual(left, right)
                continue
            row = pair["witness_row"]
            self.assertNotEqual(left[row], right[row])
            if pair["relation"] == "left_implies_right":
                self.assertNotIn((1, 0), pairs)
                self.assertEqual((left[row], right[row]), (0, 1))
            else:
                self.assertEqual(pair["relation"], "distinct")
                self.assertEqual(len(pairs), 4)

    def test_malformed_streams(self):
        bits = encode(fixture())
        for bad in (bits[:-1], bits + "0", "0" * 16, bits[:16] + "1111", "x"):
            with self.assertRaises(ValueError):
                decode(bad)
        with self.assertRaises(ValueError):
            encode(((2,),) * 6)
        with self.assertRaises(ValueError):
            encode(fixture(), "unrecognized")


if __name__ == "__main__":
    unittest.main()

import unittest

from codebase.repaired_trial import compare, notation, shuffled


class RepairedTrial(unittest.TestCase):
    def test_a_win_needs_every_repeat(self):
        row = lambda n: {f"q{i}": i < n for i in range(4)}
        right = dict(engine={1: row(3), 2: row(3), 3: row(3)}, bm25={1: row(2), 2: row(2), 3: row(2)},
                     lookup={1: row(2), 2: row(3), 3: row(2)})
        out = compare(right)
        self.assertTrue(out["engine vs bm25"]["passes"])
        self.assertFalse(out["engine vs lookup"]["passes"])
        self.assertEqual((out["engine vs bm25"]["gained"], out["engine vs bm25"]["lost"]), (["q2"], []))
        del right["bm25"][3]
        self.assertFalse(compare(right)["engine vs bm25"]["passes"])

    def test_notation_is_forgiven_and_wrong_values_are_not(self):
        for truth, value in (("c", "'c'"), ("raises Error", "raises binascii.Error"), ("'http'", "http"), ("'a'", "'a'")):
            self.assertTrue(notation(truth, value), (truth, value))
        for truth, value in (("c", "'bc'"), ("raises Error", "raises ValueError"), ("'http'", "https"), ("'\"\"'", "''"),
                             ("True", "true"), ("2", "'2'"), ("'2'", "2"), ("['a']", "a")):
            self.assertFalse(notation(truth, value), (truth, value))

    def test_every_arm_gets_the_same_order(self):
        rows = [dict(id=i) for i in range(9)]
        self.assertEqual(shuffled(rows, 2), shuffled(rows, 2))
        self.assertNotEqual(shuffled(rows, 1), shuffled(rows, 2))
        self.assertCountEqual([r["id"] for r in shuffled(rows, 1)], range(9))


if __name__ == "__main__":
    unittest.main()

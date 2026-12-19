"""Offline regression cases for the matched-output width harness. No model calls."""
import unittest

from codebase import width
from codebase.savant import CallFailed
from tests.test_hybrid import SNAPSHOT


class Fake:
    """A cached call stand-in: records the cap it was given and honors it."""

    def __init__(self, cost, fail_at=None):
        self.cost, self.fail_at = cost, fail_at
        self.calls, self.used = [], {}

    def __call__(self, name, system, user, schema, max_tokens=None):
        self.calls.append((name, max_tokens))
        if self.fail_at == len(self.calls):
            raise CallFailed("boom")
        self.used[name] = min(self.cost, max_tokens) if max_tokens is not None else self.cost
        return {}

    def written(self, prefix):
        return self.used.get(prefix, 0)


class Allocate(unittest.TestCase):
    def test_splits_a_budget_exactly(self):
        self.assertEqual(sum(width.allocate([1, 1, 1], 10)), 10)
        self.assertEqual(width.allocate([1, 1, 1], 10), [4, 3, 3])
        self.assertEqual(width.allocate([3, 1], 8), [6, 2])
        self.assertEqual(width.allocate([], 5), [])
        self.assertEqual(width.allocate([0, 0], 5), [3, 2])
        self.assertEqual(width.allocate([1, 2, 3], 0), [0, 0, 0])
        with self.assertRaises(ValueError):
            width.allocate([1], -1)


class Capped(unittest.TestCase):
    def test_never_writes_more_than_the_budget(self):
        fake = Fake(30)
        capped = width.Capped(fake, 100, share=40)
        for i in range(4):
            capped(f"call{i}", "", "", {})
        self.assertEqual([cap for _, cap in fake.calls], [40, 40, 40, 10])
        self.assertEqual(capped.spent, 100)
        self.assertEqual(sum(fake.used.values()), 100)
        with self.assertRaises(CallFailed):
            capped("one-too-many", "", "", {})

    def test_a_failed_call_returns_its_reservation(self):
        capped = width.Capped(Fake(5, fail_at=1), 100, share=40)
        with self.assertRaises(CallFailed):
            capped("worst", "", "", {})
        self.assertEqual(capped.left, 100)
        self.assertEqual(capped.spent, 0)

    def test_an_explicit_cap_is_respected(self):
        fake = Fake(10)
        width.Capped(fake, 100, share=40)("x", "", "", {}, max_tokens=7)
        self.assertEqual(fake.calls[0][1], 7)

    def test_sender_caps_only_when_matched(self):
        fake = Fake(0)
        self.assertIs(width.sender(fake, None, 5), fake)
        capped = width.sender(fake, 100, 5)
        self.assertIsInstance(capped, width.Capped)
        self.assertEqual((capped.left, capped.share), (100, 20))


class Plan(unittest.TestCase):
    def test_every_arm_gets_the_same_budget_and_order(self):
        rows = width.plan(SNAPSHOT, total=90, repeats=2)
        for row in rows.values():
            self.assertEqual(row["output_total"], 90)
            self.assertEqual(sum(row["output_caps"]), 90)
            self.assertEqual(len(row["output_caps"]), row["calls"])
        self.assertEqual({size for _, size in rows}, {"200k", "1m", "full"})


class Numbers(unittest.TestCase):
    def test_normalize_counts_cross_window_pairs_per_written_token(self):
        connections = {"writer_shared": dict(across=2), "added_partial": dict(across=3)}
        self.assertEqual(width.normalize(connections, 10_000), dict(across=5, written=10_000, per_1k=0.5))
        self.assertIsNone(width.normalize({}, 0)["per_1k"])

    def test_summarize_rates_by_written_and_artifact_tokens(self):
        runs = {"r1-200k": dict(size="200k", receipt=dict(written=10_000, bytes=4_000),
                                reach=dict(shared=dict(across=2), distinct=dict(across=1),
                                           exceptions=dict(across=3)))}
        row = width.summarize(runs)["r1-200k"]
        self.assertEqual(row["across"], 6)
        self.assertEqual(row["artifact_tokens"], 1_000)  # four bytes each
        self.assertEqual(row["per_1k_written"], 0.6)
        self.assertEqual(row["per_1k_artifact"], 6.0)

    def test_summarize_takes_a_counter_and_marks_missing_units(self):
        runs = {"x": dict(size="full", receipt=dict(bytes=10), reach={})}
        row = width.summarize(runs, count=lambda b: b * 2)["x"]
        self.assertEqual(row["artifact_tokens"], 20)
        self.assertIsNone(row["per_1k_written"])
        self.assertEqual(row["per_1k_artifact"], 0.0)

    def test_six_paired_repeats_reach_p_0031(self):
        values = {"full": {r: 2 for r in range(6)}, "200k": {r: 1 for r in range(6)}}
        result = width.paired(values)["full - 200k"]
        self.assertEqual(result["repeats"], 6)
        self.assertEqual(result["larger_wins"], 6)
        self.assertEqual(result["p"], 0.0312)  # 2/64, the exact sign-flip value
        self.assertLess(result["p"], 0.05)


if __name__ == "__main__":
    unittest.main()

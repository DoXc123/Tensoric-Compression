"""Contract checks for the offline sweep, without a tokenizer download."""
from hashlib import sha256
from pathlib import Path
import json
import unittest

from competition.context_scale import (
    archive_rows, journal_rows, line, pairs, partition, restore, validate,
)
from compressor import wire

BASE = Path(__file__).resolve().parents[1] / "competition"


class ContextScaleTests(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads((BASE / "pilot.example.json").read_bytes())

    def test_numeric_widths_and_negative_controls(self):
        sweep, reserve = validate(self.plan)
        self.assertEqual(sweep["input_caps"],
                         [128000, 256000, 512000, 1000000, 2000000, 3200000])
        self.assertEqual(reserve, 32000)
        sweep["overflow_targets"] = [3000000]
        with self.assertRaises(ValueError):
            validate(self.plan)

    def test_packet_boundaries(self):
        self.assertEqual(partition([3, 7, 9, 1, 4], 10, .95), ([2, 4, 5], [10, 10, 4]))
        for bad in ([], [0], [11], [4, 7]):
            with self.assertRaises(ValueError):
                partition(bad, 10, .95)

    def test_preserve_every_distinction_and_source(self):
        for shared in (43, 12):
            rows = next(pairs(19, 48, shared, 3))
            self.assertEqual(sum(a == b for a, b in zip(rows[0][0], rows[1][0])), shared)
            raw = [journal_rows(i, *row) for i, row in enumerate(rows)]
            for codec in ("plain", "tensoric"):
                archive = list(archive_rows(rows, codec))
                self.assertEqual(restore(archive), [p[0] for p in raw] + [p[1] for p in raw])
                row = json.loads(archive[-1])
                row[-1].pop()
                archive[-1] = line(row)
                with self.assertRaises(ValueError):
                    restore(archive)

    def test_saved_local_schedule(self):
        report = json.loads((BASE / "context-preflight.json").read_bytes())
        sweep, reserve = validate(self.plan)
        self.assertEqual(report["manifest_sha256"], sha256(wire(self.plan)).hexdigest())
        self.assertEqual(report["model_calls"], 0)
        expected = [(t, s) for t in self.plan["pilot"]["target_unique_journal_tokens"]
                    for s in sweep["peer_shared_fields"]]
        self.assertEqual([(r["target"], r["shared_fields"]) for r in report["runs"]], expected)
        for row in report["runs"]:
            self.assertGreaterEqual(row["source_tokens"], row["target"])
            self.assertEqual(row["distinct_payloads"], 2 * row["services"])
            for cap in sweep["input_caps"]:
                arm = row["widths"][str(cap)]
                ends, used = arm["packet_ends"], arm["packet_tokens"]
                self.assertEqual(len(ends), len(used))
                self.assertEqual(sorted(set(ends)), ends)
                self.assertEqual(ends[-1], row["distinct_payloads"])
                self.assertEqual(sum(used), row["source_tokens"])
                self.assertLessEqual(max(used), cap-reserve)
                self.assertTrue(all(x >= (cap-reserve)*sweep["minimum_nonfinal_fill"]
                                    for x in used[:-1]))
                if row["target"] in sweep["overflow_targets"]:
                    self.assertTrue(arm["stressed"])
                    self.assertFalse(arm["raw_one_pass"])
                    self.assertGreater(arm["split_links"], 0)
            for entry in row["archives"].values():
                self.assertTrue(entry["round_trip"])
                self.assertEqual(entry["fits"], [cap for cap in sweep["input_caps"]
                                                 if entry["tokens"] + reserve <= cap])

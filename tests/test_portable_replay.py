"""Rescore the saved synthetic responses using the documented offline CLI."""
import json
from pathlib import Path
import subprocess
import sys
import unittest


def replay(script, *args):
    output = subprocess.check_output(
        [sys.executable, "-B", "-S", script, "--replay", "--dir", "examples/savant-replay", *args],
        cwd=Path(__file__).resolve().parents[1],
    )
    return json.loads(output)["trials"]


class PortableReplayTests(unittest.TestCase):
    def test_reader(self):
        rows = replay("savant_reader.py")
        self.assertEqual({row["arm"]: row["scores"]["all"] for row in rows}, {
            "full-direct": [34, 34], "differential-direct": [34, 34],
            "chain-direct": [29, 34], "chain-stepwise": [34, 34],
        })

    def test_extraction(self):
        rows = replay("savant_compressor.py")
        self.assertEqual(sum(row["verified_quotes"] for row in rows), 28)
        self.assertEqual(sum(row["evidence_bytes"] for row in rows), 7727)
        artifacts = [row["artifacts"]["differential"] for row in rows]
        self.assertEqual(sum(row["bytes"] for row in artifacts), 1499)
        self.assertEqual([sum(pair) for pair in zip(*(row["scores"]["all"] for row in artifacts))],
                         [44, 46])

    def test_label_guidance_completed_cases(self):
        rows = replay("savant_compressor.py", "--prompt", "label-guidance",
                      "--case", "relay", "--case", "orchard")
        self.assertEqual([r["artifacts"]["differential"]["scores"]["all"] for r in rows],
                         [[17, 17], [12, 12]])

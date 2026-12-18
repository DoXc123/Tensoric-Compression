import tempfile
import unittest
from pathlib import Path

from competition.semantic import prose_packets as pp


class ProsePacketTests(unittest.TestCase):
    def test_whole_papers_and_reserved_input(self):
        self.assertEqual((pp.PILOT_CAP, pp.LARGE_CAP), (70_000, 200_000))
        papers = [f"[{i:012x}] title\n[{i:012x}.000] " + "x" * 24_900 + "\n" for i in range(3)]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "papers.txt").write_text("".join(papers))
            pilot = pp.plan(root, pp.PILOT_CAP, len)
            large = pp.plan(root, pp.LARGE_CAP, len)
            self.assertEqual([r["documents"] for r in pilot["packets"]], [2, 1])
            self.assertEqual([r["documents"] for r in large["packets"]], [3])
            self.assertEqual(pilot["source_sha256"], large["source_sha256"])
            for report in (pilot, large):
                for packet in report["packets"]:
                    self.assertLessEqual(packet["source_tokens"] + report["carry_max"] +
                                         report["framing_reserve"], report["input_cap"])

    def test_oversized_and_invalid_locators(self):
        with self.assertRaisesRegex(ValueError, "Oversize"):
            list(pp.chunks(["abcdef"],len,5))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "papers.txt").write_text("[000000000001] title\n[000000000001.001] text")
            with self.assertRaisesRegex(ValueError, "paragraph IDs"):
                pp.plan(root, pp.PILOT_CAP, len)

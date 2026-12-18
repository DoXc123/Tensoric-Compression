"""Small public fixtures, no provider, tokenizer download or cached papers required."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import json

from competition.semantic import audit, prepare


class SemanticPilot(unittest.TestCase):
    def test_seed_and_frozen_source_inventory(self):
        lock = json.loads(prepare.LOCK.read_bytes())
        self.assertEqual(len(lock["documents"]), 42)
        self.assertEqual(len(set(lock["documents"].values())), 42)
        key = json.loads((prepare.HERE / "decisions.json").read_bytes())
        baseline = json.loads((prepare.HERE / "coverage.json").read_bytes())
        self.assertEqual({row["id"] for row in key["cases"]}, baseline["decisions"].keys())
        self.assertEqual(baseline["coverage_only"]["whole_120000"], 6)
        self.assertEqual(baseline["model_calls"], 0)

    def test_missing_one_of_two_required_sources_fails(self):
        required = [["a", "b"], ["c"]]
        self.assertTrue(audit.covered(required, {"a","c"}))
        self.assertTrue(audit.covered(required, {"b","c"}))
        self.assertFalse(audit.covered(required, {"a", "b"}))

    def test_question_independent_freeze_and_rank(self):
        doc = {"title":"Study", "id":"a", "spans":[
            {"id":"a.000", "section":["Abstract"], "text":"a general conclusion"},
            {"id":"a.001", "section":["Body"], "text":"a narrow exception"}]}
        frozen = audit.freeze([doc], len)
        self.assertNotIn(b"exception", frozen)
        rank = audit.ranker([doc])
        self.assertEqual(rank("exception")[0], "a.001")
        self.assertEqual(rank("conclusion")[0], "a.000")
        self.assertEqual(frozen, audit.freeze([doc], len))
        self.assertEqual(audit.freeze([doc], len, 1), b"")

    def test_unicode_span_roundtrip_and_tamper(self):
        xml = """<article xmlns:xlink="http://www.w3.org/1999/xlink">
        <front><article-meta>
        <article-id pub-id-type="doi">10.1371/journal.pone.0228969</article-id>
        <title-group><article-title>Effort</article-title></title-group>
        <pub-date pub-type="epub"><year>2020</year><month>2</month><day>13</day></pub-date>
        <permissions><license xlink:href="https://creativecommons.org/licenses/by/4.0/"/></permissions>
        <abstract><p>α and <italic>β</italic></p></abstract>
        </article-meta></front>
        <body><sec><title>Results</title><p>Other text.</p></sec></body></article>""".encode()
        with tempfile.TemporaryDirectory() as temp, patch.object(prepare, "CACHE", Path(temp)):
            root = Path(temp)
            (root / "A.xml").write_bytes(xml)
            lock = dict(seed=1, documents={"A":prepare.checksum(xml)})
            manifest = prepare.build(root, len, lock)
            doc, = audit.check_source(root, manifest)
            self.assertEqual(doc["spans"][1]["start"], len("α and β\n".encode()))
            public = json.loads((root / "input/papers.jsonl").read_bytes())
            self.assertEqual(public["sections"]["1"], ["Body","Results"])
            self.assertNotIn("candidate_topic", public)
            (root / "input/papers.jsonl").write_bytes(b"edited")
            with self.assertRaises(ValueError):
                audit.check_source(root, manifest)
            (root / "A.xml").write_bytes(xml + b"\n")
            with self.assertRaises(ValueError):
                prepare.build(root, len, lock)

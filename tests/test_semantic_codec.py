from copy import deepcopy
import json
from pathlib import Path
import unittest

import base_codec
from compressor import wire
from meter import measure
import semantic_codec as s

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
RAW = (EXAMPLES / "v03-semantic.json").read_bytes()
SNAPSHOT = json.loads((EXAMPLES / "v03-documents.json").read_bytes())
PILOT = {"cohort": "pilot"}
REGULAR = {"cohort": "regular"}


class Semantic(unittest.TestCase):
    def setUp(self):
        self.target = s.unpack(RAW, SNAPSHOT)
        self.records = {k: v for k, v in self.target.items() if k in s.SECTIONS}
        self.base = self.records["claims"]["a"]["body"]

    def test_vector_and_closed_reader(self):
        raw = s.compress(SNAPSHOT, self.records, iter([self.base]))
        self.assertEqual(raw, RAW)
        self.assertEqual(len(raw), 1071)
        self.assertEqual(list(measure(raw)["bytes_by_group"].values()), [25, 107, 0, 543, 11, 107, 278])
        reader = base_codec.reader(raw)
        lookup = reader.lookup
        self.assertIs(lookup(s.DEADLINE, PILOT, "A", hour=60)["value"], True)
        self.assertIs(lookup(s.DEADLINE, PILOT, "C", hour=60)["value"], False)
        self.assertEqual(lookup(s.DEADLINE, PILOT, "D")["status"], "unknown")
        self.assertEqual(lookup(s.DEADLINE, PILOT, "B")["status"], "out_of_scope")
        self.assertEqual(lookup(s.DEADLINE, PILOT, "absent")["status"], "missing")
        self.assertEqual(lookup(s.DEADLINE, {}, "A")["status"], "unknown")
        self.assertEqual(lookup(s.DEADLINE, REGULAR)["value"], 24)
        conflict = lookup(s.DEADLINE, PILOT)
        self.assertEqual(conflict["status"], "conflict")
        self.assertEqual(conflict["evidence"]["p"], [["A", 53, 103]])
        self.assertEqual(conflict["evidence"]["q"], [["C", 0, 50]])
        self.assertNotIn("@", conflict["sources"])

    def test_protected_deletion_flag_loss_and_budget(self):
        doc = json.loads(RAW)
        del doc["claims"]["p"]["exception"]
        with self.assertRaisesRegex(ValueError, "protected exception mismatch p"):
            s.verify(wire(doc), self.target)
        del doc["claims"]["p"], doc["evidence"]["p"], doc["conflicts"]
        self.assertRaisesRegex(ValueError, "protected", s.verify, wire(doc), self.target)
        self.assertRaisesRegex(ValueError, "infeasible", s.compress, SNAPSHOT,
                               self.records, [self.base], cap=len(RAW)-1)

    def test_replacement_does_not_vote_for_parent(self):
        for cid in ("a", "b"):
            self.records["claims"][cid]["body"]["scope"] = {}
        self.records["claims"]["p"]["replaces"] = "a"
        raw = s.compress(SNAPSHOT, self.records, [self.base])
        self.assertNotIn("base", json.loads(raw))
        r = s.Reader(raw)
        self.assertEqual(r.lookup(s.DEADLINE, REGULAR, "A")["value"], 24)
        ans = r.lookup(s.DEADLINE, PILOT, "A")
        self.assertEqual((ans["value"], ans["claims"], ans["effective"]), (72, ["a", "p"], ["p"]))
        self.records["claims"]["dup"] = deepcopy(self.records["claims"]["p"])
        self.records["evidence"]["dup"] = self.records["evidence"]["p"]
        self.assertRaisesRegex(ValueError, "competing", s.compress, SNAPSHOT, self.records)

    def test_lineage_and_typed_values(self):
        self.records["roots"] = {"B": "A"}
        self.assertNotIn("base", json.loads(s.compress(SNAPSHOT, self.records, [self.base])))
        self.assertRaisesRegex(ValueError, "support", s.compress, SNAPSHOT,
                               self.records, [self.base], force=True)
        del self.records["roots"]
        for cid, val in [("a", True), ("b", 1)]:
            self.records["claims"][cid]["body"].update(key="flag", value=val)
        raw = s.compress(SNAPSHOT, self.records, [self.base])
        self.assertNotIn("base", json.loads(raw))
        self.assertEqual(s.Reader(raw).lookup("flag", REGULAR)["status"], "conflict")

    def test_invalid_claims_provenance_and_spans(self):
        self.assertRaisesRegex(ValueError, "archive", s.unpack, RAW, {"documents": {}})
        for path, value in [(("claims", "p", "replaces"), "a"), (("claims", "q", "body"), "@x"),
                            (("claims", "u", "exception"), 1), (("evidence", "p"), [["B", 0, 1]]),
                            (("support", "@"), {"claims": ["a", "b", "q"]}),
                            (("evidence", "p"), [["A", 0, 104]]), (("roots",), {"A":"B","B":"A"}),
                            (("conflicts",), [{"left":"a","right":"b","scope":{}}])]:
            doc = json.loads(RAW)
            parent = doc
            for key in path[:-1]:
                parent = parent[key]
            parent[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                s.unpack(wire(doc), SNAPSHOT)
        snapshot = deepcopy(SNAPSHOT)
        snapshot["documents"]["A"] = "é" + snapshot["documents"]["A"]
        self.records["evidence"]["a"] = [["A", 1, 2]]
        self.assertRaises(ValueError, s.compress, snapshot, self.records)

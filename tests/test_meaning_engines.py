from copy import deepcopy
import unittest

import capacity_trial as capacity
from compressor import wire
import factors
import grounding
from meaning_trial import control
import planted
import semantic_codec as codec
import transport


class Caps(unittest.TestCase):
    def setUp(self):
        self.entries = [(str(i), "x" * (3990 + i)) for i in range(10)]
        self.sizes = [len(capacity.block(e)) for e in self.entries]

    def test_exactly_one_pass_equal_total_generation(self):
        # Character counter is a test double. The offline trial uses o200k_base.
        small, big = [capacity.arm(self.entries, self.sizes, c, len, 4000, 1000)
                      for c in (12300, 50000)]
        self.assertEqual((small["reads"], big["reads"]), (5, 1))
        self.assertEqual(small["source_hash"], big["source_hash"])
        for arm in (small, big):
            rows = arm["packets"]
            self.assertEqual(sum(r["output_limit"] for r in rows), 1000)
            self.assertEqual([i for r in rows for i in range(r["start"], r["end"])], list(range(10)))
            for row in rows:
                self.assertLessEqual(row["source_tokens"] + 4000 + row["output_limit"], arm["cap"])

    def test_oversize_duplicates_and_mismeasurement(self):
        for entries, sizes, cap in ((self.entries, self.sizes, 5100),
                                    (self.entries[:1]*10, self.sizes, 50000),
                                    (self.entries, [s-1 for s in self.sizes], 50000)):
            with self.assertRaises(ValueError):
                capacity.arm(entries, sizes, cap, len, 4000, 1000)


class Meaning(unittest.TestCase):
    def setUp(self):
        self.docs = planted.generate(1)["documents"]
        self.snapshot = {"documents": self.docs}
        self.records = grounding.records_from_text(self.docs)

    def test_same_number_changed_meaning_rejected_without_links(self):
        # Remove unrelated structure. A structurally valid substitute must still
        # fail independent source comparison even if its own body decodes cleanly.
        one_doc = next(k for k, text in self.docs.items()
                       if 'means that' in text and 'reprint' not in text)
        docs = {one_doc: self.docs[one_doc]}
        records = grounding.records_from_text(docs)
        key = next(iter(records["claims"]))
        c = records["claims"][key]
        fields, _ = transport.unpack(c["body"])
        for change in (["other event", *fields[1:]], [fields[0], "other clock", *fields[2:]],
                       [*fields[:2], "days", fields[3]], [*fields[:3], "<"]):
            trial = deepcopy(records)
            trial["claims"][key]["body"]["key"] = transport.predicate(*change)
            raw = codec.compress({"documents": docs}, trial)
            with self.assertRaisesRegex(ValueError, "source projection"):
                grounding.verify_source(raw, docs)

    def test_mutated_scope_and_swapped_factor_rejected(self):
        for changed in ("scope", "order"):
            trial = deepcopy(self.records)
            if changed == "order":
                args = next(iter(trial["factors"].values()))["args"]
                args[0], args[1] = args[1], args[0]
            else:
                claim = next(c for c in trial["claims"].values() if c.get("exception"))
                claim["body"]["scope"] = {}
            with self.assertRaises(ValueError):
                raw = codec.compress(self.snapshot, trial)
                grounding.verify_source(raw, self.docs)

    def test_typed_lookup_and_untrusted_maps(self):
        doc = codec.Reader(codec.compress(self.snapshot, self.records))
        for mid, edge in self.records["maps"].items():
            if edge["kind"] not in ("left_implies_right", "right_implies_left"):
                continue
            self.assertEqual(doc.translate([mid], False, {})["status"], "unknown")
            self.assertEqual(doc.translate([mid], False, {"cohort": "other"})["status"], "out_of_scope")
            left, right = [self.records["claims"][edge[k]]["body"] for k in ("from", "to")]
            witness = transport.compare(left, right)[2]
            self.assertNotEqual(witness["left"], witness["right"])
            cell = {"cohort": edge["scope"]["cohort"][0]}
            src = self.records["claims"][edge["from"]]["source"]
            self.assertEqual(doc.lookup(left["key"], cell, src, hour=witness["tick"])["value"],
                             witness["left"])
            ans = doc.translate([mid], edge["kind"] == "left_implies_right", cell)
            self.assertEqual(ans["status"], "answered")
            edge["image"] = [[False, [False]], [True, [True]]]
            with self.assertRaisesRegex(ValueError, "transport"):
                codec.compress(self.snapshot, self.records)
            break
        else:
            self.fail("no directional map exercised")

    def test_unsupported_alignment_and_boundaries(self):
        body = {"key": transport.predicate("event", "clock"), "value": 24}
        for event, clock, edge, kind in (("else", "clock", "<=", "distinct"),
                                         ("event", "start", "<=", "unresolved"),
                                         ("event", "clock", "<", "right_implies_left")):
            other = dict(body, key=transport.predicate(event, clock, edge=edge))
            self.assertEqual(transport.compare(body, other)[0], kind)

    def test_cycle_controls_and_partial_branch(self):
        swap = [[False, [True]], [True, [False]]]
        identity = [[False, [False]], [True, [True]]]
        values = [False, True]
        good = transport.cycle([swap, swap], values, [(False, True)])
        self.assertEqual((good["exact"], good["failed_anchors"]), (1, []))
        bad = transport.cycle([swap, swap], values, [(False, False)])
        self.assertEqual((bad["exact"], bad["failed_anchors"]), (1, [False]))
        collapse = [[False, [True]], [True, [True]]]
        self.assertEqual(transport.cycle([collapse, identity], values)["lost_pairs"], [[False, True]])
        result = transport.follow([[[True, [True, False]]], [[True, [False]]]], True)
        self.assertEqual(result, ([False], True))

    def test_join_and_budget(self):
        a = dict(args=["x","y"], rows=[[True,1],[False,0]])
        b = dict(args=["y","z"], rows=[[1,"yes"],[0,"no"]])
        self.assertEqual(factors.project([a,b], "z", {"x":True}), ("answered", ["yes"]))
        self.assertEqual(factors.project([a,b], "z", {"x":1}), ("conflict", []))
        self.assertEqual(factors.project([a,b], "z", {"x":True}, limit=1), ("unknown", []))
        self.assertEqual(factors.project([a,b], "z", {})[0], "unknown")
        factor = next(iter(self.records["factors"].values()))
        factor["rows"].append(factor["rows"][0])
        self.assertRaises(ValueError, codec.compress, self.snapshot, self.records)

    def test_protected_ambiguity_and_inherited_text(self):
        result = control(30)
        self.assertEqual((result["protected"], result["ambiguous_label"]), (3, 2))
        self.assertEqual(grounding.conflicting_text(dict(definition="48-hour deadline", hours=168)), [48])
        self.assertEqual(grounding.conflicting_text(dict(definition="within 24 hours", hours=24)), [])

    def test_empty_extraction_counted_as_missing(self):
        report = grounding.coverage(self.docs, {})
        self.assertEqual(report["covered"], 0)
        self.assertEqual(len(report["gaps"]), 46)

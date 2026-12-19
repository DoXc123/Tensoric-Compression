from copy import deepcopy
from itertools import combinations
import json
from math import log2
from pathlib import Path
import unittest

import base_codec as b
import compressor as v2
from compressor import wire
from integrated_cases import questions, score
from meter import measure, canonical

FIXTURES = Path(__file__).resolve().parents[1] / "examples"
CASE = json.loads((FIXTURES / "integrated.json").read_bytes())
A = CASE["studies"]["A"]["rule"]
MOSAIC = ["return", "notice", 168, "<"]


class Meter(unittest.TestCase):
    def test_partition_every_layout_and_compaction(self):
        case = deepcopy(CASE)
        case["studies"]["A"]["term"] = '«α»\n"🦊'
        frozen = wire(case)
        for layout in v2.LAYOUTS:
            for compact in (True, False):
                raw = v2.compress(case, layout, compact=compact)
                result = measure(raw, tokenizer="codepoints", count_tokens=len)
                self.assertEqual(sum(result["bytes_by_group"].values()), len(raw))
                self.assertEqual(result["tokens"], len(raw.decode()))
                self.assertGreater(result["bytes"], result["tokens"])
        self.assertEqual(wire(case), frozen)

    def test_kt_one_stream_and_terminator(self):
        raw = wire({"terms": {"a": "x"}, "v": "0.3"})
        data = [*raw, 256]
        expected = sum(log2((2*i + 257) / (2*data[:i].count(c) + 1)) for i, c in enumerate(data))
        self.assertAlmostEqual(measure(raw)["kt_bits"], expected)
        self.assertIsNone(measure(raw)["tokens"])
        with self.assertRaises(ValueError):
            measure(raw, tokenizer="missing")

    def test_bad_wire(self):
        for raw in (b'{"v":"0.3","v":"0.3"}', b'{"a":{"b":1,"b":1}}', b'{"v": NaN}',
                    b'{"v":Infinity}', b'{"v":1} ', b'{"v":"\\udfff"}', b'{"other":4}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                measure(raw)


class Bases(unittest.TestCase):
    def test_parent_cost_uses_serialized_bytes(self):
        self.assertEqual(b.route({"🦊": A, "ab": A, "z": A}, {})["z"], "ab")

    def test_forced_worked_vector_and_pricing(self):
        raw = b.compress(CASE, [A], force=True)
        self.assertEqual(len(raw), 522)
        self.assertEqual(canonical(raw)["support"]["@"], ["3b", "1b", "39", "33"])
        self.assertEqual(b.joint_witnesses(canonical(raw)["support"]["@"]), 2)
        self.assertEqual(list(measure(raw)["bytes_by_group"].values()), [25, 42, 0, 138, 38, 0, 279])
        best = b.compress(CASE, [A, MOSAIC])
        self.assertEqual(best, (FIXTURES / "differential.json").read_bytes().replace(b"0.2", b"0.3"))
        self.assertEqual(len(best), 467)
        self.assertEqual(json.loads(best)["rules"]["E"], "A")
        self.assertRaisesRegex(ValueError, "infeasible", b.compress, CASE, [A], cap=466)

    def test_independent_oracle_and_empty_joint_support(self):
        for compact in (False, True):
            raw = b.compress(CASE, [MOSAIC], force=True, compact=compact)
            self.assertEqual(b.joint_witnesses(canonical(raw)["support"]["@"]), 0)
            for msg in (raw, b.compress(CASE, [A], compact=compact), v2.compress(CASE)):
                reader = b.reader(msg)
                self.assertEqual(score(reader.answer, questions())["all"], [1635, 1635])
                self.assertEqual(reader.answer(dict(type="definition", id="B", cohort="pilot"))[-1],
                                 ["B", "R"])
                self.assertIsNone(reader.answer(dict(type="definition", id="@", cohort="regular")))

    def test_retention_rebuilds_masks_and_amendments(self):
        raw = b.compress(CASE, [A], keep=set("ABD"), compact=True, force=True)
        self.assertEqual(canonical(raw)["support"]["@"], ["7", "7", "5", "3"])
        self.assertEqual(canonical(raw)["ids"], list("ABDKR"))
        self.assertNotIn("base", canonical(b.compress(CASE, [A], keep={"C"})))
        self.assertEqual(canonical(b.compress(CASE, [A], keep=set(), compact=True))["ids"], [])

    def test_malformed_routes_support_and_authority(self):
        doc = canonical(b.compress(CASE, [A], force=True))
        for path, value in [(("rules", "A"), "B"), (("rules", "B"), "missing"),
                            (("rules", "R"), "F"), (("rules", "R"), "C"),
                            (("rules", "A"), ["@", {"event": "goal"}]),
                            (("rules", "A"), ["@", {"hours": True}]),
                            (("base", "@"), "A"), (("copies", "A"), "B"),
                            (("copies", "K"), "@"), (("support", "@"), ["01"] * 4),
                            (("joint", "X"), [0, 1, True, 0]), (("amends", "R"), ["C", "pilot"])]:
            changed = deepcopy(doc)
            changed[path[0]][path[1]] = value
            with self.subTest(path=path, value=value), self.assertRaises(ValueError):
                b.reader(wire(changed))
        for ids in (["x"], list("BACDEFKR"), list("AABCDEFK"), [], None):
            with self.assertRaises(ValueError):
                b.reader(wire(dict(doc, ids=ids)))

    def test_tie_prefers_no_base_and_savings_match_enumeration(self):
        def make_case(n):
            return dict(studies={str(i).zfill(18): dict(term="t", text="x", rule=A)
                                 for i in range(n)}, copies={}, amendments={}, archives={})
        self.assertEqual(len(b.compress(make_case(4))), len(b.compress(make_case(4), [A], force=True)))
        self.assertNotIn("base", canonical(b.compress(make_case(4), [A])))
        case = make_case(16)
        case["studies"]["@"] = dict(term="g", text="g", rule=["goal"])
        proposals = [A, ["goal"]]
        forced = [b.compress(case, group, force=True) for i in range(3)
                  for group in combinations(proposals, i)]
        best = b.compress(case, proposals)
        self.assertEqual(best, min(forced, key=len))
        self.assertLess(len(best), len(forced[0]))
        self.assertEqual(set(canonical(best)["base"]), {"@0"})

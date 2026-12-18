"""Offline acceptance tests for the semantic discovery experiment."""
import json
from pathlib import Path
import tempfile
import unittest

from competition.semantic import experiment as ex
from competition.semantic import register as reg
from compressor import wire

COUNTER = len


def make_corpus(root, sizes=(3, 3, 3)):
    root = Path(root)
    (root / "input").mkdir(parents=True)
    papers, spans = [], []
    for n, size in enumerate(sizes):
        name = "ABC"[n]
        doc = f"doc{name}"
        paragraphs = [f"{name} paragraph {i} shared text" for i in range(size)]
        papers.append({"id": doc, "title": f"Paper {name}", "sections": {},
                       "paragraphs": paragraphs})
        spans.append({"id": doc, "title": f"Paper {name}", "cites": [],
                      "spans": [{"id": f"{doc}.{i:03d}", "section": ["Body"], "start": i,
                                 "end": i + 1, "text": text}
                                for i, text in enumerate(paragraphs)]})
    lines = b"".join(wire(p) + b"\n" for p in papers)
    span_lines = b"".join(wire(s) + b"\n" for s in spans)
    (root / "input/papers.jsonl").write_bytes(lines)
    (root / "spans.jsonl").write_bytes(span_lines)
    (root / "abstracts-16k.jsonl").write_bytes(b"abstracts\n")
    manifest = {"input_sha256": ex.checksum(lines), "spans_sha256": ex.checksum(span_lines),
                "serialized_tokens": 30,
                "documents": {name: {"id": f"doc{name}", "serialized_tokens": 10}
                              for name in "ABC"}}
    (root / "manifest.json").write_bytes(wire(manifest))
    return ex.corpus(root)


def questions(**overrides):
    group = {"id": "G1", "family": "family-one", "exhaustive": False,
             "question": {"base": "Does A overlap?", "twin": "Does A convert?",
                          "control": "Is A an instrument?"},
             "acceptable": {"base": ["supported"], "twin": ["unresolved"],
                            "control": ["supported"]},
             "required": {"base": [["A.0"]], "twin": [["A.0"]], "control": [["A.1"]]},
             "alternatives": {}}
    group.update(overrides)
    return {"schema": ex.reg.QUESTION_SCHEMA, "groups": [group]}


class SemanticExperiment(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = make_corpus(self.root / "corpus")

    def tearDown(self):
        self.temp.cleanup()

    def test_question_and_label_changes_leave_material_unchanged(self):
        first = ex.build_plan(self.data, ex.resolve_refs(questions(), self.data), COUNTER)
        changed = questions(question={"base": "A totally different hidden wording?",
                                      "twin": "Another hidden wording?",
                                      "control": "Third hidden wording?"})
        second = ex.build_plan(self.data, ex.resolve_refs(changed, self.data), COUNTER)
        self.assertEqual(first["builders"]["narrow"]["packets"],
                         second["builders"]["narrow"]["packets"])
        self.assertEqual(first["builder_prompt_sha256"], second["builder_prompt_sha256"])
        self.assertNotEqual(first["questions_sha256"], second["questions_sha256"])
        fixture = ex.build_fixture(self.data, COUNTER)
        again = ex.build_fixture(self.data, COUNTER)
        self.assertEqual(fixture["register_sha256"], again["register_sha256"])

    def test_both_widths_cover_every_source(self):
        plan = ex.build_plan(self.data, ex.resolve_refs(questions(), self.data), COUNTER)
        narrow = plan["builders"]["narrow"]["packets"]
        covered = {p for packet in narrow for p in packet["papers"]}
        self.assertEqual(covered, {p["id"] for p in self.data["papers"]})
        self.assertTrue(all(p["prompt_tokens"] <= ex.NARROW_CAP for p in narrow))
        self.assertLessEqual(plan["builders"]["wide"]["max_input_tokens"], ex.WIDE_CAP)
        split = ex.packetize(self.data["papers"], COUNTER, target=100)
        self.assertGreater(len(split), 1)
        self.assertEqual({p for packet in split for p in packet["papers"]},
                         {p["id"] for p in self.data["papers"]})

    def test_output_allowance_never_overruns(self):
        for calls in (1, 2, 5, 12):
            rows = ex.output_allowance(calls)
            self.assertEqual(len(rows), calls)
            self.assertLessEqual(sum(rows), ex.AGGREGATE_OUTPUT)
            self.assertTrue(all(0 < r <= ex.PER_CALL_OUTPUT for r in rows))

    def test_malformed_register_and_false_citations_rejected(self):
        spans = self.data["spans"]
        with self.assertRaises(reg.RegisterError):
            reg.validate({"schema": reg.SCHEMA, "claims": "nope", "edges": []}, spans)
        claim = {"id": "c1", "document": "docA", "instrument": "i", "version": "v",
                 "facet": "f", "population": "p", "context": "c", "direction": "positive",
                 "qualification": "q", "paragraphs": [99]}
        with self.assertRaises(reg.RegisterError):
            reg.validate({"schema": reg.SCHEMA, "claims": [claim], "edges": []}, spans)
        claim["paragraphs"] = [0]
        claim["quote"] = "text that is not there"
        with self.assertRaises(reg.RegisterError):
            reg.validate({"schema": reg.SCHEMA, "claims": [claim], "edges": []}, spans)

    def test_disagreement_and_unknown_survive_both_codecs(self):
        register = {"schema": reg.SCHEMA, "claims": [
            {"id": "c1", "document": "docA", "instrument": "i", "version": "v",
             "facet": "f", "population": "p", "context": "c", "direction": "mixed",
             "qualification": "unresolved: translation not validated", "paragraphs": [0]},
            {"id": "c2", "document": "docB", "instrument": "i", "version": "v2",
             "facet": "f", "population": "p2", "context": "c", "direction": "negative",
             "qualification": "contradicted by a later edition", "paragraphs": [1]}],
            "edges": [{"id": "e1", "from": "c1", "to": "c2", "relation": "contradiction",
                       "direction": "negative", "scope": "only this population",
                       "limitation": "different edition", "evidence_from": [0],
                       "evidence_to": [1]}]}
        resolved = reg.validate(register, self.data["spans"])
        for layout in ("plain", "tensoric"):
            row = reg.measure(register, resolved, COUNTER, 10_000, layout)
            self.assertEqual(row["claims"], 2)
            self.assertEqual(row["edges"], 1)
            self.assertIn("contradicted by a later edition", row["data"])
            self.assertIn("mixed", row["data"])

    def test_budget_drops_claims_and_incomplete_edges(self):
        register = {"schema": reg.SCHEMA, "claims": [
            {"id": f"c{n}", "document": "docA", "instrument": "i", "version": "v",
             "facet": "f", "population": "p", "context": "c", "direction": "positive",
             "qualification": "q", "paragraphs": [0]} for n in range(4)],
            "edges": [{"id": "e1", "from": "c0", "to": "c3", "relation": "alias",
                       "direction": "positive", "scope": "s", "limitation": "l",
                       "evidence_from": [0], "evidence_to": [0]}]}
        resolved = reg.validate(register, self.data["spans"])
        full = reg.measure(register, resolved, COUNTER, 10_000, "plain")
        small = reg.measure(register, resolved, COUNTER, full["tokens"] // 2, "plain")
        self.assertLess(small["claims"], full["claims"])
        self.assertEqual(small["edges"], 0)

    def test_scoring_keeps_justified_unknown_and_flags_false_equivalence(self):
        group = ex.resolve_refs(questions(), self.data)["groups"][0]
        good = {"base": {"verdict": "supported", "citations": ["docA.000"]},
                "twin": {"verdict": "unresolved", "citations": ["docA.000"]},
                "control": {"verdict": "supported", "citations": ["docA.001"]}}
        scored = reg.score_group(group, good, self.data["spans"])
        self.assertTrue(scored["passed"])
        bad = json.loads(json.dumps(good))
        bad["twin"]["verdict"] = "supported"
        self.assertFalse(reg.score_group(group, bad, self.data["spans"])["passed"])
        fabricated = json.loads(json.dumps(good))
        fabricated["base"]["citations"] = ["docA.999"]
        self.assertFalse(reg.score_group(group, fabricated, self.data["spans"])["passed"])

    def test_cross_packet_case_and_nearby_control(self):
        links = {"a": ["b", "c"], "b": ["c"]}
        row = ex.cross_links(links, {"a": 0, "b": 0, "c": 1})
        self.assertEqual(row["links"], 2)
        self.assertEqual(row["example_packets"], [0, 1])
        self.assertIsNotNone(row["nearby_same_packet_control"])
        self.assertEqual(row["nearby_same_packet_control"], ["a", "b"])

    def test_verify_detects_a_tampered_saved_measurement(self):
        questions_path = self.root / "questions.json"
        questions_path.write_bytes(wire(questions()))
        out = self.root / "out"
        ex.build(out, self.data["root"], questions_path, COUNTER)
        self.assertEqual(ex.verify(out, self.data["root"], questions_path, COUNTER), [])
        fixture = json.loads((out / "fixture.json").read_bytes())
        fixture["measurements"]["plain"]["16000"]["tokens"] += 1
        (out / "fixture.json").write_bytes(wire(fixture))
        self.assertTrue(ex.verify(out, self.data["root"], questions_path, COUNTER))


if __name__ == "__main__":
    unittest.main()

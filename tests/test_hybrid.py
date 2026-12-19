"""Regression cases for question-blind discovery and bounded evidence expansion."""
import json
import unittest

import engine
from codebase import bm25, corpus, discovery, hybrid, trial


SNAPSHOT = {
    "alpha": b'def fold(text):\n    """Normalize strings."""\n    return text.lower()\n',
    "beta": b'def clean(text):\n    """Normalize strings."""\n    return text.casefold()\n',
    "copy": b'def fold(text):\n    """Normalize strings."""\n    return text.lower()\n',
    "more": 'def echo(text):\n    """Keep café text."""\n    return text\n'.encode(),
}


def witness(calls):
    values = []
    for key, args in calls:
        value = engine.frames.literals(args)[0][0]
        if not isinstance(value, str):
            values.append(["e", "TypeError"])
        elif key == "beta:clean":
            values.append(["v", repr(value.casefold())])
        elif key == "more:echo":
            values.append(["v", repr(value)])
        else:
            values.append(["v", repr(value.lower())])
    return values


def artifact():
    records = corpus.extract(SNAPSHOT)
    group = dict(meaning="Normalize strings.", calls=["'A'", "'B'", "'ß'"],
                 members=[dict(f="alpha:fold", form="", x=True, d="lowercase", call="")])
    knowledge, _ = engine.accept(records, [dict(groups=[group], links=[])], witness)
    return engine.compress(SNAPSHOT, records, knowledge)[0]


class Hybrid(unittest.TestCase):
    def test_discovery_uses_observations_and_preserves_a_counterexample(self):
        reader = engine.Reader(artifact())
        raw, report = discovery.discover(reader, SNAPSHOT, witness, rounds=1)
        self.assertEqual(report["pairs"], [["alpha:fold", "beta:clean", "partial"]])
        self.assertEqual(reader.knowledge["links"], [])
        result = engine.Reader(raw).compare("alpha:fold", "beta:clean")
        self.assertIn(["'ß'", "'ß'", ["v", "'ß'"], ["v", "'ss'"]], result["diff"])
        self.assertFalse(discovery.informative([["'a'", ["v", "'a'"]], ["'b'", ["v", "'b'"]]]))
        self.assertFalse(discovery.informative([["1", ["v", "0"]], ["2", ["v", "0"]]]))

    def test_extra_probes_can_refute_apparent_agreement(self):
        link = dict(left="alpha:fold", right="beta:clean", status="agrees", searched=2,
                    same=[["'A'", ["v", "'a'"]], ["'B'", ["v", "'b'"]]], diff=[])
        partner = dict(left="alpha:fold", right="more:echo", same=[], diff=[["'ß'", ["v", "x"], ["v", "y"]]])
        discovery.challenge([link, partner], witness)
        self.assertEqual(link["status"], "partial")
        self.assertEqual(link["diff"][0][0], "'ß'")

    def test_hybrid_expands_a_named_function_and_respects_utf8_budget(self):
        raw, _ = discovery.discover(engine.Reader(artifact()), SNAPSHOT, witness, rounds=1)
        search = hybrid.Retrieval(SNAPSHOT, raw)
        questions = ["How does alpha.fold work?", "alpha:fold('ß')"]
        text, report = search.retrieve(questions, 4096)
        self.assertEqual(report["pairs"], [("alpha:fold", "beta:clean")])
        self.assertIn("counterexamples", text)
        self.assertIn("proposed_difference", text)
        self.assertEqual(text.count("def fold(text)"), 2)  # alpha and its verbatim copy
        self.assertEqual(text.count("def clean(text)"), 1)
        for budget in (0, 60, 110, 512, 4096):
            for mode in ("bm25", "definitions", "hybrid"):
                packet, info = search.retrieve(questions, budget, mode)
                self.assertEqual(info["bytes"], len(packet.encode()))
                self.assertLessEqual(info["bytes"], budget)
        self.assertEqual(search.retrieve(questions, 4096, "bm25")[0],
                         trial.retrieve(SNAPSHOT, [dict(question=q) for q in questions], 4096))

    def test_adjacent_passages_cover_whole_spans_and_exclude_duplicates(self):
        index = bm25.Passages(SNAPSHOT, size=1)
        queries = ["echo café text return"]
        text, spans = index.select(queries, 4096)
        q = dict(functions=["more:echo"], changed=True, kind="single")
        records = corpus.extract(SNAPSHOT)
        self.assertIn("café", text)
        self.assertEqual(hybrid.coverage(records, spans, [q])["changed"], 1)
        text, spans = index.select(queries, 4096, [hybrid.span(records, "more:echo")])
        self.assertNotIn("café", text)
        self.assertEqual(hybrid.coverage(records, spans, [q])["changed"], 0)

    def test_grading_data_cannot_influence_retrieval(self):
        search = hybrid.Retrieval(SNAPSHOT, artifact())
        q = dict(id="q1", question="What does alpha.fold('A') return?", kind="single",
                 functions=["alpha:fold"], changed=False, answer="'a'", original="'a'")
        found = hybrid.benchmark(search, [q], 1024)
        other = hybrid.benchmark(search, [dict(q, functions=["beta:clean"], answer="wrong", changed=True)], 1024)
        for mode, info in found.items():
            self.assertEqual(info["context_sha256"], other[mode]["context_sha256"])
            self.assertNotIn("scores", info)
        scores = hybrid.benchmark(search, [q], 1024, lambda *args: {"q1": dict(value="'a'", source="context")}, witness)
        self.assertEqual(scores["hybrid"]["scores"]["all"], "1/1")

    def test_stale_evidence_is_rejected_before_probing_or_retrieving(self):
        raw = artifact()
        stale = dict(SNAPSHOT, alpha=b"changed")
        with self.assertRaisesRegex(ValueError, "corpus differ"):
            hybrid.Retrieval(stale, raw)
        with self.assertRaisesRegex(ValueError, "corpus differ"):
            discovery.discover(engine.Reader(raw), stale, self.fail)

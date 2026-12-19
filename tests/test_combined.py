"""Small offline regression cases for the cached writers and fresh reader protocol."""
from copy import deepcopy
from collections import Counter
import unittest
from unittest.mock import patch

import engine
from codebase import combined, discovery, hybrid, reader_trial, trial
from tests.test_hybrid import SNAPSHOT, artifact, witness


class Combined(unittest.TestCase):
    def test_prepare_preserves_ambiguous_names_and_original_calls(self):
        records = {"a:b": {}, "a.b:c": {}, "a:b.c": {}, "b:c": {}}
        row = dict(groups=[dict(members=[dict(f="a.b()"), dict(f="a.b.c")],
                                calls=["[[4, 9], 7]", "'no'", "[unsafe()]", "[]"])],
                   links=[dict(left="a:b", right="b.c", calls=["[1]", "1"])], joints=[dict(f="a.b")])
        changes = Counter()
        combined.prepare(row, records, changes)
        self.assertEqual(row["groups"][0]["calls"], ["[[4, 9], 7]", "'no'", "[unsafe()]", "[]", "[4, 9], 7"])
        self.assertEqual(row["groups"][0]["members"], [dict(f="a:b"), dict(f="a.b.c")])
        self.assertEqual(row["links"][0], dict(left="a:b", right="b:c", calls=["[1]", "1"]))
        self.assertEqual(row["joints"][0]["f"], "a:b")
        self.assertEqual(changes, {"resolved": 3, "unresolved": 1, "extra_inputs": 1})

    def test_pooled_counterexamples_and_cross_window_counts(self):
        seed = artifact()
        extension, _ = discovery.discover(engine.Reader(seed), SNAPSHOT, witness, rounds=1)
        reader = engine.Reader(extension)
        link = reader.knowledge["links"][0]
        link.update(status="agrees", diff=[])
        optimistic = engine.compress(SNAPSHOT, reader.records, reader.knowledge)[0]
        windows = {s: {k: i if s == "200k" else 0 for i, k in enumerate(SNAPSHOT)} for s in trial.SIZES}
        artifacts = {(s, 0): seed for s in trial.SIZES}
        artifacts.update({(s, combined.DEPTH): optimistic if s == "full" else extension for s in trial.SIZES})
        data = combined.connect(artifacts, windows)
        for width, row in data.items():
            self.assertEqual(row["added_partial"]["across"], 1)
            self.assertEqual(row["added_shared"]["total"], 0)

    def test_reader_cannot_use_reference_or_another_tasks_candidates(self):
        seed = artifact()
        raw, _ = discovery.discover(engine.Reader(seed), SNAPSHOT, witness, rounds=1)
        search = hybrid.Retrieval(SNAPSHOT, raw)
        with patch.object(reader_trial, "TASKS", [("alpha:fold", "beta:clean", ["'A'", "'ß'"])]):
            tasks = reader_trial.make_tasks(witness)
        self.assertEqual(tasks[0]["kind"], "first")
        text, rows = reader_trial.prepare(search, tasks, False, len, expand=False)
        self.assertNotIn("beta:clean", text)
        self.assertFalse(rows[0]["choices"])
        reader_trial.grade(tasks, rows, witness)
        self.assertEqual(rows[0]["valid"], [])
        altered = deepcopy(tasks)
        altered[0]["reference"] = "unused-secret"
        text, rows = reader_trial.prepare(search, altered, True, len, expand=False)
        self.assertNotIn("unused-secret", text)
        self.assertIn("beta:clean", text)
        self.assertNotIn("copy:fold", text)
        reader_trial.grade(tasks, rows, witness)
        self.assertEqual(rows[0]["valid"], ["beta:clean"])
        with patch.object(reader_trial, "TOKENS", 4):
            text, rows = reader_trial.prepare(search, tasks, True, len)
        self.assertLessEqual(rows[0]["tokens"], 4)
        self.assertNotIn("beta:clean", text)

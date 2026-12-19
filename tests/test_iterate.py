"""Small deterministic exercise of the discovery, stopping and transfer boundaries."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import engine
from codebase import discovery, hybrid, iterate, transfer
from tests.test_hybrid import SNAPSHOT, artifact, witness


def count(text):
    return len(text.encode())


count.name = "test-bytes"


class Iteration(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.source = artifact()

    def run_loop(self, train=witness, validate=witness, **options):
        with redirect_stdout(StringIO()):
            return iterate.iterate(self.source, SNAPSHOT, train, validate, count, self.folder,
                                   neighbors=1, **options)

    def test_roundtrip_feedback_exhaustion_and_no_repeated_pairs(self):
        trained, held = set(), set()

        def trace(calls, log):
            log.update((f, iterate.signature(a)) for f, a in calls)
            return witness(calls)

        state = self.run_loop(lambda calls: trace(calls, trained), lambda calls: trace(calls, held))
        self.assertEqual(state["stop"], "exhausted")
        self.assertTrue(held)
        self.assertFalse(held & trained)
        self.assertEqual(len(state["attempted"]), sum(r["pairs"] for r in state["history"]))
        first, second = state["history"][:2]
        self.assertEqual(first["added"], 1)
        self.assertEqual(second["added"], 1)
        reader = engine.Reader((self.folder / second["artifact"]).read_bytes())
        self.assertEqual(reader.compare("beta:clean", "copy:fold")["value"], "partial")
        self.assertEqual(reader.compare("alpha:fold", "beta:clean")["value"], "partial")
        self.assertEqual(second["delta_tokens"], second["tokens"] - first["tokens"])
        self.assertEqual(second["bits_per_added_token"], second["validation"]["gain_bits"] / second["delta_tokens"])
        self.assertEqual(state["history"][-1]["bits_per_added_token"], None)
        self.assertFalse(any("Z7" in a for key in reader.records for a in reader.observations(key)))

    def test_resume_after_interrupt_and_reject_policy_or_artifact_changes(self):
        original = discovery.discover
        def interrupt(reader, *args, **kwargs):
            if reader.knowledge["links"]:
                raise RuntimeError("interrupt")
            return original(reader, *args, **kwargs)

        with patch.object(discovery, "discover", side_effect=interrupt):
            with self.assertRaisesRegex(RuntimeError, "interrupt"):
                self.run_loop(rounds=2)
        saved = json.loads((self.folder / "state.json").read_bytes())
        self.assertEqual(len(saved["history"]), 1)
        self.assertIsNone(saved["stop"])
        result = self.run_loop(rounds=2)
        self.assertEqual(result["stop"], "round_limit")
        self.assertEqual(result["history"][0], saved["history"][0])
        self.assertEqual(self.run_loop(self.fail, self.fail, rounds=2)["history"], result["history"])
        with self.assertRaisesRegex(ValueError, "policy"):
            self.run_loop(rounds=3)
        (self.folder / result["artifact"]).write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "checkpoint"):
            self.run_loop(rounds=2)

    def test_patience_and_unknowns(self):
        state = self.run_loop(threshold=1., patience=2)
        self.assertEqual((state["stop"], len(state["history"])), ("low_gain", 2))
        with tempfile.TemporaryDirectory() as folder:
            self.folder = Path(folder)
            unseen = self.run_loop(validate=lambda calls: [["?", "unavailable"]] * len(calls),
                                   threshold=1., patience=1, rounds=2)
            self.assertEqual(unseen["stop"], "round_limit")
            self.assertEqual(unseen["low_rounds"], 0)

    def test_disproved_prediction_costs_bits(self):
        link = dict(left="l", right="r", same=[["'A'", []], ["'B'", []]], diff=[])
        excluded = {("r", iterate.signature('"AZ7"'))}
        report, calls = iterate.probe_links([link], lambda calls: [["v", f] for f, a in calls], excluded)
        self.assertNotIn(("r", "'AZ7'"), calls)
        self.assertLess(report["gain_bits"], 0)
        self.assertEqual(report["missed_differences"], 3)
        report, _ = iterate.probe_links([link], lambda calls: [["e", "TypeError"]] * len(calls), excluded)
        self.assertEqual(report["scored"], 0)

    def test_transfer_separate_from_discovery_and_reference_blind(self):
        state = self.run_loop(rounds=2)
        result = transfer.run(self.folder, SNAPSHOT, witness, count, 4096)
        self.assertEqual(len(result["questions"]), 1)
        task = result["questions"][0]
        self.assertEqual(task["references"], ["beta:clean"])
        self.assertFalse(set(map(iterate.signature, task["args"])) & {a for f, a in state["reserved"]})
        for mode, row in result["results"].items():
            self.assertLessEqual(row["bytes"], 4096)
            if mode in ("bm25", "definitions", "function_bm25", "guided"):
                self.assertEqual(row["correct"], 0)  # Only the verbatim copy matched the query.
            else:
                self.assertEqual(row["correct"], 1)
                self.assertEqual(row["packets"][0]["answer"], "beta:clean")
        search = hybrid.Retrieval(SNAPSHOT, self.source)
        altered = [dict(task, references=["more:echo"])]
        self.assertEqual(transfer.evaluate(search, altered, "hybrid", 4096, witness, count),
                         result["results"]["hybrid"])
        self.assertEqual(transfer.evaluate(search, altered, "bm25", 0, witness, count)["correct"], 0)
        target = [["v", "1"], ["v", "2"]]
        self.assertEqual(transfer.relation(target, [target[0], ["e", "TypeError"]]), "first")
        self.assertIsNone(transfer.relation(target, [target[0], ["?", "unknown"]]))

    def test_replication_excludes_every_first_pass_input(self):
        seed = engine.Reader(self.source)
        first, _ = transfer.tasks(seed, SNAPSHOT, witness, set())
        used = {iterate.signature(a) for row in first for a in row["args"]}
        second, _ = transfer.tasks(seed, SNAPSHOT, witness, used, replication=True)
        self.assertTrue(second)
        self.assertFalse(used & {iterate.signature(a) for row in second for a in row["args"]})
        search = hybrid.Retrieval(SNAPSHOT, self.source)
        text, info = transfer.lexical_packet(search, "beta.clean('x')", 10, set(seed.records), guided=True)
        self.assertLessEqual(len(text.encode()), 10)
        self.assertEqual(info["spans"], [])

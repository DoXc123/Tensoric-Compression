import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from compressor import encode_rules, patch as rule_patch, wire
from large_context import deadline_checks, lookup, prepare, payload
from savant_archive import build_plan
from savant_compressor import load_json
from window_trial import run


class WindowTrialTests(unittest.TestCase):
    def test_shortest_parent_and_insertion_order_match_exhaustive_search(self):
        rules = {}
        for prefix in ("long-reference-", "λ", "a", "b"):
            for hour in (24, 48, 96):
                for edge in ("<", "<="):
                    rules[f"{prefix}{hour}{edge}"] = ["return", "notice", hour, edge]
        for layout in ("exact", "differential"):
            expected = {}
            for key, rule in rules.items():
                options = [rule_patch(parent, rules[parent], rule) for parent in expected
                           if layout == "differential" or rules[parent] == rule]
                if not options or layout == "differential":
                    options.append(rule)
                expected[key] = min(options, key=lambda node: len(wire(node)))
            self.assertEqual(encode_rules(rules, layout), expected)

    def test_reader_arms_share_questions_and_exclude_answers(self):
        inputs, questions, checks, result = prepare(3)
        self.assertEqual(len(checks), 36)
        self.assertEqual(result["records"], 54)
        for arm in ("raw", "differential"):
            body = payload(inputs[arm], questions)
            self.assertEqual(body["messages"][1]["content"].split("\nQuestions\n")[1],
                             wire(questions).decode())
            self.assertNotIn("expected", str(body))
            self.assertNotIn("development-", str(body))

    def test_lookup_preserves_amendments_and_controls(self):
        inputs, questions, checks, _ = prepare(10)
        reduced = lookup(inputs, questions)
        records = load_json(reduced["raw"])
        targets, expected = deadline_checks(questions, checks)
        self.assertEqual(len(targets), 6)
        for key, study in targets.items():
            original, pilot, bulletin = expected[key][2]
            self.assertIn(f"hour {original} ", records[study])
            self.assertIn(f"{study} with {pilot} hours", records[bulletin])
        for arm in reduced:
            self.assertLess(len(reduced[arm]), len(inputs[arm]))

    def test_registry_resolves_cross_window_amendments_and_replays(self):
        spec = build_plan()["development"]
        records = {key: card["required_clause"] for key, card in spec["cards"].items()}

        def completion(body, *_):
            part = load_json(body["messages"][1]["content"])
            claims = {key: {**spec["truth"][key], "quote": text} for key, text in part.items()}
            return {"content": wire(claims).decode(), "finish_reason": "stop",
                    "model": body["model"], "usage": None, "seconds": 1}

        with TemporaryDirectory() as work:
            root = Path(work)
            args = argparse.Namespace(corpus=root / "input.json", reference=root / "key.json",
                                      allowance=20000, windows=[1, 2], replay=False, timeout=1,
                                      cache=root / "cache", out=root / "results")
            args.corpus.write_bytes(wire({"development": records}))
            args.reference.write_bytes(wire({"claims": spec["truth"], "families": spec["families"]}))
            with patch("savant_reader.send_live", side_effect=completion) as send:
                report = run(args)
                args.replay = True
                self.assertEqual(run(args), report)
                self.assertEqual(send.call_count, 3)
            single, split = report["arms"].values()
            self.assertGreater(split["correct_amendments"]["across"][1], 0)
            self.assertEqual(single["artifacts"], split["artifacts"])
            self.assertEqual(split["artifacts"]["differential"]["checks_correct"], 396)
            for arm in (single, split):
                self.assertEqual(sum(r["generation_cap"] for r in arm["requests"]), 20000)

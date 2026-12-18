from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from compressor import compress, wire
from savant_archive import author, build_plan, check_prose, prepare, requests, score
from savant_compressor import load_corpus, load_json, validate


class SavantArchiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = build_plan()

    def test_splits_and_questions_are_separate_from_author_requests(self):
        development, heldout = (self.plan[split] for split in ("development", "heldout"))
        self.assertEqual(len(development["families"]), 6)
        self.assertEqual(len(heldout["families"]), 24)
        self.assertFalse(development["cards"].keys() & heldout["cards"].keys())
        requested = set()
        for _, cards, body in requests(heldout, "heldout"):
            self.assertEqual(load_json(body["messages"][1]["content"]), cards)
            self.assertEqual(len(cards), 54)
            self.assertFalse(requested & cards.keys())
            requested.update(cards)
        self.assertEqual(requested, heldout["cards"].keys())

    def test_authored_corpus_requires_every_batch_and_reuses_compressor_contract(self):
        spec = self.plan["development"]

        def finish(body, *_):
            cards = load_json(body["messages"][1]["content"])
            prose = {source: f'A facilitator logged the session. {card["required_clause"]}'
                     for source, card in cards.items()}
            return {"content": wire(prose).decode(), "finish_reason": "stop",
                    "model": body["model"], "usage": None, "seconds": 0}

        with TemporaryDirectory() as work:
            path = Path(work)
            batches, report = prepare(path, spec, "development")
            with patch("savant_archive.record_for", side_effect=[finish(batches[0][2], None), TimeoutError]):
                with self.assertRaises(TimeoutError):
                    author(path, "development", spec, batches, report, False, 10)
            self.assertFalse((path / "corpus").exists())

            with patch("savant_archive.record_for", side_effect=finish):
                author(path, "development", spec, batches, {"batches": []}, False, 10)
            corpus, = (path / "corpus").glob("*.json")
            records = load_corpus(corpus)["development"]
            self.assertEqual(records.keys(), spec["cards"].keys())
            claims = {source: {**truth, "quote": spec["cards"][source]["required_clause"]}
                      for source, truth in spec["truth"].items()}
            case, _, unresolved = validate(records, claims)
            self.assertEqual(unresolved, {})
            measured = score(compress(case), spec["families"])
            self.assertEqual(measured["paired_correct"], 36)
            for bulletin in case["amendments"].values():
                bulletin["hours"] += 1
                break
            self.assertLess(score(compress(case), spec["families"])["paired_correct"], 36)

    def test_missing_or_changed_scoring_clause_is_rejected(self):
        cards = {"P": {"required_clause": "Use the pilot schedule."}}
        for records in ({}, {"P": "Use the regular schedule."}, {"P": "Use the pilot schedule."}):
            with self.subTest(records=records), self.assertRaises(ValueError):
                check_prose(cards, records)

    def test_only_truncated_batches_use_the_larger_retry_allowance(self):
        spec = self.plan["development"]
        with TemporaryDirectory() as work:
            path = Path(work)
            batches, report = prepare(path, spec, "development")
            replies = [{"content": "", "finish_reason": "length",
                        "model": "fixture", "usage": None, "seconds": 1}]
            for _, cards, _ in batches:
                prose = {key: "Study activity. " + card["required_clause"] for key, card in cards.items()}
                replies.append({**replies[0], "content": wire(prose).decode(), "finish_reason": "stop"})
            with patch("savant_archive.record_for", side_effect=replies) as send:
                author(path, "development", spec, batches, report, True, 10, 16384)
            self.assertEqual([call.args[0]["max_tokens"] for call in send.call_args_list],
                             [8192, 16384, 8192])
            self.assertEqual([row["finish_reason"] for row in report["batches"]], ["length", "stop", "stop"])

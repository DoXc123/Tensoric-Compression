from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from savant_reader import main, prepare, request_completion, trial


class SavantReaderTests(unittest.TestCase):
    def test_matched_chain_arms_share_artifacts_and_questions(self):
        direct, checks, _, metrics = prepare("chain", False)
        stepwise, stepwise_checks, resolved, stepwise_metrics = prepare("chain", True)
        self.assertEqual(direct["messages"][1], stepwise["messages"][1])
        self.assertEqual(checks, stepwise_checks)
        self.assertEqual(metrics, stepwise_metrics)
        self.assertTrue(all(case["max_links"] == 6 for case in metrics.values()))
        self.assertNotIn("response_format", direct)
        self.assertNotIn("response_format", stepwise)
        self.assertNotIn('"resolved"', direct["messages"][0]["content"])
        self.assertIn('"resolved"', stepwise["messages"][0]["content"])
        self.assertEqual(resolved["kiln_S7_pilot"]["sources"], ["S7"])
        self.assertEqual(resolved["kiln_S5_pilot"]["sources"], ["S5", "V"])

    def test_replay_preserves_scores_and_does_not_send_another_request(self):
        _, checks, resolved, _ = prepare("chain", True)
        answers = {q: expected for q, (_, _, expected) in checks.items()}
        del answers["kiln_01"]
        answers["relay_17"] = False  # A boolean is not a binary integer answer.
        completion = {"content": json.dumps({"answers": answers, "resolved": resolved}),
                      "model": "fixture", "usage": {"total_tokens": 1}, "seconds": 0.1,
                      "finish_reason": "stop"}
        with TemporaryDirectory() as directory:
            path = Path(directory)
            with patch("savant_reader.complete", return_value=completion) as send:
                live = trial("chain-stepwise", path, "live")
                replay = trial("chain-stepwise", path, "replay")
                cached = trial("chain-stepwise", path, "live")
                send.assert_called_once()
            self.assertEqual(len(list(path.iterdir())), 1)
        self.assertEqual(live, replay)
        self.assertEqual(live, cached)
        self.assertEqual(live["scores"]["all"], [32, 34])
        self.assertTrue(live["errors"]["kiln_01"]["missing"])
        self.assertEqual(live["resolved"]["scores"]["all"], [18, 18])

    def test_deadline_includes_a_stalled_connection(self):
        release = Event()
        with patch("savant_reader.complete", side_effect=lambda *a, **k: release.wait()):
            try:
                with self.assertRaises(TimeoutError):
                    request_completion({}, timeout=0.01)
            finally:
                release.set()

    def test_live_reports_rate_limit_and_stops_before_the_next_request(self):
        stdout, stderr = StringIO(), StringIO()
        failure = HTTPError("https://api.subq.ai", 429, "Too Many Requests", None, None)
        with TemporaryDirectory() as directory:
            argv = ["savant_reader.py", "--live", "--dir", directory]
            with patch("sys.argv", argv), redirect_stdout(stdout), redirect_stderr(stderr):
                with patch("savant_reader.complete", side_effect=failure) as send:
                    self.assertEqual(main(), 1)
                    send.assert_called_once()
        self.assertIn("Sending one Savant request", stderr.getvalue())
        self.assertIn("429", stderr.getvalue())
        self.assertEqual(len(json.loads(stdout.getvalue())["trials"]), 1)

    def test_streamed_answer_waits_for_done_and_retains_usage(self):
        body, checks, _, _ = prepare("full", False)
        content = json.dumps({"answers": {q: expected for q, (_, _, expected) in checks.items()}})
        chunks = [
            {"choices": [{"delta": {"reasoning": "not part of the structured answer"}}]},
            {"choices": [{"delta": {"content": content[:100]}}]},
            {"choices": [{"delta": {"content": content[100:]}, "finish_reason": "stop"}]},
            {"choices": [], "usage": {"total_tokens": 123}},
        ]
        events = b"".join(b"data: " + json.dumps(chunk).encode() + b"\n\n" for chunk in chunks)

        def send(req, timeout):
            self.assertEqual(req.get_header("Accept"), "text/event-stream")
            self.assertEqual(json.loads(req.data), body)
            return BytesIO(events + b"data: [DONE]\n\n")

        stderr = StringIO()
        with patch("pilot.key", return_value="fixture"), redirect_stderr(stderr):
            with TemporaryDirectory() as directory:
                with patch("pilot.request.urlopen", side_effect=send):
                    result = trial("full-direct", Path(directory), "live", timeout=5)
                self.assertEqual(result["scores"]["all"], [34, 34])
                self.assertEqual(result["usage"], {"total_tokens": 123})
                self.assertIn("Received first data from Savant", stderr.getvalue())
                self.assertIn("Savant started reasoning", stderr.getvalue())
                self.assertIn("Savant started returning answer text", stderr.getvalue())
            with patch("pilot.request.urlopen", return_value=BytesIO(events)):
                with self.assertRaisesRegex(ValueError, "before the stream completed"):
                    request_completion(body, timeout=5)

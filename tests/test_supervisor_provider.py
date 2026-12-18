"""E2 acceptance: provider replay, retries, truncation and restart safety."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from supervisor.contracts import canonical_bytes, digest
from supervisor.provider import (
    AttemptLedger, MalformedResponse, MODEL, ProviderClient, RateLimit,
    RateLimited, TransportFailure, TruncatedResponse, UncertainAttempt,
    backoff, chat_body, load_prompt,
)

BODY = chat_body("system prompt", '{"source": "text"}')


def success(content='{"ok": true}', usage="default", finish="stop", model=MODEL):
    if usage == "default":
        usage = {"prompt_tokens": 10, "completion_tokens": 2}
    return {"content": content, "finish_reason": finish,
            "usage": usage, "model": model, "seconds": 0.5}


class Scripted:
    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def __call__(self, body):
        self.calls.append(body)
        if not self.outcomes:
            raise AssertionError("transport called more often than scripted")
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class Forbidden:
    def __init__(self):
        self.calls = 0

    def __call__(self, body):
        self.calls += 1
        raise AssertionError("transport must not be called")


def client(ledger, transport, **options):
    return ProviderClient(AttemptLedger(ledger), transport, **options)


class ReplayTests(unittest.TestCase):
    def test_success_is_dispatched_once_and_replayed_after_restart(self):
        with TemporaryDirectory() as directory:
            transport = Scripted(success())
            first = client(directory, transport).complete(BODY)
            self.assertFalse(first["replayed"])
            self.assertEqual(len(transport.calls), 1)

            forbidden = Forbidden()
            again = client(directory, forbidden).complete(BODY)
            self.assertTrue(again["replayed"])
            self.assertEqual(again["request_sha256"], first["request_sha256"])
            self.assertEqual(forbidden.calls, 0)

    def test_request_hash_ignores_key_order(self):
        reordered = {"max_tokens": BODY["max_tokens"], "model": BODY["model"],
                     "messages": BODY["messages"], "stream": BODY["stream"],
                     "stream_options": BODY["stream_options"],
                     "reasoning_effort": BODY["reasoning_effort"]}
        self.assertEqual(digest(BODY), digest(reordered))
        with TemporaryDirectory() as directory:
            client(directory, Scripted(success())).complete(BODY)
            self.assertTrue(client(directory, Forbidden()).complete(reordered)["replayed"])

    def test_ledger_is_canonical(self):
        with TemporaryDirectory() as directory:
            client(directory, Scripted(success())).complete(BODY)
            path = AttemptLedger(directory).path(digest(BODY))
            data = path.read_bytes()
            record = json.loads(data)
            self.assertEqual(canonical_bytes(record), data)
            self.assertEqual(record["request_sha256"], digest(BODY))
            self.assertEqual(record["state"], "settled")


class ResponseShapeTests(unittest.TestCase):
    def test_missing_usage_is_recorded_without_a_retry(self):
        with TemporaryDirectory() as directory:
            transport = Scripted(success(usage=None))
            response = client(directory, transport).complete(BODY)
            self.assertTrue(response["usage_missing"])
            self.assertIsNone(response["usage"])
            self.assertEqual(len(transport.calls), 1)

    def test_model_mismatch_is_visible(self):
        with TemporaryDirectory() as directory:
            response = client(directory, Scripted(success(model="other"))).complete(BODY)
            self.assertEqual(response["requested_model"], MODEL)
            self.assertEqual(response["model"], "other")
            self.assertFalse(response["model_matches"])

    def test_malformed_json_preserves_the_raw_content(self):
        with TemporaryDirectory() as directory:
            transport = Scripted(success(content="not json"))
            with self.assertRaises(MalformedResponse) as caught:
                client(directory, transport).complete_json(BODY)
            self.assertEqual(caught.exception.response["content"], "not json")
            self.assertEqual(len(transport.calls), 1)
            self.assertEqual(AttemptLedger(directory).read(digest(BODY))["state"], "settled")

    def test_empty_content_is_malformed(self):
        with TemporaryDirectory() as directory:
            with self.assertRaises(MalformedResponse):
                client(directory, Scripted(success(content=" "))).complete_json(BODY)

    def test_truncation_is_kept_and_never_replaced(self):
        with TemporaryDirectory() as directory:
            transport = Scripted(success(content='{"partial":', finish="length"))
            with self.assertRaises(TruncatedResponse) as caught:
                client(directory, transport).complete_json(BODY)
            self.assertEqual(caught.exception.response["finish_reason"], "length")
            self.assertEqual(caught.exception.response["content"], '{"partial":')
            # The saved truncated attempt is replayed, not silently regenerated.
            with self.assertRaises(TruncatedResponse):
                client(directory, Forbidden()).complete_json(BODY)


class RetryTests(unittest.TestCase):
    def test_confirmed_429_retries_the_same_request(self):
        with TemporaryDirectory() as directory:
            transport = Scripted(RateLimit("busy"), RateLimit("busy"), success())
            delays = []
            response = client(directory, transport, sleep=delays.append).complete(BODY)
            self.assertEqual(len(transport.calls), 3)
            self.assertTrue(all(call == BODY for call in transport.calls))
            self.assertEqual(response["attempt"], 3)
            self.assertEqual(delays, [backoff(1), backoff(2)])
            record = AttemptLedger(directory).read(digest(BODY))
            self.assertEqual(record["state"], "settled")
            self.assertEqual([row["outcome"] for row in record["attempts"]],
                             ["released", "released", "settled"])

    def test_exhausted_429_is_not_retried_on_a_later_client(self):
        with TemporaryDirectory() as directory:
            transport = Scripted(RateLimit(), RateLimit(), RateLimit())
            with self.assertRaises(RateLimited):
                client(directory, transport, sleep=lambda _: None).complete(BODY)
            self.assertEqual(len(transport.calls), 3)
            self.assertEqual(AttemptLedger(directory).read(digest(BODY))["state"], "released")
            forbidden = Forbidden()
            with self.assertRaises(RateLimited):
                client(directory, forbidden).complete(BODY)
            self.assertEqual(forbidden.calls, 0)

    def test_backoff_is_bounded(self):
        self.assertEqual([backoff(n) for n in (1, 2, 3, 4, 5)], [2, 4, 8, 16, 30])


class RestartTests(unittest.TestCase):
    def test_transport_loss_becomes_uncertain_not_resent(self):
        with TemporaryDirectory() as directory:
            transport = Scripted(TransportFailure("connection reset"))
            with self.assertRaises(TransportFailure):
                client(directory, transport).complete(BODY)
            record = AttemptLedger(directory).read(digest(BODY))
            self.assertEqual(record["state"], "uncertain")
            self.assertEqual(record["attempts"][-1]["outcome"], "uncertain")

            forbidden = Forbidden()
            with self.assertRaises(UncertainAttempt):
                client(directory, forbidden).complete(BODY)
            self.assertEqual(forbidden.calls, 0)

    def test_a_reservation_cannot_be_doubly_dispatched(self):
        with TemporaryDirectory() as directory:
            ledger = AttemptLedger(directory)
            ledger.reserve(digest(BODY), 1)
            with self.assertRaises(UncertainAttempt):
                ledger.reserve(digest(BODY), 1)
            with self.assertRaises(UncertainAttempt):
                client(directory, Forbidden()).complete(BODY)


class PromptTests(unittest.TestCase):
    def test_frozen_prompts_state_the_required_duties(self):
        builder = load_prompt("builder")
        self.assertIn("stable source ID", builder)
        self.assertIn("coverage gaps", builder)
        self.assertIn("linking both names", builder)
        reviewer = load_prompt("reviewer")
        self.assertIn("attempted change from a verified effect", reviewer)
        self.assertIn("return unknown", reviewer)

    def test_invalid_prompt_names_are_rejected(self):
        for name in ("../builder", "Builder", "", "builder.md"):
            with self.assertRaises(ValueError):
                load_prompt(name)
        with self.assertRaises(FileNotFoundError):
            load_prompt("missing")

    def test_chat_body_is_a_complete_request(self):
        self.assertEqual(BODY["model"], MODEL)
        self.assertEqual([m["role"] for m in BODY["messages"]], ["system", "user"])
        self.assertTrue(BODY["stream"])
        self.assertEqual(BODY["stream_options"], {"include_usage": True})


if __name__ == "__main__":
    unittest.main()

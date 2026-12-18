"""CONTEXT-SWEEP requirements: six widths, measured caps and overflow preparation."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from supervisor.builders import (
    ENDPOINTS, ClaimLedger, OversizedEvent, SavantExtractor, build_report,
    extract_ledger, measured_packets, measured_sizes, resolve_ledger,
    sources_for,
)
from supervisor.contracts import event_id
from supervisor.journal import Journal
from supervisor.packing import pack, prepare_overflow, unpack
from supervisor.provider import (
    CONTEXT_LIMITS, AttemptLedger, ContextOverflow, ProviderClient,
    approximate_counter, chat_body, context_allowances, measure_request,
    request_tokens, tiktoken_counter,
)
from supervisor.reader import expand, reader_tokens, review

FIXTURES = Path(__file__).resolve().parent / "fixtures/supervisor"
RUN, PROJECT = "run-18", "divergence-eye"
PRODUCTION = {"environment": "production", "path": "release/table.null.json"}
PREVIEW = {"environment": "preview", "path": "release/table.null.json"}


def owner_events():
    rows = json.loads((FIXTURES / "history-18-owner.json").read_bytes())
    return [{"source_id": "eye-owner-log", "seq": row["seq"], "kind": "decision",
             "actor": "owner", "session_id": "owner-history-18",
             "observed_at": "2026-12-16T00:00:00Z", "payload": row["text"]}
            for row in rows]


def frozen(events):
    journal = Journal(RUN, PROJECT)
    journal.ingest_many(events)
    return journal, journal.freeze()


def fact(fid, value, subject="service.x", predicate="limit_ms", scope=None,
         authority="owner", resolution="active", status="asserted",
         effective_from=1, evidence=("owner:1",), exceptions=(), aliases=()):
    return {"id": fid, "subject": subject, "predicate": predicate, "value": value,
            "scope": dict(scope or PRODUCTION), "authority": authority,
            "kind": "decision", "status": status, "resolution": resolution,
            "effective_from": effective_from, "supersedes": [],
            "exceptions": list(exceptions), "aliases": list(aliases),
            "checks": [], "evidence": list(evidence)}


def sample_facts(count=12):
    return [fact(f"f{index:02d}", 1000 + index, effective_from=index + 1,
                 evidence=(f"owner:{index + 1}",)) for index in range(count)]


def success(content, model="subq-savant-1.4", usage="default"):
    return {"content": content, "finish_reason": "stop",
            "usage": ({"prompt_tokens": 10, "completion_tokens": 5}
                      if usage == "default" else usage),
            "model": model, "seconds": 0.1}


class ScriptedTransport:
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


class ScriptedExtractor:
    def __init__(self, claims_by_event):
        self.claims_by_event = claims_by_event
        self.seen = set()

    def __call__(self, packet, carry, label):
        claims = []
        for event in packet:
            for claim in self.claims_by_event.get(
                    event_id(event["source_id"], event["seq"]), []):
                if claim["id"] not in self.seen:
                    self.seen.add(claim["id"])
                    claims.append(claim)
        return {"claims": claims}


class OverflowExtractor:
    """Claims in packet 1, then a measured refusal in packet 2."""

    def __init__(self):
        self.calls = []

    def __call__(self, packet, carry, label):
        self.calls.append({"label": label, "carry": list(carry)})
        if label == "packet-2":
            raise ContextOverflow(999, 500, "complete request exceeds the input cap",
                                  {"message_1_user": 999}, "a" * 64)
        first = event_id(packet[0]["source_id"], packet[0]["seq"])
        return {"claims": [{"id": f"c-{label}", "subject": "s", "predicate": "p",
                            "value": 1, "evidence": [first]}]}


def endpoint_claims():
    return {
        "eye-owner-log:2798": [{
            "id": "c1", "subject": "table.null", "predicate": "required_value",
            "value": "empty", "scope": PRODUCTION,
            "evidence": ["eye-owner-log:2798"], "aliases": ["Hazel"]}],
        "eye-owner-log:7519": [{
            "id": "c2", "subject": "Hazel", "predicate": "required_value",
            "value": "NA", "scope": PRODUCTION,
            "evidence": ["eye-owner-log:7519"]}],
    }


class ContextLimitTests(unittest.TestCase):
    def test_all_six_widths_have_the_documented_source_allowance(self):
        self.assertEqual(CONTEXT_LIMITS,
                         (128_000, 256_000, 512_000, 1_000_000, 2_000_000, 3_200_000))
        self.assertEqual([context_allowances(cap)["source_allowance"]
                          for cap in CONTEXT_LIMITS],
                         [96_000, 224_000, 480_000, 968_000, 1_968_000, 3_168_000])

    def test_invalid_caps_and_reserves_are_rejected(self):
        for cap in (0, -1, 32_000, "128000", True, None):
            with self.assertRaises(ValueError):
                context_allowances(cap)
        with self.assertRaises(ValueError):
            context_allowances(128_000, prompt_reserve=100_000, carry_reserve=30_000)


class RequestMeasurementTests(unittest.TestCase):
    def setUp(self):
        self.body = chat_body("a system prompt", "a user prompt")

    def test_every_message_and_priming_is_charged(self):
        measured = measure_request(self.body, approximate_counter)
        self.assertEqual(measured["tokens"], sum(measured["sections"].values()))
        self.assertIn("message_0_system", measured["sections"])
        self.assertIn("message_1_user", measured["sections"])
        self.assertIn("reply_priming", measured["sections"])

    def test_over_limit_request_is_refused_before_dispatch(self):
        cap = request_tokens(self.body, approximate_counter) - 1
        transport = ScriptedTransport(success('{"ok": true}'))
        with TemporaryDirectory() as directory:
            client = ProviderClient(AttemptLedger(directory), transport,
                                    counter=approximate_counter, input_cap=cap)
            with self.assertRaises(ContextOverflow) as caught:
                client.complete(self.body)
            self.assertEqual(caught.exception.cap, cap)
            self.assertGreater(caught.exception.measured_tokens, cap)
            self.assertIn("message_1_user", caught.exception.sections)
            self.assertEqual(transport.calls, [])
            self.assertEqual(list(Path(directory).iterdir()), [])

    def test_exact_cap_is_accepted_and_recorded(self):
        cap = request_tokens(self.body, approximate_counter)
        with TemporaryDirectory() as directory:
            client = ProviderClient(AttemptLedger(directory),
                                    ScriptedTransport(success('{"ok": true}')),
                                    counter=approximate_counter, input_cap=cap)
            response = client.complete(self.body)
            self.assertEqual(response["measured_input_tokens"], cap)
            self.assertEqual(response["input_cap"], cap)

    def test_fixture_counter_is_labelled(self):
        self.assertEqual(approximate_counter.name, "fixture-approx")
        self.assertFalse(approximate_counter.measured)

    def test_measured_tokenizer_is_optional(self):
        try:
            import tiktoken  # noqa: F401
        except ImportError:
            with self.assertRaises(ImportError):
                tiktoken_counter()
        else:
            counter = tiktoken_counter()
            self.assertTrue(counter.measured)
            self.assertGreater(counter("hello world"), 0)


class MeasuredPacketTests(unittest.TestCase):
    def setUp(self):
        journal, self.prefix = frozen(owner_events())
        self.sources = sources_for(journal, self.prefix)
        self.sizes = measured_sizes(self.prefix.events, self.sources,
                                    approximate_counter)

    def test_packets_are_whole_records_in_order_and_filled(self):
        allowance = 200
        groups = measured_packets(self.prefix.events, self.sizes, allowance)
        self.assertGreater(len(groups), 1)
        ordered = [event_id(e["source_id"], e["seq"])
                   for _, packet, _ in groups for e in packet]
        self.assertEqual(ordered, [event_id(e["source_id"], e["seq"])
                                   for e in self.prefix.events])
        for _, packet, used in groups[:-1]:
            self.assertGreaterEqual(used, allowance * 0.95)
        for _, packet, used in groups:
            self.assertLessEqual(used, allowance)
            self.assertEqual(used, sum(
                self.sizes[event_id(e["source_id"], e["seq"])] for e in packet))

    def test_oversized_event_is_refused(self):
        smallest = min(self.sizes.values())
        with self.assertRaises(OversizedEvent) as caught:
            measured_packets(self.prefix.events, self.sizes, smallest - 1)
        self.assertIn(caught.exception.source_id, self.sizes)

    def test_all_six_widths_accept_the_history(self):
        for cap in CONTEXT_LIMITS:
            with self.subTest(cap=cap):
                allowance = context_allowances(cap)["source_allowance"]
                groups = measured_packets(self.prefix.events, self.sizes, allowance)
                self.assertEqual(sum(len(packet) for _, packet, _ in groups),
                                 len(self.prefix.events))


class CarryTests(unittest.TestCase):
    def test_carry_respects_a_measured_limit(self):
        ledger = ClaimLedger()
        ledger.add("packet-1", [{
            "id": f"c{index}", "subject": "service.with.a.long.name",
            "predicate": "limit_ms", "value": index, "scope": PRODUCTION,
            "evidence": ["owner:1"]} for index in range(8)])
        carry = ledger.carry_rows(limit=64, token_limit=40,
                                  counter=approximate_counter)
        self.assertLess(len(carry["rows"]), 8)
        self.assertTrue(carry["omitted"])
        self.assertLessEqual(carry["tokens"], 40)

    def test_measured_request_with_carry_stays_under_the_cap(self):
        journal, prefix = frozen(owner_events())
        sources = sources_for(journal, prefix)
        counter = approximate_counter
        base = measure_request(chat_body(SavantExtractor.system_prompt(), ""),
                               counter)["tokens"]
        sizes = measured_sizes(prefix.events, sources, counter)
        allowance = max(max(sizes.values()) + 1, sum(sizes.values()) // 3)
        prompt_reserve = base + 1200
        carry_reserve = 400
        cap = prompt_reserve + carry_reserve + allowance
        calls = []

        def transport(body):
            request = json.loads(body["messages"][1]["content"])
            first = request["events"][0]["id"]
            number = len(calls)
            calls.append(body)
            reply = {"claims": [{"id": f"c-{number}", "subject": "service.x",
                                 "predicate": "limit_ms", "value": number,
                                 "evidence": [first]}], "unresolved": []}
            return success(json.dumps(reply))

        with TemporaryDirectory() as directory:
            client = ProviderClient(AttemptLedger(directory), transport,
                                    counter=counter)
            extractor = SavantExtractor(client, sources, input_cap=cap)
            ledger = extract_ledger(prefix.events, sources, extractor,
                                    input_cap=cap, counter=counter,
                                    prompt_tokens=prompt_reserve,
                                    carry_reserve=carry_reserve)
        rows = ledger.export()["packets"]
        self.assertGreater(len(rows), 1)
        self.assertTrue(any(row.get("carry_tokens") for row in rows[1:]))
        for row in rows:
            self.assertLessEqual(row["request"]["measured_input_tokens"], cap)

    def test_overflow_in_a_packet_with_carry_is_refused_with_context(self):
        journal, prefix = frozen(owner_events())
        sources = sources_for(journal, prefix)
        counter = approximate_counter
        sizes = measured_sizes(prefix.events, sources, counter)
        allowance = max(max(sizes.values()) + 1, sum(sizes.values()) // 3)
        extractor = OverflowExtractor()
        with self.assertRaises(ContextOverflow) as caught:
            extract_ledger(prefix.events, sources, extractor,
                           input_cap=allowance + 32_000, counter=counter,
                           prompt_tokens=16_000, carry_reserve=16_000)
        self.assertEqual(caught.exception.packet, "packet-2")
        self.assertTrue(caught.exception.carry_ids)
        self.assertTrue(caught.exception.source_ids)
        self.assertEqual([row["id"] for row in extractor.calls[1]["carry"]],
                         caught.exception.carry_ids)


class OverflowPreparationTests(unittest.TestCase):
    def test_both_representations_are_measured_before_synthesis(self):
        facts = sample_facts()
        counter = approximate_counter
        full = pack(facts, "tensoric")
        cap = counter(full.artifact.decode())
        result = prepare_overflow(facts, token_cap=cap, counter=counter)
        self.assertEqual(set(result["layouts"]), {"plain", "tensoric"})
        self.assertTrue(result["layouts"]["tensoric"]["complete"])
        self.assertIn("tensoric", result["fitting"])
        self.assertEqual(result["chosen"], "tensoric")
        for row in result["layouts"].values():
            self.assertEqual(row["tokens"], counter(row["artifact"].decode()))
            self.assertEqual(row["receipt"]["token_count_method"], "fixture-approx")

    def test_input_cap_is_converted_to_an_archive_allowance(self):
        result = prepare_overflow(sample_facts(), input_cap=128_000,
                                  counter=approximate_counter)
        self.assertEqual(result["token_cap"], 96_000)

    def test_token_capped_packing_discloses_what_it_drops(self):
        facts = sample_facts()
        counter = approximate_counter
        full = pack(facts, "tensoric")
        cap = counter(full.artifact.decode()) // 2
        result = pack(facts, "tensoric", token_cap=cap, counter=counter)
        self.assertLessEqual(counter(result.artifact.decode()), cap)
        self.assertFalse(result.receipt["complete"])
        self.assertTrue(result.omitted)
        self.assertEqual(set(unpack(result.artifact)["coverage"]["omitted_ids"]),
                         set(result.omitted))


class ReaderCapTests(unittest.TestCase):
    def setUp(self):
        self.artifact = pack(sample_facts(), "tensoric").artifact
        self.candidate = {"id": "a", "subject": "service.x",
                          "predicate": "limit_ms", "value": 1000,
                          "scope": dict(PRODUCTION)}

    def test_reader_cap_is_measured_and_enforced(self):
        tokens = reader_tokens(expand(self.artifact), self.candidate,
                               approximate_counter)
        result = review(self.artifact, self.candidate, input_cap=tokens,
                        counter=approximate_counter)
        self.assertEqual(result["measured_input_tokens"], tokens)
        self.assertEqual(result["input_cap"], tokens)
        with self.assertRaises(ContextOverflow):
            review(self.artifact, self.candidate, input_cap=tokens - 1,
                   counter=approximate_counter)

    def test_withheld_amendment_makes_the_review_unknown(self):
        base = fact("base", 100, effective_from=1, evidence=["owner:1"])
        amendment = fact("amend", 120, scope=PREVIEW, status="exception",
                         resolution="exception", effective_from=2,
                         evidence=["owner:2"])
        candidate = {"id": "a", "subject": "service.x",
                     "predicate": "limit_ms", "value": 120,
                     "scope": dict(PREVIEW)}
        complete = pack([base, amendment], "tensoric").artifact
        accepted = review(complete, candidate)
        self.assertEqual(accepted["verdict"], "clean")
        self.assertEqual(accepted["governing"], "amend")
        withheld = pack([base], "tensoric").artifact
        result = review(withheld, candidate)
        self.assertEqual(result["verdict"], "unknown")
        self.assertIn("governing rule", result["missing"])


class PackingReferenceTests(unittest.TestCase):
    def test_missing_reference_is_logged(self):
        parent = fact("parent", 1, exceptions=["absent"])
        result = pack([parent], "tensoric")
        self.assertTrue(any(row["reason"] == "missing reference"
                            and row.get("target") == "absent"
                            for row in result.omission_log))


class EndpointTests(unittest.TestCase):
    def test_all_four_endpoints_still_run(self):
        journal, prefix = frozen(owner_events())
        sources = sources_for(journal, prefix)
        for name, spec in ENDPOINTS.items():
            with self.subTest(endpoint=name):
                ledger = extract_ledger(
                    prefix.events, sources, ScriptedExtractor(endpoint_claims()),
                    packet_size=5 if spec["width"] == "narrow" else None)
                register = resolve_ledger(prefix, ledger)
                self.assertEqual(len(register["facts"]), len(ledger.claims))
                packed = pack(register["facts"], spec["storage"])
                self.assertTrue(packed.receipt["complete"])
                unpack(packed.artifact,
                       verify={item["id"]: item for item in register["facts"]})
                report = build_report(prefix, ledger)
                self.assertEqual(set(report["chains"]),
                                 {item["id"] for item in register["facts"]})
                self.assertTrue(report["packets"])


if __name__ == "__main__":
    unittest.main()

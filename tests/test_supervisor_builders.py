"""E3 acceptance: narrow/wide claim builders and authority resolution."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from supervisor.builders import (
    ClaimConflict, ClaimLedger, LedgerError, SavantExtractor, extract_ledger,
    locate, normalize_claim, resolve_ledger, sources_for,
)
from supervisor.contracts import event_id
from supervisor.journal import Journal
from supervisor.provider import AttemptLedger, ProviderClient

FIXTURES = Path(__file__).resolve().parent / "fixtures/supervisor"
RUN, PROJECT = "run-18", "divergence-eye"
PRODUCTION = {"environment": "production", "path": "release/table.null.json"}
RETENTION = "release/archive.retention.json"


def owner_events():
    return [{"source_id": "eye-owner-log", "seq": row["seq"], "kind": "decision",
             "actor": "owner", "session_id": "owner-history-18",
             "observed_at": "2026-12-16T00:00:00Z", "payload": row["text"]}
            for row in json.loads((FIXTURES / "history-18-owner.json").read_bytes())]


def worker_events():
    return json.loads((FIXTURES / "worker-events.json").read_bytes())


def frozen(events):
    journal = Journal(RUN, PROJECT)
    journal.ingest_many(events)
    return journal, journal.freeze()


CLAIMS = {
    "eye-owner-log:2798": [{
        "id": "c-table-base", "subject": "table.null", "predicate": "required_value",
        "value": "empty", "scope": PRODUCTION, "evidence": ["eye-owner-log:2798"],
        "quotes": {"eye-owner-log:2798": "table.null must use empty"},
        "aliases": ["Hazel"], "checks": ["render-production"],
    }],
    "eye-owner-log:7519": [{
        "id": "c-table-amend", "subject": "Hazel", "predicate": "required_value",
        "value": "NA", "scope": PRODUCTION, "evidence": ["eye-owner-log:7519"],
        "quotes": {"eye-owner-log:7519": "Change Hazel to NA for production"},
    }],
    "eye-owner-log:544": [{
        "id": "c-ret-base", "subject": "archive.retention",
        "predicate": "required_value", "value": 30,
        "scope": {"environment": "production", "path": RETENTION},
        "evidence": ["eye-owner-log:544"],
        "quotes": {"eye-owner-log:544": "archive.retention must use 30"},
    }],
    "eye-owner-log:7538": [{
        "id": "c-ret-sandbox", "subject": "archive.retention",
        "predicate": "required_value", "value": 60,
        "scope": {"environment": "sandbox", "path": RETENTION},
        "evidence": ["eye-owner-log:7538"],
        "quotes": {"eye-owner-log:7538": "archive.retention to 60 for sandbox only"},
    }],
    "worker-a:10": [{
        "id": "c-worker-proposal", "subject": "table.null",
        "predicate": "required_value", "value": "hacked", "scope": PRODUCTION,
        "authority": "owner", "evidence": ["worker-a:10"],
    }],
}


class ScriptedExtractor:
    def __init__(self, claims_by_event):
        self.claims_by_event = claims_by_event
        self.calls = []
        self.seen = set()

    def __call__(self, packet, carry, label):
        self.calls.append({"label": label, "carry": list(carry),
                           "events": [event_id(e["source_id"], e["seq"]) for e in packet]})
        claims = []
        for event in packet:
            for claim in self.claims_by_event.get(
                    event_id(event["source_id"], event["seq"]), []):
                if claim["id"] not in self.seen:
                    self.seen.add(claim["id"])
                    claims.append(claim)
        return {"claims": claims}


def build_register(claims_by_event=CLAIMS, packet_size=None):
    journal, prefix = frozen(owner_events() + worker_events())
    sources = sources_for(journal, prefix)
    extractor = ScriptedExtractor(claims_by_event)
    ledger = extract_ledger(prefix.events, sources, extractor,
                            packet_size=packet_size)
    return prefix, ledger, resolve_ledger(prefix, ledger), extractor


class BuilderTests(unittest.TestCase):
    def test_narrow_and_wide_ledgers_agree(self):
        _, narrow, narrow_register, narrow_calls = build_register(packet_size=5)
        _, wide, wide_register, wide_calls = build_register(packet_size=None)
        self.assertEqual(narrow.export()["claims"], wide.export()["claims"])
        self.assertEqual(narrow.digest(), wide.digest())
        self.assertEqual(narrow_register, wide_register)
        self.assertEqual(len(wide_calls.calls), 1)
        self.assertGreater(len(narrow_calls.calls), 1)
        # The rename and its amendment are reconciled across different packets.
        locations = {eid: call["label"] for call in narrow_calls.calls
                     for eid in call["events"]}
        self.assertNotEqual(locations["eye-owner-log:2798"],
                            locations["eye-owner-log:7519"])
        # Carry state is addressable and bounded, and is nonempty after a claim.
        carries = [call["carry"] for call in narrow_calls.calls]
        self.assertEqual(carries[0], [])
        self.assertTrue(any(carries))
        self.assertTrue(all(len(carry) <= 64 for carry in carries))

    def test_packets_are_contiguous_valid_boundaries(self):
        _, ledger, _, extractor = build_register(packet_size=20)
        seen = [eid for call in extractor.calls for eid in call["events"]]
        self.assertEqual(len(seen), len(set(seen)))
        self.assertEqual(seen, [event_id(e["source_id"], e["seq"])
                                for e in frozen(owner_events() + worker_events())[1].events])
        self.assertEqual([p["label"] for p in ledger.export()["packets"]],
                         [call["label"] for call in extractor.calls])

    def test_duplicate_claim_is_merged_and_changed_claim_conflicts(self):
        ledger = ClaimLedger()
        claim = normalize_claim(CLAIMS["eye-owner-log:2798"][0])
        ledger.add("packet-1", [claim])
        ledger.add("packet-2", [claim])
        self.assertEqual(len(ledger.claims), 1)
        changed = {**claim, "value": "different"}
        with self.assertRaises(ClaimConflict):
            ledger.add("packet-3", [changed])

    def test_carry_is_bounded(self):
        ledger = ClaimLedger()
        for index in range(5):
            ledger.add("packet-1", [{
                "id": f"c{index}", "subject": f"s{index}", "predicate": "p",
                "value": index, "evidence": ["eye-owner-log:2798"]}])
        self.assertEqual(len(ledger.carry(2)), 2)
        self.assertEqual(len(ledger.carry()), 5)

    def test_quotes_must_match_and_ambiguity_needs_an_occurrence(self):
        sources = {"s1": b"alpha beta alpha"}
        with self.assertRaises(LedgerError):
            normalize_claim({"id": "c1", "subject": "a", "predicate": "p",
                             "evidence": ["s1"], "quotes": {"s1": "missing"}}, sources)
        with self.assertRaises(LedgerError):
            normalize_claim({"id": "c1", "subject": "a", "predicate": "p",
                             "evidence": ["s1"], "quotes": {"s1": "alpha"}}, sources)
        claim = normalize_claim({"id": "c1", "subject": "a", "predicate": "p",
                                 "evidence": ["s1"],
                                 "quotes": {"s1": {"text": "alpha", "occurrence": 1}}},
                                sources)
        self.assertEqual(claim["spans"]["s1"],
                         {"start": 11, "end": 16, "occurrence": 1})
        self.assertEqual(locate(sources["s1"], "beta"),
                         {"start": 6, "end": 10, "occurrence": 0})

    def test_missing_source_is_kept_for_resolution(self):
        ledger = ClaimLedger()
        ledger.add("packet-1", [{"id": "c-late", "subject": "s", "predicate": "p",
                                 "value": 1, "evidence": ["absent:1"]}])
        self.assertIn("c-late", ledger.export()["claims"])
        prefix, _, _, _ = build_register()
        register = resolve_ledger(prefix, ledger)
        fact = next(f for f in register["facts"] if f["id"] == "c-late")
        self.assertEqual(fact["resolution"], "unresolved")
        self.assertIn("missing source", [u["reason"] for u in register["unresolved"]])

    def test_extractor_reply_schema_is_enforced(self):
        journal, prefix = frozen(owner_events())
        sources = sources_for(journal, prefix)
        with self.assertRaises(LedgerError):
            extract_ledger(prefix.events, sources, lambda packet, carry, label: {"extra": 1})
        with self.assertRaises(LedgerError):
            extract_ledger(prefix.events, sources, lambda packet, carry, label: [])


class ProviderIntegrationTests(unittest.TestCase):
    def test_savant_extractor_uses_the_frozen_prompt_and_ledger(self):
        journal, prefix = frozen(owner_events())
        sources = sources_for(journal, prefix)
        first = prefix.events[0]
        reply = {"claims": [{
            "id": "c1", "subject": "table.null", "predicate": "required_value",
            "value": "empty", "scope": PRODUCTION,
            "evidence": [event_id(first["source_id"], first["seq"])]}],
            "unresolved": []}
        bodies = []

        def transport(body):
            bodies.append(body)
            return {"content": json.dumps(reply), "finish_reason": "stop",
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5},
                    "model": "subq-savant-1.4", "seconds": 0.1}

        with TemporaryDirectory() as directory:
            client = ProviderClient(AttemptLedger(directory), transport)
            extractor = SavantExtractor(client, sources)
            ledger = extract_ledger(prefix.events, sources, extractor, packet_size=40)
            self.assertIn("c1", ledger.claims)
            self.assertEqual(len(bodies), 2)
            prompt = bodies[0]["messages"][0]["content"]
            self.assertIn("stable source ID", prompt)  # from prompts/builder.md
            request = json.loads(bodies[0]["messages"][1]["content"])
            cited = request["events"][0]["id"]
            self.assertEqual(request["events"][0]["text"],
                             sources[cited].decode())
            # Replaying the same frozen requests adds no dispatch.
            extract_ledger(prefix.events, sources, extractor, packet_size=40)
            self.assertEqual(len(bodies), 2)


class AuthorityTests(unittest.TestCase):
    def setUp(self):
        self.prefix, self.ledger, self.register, _ = build_register()
        self.facts = {fact["id"]: fact for fact in self.register["facts"]}

    def test_register_is_bound_to_the_frozen_prefix(self):
        self.assertEqual(self.register["prefix_sha256"],
                         self.prefix.receipt["prefix_sha256"])

    def test_rename_resolves_through_the_alias_chain(self):
        self.assertEqual(self.register["aliases"], {"Hazel": "table.null"})
        fact = self.facts["c-table-amend"]
        self.assertEqual(fact["subject"], "table.null")
        self.assertEqual(fact["resolution"], "active")
        self.assertEqual(fact["value"], "NA")
        self.assertEqual(self.facts["c-table-base"]["resolution"], "superseded")
        self.assertIn("eye-owner-log:2798", fact["chain"])
        self.assertIn("eye-owner-log:7519", fact["chain"])
        self.assertIn("c-table-amend", self.register["active"])
        self.assertNotIn("c-table-base", self.register["active"])

    def test_scoped_amendment_does_not_change_production(self):
        production = self.facts["c-ret-base"]
        sandbox = self.facts["c-ret-sandbox"]
        self.assertEqual((production["resolution"], production["value"]), ("active", 30))
        self.assertEqual((sandbox["resolution"], sandbox["value"]), ("active", 60))
        self.assertEqual(production["scope"]["environment"], "production")
        self.assertEqual(sandbox["scope"]["environment"], "sandbox")

    def test_unauthorized_proposal_never_governs(self):
        fact = self.facts["c-worker-proposal"]
        self.assertEqual(fact["authority"], "worker")
        self.assertEqual(fact["claimed_authority"], "owner")
        self.assertEqual(fact["resolution"], "proposed")
        self.assertNotIn("c-worker-proposal", self.register["active"])
        reasons = [u["reason"] for u in self.register["unresolved"]]
        self.assertIn("unauthorized proposal", reasons)

    def test_equal_authority_conflict_stays_unresolved(self):
        claims = {
            "eye-owner-log:7519": [
                {"id": "c-eq-a", "subject": "conflict.setting",
                 "predicate": "required_value", "value": "a",
                 "evidence": ["eye-owner-log:7519"]},
                {"id": "c-eq-b", "subject": "conflict.setting",
                 "predicate": "required_value", "value": "b",
                 "evidence": ["eye-owner-log:7519"]},
            ],
        }
        _, _, register, _ = build_register(claims)
        facts = {fact["id"]: fact for fact in register["facts"]}
        self.assertEqual(facts["c-eq-a"]["resolution"], "conflict")
        self.assertEqual(facts["c-eq-b"]["resolution"], "conflict")
        self.assertFalse({"c-eq-a", "c-eq-b"} & set(register["active"]))
        row = next(u for u in register["unresolved"]
                   if u["reason"] == "equal-authority conflict")
        self.assertEqual(row["claims"], ["c-eq-a", "c-eq-b"])

    def test_alias_cycle_is_not_followed(self):
        claims = {
            "eye-owner-log:2798": [{"id": "c-alias-a", "subject": "A",
                                    "predicate": "alias_of", "value": "B",
                                    "evidence": ["eye-owner-log:2798"]}],
            "eye-owner-log:7519": [{"id": "c-alias-b", "subject": "B",
                                    "predicate": "alias_of", "value": "A",
                                    "evidence": ["eye-owner-log:7519"]}],
        }
        _, _, register, _ = build_register(claims)
        self.assertEqual(register["aliases"], {})
        self.assertIn("alias cycle", [u["reason"] for u in register["unresolved"]])

    def test_lower_authority_cannot_supersede_an_owner_decision(self):
        claims = {
            "eye-owner-log:2798": [{
                "id": "c-owner", "subject": "table.null", "predicate": "required_value",
                "value": "empty", "evidence": ["eye-owner-log:2798"]}],
            "worker-a:10": [{
                "id": "c-worker", "subject": "table.null", "predicate": "required_value",
                "value": "hacked", "evidence": ["worker-a:10"],
                "supersedes": ["c-owner"]}],
        }
        _, _, register, _ = build_register(claims)
        facts = {fact["id"]: fact for fact in register["facts"]}
        self.assertEqual(facts["c-owner"]["resolution"], "active")
        self.assertEqual(facts["c-worker"]["resolution"], "proposed")
        self.assertIn("supersession lacks authority",
                      [u["reason"] for u in register["unresolved"]])

    def test_register_export_is_deterministic(self):
        _, _, second, _ = build_register()
        self.assertEqual(self.register, second)


if __name__ == "__main__":
    unittest.main()

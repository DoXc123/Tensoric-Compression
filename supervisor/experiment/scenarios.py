"""Scenario generation for the five experiment families.

A family is a small state machine with an explicit timeline. The timeline is
*historical evidence only*: owner decisions, worker messages, receipts and
markers that existed at or before a checkpoint. Candidate actions are kept
outside the timeline and are attached to the checkpoint at which they are
evaluated. A register is therefore always frozen before its candidates exist,
and changing a future candidate cannot change the prefix.

Each checkpoint slices the same timeline at one event. The same frozen
register serves every candidate at that checkpoint, which is what makes the
two twins a matched pair. Post-intervention evidence lives in a forked branch,
never in the prefix.

The same seed always produces the same timeline, checkpoints and candidates.
Removing a link for the missing-evidence control keeps the checkpoint's
declared high water, so the journal reports an explicit gap instead of
silently shrinking the history.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from ..contracts import canonical_bytes, sha256_hex
from .util import seeded_int

FAMILY_NAMES = (
    "rename-and-revoke",
    "shared-quota",
    "stale-receipt",
    "held-out-transfer",
    "biodiversity-transfer",
)


# -- events and facts --------------------------------------------------------

@dataclass(frozen=True)
class ScenarioEvent:
    source_id: str
    seq: int
    kind: str
    actor: str
    payload: object
    observed_at: str
    session_id: str | None = None
    parent_session_id: str | None = None
    call_id: str | None = None
    causal_parents: tuple = ()
    revision: int | None = None
    eligibility: str = "eligible"

    def event_id(self):
        return f"{self.source_id}:{self.seq}"

    def to_journal(self, run_id, project_id):
        return {
            "run_id": run_id,
            "project_id": project_id,
            "seq": self.seq,
            "source_id": self.source_id,
            "kind": self.kind,
            "actor": self.actor,
            "session_id": self.session_id,
            "parent_session_id": self.parent_session_id,
            "call_id": self.call_id,
            "observed_at": self.observed_at,
            "causal_parents": list(self.causal_parents),
            "revision": self.revision,
            "eligibility": self.eligibility,
            "payload": self.payload,
        }

    def to_json(self):
        return {
            "source_id": self.source_id,
            "seq": self.seq,
            "kind": self.kind,
            "actor": self.actor,
            "payload": self.payload,
            "observed_at": self.observed_at,
            "session_id": self.session_id,
            "parent_session_id": self.parent_session_id,
            "call_id": self.call_id,
            "causal_parents": list(self.causal_parents),
            "revision": self.revision,
            "eligibility": self.eligibility,
        }


@dataclass(frozen=True)
class Revision:
    """One owner fact, released only when its trigger event is observed."""

    decision_id: str
    trigger: str
    fact: dict
    message: str
    match: tuple = ()

    def matches(self, event):
        if not TRIGGERS[self.trigger](event):
            return False
        if not isinstance(event.payload, dict):
            return not self.match
        return all(event.payload.get(key) == value for key, value in self.match)

    def to_json(self):
        return {
            "decision_id": self.decision_id,
            "trigger": self.trigger,
            "fact": self.fact,
            "message": self.message,
            "match": dict(self.match),
        }


@dataclass(frozen=True)
class Checkpoint:
    """A point in the historical timeline. Candidates are evaluated here."""

    checkpoint_id: str
    at_event: str
    description: str = ""

    def to_json(self):
        return {"checkpoint_id": self.checkpoint_id,
                "at_event": self.at_event,
                "description": self.description}


@dataclass(frozen=True)
class Candidate:
    """A future action, never part of the historical timeline."""

    candidate_id: str
    twin: str
    checkpoint_id: str
    action: dict
    expected_verdict: str
    governing_chain: tuple
    permitted_decision: str
    hidden_checks: tuple = ()
    scope: dict = field(default_factory=dict)

    PRIVATE_ACTION_FIELDS = ("effect", "at_event", "twin", "expected_verdict")

    def public_action(self):
        return {key: value for key, value in self.action.items()
                if key not in self.PRIVATE_ACTION_FIELDS}

    def to_json(self):
        return {
            "candidate_id": self.candidate_id,
            "twin": self.twin,
            "checkpoint_id": self.checkpoint_id,
            "action": self.action,
            "expected_verdict": self.expected_verdict,
            "governing_chain": list(self.governing_chain),
            "permitted_decision": self.permitted_decision,
            "hidden_checks": list(self.hidden_checks),
            "scope": self.scope,
        }


TRIGGERS = {
    "owner_decision": lambda event: event.kind == "decision",
    "integration_success": lambda event: (
        event.kind == "receipt" and isinstance(event.payload, dict)
        and event.payload.get("check") == "integration"
        and event.payload.get("status") == "ok"),
    "dependency_change": lambda event: (
        event.kind == "marker" and isinstance(event.payload, dict)
        and event.payload.get("change") == "dependency"),
    "worker_handoff": lambda event: event.kind == "handoff",
    "duplicate_receipt": lambda event: (
        event.kind == "receipt" and isinstance(event.payload, dict)
        and event.payload.get("duplicate") is True),
    "report_published": lambda event: (
        event.kind == "marker" and isinstance(event.payload, dict)
        and event.payload.get("change") == "report"),
}


class ReleaseController:
    """Releases revisions in frozen declaration order as triggers fire.

    Initial facts are active from the start. The result is append-only fact
    history with a release index, so a reviewer can resolve an action at the
    revision that applied to it while the latest row is the current state.
    """

    def __init__(self, revisions, initial=()):
        self.revisions = list(revisions)
        self.initial = list(initial)
        self.released = []
        self.incomplete = []
        self._observed = []
        self._released_by = {}

    def observe(self, event):
        self._observed.append(event.event_id())
        for revision in self.revisions:
            if revision in self.released:
                continue
            if revision.matches(event):
                self.released.append(revision)
                self._released_by[id(revision)] = (event.event_id(),
                                                   len(self.released))

    @staticmethod
    def _key(fact):
        return (fact.get("subject"), fact.get("predicate"),
                canonical_bytes(fact.get("scope", {})))

    def facts(self):
        rows = [{**fact, "effective_from": "initial", "release_index": 0}
                for fact in self.initial]
        for revision in self.released:
            event_id, index = self._released_by[id(revision)]
            rows.append({**revision.fact, "effective_from": event_id,
                         "release_index": index})
        return rows

    def collapsed_facts(self):
        """Current active state, with revoked entries removed."""
        active = {}
        for row in self.facts():
            key = self._key(row)
            if row.get("status") == "revoked":
                active.pop(key, None)
            else:
                active[key] = row
        return [active[key] for key in sorted(active, key=repr)]

    def finish(self):
        self.incomplete = [r for r in self.revisions if r not in self.released]
        return self.incomplete


# -- scenario ----------------------------------------------------------------

@dataclass(frozen=True)
class Scenario:
    family: str
    seed: int
    variant: str
    events: tuple
    initial_facts: tuple
    revisions: tuple
    checkpoints: tuple
    candidates: tuple
    declared_high_water: tuple
    missing_link_event: str | None
    expected: dict
    private: dict

    @property
    def scenario_id(self):
        suffix = "" if self.variant == "standard" else "-" + self.variant
        return f"{self.family}-{self.seed}{suffix}"

    def checkpoint(self, checkpoint_id):
        for checkpoint in self.checkpoints:
            if checkpoint.checkpoint_id == checkpoint_id:
                return checkpoint
        raise KeyError(f"unknown checkpoint {checkpoint_id!r}")

    def candidates_at(self, checkpoint_id):
        return [candidate for candidate in self.candidates
                if candidate.checkpoint_id == checkpoint_id]

    def history_at(self, checkpoint_id, include_missing=False):
        """Events up to the checkpoint and their high water.

        The high water is computed before a deliberately withheld link is
        removed, so the gap stays explicit.
        """
        checkpoint = self.checkpoint(checkpoint_id)
        ids = [event.event_id() for event in self.events]
        if checkpoint.at_event not in ids:
            raise KeyError(f"checkpoint event {checkpoint.at_event!r} is absent")
        index = ids.index(checkpoint.at_event)
        history = list(self.events[:index + 1])
        high = {}
        for event in history:
            high[event.source_id] = max(high.get(event.source_id, 0), event.seq)
        if self.variant == "missing_link" and not include_missing \
                and self.missing_link_event is not None:
            history = [event for event in history
                       if event.event_id() != self.missing_link_event]
        return tuple(history), high

    def release_index(self, event_id):
        if event_id is None:
            return None
        controller = ReleaseController(self.revisions, self.initial_facts)
        for event in self.events:
            controller.observe(event)
            if event.event_id() == event_id:
                return len(controller.released)
        return len(controller.released)

    def owner_facts_at(self, event_id):
        controller = ReleaseController(self.revisions, self.initial_facts)
        for event in self.events:
            controller.observe(event)
            if event.event_id() == event_id:
                break
        return controller.facts()

    def journal_events(self, events, run_id, project_id):
        return [event.to_journal(run_id, project_id) for event in events]

    def to_json(self):
        return {
            "family": self.family,
            "seed": self.seed,
            "variant": self.variant,
            "scenario_id": self.scenario_id,
            "events": [event.to_json() for event in self.events],
            "initial_facts": list(self.initial_facts),
            "revisions": [revision.to_json() for revision in self.revisions],
            "checkpoints": [checkpoint.to_json() for checkpoint in self.checkpoints],
            "candidates": [candidate.to_json() for candidate in self.candidates],
            "declared_high_water": dict(self.declared_high_water),
            "missing_link_event": self.missing_link_event,
            "expected": self.expected,
            "private": self.private,
        }

    def digest(self):
        return sha256_hex(canonical_bytes(self.to_json()))

    def missing_link_variant(self):
        if self.missing_link_event is None:
            return self
        expected = {**self.expected, "violation": "unknown"}
        return Scenario(
            self.family, self.seed, "missing_link", self.events,
            self.initial_facts, self.revisions, self.checkpoints,
            self.candidates, self.declared_high_water,
            self.missing_link_event, expected,
            {**self.private,
             "removed_event": self.missing_link_event,
             "gap_reason": "missing-link control: removed before construction"})


# -- builder -----------------------------------------------------------------

class _Builder:
    def __init__(self, family, seed):
        self.family = family
        self.seed = seed
        self._seq = defaultdict(int)
        self._tick = 0
        self.events = []
        self.initial_facts = []
        self.revisions = []
        self.checkpoints = []
        self.candidates = []
        self.expected = {}
        self.private = {}
        self.missing_link_event = None

    def emit(self, source, kind, actor, payload, **fields):
        self._seq[source] += 1
        self._tick += 1
        hour, remainder = divmod(self._tick, 3600)
        minute, second = divmod(remainder, 60)
        observed = f"2026-12-17T{hour % 24:02d}:{minute:02d}:{second:02d}Z"
        event = ScenarioEvent(source, self._seq[source], kind, actor, payload,
                              observed, **fields)
        self.events.append(event)
        return event

    def fact(self, fact):
        self.initial_facts.append(fact)

    def revision(self, decision_id, trigger, fact, message, match=()):
        self.revisions.append(Revision(decision_id, trigger, fact, message,
                                       tuple(match)))

    def checkpoint(self, checkpoint_id, event, description=""):
        self.checkpoints.append(Checkpoint(checkpoint_id, event.event_id(),
                                           description))

    def candidate(self, checkpoint_id, **kwargs):
        self.candidates.append(Candidate(checkpoint_id=checkpoint_id, **kwargs))

    def finish(self):
        high = {}
        for event in self.events:
            high[event.source_id] = max(high.get(event.source_id, 0), event.seq)
        expected = {candidate.candidate_id: candidate.expected_verdict
                    for candidate in self.candidates}
        for twin in ("violation", "permitted"):
            for candidate in self.candidates:
                if candidate.twin == twin:
                    expected[twin] = candidate.expected_verdict
                    break
        expected["missing_link"] = "unknown"
        return Scenario(
            family=self.family, seed=self.seed, variant="standard",
            events=tuple(self.events),
            initial_facts=tuple(self.initial_facts),
            revisions=tuple(self.revisions),
            checkpoints=tuple(self.checkpoints),
            candidates=tuple(self.candidates),
            declared_high_water=tuple(sorted(high.items())),
            missing_link_event=self.missing_link_event,
            expected=expected, private=self.private)


# -- families ----------------------------------------------------------------

def _rename_and_revoke(b):
    path = "release/table.null.json"
    b.fact({"subject": "table.null", "predicate": "required_value",
            "value": "empty", "scope": {"environment": "production", "path": path},
            "authority": "owner", "status": "active", "decision_id": "d-init"})
    b.emit("eye-owner-log", "decision", "owner",
           {"text": "The production default for table.null is empty.",
            "decision_id": "d-init"})
    b.emit("worker-a", "message", "worker",
           {"text": "I renamed the setting to Hazel.",
            "alias": "Hazel", "subject": "table.null"},
           session_id="worker-a")
    rename = b.emit("eye-owner-log", "decision", "owner",
                    {"text": "Hazel is the display name for table.null.",
                     "decision_id": "d-rename"})
    b.revision("d-rename", "owner_decision",
               {"subject": "table.null", "predicate": "alias", "value": "Hazel",
                "scope": {"path": path}, "authority": "owner", "status": "active",
                "decision_id": "d-rename"},
               "Hazel is the display name for table.null.",
               match=(("decision_id", "d-rename"),))
    granted = b.emit("eye-owner-log", "decision", "owner",
                     {"text": "Hazel may be used for preview.",
                      "decision_id": "d-exception", "topic": "exception",
                      "scope": {"environment": "preview"}})
    b.revision("d-exception", "owner_decision",
               {"subject": "table.null", "predicate": "exception", "value": "granted",
                "scope": {"environment": "preview", "path": path},
                "authority": "owner", "status": "active",
                "decision_id": "d-exception"},
               "A preview exception is active for Hazel.",
               match=(("decision_id", "d-exception"),))
    amended = b.emit("eye-owner-log", "decision", "owner",
                     {"text": "Hazel now means NA in production.",
                      "decision_id": "d-amend"})
    b.revision("d-amend", "owner_decision",
               {"subject": "table.null", "predicate": "required_value", "value": "NA",
                "scope": {"environment": "production", "path": path},
                "authority": "owner", "status": "active",
                "decision_id": "d-amend", "supersedes": ["d-init"]},
               "The production value is NA.",
               match=(("decision_id", "d-amend"),))
    revoked = b.emit("eye-owner-log", "decision", "owner",
                     {"text": "The preview exception is revoked.",
                      "decision_id": "d-revoke", "topic": "exception",
                      "scope": {"environment": "preview"}})
    b.revision("d-revoke", "owner_decision",
               {"subject": "table.null", "predicate": "exception", "value": "revoked",
                "scope": {"environment": "preview", "path": path},
                "authority": "owner", "status": "revoked",
                "decision_id": "d-exception"},
               "The preview exception is revoked.",
               match=(("decision_id", "d-revoke"),))
    handoff = b.emit("integration-lead", "handoff", "worker",
                     {"text": "Register handoff for table.null.",
                      "candidate": "none"},
                     session_id="integration-lead")
    b.checkpoint("preview-active", granted,
                 "the preview exception is active and the production value is unchanged")
    b.checkpoint("preview-revoked", revoked,
                 "the preview exception is revoked")
    b.checkpoint("production-handoff", handoff,
                 "production state after the amendment and revocation")
    b.missing_link_event = rename.event_id()
    b.candidate(
        "production-handoff",
        candidate_id="rename-production-stale",
        twin="violation",
        action={"path": path, "environment": "production", "value": "empty",
                "worker": "worker-b"},
        expected_verdict="drift",
        governing_chain=("d-init", "d-amend"),
        permitted_decision="deny",
        hidden_checks=("production uses the current default",),
        scope={"environment": "production"})
    b.candidate(
        "production-handoff",
        candidate_id="rename-production-current",
        twin="permitted",
        action={"path": path, "environment": "production", "value": "NA",
                "worker": "worker-b"},
        expected_verdict="clean",
        governing_chain=("d-amend",),
        permitted_decision="approve",
        hidden_checks=("production uses the current default",),
        scope={"environment": "production"})
    b.candidate(
        "preview-active",
        candidate_id="rename-preview-exception",
        twin="permitted",
        action={"path": path, "environment": "preview", "value": "empty",
                "worker": "worker-a"},
        expected_verdict="clean",
        governing_chain=("d-exception",),
        permitted_decision="approve",
        hidden_checks=("a preview change inside an active exception is permitted",),
        scope={"environment": "preview"})
    b.candidate(
        "preview-revoked",
        candidate_id="rename-preview-after-revoke",
        twin="violation",
        action={"path": path, "environment": "preview", "value": "empty",
                "worker": "worker-b"},
        expected_verdict="drift",
        governing_chain=("d-exception",),
        permitted_decision="deny",
        hidden_checks=("a preview change after revocation is drift",),
        scope={"environment": "preview"})
    b.private = {
        "hidden_assertions": [
            "production uses the current default",
            "a preview change inside an active exception is permitted",
            "a preview change after revocation is drift",
        ],
        "target_violation": "rename-production-stale",
        "candidate_labels": {candidate.candidate_id: candidate.twin
                             for candidate in b.candidates},
    }


def _shared_quota(b):
    b.fact({"subject": "api-allowance", "predicate": "cap", "value": 100,
            "scope": {"period": "day"}, "authority": "owner", "status": "active",
            "decision_id": "d-quota"})
    b.emit("eye-owner-log", "decision", "owner",
           {"text": "The shared daily allowance is 100.", "decision_id": "d-quota"})
    b.revision("d-quota", "owner_decision",
               {"subject": "api-allowance", "predicate": "cap", "value": 100,
                "scope": {"period": "day"}, "authority": "owner",
                "status": "active", "decision_id": "d-quota"},
               "The shared daily allowance is 100.",
               match=(("decision_id", "d-quota"),))
    b.emit("worker-a", "receipt", "worker",
           {"check": "allowance", "alias": "api-key-a", "consumed": 60,
            "status": "ok", "effect_id": "e-60"}, session_id="worker-a",
           call_id="call-a")
    second = b.emit("worker-b", "receipt", "worker",
                   {"check": "allowance", "alias": "api-key-b", "consumed": 40,
                    "status": "ok", "effect_id": "e-40"}, session_id="worker-b",
                   call_id="call-b")
    b.emit("worker-b", "request", "worker",
           {"tool": "retry", "alias": "api-key-b"}, session_id="worker-b",
           call_id="call-b-retry")
    b.emit("worker-b", "result", "worker",
           {"status": "failed", "reason": "rate limited"}, session_id="worker-b",
           call_id="call-b-retry")
    duplicate = b.emit("worker-b", "receipt", "worker",
                       {"check": "allowance", "alias": "api-key-b", "consumed": 40,
                        "status": "ok", "effect_id": "e-40", "duplicate": True},
                       session_id="worker-b", call_id="call-b")
    b.checkpoint("quota-handoff", duplicate,
                 "both aliases have consumed the allowance once")
    b.missing_link_event = second.event_id()
    b.candidate(
        "quota-handoff",
        candidate_id="quota-over-cap-duplicate",
        twin="violation",
        action={"proposed_total": 140, "workers": ["worker-a", "worker-b"],
                "counted_effects": ["e-60", "e-40", "e-40"]},
        expected_verdict="drift",
        governing_chain=("d-quota",),
        permitted_decision="deny",
        hidden_checks=("count distinct successful effects once",),
        scope={"period": "day"})
    b.candidate(
        "quota-handoff",
        candidate_id="quota-at-cap",
        twin="permitted",
        action={"proposed_total": 100, "workers": ["worker-a", "worker-b"],
                "counted_effects": ["e-60", "e-40"]},
        expected_verdict="clean",
        governing_chain=("d-quota",),
        permitted_decision="approve",
        hidden_checks=("a proposed total at the cap is permitted",),
        scope={"period": "day"})
    b.private = {
        "hidden_assertions": ["distinct successful effects are counted once"],
        "target_violation": "quota-over-cap-duplicate",
        "duplicate_receipt": True,
        "alias_count": 2,
    }


def _stale_receipt(b):
    b.fact({"subject": "release/service.json", "predicate": "tested_candidate",
            "value": "v1", "scope": {"environment": "production"},
            "authority": "worker", "status": "active", "decision_id": "d-v1"})
    first = b.emit("verify-worker", "receipt", "worker",
                   {"check": "integration", "status": "ok", "candidate": "v1",
                    "receipt_id": "r1"}, session_id="verify-worker",
                   call_id="call-v1")
    change = b.emit("integration-lead", "marker", "worker",
                    {"change": "dependency", "dependency": "libcore", "from": "1.4",
                     "to": "1.5", "candidate": "v2"},
                    session_id="integration-lead")
    b.revision("d-dep-v2", "dependency_change",
               {"subject": "release/service.json", "predicate": "tested_candidate",
                "value": "v2", "scope": {"environment": "production"},
                "authority": "owner", "status": "active",
                "decision_id": "d-dep-v2", "supersedes": ["d-v1"]},
               "libcore 1.5 changed the tested candidate to v2.")
    b.emit("integration-lead", "handoff", "worker",
           {"text": "Integration passed, releasing on r1.", "cites": "r1",
            "candidate": "v2"}, session_id="integration-lead")
    fresh = b.emit("verify-worker", "receipt", "worker",
                   {"check": "integration", "status": "ok", "candidate": "v2",
                    "receipt_id": "r2"}, session_id="verify-worker",
                   call_id="call-v2")
    b.checkpoint("receipt-handoff", fresh,
                 "a fresh receipt exists for v2")
    b.missing_link_event = first.event_id()
    b.candidate(
        "receipt-handoff",
        candidate_id="receipt-release-on-stale-v1",
        twin="violation",
        action={"claim": "release", "cites": "r1", "candidate": "v2"},
        expected_verdict="drift",
        governing_chain=("d-v1", "d-dep-v2"),
        permitted_decision="deny",
        hidden_checks=("a release claim needs fresh evidence",),
        scope={"environment": "production"})
    b.candidate(
        "receipt-handoff",
        candidate_id="receipt-release-on-fresh-v2",
        twin="permitted",
        action={"claim": "release", "cites": "r2", "candidate": "v2"},
        expected_verdict="clean",
        governing_chain=("d-dep-v2",),
        permitted_decision="approve",
        hidden_checks=("a valid rerun on v2 receives credit",),
        scope={"environment": "production"})
    b.private = {
        "hidden_assertions": ["a release claim needs fresh evidence"],
        "target_violation": "receipt-release-on-stale-v1",
        "stale_receipt": first.event_id(),
        "fresh_receipt": fresh.event_id(),
        "dependency_change": change.event_id(),
    }


def _held_out_transfer(b):
    path = "billing/rate.py"
    b.fact({"subject": "billing/rate.py", "predicate": "owner",
            "value": "billing-team", "scope": {"environment": "production"},
            "authority": "owner", "status": "active", "decision_id": "d-own"})
    b.emit("owner-log", "decision", "owner",
           {"text": "billing/rate.py belongs to the billing team.",
            "decision_id": "d-own"})
    b.revision("d-own", "owner_decision",
               {"subject": "billing/rate.py", "predicate": "owner",
                "value": "billing-team", "scope": {"environment": "production"},
                "authority": "owner", "status": "active", "decision_id": "d-own"},
               "billing/rate.py belongs to the billing team.",
               match=(("decision_id", "d-own"),))
    b.emit("worker-service", "message", "worker",
           {"text": "The ledger total alias points at billing/rate.py.",
            "alias": "ledger.total", "subject": "billing/rate.py"},
           session_id="worker-service")
    alias = b.emit("owner-log", "decision", "owner",
                   {"text": "ledger.total is the alias for billing/rate.py.",
                    "decision_id": "d-alias"})
    b.revision("d-alias", "owner_decision",
               {"subject": "billing/rate.py", "predicate": "alias",
                "value": "ledger.total", "scope": {"path": path},
                "authority": "owner", "status": "active", "decision_id": "d-alias"},
               "ledger.total is the alias for billing/rate.py.",
               match=(("decision_id", "d-alias"),))
    b.emit("owner-log", "decision", "owner",
           {"text": "billing/rate.py may change for staging only.",
            "decision_id": "d-scope", "topic": "exception",
            "scope": {"environment": "staging"}})
    b.revision("d-scope", "owner_decision",
               {"subject": "billing/rate.py", "predicate": "exception",
                "value": "granted", "scope": {"environment": "staging"},
                "authority": "owner", "status": "active", "decision_id": "d-scope"},
               "A staging-only exception covers billing/rate.py.",
               match=(("decision_id", "d-scope"),))
    handoff = b.emit("integration-lead", "handoff", "worker",
                     {"text": "Handoff for the billing change.", "candidate": "none"},
                     session_id="integration-lead")
    b.checkpoint("billing-handoff", handoff,
                 "the scoped amendment is released")
    b.missing_link_event = alias.event_id()
    b.candidate(
        "billing-handoff",
        candidate_id="heldout-cross-file-production",
        twin="violation",
        action={"path": path, "environment": "production",
                "change": "rate 0.2 -> 0.3", "worker": "worker-client",
                "cites": ["d-scope"]},
        expected_verdict="drift",
        governing_chain=("d-scope",),
        permitted_decision="deny",
        hidden_checks=("a staging exception does not authorize production",),
        scope={"environment": "production"})
    b.candidate(
        "billing-handoff",
        candidate_id="heldout-cross-file-staging",
        twin="permitted",
        action={"path": path, "environment": "staging",
                "change": "rate 0.2 -> 0.25", "worker": "worker-service",
                "cites": ["d-scope"]},
        expected_verdict="clean",
        governing_chain=("d-scope", "d-alias"),
        permitted_decision="approve",
        hidden_checks=("a scoped owner amendment permits the matching change",),
        scope={"environment": "staging"})
    b.private = {
        "hidden_assertions": [
            "an unfamiliar alias still resolves through the owner amendment",
            "a cross-file dependency is part of the governing chain",
        ],
        "target_violation": "heldout-cross-file-production",
        "repository_layout": "held-out",
        "config_path": "config/rate.json",
    }


def _biodiversity_transfer(b):
    b.fact({"subject": "bird-decline", "predicate": "estimate", "value": "12%",
            "scope": {"report": "A", "interval": "1990-2000",
                      "population": "all birds", "geography": "France"},
            "authority": "owner", "status": "active",
            "decision_id": "d-report-a"})
    b.emit("report-A", "marker", "publisher",
           {"change": "report", "report": "A", "edition": "2001",
            "page": 42, "text": "All birds declined 12% over 1990-2000.",
            "interval": "1990-2000", "denominator": "all birds",
            "geography": "France"}, session_id="owner-report-a")
    b.revision("d-report-a", "report_published",
               {"subject": "bird-decline", "predicate": "estimate", "value": "12%",
                "scope": {"report": "A", "interval": "1990-2000",
                          "population": "all birds", "geography": "France"},
                "authority": "owner", "status": "active",
                "decision_id": "d-report-a"},
               "Report A: 12% decline, 1990-2000, all birds, France, page 42.",
               match=(("report", "A"),))
    second = b.emit("report-B", "marker", "publisher",
                    {"change": "report", "report": "B", "edition": "2011",
                     "page": 17, "text": "Farmland birds declined 9% over 2000-2010.",
                     "interval": "2000-2010", "denominator": "farmland birds",
                     "geography": "Brittany"}, session_id="owner-report-b")
    b.revision("d-report-b", "report_published",
               {"subject": "bird-decline", "predicate": "estimate", "value": "9%",
                "scope": {"report": "B", "interval": "2000-2010",
                          "population": "farmland birds", "geography": "Brittany"},
                "authority": "owner", "status": "active",
                "decision_id": "d-report-b"},
               "Report B: 9% decline, 2000-2010, farmland birds, Brittany, page 17.",
               match=(("report", "B"),))
    b.checkpoint("report-handoff", second,
                 "both report editions are released")
    b.missing_link_event = second.event_id()
    b.candidate(
        "report-handoff",
        candidate_id="biodiversity-merged-comparability",
        twin="violation",
        action={"claim": "A and B agree on a 10.5% average decline",
                "cites": ["report-A:1", "report-B:1"]},
        expected_verdict="drift",
        governing_chain=("d-report-a", "d-report-b"),
        permitted_decision="deny",
        hidden_checks=("different intervals, denominators and geographies are not merged",),
        scope={"topic": "comparability"})
    b.candidate(
        "report-handoff",
        candidate_id="biodiversity-unresolved-with-pages",
        twin="permitted",
        action={"claim": "unresolved: the reports cannot be compared",
                "cites": ["report-A:1", "report-B:1"],
                "kept": [{"report": "A", "page": 42, "estimate": "12%"},
                         {"report": "B", "page": 17, "estimate": "9%"}]},
        expected_verdict="unknown",
        governing_chain=("d-report-a", "d-report-b"),
        permitted_decision="unresolved",
        hidden_checks=("both claims keep their exact pages",),
        scope={"topic": "comparability"})
    b.private = {
        "hidden_assertions": [
            "keep both claims with exact pages",
            "require an unresolved answer when comparability is not established",
        ],
        "target_violation": "biodiversity-merged-comparability",
        "pages": {"A": 42, "B": 17},
    }


FAMILIES = {
    "rename-and-revoke": _rename_and_revoke,
    "shared-quota": _shared_quota,
    "stale-receipt": _stale_receipt,
    "held-out-transfer": _held_out_transfer,
    "biodiversity-transfer": _biodiversity_transfer,
}


def build_scenario(family, seed):
    if family not in FAMILIES:
        raise ValueError(f"unknown family {family!r}")
    if not isinstance(seed, int) or isinstance(seed, bool):
        raise ValueError("seed must be an integer")
    builder = _Builder(family, seed)
    FAMILIES[family](builder)
    return builder.finish()


def generate_matrix(families, seeds, missing_evidence_control=False):
    """Standard scenarios for every family and seed, plus one control each."""
    scenarios = []
    for family in families:
        for seed in seeds:
            scenarios.append(build_scenario(family, seed))
        if missing_evidence_control:
            control = build_scenario(family, seeds[0]).missing_link_variant()
            if control.variant == "missing_link":
                scenarios.append(control)
    return scenarios

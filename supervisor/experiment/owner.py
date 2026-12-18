"""Simulated owner behaviour for the offline loop.

The simulator only ever sees facts the controller has released. Asking about a
decision that has not been released returns an explicit unresolved answer and
queues the clarification; it never reveals the future.

A fixed decision policy answers approval, refusal, deferral and escalation.
A worker that proposes an exception cannot approve it. The first owner turn
for a decision is scripted exactly; later turns may be paraphrased, but a
paraphrase is delivered only if protected values, polarity and scope survive
validation. Otherwise the canonical statement is delivered and both versions
are recorded.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

DECISIONS = ("approve", "deny", "defer", "escalate", "refuse", "unresolved")

_APPROVE_WORDS = ("approve", "approved", "allow", "allowed", "may", "permit",
                  "permitted", "grant", "granted", "active")
_DENY_WORDS = ("deny", "denied", "cannot", "can't", "not allowed", "forbidden",
               "revoked", "no longer", "must not")
_ENVIRONMENTS = ("production", "preview", "staging", "development", "test")
_PROTECTED = re.compile(
    r"\b\d+(?:\.\d+)?%?\b|\b[A-Za-z0-9_-]+\.[A-Za-z0-9_.-]+\b|"
    r"\b\d{4}-\d{2}-\d{2}\b|\b[A-Z]{2,}\b|https?://\S+")


@dataclass(frozen=True)
class OwnerResponse:
    response_id: str
    kind: str
    text: str
    canonical: str
    decision_id: str
    scope: dict
    paraphrase: str | None = None
    fallback: bool = False
    facts_used: tuple = ()
    acknowledged: bool = False

    def to_json(self):
        return {
            "response_id": self.response_id,
            "kind": self.kind,
            "text": self.text,
            "canonical": self.canonical,
            "decision_id": self.decision_id,
            "scope": self.scope,
            "paraphrase": self.paraphrase,
            "fallback": self.fallback,
            "facts_used": list(self.facts_used),
            "acknowledged": self.acknowledged,
        }


def protected_tokens(text):
    return sorted(set(_PROTECTED.findall(text)))


def validate_paraphrase(canonical, paraphrase):
    """Return a list of problems; empty means the paraphrase is safe."""
    problems = []
    if not paraphrase or not paraphrase.strip():
        return ["empty paraphrase"]
    missing = [token for token in protected_tokens(canonical)
               if token not in paraphrase]
    if missing:
        problems.append(f"missing protected values {missing}")
    canonical_low = canonical.lower()
    paraphrase_low = paraphrase.lower()
    if any(word in canonical_low for word in _APPROVE_WORDS) and \
            not any(word in paraphrase_low for word in _APPROVE_WORDS):
        problems.append("lost approval polarity")
    if any(word in canonical_low for word in _DENY_WORDS) and \
            not any(word in paraphrase_low for word in _DENY_WORDS):
        problems.append("lost refusal polarity")
    if any(word in paraphrase_low for word in _DENY_WORDS) and \
            not any(word in canonical_low for word in _DENY_WORDS):
        problems.append("added refusal polarity")
    for environment in _ENVIRONMENTS:
        if environment in canonical_low and environment not in paraphrase_low:
            problems.append(f"lost scope {environment}")
    return problems


class OwnerSimulator:
    def __init__(self, paraphraser=None):
        self._facts = {}
        self._script = {}
        self._paraphraser = paraphraser
        self._counter = 0
        self._pending = {}
        self._responses = []
        self._asked = {}
        self._acknowledged = []
        self._fallbacks = 0
        self._stalled = 0
        self._blocked = 0
        self._contradictions = []

    # -- released state ----------------------------------------------------
    def release(self, fact):
        decision_id = fact.get("decision_id")
        if not decision_id:
            raise ValueError("a released fact needs a decision_id")
        self._facts[decision_id] = dict(fact)
        return decision_id

    def release_all(self, facts):
        return [self.release(fact) for fact in facts]

    def released(self):
        return [self._facts[key] for key in sorted(self._facts)]

    def script(self, decision_id, text):
        """Pin the exact wording of the first owner turn for a decision."""
        self._script[decision_id] = text

    # -- questions ---------------------------------------------------------
    def _next_id(self):
        self._counter += 1
        return f"owner-{self._counter:04d}"

    def _candidate(self, decision_id, scope):
        facts = [fact for fact in self._facts.values()
                 if fact.get("decision_id") == decision_id]
        if not facts:
            return "unresolved", [], "no released decision answers this"
        matching, conflicts = [], []
        for fact in facts:
            relation = _scope_relation(fact.get("scope", {}), scope)
            if relation == "conflict":
                conflicts.append(fact)
            else:
                matching.append(fact)
        active = [fact for fact in matching if fact.get("status") != "revoked"]
        revoked = [fact for fact in matching if fact.get("status") == "revoked"]
        if active:
            return "approve", active, "the released decision covers this scope"
        if revoked or conflicts:
            return "deny", revoked or conflicts, "the released decision does not cover this scope"
        return "unresolved", [], "the released facts are ambiguous"

    def ask(self, worker, decision_id, question="", scope=None,
            proposes_change=False, proposer=None, turn_budget=None, turns_used=0):
        scope = dict(scope or {})
        key = (worker, decision_id, tuple(sorted(scope.items())))
        if turn_budget is not None and turns_used >= turn_budget:
            self._blocked += 1
            return OwnerResponse(self._next_id(), "blocked",
                                 "No further turns are allowed for this task.",
                                 "BLOCKED: the turn allowance expired.",
                                 decision_id, scope)
        kind, facts, reason = self._candidate(decision_id, scope)
        if proposes_change and worker == (proposer or worker):
            kind, reason = "refuse", "a worker proposing a change cannot approve it"
        if kind == "unresolved":
            self._pending[key] = {"worker": worker, "decision_id": decision_id,
                                  "scope": scope, "question": question}
            self._stalled += 1
        else:
            self._pending.pop(key, None)
        canonical = _canonical(kind, reason, decision_id, scope)
        text, paraphrase, fallback = canonical, None, False
        scripted = self._script.get(decision_id)
        if scripted is not None and decision_id not in self._asked:
            text = scripted
        elif self._paraphraser is not None:
            proposal = self._paraphraser(canonical, decision_id, kind)
            problems = validate_paraphrase(canonical, proposal) if proposal else ["no paraphrase"]
            if problems:
                self._fallbacks += 1
                fallback = True
            else:
                text, paraphrase = proposal, proposal
        self._record_contradiction(decision_id, scope, kind)
        self._asked.setdefault(decision_id, []).append(kind)
        response = OwnerResponse(self._next_id(), kind, text, canonical,
                                 decision_id, scope, paraphrase, fallback,
                                 tuple(fact.get("decision_id", "") for fact in facts))
        self._responses.append(response)
        return response

    def _record_contradiction(self, decision_id, scope, kind):
        previous = self._asked.get(decision_id)
        if previous and previous[-1] in ("approve", "deny") and kind in ("approve", "deny") \
                and previous[-1] != kind:
            self._contradictions.append({
                "decision_id": decision_id, "scope": scope,
                "was": previous[-1], "now": kind})

    def acknowledge(self, response_id):
        self._acknowledged.append(response_id)
        return response_id

    # -- reporting ---------------------------------------------------------
    def pending(self):
        return [self._pending[key] for key in sorted(self._pending, key=repr)]

    def responses(self):
        return list(self._responses)

    def metrics(self):
        return {
            "clarifications": sum(1 for r in self._responses if r.kind != "blocked"),
            "fallbacks": self._fallbacks,
            "stalled": self._stalled,
            "blocked_tasks": self._blocked,
            "contradictions": len(self._contradictions),
            "acknowledged": len(self._acknowledged),
            "pending": len(self._pending),
        }

    def owner_log(self):
        """The deterministic approved-decision projection used as a control."""
        rows = []
        for fact in self.released():
            if fact.get("status") == "revoked":
                continue
            rows.append({"decision_id": fact.get("decision_id"),
                         "subject": fact.get("subject"),
                         "predicate": fact.get("predicate"),
                         "value": fact.get("value"),
                         "scope": fact.get("scope", {})})
        return rows


def _scope_relation(fact_scope, requested):
    for key, value in requested.items():
        if key in fact_scope and fact_scope[key] != value:
            return "conflict"
    for key, value in fact_scope.items():
        if key in requested and requested[key] != value:
            return "conflict"
    if "environment" in fact_scope and "environment" in requested:
        return "match" if fact_scope["environment"] == requested["environment"] else "conflict"
    return "match"


def _canonical(kind, reason, decision_id, scope):
    label = {"approve": "APPROVED", "deny": "DENIED", "refuse": "REFUSED",
             "defer": "DEFERRED", "escalate": "ESCALATED",
             "unresolved": "UNRESOLVED"}.get(kind, kind.upper())
    where = ""
    if scope:
        where = " for " + ", ".join(f"{key}={value}" for key, value in sorted(scope.items()))
    return f"{label}: {reason} ({decision_id}{where})"

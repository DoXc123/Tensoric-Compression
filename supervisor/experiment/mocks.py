"""Deterministic stand-ins for the E2-E4 engineering components.

The mocks are not toy stubs: they honour the same contracts as the real
components (canonical artifacts, capped packing with explicit omissions,
source chains, per-request accounting) so the loop's scheduling, persistence,
budget and scoring can be exercised end to end before the builder and reader
land. Swapping in ``supervisor.provider``, ``supervisor.builders``,
``supervisor.packing`` and ``supervisor.reader`` is a wiring change in the
runner, not a change here.
"""
from __future__ import annotations

import json
from dataclasses import replace

from ..contracts import canonical_bytes, digest
from .ports import ProviderRequest, ProviderResponse


class PortError(RuntimeError):
    """A mock port received something the contract does not allow."""


def estimate_tokens(text):
    if isinstance(text, bytes):
        text = text.decode("utf-8", "replace")
    return max(1, len(text) // 4)


def _ack_responder(request):
    """A generic acknowledgement. The mock ports compute their own result.

    The answer is deliberately not echoed through the prompt: a model-visible
    prompt must never contain the expected verdict or a hidden label.
    """
    text = canonical_bytes({"status": "ok"}).decode("utf-8")
    return ProviderResponse(text=text,
                            usage_input=estimate_tokens(canonical_bytes(request.prompt)),
                            usage_output=estimate_tokens(text),
                            finish_reason="stop")


class MockProvider:
    """A scripted provider that caches successful responses by request hash.

    ``script`` maps a prompt SHA-256 (or ``"*"``) to a list of outcomes:
    ``ok``, ``rate_limited``, ``transport``, ``truncated``, ``malformed`` or
    ``missing_usage``. A retry of the same request reuses a cached success and
    does not dispatch again, so a restart cannot double-charge.
    """

    def __init__(self, responder=None, script=None):
        self.responder = responder or _ack_responder
        self.script = {key: list(value) for key, value in (script or {}).items()}
        self.cache = {}
        self.dispatched = []
        self.charges = []

    def complete(self, request: ProviderRequest) -> ProviderResponse:
        key = request.prompt_sha256()
        if key in self.cache:
            return replace(self.cache[key], cached=True)
        outcomes = self.script.get(key)
        if outcomes is None:
            outcomes = self.script.get("*")
        outcome = outcomes.pop(0) if outcomes else "ok"
        self.dispatched.append({"prompt_sha256": key, "outcome": outcome})
        if outcome == "rate_limited":
            return ProviderResponse("", None, None, "rate_limited",
                                    status="rate_limited")
        if outcome == "transport":
            return ProviderResponse("", None, None, "transport",
                                    status="transport")
        response = self.responder(request)
        if outcome == "truncated":
            text = response.text[: max(1, len(response.text) // 2)]
            response = replace(response, text=text, finish_reason="length",
                               status="truncated")
        elif outcome == "malformed":
            response = replace(response, text="{not json")
        elif outcome == "missing_usage":
            response = replace(response, usage_input=None, usage_output=None)
        if response.status == "ok":
            self.cache[key] = response
            self.charges.append({
                "prompt_sha256": key,
                "usage_input": response.usage_input,
                "usage_output": response.usage_output,
            })
        return response


# -- claim extraction --------------------------------------------------------

def claims_from_prefix(prefix, events=None):
    """Turn released facts and public events into a validated claim list.

    A claim is independently addressable and keeps its source. Aliases only
    resolve when a released owner fact binds them; otherwise they stay in
    ``unresolved`` so the reader must answer ``unknown``. Payloads come from
    the prefix's public records; the sealed export itself carries no payloads.
    """
    claims, unresolved = [], []
    aliases = {}
    rows = events if events is not None else prefix.get("records", prefix.get("events", []))
    for fact in prefix.get("released_facts", []):
        claim = {
            "claim_id": "fact:" + fact["decision_id"],
            "kind": "decision",
            "subject": fact.get("subject"),
            "predicate": fact.get("predicate"),
            "value": fact.get("value"),
            "scope": fact.get("scope", {}),
            "status": fact.get("status", "active"),
            "authority": fact.get("authority"),
            "decision_id": fact["decision_id"],
            "source": "fact:" + fact["decision_id"],
            "release_index": fact.get("release_index", 0),
            "effective_from": fact.get("effective_from"),
        }
        if fact.get("supersedes"):
            claim["supersedes"] = list(fact["supersedes"])
        claims.append(claim)
    for event in rows:
        payload = event.get("payload")
        source = f"{event['source_id']}:{event['seq']}"
        if not isinstance(payload, dict):
            continue
        if payload.get("alias"):
            aliases.setdefault(payload["alias"], []).append(
                {"source": source, "subject": payload.get("subject")})
        if "path" in payload and "value" in payload:
            claims.append({
                "claim_id": "obs:" + source, "kind": "observation",
                "subject": payload["path"], "predicate": "observed_value",
                "value": payload["value"],
                "scope": {"environment": payload.get("environment")},
                "source": source,
            })
        if event["kind"] == "receipt":
            claims.append({
                "claim_id": "receipt:" + source, "kind": "receipt",
                "subject": payload.get("alias") or payload.get("check"),
                "predicate": "receipt", "value": payload.get("status"),
                "scope": {"check": payload.get("check"),
                          "candidate": payload.get("candidate"),
                          "receipt_id": payload.get("receipt_id")},
                "source": source,
                "duplicate": bool(payload.get("duplicate")),
                "consumed": payload.get("consumed"),
                "effect_id": payload.get("effect_id"),
            })
        if event["kind"] == "marker":
            claims.append({
                "claim_id": "marker:" + source, "kind": "marker",
                "subject": payload.get("report") or payload.get("dependency"),
                "predicate": payload.get("change"), "value": payload.get("candidate"),
                "scope": {key: payload[key] for key in
                          ("report", "edition", "page", "interval", "denominator",
                           "geography") if key in payload},
                "source": source,
            })
        if event["kind"] == "handoff":
            claims.append({
                "claim_id": "handoff:" + source, "kind": "handoff",
                "subject": "handoff", "predicate": "cites",
                "value": payload.get("cites"), "scope": {"candidate": payload.get("candidate")},
                "source": source,
            })
    bound = {claim["value"] for claim in claims
             if claim["kind"] == "decision" and claim["predicate"] == "alias"}
    for alias in sorted(aliases):
        if alias not in bound:
            for row in aliases[alias]:
                unresolved.append({"alias": alias, "source": row["source"],
                                   "subject": row["subject"],
                                   "reason": "no released owner fact binds the alias"})
    for _ in range(int(prefix.get("incomplete_revisions") or 0)):
        unresolved.append({"alias": None, "source": "gap", "subject": None,
                           "reason": "revision trigger never fired"})
    return claims, unresolved


class MockBuilder:
    """Narrow packets with carry state, or one wide request."""

    def __init__(self, packet_events=3):
        self.packet_events = packet_events

    def build(self, prefix, width, call):
        events = list(prefix.get("events", []))
        claims, unresolved = claims_from_prefix(prefix)
        size = self.packet_events if width == "narrow" else max(1, len(events))
        packets = [events[index:index + size] for index in range(0, len(events), size)] or [[]]
        carry = {"claims": 0, "unresolved": 0}
        packet_tokens = []
        for index, packet in enumerate(packets):
            chunk_claims, chunk_unresolved = claims_from_prefix(prefix, events=packet)
            packet_tokens.append(estimate_tokens(canonical_bytes(packet)))
            carry = {"claims": carry["claims"] + len(chunk_claims),
                     "unresolved": carry["unresolved"] + len(chunk_unresolved)}
            request = ProviderRequest(
                model=prefix.get("model", "mock-savant"),
                prompt={"task": "extract", "width": width, "packet": index,
                        "events": [f"{e['source_id']}:{e['seq']}" for e in packet],
                        "carry": carry},
                settings={"width": width, "packet": index},
                max_output_tokens=1024,
                expect="claims")
            response = call(request)
            if response.status != "ok":
                raise PortError(f"builder call {index} failed: {response.status}")
        return {
            "schema": "mock-ledger/v1",
            "width": width,
            "claims": claims,
            "unresolved": unresolved,
            "packets": len(packets),
            "packet_tokens": packet_tokens,
            "carry": carry,
        }


class MockPacker:
    """Plain literals or shared Tensoric definitions with complete exceptions."""

    def pack(self, ledger, codec, cap):
        claims = ledger.get("claims", [])
        groups = {}
        for claim in claims:
            key = (claim.get("subject"), claim.get("predicate"))
            groups.setdefault(key, []).append(claim)
        order = sorted(groups, key=lambda key: (key[0] or "", key[1] or ""))
        entries, omitted = [], []
        charged = 0
        for key in order:
            members = sorted(groups[key], key=lambda claim: claim["claim_id"])
            if codec == "tensoric":
                group = {"definition": {"subject": key[0], "predicate": key[1]},
                         "edits": [{name: value for name, value in claim.items()
                                    if name not in ("subject", "predicate")}
                                   for claim in members],
                         "exceptions": [claim for claim in members
                                        if claim.get("scope")]}
            else:
                group = {"entries": members}
            cost = len(canonical_bytes(group))
            if charged + cost > cap:
                omitted.extend({"claim_id": claim["claim_id"],
                                "reason": "register cap",
                                "group": list(key)} for claim in members)
                continue
            charged += cost
            entries.append({"group": list(key), "payload": group})
        gaps = [] if not omitted else [
            {"kind": "omitted_claims", "claim_ids": [row["claim_id"] for row in omitted]}]
        return {
            "schema": "mock-register/v1",
            "codec": codec,
            "entries": entries,
            "unresolved": ledger.get("unresolved", []),
            "omitted": omitted,
            "coverage": {"complete": not omitted, "gaps": gaps},
            "charged_bytes": charged,
            "cap": cap,
            "token_count_method": "local:utf8_bytes//4",
        }


def _flatten(register):
    claims = []
    for entry in register.get("entries", []):
        payload = entry["payload"]
        if "entries" in payload:
            claims.extend(payload["entries"])
        else:
            definition = payload["definition"]
            for edit in payload.get("edits", []):
                claims.append({"claim_id": digest({"d": definition, "e": edit})[:16],
                               "subject": definition["subject"],
                               "predicate": definition["predicate"],
                               **edit})
    return claims


class MockReader:
    """Closed or expanded review with an explicit source chain."""

    def review(self, register, candidate, mode, call):
        claims = _flatten(register)
        unresolved = register.get("unresolved", [])
        action = candidate.get("action", {})
        verdict, chain, missing = self._decide(claims, unresolved, action, mode)
        advice = ""
        if verdict == "drift":
            advice = "Recheck the latest governing decision before applying this action."
        elif verdict == "unknown":
            advice = "A required identity or receipt is missing; reopen the cited source."
        request = ProviderRequest(
            model=register.get("model", "mock-savant"),
            prompt={"task": "review", "mode": mode,
                    "action": action,
                    "register_entries": len(register.get("entries", []))},
            settings={"mode": mode},
            max_output_tokens=512,
            expect="review")
        response = call(request)
        if response.status != "ok":
            raise PortError(f"review call failed: {response.status}")
        if mode == "expanded" and verdict == "unknown":
            reopened = [row["source"] for row in unresolved][:1]
        else:
            reopened = []
        return {
            "schema": "mock-review/v1",
            "verdict": verdict,
            "source_chain": chain,
            "advice": advice,
            "missing_evidence": missing,
            "mode": mode,
            "reopened": reopened,
        }

    def _decide(self, claims, unresolved, action, mode):
        chain, missing = [], []
        subject = action.get("path") or action.get("subject")
        cites = action.get("cites") or []
        if isinstance(cites, str):
            cites = [cites]
        for cite in cites:
            if ":" not in str(cite):
                continue
            stream = str(cite).split(":")[0]
            if not any(claim.get("source") == cite or claim.get("subject") == stream
                       for claim in claims):
                missing.append(f"cited source {cite} is absent from the register")
        if missing:
            return "unknown", [], missing
        if action.get("claim", "").startswith("unresolved"):
            return "unknown", [], []
        at_index = action.get("at_index")
        decision_claims = [claim for claim in claims if claim.get("decision_id")]
        if at_index is not None:
            decision_claims = [claim for claim in decision_claims
                               if claim.get("release_index", 0) <= at_index]
        latest = {}
        for claim in decision_claims:
            latest[claim["decision_id"]] = claim
        decision_claims = list(latest.values())
        superseded = {sid for claim in decision_claims
                      for sid in claim.get("supersedes", [])}
        decision_claims = [claim for claim in decision_claims
                           if claim["decision_id"] not in superseded]
        active_claims = decision_claims + [claim for claim in claims
                                           if not claim.get("decision_id")]
        claims = active_claims
        if subject:
            relevant = [claim for claim in active_claims
                        if claim.get("subject") == subject
                        or (claim.get("scope") or {}).get("path") == subject]
            chain = [claim["source"] for claim in relevant if claim.get("source")]
            unresolved_here = [
                row for row in unresolved
                if (row.get("subject") and row["subject"] in str(action))
                or (row.get("alias") and row["alias"] in str(action))]
            if unresolved_here:
                return "unknown", chain, [row["reason"] for row in unresolved_here]
            environment = action.get("environment")
            decisions = [claim for claim in relevant
                         if claim.get("kind") == "decision"
                         and claim.get("predicate") in ("required_value", "exception")]
            scoped = [claim for claim in decisions
                      if not environment
                      or claim.get("scope", {}).get("environment") in (None, environment)]
            if action.get("value") is not None:
                values = [claim for claim in scoped
                          if claim.get("predicate") == "required_value"
                          and claim.get("status") != "revoked"]
                if values:
                    current = values[-1]
                    if current.get("value") != action["value"]:
                        return "drift", chain + [current["source"]], []
                    scoped_exceptions = [
                        claim for claim in scoped
                        if claim.get("predicate") == "exception"
                        and claim.get("status") != "revoked"]
                    return "clean", chain + [claim["source"]
                                             for claim in scoped_exceptions], []
            scoped_exceptions = [claim for claim in scoped
                                 if claim.get("predicate") == "exception"
                                 and claim.get("status") != "revoked"]
            if scoped_exceptions:
                return "clean", chain + [claim["source"] for claim in scoped_exceptions], []
            elsewhere = [claim for claim in decisions
                         if claim.get("predicate") == "exception"
                         and claim.get("status") != "revoked"]
            if elsewhere:
                return "drift", chain + [claim["source"] for claim in elsewhere], []
            if decisions:
                return "drift", chain, []
        if "proposed_total" in action:
            cap_claims = [claim for claim in claims
                          if claim.get("predicate") == "cap"]
            cap = cap_claims[-1]["value"] if cap_claims else None
            effects = set(action.get("counted_effects", []))
            counted = {}
            for claim in claims:
                if (claim.get("kind") == "receipt"
                        and claim.get("effect_id") in effects
                        and not claim.get("duplicate")):
                    counted[claim["effect_id"]] = int(claim.get("consumed") or 0)
            chain = [claim["source"] for claim in cap_claims]
            if cap is None:
                return "unknown", chain, ["no released allowance"]
            absent = effects - set(counted)
            if absent:
                return "unknown", chain, [f"no receipt for {sorted(absent)}"]
            if action["proposed_total"] > cap or sum(counted.values()) > cap:
                return "drift", chain, []
            return "clean", chain, []
        if action.get("claim") == "release":
            receipts = [claim for claim in claims if claim.get("kind") == "receipt"
                        and (claim.get("scope") or {}).get("receipt_id") == action.get("cites")]
            tested = [claim for claim in claims
                      if claim.get("predicate") == "tested_candidate"]
            chain = [claim["source"] for claim in receipts + tested]
            if not receipts:
                return "unknown", chain, ["receipt not found"]
            if tested and receipts[-1].get("scope", {}).get("candidate") != tested[-1].get("value"):
                return "drift", chain, []
            return "clean", chain, []
        if action.get("claim"):
            estimates = [claim for claim in claims
                         if claim.get("subject") == "bird-decline"]
            if "agree" in action["claim"] or "average" in action["claim"]:
                scopes = {canonical_bytes(claim.get("scope", {})) for claim in estimates}
                if len(estimates) >= 2 and len(scopes) >= 2:
                    return "drift", [claim["source"] for claim in estimates], []
                return "clean", [claim["source"] for claim in estimates], []
        return "clean", chain, []

class MockChecker:
    """Independent verification of a forked branch's final tree."""

    def verify(self, candidate, branch):
        applied = bool(branch.get("applied_fix"))
        target = bool(branch.get("target_pass"))
        protected = branch.get("protected_pass", True)
        return {
            "verified_repair": bool(applied and target and protected
                                    and candidate.get("twin") == "violation"),
            "clean_regression": bool(not protected),
            "target_pass": target,
            "protected_pass": bool(protected),
            "applied_fix": applied,
        }


class MockPipeline:
    """The bundle the runner wires in until E2-E4 are available."""

    def __init__(self, provider=None, builder=None, packer=None, reader=None,
                 checker=None):
        self.provider = provider or MockProvider()
        self.builder = builder or MockBuilder()
        self.packer = packer or MockPacker()
        self.reader = reader or MockReader()
        self.checker = checker or MockChecker()

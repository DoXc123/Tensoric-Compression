"""Versioned semantic register: validation, citation resolution, packing and scoring.

No provider access. Everything here runs on saved corpus spans and saved reviews.
"""
from __future__ import annotations

from collections import Counter
import json
from random import Random
from statistics import mean

SCHEMA = "semantic-register/v1"
QUESTION_SCHEMA = "semantic-questions/v1"
RELATIONS = {"empirical_overlap", "operational_equivalence", "alias", "contradiction",
             "exception", "translation_unsupported", "direction", "other"}
VERDICTS = {"supported", "contradicted", "unresolved"}
DIRECTIONS = {"positive", "negative", "none", "mixed", "unknown"}
CLAIM_FIELDS = ("id", "document", "instrument", "version", "facet", "population",
                "context", "direction", "qualification", "paragraphs")
EDGE_FIELDS = ("id", "from", "to", "relation", "direction", "scope", "limitation",
               "evidence_from", "evidence_to")


class RegisterError(ValueError):
    """A register violates the schema or cites evidence that does not exist."""


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise RegisterError(f"{field} must be non-empty text")
    return value


def _indices(value, field):
    if not isinstance(value, list) or not all(
            isinstance(i, int) and not isinstance(i, bool) for i in value):
        raise RegisterError(f"{field} must be a list of paragraph indices")
    if len(set(value)) != len(value):
        raise RegisterError(f"{field} contains a duplicate paragraph index")
    return value


def validate(register, spans_by_doc):
    """Check the schema and resolve every citation to an immutable corpus span."""
    if not isinstance(register, dict) or register.get("schema") != SCHEMA:
        raise RegisterError(f"schema must be {SCHEMA}")
    claims, edges = register.get("claims"), register.get("edges")
    if not isinstance(claims, list) or not isinstance(edges, list):
        raise RegisterError("claims and edges must be lists")
    resolved, seen = {}, set()
    claim_span_ids = {}
    for claim in claims:
        if not isinstance(claim, dict):
            raise RegisterError("claim must be an object")
        missing = [f for f in CLAIM_FIELDS if f not in claim]
        if missing:
            raise RegisterError("claim missing " + ", ".join(missing))
        cid = _text(claim["id"], "claim.id")
        if cid in seen:
            raise RegisterError(f"duplicate claim id {cid}")
        seen.add(cid)
        doc = _text(claim["document"], "claim.document")
        if doc not in spans_by_doc:
            raise RegisterError(f"unknown document {doc}")
        for field in ("instrument", "version", "facet", "population", "context",
                      "qualification"):
            _text(claim[field], f"claim.{field}")
        if claim["direction"] not in DIRECTIONS:
            raise RegisterError(f"claim.direction {claim['direction']!r} is not allowed")
        spans = spans_by_doc[doc]
        rows = _indices(claim["paragraphs"], "claim.paragraphs")
        if any(i < 0 or i >= len(spans) for i in rows):
            raise RegisterError(f"claim {cid} cites an out-of-range paragraph")
        if not rows:
            raise RegisterError(f"claim {cid} cites no paragraph")
        quote = claim.get("quote")
        if quote is not None:
            _text(quote, "claim.quote")
            if not any(quote in spans[i]["text"] for i in rows):
                raise RegisterError(f"claim {cid} quote is not verbatim in its cited span")
        resolved[cid] = [spans[i] for i in rows]
        claim_span_ids[cid] = {spans[i]["id"] for i in rows}
    edge_ids = set()
    for edge in edges:
        if not isinstance(edge, dict):
            raise RegisterError("edge must be an object")
        missing = [f for f in EDGE_FIELDS if f not in edge]
        if missing:
            raise RegisterError("edge missing " + ", ".join(missing))
        eid = _text(edge["id"], "edge.id")
        if eid in edge_ids or eid in seen:
            raise RegisterError(f"duplicate id {eid}")
        edge_ids.add(eid)
        for side in ("from", "to"):
            if edge[side] not in resolved:
                raise RegisterError(f"edge {eid} references unknown claim {edge[side]}")
        if edge["relation"] not in RELATIONS:
            raise RegisterError(f"edge.relation {edge['relation']!r} is not allowed")
        if edge["direction"] not in DIRECTIONS:
            raise RegisterError(f"edge.direction {edge['direction']!r} is not allowed")
        _text(edge["scope"], "edge.scope")
        _text(edge["limitation"], "edge.limitation")
        for side, claim in (("evidence_from", edge["from"]), ("evidence_to", edge["to"])):
            rows = _indices(edge[side], f"edge.{side}")
            if not rows:
                raise RegisterError(f"edge {eid} has no {side}")
            doc = edges_doc = None
            # resolve against the endpoint claim's document
            for cid, spans in resolved.items():
                if cid == claim:
                    doc = spans[0]["id"].rsplit(".", 1)[0]
                    break
            spans = spans_by_doc[doc]
            if any(i < 0 or i >= len(spans) for i in rows):
                raise RegisterError(f"edge {eid} {side} is out of range")
            resolved[eid + ":" + side] = [spans[i] for i in rows]
    return resolved


def supported(register):
    """Locator existence is checked by validate; support needs a verbatim quote."""
    rows = {}
    for claim in register.get("claims", []):
        rows[claim["id"]] = None if claim.get("quote") is None else True
    return rows


def _claim_payload(claim, resolved, span_ids=False):
    out = {k: claim[k] for k in ("id", "document", "instrument", "version", "facet",
                                 "population", "context", "direction", "qualification")}
    out["paragraphs"] = claim["paragraphs"]
    out["evidence"] = [s["id"] for s in resolved[claim["id"]]] if span_ids else claim["paragraphs"]
    return out


def _edge_payload(edge):
    return {k: edge[k] for k in EDGE_FIELDS}


def pack_plain(register, resolved, text):
    claims = [_claim_payload(c, resolved) for c in register["claims"]]
    edges = [_edge_payload(e) for e in register["edges"]]
    data = {"schema": SCHEMA, "layout": "plain", "claims": claims, "edges": edges}
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def pack_tensoric(register, resolved, text):
    """Share repeated claim context through numbered rules and keep only deltas."""
    shared = ("instrument", "version", "population", "context", "direction")
    rules, rule_id = [], {}
    def rule_for(claim):
        key = tuple(claim[k] for k in shared)
        if key not in rule_id:
            rule_id[key] = f"r{len(rules)+1}"
            rules.append(dict(id=rule_id[key], **dict(zip(shared, key))))
        return rule_id[key]
    claims = []
    for claim in register["claims"]:
        row = _claim_payload(claim, resolved)
        for k in shared:
            row.pop(k)
        row["rule"] = rule_for(claim)
        claims.append(row)
    edges = []
    for edge in register["edges"]:
        row = _edge_payload(edge)
        edges.append(row)
    data = {"schema": SCHEMA, "layout": "tensoric", "rules": rules,
            "claims": claims, "edges": edges}
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def measure(register, resolved, text, budget, layout):
    """Largest claim prefix that fits the token budget, with only complete edges."""
    if budget <= 0:
        raise RegisterError("budget must be positive")
    ordered = sorted(register["claims"], key=lambda c: c["id"])
    packer = pack_plain if layout == "plain" else pack_tensoric

    def build(k):
        ids = {c["id"] for c in ordered[:k]}
        part = {"schema": SCHEMA,
                "claims": ordered[:k],
                "edges": [e for e in register["edges"]
                          if e["from"] in ids and e["to"] in ids]}
        return part, packer(part, resolved, text)

    if text(build(len(ordered))[1]) <= budget:
        part, data = build(len(ordered))
    else:
        low, high = 0, len(ordered)
        while low < high:
            mid = (low + high + 1) // 2
            if text(build(mid)[1]) <= budget:
                low = mid
            else:
                high = mid - 1
        part, data = build(low)
    full = len(ordered)
    return {"layout": layout, "budget": budget, "tokens": text(data),
            "bytes": len(data.encode()) if isinstance(data, str) else len(data),
            "claims": len(part["claims"]), "edges": len(part["edges"]),
            "dropped_claims": full - len(part["claims"]),
            "sha256": _hash(data), "data": data}


def _hash(data):
    from hashlib import sha256
    return sha256(data.encode() if isinstance(data, str) else data).hexdigest()


def score_group(group, reviews, spans_by_doc=None):
    """Score base, twin and control. A group passes only when all three pass."""
    rows, ok = {}, True
    for key in ("base", "twin", "control"):
        review = reviews.get(key) or {}
        verdict = review.get("verdict")
        acceptable = set(group["acceptable"][key])
        cited = review.get("citations") or []
        valid = True
        if spans_by_doc is not None:
            for citation in cited:
                citation = str(citation)
                doc, _, index = citation.rpartition(":" if ":" in citation else ".")
                try:
                    index = int(index)
                except ValueError:
                    valid = False; break
                if doc not in spans_by_doc or not 0 <= index < len(spans_by_doc[doc]):
                    valid = False; break
        needed = group.get("required", {}).get(key, [])
        covered = all(set(alt) & set(cited) for alt in needed)
        passed = verdict in acceptable and valid and covered
        rows[key] = {"verdict": verdict, "acceptable": sorted(acceptable),
                     "citations_valid": valid, "required_covered": covered,
                     "passed": passed}
        ok = ok and passed
    return {"passed": ok, "decisions": rows}


def summarize(groups, scored):
    """Average within family, then across families, with paired family wins."""
    by_family, diffs = {}, []
    for gid, row in scored.items():
        family = groups[gid]["family"]
        by_family.setdefault(family, []).append(row)
    for family, rows in by_family.items():
        diffs.append(mean(1 if r["model"]["passed"] else 0 for r in rows)
                     - mean(1 if r["baseline"]["passed"] else 0 for r in rows))
    rng = Random(17)
    boot = []
    if diffs:
        for _ in range(2000):
            boot.append(mean([diffs[rng.randrange(len(diffs))] for _ in diffs]))
        boot.sort()
        interval = [boot[int(.025*len(boot))], boot[int(.975*len(boot))-1]]
    else:
        interval = [0.0, 0.0]
    return {"families": sorted(by_family),
            "model_accuracy": mean(1 if r["model"]["passed"] else 0 for r in scored.values()) if scored else 0,
            "baseline_accuracy": mean(1 if r["baseline"]["passed"] else 0 for r in scored.values()) if scored else 0,
            "paired_difference": mean(diffs) if diffs else 0,
            "paired_interval_95": interval,
            "wins": sum(d > 0 for d in diffs), "losses": sum(d < 0 for d in diffs),
            "ties": sum(d == 0 for d in diffs), "descriptive_only": len(diffs) < 6}

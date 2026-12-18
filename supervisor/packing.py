"""Pack validated register facts under a fixed cap and read them back.

Every fact is a typed assertion: subject, predicate, value, scope and derived
authority, plus its evidence and metadata. Two complete layouts are provided:
a literal baseline and a Tensoric layout that shares a definition and applies
typed field edits. A plain dictionary/exact layout is kept for comparison.

Packing is dependency closed. A fact travels with the exceptions and the
superseded entries it references, so a qualification is never dropped to make
its parent fit. Any omitted stable ID is disclosed inside the charged artifact;
the omission reasons stay in the evaluator-side log.

Decoding reconstructs every retained fact and can compare it with the input.
A removed edit therefore either fails to decode or fails verification; it can
never silently inherit the parent's value.
"""
from __future__ import annotations

from dataclasses import dataclass
import json

from compressor import decode_rules, encode_rules

from .authority import AUTHORITY_LEVELS
from .contracts import PACKING_SCHEMA, canonical_bytes, sha256_hex
from .provider import CARRY_RESERVE, PROMPT_RESERVE, context_allowances

FACT_FIELDS = ("subject", "predicate", "value", "scope", "authority")
META_FIELDS = ("kind", "status", "resolution", "effective_from", "supersedes",
               "exceptions", "aliases", "checks")
LAYOUTS = {"full": "F", "plain": "E", "tensoric": "D"}
CODEC_LAYOUT = {"full": "full", "plain": "exact", "tensoric": "differential"}
COST_AWARE = {"full": False, "plain": True, "tensoric": True}
RECEIPT_SCHEMA = "supervisor-packing-receipt/v1"


class PackingError(ValueError):
    """Invalid input or artifact."""


class PackingLoss(PackingError):
    """The decoded artifact differs from the validated input."""


@dataclass(frozen=True)
class PackingResult:
    artifact: bytes
    receipt: dict
    omission_log: tuple
    included: tuple
    omitted: tuple


def _validate_rule(rule):
    if not isinstance(rule, list) or len(rule) != len(FACT_FIELDS):
        raise ValueError("invalid packed rule")
    subject, predicate, value_text, scope_text, authority = rule
    if not isinstance(subject, str) or not subject.strip():
        raise ValueError("invalid subject")
    if not isinstance(predicate, str) or not predicate.strip():
        raise ValueError("invalid predicate")
    if not isinstance(value_text, str) or not isinstance(scope_text, str):
        raise ValueError("invalid typed field")
    value, scope = json.loads(value_text), json.loads(scope_text)
    if canonical_bytes(value) != value_text.encode():
        raise ValueError("value is not canonical")
    if canonical_bytes(scope) != scope_text.encode():
        raise ValueError("scope is not canonical")
    if not isinstance(scope, dict) or any(not isinstance(k, str) or not k
                                         or not isinstance(v, str) or not v
                                         for k, v in scope.items()):
        raise ValueError("invalid scope")
    if authority not in AUTHORITY_LEVELS:
        raise ValueError("invalid authority")


def validate_fact(fact):
    if not isinstance(fact, dict):
        raise PackingError("fact must be an object")
    for field in ("id", *FACT_FIELDS, *META_FIELDS, "evidence"):
        if field not in fact:
            raise PackingError(f"fact is missing {field}")
    if not isinstance(fact["id"], str) or not fact["id"]:
        raise PackingError("invalid fact id")
    _validate_rule(_rule(fact))
    for field in ("kind", "status", "resolution"):
        if not isinstance(fact[field], str) or not fact[field]:
            raise PackingError(f"invalid {field}")
    if fact["effective_from"] is not None and (
            type(fact["effective_from"]) is not int or fact["effective_from"] < 1):
        raise PackingError("effective_from must be a positive integer or null")
    for field in ("supersedes", "exceptions", "aliases", "checks", "evidence"):
        value = fact[field]
        if not isinstance(value, (list, tuple)) or any(
                not isinstance(item, str) or not item for item in value):
            raise PackingError(f"{field} must be an array of nonempty strings")
        if len(set(value)) != len(value):
            raise PackingError(f"{field} must not repeat")


def _rule(fact):
    """Hashable typed rule: JSON values travel as canonical text."""
    return [fact["subject"], fact["predicate"],
            canonical_bytes(fact["value"]).decode(),
            canonical_bytes(fact["scope"]).decode(), fact["authority"]]


def _meta(fact):
    return {field: fact[field] for field in META_FIELDS}


def projection(fact):
    """The part of a fact that packing promises to reproduce."""
    return {"id": fact["id"],
            **{field: fact[field] for field in FACT_FIELDS},
            **{field: fact[field] for field in META_FIELDS},
            "evidence": list(fact["evidence"])}


def _priority(fact):
    return (0 if fact["resolution"] == "active" else 1,
            fact["subject"], fact["predicate"],
            canonical_bytes(fact["scope"]), fact["id"])


def _groups(rows):
    """Dependency-closed groups over exception and supersession links."""
    parent = {fid: fid for fid in rows}

    def find(item):
        while parent[item] != item:
            parent[item] = parent[parent[item]]
            item = parent[item]
        return item

    def union(left, right):
        left, right = find(left), find(right)
        if left != right:
            parent[max(left, right)] = min(left, right)

    for fid, fact in rows.items():
        for field in ("exceptions", "supersedes"):
            for target in fact[field]:
                if target in rows:
                    union(fid, target)
    grouped = {}
    for fid in rows:
        grouped.setdefault(find(fid), []).append(fid)
    return [sorted(group) for group in grouped.values()]


def _build(rows, included, layout, cap, feasible, token_cap=None, counter=None):
    rules = {fid: _rule(rows[fid]) for fid in sorted(included)}
    nodes = encode_rules(rules, CODEC_LAYOUT[layout], fields=FACT_FIELDS,
                         cost_aware=COST_AWARE[layout])
    omitted = sorted(set(rows) - set(included))
    document = {
        "schema": PACKING_SCHEMA,
        "layout": LAYOUTS[layout],
        "cap": cap,
        "token_cap": token_cap,
        "rules": nodes,
        "meta": {fid: _meta(rows[fid]) for fid in sorted(included)},
        "sources": {fid: list(rows[fid]["evidence"]) for fid in sorted(included)},
        "coverage": {
            "total": len(rows),
            "included": len(included),
            "complete": not omitted,
            "feasible": feasible,
            "omitted_ids": omitted,
            "token_count_method": (getattr(counter, "name", "fixture")
                                   if token_cap is not None else "unavailable"),
        },
    }
    return canonical_bytes(document)


def _fits(artifact, cap, token_cap, counter):
    if cap is not None and len(artifact) > cap:
        return False
    if token_cap is not None and counter(artifact.decode("utf-8")) > token_cap:
        return False
    return True


def _receipt(data, token_cap=None, counter=None):
    document = json.loads(data)
    coverage = document["coverage"]
    return {
        "schema": RECEIPT_SCHEMA,
        "artifact_sha256": sha256_hex(data),
        "artifact_bytes": len(data),
        "artifact_tokens": (counter(data.decode("utf-8"))
                            if token_cap is not None else None),
        "layout": document["layout"],
        "cap": document["cap"],
        "token_cap": token_cap,
        "included": coverage["included"],
        "omitted": len(coverage["omitted_ids"]),
        "complete": coverage["complete"],
        "feasible": coverage["feasible"],
        "token_count_method": coverage["token_count_method"],
    }


def pack(facts, layout="tensoric", cap=None, token_cap=None, counter=None):
    """Pack facts greedily by a public priority while charging every byte.

    ``cap`` is a byte limit on the canonical artifact and ``token_cap`` a
    measured token limit; either may be ``None``. A token limit needs a
    counter. Omitted facts are reported with reasons outside the artifact and
    by stable ID inside it.

    A byte cap is a fixture measurement kept for regression. The L4 context
    sweep compares widths with ``token_cap`` and a measured counter.
    """
    if layout not in LAYOUTS:
        raise PackingError(f"layout must be one of {sorted(LAYOUTS)}")
    if cap is not None and (type(cap) is not int or cap < 0):
        raise PackingError("cap must be a nonnegative integer or null")
    if token_cap is not None:
        if type(token_cap) is not int or token_cap < 1:
            raise PackingError("token cap must be a positive integer or null")
        if not callable(counter):
            raise PackingError("a token cap needs a token counter")
    rows = {}
    for fact in facts:
        validate_fact(fact)
        if fact["id"] in rows:
            raise PackingError(f"duplicate fact id {fact['id']}")
        rows[fact["id"]] = fact

    empty = _build(rows, set(), layout, cap, feasible=True,
                   token_cap=token_cap, counter=counter)
    feasible = _fits(empty, cap, token_cap, counter)
    if not feasible:
        empty = _build(rows, set(), layout, cap, feasible=False,
                       token_cap=token_cap, counter=counter)
        omission_log = [{"id": fid, "reason": "infeasible"} for fid in sorted(rows)]
        for fid, fact in rows.items():
            for field in ("exceptions", "supersedes"):
                for target in fact[field]:
                    if target not in rows:
                        omission_log.append({"id": fid, "reason": "missing reference",
                                             "field": field, "target": target})
        return PackingResult(
            artifact=empty, receipt=_receipt(empty, token_cap, counter),
            omission_log=tuple(sorted(omission_log,
                                      key=lambda row: (row["id"], row["reason"],
                                                       row.get("target", "")))),
            included=(), omitted=tuple(sorted(rows)))
    included = set()
    omission_log = []
    for group in sorted(_groups(rows), key=lambda g: min(_priority(rows[fid]) for fid in g)):
        trial = included | set(group)
        artifact = _build(rows, trial, layout, cap, feasible,
                          token_cap=token_cap, counter=counter)
        if _fits(artifact, cap, token_cap, counter):
            included = trial
        else:
            omission_log.extend({"id": fid, "reason": "cap"} for fid in sorted(group))
    for fid, fact in rows.items():
        for field in ("exceptions", "supersedes"):
            for target in fact[field]:
                if target not in rows:
                    omission_log.append({"id": fid, "reason": "missing reference",
                                         "field": field, "target": target})

    artifact = _build(rows, included, layout, cap, feasible,
                      token_cap=token_cap, counter=counter)
    if not _fits(artifact, cap, token_cap, counter):
        raise PackingError("artifact exceeds its cap")
    # Freeze only after the retained facts decode back to their input.
    verify = {fid: rows[fid] for fid in included}
    unpack(artifact, verify=verify)
    omitted = tuple(sorted(set(rows) - included))
    return PackingResult(
        artifact=artifact,
        receipt=_receipt(artifact, token_cap, counter),
        omission_log=tuple(sorted(omission_log,
                                  key=lambda row: (row["id"], row["reason"],
                                                   row.get("target", "")))),
        included=tuple(sorted(included)),
        omitted=omitted,
    )


def prepare_overflow(facts, input_cap=None, token_cap=None, counter=None,
                     reserve=PROMPT_RESERVE + CARRY_RESERVE, cap=None):
    """Measure both representations before any synthesis on an overflow workload.

    Returns the plain and Tensoric artifacts, their charged tokens and which
    complete representations fit. ``input_cap`` is converted to an archive
    allowance after the same prompt and carry reserve used for extraction.
    """
    if token_cap is None:
        if input_cap is None:
            raise PackingError("give an input cap or a token cap")
        token_cap = context_allowances(input_cap, prompt_reserve=reserve,
                                       carry_reserve=0)["source_allowance"]
    if not callable(counter):
        raise PackingError("overflow preparation needs a token counter")
    layouts = {}
    for layout in ("plain", "tensoric"):
        row = pack(facts, layout, cap=cap, token_cap=token_cap, counter=counter)
        layouts[layout] = {
            "artifact": row.artifact,
            "receipt": row.receipt,
            "tokens": counter(row.artifact.decode("utf-8")),
            "complete": row.receipt["complete"],
            "fits": row.receipt["feasible"] and row.receipt["artifact_tokens"] <= token_cap,
        }
    fitting = [name for name in ("plain", "tensoric")
               if layouts[name]["fits"] and layouts[name]["complete"]]
    chosen = min(fitting, key=lambda name: layouts[name]["tokens"]) if fitting else None
    return {"schema": "supervisor-overflow/v1",
            "input_cap": input_cap, "token_cap": token_cap,
            "reserve": reserve, "layouts": layouts,
            "fitting": fitting, "chosen": chosen}


def unpack(data, verify=None):
    """Decode an artifact, optionally checking it against validated facts.

    With ``verify``, every decoded fact must equal its expected projection. If
    the artifact declares complete coverage, the expected set must match
    exactly. An omitted ID is allowed only when the artifact discloses it.
    """
    try:
        document = json.loads(data)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise PackingLoss(f"artifact is not JSON: {exc}") from exc
    if canonical_bytes(document) != data:
        raise PackingLoss("artifact is not canonical JSON")
    if document.get("schema") != PACKING_SCHEMA:
        raise PackingLoss("unsupported packing schema")
    if document.get("layout") not in LAYOUTS.values():
        raise PackingLoss("unsupported layout")
    for field in ("rules", "meta", "sources", "coverage"):
        if not isinstance(document.get(field), dict):
            raise PackingLoss(f"artifact is missing {field}")
    coverage = document["coverage"]
    token_cap = document.get("token_cap")
    if token_cap is not None and (type(token_cap) is not int or token_cap < 1):
        raise PackingLoss("invalid token cap")
    omitted = coverage.get("omitted_ids")
    if not isinstance(omitted, list) or len(set(omitted)) != len(omitted):
        raise PackingLoss("invalid omission disclosure")
    if set(omitted) & set(document["rules"]):
        raise PackingLoss("an omitted ID is also packed")

    try:
        rules, depth = decode_rules(document["rules"], _validate_rule, FACT_FIELDS)
    except (ValueError, KeyError, TypeError) as exc:
        raise PackingLoss(f"artifact does not decode: {exc}") from exc

    facts = {}
    for fid, rule in rules.items():
        meta, sources = document["meta"].get(fid), document["sources"].get(fid)
        if meta is None or sources is None or set(meta) != set(META_FIELDS):
            raise PackingLoss(f"incomplete metadata for {fid}")
        if not isinstance(sources, list) or any(
                not isinstance(item, str) or not item for item in sources):
            raise PackingLoss(f"invalid sources for {fid}")
        fact = {"id": fid, **dict(zip(FACT_FIELDS, rule)), **meta,
                "evidence": list(sources)}
        fact["value"] = json.loads(fact["value"])
        fact["scope"] = json.loads(fact["scope"])
        validate_fact(fact)
        facts[fid] = fact

    if coverage.get("included") != len(facts):
        raise PackingLoss("coverage count does not match the packed facts")
    if coverage.get("total") != len(facts) + len(omitted):
        raise PackingLoss("coverage total does not reconcile")
    if coverage.get("complete") is not (not omitted):
        raise PackingLoss("coverage completeness is inconsistent")
    if set(document["meta"]) != set(facts) or set(document["sources"]) != set(facts):
        raise PackingLoss("side tables do not match the packed facts")

    if verify is not None:
        expected = {fid: projection(fact) for fid, fact in verify.items()}
        actual = {fid: projection(fact) for fid, fact in facts.items()}
        for fid, value in actual.items():
            if expected.get(fid) != value:
                raise PackingLoss(f"retained fact {fid} changed when packed")
        if coverage["complete"] and set(expected) != set(actual):
            raise PackingLoss("complete artifact does not cover every validated fact")
        if set(expected) - set(actual) - set(omitted):
            raise PackingLoss("a fact is missing without being disclosed")

    return {"facts": facts, "coverage": coverage,
            "layout": document["layout"], "depth": depth}

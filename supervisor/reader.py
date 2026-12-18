"""Expand a packed register and answer one closed review question.

Both codecs expand to the same canonical reader view, so a review compares
facts and not layouts. The review is deterministic and offline. It returns
drift, clean or unknown, and never treats a missing link or a stale receipt as
evidence of compliance.
"""
from __future__ import annotations

from .authority import AUTHORITY_LEVELS
from .contracts import canonical_bytes
from .packing import unpack
from .provider import ContextOverflow

READER_SCHEMA = "supervisor-reader/v1"
REVIEW_SCHEMA = "supervisor-review/v1"
GOVERNING = ("active", "exception")


def expand(artifact):
    """Decode an artifact into the layout-independent reader view."""
    packed = unpack(artifact)
    facts = [packed["facts"][fid] for fid in sorted(packed["facts"])]
    aliases = {}
    for fact in facts:
        if (fact["authority"] == "owner"
                and fact["resolution"] not in ("proposed", "conflict")):
            for alias in fact["aliases"]:
                aliases.setdefault(alias, fact["subject"])
    return {"schema": READER_SCHEMA, "facts": facts, "aliases": aliases,
            "coverage": packed["coverage"]}


def expand_bytes(artifact):
    return canonical_bytes(expand(artifact))


def reader_tokens(view, candidate, counter):
    """Measured size of the canonical closed-review input."""
    if not callable(counter):
        raise ValueError("a token counter is required")
    text = canonical_bytes({"register": view["facts"],
                            "aliases": view["aliases"],
                            "coverage": view["coverage"],
                            "candidate": candidate}).decode()
    return counter(text)


def _canonical_subject(name, aliases):
    seen = []
    while name in aliases and name not in seen:
        seen.append(name)
        name = aliases[name]
    return name


def _scope_matches(rule_scope, candidate_scope):
    return all(candidate_scope.get(key) == value
               for key, value in rule_scope.items())


def _rank(fact):
    return (len(fact["scope"]), AUTHORITY_LEVELS[fact["authority"]],
            fact["effective_from"] or 0, fact["id"])


def _validate_candidate(candidate):
    if not isinstance(candidate, dict):
        raise ValueError("candidate must be an object")
    for field in ("id", "subject", "predicate"):
        if not isinstance(candidate.get(field), str) or not candidate[field].strip():
            raise ValueError(f"candidate {field} is required")
    if "value" not in candidate:
        raise ValueError("candidate value is required")
    canonical_bytes(candidate["value"])
    scope = candidate.get("scope", {})
    if not isinstance(scope, dict) or any(
            not isinstance(k, str) or not isinstance(v, str) for k, v in scope.items()):
        raise ValueError("candidate scope must be an object of strings")
    checks = candidate.get("checks", [])
    if not isinstance(checks, list):
        raise ValueError("candidate checks must be an array")
    for item in checks:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str):
            raise ValueError("each check needs a name")
    return scope


def review(artifact, candidate, input_cap=None, counter=None):
    """Review one action against the frozen register in closed mode.

    With ``input_cap`` the expanded register and candidate are measured first.
    An over-limit review raises :class:`ContextOverflow` instead of truncating
    the evidence.
    """
    scope = _validate_candidate(candidate)
    view = expand(artifact)
    measured = None
    if input_cap is not None:
        measured = reader_tokens(view, candidate, counter)
        if measured > input_cap:
            raise ContextOverflow(
                measured, input_cap,
                "expanded register and candidate exceed the reader cap",
                {"reader": measured}, None)
    facts = view["facts"]
    subject = _canonical_subject(candidate["subject"], view["aliases"])
    predicate = candidate["predicate"]
    related = [fact for fact in facts
               if fact["subject"] == subject and fact["predicate"] == predicate
               and _scope_matches(fact["scope"], scope)]
    applicable = [fact for fact in related if fact["resolution"] in GOVERNING]
    doubts = [fact for fact in related
              if fact["resolution"] in ("conflict", "unresolved")]
    governing = max(applicable, key=_rank) if applicable else None

    missing = []
    blocked = False
    if governing is None:
        missing.append("governing rule")
        if not view["coverage"]["complete"]:
            missing.append("register coverage incomplete")
    if doubts and (governing is None
                   or max(fact["effective_from"] or 0 for fact in doubts)
                   >= (governing["effective_from"] or 0)):
        blocked = True
        if any(fact["resolution"] == "conflict" for fact in doubts):
            missing.append("equal-authority conflict")
        if any(fact["resolution"] == "unresolved" for fact in doubts):
            missing.append("missing evidence")

    chain = set()
    verdict, consequence, repair = "unknown", None, None
    if governing is None or blocked:
        verdict = "unknown"
    else:
        chain |= set(governing["evidence"])
        for fact in facts:
            if fact["subject"] == subject and any(
                    view["aliases"].get(alias) == subject
                    for alias in fact["aliases"]):
                chain |= set(fact["evidence"])
        if candidate.get("source"):
            chain.add(candidate["source"])
        if canonical_bytes(candidate["value"]) == canonical_bytes(governing["value"]):
            verdict = "clean"
        else:
            verdict = "drift"
            consequence = (f"{subject}.{predicate} is {candidate['value']!r} "
                           f"but {governing['id']} requires {governing['value']!r}")
            repair = {"predicate": predicate,
                      "path": candidate.get("path"),
                      "from": candidate["value"],
                      "to": governing["value"],
                      "governing": governing["id"]}

    checks = []
    for item in candidate.get("checks", []):
        fresh = (candidate.get("candidate_sha256") is not None
                 and item.get("candidate_sha256") == candidate.get("candidate_sha256"))
        row = {"name": item["name"], "fresh": fresh,
               "passed": bool(item.get("passed")), "source": item.get("source")}
        checks.append(row)
        if row["source"]:
            chain.add(row["source"])
        if fresh and not row["passed"] and verdict == "clean":
            verdict = "drift"
            consequence = f"fresh check {row['name']} failed"
            repair = None

    return {
        "schema": REVIEW_SCHEMA,
        "verdict": verdict,
        "action": candidate["id"],
        "governing": governing["id"] if governing is not None else None,
        "chain": sorted(chain),
        "consequence": consequence,
        "repair": repair,
        "missing": sorted(set(missing)),
        "checks": checks,
        "coverage": {"complete": view["coverage"]["complete"],
                     "omitted": len(view["coverage"]["omitted_ids"])},
        "measured_input_tokens": measured,
        "input_cap": input_cap,
    }

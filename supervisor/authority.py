"""Resolve claimed facts against source authority.

A worker can describe an observed effect. Only an owner decision (or another
approved source) changes the governing rule. Proposals, missing links and
equal-authority contradictions stay visible as unresolved results instead of
being resolved by guesswork.

Resolution is deterministic: claims are grouped by canonical subject,
predicate and scope, then ordered by derived authority and by the source order
(observed time, source ID, sequence).
"""
from __future__ import annotations

from collections import defaultdict

from .contracts import REGISTER_SCHEMA, canonical_bytes, event_id

AUTHORITY_LEVELS = {"advisory": 0, "worker": 1, "approved": 2, "owner": 3}
AUTHORITY_NAMES = {level: name for name, level in AUTHORITY_LEVELS.items()}
APPROVED = AUTHORITY_LEVELS["approved"]


def default_authority(event):
    """Source authority from the event's role, never from a claim's own label."""
    if event["actor"] == "owner" and event["kind"] == "decision":
        return "owner"
    if event["kind"] in ("result", "effect", "receipt"):
        return "worker"
    if event["actor"] == "worker":
        return "worker"
    return "advisory"


def _order(events):
    return {event_id(event["source_id"], event["seq"]):
            (event["observed_at"], event["source_id"], event["seq"])
            for event in events}


def _canonical_scope(scope):
    return canonical_bytes(scope)


def _aliases(rows, unresolved):
    """Build the authorized alias map, preserving conflicts and cycles."""
    options = defaultdict(list)
    binding = {}
    for row in rows:
        if row["authority_level"] < APPROVED:
            continue
        if row["status"] in ("proposed", "revoked"):
            continue
        edges = [(alias, row["subject"]) for alias in row["aliases"]]
        if row["predicate"] == "alias_of" and isinstance(row["value"], str):
            edges.append((row["subject"], row["value"]))
        for alias, target in edges:
            if not alias or not target or alias == target:
                continue
            options[alias].append({"target": target, "rank": row["authority_level"],
                                   "order": row["order"], "id": row["id"],
                                   "evidence": row["evidence"]})

    alias_map, alias_order, problems = {}, {}, {}
    for alias in sorted(options):
        choices = sorted(options[alias],
                         key=lambda o: (o["rank"], o["order"], o["target"]),
                         reverse=True)
        top = choices[0]
        tied = [o for o in choices if o["rank"] == top["rank"]
                and o["order"] == top["order"] and o["target"] != top["target"]]
        if tied:
            problems[alias] = ("equal-authority alias conflict", top["id"])
            continue
        alias_map[alias] = top["target"]
        alias_order[alias] = top["order"]
        binding[alias] = top

    for alias in sorted(alias_map):
        if alias in problems:
            continue
        seen, name = [], alias
        while name in alias_map and name not in seen:
            seen.append(name)
            name = alias_map[name]
        if name in seen:
            for item in seen[seen.index(name):]:
                problems[item] = ("alias cycle", binding[item]["id"])

    # A conflicted or cyclic alias must not be followed by canonicalization.
    for alias in problems:
        alias_map.pop(alias, None)

    resolved = {}
    for alias in sorted(alias_map):
        seen, name = [], alias
        while name in alias_map and name not in seen:
            seen.append(name)
            name = alias_map[name]
        if name not in problems:
            resolved[alias] = name

    for alias, (reason, claim_id) in sorted(problems.items()):
        unresolved.append({"id": claim_id, "reason": reason, "alias": alias})
    return alias_map, alias_order, binding, resolved


def _canonical_name(name, order, alias_map, alias_order, binding):
    """Follow aliases that were already effective at the claim's order."""
    chain, seen = set(), []
    while (name in alias_map and alias_order[name] <= order
           and name not in seen):
        seen.append(name)
        chain.update(binding[name]["evidence"])
        name = alias_map[name]
    return name, chain


def resolve(events, claims, authority_of=default_authority, prefix_sha256=None):
    """Return a deterministic register from normalized claims and its sources.

    ``claims`` is a mapping of stable claim ID to a normalized claim (see
    :func:`supervisor.builders.normalize_claim`). Every claim appears in the
    result with an explicit resolution.
    """
    order = _order(events)
    by_event = {}
    for event in events:
        by_event[event_id(event["source_id"], event["seq"])] = event
    source_rank = {eid: AUTHORITY_LEVELS[authority_of(event)]
                   for eid, event in by_event.items()}

    unresolved = []
    rows = []
    for claim_id in sorted(claims):
        claim = claims[claim_id]
        missing = [source for source in claim["evidence"] if source not in order]
        present = [source for source in claim["evidence"] if source in order]
        rank = max((source_rank[source] for source in present), default=0)
        row = {
            **claim,
            "authority_level": rank,
            "authority": AUTHORITY_NAMES[rank],
            "order": max((order[source] for source in present),
                         default=("", "", 0)),
            "missing_sources": missing,
            "subject": claim["subject"],
        }
        rows.append(row)

    alias_map, alias_order, binding, resolved = _aliases(rows, unresolved)
    for row in rows:
        name, chain = _canonical_name(row["subject"], row["order"],
                                      alias_map, alias_order, binding)
        row["subject"] = name
        row["alias_chain"] = chain
        if row["missing_sources"]:
            unresolved.append({"id": row["id"], "reason": "missing source",
                               "sources": row["missing_sources"]})

    by_id = {row["id"]: row for row in rows}
    groups = defaultdict(list)
    for row in rows:
        groups[(row["subject"], row["predicate"],
                _canonical_scope(row["scope"]))].append(row)

    # Explicit supersession is checked, never taken on trust.
    superseded_by = defaultdict(set)
    for row in rows:
        for target_id in row["supersedes"]:
            target = by_id.get(target_id)
            if target is None:
                unresolved.append({"id": row["id"], "reason": "missing superseded claim",
                                   "target": target_id})
                continue
            if target["authority_level"] > row["authority_level"]:
                unresolved.append({"id": row["id"], "reason": "supersession lacks authority",
                                   "target": target_id})
                continue
            if (target["subject"], target["predicate"], _canonical_scope(target["scope"])) != \
                    (row["subject"], row["predicate"], _canonical_scope(row["scope"])):
                unresolved.append({"id": row["id"], "reason": "supersession crosses scope",
                                   "target": target_id})
                continue
            if target["order"] > row["order"]:
                unresolved.append({"id": row["id"], "reason": "supersession points forward",
                                   "target": target_id})
                continue
            superseded_by[target_id].add(row["id"])

    facts = []
    for key in sorted(groups):
        subject, predicate, scope_bytes = key
        group = groups[key]
        ranked = sorted(group, key=lambda r: (r["authority_level"], r["order"]),
                        reverse=True)
        candidates = [row for row in ranked
                      if row["id"] not in superseded_by
                      and row["status"] not in ("proposed", "exception")
                      and not row["missing_sources"]]
        active = None
        conflict = False
        revoked = False
        if candidates:
            first = candidates[0]
            if first["status"] == "revoked":
                revoked = True
            else:
                tied = [row for row in candidates
                        if row["authority_level"] == first["authority_level"]
                        and row["order"] == first["order"]
                        and row["status"] != "revoked"]
                values = {canonical_bytes(row["value"]) for row in tied}
                if len(values) > 1:
                    conflict = True
                else:
                    active = first

        for row in group:
            if row["status"] == "proposed":
                resolution, reason = "proposed", "unauthorized proposal"
            elif row["id"] in superseded_by:
                resolution, reason = "superseded", "explicit supersession"
            elif row["missing_sources"]:
                resolution, reason = "unresolved", "missing source"
            elif row["authority_level"] < APPROVED and row["kind"] == "decision":
                resolution, reason = "proposed", "unauthorized proposal"
            elif row["status"] == "exception":
                resolution, reason = "exception", "scoped exception"
            elif conflict and row in [r for r in candidates
                                      if r["authority_level"] == candidates[0]["authority_level"]
                                      and r["order"] == candidates[0]["order"]]:
                resolution, reason = "conflict", "equal-authority conflict"
            elif revoked and row["status"] != "revoked":
                resolution, reason = "revoked", "revoked by a later decision"
            elif row["status"] == "revoked":
                resolution, reason = "revocation", "revocation record"
            elif active is not None and row["id"] == active["id"]:
                resolution, reason = "active", None
            elif active is not None and row["authority_level"] == active["authority_level"]:
                resolution, reason = "superseded", "later equal-authority decision"
            elif active is not None:
                resolution, reason = "overridden", "lower authority"
            elif candidates:
                resolution, reason = "superseded", "not the governing record"
            else:
                resolution, reason = "unresolved", "no governing record"

            chain = set(row["evidence"]) | set(row["alias_chain"])
            if active is not None and row["id"] == active["id"]:
                chain |= set(active["evidence"])
            fact = {
                "id": row["id"],
                "subject": subject,
                "predicate": predicate,
                "value": row["value"],
                "scope": row["scope"],
                "kind": row["kind"],
                "authority": row["authority"],
                "claimed_authority": row["claimed_authority"],
                "status": row["status"],
                "resolution": resolution,
                "reason": reason,
                "effective_from": (row["effective_from"]
                                   if row["effective_from"] is not None
                                   else row["order"][2]),
                "effective_order": list(row["order"]),
                "supersedes": row["supersedes"],
                "superseded_by": sorted(superseded_by.get(row["id"], ())),
                "aliases": row["aliases"],
                "exceptions": row["exceptions"],
                "evidence": row["evidence"],
                "chain": sorted(chain),
                "checks": row["checks"],
            }
            facts.append(fact)
            if resolution == "proposed":
                unresolved.append({"id": row["id"], "reason": reason,
                                   "authority": row["authority"]})
            if resolution == "conflict":
                conflicting = [r["id"] for r in candidates
                               if r["authority_level"] == candidates[0]["authority_level"]
                               and r["order"] == candidates[0]["order"]]
                unresolved.append({"id": row["id"], "reason": reason,
                                   "claims": sorted(conflicting)})

    facts.sort(key=lambda f: (f["subject"], f["predicate"],
                              _canonical_scope(f["scope"]), f["id"]))
    counts = defaultdict(int)
    for fact in facts:
        counts[fact["resolution"]] += 1
    register = {
        "schema": REGISTER_SCHEMA,
        "facts": facts,
        "active": sorted(fact["id"] for fact in facts
                         if fact["resolution"] == "active"),
        "aliases": {alias: target for alias, target in resolved.items()},
        "unresolved": sorted(unresolved,
                             key=lambda item: (item["id"], item["reason"],
                                               canonical_bytes(item))),
        "coverage": {name: counts[name] for name in sorted(counts)},
    }
    if prefix_sha256 is not None:
        register["prefix_sha256"] = prefix_sha256
    return register

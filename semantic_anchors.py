"""Finite semantic anchor search for the relative v0.2 wire format."""
from itertools import combinations
import json
from random import Random

from compressor import (DOMAINS, archive_id, definition, evidence, ground, meanings,
                        sources, unpack, wire)


def signature(world):
    # Local definitions, including proof IDs, are public question types. They
    # determine all episode and relation answers. Other fields never vary here.
    return [definition(world, key, cohort) for key in sorted(world["terms"])
            for cohort in DOMAINS["cohort"]]


def conflicts(worlds, candidates):
    answers = [signature(w) for w in worlds]
    values = [evidence(w) for w in worlds]
    return [(i, j, [k for k in candidates if values[i][k] != values[j][k]])
            for i, j in combinations(range(len(worlds)), 2) if answers[i] != answers[j]]


def solve(message, candidates):
    """Enumerate all fixed subsets. Identifiers, values and separators cost bytes."""
    worlds = meanings(message)
    pairs = conflicts(worlds, candidates)
    if any(not choices for _, _, choices in pairs):
        raise ValueError("unresolvable conflict with available anchors")
    solutions = []
    if candidates and not any(all(evidence(w)[k] == v for k, v in candidates.items()) for w in worlds):
        raise ValueError("inconsistent evidence")
    for n in range(len(candidates) + 1):
        for keys in combinations(candidates, n):
            chosen = set(keys)
            if all(not chosen.isdisjoint(choices) for _, _, choices in pairs):
                records = [[*k, candidates[k]] for k in keys]
                cost = len(ground(message, records)) - len(message)
                solutions.append((n, cost, keys))
    count = min(n for n, _, _ in solutions)
    size = min(cost for _, cost, _ in solutions)
    return {"worlds": len(worlds), "pairs": pairs, "minimum_count": count,
            "count_optima": [keys for n, _, keys in solutions if n == count],
            "minimum_added_bytes": size,
            "byte_optima": [keys for _, cost, keys in solutions if cost == size]}


def selections(message, candidates, result):
    """Match both field reads and serialized bytes to the first minimum-count set."""
    _, depth = unpack(message)
    first = result["count_optima"][0]
    best = result["byte_optima"][0]

    def cost(keys):
        return len(wire([[*k, candidates[k]] for k in keys]))

    matched = [keys for keys in combinations(candidates, len(first)) if cost(keys) == cost(first)]
    central = min(matched, key=lambda keys: sum(depth[k[0]] for k in keys))
    groups = {"none": [], "central": central, "random": Random(43).choice(matched),
              "minimum_count": first, "minimum_bytes": best}
    for key in best:
        groups["without_" + key[1]] = [k for k in best if k != key]
    return {name: ground(message, [[*k, candidates[k]] for k in keys])
            for name, keys in groups.items()}


def expand(message, case, cap):
    """Request one field that separates most remaining pairs, before reading its value."""
    worlds = meanings(message)
    keys = list(evidence(worlds[0]))
    pairs = conflicts(worlds, keys)
    if not pairs:
        return message, b""
    key = max(keys, key=lambda k: sum(k in choices for _, _, choices in pairs))
    spans = sources(case)
    if archive_id(case) != worlds[0]["sources"]:
        raise ValueError("source archive mismatch")
    ref, field = key
    if field == "cohort":
        value = case["amendments"][ref]["cohort"]
    else:
        value = case["studies"][ref]["rule"][{"clock": 1, "edge": 3}[field]]
    record = [ref, field, value]
    packet = wire({"anchor": record, "text": spans[ref]})
    if len(packet) > cap:
        return message, b""
    doc = json.loads(message)
    return ground(message, [*doc["anchors"], record]), packet

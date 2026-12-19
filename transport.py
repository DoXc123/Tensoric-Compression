"""Finite deadline transports and path diagnostics. All times are integer ticks."""
from itertools import combinations
import json

from base_codec import name, require
from compressor import wire

PREFIX = "deadline/"


def predicate(event, origin, unit="hours", edge="<="):
    require(all(map(name, (event, origin, unit))) and edge in ("<", "<="), "invalid deadline")
    return PREFIX + wire([event, origin, unit, edge]).decode()


def unpack(body):
    key = body["key"]
    require(key.startswith(PREFIX), "unsupported transport predicate")
    fields = json.loads(key[len(PREFIX):])
    require(type(fields) is list and len(fields) == 4 and key == predicate(*fields),
            "invalid operational key")
    value = body["value"]
    require(value is None or (type(value) is int and value > 0), "invalid deadline ticks")
    return fields, None if value is None else value - (fields[-1] == "<")


def compare(a, b):
    """Compare two success flags in an already restricted common cell."""
    left, x = unpack(a)
    right, y = unpack(b)
    if left[0] != right[0]:
        return "distinct", [], {"event": [left[0], right[0]]}
    if left[1:3] != right[1:3] or x is None or y is None:
        return "unresolved", [], {"clock_unit": [left[1:3], right[1:3]], "unknown": None in (x, y)}
    if x == y:
        return "equivalent", [[False, [False]], [True, [True]]], None
    tick = min(x, y) + 1
    witness = {"tick": tick, "left": tick <= x, "right": tick <= y}
    if x < y:
        return "left_implies_right", [[False, [False, True]], [True, [True]]], witness
    return "right_implies_left", [[False, [False]], [True, [False, True]]], witness


def follow(images, start):
    """Do not turn a partially undefined path into a certain singleton."""
    values = {wire(start): start}
    undefined = False
    for image in images:
        table = {wire(k): vs for k, vs in image}
        undefined |= any(k not in table for k in values)
        values = {wire(v): v for k in values for v in table.get(k, [])}
    return [values[k] for k in sorted(values)], undefined


def cycle(images, domain, anchors=()):
    """Anchors are independent (input, expected first image) pairs."""
    require(images and domain, "empty cycle")
    pairs, defined, exact, ambiguous = [], 0, 0, 0
    for x in domain:
        result, partial = follow(images, x)
        if partial or not result:
            continue
        defined += 1
        exact += wire(result) == wire([x])
        ambiguous += len(result) > 1
        pairs.append((x, wire(result)))
    lost = [[x, y] for (x, a), (y, b) in combinations(pairs, 2) if a == b]
    bad = [x for x, expected in anchors
           if wire(follow(images[:1], x)[0]) != wire([expected])]
    return dict(defined=defined / len(domain), exact=exact / defined if defined else None,
                ambiguous=ambiguous, lost_pairs=lost, failed_anchors=bad)
